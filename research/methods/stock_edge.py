"""Recreate the two stock timing baselines from the pinned upstream C source."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path


UPSTREAM_SHA = "5c30342250016c6777b9128dba8d24071b09ab19b02b8fd42d5084c7ce691459"
GENERATED_SHA = {
    "stock-edge": "d1bc1a7b3d0a740076a5bb36ebb7fb0317dd7f47080b66d1f42ad6b27428daf4",
    "slot30": "48f89e831ab7b94fb0bccc280e6a592985d2997786c77e1562bd72b0ac269086",
}
UPSTREAM_HID = b"HID_ID=0005:0000054C:00000CE6"
EDGE_HID = b"HID_ID=0005:0000054C:00000DF2"
STOCK_SLOTS = b"    pkt[5]=pkt[6]=pkt[7]=pkt[8]=pkt[9] = 64;\n"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=GENERATED_SHA)
    parser.add_argument("upstream_c", type=Path)
    parser.add_argument("output_c", type=Path)
    args = parser.parse_args()
    source = args.upstream_c.read_bytes()
    if sha256(source).hexdigest() != UPSTREAM_SHA:
        parser.error("Use src/ds5_membrane_sink.c from the pinned upstream revision.")
    generated = source.replace(UPSTREAM_HID, EDGE_HID)
    if args.variant == "slot30":
        generated = generated.replace(
            STOCK_SLOTS,
            STOCK_SLOTS + b"    pkt[9] = 30; // isolated fifth audio-control slot experiment\n",
        )
    digest = sha256(generated).hexdigest()
    if digest != GENERATED_SHA[args.variant]:
        parser.error("Generated C differs from the historical source receipt.")
    with args.output_c.open("xb") as output:
        output.write(generated)
    print(digest)


if __name__ == "__main__":
    main()
