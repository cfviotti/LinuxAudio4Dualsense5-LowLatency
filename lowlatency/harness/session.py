"""One bounded Windows stereo capture and one explicitly routed two-jack probe."""

from collections import Counter, deque
from contextlib import ExitStack, contextmanager
import fcntl
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import time

from clock_alignment import deck_bounds
from clock_echo import capture as clock_capture
from graph import targets, verify_sender_output
from provenance import running_binary
from resample_stream import StereoResampler
from score import GAME_PHASES, continuity_screen, game_phase_windows
from sender_state import atomic_write
from settings import RevisionMismatch
from stimulus import ProbeSource
from wasapi_stream import MAX_CAPTURE_SECONDS, WasapiStream
from waveform import Matcher, normalize_options, probe, RATE, PERIOD, PRBS_ANALYSIS_FRAMES


DEFAULT = {"probe_route": "steam_default", "probe": "program", "level_db": -30, "window_ms": 500, "duration_s": 60}
CHOICES = {"probe_route": ("steam_default", "bluetooth", "usb"),
           "probe": ("program", "soft", "reference", "pilot", "prbs"),
           "level_db": (-34, -30, -26, -22), "window_ms": (250, 500, 750),
           "duration_s": (6, 30, 60, 180, 480, 488)}
ONE_PASS = {"probe": "prbs", "duration_s": 30, "scored_seconds": PRBS_ANALYSIS_FRAMES // RATE}
OUTPUT = "DualSense Edge headphones (BT-LL)"
CHART_LIMIT = 128 * 1024
ARCHIVE_LIMIT = 16 * 1024 * 1024
STANDALONE_ACTIVE = {"starting", "waiting", "measuring", "stopping"}
TIMING_BASIS = "Common ADC positions and, where aligned, bounded Deck and Windows clocks."


class SweepUnconfirmed(ValueError):
    """Probe audio could not be bound to one verified sender configuration."""


class RecorderBusy(ValueError):
    """A different capture owns the probe and recorder."""


def runtime_file(name, flags):
    path = Path(os.environ["XDG_RUNTIME_DIR"]) / name
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise OSError("The recorder runtime file has unexpected permissions.")
    except BaseException:
        os.close(fd)
        raise
    return fd


def acquire_rig():
    fd = runtime_file("edge-paired-pcm.lock", os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        os.close(fd)
        raise
    return fd


def standalone_chart(active, local_at):
    try:
        with os.fdopen(runtime_file("edge-paired-chart.json", os.O_RDONLY), "rb") as stream:
            payload = stream.read(CHART_LIMIT + 1)
        feed = json.loads(payload) if len(payload) <= CHART_LIMIT else None
        if not isinstance(feed, dict) or feed.get("external_capture") is not True:
            return None
        state = feed.get("state")
        written = feed.get("written_ms")
        if not isinstance(state, str) or type(written) is not int or written < local_at:
            return None
        age = time.monotonic_ns() // 1_000_000 - written
        if active and (state not in STANDALONE_ACTIVE or not 0 <= age <= 3500):
            return None
        if not active and (state not in {"idle", "error"} or not 0 <= age <= 600_000):
            return None
        samples = feed.get("samples")
        if not isinstance(samples, list):
            return None
    except (OSError, ValueError, RecursionError):
        return None

    readings = []
    for row in samples[-240:]:
        if not isinstance(row, dict) or type(row.get("time")) is not int:
            continue
        stamp = row["time"]
        if not 0 <= stamp <= 9_999_999_999_999 or (readings and stamp <= readings[-1][0]):
            continue
        reading = {}
        for key in ("deck_ms", "edge_ms", "delay_ms", "uncertainty_ms"):
            value = row.get(key)
            if key == "delay_ms" and value is None:
                value = row.get("delta_ms")
            if type(value) in (int, float) and -500 <= value <= 500:
                if key == "delay_ms" or value >= 0:
                    reading[key] = value
        epoch = row.get("epoch")
        if type(epoch) is int and 0 <= epoch <= 2**31 - 1:
            reading["epoch"] = epoch
        readings.append((stamp, reading))
    rows = [{"t_s": (stamp - readings[0][0]) / 1000, **row} for stamp, row in readings]
    return state, rows


def recorder_path():
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return home / "dualsense-edge-lowlatency" / "recorder.json"


def validate_recorder(value):
    if not isinstance(value, dict) or value.keys() != {"ssh_host", "line_in"}:
        raise ValueError("The recorder configuration needs ssh_host and line_in.")
    host, endpoint = value["ssh_host"], value["line_in"]
    if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}", host):
        raise ValueError("Use the SSH host alias from your OpenSSH configuration.")
    if (not isinstance(endpoint, str) or not endpoint.strip() or len(endpoint) > 240
            or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in endpoint)):
        raise ValueError("Enter the exact name of the Windows Line In endpoint.")
    return value


