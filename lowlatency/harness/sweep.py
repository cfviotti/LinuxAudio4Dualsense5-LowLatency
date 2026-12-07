"""Measure temporary playback profiles through the same two-jack harness."""

from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
from hashlib import sha256
from heapq import nlargest
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time

from sender_state import atomic_write
from session import RecorderBusy, capture_settings, recorder
from settings import FIELDS, SCHEMA, RevisionMismatch, editable, validate


MAX_ARMS = 256
VISIBLE_RESULTS = 50
VISIBLE_RUNS = 25
MAX_RECEIPT = 2 * 1024 * 1024
MAX_WINDOW_EXPORT = 8 * 1024 * 1024
RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
SAVED_STATUSES = {"finished", "cancelled", "error", "interrupted"}
INTERRUPTED_MESSAGE = "The sweep was interrupted. Showing the saved measurements."


def finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Invalid sweep measurement.")
    return number


def valid_saved_arm(row, number):
    if (not isinstance(row, dict) or type(row.get("number")) is not int or row["number"] != number
            or not all(isinstance(row.get(key), dict) for key in ("profile", "changes", "capture"))
            or any(type(value) not in (str, int, bool) for value in row["changes"].values())):
        return False
    capture = row["capture"]
    if not isinstance(capture.get("state"), str):
        return False
    if "window_export" in capture and not valid_window_export(capture["window_export"]):
        return False
    for key in ("summary", "observed_summary"):
        summary = capture.get(key)
        if summary is None:
            continue
        if not isinstance(summary, dict):
            return False
        continuity = summary.get("continuity")
        if continuity is not None and (not isinstance(continuity, dict)
                                       or type(continuity.get("assessed_seconds")) not in (int, float)):
            return False
    return True


