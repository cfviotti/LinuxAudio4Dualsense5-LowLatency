"""Read legacy picker evidence and copy compatible values into a release draft."""

import json
from pathlib import Path

from settings import DEFAULT, FIELDS, report_id, validate


PATH = Path(__file__).resolve().parents[1] / "research" / "profile-catalog.json"


def draft_for(row):
    key = row["id"]
    spec = row["spec"]
    if key == "fe24-edge-headphones-feedback-512":
        return "reference", dict(DEFAULT)
    if key in ("fe24-features-jack", "fe24-features-speaker"):
        route = "speaker" if key.endswith("speaker") else "jack"
        return "features", validate(DEFAULT | {"mode": "features", "route": route})
    if spec.get("report") != 0x34 or spec["frames"] != 512:
        return None, None
    gain, _, interval, _, codec = map(int, spec["tuning"].split())
    overrides = {"mode": "adjustable", "fe": row["saved_fe"], "gain": gain,
                 "codec": "low_delay" if codec else "audio", "stats_interval_ms": str(interval)}
    for name in ("phase_margin_us", "worker_poll_us", "compact_prefix8"):
        value = spec.get(name)
        if value is None:
            continue
        field = FIELDS[name]
        if field["type"] == "choice" and str(value) in field["choices"]:
            overrides[name] = str(value)
        elif field["type"] == "integer" and field["min"] <= value <= field["max"]:
            overrides[name] = value
    return "compact", validate(DEFAULT | overrides)


def catalog():
    document = json.loads(PATH.read_bytes())
    profiles = []
    for row in document["profiles"]:
        kind, recipe = draft_for(row)
        preview = None if recipe is None else {
            "mode": recipe["mode"], "route": recipe["route"], "report": report_id(recipe),
        }
        profiles.append(row | {"draft_kind": kind, "draft_preview": preview})
    return document | {"profiles": profiles}


def draft(key):
    document = json.loads(PATH.read_bytes())
    row = next((item for item in document["profiles"] if item["id"] == key), None)
    if row is None:
        raise ValueError("Choose an archived picker profile.")
    kind, settings = draft_for(row)
    if settings is None:
        raise ValueError("This historical profile does not have a release draft.")
    return {"kind": kind, "settings": settings}