def recorder_status():
    path = recorder_path()
    linked = path.is_symlink()
    state = {"settings": None, "revision": None, "message": ""}
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                return state | {"message": "The recorder configuration needs to be an ordinary JSON file."}
            raw = file.read(2049)
    except FileNotFoundError:
        if linked:
            return state | {"message": "The recorder configuration link has no destination file."}
        return state | {"revision": "missing", "message": "Set up a Windows recorder in Harness."}
    except OSError:
        return state | {"message": "SteamOS could not read the recorder configuration."}
    if len(raw) > 2048:
        return state | {"message": "The recorder configuration exceeds 2 KiB. Update the file on the Deck."}
    if not linked:
        state["revision"] = sha256(raw).hexdigest()
    try:
        value = json.loads(raw)
    except ValueError:
        return state | {"message": "The recorder configuration needs valid JSON."}
    try:
        state["settings"] = validate_recorder(value)
    except ValueError as error:
        return state | {"message": str(error)}
    state["message"] = ("Edit the linked configuration file on the Deck."
                        if linked else "Saved on the Deck. SSH and Line In are checked when a probe starts.")
    return state


def save_recorder(payload):
    if not isinstance(payload, dict) or payload.keys() != {"settings", "revision"}:
        raise ValueError("Include the recorder fields and their current revision.")
    value = validate_recorder(payload["settings"])
    data = json.dumps(value, indent=2) + "\n"
    if len(data) > 2048:
        raise ValueError("The recorder configuration exceeds 2 KiB.")
    status = recorder_status()
    if status["revision"] is None:
        raise RevisionMismatch("Update the recorder configuration file directly on the Deck.")
    if payload["revision"] != status["revision"]:
        raise RevisionMismatch("The recorder configuration changed. Reload the saved fields before editing.")
    path = recorder_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic_write(path, data)
    return recorder_status()


def recorder():
    status = recorder_status()
    if status["settings"] is None:
        raise ValueError(status["message"])
    host, endpoint = (status["settings"][key] for key in ("ssh_host", "line_in"))
    ssh = ["/usr/bin/ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=3", "-o", "ServerAliveCountMax=2", host]
    return ssh, endpoint


def capture_settings(value):
    if not isinstance(value, dict) or value.keys() - DEFAULT.keys():
        raise ValueError("Unknown measurement settings.")
    settings = DEFAULT | value
    if any(type(settings[key]) is not type(DEFAULT[key]) or settings[key] not in choices
           for key, choices in CHOICES.items()):
        raise ValueError("Choose a supported probe output, sound, level, window and duration.")
    if settings["probe"] == ONE_PASS["probe"] and settings["duration_s"] != ONE_PASS["duration_s"]:
        raise ValueError(f"Use the {ONE_PASS['duration_s']}-second capture for the one-pass probe.")
    return settings


def quantiles(values):
    if not values:
        return None
    values.sort()
    return {"median_ms": round(median(values), 2),
            "p90_ms": values[round(.9 * (len(values) - 1))], "count": len(values)}


def window_summary(rows):
    rejections = Counter()
    input_flags = {"edge": Counter(), "deck": Counter()}
    for row in rows:
        if row.get("delay_ms") is None:
            rejections[row.get("reason") or "unavailable"] += 1
        for branch, flags in input_flags.items():
            status = row.get(branch + "_match_status")
            if status and status != "matched":
                flags[status] += 1
    return {key: quantiles([row[key] for row in rows if row.get(key) is not None])
            for key in ("deck_ms", "edge_ms", "delay_ms")} | {
        "windows": len(rows),
        "flagged_edge_only_windows": sum(row.get("edge_only", False) for row in rows),
        "pair_rejections": dict(rejections),
        "input_flags": {branch: dict(flags) for branch, flags in input_flags.items()},
    }


def game_phase_readback(rows, markers):
    return [{"phase": phase, "start_s": round(start / RATE, 3), **window_summary(selected)}
            for phase, start, _, selected in game_phase_windows(rows, markers)]


