"""Generate the adjustable compact sender from the pinned Final FE24 source."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path


REFERENCE = "c48b1d5ee5b6ff2ccf1d061daf39c499f841828038847cfea21fd6e4048898fc"
EDITS = {
    "return fe <= 28;": "return fe <= UINT8_MAX;",
    "(slot < 0 || slot > 28)": "slot < 0",
    "d.neo_headset_fe != 24 ||": "d.neo_headset_fe != (unsigned)slot ||",
}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    if sha256(raw).hexdigest() != REFERENCE:
        raise SystemExit("Final FE24 source does not match the measured reference.")
    source = raw.decode()
    for old, new in EDITS.items():
        if source.count(old) != 1:
            raise SystemExit(f"Expected one source match for {old!r}")
        source = source.replace(old, new)
    args.output.write_bytes(source.encode())


if __name__ == "__main__":
    main()
