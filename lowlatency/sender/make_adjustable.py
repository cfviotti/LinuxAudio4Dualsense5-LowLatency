"""Generate the configurable compact sender from the pinned Final FE24 source."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path


REFERENCE = "c48b1d5ee5b6ff2ccf1d061daf39c499f841828038847cfea21fd6e4048898fc"
EDITS = {
    "return fe <= 28;": "return fe <= UINT8_MAX;",
    "(slot < 0 || slot > 28)": "slot < 0",
    ' !product_prefix || strcmp(product_prefix, "32") ||': ' !product_prefix ||',
    '!product_margin || strcmp(product_margin, "400") || !product_slot':
        '!product_margin || !product_slot',
    'worker_poll_policy(getenv("EDGE_AUDIO_WORKER_POLL_US")) != 250':
        'worker_poll_policy(getenv("EDGE_AUDIO_WORKER_POLL_US")) <= 0',
    "    d.worker_poll_us = 250;":
        '    d.worker_poll_us = (unsigned)worker_poll_policy(getenv("EDGE_AUDIO_WORKER_POLL_US"));',
    '                 strcmp(prefix8, "32"))) return 2;':
        '                 strcmp(prefix8, "32") && strcmp(prefix8, "33") &&\n'
        '                 strcmp(prefix8, "34"))) return 2;',
    "d.neo_headset_fe != 24 ||\n            d.compact_prefix8 != 32 || tuning.frames != 512 || tuning.low_delay != 1 ||\n            !d.phase_pacing || d.phase_margin_us != 400":
        "d.neo_headset_fe != (unsigned)slot || tuning.frames != 512",
    "    int feedback_ppm;":
        "    int feedback_ppm, fixed_feedback_ppm;\n    bool fixed_feedback;",
    "    if (expected >= d->feedback_next_control_ns) {":
        "    if (!d->fixed_feedback && expected >= d->feedback_next_control_ns) {",
    "    d->feedback_ppm=EDGE_FEEDBACK_BASE_PPM;":
        "    d->feedback_ppm=d->fixed_feedback ? d->fixed_feedback_ppm : EDGE_FEEDBACK_BASE_PPM;",
    '    const char *margin = getenv("EDGE_AUDIO_PHASE_PACING_US");':
        '''    const char *pacer = getenv("EDGE_LAB_PACER");
    const char *fixed = getenv("EDGE_LAB_FIXED_FEEDBACK_PPM");
    if (pacer && strcmp(pacer, "phase") && strcmp(pacer, "spacing")) return 2;
    if (fixed) {
        char *end = NULL;
        long ppm = strtol(fixed, &end, 10);
        if (!*fixed || !end || *end ||
                ppm < EDGE_FEEDBACK_MIN_PPM || ppm > EDGE_FEEDBACK_MAX_PPM) return 2;
        d.fixed_feedback = true;
        d.fixed_feedback_ppm = (int)ppm;
    }
    const char *margin = pacer && !strcmp(pacer, "spacing") ? NULL :
                         getenv("EDGE_AUDIO_PHASE_PACING_US");''',
    "    char json[768], pending[PATH_MAX];": "    char json[1152], pending[PATH_MAX];",
    r'        ",\"phase_pacing\":%u': r'''        ",\"lab_gain\":%u,\"lab_spacing_ms\":%u,\"lab_feedback_fixed\":%u,\"lab_rate_ppm\":%d"
        ",\"phase_pacing\":%u''',
    "        (unsigned)d->phase_pacing, d->phase_margin_us,":
        '''        atomic_load_explicit(&d->headphone_volume, memory_order_relaxed),
        atomic_load_explicit(&d->pacing_ms, memory_order_relaxed),
        (unsigned)d->fixed_feedback, d->feedback_ppm,
        (unsigned)d->phase_pacing, d->phase_margin_us,''',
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