def window_readback(rows, markers):
    # Keep only chartable scalar measurements in the real-time API.
    fields = ("t_s", "deck_ms", "edge_ms", "delay_ms", "uncertainty_ms", "edge_only", "epoch")
    samples = [{key: row[key] for key in fields if key in row} for row in rows[-480:]]
    latest = ({key: rows[-1].get(key) for key in ("t_s", "reason", "edge_db", "deck_db", "edge_match",
                                                "deck_match", "edge_match_status", "deck_match_status",
                                                "edge_only")} if rows else None)
    return {"summary": window_summary(rows), "samples": samples, "latest_window": latest,
            "game_phases": game_phase_readback(rows, markers)}


def host_bounds(qpc, echoes):
    if qpc is None:
        return None
    try:
        lo, hi = deck_bounds(qpc, echoes, relative_drift_ppm=200, stamp_error_ns=70_000)
    except ValueError:
        return None
    return (lo, hi) if hi - lo <= 10_000_000 else None


def elapsed(qpc, release, echoes):
    bounds = host_bounds(qpc, echoes)
    if bounds is None:
        return None
    lo, hi = bounds
    if not 0 <= lo - release <= hi - release <= 300_000_000:
        return None
    return round((lo + hi - 2 * release) / 2e6, 2), round((hi - lo) / 2e6, 2)


def extend_edge_events(sample, start, window, adc_time, echoes):
    """Locate waveform candidates on the host clock when the onset is bounded."""
    timings = []
    for index, event in enumerate(sample.get("gap_comparison", {}).get("edge_events", ())):
        offset = round(event["offset_ms"] * RATE / 1000)
        if 0 <= offset < window and (bounds := host_bounds(adc_time(start + offset), echoes)) is not None:
            timings.append({"edge_event_index": index, "onset_deck_ns": bounds})
    if timings:
        sample["edge_event_timing"] = timings
    return bool(timings)


def extend_sample(sample, start, window, adc_time, source, echoes, period):
    """Add jack timestamps when clock alignment supports them."""
    anchor = sample["anchor"]
    deck_phase = anchor["deck_phase"]
    if deck_phase is None or anchor["edge_phase"] is None:
        return False
    lag = round(sample["delay_ms"] * RATE / 1000)
    if abs(lag) * 2 >= window:
        return False
    center = window // 2
    deck_qpc = adc_time(start + center)
    edge_qpc = adc_time(start + center + lag)
    if deck_qpc is None or edge_qpc is None:
        return False
    phase = (deck_phase + center) % period
    for release in source.releases(phase * 6):
        deck = elapsed(deck_qpc, release, echoes)
        edge = elapsed(edge_qpc, release, echoes)
        if deck is not None and edge is not None:
            sample.update(deck_ms=deck[0], edge_ms=edge[0], uncertainty_ms=max(deck[1], edge[1]))
            return True
    return False


