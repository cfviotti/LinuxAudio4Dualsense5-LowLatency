#!/usr/bin/env python3
"""Read only a selected Edge's sysfs HID descriptor; never open hidraw.

Report shapes and usage pages describe transport capability, not the
controller's current headphone amplifier setting.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path

MAX_DESCRIPTOR = 4096
EDGE_HID_ID = "0005:0000054c:00000df2"
KINDS = {8: "input", 9: "output", 11: "feature"}


class DescriptorError(RuntimeError):
    pass


def report_shapes(data: bytes) -> list[dict]:
    if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_DESCRIPTOR:
        raise DescriptorError("HID descriptor size outside bound")
    index = page = report_id = size = count = 0
    stack: list[tuple[int, int, int, int]] = []
    shapes: dict[tuple[str, int], dict] = defaultdict(
        lambda: {"bits": 0, "usage_pages": set()})
    while index < len(data):
        prefix = data[index]
        index += 1
        if prefix == 0xFE:
            if index + 2 > len(data):
                raise DescriptorError("truncated long HID item")
            length = data[index]
            index += 2 + length
            if index > len(data):
                raise DescriptorError("truncated long HID payload")
            continue
        length = (0, 1, 2, 4)[prefix & 3]
        if index + length > len(data):
            raise DescriptorError("truncated HID item")
        value = int.from_bytes(data[index:index + length], "little")
        index += length
        item_type, tag = (prefix >> 2) & 3, (prefix >> 4) & 15
        if item_type == 1:
            if tag == 0:
                page = value
            elif tag == 7:
                size = value
            elif tag == 8:
                report_id = value
            elif tag == 9:
                count = value
            elif tag == 10:
                if len(stack) >= 8:
                    raise DescriptorError("HID global stack overflow")
                stack.append((page, report_id, size, count))
            elif tag == 11:
                if not stack:
                    raise DescriptorError("HID global stack underflow")
                page, report_id, size, count = stack.pop()
        elif item_type == 0 and tag in KINDS:
            bits = size * count
            if not 0 < bits <= MAX_DESCRIPTOR * 8:
                raise DescriptorError("HID report item size outside bound")
            item = shapes[(KINDS[tag], report_id)]
            item["bits"] += bits
            if item["bits"] > MAX_DESCRIPTOR * 8:
                raise DescriptorError("HID report size outside bound")
            item["usage_pages"].add(page)
    if stack:
        raise DescriptorError("unclosed HID global stack")
    return [{"kind": kind, "report_id": report_id, "bits": value["bits"],
             "usage_pages": sorted(value["usage_pages"])}
            for (kind, report_id), value in sorted(shapes.items())]


def selected_descriptor(root: Path = Path("/sys/class/hidraw")) -> bytes:
    matches = []
    for path in root.glob("hidraw*/device/uevent"):
        try:
            fields = dict(line.split("=", 1) for line in path.read_text().splitlines()
                          if "=" in line)
        except (OSError, ValueError) as exc:
            raise DescriptorError("HID identity metadata unreadable") from exc
        if fields.get("HID_ID", "").lower() != EDGE_HID_ID:
            continue
        try:
            matches.append((path.parent / "report_descriptor").read_bytes())
        except OSError as exc:
            raise DescriptorError("selected HID descriptor unreadable") from exc
    if len(matches) != 1:
        raise DescriptorError("selected Edge descriptor missing or ambiguous")
    return matches[0]


def summary(data: bytes) -> dict:
    shapes = report_shapes(data)
    return {"descriptor_sha256": hashlib.sha256(data).hexdigest(),
            "descriptor_bytes": len(data),
            "report_counts": {kind: sum(s["kind"] == kind for s in shapes)
                              for kind in ("input", "output", "feature")},
            "vendor_feature_count": sum(s["kind"] == "feature" and
                                        any(page >= 0xFF00 for page in s["usage_pages"])
                                        for s in shapes),
            "effective_headphone_volume": "unknown"}


if __name__ == "__main__":
    print(json.dumps(summary(selected_descriptor()), sort_keys=True))
