"""Versioned playback recipes shared by the service and browser."""

import json
import os
from pathlib import Path
import threading

from device import MAC
from sender_state import atomic_write


SCHEMA = 3
MODES = {
    "final": {"name": "Tested FE24", "binary": "sender-bin"},
    "adjustable": {"name": "Compact tuning lab", "binary": "sender-adjustable"},
    "features": {"name": "Optional playback and mic lab", "binary": "sender-optional"},
}
FEATURES = ("bass", "leds", "mic", "analyser")
BASS_FIELDS = ("bass_level", "bass_cutoff_hz", "bass_gain_tenths")
FIELDS = {
    "fe": {"label": "Controller FE byte", "type": "integer", "min": 0, "max": 255,
           "default": 24, "modes": ["adjustable"], "apply": "restart"},
    "gain": {"label": "Headphone gain", "type": "integer", "min": 0, "max": 127,
             "default": 92, "modes": ["adjustable", "features"], "route": "jack", "apply": "restart"},
    "route": {"label": "Playback route", "type": "choice",
              "choices": {"jack": "Headphone jack", "speaker": "Controller speaker"},
              "description": "Speaker uses left-channel audio at fixed controller gain. Adjust playback volume in SteamOS or the app. The right channel feeds bass vibration when enabled.",
              "default": "jack", "modes": ["features"], "apply": "restart"},
    "bass": {"label": "Audio-driven bass vibration", "type": "boolean", "default": False,
             "description": "Follows the soundtrack and may overlap game rumble.",
             "modes": ["features"], "apply": "restart"},
    "leds": {"label": "Audio-reactive LEDs", "type": "boolean", "default": False,
             "modes": ["features"], "apply": "restart"},
    "mic": {"label": "Controller microphone", "type": "boolean", "default": False,
            "description": "Experimental. The Edge disconnected in two SteamOS trials with the microphone enabled. Use your app or the controller to mute.",
            "modes": ["features"], "apply": "restart"},
    "analyser": {"label": "Spectrum and meters", "type": "boolean", "default": False,
                 "modes": ["features"], "apply": "restart"},
    "bass_level": {"label": "Bass vibration level", "type": "integer", "min": 1, "max": 127,
                   "default": 32, "modes": ["features"], "requires": "bass", "apply": "live"},
    "bass_cutoff_hz": {"label": "Bass cutoff (Hz)", "type": "integer", "min": 20, "max": 2000,
                       "default": 200, "modes": ["features"], "requires": "bass", "apply": "live"},
    "bass_gain_tenths": {"label": "Bass gain (tenths)", "type": "integer", "min": 0, "max": 80,
                        "default": 10, "modes": ["features"], "requires": "bass", "apply": "live"},
}
V2_KEYS = {"mode", *FIELDS}
TUNING_FIELDS = ("min_spacing_ms", "stats_interval_ms", "codec")
FIELDS.update({
    "codec": {"label": "Opus mode", "type": "choice", "default": "low_delay",
              "choices": {"low_delay": "Restricted low delay", "audio": "Audio"},
              "modes": ["adjustable"], "apply": "live", "group": "Audio and packet format"},
    "compact_prefix8": {"label": "Compact byte 8", "type": "choice", "default": "32",
                        "choices": {value: value for value in ("24", "28", "32", "33", "34")},
                        "description": "Raw controller report field. Its firmware meaning is unknown.",
                        "modes": ["adjustable"], "apply": "restart", "group": "Audio and packet format"},
    "pacing": {"label": "Packet timing", "type": "choice", "default": "phase",
               "choices": {"phase": "Phase pacing", "spacing": "Fixed minimum spacing"},
               "modes": ["adjustable"], "apply": "restart", "group": "Scheduling"},
    "phase_margin_us": {"label": "Phase margin (µs)", "type": "integer", "min": 0, "max": 1500,
                        "default": 400, "modes": ["adjustable"], "when": {"pacing": "phase"},
                        "apply": "restart", "group": "Scheduling"},
    "min_spacing_ms": {"label": "Minimum packet spacing (ms)", "type": "integer", "min": 0, "max": 10,
                       "default": 0, "modes": ["adjustable"], "when": {"pacing": "spacing"},
                       "apply": "live", "group": "Scheduling"},
    "worker_poll_us": {"label": "Worker poll policy", "type": "choice", "default": "250",
                       "choices": {"250": "250 µs near expected block", "1000": "1,000 µs"},
                       "modes": ["adjustable"], "when": {"pacing": "phase"},
                       "apply": "restart", "group": "Scheduling"},
    "feedback": {"label": "Rate control", "type": "choice", "default": "adaptive",
                 "choices": {"adaptive": "Adaptive byte 65 feedback", "fixed": "Fixed trim"},
                 "modes": ["adjustable"], "apply": "restart", "group": "Scheduling"},
    "fixed_trim_ppm": {"label": "Fixed trim (ppm)", "type": "integer", "min": -160, "max": 0,
                       "default": -64, "modes": ["adjustable"], "when": {"feedback": "fixed"},
                       "apply": "restart", "group": "Scheduling"},
    "stats_interval_ms": {"label": "Sender telemetry interval (ms)", "type": "choice", "default": "125",
                          "choices": {v: v for v in ("125", "250", "500", "1000")},
                          "modes": ["adjustable"], "apply": "live", "group": "Diagnostics"},
})
DEFAULT = {"mode": "final", **{key: field["default"] for key, field in FIELDS.items()}}
INSTALL_PROFILES = {
    "fe29": (DEFAULT | {"mode": "adjustable", "fe": 29}, False),
    "fe24-scan-hold": (DEFAULT, True),
    "fe24-normal": (DEFAULT, False),
}
FIXED = {
    "Input rate": "48 kHz", "PipeWire block": "512 frames", "Opus frame": "480 samples",
    "Channels": "Stereo on headphones",
}


