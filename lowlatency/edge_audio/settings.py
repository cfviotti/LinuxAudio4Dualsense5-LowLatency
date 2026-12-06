"""Versioned playback recipes shared by the service and browser."""

import json
import os
from pathlib import Path
import threading

from sender_state import atomic_write


SCHEMA = 2
MODES = {
    "final": {"name": "Tested FE24", "binary": "sender-bin"},
    "adjustable": {"name": "Adjustable FE lab", "binary": "sender-adjustable"},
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
              "default": "jack", "modes": ["features"], "apply": "restart"},
    "bass": {"label": "Audio-driven bass vibration", "type": "boolean", "default": False,
             "description": "Follows the soundtrack and may overlap game rumble.",
             "modes": ["features"], "apply": "restart"},
    "leds": {"label": "Audio-reactive LEDs", "type": "boolean", "default": False,
             "modes": ["features"], "apply": "restart"},
    "mic": {"label": "Controller microphone", "type": "boolean", "default": False,
            "description": "Experimental. Steam requested a controller disconnect during a physical mic trial.",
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
DEFAULT = {"mode": "final", **{key: field["default"] for key, field in FIELDS.items()}}
FIXED = {
    "Input rate": "48 kHz", "PipeWire block": "512 frames", "Opus frame": "480 samples",
    "Codec": "Stereo Opus low delay", "Compact prefix byte 8": 32, "Send margin": "400 µs",
    "Worker poll": "250 µs", "Rate feedback": "Controller byte 65", "Page scanning": "System default",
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
    if type(schema) is int and schema == SCHEMA:
        return validate(recipe)
    raise ValueError("Unrecognized saved profile format.")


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
        if (mode not in field["modes"] or field.get("route", recipe["route"]) != recipe["route"]) and value != field["default"]:
            raise ValueError(f"{label} is fixed in this playback mode or route.")
    return dict(recipe)


class Settings:
    def __init__(self):
        directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dualsense-edge-lowlatency"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "profile.json"
        self.lock = threading.Lock()
        if self.path.exists():
            # Parse strictly here. An unreadable settings file needs repair, not silent replacement.
            self.recipe = normalize_profile(json.loads(self.path.read_text()))
        else:
            self.recipe = dict(DEFAULT)
        self.revision = 0
        self.trial = None

    def read(self):
        with self.lock:
            return {"schema": SCHEMA, "revision": self.revision, "settings": dict(self.recipe)}

    def desired(self):
        with self.lock:
            recipe = self.recipe if self.trial is None else self.trial
            return {"revision": self.revision, "settings": dict(recipe), "trial": self.trial is not None}

    def set_trial(self, recipe=None):
        checked = None if recipe is None else validate(recipe)
        with self.lock:
            self.trial = checked

    def apply(self, recipe, revision):
        updated = validate(recipe)
        with self.lock:
            if self.trial is not None:
                raise RevisionMismatch("Stop the sweep before changing the saved profile.")
            if type(revision) is not int or revision != self.revision:
                raise RevisionMismatch("The profile changed in another session. Reload its saved values.")
            if updated == self.recipe:
                return
            atomic_write(self.path, json.dumps({"schema": SCHEMA, "settings": updated}) + "\n")
            self.recipe = updated
            self.revision += 1
