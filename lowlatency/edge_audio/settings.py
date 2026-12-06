"""Versioned playback recipes shared by the service and browser."""

from pathlib import Path
import os
import threading

from sender_state import atomic_write, packet_snapshot
import json


SCHEMA = 1
DEFAULT = {"mode": "final", "fe": 24, "gain": 92}
MODES = {
    "final": {"name": "Tested FE24", "binary": "sender-bin"},
    "adjustable": {"name": "Adjustable FE lab", "binary": "sender-adjustable"},
}
FIELDS = {
    "fe": {"label": "Controller FE byte", "min": 0, "max": 255, "apply": "restart"},
    "gain": {"label": "Headphone gain", "min": 0, "max": 127, "apply": "restart"},
}
FIXED = {
    "Input rate": "48 kHz", "PipeWire block": "512 frames", "Opus frame": "480 samples",
    "Codec": "Stereo Opus low delay", "Bluetooth audio report": "0x34 (270 bytes)",
    "Compact prefix byte 8": 32, "Send margin": "400 µs", "Worker poll": "250 µs",
    "Rate feedback": "Controller byte 65", "Page scanning": "System default",
}


class RevisionMismatch(ValueError):
    """A different client already saved a recipe."""


def validate(recipe):
    if not isinstance(recipe, dict) or recipe.keys() != DEFAULT.keys():
        raise ValueError("A profile needs a mode, FE byte and headphone gain.")
    mode = recipe["mode"]
    if not isinstance(mode, str) or mode not in MODES:
        raise ValueError("Choose Tested FE24 or Adjustable FE lab.")
    for key, field in FIELDS.items():
        value = recipe[key]
        if type(value) is not int or not field["min"] <= value <= field["max"]:
            raise ValueError(f'{field["label"]} needs a whole number from {field["min"]} to {field["max"]}.')
    if mode == "final" and recipe != DEFAULT:
        raise ValueError("Tested FE24 uses its complete reference recipe. Choose the lab to edit it.")
    return dict(recipe)


class Settings:
    def __init__(self):
        directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dualsense-edge-lowlatency"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "profile.json"
        self.lock = threading.Lock()
        if self.path.exists():
            raw = packet_snapshot(self.path)
            if raw.get("schema") != SCHEMA:
                raise ValueError("Unrecognized saved profile format.")
            self.recipe = validate(raw.get("settings"))
        else:
            self.recipe = dict(DEFAULT)
        self.revision = 0

    def read(self):
        with self.lock:
            return {"schema": SCHEMA, "revision": self.revision, "settings": dict(self.recipe)}

    def apply(self, recipe, revision):
        updated = validate(recipe)
        with self.lock:
            if type(revision) is not int or revision != self.revision:
                raise RevisionMismatch("The profile changed in another session. Reload its saved values.")
            if updated == self.recipe:
                return
            atomic_write(self.path, json.dumps({"schema": SCHEMA, "settings": updated}) + "\n")
            self.recipe = updated
            self.revision += 1