class RevisionMismatch(ValueError):
    """A different client already saved a recipe."""


def report_id(recipe):
    return 0x36 if recipe["route"] == "speaker" or recipe["bass"] or recipe["mic"] else 0x34


def normalize_profile(document):
    if not isinstance(document, dict):
        raise ValueError("A profile needs a version and settings.")
    recipe = document.get("settings")
    schema = document.get("schema")
    if type(schema) is int and schema == 1 and isinstance(recipe, dict) and recipe.keys() == {"mode", "fe", "gain"}:
        return validate(DEFAULT | recipe)
    if type(schema) is int and schema == 2 and isinstance(recipe, dict) and recipe.keys() == V2_KEYS:
        return validate(DEFAULT | recipe)
    if type(schema) is int and schema == SCHEMA:
        return validate(recipe)
    raise ValueError("Unrecognized saved profile format.")


def editable(field, recipe):
    return (recipe["mode"] in field["modes"]
            and field.get("route", recipe["route"]) == recipe["route"]
            and (not field.get("requires") or recipe[field["requires"]])
            and all(recipe[key] == value for key, value in field.get("when", {}).items()))


def validate(recipe):
    if not isinstance(recipe, dict) or recipe.keys() != DEFAULT.keys():
        raise ValueError("The profile does not contain the full settings for its format.")
    mode = recipe["mode"]
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError("Choose one of the available playback modes.")
    for key, field in FIELDS.items():
        value = recipe[key]
        kind = field["type"]
        label = field["label"]
        if kind == "integer" and (type(value) is not int or not field["min"] <= value <= field["max"]):
            raise ValueError(f'{label} needs a whole number from {field["min"]} to {field["max"]}.')
        if kind == "boolean" and type(value) is not bool:
            raise ValueError(f"{label} needs an on or off value.")
        if kind == "choice" and (not isinstance(value, str) or value not in field["choices"]):
            raise ValueError(f"Choose a supported option for {label}.")
        if not editable(field, recipe) and value != field["default"]:
            raise ValueError(f"{label} is fixed in this playback mode or route.")
    return dict(recipe)


