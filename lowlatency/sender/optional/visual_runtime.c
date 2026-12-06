/* Main-loop control file I/O, writer-owned DSP. Pack each tuning into one
 * atomic word so a block never mixes two control transactions. */
static unsigned pack_bass(unsigned level, unsigned cutoff, unsigned gain) {
    return level | (cutoff << 7) | (gain << 18);
}

static void refresh_bass(struct data *d) {
    if (!d->feature_tuning_path) return;
    int fd = open(d->feature_tuning_path, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return;
    struct stat st;
    char line[32];
    ssize_t n = -1;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == geteuid()
            && !(st.st_mode & 0077) && st.st_size > 0 && st.st_size < (off_t)sizeof(line)) {
        n = read(fd, line, sizeof(line));
        if (n != st.st_size) n = -1;
    }
    close(fd);
    if (n <= 0 || line[n - 1] != '\n') return;
    line[n - 1] = '\0';
    if (strspn(line, "0123456789 ") != (size_t)(n - 1)) return;
    unsigned level, cutoff, gain;
    char extra;
    if (sscanf(line, "%3u %4u %2u %c", &level, &cutoff, &gain, &extra) != 3
            || level < 1 || level > 127 || cutoff < 20 || cutoff > 2000 || gain > 80) return;
    char canonical[32];
    snprintf(canonical, sizeof(canonical), "%u %u %u", level, cutoff, gain);
    if (strcmp(canonical, line)) return;
    atomic_store_explicit(&d->bass_wanted, pack_bass(level, cutoff, gain), memory_order_relaxed);
}

static void apply_bass_settings(struct data *d) {
    unsigned value = atomic_load_explicit(&d->bass_wanted, memory_order_relaxed);
    if (value == atomic_load_explicit(&d->bass_applied, memory_order_relaxed)) return;
    unsigned cutoff = (value >> 7) & 2047;
    d->cfg.amp = value & 127;
    d->cfg.gain = (value >> 18) / 10.f;
    if (d->cfg.cutoff != cutoff) sub_set_cutoff(d, cutoff);
    atomic_store_explicit(&d->bass_applied, value, memory_order_relaxed);
}

static void publish_meters(struct data *d) {
    if (!d->feature_analyser || !d->meter_path) return;
    int bands[NBANDS], audio, haptic, mic;
    uint64_t at;
    pthread_mutex_lock(&d->lock);
    at = d->meter_at_ms;
    audio = d->ana_mem; haptic = d->ana_hap; mic = d->ana_mic;
    memcpy(bands, d->ana_bands, sizeof(bands));
    pthread_mutex_unlock(&d->lock);
    if (!at || at == d->meter_published_ms) return;

    char path[PATH_MAX];
    int n = snprintf(path, sizeof(path), "%s.XXXXXX", d->meter_path);
    if (n < 1 || n >= (int)sizeof(path)) return;
    int fd = mkstemp(path);
    if (fd < 0) return;
    FILE *file = fdopen(fd, "w");
    if (!file) { close(fd); unlink(path); return; }
    fprintf(file, "{\"pid\":%ld,\"monotonic_ms\":%" PRIu64 ",\"audio\":%d,\"haptic\":%d,\"mic\":%d,\"bands\":[",
            (long)getpid(), at, audio, haptic, mic);
    for (int i = 0; i < NBANDS; ++i) fprintf(file, "%s%d", i ? "," : "", bands[i]);
    fputs("]}\n", file);
    bool ok = !ferror(file);
    if (fclose(file) != 0 || !ok || rename(path, d->meter_path)) { unlink(path); return; }
    d->meter_published_ms = at;
}
