"""Measure temporary playback profiles through the same two-jack harness."""

from datetime import datetime, timezone
from itertools import product
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time

from sender_state import atomic_write
from session import capture_settings, recorder
from settings import FIELDS, validate


MAX_ARMS = 256
VISIBLE_RESULTS = 50
MAX_RECEIPT = 2 * 1024 * 1024


def plan(request):
    required = {"base", "axes", "capture"}
    ordered = isinstance(request, dict) and "variants" in request
    if ordered:
        required = {"base", "variants", "capture"}
    if not isinstance(request, dict) or not required <= request.keys() <= required | {"restart_each"}:
        raise ValueError("Provide one base profile, either sweep axes or ordered variants, and capture settings.")
    restart_each = request.get("restart_each", False)
    if type(restart_each) is not bool:
        raise ValueError("Choose whether to restart the sender before every comparison.")
    base = validate(request["base"])
    if base["route"] != "jack":
        raise ValueError("This measurement requires the Edge headphone route.")
    capture = capture_settings(request["capture"])
    if ordered:
        variants = request["variants"]
        if not isinstance(variants, list) or not 1 <= len(variants) < MAX_ARMS:
            raise ValueError(f"Provide 1 to {MAX_ARMS - 1} ordered variants, plus the automatic reference.")
        points = [base]
        for number, changes in enumerate(variants, 2):
            if not isinstance(changes, dict) or changes.keys() - (FIELDS.keys() - {"route"}):
                raise ValueError(f"Arm {number} must contain only playback settings other than route.")
            try:
                points.append(validate(base | changes))
            except ValueError as error:
                raise ValueError(f"Arm {number}: {error}") from error
        return points, capture, restart_each, "ordered"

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
        recipe = validate(base | dict(zip(axes, values)))
        if recipe not in points:
            points.append(recipe)
    if len(points) > MAX_ARMS:
        raise ValueError(f"Include the reference within the limit of {MAX_ARMS} comparisons.")
    return points, capture, restart_each, "grid"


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
        self.rows = []
        self.message = "Ready for a profile sweep"
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.out = base / "dualsense-edge-lowlatency" / "sweeps"
        self._restore_recent()

    def _restore_recent(self):
        candidates = sorted(self.out.glob("*.json"), reverse=True)
        for path in candidates:
            if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.json", path.name):
                continue
            try:
                if path.stat().st_size > MAX_RECEIPT:
                    continue
                receipt = json.loads(path.read_text())
                arms = receipt.get("arms", [])
                if not isinstance(arms, list) or len(arms) > MAX_ARMS:
                    continue
            except (OSError, ValueError, AttributeError):
                continue
            if not all(isinstance(row, dict) and {"number", "profile", "changes", "capture"} <= row.keys()
                       and row["number"] == number for number, row in enumerate(arms, 1)):
                continue
            self.run = path.stem
            self.design = "ordered" if receipt.get("design") == "ordered" else "grid"
            self.rows = arms
            self.index = len(arms)
            self.total = receipt.get("total", self.index)
            self.message = receipt.get("message") or "Recovered measurements from the previous service session."
            return

    def active(self):
        with self.lock:
            return self.worker is not None and self.worker.is_alive()

    def start(self, request):
        profiles, measure, restart_each, design = plan(request)
        recorder()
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
                self.message = "Starting the sweep"
                self.worker = threading.Thread(target=self._run, args=(profiles, measure, reservation, restart_each),
                                               daemon=True)
                self.worker.start()
            except BaseException:
                self.harness.release_sweep(reservation)
                self.worker = None
                self.message = "Could not start the sweep worker."
                raise

    def stop(self):
        self.cancel.set()
        self.harness.stop()

    def close(self):
        if self.active():
            self.stop()
            self.worker.join(timeout=28)

    def status(self):
        with self.lock:
            return {"active": bool(self.worker and self.worker.is_alive()),
                    "message": self.message, "index": self.index, "total": self.total, "design": self.design,
                    **self._page()}

    def _page(self, before=None):
        end = len(self.rows) if before is None else min(before - 1, len(self.rows))
        start = max(0, end - VISIBLE_RESULTS)
        return {"run": self.run, "recent": self.rows[start:end][::-1], "completed": len(self.rows),
                "earlier_before": start + 1 if start else None}

    def page(self, run, before):
        with self.lock:
            if run != self.run:
                return None
            return self._page(before)

    def receipt(self):
        with self.lock:
            run = self.run
            if not run or not self.rows or self.worker and self.worker.is_alive():
                return None
        try:
            with (self.out / (run + ".json")).open("rb") as file:
                raw = file.read(MAX_RECEIPT + 1)
            if len(raw) <= MAX_RECEIPT:
                return {"run": run, "receipt": json.loads(raw)}
        except (OSError, ValueError):
            pass
        return None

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

    def _measure(self, profile, options, reservation, restart_each):
        generation = self.settings.set_trial(profile, restart=restart_each)
        if not self._ready(profile, generation):
            return {"state": "not_ready", "message": "The sender did not expose this profile's headphone output."}
        if self.cancel.is_set():
            return {"state": "cancelled"}
        self.harness.start(options, scan_readback=self.radio.capture_readback, expected_profile=profile,
                           reservation=reservation)
        while not self.harness.wait(.2):
            if self.cancel.is_set():
                self.harness.stop()
        result = self.harness.status()
        receipt = {key: result[key] for key in ("id", "state", "message", "route", "sender_at_start",
                                                "context", "other_playback")}
        if self.cancel.is_set():
            receipt.update(state="cancelled", message="Cancelled before the sweep arm finished.")
        if receipt["state"] == "idle":
            receipt["summary"] = result["summary"]
        elif result["summary"]["windows"]:
            receipt["observed_summary"] = result["summary"]
        return receipt

    def _run(self, profiles, options, reservation, restart_each):
        all_rows = []
        receipt = {"capture_settings": options, "total": len(profiles), "restart_each": restart_each,
                   "design": self.design, "arms": all_rows}
        message = "Sweep finished. Returning to the saved profile."
        path = self.out / (self.run + ".json")
        reference = None
        try:
            for index, profile in enumerate(profiles, 1):
                if self.cancel.is_set():
                    break
                with self.lock:
                    self.index = index
                    self.message = f"Measuring profile {index} of {len(profiles)}"
                try:
                    result = self._measure(profile, options, reservation, restart_each)
                except (OSError, ValueError) as error:
                    result = {"state": "error", "message": str(error)}
                if result.get("summary", {}).get("delay_ms"):
                    context = result["context"]["first"]
                    if index == 1:
                        reference = context
                    elif reference is None or context["page_scan"] != reference["page_scan"]:
                        reason = ("Reference arm has no matched timing." if reference is None else
                                  "Observed page scan state differs from the reference arm.")
                        result["observed_summary"] = result.pop("summary")
                        result.update(state="unconfirmed", message=reason)
                changes = {key: value for key, value in profile.items() if profiles[0][key] != value}
                row = {"number": index, "profile": profile, "changes": changes, "capture": result}
                all_rows.append(row)
                atomic_write(path, json.dumps(receipt, indent=2) + "\n")
                with self.lock:
                    self.rows = all_rows.copy()
                if result["state"] == "error":
                    message = "Sweep stopped after a capture error. Returning to the saved profile."
                    break
            if self.cancel.is_set():
                message = "Sweep cancelled. Returning to the saved profile."
        except OSError:
            message = "Could not save the sweep results. Returning to the saved profile."
        finally:
            try:
                self.settings.set_trial()
                if all_rows:
                    try:
                        atomic_write(path, json.dumps(receipt | {"message": message}, indent=2) + "\n")
                    except OSError:
                        message = "Could not save the final sweep receipt. Returning to the saved profile."
                with self.lock:
                    self.message = message
            finally:
                self.harness.release_sweep(reservation)