def valid_window_export(value):
    return (isinstance(value, dict) and type(value.get("bytes")) is int
            and 0 < value["bytes"] <= MAX_WINDOW_EXPORT and type(value.get("windows")) is int
            and value["windows"] > 0 and isinstance(value.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", value["sha256"]) is not None)


def windows_filename(run, arm):
    return f"{run}-arm-{arm:03d}.windows.json.gz"


def save_receipt(path, receipt):
    data = json.dumps(receipt, separators=(",", ":")) + "\n"
    if len(data) > MAX_RECEIPT:
        raise OSError("The sweep receipt exceeded its storage limit.")
    atomic_write(path, data)


def saved_details(receipt):
    if not isinstance(receipt, dict):
        raise ValueError("Invalid sweep receipt.")
    rows = receipt.get("arms")
    request = receipt.get("plan")
    variants = receipt.get("planned_variants")
    if not isinstance(rows, list) or len(rows) > MAX_ARMS or (not rows and request is None):
        raise ValueError("Invalid sweep arms.")
    if not all(valid_saved_arm(row, number) for number, row in enumerate(rows, 1)):
        raise ValueError("Invalid sweep arm metadata.")
    total = receipt.get("total", len(rows))
    design = receipt.get("design", "grid")
    message = receipt.get("message")
    status = receipt.get("status")
    if (type(total) is not int or not max(1, len(rows)) <= total <= MAX_ARMS or design not in ("grid", "ordered")
            or message is not None and (not isinstance(message, str) or len(message) > 4096)
            or status is not None and (not isinstance(status, str) or status not in SAVED_STATUSES)):
        raise ValueError("Invalid sweep receipt metadata.")
    if request is not None:
        if (not isinstance(request, dict) or not isinstance(request.get("base"), dict)
                or not isinstance(variants, list) or len(variants) != total - 1
                or any(not isinstance(variant, dict) for variant in variants)):
            raise ValueError("Invalid saved sweep plan.")
    if not message:
        status, message = "interrupted", INTERRUPTED_MESSAGE
    elif status is None:
        # Older receipts only recorded a final message, and earlier versions only wrote checkpoints.
        if message.startswith("Sweep cancelled."):
            status = "cancelled"
        elif message.startswith(("Sweep stopped after", "Could not save")):
            status = "error"
        elif message.startswith("Sweep finished.") and len(rows) == total:
            status = "finished"
        else:
            status, message = "interrupted", INTERRUPTED_MESSAGE
    if status == "finished" and len(rows) != total:
        raise ValueError("Incomplete sweep marked as finished.")
    capture = receipt.get("capture_settings")
    restart_each = receipt.get("restart_each")
    profile_schema = receipt.get("profile_schema")
    return {"design": design, "total": total, "message": message, "status": status,
            "capture_settings": capture if isinstance(capture, dict) else None,
            "restart_each": restart_each if type(restart_each) is bool else None,
            "keep_windows": receipt.get("keep_windows") is True,
            "profile_schema": profile_schema if type(profile_schema) is int else None,
            "receipt_available": True}


def result_page(run, rows, before=None):
    end = len(rows) if before is None else min(before - 1, len(rows))
    start = max(0, end - VISIBLE_RESULTS)
    return {"run": run, "recent": rows[start:end][::-1], "completed": len(rows),
            "reference": rows[0] if rows else None,
            "earlier_before": start + 1 if start else None}


def candidate_recipe(base, changes):
    recipe = base | changes
    inherited_defaults = {
        key: field["default"] for key, field in FIELDS.items()
        if key not in changes and editable(field, base) and not editable(field, recipe)
    }
    return validate(recipe | inherited_defaults)


def plan(request):
    required = {"base", "axes", "capture"}
    ordered = isinstance(request, dict) and "variants" in request
    if ordered:
        required = {"base", "variants", "capture"}
    if not isinstance(request, dict) or not required <= request.keys() <= required | {"restart_each", "keep_windows"}:
        raise ValueError("Provide one base profile, either sweep axes or ordered variants, and capture settings.")
    restart_each = request.get("restart_each", False)
    if type(restart_each) is not bool:
        raise ValueError("Choose whether to restart the sender before every comparison.")
    keep_windows = request.get("keep_windows", False)
    if type(keep_windows) is not bool:
        raise ValueError("Choose whether to keep window data for each arm.")
    base = validate(request["base"])
    if base["route"] != "jack":
        raise ValueError("This measurement requires the Edge headphone route.")
    capture = capture_settings(request["capture"])
    if capture["probe_route"] == "usb":
        raise ValueError("Sweeps measure Bluetooth headphones. Use Harness for a native USB capture.")
    capture["probe_route"] = "bluetooth"
    if ordered:
        variants = request["variants"]
        if not isinstance(variants, list) or not 1 <= len(variants) < MAX_ARMS:
            raise ValueError(f"Provide 1 to {MAX_ARMS - 1} ordered variants, plus the automatic reference.")
        points = [base]
        for number, changes in enumerate(variants, 2):
            if not isinstance(changes, dict) or changes.keys() - (FIELDS.keys() - {"route"}):
                raise ValueError(f"Arm {number} must contain only playback settings other than route.")
            try:
                points.append(candidate_recipe(base, changes))
            except ValueError as error:
                raise ValueError(f"Arm {number}: {error}") from error
        return points, capture, restart_each, "ordered", keep_windows

    axes = request["axes"]
    if (not isinstance(axes, dict) or not axes or axes.keys() - FIELDS.keys()
            or any(not isinstance(values, list) or not values for values in axes.values())):
        raise ValueError("Provide one or more settings with a list of candidate values.")
    if "route" in axes:
        raise ValueError("Sweeps use the Bluetooth headphone route throughout.")
    points = [base]
    combinations = 1
    for values in axes.values():
        combinations *= len(values)
        if combinations > MAX_ARMS:
            raise ValueError(f"Reduce the number of combinations to {MAX_ARMS} or fewer.")
    for values in product(*axes.values()):
        recipe = candidate_recipe(base, dict(zip(axes, values)))
        if recipe not in points:
            points.append(recipe)
    if len(points) > MAX_ARMS:
        raise ValueError(f"Include the reference within the limit of {MAX_ARMS} comparisons.")
    return points, capture, restart_each, "grid", keep_windows


class Sweep:
    def __init__(self, settings, playback, harness, radio):
        self.settings = settings
        self.playback = playback
        self.harness = harness
        self.radio = radio
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker = None
        self.total = 0
        self.index = 0
        self.run = None
        self.design = None
        self.capture_settings = None
        self.restart_each = None
        self.keep_windows = False
        self.profile_schema = None
        self.receipt_available = False
        self.rows = []
        self.message = "Ready for a profile sweep"
        self.run_status = "idle"
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.out = base / "dualsense-edge-lowlatency" / "sweeps"
        self._restore_recent()

    @contextmanager
    def _directory(self):
        directory = os.open(self.out, os.O_RDONLY | os.O_DIRECTORY)
        try:
            yield directory
        finally:
            os.close(directory)

    def _saved_runs(self):
        try:
            with self._directory() as directory, os.scandir(directory) as entries:
                for entry in entries:
                    run, suffix = os.path.splitext(entry.name)
                    if suffix != ".json" or not RUN_ID.fullmatch(run):
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_RECEIPT:
                        yield run
        except FileNotFoundError:
            return

    def history(self, before=None):
        # Keep room for the continuation cursor and a checkpoint for the live run.
        runs = nlargest(VISIBLE_RUNS + 2, (run for run in self._saved_runs() if before is None or run < before))
        with self.lock:
            active_run = self.run if self.worker and self.worker.is_alive() else None
        runs = [run for run in runs if run != active_run]
        return {"runs": runs[:VISIBLE_RUNS],
                "earlier_before": runs[VISIBLE_RUNS - 1] if len(runs) > VISIBLE_RUNS else None}

    def _read_receipt(self, run):
        if not isinstance(run, str) or not RUN_ID.fullmatch(run):
            return None
        try:
            with self._directory() as directory:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                descriptor = os.open(run + ".json", flags, dir_fd=directory)
                try:
                    info = os.fstat(descriptor)
                    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_RECEIPT:
                        return None
                    with os.fdopen(descriptor, "rb", closefd=False) as file:
                        raw = file.read(MAX_RECEIPT + 1)
                finally:
                    os.close(descriptor)
            if len(raw) <= MAX_RECEIPT:
                receipt = json.loads(raw, parse_float=finite_number, parse_constant=finite_number)
                return receipt, saved_details(receipt)
        except (OSError, ValueError, RecursionError):
            pass
        return None

    def _restore_recent(self):
        try:
            candidates = sorted(self._saved_runs(), reverse=True)
        except OSError:
            return
        for run in candidates:
            saved = self._read_receipt(run)
            if saved is None:
                continue
            receipt, details = saved
            self.run = run
            self.design = details["design"]
            self.capture_settings = details["capture_settings"]
            self.restart_each = details["restart_each"]
            self.keep_windows = details["keep_windows"]
            self.profile_schema = details["profile_schema"]
            self.receipt_available = True
            self.rows = receipt["arms"]
            self.index = len(self.rows)
            self.total = details["total"]
            self.message = details["message"]
            self.run_status = details["status"]
            return

    def active(self):
        with self.lock:
            return self.worker is not None and self.worker.is_alive()

    def start(self, request, *, saved_revision=None):
        profiles, measure, restart_each, design, keep_windows = plan(request)
        if saved_revision is not None and self.settings.read()["revision"] != saved_revision:
            raise RevisionMismatch("The saved profile changed. Preview the sweep again.")
        endpoint = recorder()
        if not self.harness.wait(0):
            raise ValueError("Stop the current measurement before starting the sweep.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError("The sweep is already running.")
            self.out.mkdir(mode=0o700, parents=True, exist_ok=True)
            reservation = self.harness.reserve_sweep()
            try:
                self.cancel.clear()
                self.rows = []
                self.total = len(profiles)
                self.index = 0
                self.run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
                self.design = design
                self.capture_settings = measure
                self.restart_each = restart_each
                self.keep_windows = keep_windows
                self.profile_schema = SCHEMA
                self.receipt_available = False
                self.message = "Starting the sweep"
                self.run_status = "running"
                base = profiles[0]
                variants = [{key: value for key, value in recipe.items() if base[key] != value}
                            for recipe in profiles[1:]]
                receipt = {"run": self.run, "capture_settings": measure, "total": len(profiles),
                           "restart_each": restart_each, "design": design, "profile_schema": SCHEMA,
                           "keep_windows": keep_windows, "plan": request, "planned_variants": variants,
                           "arms": [], "status": "interrupted"}
                save_receipt(self.out / (self.run + ".json"), receipt)
                self.receipt_available = True
                self.worker = threading.Thread(
                    target=self._run, args=(profiles, reservation, endpoint, receipt, saved_revision), daemon=True)
                self.worker.start()
            except BaseException:
                self.harness.release_sweep(reservation)
                self.worker = None
                self.message = ("Could not start the sweep worker." if self.receipt_available
                                else "Could not save the sweep plan.")
                self.run_status = "error"
                raise

    def stop(self, *, run=None):
        with self.lock:
            if run is not None and run != self.run:
                raise RecorderBusy("The sweep changed. Review the current run before stopping it.")
            if self.worker and self.worker.is_alive():
                self.cancel.set()
                self.harness.stop()

    def close(self):
        if self.active():
            self.stop()
            self.worker.join(timeout=28)

    def status(self):
        with self.lock:
            return self._current_page()

    def _current_page(self, before=None):
        active = bool(self.worker and self.worker.is_alive())
        stopping = active and self.cancel.is_set()
        return {"active": active, "stopping": stopping, "status": self.run_status,
                "message": "Stopping the sweep and restoring the saved profile." if stopping else self.message,
                "index": self.index, "total": self.total, "design": self.design,
                "capture_settings": self.capture_settings, "restart_each": self.restart_each,
                "keep_windows": self.keep_windows,
                "profile_schema": self.profile_schema,
                "receipt_available": self.receipt_available,
                **result_page(self.run, self.rows, before)}

    def page(self, run, before=None):
        with self.lock:
            if run == self.run and self.worker and self.worker.is_alive():
                return self._current_page(before)
        saved = self._read_receipt(run)
        if saved is None:
            return None
        receipt, details = saved
        rows = receipt["arms"]
        return {"active": False, "index": len(rows), **details, **result_page(run, rows, before)}

    def receipt(self, run=None):
        with self.lock:
            if run is None:
                run = self.run
            if run == self.run and self.worker and self.worker.is_alive():
                return None
        saved = self._read_receipt(run)
        return None if saved is None else {"run": run, "receipt": saved[0]}

    def _window_reference(self, run, arm):
        with self.lock:
            rows = self.rows if run == self.run and self.worker and self.worker.is_alive() else None
        if rows is None:
            saved = self._read_receipt(run)
            rows = saved[0]["arms"] if saved else ()
        return rows[arm - 1]["capture"].get("window_export") if arm <= len(rows) else None

    @contextmanager
    def window_export(self, run, arm):
        reference = self._window_reference(run, arm) if RUN_ID.fullmatch(run) and 1 <= arm <= MAX_ARMS else None
        if not valid_window_export(reference):
            yield None
            return
        descriptor = file = None
        size = reference["bytes"]
        try:
            with self._directory() as directory:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                descriptor = os.open(windows_filename(run, arm), flags, dir_fd=directory)
            info = os.fstat(descriptor)
            if stat.S_ISREG(info.st_mode) and info.st_size == size:
                file = os.fdopen(descriptor, "rb")
                descriptor = None
        except OSError:
            pass
        finally:
            if descriptor is not None:
                os.close(descriptor)
        if file is None:
            yield None
            return
        with file:
            verified = False
            try:
                digest = sha256()
                remaining = size
                while remaining and (chunk := file.read(min(64 * 1024, remaining))):
                    digest.update(chunk)
                    remaining -= len(chunk)
                if remaining == 0 and not file.read(1) and digest.hexdigest() == reference["sha256"]:
                    file.seek(0)
                    verified = True
            except OSError:
                pass
            yield (file, size) if verified else None

    def _save_windows(self, reservation, arm, profile, capture):
        recording = capture.get("id")
        if not recording:
            return
        metadata = self.harness.window_metadata(recording=recording, reservation=reservation)
        if metadata is None:
            return
        if metadata["sweep_arm"] != {"run": self.run, "number": arm}:
            raise OSError("The window data did not belong to the current sweep arm.")
        metadata.update(sweep_profile=profile, sweep_comparison_state=capture["state"],
                        sweep_comparison_message=capture["message"])
        compressed = gzip.compress(json.dumps(metadata, separators=(",", ":")).encode("ascii"),
                                   compresslevel=1, mtime=0)
        if not 0 < len(compressed) <= MAX_WINDOW_EXPORT:
            raise OSError("One sweep arm exceeded the window export limit.")
        atomic_write(self.out / windows_filename(self.run, arm), compressed)
        capture["window_export"] = {"bytes": len(compressed), "windows": len(metadata["windows"]),
                                    "sha256": sha256(compressed).hexdigest()}

    def _ready(self, profile, generation):
        deadline = time.monotonic() + 15
        while not self.cancel.is_set() and time.monotonic() < deadline:
            with self.playback.lock:
                playback = self.playback.info
            if (playback["output_ready"] and playback["running"] == profile
                    and playback.get("sender_generation") == generation):
                return True
            self.cancel.wait(.2)
        return False

    def _measure(self, profile, options, reservation, restart_each, endpoint, arm, *, saved_revision=None):
        generation = self.settings.set_trial(profile, restart=restart_each, saved_revision=saved_revision)
        if not self._ready(profile, generation):
            if self.cancel.is_set():
                return {"state": "cancelled", "message": "Cancelled while waiting for the sender."}
            return {"state": "not_ready", "message": "The sender did not expose this profile's headphone output."}
        if self.cancel.is_set():
            return {"state": "cancelled", "message": "Cancelled before starting the recorder."}
        self.harness.start(options, scan_readback=self.radio.capture_readback, expected_profile=profile,
                           reservation=reservation, endpoint=endpoint, sweep_arm=arm,
                           page_timing=self.radio.capture_page_timing)
        while not self.harness.wait(.2):
            if self.cancel.is_set():
                self.harness.stop()
        result = self.harness.status()
        receipt = {key: result[key] for key in ("id", "sweep_arm", "page_scan_timing", "state", "message",
                                                "route", "sender_at_start",
                                                "last_sender_observation", "capture_format",
                                                "context", "other_playback", "source_geometry")}
        if receipt["state"] == "idle":
            receipt["summary"] = result["summary"]
        elif result["summary"]["windows"]:
            receipt["observed_summary"] = result["summary"]
        return receipt

    def _run(self, profiles, reservation, endpoint, receipt, saved_revision):
        all_rows = receipt["arms"]
        variants = receipt["planned_variants"]
        status, message = "interrupted", INTERRUPTED_MESSAGE
        path = self.out / (receipt["run"] + ".json")
        reference = None
        try:
            for index, profile in enumerate(profiles, 1):
                if self.cancel.is_set():
                    break
                with self.lock:
                    self.index = index
                    self.message = f"Measuring profile {index} of {len(profiles)}"
                try:
                    result = self._measure(profile, receipt["capture_settings"], reservation, receipt["restart_each"],
                                           endpoint, {"run": self.run, "number": index},
                                           saved_revision=saved_revision if index == 1 else None)
                except RevisionMismatch as error:
                    status, message = "error", str(error)
                    break
                except (OSError, ValueError) as error:
                    result = {"state": "error", "message": str(error)}
                if result.get("summary", {}).get("delay_ms"):
                    first = result["context"]["first"]
                    scan = tuple(first[key] for key in ("page_scan", "scan_experiment_state", "scan_experiment_requested"))
                    capture_format = result["capture_format"]
                    timing = result["page_scan_timing"]
                    slots = (timing["interval_slots"], timing["window_slots"]) if timing else None
                    if index == 1:
                        reference = scan, capture_format, slots
                    else:
                        reason = None
                        if reference is None:
                            reason = "Reference arm has no matched timing."
                        elif scan != reference[0]:
                            reason = "Observed page scan state differs from the reference arm."
                        elif capture_format != reference[1]:
                            reason = "Recorder format or probe differs from the reference arm."
                        elif slots is not None and reference[2] is not None and slots != reference[2]:
                            reason = "Page scan interval or window differed before the probe."
                        if reason is not None:
                            result["observed_summary"] = result.pop("summary")
                            result.update(state="unconfirmed", message=reason)
                changes = variants[index - 2] if index > 1 else {}
                row = {"number": index, "profile": profile, "changes": changes, "capture": result}
                all_rows.append(row)
                if self.keep_windows:
                    try:
                        self._save_windows(reservation, index, profile, result)
                    except (OSError, RecorderBusy):
                        result["window_export_error"] = "Could not retain this arm's window data."
                        raise OSError(result["window_export_error"]) from None
                save_receipt(path, receipt)
                with self.lock:
                    self.rows = all_rows.copy()
                if result["state"] == "error":
                    status = "error"
                    message = "Sweep stopped after a capture error. Returning to the saved profile."
                    break
            if status != "error" and self.cancel.is_set():
                status = "cancelled"
                message = "Sweep cancelled. Returning to the saved profile."
            elif status != "error" and len(all_rows) == len(profiles):
                status = "finished"
                message = "Sweep finished. Returning to the saved profile."
        except OSError:
            status = "error"
            message = "Could not save the sweep results. Returning to the saved profile."
        finally:
            try:
                self.settings.set_trial()
                saved_final = False
                try:
                    save_receipt(path, receipt | {"status": status, "message": message})
                    saved_final = True
                except OSError:
                    status = "error"
                    message = "Could not save the final sweep receipt. Returning to the saved profile."
                with self.lock:
                    if saved_final:
                        self.rows = all_rows.copy()
                    self.run_status = status
                    self.message = message
            finally:
                self.harness.release_sweep(reservation)