class Harness:
    def __init__(self, playback, host_clock_generation):
        self.playback = playback
        self.host_clock_generation = host_clock_generation
        self.lock = Lock()
        self.cancel = Event()
        self.worker = None
        # Keep up to the recorder's frame cap at the shortest (125 ms) hop.
        self.samples = deque(maxlen=(MAX_CAPTURE_SECONDS + 1) * 8)
        self.window_revision = 0
        self.cached_readback = None
        self.continuity = None
        self.other_playback = None
        self.source_geometry = None
        self.state = "idle"
        self.message = "Ready for a two-jack measurement"
        self.settings = DEFAULT.copy()
        self.route = None
        self.page_scan_timing = None
        self.recording_id = None
        self.sweep_arm = None
        self.first_context = None
        self.last_observation = None
        self.context = deque(maxlen=128)
        self.game_markers = []
        self.input_rate = None
        self.probe_hash = None
        self.probe_build = None
        self.recorder_source_hash = None
        self.capture_fd = None
        self.sweep_fd = None
        self.local_at = -1
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.archive = base / "dualsense-edge-lowlatency" / "latest-capture.windows.json"
        self.completed_archive = self.archive.with_name("latest-completed-capture.windows.json")
        self.archive_ids = {}
        self.archive_error = False

    @staticmethod
    @contextmanager
    def _archive_file(path):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(file.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or not 0 < info.st_size <= ARCHIVE_LIMIT):
                raise ValueError("The saved capture file is unavailable.")
            yield file, info

    def archive_recording_id(self, path):
        try:
            with self._archive_file(path) as (file, info):
                # A new archive replaces the old inode. Avoid decoding its
                # full window list again on each panel poll.
                identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
                with self.lock:
                    cached = self.archive_ids.get(path)
                if cached is not None and cached[0] == identity:
                    return cached[1]
                try:
                    saved = json.loads(file.read(ARCHIVE_LIMIT + 1))
                except (ValueError, RecursionError):
                    saved = None
                recording = saved.get("recording") if isinstance(saved, dict) else None
                if not isinstance(recording, str) or not re.fullmatch(r"[a-f0-9]{16}", recording):
                    recording = None
                with self.lock:
                    self.archive_ids[path] = identity, recording
                return recording
        except (OSError, ValueError):
            return None

    def archived_windows(self, *, recording=None, completed=False):
        path = self.completed_archive if completed else self.archive
        with self._archive_file(path) as (file, info):
            raw = file.read(ARCHIVE_LIMIT + 1)
            if len(raw) != info.st_size:
                raise ValueError("The saved capture file is unavailable.")
        if recording is not None:
            saved = json.loads(raw)
            if not isinstance(saved, dict) or saved.get("recording") != recording:
                raise RecorderBusy("That recording is no longer available at this download address.")
        return raw

    def retain_windows(self, state):
        metadata = self.window_metadata()
        if metadata is None:
            return
        metadata["state"] = state
        data = (json.dumps(metadata, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")
        if len(data) > ARCHIVE_LIMIT:
            raise OSError("The capture exceeds the saved window data limit.")
        self.archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if state == "idle":
            atomic_write(self.completed_archive, data)
            # Keep one payload when the completed capture is also the latest.
            with TemporaryDirectory(dir=self.archive.parent) as directory:
                link = Path(directory) / self.archive.name
                os.link(self.completed_archive, link)
                link.replace(self.archive)
        else:
            atomic_write(self.archive, data)

    def _rig_for_panel(self):
        try:
            return acquire_rig()
        except BlockingIOError as error:
            raise RecorderBusy("A standalone capture owns the recorder.") from error

    def external_capture_active(self):
        with self.lock:
            if self.capture_fd is not None or self.sweep_fd is not None:
                return False
            try:
                os.close(self._rig_for_panel())
            except (RecorderBusy, OSError):
                return True
            return False

    @contextmanager
    def control(self):
        with self.lock:
            fd = None if self.capture_fd is not None or self.sweep_fd is not None else self._rig_for_panel()
            try:
                yield
            finally:
                if fd is not None:
                    os.close(fd)

    def reserve_sweep(self):
        with self.lock:
            if self.capture_fd is not None or self.sweep_fd is not None:
                raise RecorderBusy("The panel already owns the recorder.")
            self.sweep_fd = self._rig_for_panel()
            return self.sweep_fd

    def release_sweep(self, reservation):
        with self.lock:
            os.close(reservation)
            self.sweep_fd = None

    def start(self, options, *, scan_readback, expected_profile=None, reservation=None, endpoint=None,
              sweep_arm=None, page_timing=None):
        settings = capture_settings(options)
        if endpoint is None:
            endpoint = recorder()
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError("The harness is already running.")
            if self.sweep_fd != reservation:
                raise RecorderBusy("The sweep owns the recorder.")
            self.capture_fd = self._rig_for_panel() if reservation is None else os.dup(reservation)
            self.local_at = time.monotonic_ns() // 1_000_000
            self.samples.clear()
            self.window_revision += 1
            self.cached_readback = None
            self.continuity = None
            self.other_playback = None
            self.source_geometry = None
            if expected_profile is None:
                self.archive_error = False
            self.context.clear()
            self.game_markers.clear()
            self.route = None
            self.page_scan_timing = None
            self.recording_id = secrets.token_hex(8)
            self.sweep_arm = sweep_arm
            self.first_context = None
            self.last_observation = None
            self.input_rate = None
            self.probe_hash = None
            self.probe_build = None
            self.recorder_source_hash = None
            self.cancel.clear()
            self.settings = settings
            self.state = "starting"
            self.message = "Connecting to Windows Line In"
            self.worker = Thread(target=self._run,
                                 args=(settings, endpoint, scan_readback, expected_profile, page_timing), daemon=True)
            try:
                self.worker.start()
            except BaseException:
                os.close(self.capture_fd)
                self.capture_fd = None
                self.worker = None
                self.state = "error"
                self.message = "Could not start the recorder worker."
                raise

    def stop(self, *, recording=None):
        with self.lock:
            if recording is not None and recording != self.recording_id:
                raise RecorderBusy("The measurement changed. Review the current chart before stopping it.")
            if self.state in STANDALONE_ACTIVE and self.worker and self.worker.is_alive():
                self.cancel.set()
                self.state = "stopping"
                self.message = "Stopping the probe and Windows recorder"

    def mark_game_phase(self, recording, phase):
        if phase not in GAME_PHASES[1:]:
            raise ValueError("Choose game running or after game.")
        with self.lock:
            if recording != self.recording_id:
                raise RecorderBusy("The capture changed. Check the current chart before marking a phase.")
            if self.sweep_fd is not None or self.state not in ("waiting", "measuring") or not self.samples:
                raise RecorderBusy("Wait for a local manual capture with at least one window.")
            if phase in (marker["phase"] for marker in self.game_markers):
                raise RecorderBusy("That phase was already marked in this recording.")
            if phase != GAME_PHASES[len(self.game_markers) + 1]:
                raise ValueError("Mark the game as running before marking it closed.")
            frame = self.samples[-1]["anchor"]["adc_frame_end"]
            if self.game_markers and frame <= self.game_markers[-1]["adc_frame"]:
                raise RecorderBusy("Wait for another measurement window before marking a new phase.")
            marker = {"phase": phase, "adc_frame": frame, "t_s": round(frame / RATE, 3)}
            self.game_markers.append(marker)
            self.window_revision += 1
            return marker

    def close(self):
        self.stop()
        if self.worker:
            self.worker.join(timeout=26)

    def wait(self, timeout):
        if self.worker:
            self.worker.join(timeout=timeout)
        return not self.worker or not self.worker.is_alive()

    def _capture_format(self):
        return {"input_sample_rate": self.input_rate, "analysis_rate": RATE,
                "source_pcm_sha256": self.probe_hash,
                "probe_build": self.probe_build, "recorder_source_sha256": self.recorder_source_hash,
                "recorder_mode": "wasapi_shared" if self.input_rate is not None else None,
                "timing_basis": TIMING_BASIS,
                "duration_seconds": (ONE_PASS["scored_seconds"] if self.settings["probe"] == ONE_PASS["probe"]
                                     else self.settings["duration_s"])}

    def status(self):
        with self.lock:
            revision = self.window_revision
            cached = self.cached_readback
            snapshot = None if cached is not None and cached[0] == revision else [row.copy() for row in self.samples]
            state, message, route, settings = self.state, self.message, self.route, self.settings
            recording_id = self.recording_id
            page_scan_timing = self.page_scan_timing
            game_markers = list(self.game_markers)
            sweep_arm = self.sweep_arm
            continuity = self.continuity
            other_playback = self.other_playback
            source_geometry = self.source_geometry
            archive_error = self.archive_error
            context = {"first": self.first_context, "latest": self.context[-1] if self.context else None}
            observation = self.last_observation
            capture_format = self._capture_format()
        setup = recorder_status()
        if snapshot is None:
            readback = cached[1]
        else:
            readback = window_readback(snapshot, game_markers)
            with self.lock:
                if self.window_revision == revision:
                    self.cached_readback = revision, readback
        summary = readback["summary"] if continuity is None else readback["summary"] | {"continuity": continuity}
        archive = self.archive_recording_id(self.archive)
        completed = self.archive_recording_id(self.completed_archive)
        return {"state": state, "message": message, "available": setup["settings"] is not None,
                "recorder": setup, "route": route,
                "settings": settings, **readback, "summary": summary, "id": recording_id,
                "game_markers": game_markers,
                "sweep_arm": sweep_arm, "page_scan_timing": page_scan_timing,
                "other_playback": other_playback, "source_geometry": source_geometry,
                "archive_available": archive is not None, "archive_error": archive_error,
                "archive_recording_id": archive, "completed_archive_recording_id": completed,
                "distinct_completed_archive": completed is not None and completed != archive,
                "sender_at_start": context["first"]["sender"] if context["first"] else None,
                "last_sender_observation": observation, "capture_format": capture_format,
                "context": context}

    def panel_status(self):
        local = self.status()
        with self.lock:
            local_at, reserved = self.local_at, self.sweep_fd is not None
        if reserved:
            return local | {"sweep_owned": True}
        if local["state"] in STANDALONE_ACTIVE:
            return local
        active = self.external_capture_active()
        feed = standalone_chart(active, local_at)
        if not active and feed is None:
            return local
        state, rows = feed or ("waiting", [])
        messages = {"waiting": "Waiting for current readings from the standalone recorder.",
                    "idle": "Standalone capture finished. Showing its recent readings.",
                    "error": "The standalone recorder reported an error. Showing any recent readings."}
        summary = {key: quantiles([row[key] for row in rows if key in row])
                   for key in ("deck_ms", "edge_ms", "delay_ms")}
        return {"state": state, "message": messages.get(state, "Following the standalone recorder."),
                "available": local["available"], "recorder": local["recorder"], "external": True,
                "archive_available": local["archive_available"],
                "archive_recording_id": local["archive_recording_id"],
                "completed_archive_recording_id": local["completed_archive_recording_id"],
                "distinct_completed_archive": local["distinct_completed_archive"],
                "summary": summary | {"windows": len(rows)}, "samples": rows, "context": {}}

    def window_metadata(self, *, recording=None, reservation=None):
        with self.lock:
            if self.sweep_fd != reservation:
                raise RecorderBusy("Use the Sweeps page to save data from a sweep capture.")
            if recording is not None and recording != self.recording_id:
                raise RecorderBusy("The measurement changed. Review the current chart before saving window data.")
            if not self.samples:
                return None
            context = list(self.context)
            truncated = bool(context and context[0]["id"] > 1)
            if truncated:
                context.insert(0, self.first_context)
            return {"recording": self.recording_id, "route": self.route, "state": self.state,
                    "host_clock_generation": self.host_clock_generation,
                    "sweep_arm": self.sweep_arm, "page_scan_timing": self.page_scan_timing,
                    "game_markers": list(self.game_markers),
                    "game_phases": game_phase_readback(self.samples, self.game_markers),
                    "capture_settings": self.settings.copy(), **self._capture_format(),
                    "sender_at_start": self.first_context["sender"] if self.first_context else None,
                    "last_sender_observation": self.last_observation,
                    "other_playback": self.other_playback, "source_geometry": self.source_geometry,
                    "capture_context": context, "capture_context_truncated": truncated,
                    "windows": [row.copy() for row in self.samples]}

    def _set_state(self, state, message):
        with self.lock:
            if self.state != "stopping" or state not in STANDALONE_ACTIVE:
                self.state, self.message = state, message

    def _observe_context(self, sender, scan, elapsed_s, input_boundary):
        with self.lock:
            previous = self.context[-1] if self.context else None
            audited = {"sender": sender, **scan}
            latest = {"host_elapsed_s": round(elapsed_s, 3), **audited}
            if previous is None or any(previous[key] != value for key, value in audited.items()):
                current = {"id": 1 if previous is None else previous["id"] + 1,
                           "observed_after_adc_frame": input_boundary, **latest}
                self.context.append(current)
                if previous is None:
                    self.first_context = current
            context_id = self.context[-1]["id"]
            self.last_observation = {"id": context_id, **latest}
            return context_id

    def _check_bluetooth_output(self, rows, *, name, instance):
        if self.playback.headphone_instance() != instance:
            raise RuntimeError("The Edge headphone connection changed. Any captured windows are retained.")
        verify_sender_output(rows, name, instance)

    def _run(self, settings, endpoint, scan_readback, expected_profile, page_timing):
        state, message = "error", "The measurement ended unexpectedly."
        try:
            if self.cancel.is_set():
                raise InterruptedError("Capture cancelled before setup.")
            instance = self.playback.headphone_instance()
            wired, output = targets(OUTPUT, route=settings["probe_route"], sender_instance=instance)
            check_output = (partial(self._check_bluetooth_output, name=output, instance=instance)
                            if output == OUTPUT else None)
            with self.lock:
                self.route = "Bluetooth" if output == OUTPUT else "Native USB"
            if self.route == "Bluetooth" and page_timing is not None and not self.cancel.is_set():
                observed = page_timing()
                with self.lock:
                    self.page_scan_timing = observed
            scratch = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "dualsense-edge-lowlatency"
            scratch.mkdir(mode=0o700, exist_ok=True)
            with TemporaryDirectory(prefix="harness-", dir=scratch) as work:
                self._collect(settings, endpoint, wired, output, Path(work), scan_readback, expected_profile, check_output)
            state = "idle"
            with self.lock:
                matched = any(row["delay_ms"] is not None for row in self.samples)
                analyzed = bool(self.samples)
            if matched:
                message = "Measurement complete. The chart retains the results."
            elif analyzed:
                message = "Capture finished with no paired delay readings. Check the input results below."
            else:
                message = "Capture finished before a probe window could be analyzed."
        except InterruptedError as error:
            if self.cancel.is_set():
                state, message = "cancelled", "Measurement stopped. Any captured windows are retained."
            else:
                message = str(error)
        except SweepUnconfirmed as error:
            state, message = "unconfirmed", str(error)
        except (OSError, ValueError, RuntimeError, EOFError, subprocess.SubprocessError) as error:
            message = "A local audio graph command failed." if isinstance(error, subprocess.SubprocessError) else str(error)
        finally:
            if expected_profile is None:
                self._set_state("stopping", "Saving captured windows")
                try:
                    self.retain_windows(state)
                except (OSError, ValueError):
                    with self.lock:
                        self.archive_error = True
            with self.lock:
                try:
                    if settings["probe"] in ("program", "reference") and self.samples:
                        self.continuity = continuity_screen(self.samples)
                finally:
                    self.state, self.message = state, message or "The timed capture stopped."
                    self.local_at = time.monotonic_ns() // 1_000_000
                    os.close(self.capture_fd)
                    self.capture_fd = None

    def _collect(self, settings, endpoint, wired, output, work, scan_readback, expected_profile, check_output):
        ssh, friendly_name = endpoint
        seconds = settings["duration_s"] + 12
        echoes, pending, spans = deque(maxlen=20), deque(maxlen=100), deque()
        clock_cancel = Event()

        def collect_clock():
            try:
                clock_capture(ssh, seconds, on_echo=echoes.append, cancel=clock_cancel, live=True)
            except (OSError, ValueError, RuntimeError, EOFError, subprocess.SubprocessError):
                # A missing alignment leaves the common-ADC relative result usable.
                return

        def qpc_at(index):
            for span in reversed(spans):
                if span.output_start <= index < span.output_end:
                    return (round(span.qpc_start_100ns * 100)
                            + (index - span.output_start) * 125_000) if span.timing_valid else None
            return None

        clock = Thread(target=collect_clock, daemon=True)
        mode = settings["probe"]
        deck, edge, pcm = probe(normalize_options({k: settings[k] for k in ("probe", "level_db")}))
        window = RATE * settings["window_ms"] // 1000
        matcher = Matcher(deck, edge, window, window // 2, pilot=mode == "pilot",
                          linear_frames=PRBS_ANALYSIS_FRAMES if mode == "prbs" else None)
        with ExitStack() as stack:
            stack.callback(matcher.close)
            with ExitStack() as preparation:
                # Link and verify the source while it still emits silence.
                source = preparation.enter_context(ProbeSource(
                    pcm, output=work, cancel=self.cancel, wired_sink=wired, edge_sink=output,
                    repeat=mode != "prbs", graph_check=check_output))
                build = running_binary(source.proc, "continuous-probe", self.playback.manifest,
                                       self.playback.manifest_sha256)
                clock.start()
                stack.callback(clock.join, timeout=8)
                stack.callback(clock_cancel.set)
                capture = stack.enter_context(WasapiStream(ssh, friendly_name, seconds, self.cancel))
                converted = stack.enter_context(StereoResampler(capture.format.rate))
                # After arming, stop playback before waiting on recorder cleanup.
                stack.enter_context(preparation.pop_all())
            with self.lock:
                self.input_rate = capture.format.rate
                self.probe_hash = sha256(pcm).hexdigest()
                self.recorder_source_hash = capture.source_sha256
                self.probe_build = build
            source.arm()
            self._set_state("waiting", "Matching both headphone outputs")
            self._consume(capture, converted, source, matcher, mode, settings,
                          echoes, pending, spans, qpc_at, scan_readback, expected_profile)

    def _consume(self, capture, converted, source, matcher, mode, settings,
                 echoes, pending, spans, qpc_at, scan_readback, expected_profile):
        began = time.monotonic()
        next_route = began
        waiting = bytearray()
        first = 0
        identity = None
        confirmed = expected_profile is None
        context_id = None
        context_start_frame = 0
        scan_at_start = None
        next_sender = began
        continuity = 0
        capture_id = secrets.token_hex(8)
        timeout = 16.5 if mode == "prbs" else settings["duration_s"]
        deadline = began + timeout
        for packet in capture:
            now = time.monotonic()
            if self.cancel.is_set():
                raise InterruptedError("Capture stopped.")
            if now >= deadline:
                if not confirmed:
                    raise SweepUnconfirmed("The sender did not confirm this sweep profile before the capture ended.")
                if self.route == "Bluetooth":
                    source.check_links()
                return
            if now >= next_route:
                counts = source.check_links()
                geometry = source.observed_geometry()
                with self.lock:
                    previous = self.other_playback["peak"] if self.other_playback else counts
                    self.other_playback = {"latest": counts,
                                           "peak": {branch: max(count, previous[branch]) for branch, count in counts.items()},
                                           "host_elapsed_s": round(now - began, 3)}
                    self.source_geometry = geometry
                next_route = now + .8
            marker = identity
            if self.route == "Bluetooth" and now >= next_sender:
                tx, sender = self.playback.capture_readback()
                marker = (sender["launch"] if sender else None, tx.get("stream"), tx.get("fe"),
                          tx.get("reprime_resumed"))
                next_sender = now + .125
                scan = scan_readback()
                previous_context = context_id
                # Keep PCM received before this observation out of windows
                # attributed to the newly sampled sender and scan settings.
                input_boundary = (
                    (packet.first_frame + packet.frames) * RATE + converted.input_rate - 1
                ) // converted.input_rate
                if expected_profile is not None:
                    readback = self.playback.sweep_readback(tx, expected_profile, sender)
                    if confirmed:
                        context_id = self._observe_context(sender, scan, now - began, input_boundary)
                        if readback is None or marker != identity:
                            raise SweepUnconfirmed("Sender readback changed during this arm.")
                        if scan != scan_at_start:
                            raise SweepUnconfirmed("The observed Classic page scan state changed during this arm.")
                    elif readback is None:
                        if now - began >= 6:
                            raise SweepUnconfirmed("The sender did not confirm this profile after six seconds of probe audio.")
                    else:
                        confirmed = True
                        identity, scan_at_start = marker, scan
                        context_id = self._observe_context(sender, scan, now - began, input_boundary)
                        context_start_frame = input_boundary
                        if mode != "prbs":
                            deadline = now + timeout
                        converted.push(packet)
                        continue
                else:
                    context_id = self._observe_context(sender, scan, now - began, input_boundary)
                if context_id != previous_context:
                    context_start_frame = input_boundary
            if not confirmed:
                self._set_state("waiting", "Waiting for sender settings and start-up re-prime")
                converted.push(packet)
                continue
            if identity is not None and marker != identity:
                matcher.reset_tracking()
                pending.clear()
                waiting.clear()
                continuity += 1
            identity = marker
            segment = converted.push(packet)
            spans.extend(segment.spans)
            while spans and spans[0].output_end < segment.output_start - 5 * RATE:
                spans.popleft()
            if not waiting:
                first = segment.output_start
            waiting.extend(segment.pcm)
            while len(waiting) >= matcher.window * 4:
                queued = len(waiting) // 4 - matcher.window
                at_ms = time.time_ns() // 1_000_000 - queued * 1000 // RATE
                sample, message = matcher.read(waiting[:matcher.window * 4], at_ms=at_ms, timing_anchor=True,
                                               waveform_integrity=mode in ("program", "reference"))
                sample["t_s"] = round((first + matcher.window) / RATE, 3)
                sample["window_frames"] = matcher.window
                sample["epoch"] = continuity
                if context_id is not None and first >= context_start_frame:
                    sample["capture_context_id"] = context_id
                elif context_id is not None:
                    sample["capture_context_boundary"] = True
                sample["anchor"].update(capture_id=capture_id, adc_frame_end=first + matcher.window,
                                        probe_revision=0, continuity=continuity)
                sample["edge_only"] = any(row.get("classification") == "edge_only"
                                          for row in sample.get("gap_comparison", {}).get("edge_events", ()))
                with self.lock:
                    self.samples.append(sample)
                    self.window_revision += 1
                    if self.state != "stopping":
                        self.state = "measuring" if sample["delay_ms"] is not None else "waiting"
                        self.message = message
                if sample["delay_ms"] is not None or sample.get("gap_comparison", {}).get("edge_events"):
                    pending.append((sample, first, now))
                del waiting[:matcher.hop * 4]
                first += matcher.hop
            current_echoes = tuple(echoes)
            while pending and now - pending[0][2] >= 1.1:
                sample, start, _ = pending.popleft()
                if len(current_echoes) >= 2:
                    with self.lock:
                        changed = extend_edge_events(sample, start, matcher.window, qpc_at, current_echoes)
                        if sample["delay_ms"] is not None and extend_sample(
                                sample, start, matcher.window, qpc_at, source, current_echoes,
                                matcher.linear_frames or PERIOD):
                            changed = True
                        if changed:
                            self.window_revision += 1
        if self.cancel.is_set():
            raise InterruptedError("Capture stopped.")
        raise ValueError("The recorder ended before the requested measurement completed.")
