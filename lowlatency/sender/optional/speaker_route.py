"""Add a startup-latched upstream membrane speaker route to the FE24 sender."""


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one FE24 source anchor: {old[:76]}")
    return source.replace(old, new)


def apply(source):
    source = once(source, "bool neo_headset, neo34_headset;",
                  "bool neo_headset, neo34_headset;\n    bool speaker_route;")
    source = once(source, "int main(int argc, char **argv) {", """static bool configure_output_route(struct data *d) {
    const char *route = getenv("EDGE_AUDIO_ROUTE");
    if (route && strcmp(route, "jack") && strcmp(route, "speaker")) {
        fprintf(stderr, "EDGE_AUDIO_ROUTE must be jack or speaker.\\n");
        return false;
    }
    d->speaker_route = route && !strcmp(route, "speaker");
    d->cfg.jack = !d->speaker_route;
    return true;
}

int main(int argc, char **argv) {""")
    source = once(source, "    d.hidraw_fd = open(argv[3]",
                  "    if (!configure_output_route(&d)) return 79;\n    d.hidraw_fd = open(argv[3]")
    source = once(source, "    d.cfg.leds = 0; d.cfg.jack = 1;", "    d.cfg.leds = 0;")

    # Retain the mic, FE and latched-route guards. Jack gain only governs jack
    # playback; speaker gain is fixed for this first lab trial.
    source = once(source, """(!d->cfg.jack || d->cfg.microphone ||
            atomic_load_explicit(&d->headphone_volume, memory_order_relaxed) !=
                atomic_load_explicit(&d->neo_headset_gain, memory_order_relaxed)""",
                  """(d->cfg.jack != !d->speaker_route || d->cfg.microphone ||
            (d->cfg.jack && atomic_load_explicit(&d->headphone_volume, memory_order_relaxed) !=
                atomic_load_explicit(&d->neo_headset_gain, memory_order_relaxed))""")
    source = once(source, "r[8]=0x64;  // speaker_volume",
                  "r[8] = d->speaker_route ? 48 : 0x64;  // speaker_volume")
    source = once(source, "if (d->volume_only_state) {\n        // Experimental headset-volume-only",
                  "if (d->cfg.jack && d->volume_only_state) {\n        // Experimental headset-volume-only")
    source = once(source, "if (d->neo_headset) {\n        unsigned gain =",
                  "if (d->neo_headset && d->cfg.jack) {\n        unsigned gain =")

    # Both features share the extended packet. Either transform can select
    # that packet independently. The original Opus input and audio tag already
    # dispatch on cfg.jack: FL/FL and 0x93 for the speaker, FL/FR and 0x96 for jack.
    bass = "if (d->neo_headset && !d->cfg.enabled) {\n        size =" in source
    compact = "d->neo_headset && !d->cfg.enabled" if bass else "d->neo_headset"
    source = once(source, f"if ({compact}) {{\n        size =",
                  f"if (d->cfg.jack && {compact}) {{\n        size =")
    report = ("d->cfg.enabled ? 0x36u : " if bass else "") + (
        "d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u")
    source = once(source, f"({report})", f"(d->speaker_route ? 0x36u : {report})")
    if not bass:
        source = once(source, "        pkt[5]=pkt[6]=pkt[7]=pkt[8]=pkt[9] = 64;",
                      "        pkt[8] = d->compact_prefix8;\n        pkt[9] = d->neo_headset_fe;")

    # The upstream full state snapshot enables fields outside speaker playback.
    # Keep a zero-validity state block after the one upstream speaker setup.
    start = source.index("        memcpy(pkt + 13, STATE_SNAPSHOT, STATE_SNAP_SIZE);")
    end = source.index("        pkt[76] =", start)
    jack_state = source[start:end]
    source = once(source, jack_state, "        if (!d->speaker_route) {\n" +
                  "".join("    " + line for line in jack_state.splitlines(keepends=True)) + "        }\n")

    source = once(source, 'PW_KEY_NODE_NAME, "ds5_edge_research_only",',
                  'PW_KEY_NODE_NAME, d.speaker_route ? "ds5_edge_speaker_lab" : "ds5_edge_research_only",')
    description = 'd.speaker_route ? "DualSense Edge speaker (BT lab)" : "Edge Headphones (BT)"'
    source = once(source, 'PW_KEY_NODE_DESCRIPTION, "Edge Headphones (BT)",',
                  f"PW_KEY_NODE_DESCRIPTION, {description},")
    return once(source, 'pw_stream_new(edge_core, "Edge Headphones (BT)", sink_props)',
                f"pw_stream_new(edge_core, {description}, sink_props)")
