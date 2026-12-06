"""Run a single owned Edge sender and publish its verified status."""

import fcntl
import os
from pathlib import Path
import select
import signal
import subprocess
import threading
import time
import zlib

from descriptor import report_shapes
from device import connected_devices, known_competing_writer, sinks, stop_child
from sender_state import StartupPrime, atomic_write, packet_snapshot
from settings import MODES, Settings


ROOT = Path(__file__).resolve().parents[1]
SINK = "DualSense Edge headphones (BT-LL)"
SINK_PROPS = '{ node.name = "DualSense Edge headphones (BT-LL)" node.description = "DualSense Edge headphones (BT-LL)" node.nick = "DualSense Edge headphones (BT-LL)" media.name = "DualSense Edge headphones (BT-LL)" }'
BASE_ENV = {
    "EDGE_AUDIO_HEADSET_REPORT": "neo35",
    "EDGE_AUDIO_NEO34_TRIAL": "1",
    "EDGE_AUDIO_NEO34_SHORT": "1",
    "EDGE_AUDIO_NEO34_NEARBY_FE": "1",
    "EDGE_AUDIO_PHASE_PACING_US": "400",
    "EDGE_AUDIO_PREFIX8_WORKER_LOWER": "1",
    "EDGE_AUDIO_PREFIX8_NEIGHBOR_TRIAL": "1",
    "EDGE_AUDIO_COMPACT_PREFIX8": "32",
    "EDGE_AUDIO_WORKER_POLL_US": "250",
    "LINUXAUDIO_EXPERIMENT_CHUNK_DIAG": "1",
    "PIPEWIRE_PROPS": SINK_PROPS,
}
STATS_FIELDS = ("sample_ms", "fe", "block_observed", "block_requested", "codec_applied",
                "headset_report_id", "phase_margin_us", "sent", "failed",
                "reprime_requested", "reprime_resumed", "max_gap_us", "max_write_us")


def read_jack(reader):
    if not select.select([reader], [], [], .25)[0]:
        return None
    latest = None
    while True:
        try:
            report = os.read(reader, 1024)
        except BlockingIOError:
            return latest
        if not report:
            raise OSError("Edge jack reader closed.")
        if (len(report) == 78 and report[0] == 0x31 and report[1] & 3 == 1
                and zlib.crc32(b"\xa1" + report[:-4]) == int.from_bytes(report[-4:], "little")):
            latest = bool(report[55] & 1)


