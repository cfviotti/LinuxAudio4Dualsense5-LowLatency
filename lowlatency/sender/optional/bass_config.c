/* Included by build.py before main. All feature settings are process-latched. */
static int bass_setting(const char *name, int fallback, int minimum, int maximum) {
    const char *value = getenv(name);
    if (!value) return fallback;
    size_t length = strlen(value);
    if (length == 0 || length > 4 || strspn(value, "0123456789") != length) return -1;
    int parsed = atoi(value);
    return parsed >= minimum && parsed <= maximum ? parsed : -1;
}

static bool configure_bass(struct data *d) {
    const char *enabled = getenv("EDGE_AUDIO_BASS_HAPTICS");
    if (enabled && strcmp(enabled, "0") && strcmp(enabled, "1")) return false;
    int level = bass_setting("EDGE_AUDIO_BASS_LEVEL", 32, 1, 127);
    int cutoff = bass_setting("EDGE_AUDIO_BASS_CUTOFF_HZ", 200, 20, 2000);
    if (level < 0 || cutoff < 0) return false;
    d->cfg.enabled = enabled && !strcmp(enabled, "1");
    if (d->cfg.enabled && !d->volume_only_state) return false;
    d->cfg.amp = level;
    d->cfg.gain = 1.0f;
    d->cfg.cutoff = (float)cutoff;
    return true;
}
