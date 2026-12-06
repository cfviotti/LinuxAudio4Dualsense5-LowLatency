"""Prepare the existing opt-in feature sender from the pinned reference C."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
REFERENCE = "c48b1d5ee5b6ff2ccf1d061daf39c499f841828038847cfea21fd6e4048898fc"


def once(source, original, replacement):
    if source.count(original) != 1:
        raise ValueError(f"Expected one FE24 source anchor: {original[:80]}")
    return source.replace(original, replacement)


def bass_variant(source):
    config = (HERE / "bass_config.c").read_text()
    source = once(source, "int main(int argc, char **argv) {",
                  config + "\nint main(int argc, char **argv) {")
    source = once(source, "    struct tuning tuning = {(unsigned)atoi(argv[7])",
                  """    if (!configure_bass(&d)) return 79;
    struct tuning tuning = {(unsigned)atoi(argv[7])""")
    source = once(source, """    d.cfg.enabled = 1; d.cfg.cutoff = 200.f; d.cfg.gain = 2.6f; d.cfg.amp = 64;
    d.cfg.web = 1; d.cfg.web_port = WEB_PORT_DEFAULT;
    // Do not read or write user config. No microphone, haptics, LEDs or web.
    d.cfg.enabled = 0; d.cfg.web = 0; d.cfg.microphone = 0;""",
                  "    d.cfg.web = 0; d.cfg.microphone = 0;")
    source = once(source, "    if (d->neo_headset) {\n        size =",
                  "    if (d->neo_headset && !d->cfg.enabled) {\n        size =")
    source = once(source, "(d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u)",
                  "(d->cfg.enabled ? 0x36u : d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u)")
    return once(source, "        pkt[5]=pkt[6]=pkt[7]=pkt[8]=pkt[9] = 64;",
                "        pkt[8] = d->compact_prefix8;\n        pkt[9] = d->neo_headset_fe;")


def generate(source):
    if sha256(source).hexdigest() != REFERENCE:
        raise ValueError("Use the exact Final FE24 source.")
    candidate = run_path(str(HERE / "speaker_route.py"))["apply"](bass_variant(source.decode()))
    for name in ("mic_feature.py", "visual_feature.py"):
        candidate = run_path(str(HERE / name))["apply"](candidate)
    # The installed reference names its single node with PIPEWIRE_PROPS.
    # Give the two nodes independent identities when a mic is present.
    name = 'd.speaker_route ? "ds5_edge_speaker_lab" : "ds5_edge_research_only"'
    friendly = 'd.speaker_route ? "DualSense Edge speaker (BT lab)" : "DualSense Edge headphones (BT-LL)"'
    candidate = once(candidate, "PW_KEY_NODE_NAME, " + name + ",",
                             "PW_KEY_NODE_NAME, getenv(\"EDGE_FEATURE_PICKER_NAMES\") ? (" +
                             friendly + ") : (" + name + "),")
    candidate = once(candidate,
                             'PW_KEY_NODE_DESCRIPTION, d.speaker_route ? "DualSense Edge speaker (BT lab)" : "Edge Headphones (BT)",',
                             'PW_KEY_NODE_DESCRIPTION, ' + friendly + ',')
    return candidate


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(generate(args.source.read_bytes()))