class Playback:
    def __init__(self, config, runtime):
        self.config = config
        self.runtime = runtime
        self.stats = runtime / "packets.json"
        self.reprime = runtime / "reprime-command"
        self.tuning = runtime / "audio-tuning"
        self.preset = runtime / "fe-preset"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.info = {"status": "Starting", "running": None}

    def report(self, status, running=None):
        with self.lock:
            self.info = {"status": status, "running": running}

    def state(self):
        with self.lock:
            result = dict(self.info)
        packet = packet_snapshot(self.stats) if result["running"] else {}
        stamp = packet.get("sample_ms")
        age = time.monotonic_ns() // 1_000_000 - stamp if type(stamp) is int else None
        valid = age is not None and 0 <= age <= 2500
        result["confirmed"] = {k: packet[k] for k in STATS_FIELDS if k in packet} if valid else {}
        result["age_ms"] = age if valid else None
        try:
            result["output"] = subprocess.check_output(
                ["pactl", "get-default-sink"], text=True, timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            result["output"] = None
        return result

    def launch(self, device, address, recipe):
        self.stats.unlink(missing_ok=True)
        self.reprime.unlink(missing_ok=True)
        atomic_write(self.tuning, f'{recipe["gain"]} 0 125 512 1\n')
        atomic_write(self.preset, f'{recipe["fe"]}\n')
        env = {key: value for key, value in os.environ.items() if not key.startswith(
            ("LD_", "FAKE_", "EDGE_", "NEO_EXPERIMENT_", "LINUXAUDIO_EXPERIMENT_"))}
        env.update(BASE_ENV, EDGE_RESEARCH_CONTROL_SLOT=str(recipe["fe"]),
                   EDGE_RESEARCH_PRESET_FILE=str(self.preset),
                   EDGE_AUDIO_TUNING_FILE=str(self.tuning), EDGE_PACKET_STATS_FILE=str(self.stats),
                   EDGE_AUDIO_REPRIME_FILE=str(self.reprime))
        prime = StartupPrime(self.stats, self.reprime,
                             {"fe": recipe["fe"], "frames": 512, "report": 52, "phase_margin_us": 400})
        executable = ROOT / "bin" / MODES[recipe["mode"]]["binary"]
        child = subprocess.Popen([str(executable), "--audio-only-research", "--device",
                                  "/dev/" + device, "--controller-address", address,
                                  "--headphone-volume", str(recipe["gain"]), "--volume-only-state"],
                                 env=env, stdin=subprocess.DEVNULL)
        return child, prime

    def run_connection(self, selected):
        device, address, _ = selected
        shape = Path("/sys/class/hidraw") / device / "device/report_descriptor"
        if not any(row["kind"] == "output" and row["report_id"] == 52 and row["bits"] == 269 * 8
                   for row in report_shapes(shape.read_bytes())):
            self.report("This Edge did not advertise the compact headphone report")
            return
        reader = os.open("/dev/" + device, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        next_check = retry_at = 0
        output_available = False
        startup_deadline = 0
        child = prime = active = jack = None
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                if now >= next_check:
                    if connected_devices() != [selected]:
                        break
                    output_available = child is not None and SINK in sinks()
                    next_check = now + 1
                observed = read_jack(reader)
                if observed is not None:
                    jack = observed
                state = self.config.read()
                failed = child is not None and (
                    child.poll() is not None or now >= startup_deadline and not output_available)
                if child and (not jack or state != active or failed):
                    stop_child(child)
                    retry_at = now + (3 if failed else .25)
                    child = prime = active = None
                    output_available = False
                    if failed:
                        self.report("Audio output failed to start or stopped. Retrying.")
                if not jack:
                    self.report("Waiting for headphones at the Edge jack")
                elif child:
                    prime.poll()
                    self.report("Output available" if output_available else "Starting audio output",
                                active["settings"])
                elif now >= retry_at:
                    if self.has_competitor():
                        self.report("Another DualSense audio service is running")
                        retry_at = now + 2
                        continue
                    child, prime = self.launch(device, address, state["settings"])
                    active = state
                    startup_deadline = time.monotonic() + 12
        finally:
            try:
                if child:
                    stop_child(child)
            finally:
                os.close(reader)
                self.report("Checking controller connection")

    @staticmethod
    def has_competitor():
        return bool(sinks() & {SINK, "ds5_edge_research_only", "dualsense-edge-headphones",
                               "DualSense BT Speaker"}) or known_competing_writer()

    def run(self):
        lock = Path(os.environ["XDG_RUNTIME_DIR"]) / "dualsense-edge-audio-v0.lock"
        with lock.open("a") as owned:
            try:
                fcntl.flock(owned, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self.report("Another DualSense audio service holds the controller lock")
                self.stop.wait()
                return
            while not self.stop.is_set():
                try:
                    devices = connected_devices()
                    if len(devices) == 1:
                        self.run_connection(devices[0])
                    elif len(devices) > 1:
                        self.report("Multiple Edges connected. Disconnect the one you are not using")
                    else:
                        self.report("Waiting for a Bluetooth DualSense Edge")
                except PermissionError:
                    self.report("SteamOS did not grant this account access to the Edge")
                except (OSError, subprocess.SubprocessError, ValueError):
                    self.report("Waiting for the controller and SteamOS audio")
                self.stop.wait(2)


def main():
    from web import serve

    os.umask(0o077)
    runtime = Path(os.environ["XDG_RUNTIME_DIR"]) / "dualsense-edge-lowlatency"
    runtime.mkdir(mode=0o700, exist_ok=True)
    config = Settings()
    playback = Playback(config, runtime)
    worker = threading.Thread(target=playback.run, daemon=True)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: playback.stop.set())
    worker.start()
    try:
        serve(config, playback)
    finally:
        playback.stop.set()
        worker.join(timeout=25)


if __name__ == "__main__":
    main()
