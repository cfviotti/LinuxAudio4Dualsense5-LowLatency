"""Run a single owned Edge sender and publish its verified status."""

from collections import deque
import fcntl
from hashlib import blake2s
import os
from pathlib import Path
import secrets
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import zlib

from descriptor import DescriptorError, report_shapes
from device import (SENDER_INSTANCE, CleanupUnconfirmed, ControllerDiscovery, connected_devices, known_competing_writer,
                    microphone_status, sink_description, sink_status, sinks, stop_child)
from provenance import read_manifest, running_binary
from sender_state import StartupPrime, atomic_write, packet_snapshot
from settings import BASS_FIELDS, FEATURES, FIELDS, MODES, TUNING_FIELDS, RevisionMismatch, Settings, editable, report_id


ROOT = Path(__file__).resolve().parents[1]
SINK = "DualSense Edge headphones (BT-LL)"
SPEAKER = "DualSense Edge speaker (BT lab)"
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
}
STATS_FIELDS = ("sample_ms", "stream", "window_ms", "window_sent", "fe", "block_observed", "block_requested", "codec_applied",
                "headset_report_id", "phase_margin_us", "sent", "failed",
                "non512_callbacks", "staging_carry_events", "reprime_available", "reprime_requested",
                "reprime_started", "reprime_resumed",
                "max_gap_us", "max_write_us", "queue_full", "unadmitted_frames", "feature_route",
                "phase_pacing", "compact_prefix8", "worker_poll_us", "sample_period_ms",
                "lab_gain", "lab_spacing_ms", "lab_feedback_fixed", "lab_rate_ppm",
                "feature_pid", "mic_decoded", "mic_age_ms", "mic_level",
                *("feature_" + key for key in (*FEATURES, *BASS_FIELDS)))


def sink_name(recipe):
    return SPEAKER if recipe["route"] == "speaker" else SINK


def meters(path, packet, now):
    row = packet_snapshot(path)
    timestamp = row.get("monotonic_ms")
    if (not packet.get("feature_analyser") or not packet.get("feature_pid") or row.get("pid") != packet["feature_pid"]
            or type(timestamp) is not int or not 0 <= now - timestamp <= 2000):
        return None
    bands = row.get("bands")
    levels = {key: row.get(key) for key in ("audio", "haptic", "mic")}
    if isinstance(bands, list) and len(bands) == 28 and all(
            type(value) is int and 0 <= value <= 100 for value in (*bands, *levels.values())):
        return levels | {"bands": bands}
    return None


def confirmed_settings(packet):
    mic = packet.get("feature_mic")
    # The optional input can report its configuration before playback writes.
    values = {"mic": bool(mic)} if type(mic) is int and mic in (0, 1) else {}
    if not packet.get("sent"):
        return values
    fields = {
        "fe": ("fe", int),
        "codec": ("codec_applied", lambda v: "low_delay" if v else "audio"),
        "pacing": ("phase_pacing", lambda v: "phase" if v else "spacing"),
        "phase_margin_us": ("phase_margin_us", int),
        "compact_prefix8": ("compact_prefix8", str),
        "worker_poll_us": ("worker_poll_us", str),
        "stats_interval_ms": ("sample_period_ms", str),
        "feedback": ("lab_feedback_fixed", lambda v: "fixed" if v else "adaptive"),
        "route": ("feature_route", str),
        **{key: ("feature_" + key, bool) for key in FEATURES if key != "mic"},
        **{key: ("feature_" + key, int) for key in BASS_FIELDS},
    }
    for key, (field, convert) in fields.items():
        if field in packet:
            values[key] = convert(packet[field])
    gain = packet.get("lab_gain")
    if type(gain) is int and 0 <= gain <= 127:
        values["gain"] = gain
    if values.get("pacing") == "spacing":
        if "lab_spacing_ms" in packet:
            values["min_spacing_ms"] = packet["lab_spacing_ms"]
        values.pop("phase_margin_us", None)
        values.pop("worker_poll_us", None)
    if values.get("feedback") == "fixed" and type(packet.get("lab_rate_ppm")) is int:
        values["fixed_trim_ppm"] = packet["lab_rate_ppm"]
    return values


