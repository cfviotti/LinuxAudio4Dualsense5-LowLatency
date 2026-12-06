#!/usr/bin/env python3
"""Compare fake-written FE30 base/route reports; no audio or device I/O."""
from __future__ import annotations

import sys
import zlib
from pathlib import Path


def reports(path: Path) -> list[bytes]:
    rows = [bytes.fromhex(row) for row in path.read_text().splitlines()]
    if len(rows) != 3 or [len(row) for row in rows] != [78, 398, 398]:
        raise RuntimeError("fake write report count or lengths changed")
    for row in rows:
        if int.from_bytes(row[-4:], "little") != zlib.crc32(bytes((0xA2,)) + row[:-4]):
            raise RuntimeError("Sony CRC invalid")
    return rows


def check(base: list[bytes], routed: list[bytes]) -> None:
    if routed[1:] != base[1:]:
        raise RuntimeError("the audio reports changed beyond initial route")
    setup = routed[0]
    if setup[:5] != bytes((0x31, 0x00, 0x10, 0xF0, 0x82)):
        raise RuntimeError("explicit route setup header/flags wrong")
    if (setup[7], setup[8], setup[9], setup[10], setup[12], setup[40]) != (
            64, 64, 0, 0, 0x10, 0):
        raise RuntimeError("volume, headset route or mic mute wrong")
    if any(setup[i] for i in range(5, 74) if i not in (7, 8, 9, 10, 12, 40)):
        raise RuntimeError("setup changes an unexpected common field")
    for audio in routed[1:]:
        if audio[0] != 0x36 or audio[2:10] != bytes((0x91, 7, 0xFE,
                                                     64, 64, 64, 64, 30)):
            raise RuntimeError("FE30 control bytes changed")
        if audio[11:13] != bytes((0x90, 63)) or audio[13] != 0x10 or audio[17] != 64:
            raise RuntimeError("nested volume-only state changed")
        if audio[142:144] != bytes((0x96, 200)):
            raise RuntimeError("headset Opus subpacket changed")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: check_reports.py BASE_HEX ROUTED_HEX")
    check(reports(Path(sys.argv[1])), reports(Path(sys.argv[2])))
    print("FE30 generated 0x31 headset route and unchanged 0x36 reports verified")