class Settings:
    def __init__(self):
        directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dualsense-edge-lowlatency"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "profile.json"
        self.controller_path = directory / "controller.json"
        self.lock = threading.Lock()
        self.scan_at_start = False
        if self.path.exists():
            # Parse strictly here. An unreadable settings file needs repair, not silent replacement.
            document = json.loads(self.path.read_text())
            self.recipe = normalize_profile(document)
            self.scan_at_start = document.get("classic_scan_hold", False)
            if type(self.scan_at_start) is not bool:
                raise ValueError("The saved Classic page scan preference needs an on or off value.")
        else:
            self.recipe = dict(DEFAULT)
        try:
            controller = json.loads(self.controller_path.read_text())
        except (FileNotFoundError, ValueError):
            controller = None
        self.controller = controller if isinstance(controller, str) and MAC.fullmatch(controller) else None
        self.revision = 0
        self.last_restore = None
        self.trial = None
        self.sender_generation = 0

    def preferred_controller(self):
        with self.lock:
            return self.controller

    def select_controller(self, address):
        if address is not None and (not isinstance(address, str) or not MAC.fullmatch(address)):
            raise ValueError("Choose a connected DualSense Edge.")
        with self.lock:
            if self.controller != address:
                atomic_write(self.controller_path, json.dumps(address) + "\n")
                self.controller = address

    def read(self):
        with self.lock:
            return {"schema": SCHEMA, "revision": self.revision, "settings": dict(self.recipe),
                    "last_restore": self.last_restore}

    def desired(self):
        with self.lock:
            recipe = self.recipe if self.trial is None else self.trial
            return {"revision": self.revision, "settings": dict(recipe), "trial": self.trial is not None,
                    "sender_generation": self.sender_generation}

    def set_trial(self, recipe=None, *, restart=False, saved_revision=None):
        checked = None if recipe is None else validate(recipe)
        with self.lock:
            if saved_revision is not None and saved_revision != self.revision:
                raise RevisionMismatch("The saved profile changed. Preview the sweep again.")
            self.trial = checked
            if restart:
                self.sender_generation += 1
            return self.sender_generation

    def restart(self, revision, generation, running):
        with self.lock:
            if (self.trial is not None or revision != self.revision or generation != self.sender_generation
                    or running != self.recipe):
                raise RevisionMismatch("The active sender or saved profile changed. Wait for the current output.")
            self.sender_generation += 1
            return self.sender_generation

    def apply(self, recipe, revision, *, restart=False):
        updated = validate(recipe)
        if type(restart) is not bool:
            raise ValueError("Choose whether to restart the sender when applying changes.")
        with self.lock:
            if self.trial is not None:
                raise RevisionMismatch("Stop the sweep before changing the saved profile.")
            if type(revision) is not int or revision != self.revision:
                raise RevisionMismatch("The saved profile changed. Review its current values.")
            changed = updated != self.recipe
            if changed:
                self._save(updated)
                if restart:
                    self.sender_generation += 1
            return {"schema": SCHEMA, "revision": self.revision, "settings": dict(self.recipe),
                    "restart_requested": restart and changed, "sender_generation": self.sender_generation}

    def _save(self, recipe):
        atomic_write(self.path, json.dumps({"schema": SCHEMA, "settings": recipe,
                                            "classic_scan_hold": self.scan_at_start}) + "\n")
        self.recipe = recipe
        self.revision += 1

    def restore(self, previous, failed_revision, reason):
        with self.lock:
            if self.trial is not None or failed_revision != self.revision or previous == self.recipe:
                return False
            self._save(previous)
            self.last_restore = {"failed_revision": failed_revision, "restored_revision": self.revision,
                                 "reason": reason}
            return True
