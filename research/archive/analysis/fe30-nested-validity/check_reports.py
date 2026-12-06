#!/usr/bin/env python3
"""Fake-write proof of one nested validity byte and renewed CRC only."""
from __future__ import annotations

from pathlib import Path
import sys
import zlib


def read(path: Path) -> list[bytes]:
    reports = [bytes.fromhex(line) for line in path.read_text().splitlines()]
    if [len(report) for report in reports] != [78, 398, 398]:
        raise RuntimeError("fake report geometry changed")
    for report in reports:
        if int.from_bytes(report[-4:], "little") != zlib.crc32(b"\xa2" + report[:-4]):
            raise RuntimeError("invalid Sony CRC")
    return reports


def check(base: list[bytes], candidate: list[bytes]) -> None:
    if candidate[0] != base[0]:
        raise RuntimeError("initial 0x31 setup changed")
    for original, current in zip(base[1:], candidate[1:]):
        if original[:13] != current[:13] or original[14:-4] != current[14:-4]:
            raise RuntimeError("audio report changed outside nested validity and CRC")
        if (original[13], current[13]) != (0x10, 0x90):
            raise RuntimeError("nested volume/route validity not exactly 0x10→0x90")
        if current[17] != 64 or current[20] != 0:
            raise RuntimeError("nested headphone volume or stereo route changed")
        if current[2:10] != bytes((0x91, 7, 0xFE, 64, 64, 64, 64, 30)):
            raise RuntimeError("FE30 0x11 control changed")
        if current[142:144] != bytes((0x96, 200)):
            raise RuntimeError("headset Opus tag or length changed")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: check_reports.py BASE_HEX CANDIDATE_HEX")
    check(read(Path(sys.argv[1])), read(Path(sys.argv[2])))
    print("nested 0x36 validity-only change and CRC verified")