def confirms_editable_settings(recipe, actual):
    return all(actual.get(key) == recipe[key] for key, field in FIELDS.items() if editable(field, recipe))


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
        self.manifest, self.manifest_sha256 = read_manifest(ROOT)
        self.stats = runtime / "packets.json"
        self.reprime = runtime / "reprime-command"
        self.tuning = runtime / "audio-tuning"
        self.preset = runtime / "fe-preset"
        self.feature_tuning = runtime / "feature-tuning"
        self.meter = runtime / "meters.json"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.info = {"status": "Starting", "running": None, "output_ready": False, "startup_primed": False,
                     "startup_prime_status": None, "running_trial": False, "controller_access_denied": False}
        self.events = deque(maxlen=50)
        self.controller_key = secrets.token_bytes(16)
        self.discovery = ControllerDiscovery()
        self.observed_controller = None
        self.observed_jack = None
        self.pending_reprime = None
        self.inflight_reprime = None
        self.last_ready = None

    def report(self, status, running=None, *, ready=False, primed=False, sender_generation=None,
               trial=False, sender_instance=None, sender_stream=None, sender_build=None, prime_status=None,
               controller_access_denied=False):
        with self.lock:
            if status != self.info["status"]:
                self.events.append({"timestamp_ms": time.time_ns() // 1_000_000, "status": status})
            self.info = {"status": status, "running": running, "output_ready": ready, "startup_primed": primed,
                         "startup_prime_status": prime_status,
                         "sender_generation": sender_generation, "running_trial": trial,
                         "sender_instance": sender_instance, "sender_stream": sender_stream,
                         "sender_build": sender_build, "controller_access_denied": controller_access_denied}

    def state(self):
        with self.lock:
            instance = self.info.get("sender_instance")
            stream = self.info.get("sender_stream")
            running = self.info["running"]
        microphone = microphone_status(instance) if running and running["mic"] and instance else None
        packet = packet_snapshot(self.stats) if running else {}
        try:
            output = subprocess.check_output(["pactl", "get-default-sink"], text=True, timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            output = None
        stamp = packet.get("sample_ms")
        now = time.monotonic_ns() // 1_000_000
        age = now - stamp if type(stamp) is int else None
        meter = meters(self.meter, packet, now) if age is not None and 0 <= age <= 2500 else None
        result_controller = self.controller_status()
        desired = self.config.desired()
        # The sender can change while reading PipeWire or the telemetry files.
        # Publish the latest worker report, and discard samples from a previous stream.
        with self.lock:
            result = dict(self.info)
            result["events"] = list(reversed(self.events))
            result["headset_jack"] = self.observed_jack
            busy = self.pending_reprime is not None or self.inflight_reprime is not None
        same_sender = result.pop("sender_instance", None) == instance
        same_stream = result.pop("sender_stream", None) == stream
        current = (same_sender and same_stream
                   and (stream is None or not packet or packet.get("stream") == stream))
        if not same_sender:
            microphone = None
            output = None
        result["controller"] = result_controller
        running = result["running"]
        now = time.monotonic_ns() // 1_000_000
        age = now - stamp if type(stamp) is int else None
        valid = running is not None and current and type(packet.get("stream")) is int and age is not None and 0 <= age <= 2500
        if running is None:
            telemetry_status = "stopped"
        elif not current:
            telemetry_status = "sender_changed"
        elif valid:
            telemetry_status = "current"
        elif age is not None and age > 2500:
            telemetry_status = "stale"
        else:
            telemetry_status = "waiting"
        result["telemetry_status"] = telemetry_status
        result["confirmed"] = {k: packet[k] for k in STATS_FIELDS if k in packet} if valid else {}
        result["confirmed_settings"] = confirmed_settings(result["confirmed"])
        result["age_ms"] = age if valid else None
        if microphone is not None:
            confirmed = result["confirmed"]
            mic_age = confirmed.get("mic_age_ms")
            level = confirmed.get("mic_level")
            microphone["configured"] = result["confirmed_settings"].get("mic")
            microphone["decoded"] = confirmed.get("mic_decoded") if microphone["configured"] else None
            last_decode_age = (mic_age + age if microphone["configured"]
                               and type(mic_age) is int and mic_age >= 0 else None)
            microphone["last_decode_age_ms"] = last_decode_age
            microphone["level"] = (level if last_decode_age is not None and last_decode_age <= 2000
                                    and type(level) is int and 0 <= level <= 100 else None)
        result["microphone"] = microphone
        result["meter"] = meter if valid else None
        result["reprime_ready"] = (not busy and result["output_ready"] and result["startup_primed"]
                                   and self.reprime_available(result["confirmed"]))
        result["restart_ready"] = (result["output_ready"] and not desired["trial"]
                                   and result.get("sender_generation") == desired["sender_generation"]
                                   and result["running"] == desired["settings"])
        result["output"] = output
        result["output_label"] = sink_description(output)
        result["edge_output"] = sink_name(result["running"]) if result["output_ready"] else None
        return result

    def controller_id(self, address):
        return blake2s(address.encode("ascii"), key=self.controller_key, digest_size=12).hexdigest()

    def _headphone_instance_locked(self):
        running = self.info["running"]
        if self.observed_jack is True and self.info["output_ready"] and running and running["route"] == "jack":
            return self.info.get("sender_instance")
        return None

    def headphone_instance(self):
        with self.lock:
            return self._headphone_instance_locked()

    def onboard_headphones(self):
        with self.lock:
            controller = self.observed_controller
            instance = self._headphone_instance_locked()
            if instance is None or controller is None:
                return None
            _, address, adapter = controller
            return (address, instance) if adapter == '/org/bluez/hci0' else None

    @staticmethod
    def controller_label(address):
        return "DualSense Edge · " + address[-5:].upper()

    def controller_status(self):
        preferred = self.config.preferred_controller()
        with self.lock:
            attached = self.observed_controller
            discovery = self.discovery
        addresses = sorted({address for _, address, _ in discovery.connected})
        preferred_connected = None
        if preferred in addresses:
            preferred_connected = True
        elif (preferred and discovery.enumerated
              and not any(address == preferred for _, address, _ in discovery.unverified)):
            preferred_connected = False
        return {"preferred": self.controller_id(preferred) if preferred else None,
                "preferred_label": self.controller_label(preferred) if preferred else None,
                "preferred_connected": preferred_connected,
                "attached_label": self.controller_label(attached[1]) if attached else None,
                "discovery_complete": discovery.enumerated and not discovery.unverified,
                "available": [{"id": self.controller_id(address), "label": self.controller_label(address)}
                              for address in addresses]}

    def choose_controller(self, target):
        with self.lock:
            discovery = self.discovery
        addresses = {address for _, address, _ in discovery.connected}
        if target is None:
            self.config.select_controller(None)
            return
        for address in addresses:
            if self.controller_id(address) == target:
                self.config.select_controller(address)
                return
        if not discovery.enumerated or any(self.controller_id(address) == target for _, address, _ in discovery.unverified):
            raise ValueError("Could not verify that DualSense Edge. Try again when Bluetooth discovery returns.")
        raise ValueError("That DualSense Edge is no longer available. Choose a connected controller.")

    def capture_readback(self):
        with self.lock:
            instance = self.info.get("sender_instance")
        packet = packet_snapshot(self.stats) if instance is not None else {}
        stamp = packet.get("sample_ms")
        if (type(stamp) is not int or not 0 <= time.monotonic_ns() // 1_000_000 - stamp <= 2500
                or type(packet.get("stream")) is not int or not packet.get("sent")):
            return {}, None
        with self.lock:
            if instance != self.info.get("sender_instance"):
                return {}, None
            running = self.info["running"]
            if self._headphone_instance_locked() != instance:
                return packet, None
            primed = self.info["startup_primed"]
            bound = self.info.get("sender_stream") == packet["stream"]
            if primed and not bound:
                return {}, None
            build = self.info.get("sender_build") if bound else None
        return packet, {"settings": confirmed_settings(packet), "mode": running["mode"],
                        "frames": packet.get("block_observed"), "requested_frames": packet.get("block_requested"),
                        "report_id": packet.get("headset_report_id"), "stream_started_monotonic_ms": packet["stream"],
                        "reprime_completed": packet.get("reprime_resumed"), "startup_primed": primed,
                        "launch": instance, "build": build}

    def sweep_readback(self, packet, recipe, observed):
        if observed is None or not observed["startup_primed"] or not self.reprime_available(packet):
            return None
        with self.lock:
            if (self.info["running"] != recipe or self._headphone_instance_locked() != observed["launch"]
                    or self.info.get("sender_stream") != packet["stream"]):
                return None
        fixed = {"block_observed": 512, "block_requested": 512,
                 "headset_report_id": report_id(recipe), "fe": recipe["fe"],
                 "codec_applied": int(recipe["codec"] == "low_delay")}
        if any(packet.get(key) != value for key, value in fixed.items()):
            return None
        return observed if confirms_editable_settings(recipe, observed["settings"]) else None

    def wanted_controller(self, current=None):
        discovery = connected_devices()
        preferred = self.config.preferred_controller()
        with self.lock:
            self.discovery = discovery
        matches = [device for device in discovery.connected if preferred is None or device[1] == preferred]
        unknown = not discovery.enumerated or any(
            preferred is None or address == preferred for _, address, _ in discovery.unverified)
        target = matches[0] if len(matches) == 1 and not unknown else None
        if unknown and current and len(matches) < 2 and (preferred is None or current[1] == preferred):
            # A failed observation can preserve the open connection. Only a
            # verified selection can open a new sender.
            could_be_connected = (current in matches or current in discovery.unverified or not discovery.enumerated
                                  or (*current[:2], None) in discovery.unverified)
            if could_be_connected and current not in discovery.disconnected:
                target = current
        return target, len(matches), preferred, unknown

    @staticmethod
    def reprime_available(packet):
        return (packet.get("reprime_available") == 1 and packet.get("sent", 0) > 0
                and type(packet.get("stream")) is int and type(packet.get("reprime_requested")) is int
                and packet.get("reprime_requested") == packet.get("reprime_started") == packet.get("reprime_resumed"))

    def request_reprime(self):
        with self.lock:
            packet = packet_snapshot(self.stats)
            now = time.monotonic_ns() // 1_000_000
            if (not self.info["output_ready"] or not self.info["startup_primed"]
                    or self.pending_reprime or self.inflight_reprime
                    or not self.reprime_available(packet)
                    or packet.get("stream") != self.info.get("sender_stream")
                    or type(packet.get("sample_ms")) is not int or not 0 <= now - packet["sample_ms"] <= 2500):
                raise ValueError("Wait for the active sender to confirm playback and initial re-prime.")
            self.pending_reprime = (packet["stream"], packet["reprime_requested"])

    def request_restart(self, revision, generation):
        with self.lock:
            if not self.info["output_ready"] or self.info.get("sender_generation") != generation:
                raise RevisionMismatch("The current sender is not ready to restart.")
            running = self.info["running"]
        return self.config.restart(revision, generation, running)

    def process_reprime(self, recipe):
        with self.lock:
            if not (self.pending_reprime or self.inflight_reprime):
                return
            packet = packet_snapshot(self.stats)
            identity = (packet.get("stream"), packet.get("reprime_requested"))
            if self.inflight_reprime is not None:
                submitted, limit = self.inflight_reprime
                if submitted != identity or time.monotonic() >= limit:
                    self.inflight_reprime = None
            request = self.pending_reprime
            self.pending_reprime = None
            if (request and request == identity
                    and packet.get("fe") == recipe["fe"] and self.reprime_available(packet)):
                atomic_write(self.reprime, f'{time.monotonic_ns()} {recipe["fe"]}\n')
                self.inflight_reprime = request, time.monotonic() + 3

    def save_bass(self, recipe):
        atomic_write(self.feature_tuning, " ".join(str(recipe[key]) for key in BASS_FIELDS) + "\n")

    def save_tuning(self, recipe):
        # The Edge driver's callback geometry is held at 512. The file can
        # change telemetry, encoder selection and fixed report spacing.
        values = (recipe["gain"], recipe["min_spacing_ms"], recipe["stats_interval_ms"],
                  512, int(recipe["codec"] == "low_delay"))
        atomic_write(self.tuning, " ".join(map(str, values)) + "\n")

    def launch(self, device, address, recipe):
        with self.lock:
            self.pending_reprime = self.inflight_reprime = None
        self.stats.unlink(missing_ok=True)
        self.reprime.unlink(missing_ok=True)
        self.meter.unlink(missing_ok=True)
        self.save_tuning(recipe)
        atomic_write(self.preset, f'{recipe["fe"]}\n')
        env = {key: value for key, value in os.environ.items() if not key.startswith(
            ("LD_", "FAKE_", "EDGE_", "NEO_EXPERIMENT_", "LINUXAUDIO_EXPERIMENT_"))}
        env.update(BASE_ENV, EDGE_RESEARCH_CONTROL_SLOT=str(recipe["fe"]),
                   EDGE_RESEARCH_PRESET_FILE=str(self.preset),
                   EDGE_AUDIO_TUNING_FILE=str(self.tuning), EDGE_PACKET_STATS_FILE=str(self.stats),
                   EDGE_AUDIO_REPRIME_FILE=str(self.reprime))
        instance = "stream-" + secrets.token_hex(12)
        props = [f'{SENDER_INSTANCE} = "{instance}"']
        if recipe["mode"] == "features":
            self.save_bass(recipe)
            env.update(EDGE_FEATURE_PICKER_NAMES="1", EDGE_AUDIO_ROUTE=recipe["route"],
                       EDGE_AUDIO_BASS_HAPTICS=str(int(recipe["bass"])),
                       EDGE_AUDIO_LEDS=str(int(recipe["leds"])), EDGE_AUDIO_MIC=str(int(recipe["mic"])),
                       EDGE_AUDIO_ANALYSER=str(int(recipe["analyser"])),
                       EDGE_AUDIO_BASS_LEVEL=str(recipe["bass_level"]),
                       EDGE_AUDIO_BASS_CUTOFF_HZ=str(recipe["bass_cutoff_hz"]),
                       EDGE_AUDIO_BASS_GAIN_TENTHS=str(recipe["bass_gain_tenths"]),
                       EDGE_AUDIO_FEATURE_TUNING_FILE=str(self.feature_tuning),
                       EDGE_AUDIO_METER_FILE=str(self.meter))
        else:
            props.extend(f'{key} = "{SINK}"' for key in ("node.name", "node.description", "node.nick", "media.name"))
        env["PIPEWIRE_PROPS"] = "{ " + " ".join(props) + " }"
        if recipe["mode"] == "adjustable":
            env.update(EDGE_AUDIO_PHASE_PACING_US=str(recipe["phase_margin_us"]),
                       EDGE_AUDIO_COMPACT_PREFIX8=recipe["compact_prefix8"],
                       EDGE_AUDIO_WORKER_POLL_US=recipe["worker_poll_us"],
                       EDGE_LAB_PACER=recipe["pacing"])
            if recipe["feedback"] == "fixed":
                env["EDGE_LAB_FIXED_FEEDBACK_PPM"] = str(recipe["fixed_trim_ppm"])
        phase_pacing = recipe["pacing"] == "phase"
        prime = StartupPrime(self.stats, self.reprime,
                             {"fe": recipe["fe"], "frames": 512, "report": report_id(recipe),
                              "compact_prefix8": int(recipe["compact_prefix8"]),
                              "codec_applied": int(recipe["codec"] == "low_delay"),
                              "phase_pacing": int(phase_pacing),
                              "phase_margin_us": recipe["phase_margin_us"] if phase_pacing else 0})
        executable = ROOT / "bin" / MODES[recipe["mode"]]["binary"]
        child = subprocess.Popen([str(executable), "--audio-only-research", "--device",
                                  "/dev/" + device, "--controller-address", address,
                                  "--headphone-volume", str(recipe["gain"]), "--volume-only-state"],
                                 env=env, stdin=subprocess.DEVNULL)
        build = running_binary(child, executable.name, self.manifest, self.manifest_sha256)
        return child, prime, instance, build

    def rollback(self, failed, previous, reason):
        if failed["trial"] or previous is None or failed["settings"] == previous:
            return False
        if previous["mic"] and not failed["settings"]["mic"]:
            return False
        return self.config.restore(previous, failed["revision"], reason)

    def run_connection(self, selected):
        device, address, adapter = selected
        controller = address, adapter
        last_ready = self.last_ready[1] if self.last_ready and self.last_ready[0] == controller else None
        shape = Path("/sys/class/hidraw") / device / "device/report_descriptor"
        try:
            shapes = report_shapes(shape.read_bytes())
        except DescriptorError:
            self.report("The Edge audio capabilities could not be read. Checking again.")
            return
        reports = {(row["report_id"], row["bits"]) for row in shapes if row["kind"] == "output"}
        if not reports & {(0x34, 269 * 8), (0x36, 397 * 8)}:
            self.report("This controller did not advertise a supported audio report")
            return
        # Playback needs write access to the same node we read for jack state.
        try:
            reader = os.open("/dev/" + device, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        except PermissionError:
            self.report("SteamOS denied access to the Edge audio device", controller_access_denied=True)
            return
        with self.lock:
            self.observed_controller = selected
        next_check = retry_at = 0
        controller_unknown = False
        output = None
        seen_output = False
        missing_checks = 0
        startup_deadline = 0
        child = prime = instance = build = active = jack = None
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                if now >= next_check:
                    target, _, _, controller_unknown = self.wanted_controller(current=selected)
                    if target != selected:
                        break
                    if child is not None:
                        output = sink_status(sink_name(active["settings"]), instance)
                        seen_output = seen_output or output is True
                        missing_checks = missing_checks + 1 if output is False else 0
                    next_check = now + 1
                observed = read_jack(reader)
                if observed is not None and observed != jack:
                    jack = observed
                    with self.lock:
                        self.observed_jack = jack
                state = self.config.desired()
                recipe = state["settings"]
                report = report_id(recipe)
                needs_jack = recipe["route"] == "jack" and jack is not True
                changed = child is not None and recipe != active["settings"]
                restart = child is not None and state["sender_generation"] != active["sender_generation"]
                if changed and not restart and recipe["mode"] == active["settings"]["mode"]:
                    keys = {key for key, value in recipe.items() if active["settings"][key] != value}
                    if recipe["mode"] == "features" and keys <= set(BASS_FIELDS):
                        self.save_bass(recipe)
                        changed = False
                    elif recipe["mode"] == "adjustable" and keys <= set(TUNING_FIELDS):
                        self.save_tuning(recipe)
                        if not prime.done:
                            prime.match["codec_applied"] = int(recipe["codec"] == "low_delay")
                        changed = False
                lost_output = seen_output and missing_checks >= 2
                startup_failed = not seen_output and now >= startup_deadline and output is False
                failed = child is not None and (child.poll() is not None or lost_output or startup_failed)
                if child and (needs_jack or changed or restart or failed):
                    self.report("Closing the audio stream")
                    stop_child(child)
                    retry_at = now + (3 if failed else .25)
                    if lost_output:
                        self.report("The Edge output disappeared. Reopening the sender.")
                    elif failed:
                        restored = not (changed or restart or needs_jack) and self.rollback(
                            active, last_ready, "The sender did not confirm this profile before playback failed.")
                        self.report("Audio output failed. Restored the last working profile." if restored else
                                    "Audio output failed to start or stopped. Retrying.")
                    child = prime = instance = build = active = None
                    output = None
                    seen_output = False
                    missing_checks = 0
                if needs_jack:
                    self.report("Waiting for the Edge headset jack report" if jack is None else
                                "Waiting for headphones at the Edge jack")
                elif child:
                    active = state
                    prime.poll()
                    if output is True and prime.done:
                        self.process_reprime(active["settings"])
                        if not active["trial"] and recipe != last_ready:
                            packet = packet_snapshot(self.stats)
                            stamp = packet.get("sample_ms")
                            if (type(stamp) is int and 0 <= time.monotonic_ns() // 1_000_000 - stamp <= 2500
                                    and packet.get("stream") == prime.expected[0]
                                    and confirms_editable_settings(recipe, confirmed_settings(packet))):
                                last_ready = recipe
                                self.last_ready = controller, recipe
                    status = {True: "Output available", None: "Checking SteamOS audio output",
                              False: "Checking for the missing Edge output" if seen_output else "Starting audio output"}
                    self.report(status[output], active["settings"], ready=output is True, primed=prime.done,
                                sender_generation=active["sender_generation"], trial=active["trial"],
                                sender_instance=instance, sender_stream=prime.expected[0] if prime.expected else None,
                                sender_build=build, prime_status=prime.status)
                elif controller_unknown:
                    self.report("Could not verify the Bluetooth controller connection. Retrying.")
                elif now >= retry_at:
                    if (report, (269 if report == 0x34 else 397) * 8) not in reports:
                        if self.rollback(state, last_ready, "The Edge did not advertise the report this profile needs."):
                            self.report("Unsupported controller report. Restored the last working profile.")
                        else:
                            self.report("This Edge did not advertise the report required by this profile")
                        retry_at = now + 2
                        continue
                    if self.has_competitor():
                        self.report("Another DualSense audio service is running")
                        retry_at = now + 2
                        continue
                    try:
                        child, prime, instance, build = self.launch(device, address, recipe)
                    except OSError:
                        if not self.rollback(state, last_ready, "The audio service could not launch the sender."):
                            raise
                        self.report("Could not launch the sender. Restored the last working profile.")
                        retry_at = time.monotonic() + .25
                        continue
                    active = state
                    self.report("Starting audio output", recipe, sender_generation=active["sender_generation"],
                                trial=active["trial"], sender_instance=instance, sender_build=build,
                                prime_status=prime.status)
                    startup_deadline = time.monotonic() + 12
                    next_check = 0
        finally:
            try:
                if child:
                    self.report("Closing the audio stream")
                    stop_child(child)
            finally:
                os.close(reader)
                with self.lock:
                    self.observed_controller = None
                    self.observed_jack = None
                self.report("Checking controller connection")

    @staticmethod
    def has_competitor():
        return bool(sinks() & {SINK, SPEAKER, "ds5_edge_research_only", "dualsense-edge-headphones",
                               "DualSense BT Speaker"}) or known_competing_writer()

    def run(self):
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        lock = runtime / "dualsense-edge-audio-v0.lock"
        recovery = runtime / "dualsense-edge-audio-v0-recovery-required"
        with lock.open("a") as owned:
            while not self.stop.is_set():
                try:
                    fcntl.flock(owned, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    self.report("Another DualSense audio service holds the controller lock. Stop it to continue.")
                else:
                    # The research runners leave this marker if a sender could
                    # not be reaped. Check it with the shared lock held.
                    try:
                        recovery.lstat()
                    except FileNotFoundError:
                        break
                    except OSError:
                        self.report("Could not check the research sender recovery marker. Retrying.")
                    else:
                        self.report("A previous research sender requires cleanup checks before playback can start.")
                    fcntl.flock(owned, fcntl.LOCK_UN)
                self.stop.wait(2)
            while not self.stop.is_set():
                try:
                    selected, count, preferred, unknown = self.wanted_controller()
                    if selected:
                        self.run_connection(selected)
                    elif preferred is None and count > 1:
                        self.report("Multiple Edges connected. Choose a controller for audio.")
                    elif unknown:
                        self.report("Could not verify the Bluetooth controller connection. Retrying.")
                    elif preferred:
                        self.report("Waiting for the selected DualSense Edge")
                    else:
                        self.report("Waiting for a Bluetooth DualSense Edge")
                except PermissionError:
                    self.report("SteamOS did not grant this account access to the Edge")
                except CleanupUnconfirmed:
                    # Retain the sender lock. We cannot safely open a second writer.
                    self.report("The old sender could not be stopped. Restart the LowLatency user service.")
                    self.stop.wait()
                    return
                except (OSError, subprocess.SubprocessError, ValueError):
                    with self.lock:
                        self.discovery = ControllerDiscovery()
                    self.report("Waiting for the controller and SteamOS audio")
                self.stop.wait(2)


def main():
    from web import serve
    from packet_trace import PacketTrace
    from radio import ClassicScan

    # Only the release bundle includes the recorder together with its probe helper.
    sys.path.insert(0, str(ROOT / "harness"))
    from session import Harness
    from sweep import Sweep

    os.umask(0o077)
    runtime = Path(os.environ["XDG_RUNTIME_DIR"]) / "dualsense-edge-lowlatency"
    runtime.mkdir(mode=0o700, exist_ok=True)
    config = Settings()
    playback = Playback(config, runtime)
    trace = PacketTrace(playback)
    harness = Harness(playback, trace.generation)
    radio = ClassicScan(playback, harness, SINK, requested=config.scan_at_start)
    sweep = Sweep(config, playback, harness, radio)
    worker_failure = []

    def run_playback():
        try:
            playback.run()
            if not playback.stop.is_set():
                raise RuntimeError("The playback worker exited unexpectedly.")
        except Exception as error:
            worker_failure.append(error)
            playback.stop.set()

    worker = threading.Thread(target=run_playback, name="playback", daemon=True)
    radio_worker = threading.Thread(target=radio.run, name="classic-scan", daemon=True)
    packet_worker = threading.Thread(target=trace.run, name="packet-trace", daemon=True)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: playback.stop.set())

    def ready():
        if playback.stop.is_set():
            return
        worker.start()
        radio_worker.start()
        packet_worker.start()
        endpoint = os.environ.get("NOTIFY_SOCKET")
        if endpoint and not playback.stop.is_set():
            if endpoint.startswith("@"):
                endpoint = "\0" + endpoint[1:]
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notifier:
                notifier.sendto(b"READY=1", endpoint)

    try:
        serve(config, playback, harness, sweep, radio, trace, ready)
    finally:
        radio_deadline = time.monotonic() + 38
        playback.stop.set()
        sweep.close()
        harness.close()
        if packet_worker.ident is not None:
            packet_worker.join(timeout=1)
        if worker.ident is not None:
            worker.join(timeout=25)
        if radio_worker.ident is not None:
            radio_worker.join(timeout=max(0, radio_deadline - time.monotonic()))
    if worker_failure:
        raise RuntimeError("The LowLatency playback worker stopped.") from worker_failure[0]


if __name__ == "__main__":
    main()
