"""Personal playback recipes kept independently of the running profile."""

import json
import re
import secrets
from threading import Lock

from sender_state import atomic_write
from settings import DEFAULT, MODES, SCHEMA, RevisionMismatch, normalize_profile, validate


LIMIT = 32
MAX_BYTES = 96 * 1024
RECORD_ID = re.compile(r"[0-9a-f]{16}\Z")
TARGET = "Bluetooth DualSense Edge"


def name_value(name):
    if isinstance(name, str):
        name = name.strip()
        if 1 <= len(name) <= 48 and name.isprintable():
            return name
    raise ValueError("Give the recipe a name up to 48 characters long.")


class ProfileLibrary:
    def __init__(self, path, package_dir):
        self.path = path
        self.lock = Lock()
        try:
            manifest = json.loads((package_dir / "MANIFEST.json").read_bytes())
        except (OSError, ValueError):
            manifest = {}
        self.manifest = manifest if isinstance(manifest, dict) else {}

    def package(self, recipe):
        revision = self.manifest.get("source_revision")
        hashes = self.manifest.get("sha256")
        binary = MODES[recipe["mode"]]["binary"]
        digest = hashes.get(f"bin/{binary}") if isinstance(hashes, dict) else None
        return {"source_revision": revision if isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{40}", revision) else None,
                "executable_sha256": digest if isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest) else None}

    def _read(self):
        try:
            with self.path.open("rb") as file:
                raw = file.read(MAX_BYTES + 1)
        except FileNotFoundError:
            return {"revision": "", "profiles": []}
        try:
            if len(raw) > MAX_BYTES:
                raise ValueError
            document = json.loads(raw)
            profiles = document["profiles"]
            if (not RECORD_ID.fullmatch(document["revision"]) or not isinstance(profiles, list)
                    or len(profiles) > LIMIT):
                raise ValueError
            ids, names = set(), set()
            for entry in profiles:
                key, name = entry["id"], entry["name"]
                if not RECORD_ID.fullmatch(key) or key in ids or name != name_value(name) or name.casefold() in names:
                    raise ValueError
                normalize_profile(entry)
                ids.add(key)
                names.add(name.casefold())
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError("The saved recipe library needs repair. Its file is preserved.") from error
        return document

    def read(self):
        with self.lock:
            return self._read()

    def change(self, action, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("revision"), str):
            raise ValueError("Include the current recipe library revision.")
        key = payload.get("id")
        if "id" in payload and (not isinstance(key, str) or not RECORD_ID.fullmatch(key)):
            raise ValueError("Choose a saved recipe.")
        if action == "save":
            required = {"name", "settings", "revision"}
            if payload.keys() not in (required, required | {"id"}):
                raise ValueError("Include a name and the full recipe.")
            name, recipe = name_value(payload["name"]), validate(payload["settings"])
        elif payload.keys() != {"id", "revision"}:
            raise ValueError("Choose a saved recipe to remove.")
        with self.lock:
            current = self._read()
            if payload["revision"] != current["revision"]:
                raise RevisionMismatch("The recipe library changed. Review the latest list and try again.")
            entries = current["profiles"]
            remaining = [row for row in entries if row["id"] != key]
            if key is not None and len(remaining) == len(entries):
                raise ValueError("That recipe is no longer saved.")
            if action == "save":
                if len(remaining) >= LIMIT:
                    raise ValueError(f"The recipe library holds up to {LIMIT} entries.")
                if any(row["name"].casefold() == name.casefold() for row in remaining):
                    raise ValueError("A recipe already uses that name.")
                key = key or secrets.token_hex(8)
                remaining.append({"id": key, "name": name, "schema": SCHEMA, "settings": recipe,
                                  "target": TARGET, "package": self.package(recipe),
                                  "base": {"schema": SCHEMA, "mode": recipe["mode"]},
                                  "overrides": {field: value for field, value in recipe.items()
                                                if field != "mode" and value != DEFAULT[field]}})
            data = {"revision": secrets.token_hex(8),
                    "profiles": sorted(remaining, key=lambda row: row["name"].casefold())}
            atomic_write(self.path, json.dumps(data) + "\n")
            return data | {"saved_id": key if action == "save" else None}


def preview(document, library):
    if isinstance(document, dict) and isinstance(document.get("settings"), dict):
        unknown = document["settings"].keys() - DEFAULT.keys()
        if unknown:
            raise ValueError("This file includes unsupported settings. Keep the original for a newer version.")
    settings = normalize_profile(document)
    recorded = document.get("package")
    current = library.package(settings)
    package_changed = (isinstance(recorded, dict) and isinstance(recorded.get("executable_sha256"), str)
                       and current["executable_sha256"] is not None
                       and recorded["executable_sha256"] != current["executable_sha256"])
    return {"settings": settings, "added_fields": [key for key in settings if key not in document["settings"]],
            "package_changed": package_changed}
