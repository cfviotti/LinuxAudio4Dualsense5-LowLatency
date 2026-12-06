// ds5_membrane_sink.c — nativer PipeWire-Sink fuer den DualSense-Membran-Speaker.
//
// Registriert ein Audio-Ausgabegeraet "DualSense BT Speaker". PipeWire liefert
// die PCM-Buffers ueber den Graph-Scheduler (praezises Timing). Wir akkumulieren
// 512-Frame-Bloecke, resampeln auf 480, Opus-encoden (CBR 160kbps) und schreiben
// Report 0x36 ans hidraw des Controllers.
//
// Reverse-engineered aus DS5_Bridge (AGPL v3) + SAxense (MPL 2.0). Siehe README.
//
// Build:  make   (oder siehe Makefile)

#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <spa/utils/result.h>
#include <opus.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdint.h>
#include <inttypes.h>
#include <glob.h>
#include <zlib.h>
#include <math.h>
#include <time.h>
#include <sys/stat.h>
#include <pthread.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <poll.h>
#include <errno.h>
#include <limits.h>
#include <ctype.h>
#include <signal.h>
#include <stdatomic.h>
#include <sys/ioctl.h>
#include <linux/hidraw.h>

static int address_ok(const char *s) {
    if (strlen(s) != 17) return 0;
    for (int i=0;i<17;i++) if (i % 3 == 2 ? s[i] != ':' : !isxdigit((unsigned char)s[i])) return 0;
    return 1;
}
static int device_ok(const char *s) {
    const char *p = "/dev/hidraw";
    if (strncmp(s,p,strlen(p))) return 0;
    s += strlen(p);
    if (!*s) return 0;
    for (;*s;s++) if (!isdigit((unsigned char)*s)) return 0;
    return 1;
}
static int verify_open_handle(int fd, const char *address) {
    struct stat st;
    struct hidraw_devinfo info = {0};
    char uniq[256];
    memset(uniq, 0xa5, sizeof(uniq));
    if (fstat(fd, &st) || !S_ISCHR(st.st_mode) ||
        ioctl(fd, HIDIOCGRAWINFO, &info) ||
        info.bustype != 5 || info.vendor != 0x054c || info.product != 0x0df2) return -1;
    int n = ioctl(fd, HIDIOCGRAWUNIQ(sizeof(uniq)), uniq);
    // An exact 17-byte Bluetooth address plus its terminating NUL is the
    // only accepted identity. Do not pass untrusted, truncated or full
    // nonterminated buffers to strlen()/strcasecmp().
    if (n != 18 || uniq[17] != '\0' || memchr(uniq, '\0', 17) != NULL ||
        !address_ok(uniq) || !address_ok(address) || strcasecmp(uniq,address)) return -1;
    return 0;
}
static void stop_loop(void *data, int signum);

#define SRC_RATE        48000
#define CHANNELS        2          // Opus an den Controller: stereo (DS5_Bridge)
#define SINK_CH         2          // PipeWire-Sink: 2 Kanaele = FL Membran / FR Haptik
#define CH_MEMBRANE     0          // FL -> Membran-Speaker
#define CH_HAPTIC       1          // FR -> Haptik (Subwoofer-Kette)
#define INPUT_BLOCK     512        // Frames pro Sende-Block (DS5_Bridge)
#define OPUS_FRAME      480        // Opus-Frame nach Resampling
#define OPUS_BITRATE    (200*8*100) // 160 kbps CBR -> exakt 200 byte/frame
#define SPEAKER_BYTES   200
#define REPORT_SIZE     398
#define STATE_SNAP_SIZE 63
#define FADE_SAMPLES    1920
#define PREROLL_PKTS    24
#define HAPTIC_N        64         // 0x12 sub-packet: 64 int8 samples @ 6 kHz
#define HAPTIC_DECIM    (INPUT_BLOCK / HAPTIC_N)  // 512/64 = 8  (48k -> 6k)
#define SUB_PI          3.14159265358979323846
#define CFG_CHECK_PKTS  96         // ~1s: Config-Datei auf Aenderung pruefen

// --- Web/API + Analyser -------------------------------------------------------
#define WEB_PORT_DEFAULT 8118
#define WEB_MAX_CLIENTS  8
#define FFT_N            512        // = INPUT_BLOCK (eine FFT pro Block)
#define NBANDS           28         // Spektrum-Baender fuer die Analyser-Anzeige

// --- Voice-In (Mikrofon ueber den 0xd4-Opus-Duplex-Stream) --------------------
#define MIC_RATE         48000      // Mic-Opus: 48 kHz mono, 10 ms (480 Samples)
#define MIC_FRAME        480
#define MIC_TOC          0xD4       // konstanter Opus-TOC der Mic-Frames (= "Marker")
#define MIC_VOL          0x40       // mic_volume im State-Snapshot wenn Mic an
#define MIC_RING_FRAMES  48000      // 1 s Mono-Ringpuffer (decoded PCM)
#define MIC_PREBUF       4800       // ~100 ms Jitter-Polster bevor die Source spielt

// --- "Rumble as Subwoofer": Bass an die Haptik-Aktuatoren ---------------------
// Die Membran hat keinen Tiefbass; die zwei Voice-Coil-Haptik-Aktuatoren sind
// quasi Koerperschall-Subwoofer. Wir spiegeln einen tiefpassgefilterten Mono-
// Bass auf die Haptik-Route (0x12). Parameter aus ~/.DS5/config, live nachladbar.
struct subcfg {
    int   enabled;     // default 1 (an)
    float cutoff;      // Tiefpass-Cutoff Hz, default 200
    float gain;        // Haptik-Gain, default 2.6
    int   amp;         // int8-Amplituden-Cap (<=127), default 64
    int   web;         // Web/API-Dienst an? default 1
    int   web_port;    // default 8118
    int   microphone;  // Voice-In (Mic-Duplex 0xFF) an? default 0 (opt-in)
    int   jack;        // 0 = interner Speaker (0x13), 1 = Kopfhoerer-Klinke (0x16)
    int   leds;        // LED-Analyser (Lightbar-Farbe + Player-VU) an? default 0
};

// --- DualSense 0x31/0x36 Konstanten (aus DS5_Bridge bt.cpp/audio.cpp) ----------
static const uint8_t STATE_SNAPSHOT[STATE_SNAP_SIZE] = {
    0xfd, 0xe3, 0x00, 0x00, 0x7f, 0x64,
    0x00, 0x09, 0x00, 0x10, 0x00, 0x00, 0x00, 0x00,  // mic_vol=0, power_save=mic_mute
    0,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0x0a, 0x04,0,0,0,0x01, 0x00, 0x00,0x00,0xff
};

// CRC-32 mit Sony-Seed 0xA2 (== zlib.crc32(0xA2 . data))
static uint32_t ds_crc(const uint8_t *data, size_t len) {
    uint8_t pre = 0xA2;
    uLong c = crc32(0L, &pre, 1);
    return (uint32_t) crc32(c, data, len);
}


/* Diagnostic-only scalar feedback. No input-report payload is retained. */
#define EDGE_FEEDBACK_BIN_NS 100000000ULL
#define EDGE_FEEDBACK_CONTROL_NS 2000000000ULL
#define EDGE_FEEDBACK_TARGET 23.13
#define EDGE_FEEDBACK_BASE_PPM (-64)
#define EDGE_FEEDBACK_MIN_PPM (-160)
#define EDGE_FEEDBACK_MAX_PPM (0)
struct feedback_bin { uint64_t index, sum; unsigned count; };
struct feedback_step {
    uint64_t tick, expected_ns;
    int old_ppm, new_ppm, raw_ppm, mean100;
    unsigned reads, buckets;
};

struct forecast_sample {
    uint64_t decision, expected_ns;
    int mean100;
    unsigned valid;
};
struct forecast_row {
    uint64_t expected_ns;
    unsigned decision, current_valid, used, reads, buckets;
    int mean100, prior4_mean100, lead100, base_raw, chosen_raw, applied_ppm;
    unsigned history_age_ms;
};
struct startup_guard_row {
    unsigned decision, code;
    int trend100, before_raw, after_raw;
};
struct feedback_activation {
    uint64_t arm_mono_ns, first_deadline_ns, forecast_start_total, steps_start_total;
    int prior_ppm;
};
struct data {
    struct pw_main_loop *loop;
    struct pw_stream *stream;
    struct spa_source *pull_timer;
    uint64_t pull_anchor_ns, pull_tick;
    bool pull_armed;
    int feedback_ppm;
    uint64_t feedback_next_control_ns;
    uint64_t feedback_total_triggers;
    uint64_t forecast_count, feedback_steps_total, feedback_epoch_decisions;
    uint64_t feedback_activation_total;
    struct feedback_activation feedback_activations[16];
    unsigned forecast_retained, forecast_used;
    unsigned startup_guard_released, startup_guard_release_decision;
    unsigned startup_guarded_decisions;
    struct startup_guard_row startup_guard_rows[256];
    struct forecast_sample forecast_history[3];
    struct forecast_row forecast_rows[256];
    pthread_t feedback_thread;
    bool feedback_thread_started;
    char feedback_address[18];
    _Atomic bool feedback_stop;
    _Atomic uint64_t feedback_last_valid_ns, feedback_candidate_ns;
    _Atomic unsigned feedback_seq, feedback_window_reads, feedback_window_buckets;
    _Atomic int feedback_requested_ppm, feedback_mean100;
    uint64_t feedback_valid_reports;
    unsigned feedback_valid_windows, feedback_reader_status, feedback_steps_count;
    struct feedback_step feedback_steps[256];
    unsigned pull_fail_reason;
    unsigned pull_previous_late;
    uint64_t pull_late_count, pull_late_max_ns, pull_late_last_tick;
    uint64_t pull_late_first_tick, pull_late_first_now_ns, pull_late_first_expected_ns;
    uint64_t pull_fail_now, pull_fail_expected, pull_fail_expirations, pull_fail_tick;
    int pull_fail_gate, pull_fail_rc;
    OpusEncoder *enc;
    OpusEncoder *encoders[2];
    bool neo_headset, neo34_headset;
    bool speaker_route;
    unsigned compact_prefix8, worker_poll_us;
    unsigned neo_headset_fe;
    _Atomic unsigned neo_headset_gain;
    _Atomic unsigned codec_wanted, codec_applied, block_observed, non512_callbacks, staging_carry_events;
    unsigned block_requested, block_attempted;
    int hidraw_fd;
    uint8_t seq, counter;
    int fade_pos;
    int preroll_done;

    float acc[INPUT_BLOCK * SINK_CH];    // Akkumulator: [FL Membran, FR Haptik]
    int acc_frames;
    int write_errors;                    // -> Controller weg -> Loop beenden

    // Subwoofer (Haptik-Bass)
    struct subcfg cfg;
    float bq_b0, bq_b1, bq_b2, bq_a1, bq_a2;   // Biquad-LP-Koeffizienten
    float bq_x1, bq_x2, bq_y1, bq_y2;          // Biquad-Zustand
    float dc_x1, dc_y1;                        // One-Pole DC-Blocker-Zustand
    char  cfg_path[256];
    time_t cfg_mtime;
#ifdef RESEARCH_WORKER
    _Atomic unsigned queue_head, queue_tail;
    _Atomic int worker_done;
    float worker_slots[8][INPUT_BLOCK * SINK_CH];
    pthread_t worker;
    bool phase_pacing;
    unsigned phase_margin_us, phase_count, phase_position;
    uint64_t phase_slot_ready[8], phase_ready, phase_last_ready, phase_anchor, phase_ordinal;
    int64_t phase_history[32];
    const char *reprime_path;
    uint64_t reprime_nonce;
    _Atomic unsigned reprime_requested, reprime_started, reprime_resumed;
    unsigned producer_generation;
    unsigned slot_generation[8];
#endif
#ifdef RESEARCH_CHUNK_DIAG
    int diag_enabled;
    _Atomic unsigned diag_seen, diag_corrupt, diag_empty, diag_invalid_buffer;
    _Atomic unsigned diag_rejected_geometry, diag_queue_full, diag_unadmitted_frames, diag_wrapped;
#endif
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
    const char *packet_stats_path;
    struct spa_source *packet_timer;
    unsigned packet_period_ms;
    uint64_t packet_stream_ms, packet_snapshot_ms, packet_last_attempt_us;
    unsigned packet_previous_sent;
    _Atomic unsigned packet_sent, packet_failed, packet_max_gap_us;
    _Atomic unsigned packet_max_write_us, packet_late_gaps, packet_last_meta;
#endif
    int   cfg_ctr;
    int   research_audio_only;
    _Atomic int research_failed;
    _Atomic int output_ready;
    _Atomic unsigned output_gate;
    int setup_attempted;
    int   minimal_state;
    int   volume_only_state;
    _Atomic unsigned headphone_volume, pacing_ms;
    const char *preset_path, *tuning_path;

    // Web/API + Analyser (gemeinsamer Zustand, durch lock geschuetzt)
    pthread_mutex_t lock;
    bool feature_analyser;
    const char *meter_path, *feature_tuning_path;
    uint64_t meter_at_ms, meter_published_ms;
    _Atomic unsigned bass_wanted, bass_applied;
    _Atomic bool led_touched;
    int   cfg_apply;                  // Web aenderte cutoff -> Audio-Thread neu rechnen
    volatile int web_clients;         // >0 -> Analyser (FFT) ueberhaupt rechnen
    int   ana_bands[NBANDS];          // 0..100 pro Band (Spektrum-Snapshot)
    int   ana_mem, ana_hap;           // 0..100 Pegel Membran / Haptik
    int   ana_mic;                    // 0..100 Pegel Mikrofon
    int   led_ctr, leds_was;          // LED-Sende-Takt / Zustandswechsel-Erkennung

    // Voice-In: hidraw-Reader-Thread -> Opus-Decode -> Ringpuffer -> PW-Source
    struct pw_stream *src_stream;     // "DualSense BT Mic"
    char  hidraw_path[64];
    pthread_mutex_t mic_lock;
    OpusDecoder *mic_decoder;
    struct spa_source *mic_error_event;
    struct spa_hook mic_listener;
    bool mic_dirty, mic_streaming;
    _Atomic uint64_t mic_decoded, mic_last_ms;
    float mic_ring[MIC_RING_FRAMES];
    int   mic_w, mic_r;               // Schreib-/Lese-Index (mono float)
    int   mic_ready;                  // 0 = Prebuffer (warte auf Polster), 1 = spielt
};

// The callback only performs lock-free atomics; it never waits on this gate.
#define OUTPUT_STOP 1u
#define OUTPUT_BUSY 2u
static void close_output_gate(struct data *d) {
    atomic_fetch_or_explicit(&d->output_gate, OUTPUT_STOP, memory_order_seq_cst);
}
static int reserve_output(struct data *d) {
    unsigned expected=0;
    return atomic_compare_exchange_strong_explicit(&d->output_gate, &expected,
        OUTPUT_BUSY, memory_order_seq_cst, memory_order_seq_cst);
}
static void complete_output(struct data *d) {
    atomic_fetch_and_explicit(&d->output_gate, ~OUTPUT_BUSY, memory_order_seq_cst);
}
#ifdef EDGE_EXPERIMENT_SETUP_COLLISION_CAS
#define OUTPUT_SETUP_FAILED 8u
// Atomically order setup collision failure against any earlier STOP.
static int stop_for_setup_collision(struct data *d) {
    unsigned state = atomic_load_explicit(&d->output_gate, memory_order_acquire);
    for (;;) {
        if (state & OUTPUT_STOP) return 0;
        unsigned desired = state | OUTPUT_STOP | OUTPUT_SETUP_FAILED;
        if (atomic_compare_exchange_weak_explicit(&d->output_gate, &state, desired,
                memory_order_acq_rel, memory_order_acquire)) return 1;
    }
}
#endif
// Main-loop thread only; deadline reports failure, not successful quiescence.
static int wait_output_quiescent(struct data *d, long limit_ms) {
    struct timespec start, now, nap={.tv_sec=0,.tv_nsec=1000000};
    if (clock_gettime(CLOCK_MONOTONIC,&start)) return -1;
    for (;;) {
        if (!(atomic_load_explicit(&d->output_gate,memory_order_seq_cst) & OUTPUT_BUSY)) return 0;
        if (clock_gettime(CLOCK_MONOTONIC,&now)) return -1;
        long long elapsed=(now.tv_sec-start.tv_sec)*1000000000LL+now.tv_nsec-start.tv_nsec;
        if (elapsed >= limit_ms*1000000LL) return -1;
        nanosleep(&nap,NULL);
    }
}
static bool send_led_release(struct data *d);
#define OUTPUT_LED_CLEANUP 16u
static void stop_loop(void *data, int signum) {
    struct data *d=data; (void)signum;
    if (d->cfg.leds) {
        atomic_fetch_or_explicit(&d->output_gate, OUTPUT_LED_CLEANUP, memory_order_seq_cst);
        if (!wait_output_quiescent(d, 250) && atomic_load_explicit(&d->led_touched, memory_order_acquire)) {
            unsigned expected = OUTPUT_LED_CLEANUP;
            if (atomic_compare_exchange_strong(&d->output_gate, &expected, OUTPUT_LED_CLEANUP | OUTPUT_BUSY)) {
                if (!send_led_release(d)) d->research_failed = 1;
                close_output_gate(d);
                complete_output(d);
            }
        }
    }
    close_output_gate(d);
#ifdef EDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT
    if (pw_main_loop_quit(d->loop) < 0) _Exit(125);
#else
    pw_main_loop_quit(d->loop);
#endif
}
// RBJ-Tiefpass-Biquad (Q=0.707, Butterworth) — Koeffizienten setzen.
static void sub_set_cutoff(struct data *d, float fc) {
    if (fc < 20.f) fc = 20.f;
    if (fc > SRC_RATE / 2 - 100) fc = SRC_RATE / 2 - 100;
    double w0 = 2.0 * SUB_PI * fc / SRC_RATE;
    double cw = cos(w0), sw = sin(w0);
    double alpha = sw / (2.0 * 0.7071);
    double b0 = (1 - cw) / 2, b1 = 1 - cw, b2 = (1 - cw) / 2;
    double a0 = 1 + alpha, a1 = -2 * cw, a2 = 1 - alpha;
    d->bq_b0 = b0 / a0; d->bq_b1 = b1 / a0; d->bq_b2 = b2 / a0;
    d->bq_a1 = a1 / a0; d->bq_a2 = a2 / a0;
    d->cfg.cutoff = fc;
}

// ~/.DS5/config lesen (key = value, '#'=Kommentar). Stiller No-op ohne Datei.
static void load_config(struct data *d) {
    FILE *f = fopen(d->cfg_path, "r");
    if (!f) return;
    char line[256], key[64], val[64];
    float new_cut = d->cfg.cutoff;
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        if (sscanf(line, " %63[a-zA-Z_] = %63s", key, val) == 2 ||
            sscanf(line, " %63[a-zA-Z_] %63s", key, val) == 2) {
            if (!strcmp(key, "subwoofer") || !strcmp(key, "enabled"))
                d->cfg.enabled = (!strcmp(val, "on") || !strcmp(val, "1") ||
                                  !strcmp(val, "true") || !strcmp(val, "yes"));
            else if (!strcmp(key, "cutoff_hz") || !strcmp(key, "cutoff"))
                new_cut = (float)atof(val);
            else if (!strcmp(key, "gain"))
                d->cfg.gain = (float)atof(val);
            else if (!strcmp(key, "amp")) {
                int a = atoi(val);
                d->cfg.amp = a < 1 ? 1 : (a > 127 ? 127 : a);
            }
            else if (!strcmp(key, "web"))
                d->cfg.web = (!strcmp(val, "on") || !strcmp(val, "1") ||
                              !strcmp(val, "true") || !strcmp(val, "yes"));
            else if (!strcmp(key, "web_port") || !strcmp(key, "port"))
                d->cfg.web_port = atoi(val);
            else if (!strcmp(key, "microphone") || !strcmp(key, "mic"))
                d->cfg.microphone = (!strcmp(val, "on") || !strcmp(val, "1") ||
                                     !strcmp(val, "true") || !strcmp(val, "yes"));
            else if (!strcmp(key, "output"))
                d->cfg.jack = (!strcmp(val, "jack") || !strcmp(val, "klinke") ||
                               !strcmp(val, "headphones") || !strcmp(val, "1"));
            else if (!strcmp(key, "leds"))
                d->cfg.leds = (!strcmp(val, "analyser") || !strcmp(val, "analyzer") ||
                               !strcmp(val, "on") || !strcmp(val, "1"));
        }
    }
    fclose(f);
    if (new_cut != d->cfg.cutoff) sub_set_cutoff(d, new_cut);
}

// Aktuelle Config zurueck in ~/.DS5/config schreiben (Web-Edit persistieren).
// Setzt cfg_mtime, damit der mtime-Reload dieselben Werte nicht erneut laedt.
static void save_config(struct data *d) {
    FILE *f = fopen(d->cfg_path, "w");
    if (!f) return;
    fprintf(f,
        "# DualSense BT Speaker — Konfiguration (live nachgeladen, ~1x/s).\n"
        "# Editierbar per Web-UI (http://localhost:%d) oder von Hand.\n"
        "\n"
        "# Audio-Ausgabe: 'speaker' = interne Membran, 'jack' = Kopfhoerer-Klinke.\n"
        "output    = %s\n"
        "\n"
        "# Rumble as Subwoofer: tiefpassgefilterter Bass an die Haptik-Aktuatoren.\n"
        "subwoofer = %s\n"
        "cutoff_hz = %.0f\n"
        "gain      = %.2f\n"
        "amp       = %d\n"
        "\n"
        "# Web/API-Dienst (Analyser + Tweak-UI), nur localhost.\n"
        "web       = %s\n"
        "web_port  = %d\n"
        "\n"
        "# Voice-In: DS5-Mikrofon als Aufnahmegeraet 'DualSense BT Mic'.\n"
        "# ACHTUNG: aktiviert den Mic-Duplex (Maske 0xFF) -> verseucht den\n"
        "# Gamepad-Input (Phantom-Stick). Nur einschalten, wenn du das Mic brauchst.\n"
        "microphone = %s\n"
        "\n"
        "# LED-Analyser: Lightbar-Farbe = Spektrum (Bass=Blau, Mitte=Rot, Hoehe=Weiss),\n"
        "# die 5 Player-LEDs als VU-Balken.\n"
        "leds      = %s\n",
        d->cfg.web_port, d->cfg.jack ? "jack" : "speaker",
        d->cfg.enabled ? "on" : "off", d->cfg.cutoff,
        d->cfg.gain, d->cfg.amp, d->cfg.web ? "on" : "off", d->cfg.web_port,
        d->cfg.microphone ? "on" : "off", d->cfg.leds ? "analyser" : "off");
    fclose(f);
    struct stat st;
    if (stat(d->cfg_path, &st) == 0) d->cfg_mtime = st.st_mtime;
}

// Default-Config beim ersten Start anlegen, damit der User die Params kennt.
static void write_default_config(struct data *d) {
    const char *home = getenv("HOME");
    if (!home) return;
    char dir[256];
    snprintf(dir, sizeof(dir), "%s/.DS5", home);
    mkdir(dir, 0755);
    save_config(d);
}

// Bass-Haptik aus dem 512-Frame-Block: mono -> LP -> DC-Block -> /8 -> 64 int8.
// Filtert ALLE 512 Samples (Reihenfolge!), behaelt je 8er-Gruppe das letzte.
static void build_haptic(struct data *d, const float *block512, uint8_t *hap) {
    if (!d->cfg.enabled) { memset(hap, 0, HAPTIC_N); return; }
    const int amp = d->cfg.amp;
    const float gain = d->cfg.gain;
    for (int i = 0; i < HAPTIC_N; i++) {
        float last = 0.f;
        for (int j = 0; j < HAPTIC_DECIM; j++) {
            int fr = i * HAPTIC_DECIM + j;
            float mono = block512[fr*SINK_CH + CH_HAPTIC];   // FR -> Haptik-Kanal
            float y = d->bq_b0*mono + d->bq_b1*d->bq_x1 + d->bq_b2*d->bq_x2
                      - d->bq_a1*d->bq_y1 - d->bq_a2*d->bq_y2;
            d->bq_x2 = d->bq_x1; d->bq_x1 = mono;
            d->bq_y2 = d->bq_y1; d->bq_y1 = y;
            last = y;
        }
        float dc = last - d->dc_x1 + 0.995f * d->dc_y1;   // DC-Blocker (~20 Hz HP)
        d->dc_x1 = last; d->dc_y1 = dc;
        int v = (int)lrintf(dc * gain * amp);
        if (v > amp) v = amp; else if (v < -amp) v = -amp;
        hap[i] = (uint8_t)(v & 0xFF);                     // int8 -> two's-complement byte
    }
}

// --- Analyser: 512-Punkt-FFT -> Baender, nur wenn ein Browser verbunden ist ---
static float g_hann[FFT_N];
static int   g_band_lo[NBANDS], g_band_hi[NBANDS];   // FFT-Bin-Bereich je Band
static float g_band_hz[NBANDS];                      // Band-Mittenfrequenz (Anzeige)
static int   g_ana_init = 0;

static void analyser_init(void) {
    for (int i = 0; i < FFT_N; i++)
        g_hann[i] = 0.5f * (1.f - cosf(2.f * (float)SUB_PI * i / (FFT_N - 1)));
    // Log-verteilte Baender von 40 Hz bis 16 kHz auf FFT-Bins abbilden.
    double f0 = 40.0, f1 = 16000.0;
    double binhz = (double)SRC_RATE / FFT_N;          // 93.75 Hz/Bin
    for (int b = 0; b < NBANDS; b++) {
        double lo = f0 * pow(f1 / f0, (double)b / NBANDS);
        double hi = f0 * pow(f1 / f0, (double)(b + 1) / NBANDS);
        int blo = (int)(lo / binhz), bhi = (int)(hi / binhz);
        if (blo < 1) blo = 1;
        if (bhi <= blo) bhi = blo + 1;
        if (bhi > FFT_N / 2) bhi = FFT_N / 2;
        g_band_lo[b] = blo; g_band_hi[b] = bhi;
        g_band_hz[b] = (float)sqrt(lo * hi);          // geometrische Mitte
    }
    g_ana_init = 1;
}

// Iterative Radix-2-FFT (in-place), N = FFT_N. re/im Laenge N.
static void fft512(float *re, float *im) {
    int n = FFT_N;
    for (int i = 1, j = 0; i < n; i++) {              // Bit-Reversal-Permutation
        int bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) { float t;
            t = re[i]; re[i] = re[j]; re[j] = t;
            t = im[i]; im[i] = im[j]; im[j] = t; }
    }
    for (int len = 2; len <= n; len <<= 1) {
        double ang = -2.0 * SUB_PI / len;
        float wr = (float)cos(ang), wi = (float)sin(ang);
        for (int i = 0; i < n; i += len) {
            float cr = 1.f, ci = 0.f;
            for (int k = 0; k < len / 2; k++) {
                int a = i + k, b = i + k + len / 2;
                float xr = re[b] * cr - im[b] * ci;
                float xi = re[b] * ci + im[b] * cr;
                re[b] = re[a] - xr; im[b] = im[a] - xi;
                re[a] += xr;        im[a] += xi;
                float ncr = cr * wr - ci * wi;
                ci = cr * wi + ci * wr; cr = ncr;
            }
        }
    }
}

static int db_to_level(float lin, float floor_db) {  // lin>0 -> 0..100
    float db = 20.f * log10f(lin + 1e-9f);
    int lv = (int)((db - floor_db) / (-floor_db) * 100.f);
    return lv < 0 ? 0 : (lv > 100 ? 100 : lv);
}

// Spektrum + Membran/Haptik-Pegel berechnen und unter lock als Snapshot ablegen.
static void analyser_compute(struct data *d, const float *block512,
                             const uint8_t *hap) {
    if (!g_ana_init) analyser_init();
    static float re[FFT_N], im[FFT_N];
    double energy[SINK_CH] = {0.};
    for (int i = 0; i < FFT_N; ++i) {
        for (int ch = 0; ch < (d->cfg.jack ? 2 : 1); ++ch) {
            double sample = block512[i * SINK_CH + ch];
            energy[ch] += sample * sample;
        }
    }
    int channel = energy[1] > energy[0] ? 1 : 0;
    double msum = d->cfg.jack ? (energy[0] + energy[1]) * .5 : energy[0];
    for (int i = 0; i < FFT_N; i++) {
        float mono = block512[i*SINK_CH + channel];
        re[i] = mono * g_hann[i];
        im[i] = 0.f;
    }
    fft512(re, im);
    int bands[NBANDS];
    for (int b = 0; b < NBANDS; b++) {
        double p = 0.0;
        for (int k = g_band_lo[b]; k < g_band_hi[b]; k++)
            p += (double)re[k]*re[k] + (double)im[k]*im[k];
        float mag = (float)(sqrt(p / (g_band_hi[b] - g_band_lo[b])) / (FFT_N / 2));
        bands[b] = db_to_level(mag, -80.f);
    }
    int mem = db_to_level((float)sqrt(msum / FFT_N), -70.f);
    // Haptik-Pegel aus den tatsaechlich gesendeten int8-Samples (RMS).
    double hsum = 0.0;
    for (int i = 0; i < HAPTIC_N; i++) {
        int s = hap ? (int8_t)hap[i] : 0;
        hsum += (double)s * s;
    }
    int hap_lv = db_to_level((float)sqrt(hsum / HAPTIC_N) / 127.f, -70.f);

    pthread_mutex_lock(&d->lock);
    for (int b = 0; b < NBANDS; b++) d->ana_bands[b] = bands[b];
    struct timespec at;
    if (!clock_gettime(CLOCK_MONOTONIC, &at))
        d->meter_at_ms = (uint64_t)at.tv_sec * 1000 + at.tv_nsec / 1000000;
    d->ana_mem = mem; d->ana_hap = hap_lv;
    pthread_mutex_unlock(&d->lock);
}

// --- LED-Analyser: Lightbar-Farbe + Player-VU via eigenem 0x31-Report ---------
// Bass -> Blau, Mitten -> Rot/Warm, Hoehen -> Weiss; Helligkeit = Pegel.
static bool send_led(struct data *d) {
    int b[NBANDS];
    pthread_mutex_lock(&d->lock);
    for (int i = 0; i < NBANDS; i++) b[i] = d->ana_bands[i];
    pthread_mutex_unlock(&d->lock);
    int lo = 0, mi = 0, hi = 0;
    for (int i = 0;  i < 9;      i++) lo += b[i];
    for (int i = 9;  i < 19;     i++) mi += b[i];
    for (int i = 19; i < NBANDS; i++) hi += b[i];
    lo /= 9; mi /= 10; hi /= (NBANDS - 19);                         // ~40-250 / 250-2k / 2k-16k
    // Farb-Mix (0..100 -> 0..255): Bass=Blau, Mitte=Rot/Warm(R+G), Hoehe=Weiss
    int r  = (int)((mi * 1.00f + hi * 0.70f) * 2.55f);
    int g  = (int)((hi * 1.00f + mi * 0.25f) * 2.55f);
    int bl = (int)((lo * 1.00f + hi * 0.50f) * 2.55f);
    if (r  > 255) r  = 255;
    if (g  > 255) g  = 255;
    if (bl > 255) bl = 255;
    int lvl = lo > mi ? lo : mi;
    if (hi > lvl) lvl = hi;                                          // Gesamtpegel
    static const uint8_t bar[6] = {0x00,0x01,0x03,0x07,0x0F,0x1F};   // VU links->rechts
    int seg = lvl * 5 / 100;
    if (seg > 5) seg = 5;
    if (seg < 0) seg = 0;

    uint8_t p[78]; memset(p, 0, sizeof(p));
    p[0]=0x31; p[1]=(d->seq<<4)&0xF0; p[2]=0x10;
    p[4]=0x04|0x10;                          // valid_flag1: Lightbar + Player
    p[45]=0x02;                              // led_brightness (Player-LEDs)
    p[46]=bar[seg];                          // player_leds (VU-Balken)
    p[47]=(uint8_t)r; p[48]=(uint8_t)g; p[49]=(uint8_t)bl;
    uint32_t crc = ds_crc(p, 74);
    p[74]=crc&0xFF; p[75]=(crc>>8)&0xFF; p[76]=(crc>>16)&0xFF; p[77]=(crc>>24)&0xFF;
    return write(d->hidraw_fd, p, sizeof(p)) == (ssize_t)sizeof(p);
}

// LED-Steuerung ans System zurueckgeben (valid_flag1 RELEASE_LEDS = 0x08).
static bool send_led_release(struct data *d) {
    uint8_t p[78]; memset(p, 0, sizeof(p));
    p[0]=0x31; p[2]=0x10; p[4]=0x08;
    uint32_t crc = ds_crc(p, 74);
    p[74]=crc&0xFF; p[75]=(crc>>8)&0xFF; p[76]=(crc>>16)&0xFF; p[77]=(crc>>24)&0xFF;
    return write(d->hidraw_fd, p, sizeof(p)) == (ssize_t)sizeof(p);
}

// --- 0x36-Paket bauen + senden ------------------------------------------------
#ifdef EDGE_RESEARCH_MATCHED_SLOT
/* The main loop updates this setting. The audio worker reads it once per report. */
static atomic_int research_control_slot = 64;
static int parse_control_slot(const char *text, size_t size) {
    if (size < 1 || size > 3 || (size > 1 && text[0] == '0')) return -1;
    int value = 0;
    for (size_t i = 0; i < size; ++i) {
        if (text[i] < '0' || text[i] > '9') return -1;
        value = value * 10 + text[i] - '0';
    }
    return value <= 255 ? value : -1;
}

static int research_control_slot_init(void) {
    const char *text = getenv("EDGE_RESEARCH_CONTROL_SLOT");
    int value = text ? parse_control_slot(text, strlen(text)) : -1;
    if (value < 0) return -1;
    atomic_store_explicit(&research_control_slot, value, memory_order_relaxed);
    return 0;
}

struct tuning {
    unsigned gain, pacing, sample_ms, frames, low_delay;
};

static void read_tuning(const char *path, struct tuning *settings) {
    if (!path) return;
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0) return;
    struct stat info;
    char text[96];
    ssize_t length = -1;
    if (!fstat(fd, &info) && S_ISREG(info.st_mode))
        length = read(fd, text, sizeof(text) - 1);
    close(fd);
    if (length < 1 || text[length - 1] != '\n') return;
    text[length] = '\0';
    struct tuning value;
    char extra;
    if (sscanf(text, "%3u %2u %4u %3u %1u %c", &value.gain, &value.pacing,
               &value.sample_ms, &value.frames, &value.low_delay, &extra) != 5) return;
    if (value.gain > 127 || value.pacing > 10
            || (value.sample_ms != 125 && value.sample_ms != 250 && value.sample_ms != 500 && value.sample_ms != 1000)
            || (value.frames != 128 && value.frames != 256 && value.frames != 512)
            || value.low_delay > 1) return;
    *settings = value;
}

static void request_block_size(struct data *d, unsigned frames) {
    if (!d->stream || !frames || frames == d->block_attempted) return;
    d->block_attempted = frames;
    char request[24];
    snprintf(request, sizeof(request), "%u/%u", frames, SRC_RATE);
    const struct spa_dict_item item = SPA_DICT_ITEM_INIT(PW_KEY_NODE_LATENCY, request);
    const struct spa_dict props = SPA_DICT_INIT(&item, 1);
    if (pw_stream_update_properties(d->stream, &props) < 0)
        fprintf(stderr, "Could not publish live PipeWire block request\n");
    else
        d->block_requested = frames;
}

static void destroy_encoders(struct data *d) {
    for (unsigned mode = 0; mode < 2; ++mode) {
        if (d->encoders[mode])
            opus_encoder_destroy(d->encoders[mode]);
        d->encoders[mode] = NULL;
    }
}

static bool init_encoders(struct data *d, unsigned selected) {
    const int modes[] = {OPUS_APPLICATION_AUDIO, OPUS_APPLICATION_RESTRICTED_LOWDELAY};
    for (unsigned mode = 0; mode < 2; ++mode) {
        int error;
        OpusEncoder *encoder = opus_encoder_create(SRC_RATE, CHANNELS, modes[mode], &error);
        d->encoders[mode] = encoder;
        if (error != OPUS_OK || !encoder ||
            opus_encoder_ctl(encoder, OPUS_SET_BITRATE(OPUS_BITRATE)) != OPUS_OK ||
            opus_encoder_ctl(encoder, OPUS_SET_VBR(0)) != OPUS_OK ||
            opus_encoder_ctl(encoder, OPUS_SET_COMPLEXITY(0)) != OPUS_OK) {
            destroy_encoders(d);
            return false;
        }
    }
    atomic_init(&d->codec_wanted, selected);
    atomic_init(&d->codec_applied, selected);
    d->enc = d->encoders[selected];
    return true;
}

static void switch_encoder(struct data *d) {
    unsigned next = atomic_load_explicit(&d->codec_wanted, memory_order_relaxed);
    if (!d->encoders[next] || d->enc == d->encoders[next]) return;
    if (opus_encoder_ctl(d->encoders[next], OPUS_RESET_STATE) == OPUS_OK) {
        d->enc = d->encoders[next];
        atomic_store_explicit(&d->codec_applied, next, memory_order_relaxed);
    }
}

#ifdef EDGE_LOCAL_PACKET_TELEMETRY
static void set_packet_period(struct data *d, unsigned interval_ms);
#endif


/* Main-loop only. A command present when the sender starts is consumed. */
static void read_reprime_command(struct data *d, int current_fe, bool initial) {
    if (!d->reprime_path) return;
    int fd = open(d->reprime_path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0) return;
    struct stat info;
    char text[32];
    ssize_t length = -1;
    if (!fstat(fd, &info) && S_ISREG(info.st_mode) && info.st_uid == geteuid()
            && !(info.st_mode & 0077))
        length = read(fd, text, sizeof(text));
    close(fd);
    if (length < 4 || length >= sizeof(text) || text[length - 1] != '\n'
            || text[0] < '1' || text[0] > '9') return;
    text[length] = '\0';
    uint64_t nonce;
    unsigned fe;
    char extra;
    if (sscanf(text, "%19" SCNu64 " %3u %c", &nonce, &fe, &extra) != 2 || fe > 255)
        return;
    if (initial) {
        d->reprime_nonce = nonce;
    } else if (current_fe == (int)fe && nonce > d->reprime_nonce) {
        d->reprime_nonce = nonce;
        atomic_fetch_add_explicit(&d->reprime_requested, 1, memory_order_release);
    }
}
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

static void reload_control_slot(void *data, uint64_t expirations) {
    (void)expirations;
    struct data *d = data;
    struct tuning settings = { .gain = atomic_load_explicit(&d->headphone_volume, memory_order_relaxed),
                               .pacing = atomic_load_explicit(&d->pacing_ms, memory_order_relaxed),
                               .frames = d->block_attempted,
                               .low_delay = atomic_load_explicit(&d->codec_wanted, memory_order_relaxed),
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
                               .sample_ms = d->packet_period_ms,
#endif
    };
    refresh_bass(d);
    publish_meters(d);
    read_tuning(d->tuning_path, &settings);
    atomic_store_explicit(&d->headphone_volume, settings.gain, memory_order_relaxed);
    atomic_store_explicit(&d->pacing_ms, settings.pacing, memory_order_relaxed);
    atomic_store_explicit(&d->codec_wanted, settings.low_delay, memory_order_relaxed);
    request_block_size(d, settings.frames);
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
    if (settings.sample_ms != d->packet_period_ms)
        set_packet_period(d, settings.sample_ms);
#endif

    const char *path = d->preset_path;
    if (!path) return;
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0) return;

    struct stat info;
    char saved[5];
    ssize_t size = -1;
    if (!fstat(fd, &info) && S_ISREG(info.st_mode))
        size = read(fd, saved, sizeof(saved));
    close(fd);

    if (size < 2 || size > 4 || saved[size - 1] != '\n') return;
    int value = parse_control_slot(saved, (size_t)size - 1);
    if (value < 0) return;

    int previous = atomic_exchange_explicit(&research_control_slot, value, memory_order_relaxed);
    if (previous != value)
        fprintf(stderr, "FE%d selected for upcoming audio reports\n", value);
    read_reprime_command(d, value, false);
}

static int start_control_slot_timer(struct data *d, struct pw_loop *loop) {
    if (!d->preset_path && !d->tuning_path && !d->feature_tuning_path && !d->meter_path) return 0;
    if (!atomic_is_lock_free(&research_control_slot)) return -1;

    struct spa_source *timer = pw_loop_add_timer(loop, reload_control_slot, d);
    struct timespec period = { .tv_nsec = 200 * 1000 * 1000 };
    if (!timer) return -1;
    return pw_loop_update_timer(loop, timer, &period, &period, false);
}
#endif
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
static uint64_t packet_clock_us(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) return 0;
    return (uint64_t)now.tv_sec * 1000000 + (uint64_t)now.tv_nsec / 1000;
}


/* PCM-ready phase relative to the nominal 512-source-frame, 48 kHz clock. */
static uint64_t phase_deadline(struct data *d, uint64_t ready, uint64_t now) {
    if (!d->phase_last_ready || ready < d->phase_last_ready ||
            ready - d->phase_last_ready > 60000) {
        d->phase_anchor = ready;
        d->phase_ordinal = 0;
        d->phase_count = 0;
        d->phase_position = 0;
    }
    d->phase_last_ready = ready;
    uint64_t ideal = d->phase_anchor + d->phase_ordinal++ * 32000 / 3;
    d->phase_history[d->phase_position++ % 32] = (int64_t)ready - (int64_t)ideal;
    if (d->phase_count < 32) d->phase_count++;
    int64_t sorted[32];
    for (unsigned i = 0; i < d->phase_count; i++) {
        int64_t phase = d->phase_history[i];
        unsigned insert = i;
        while (insert && sorted[insert - 1] > phase) {
            sorted[insert] = sorted[insert - 1];
            insert--;
        }
        sorted[insert] = phase;
    }
    unsigned p90 = (d->phase_count * 9 + 9) / 10 - 1;
    int64_t preferred = (int64_t)ideal + sorted[p90] + d->phase_margin_us;
    uint64_t target = preferred > 0 ? (uint64_t)preferred : now;
    if (target > ready + 5000) target = ready + 5000;
    if (d->packet_last_attempt_us && target < d->packet_last_attempt_us + 9700)
        target = d->packet_last_attempt_us + 9700;
    return target > now ? target : now;
}
static uint64_t pace_next_report(struct data *d) {
    uint64_t now = packet_clock_us();
    unsigned pacing = atomic_load_explicit(&d->pacing_ms, memory_order_relaxed);
    if (!now) return now;
    uint64_t target;
    if (d->phase_pacing && d->phase_ready) {
        target = phase_deadline(d, d->phase_ready, now);
    } else {
        if (!pacing || !d->packet_last_attempt_us) return now;
        target = d->packet_last_attempt_us + (uint64_t)pacing * 1000;
    }
    if (target <= now) return now;
    struct timespec deadline = {
        .tv_sec = target / 1000000, .tv_nsec = (target % 1000000) * 1000,
    };
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &deadline, NULL) == EINTR) {}
    return packet_clock_us();
}

static void packet_record_max(_Atomic unsigned *target, uint64_t value) {
    unsigned limit = value > UINT_MAX ? UINT_MAX : (unsigned)value;
    unsigned previous = atomic_load_explicit(target, memory_order_relaxed);
    while (limit > previous && !atomic_compare_exchange_weak_explicit(
            target, &previous, limit, memory_order_relaxed, memory_order_relaxed)) {}
}

static void packet_record_write(struct data *d, const uint8_t *report,
                                uint64_t started_us, bool written) {
    if (started_us) {
        uint64_t finished_us = packet_clock_us();
        if (finished_us >= started_us)
            packet_record_max(&d->packet_max_write_us, finished_us - started_us);
        if (d->packet_last_attempt_us && started_us >= d->packet_last_attempt_us) {
            uint64_t gap = started_us - d->packet_last_attempt_us;
            packet_record_max(&d->packet_max_gap_us, gap);
            if (gap > 16000)
                atomic_fetch_add_explicit(&d->packet_late_gaps, 1, memory_order_relaxed);
        }
        d->packet_last_attempt_us = started_us;
    }
    unsigned meta = (unsigned)report[9] << 8 | report[10];
    atomic_store_explicit(&d->packet_last_meta, meta, memory_order_relaxed);
    if (written)
        atomic_fetch_add_explicit(&d->packet_sent, 1, memory_order_relaxed);
    else
        atomic_fetch_add_explicit(&d->packet_failed, 1, memory_order_relaxed);
}

static int64_t mic_age(struct data *d, uint64_t now_ms);

static void publish_packet_stats(void *data, uint64_t expirations) {
    (void)expirations;
    struct data *d = data;
    uint64_t now_ms = packet_clock_us() / 1000;
    if (!now_ms || !d->packet_stats_path) return;
    unsigned sent = atomic_load_explicit(&d->packet_sent, memory_order_relaxed);
    unsigned failed = atomic_load_explicit(&d->packet_failed, memory_order_relaxed);
    unsigned gap = atomic_exchange_explicit(&d->packet_max_gap_us, 0, memory_order_relaxed);
    unsigned write_time = atomic_exchange_explicit(&d->packet_max_write_us, 0, memory_order_relaxed);
    unsigned late = atomic_exchange_explicit(&d->packet_late_gaps, 0, memory_order_relaxed);
    unsigned meta = atomic_load_explicit(&d->packet_last_meta, memory_order_relaxed);
    unsigned queue_full = atomic_load_explicit(&d->diag_queue_full, memory_order_relaxed);
    unsigned frames = atomic_load_explicit(&d->diag_unadmitted_frames, memory_order_relaxed);
    unsigned bass = atomic_load_explicit(&d->bass_applied, memory_order_relaxed);
    char json[1536], pending[PATH_MAX];
    int length = snprintf(json, sizeof(json),
        "{\"sample_ms\":%" PRIu64 ",\"stream\":%" PRIu64 ",\"window_ms\":%" PRIu64
        ",\"sent\":%u,\"window_sent\":%u,\"failed\":%u,\"max_gap_us\":%u"
        ",\"mic_decoded\":%" PRIu64 ",\"mic_age_ms\":%" PRId64
        ",\"max_write_us\":%u,\"late_gaps\":%u,\"fe\":%u,\"counter\":%u"
        ",\"queue_full\":%u,\"unadmitted_frames\":%u,\"sample_period_ms\":%u"
        ",\"codec_applied\":%u,\"block_requested\":%u,\"block_observed\":%u"
        ",\"non512_callbacks\":%u,\"staging_carry_events\":%u,\"reprime_available\":%u,\"reprime_requested\":%u,\"reprime_started\":%u,\"reprime_resumed\":%u"
        ",\"feature_pid\":%ld,\"feature_route\":\"%s\",\"feature_bass\":%u,\"feature_leds\":%u"
        ",\"feature_mic\":%u,\"feature_analyser\":%u,\"feature_bass_level\":%u,\"feature_bass_cutoff_hz\":%u,\"feature_bass_gain_tenths\":%u"
        ",\"phase_pacing\":%u,\"phase_margin_us\":%u,\"headset_report_id\":%u,\"compact_prefix8\":%u,\"worker_poll_us\":%u}\n",
        now_ms, d->packet_stream_ms, now_ms - d->packet_snapshot_ms, sent,
        sent - d->packet_previous_sent, failed, gap, atomic_load(&d->mic_decoded), mic_age(d, now_ms), write_time, late, meta >> 8,
        meta & 0xff, queue_full, frames, d->packet_period_ms,
        atomic_load_explicit(&d->codec_applied, memory_order_relaxed), d->block_requested,
        atomic_load_explicit(&d->block_observed, memory_order_relaxed),
        atomic_load_explicit(&d->non512_callbacks, memory_order_relaxed),
        atomic_load_explicit(&d->staging_carry_events, memory_order_relaxed),
        (unsigned)(d->reprime_path != NULL),
        atomic_load_explicit(&d->reprime_requested, memory_order_acquire),
        atomic_load_explicit(&d->reprime_started, memory_order_acquire),
        atomic_load_explicit(&d->reprime_resumed, memory_order_acquire),
        (long)getpid(), d->speaker_route ? "speaker" : "jack", (unsigned)d->cfg.enabled, (unsigned)d->cfg.leds,
        (unsigned)d->cfg.microphone, (unsigned)d->feature_analyser, bass & 127, (bass >> 7) & 2047, bass >> 18,
        (unsigned)d->phase_pacing, d->phase_margin_us, (d->cfg.microphone || d->speaker_route ? 0x36u : d->cfg.enabled ? 0x36u : d->neo34_headset ? 0x34u : d->neo_headset ? 0x35u : 0x36u), d->compact_prefix8, d->worker_poll_us);
    d->packet_snapshot_ms = now_ms;
    d->packet_previous_sent = sent;
    if (length <= 0 || length >= (int)sizeof(json)) return;
    int path_length = snprintf(pending, sizeof(pending), "%s.next", d->packet_stats_path);
    if (path_length <= 0 || path_length >= (int)sizeof(pending)) return;
    int fd = open(pending, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600);
    if (fd < 0) return;
    ssize_t size = write(fd, json, (size_t)length);
    int closed = close(fd);
    if (size == length && closed == 0 && rename(pending, d->packet_stats_path) == 0) return;
    unlink(pending);
}

static void set_packet_period(struct data *d, unsigned interval_ms) {
    if (!d->packet_timer || !interval_ms) return;
    struct timespec period = { .tv_sec = interval_ms / 1000,
                               .tv_nsec = (interval_ms % 1000) * 1000000L };
    if (pw_loop_update_timer(pw_main_loop_get_loop(d->loop), d->packet_timer,
                             &period, &period, false) == 0)
        d->packet_period_ms = interval_ms;
}

static void start_packet_stats(struct data *d, struct pw_loop *loop, unsigned interval_ms) {
    const char *path = getenv("EDGE_PACKET_STATS_FILE");
    if (!path) return;
    atomic_init(&d->packet_sent, 0);
    atomic_init(&d->packet_failed, 0);
    atomic_init(&d->packet_max_gap_us, 0);
    atomic_init(&d->packet_max_write_us, 0);
    atomic_init(&d->packet_late_gaps, 0);
    atomic_init(&d->packet_last_meta, 0);
    d->packet_stream_ms = d->packet_snapshot_ms = packet_clock_us() / 1000;
    d->packet_timer = pw_loop_add_timer(loop, publish_packet_stats, d);
    set_packet_period(d, interval_ms);
    if (d->packet_period_ms)
        d->packet_stats_path = path;
}
#endif
static bool neo34_nearby_fe(unsigned fe) {
    return fe <= 28;
}

static bool neo34_upper_fe(unsigned fe) {
    return fe >= 33 && fe <= 36;
}

static bool neo_headset_supported_fe(unsigned fe, bool exploratory) {
    return exploratory ? fe == 28 : fe == 32 || fe == 48 || fe == 255;
}

static void send_block(struct data *d, const float *block512) {
    if (d->neo_headset && (d->cfg.jack != !d->speaker_route ||
            (d->cfg.jack && atomic_load_explicit(&d->headphone_volume, memory_order_relaxed) !=
                atomic_load_explicit(&d->neo_headset_gain, memory_order_relaxed))
#ifdef EDGE_RESEARCH_MATCHED_SLOT
            || atomic_load_explicit(&research_control_slot, memory_order_relaxed) != (int)d->neo_headset_fe
#endif
            )) {
        close_output_gate(d);
        d->research_failed = 1;
        pw_main_loop_quit(d->loop);
        return;
    }
    apply_bass_settings(d);
    // Web-UI aenderte den Cutoff -> Biquad hier (Audio-Thread) neu rechnen.
    pthread_mutex_lock(&d->lock);
    if (d->cfg_apply) { sub_set_cutoff(d, d->cfg.cutoff); d->cfg_apply = 0; }
    pthread_mutex_unlock(&d->lock);

    // Config-Datei ~1x/s auf Aenderung pruefen -> live an/aus + Param-Tweak.
    if (!d->research_audio_only && ++d->cfg_ctr >= CFG_CHECK_PKTS) {
        d->cfg_ctr = 0;
        struct stat st;
        if (stat(d->cfg_path, &st) == 0 && st.st_mtime != d->cfg_mtime) {
            pthread_mutex_lock(&d->lock);
            d->cfg_mtime = st.st_mtime;
            load_config(d);             // externer Datei-Edit (nicht via Web-UI)
            pthread_mutex_unlock(&d->lock);
        }
    }
    // Resample 512 -> 480 (linear), Fade-In, Float fuer opus_encode_float
    float out[OPUS_FRAME * CHANNELS];   // stereo fuer Opus (Controller erwartet 2ch)
#ifdef EDGE_EXPERIMENT_EXACT_RATIO
    double step = (double)INPUT_BLOCK / OPUS_FRAME;
#else
    double step = (double)(INPUT_BLOCK - 1) / (OPUS_FRAME - 1);
#endif
    for (int i = 0; i < OPUS_FRAME; i++) {
        double src = i * step;
        int idx = (int)src;
        int nxt = idx < INPUT_BLOCK - 1 ? idx + 1 : idx;
        float frac = (float)(src - idx);
        float la = block512[idx*SINK_CH + CH_MEMBRANE];  // FL
        float lb = block512[nxt*SINK_CH + CH_MEMBRANE];
        float lv = la + (lb - la) * frac;
        float rv = lv;                                   // Speaker: Mono (R=L)
        if (d->cfg.jack) {                               // Klinke: echtes Stereo (R=FR)
            float ra = block512[idx*SINK_CH + CH_HAPTIC];
            float rb = block512[nxt*SINK_CH + CH_HAPTIC];
            rv = ra + (rb - ra) * frac;
        }
        if (d->fade_pos < FADE_SAMPLES) {
            int s = d->fade_pos + i;
            if (s < FADE_SAMPLES) { float g=(float)s/FADE_SAMPLES; lv*=g; rv*=g; }
        }
        out[i*CHANNELS] = lv; out[i*CHANNELS+1] = rv;
    }
    if (d->fade_pos < FADE_SAMPLES) d->fade_pos += OPUS_FRAME;

    uint8_t opus[SPEAKER_BYTES];
    switch_encoder(d);
    int n = opus_encode_float(d->enc, out, OPUS_FRAME, opus, SPEAKER_BYTES);
    if (n != SPEAKER_BYTES) {
        close_output_gate(d);
        d->research_failed = 1;
        pw_main_loop_quit(d->loop);
        return;
    }

    uint8_t pkt[REPORT_SIZE];
    memset(pkt, 0, sizeof(pkt));
    size_t size = REPORT_SIZE;
    if (d->cfg.jack && d->neo_headset && !d->cfg.enabled && !d->cfg.microphone) {
        size = d->neo34_headset ? 270 : 334;
        pkt[0] = d->neo34_headset ? 0x34 : 0x35;
        pkt[1] = (d->seq & 0x0f) << 4;
        pkt[2] = 0x91;
        pkt[3] = 7;
        pkt[4] = 0xfe;
        pkt[8] = d->compact_prefix8;
        pkt[9] = d->neo_headset_fe;
        pkt[10] = d->counter;
        pkt[11] = 0x96;
        pkt[12] = SPEAKER_BYTES;
        memcpy(pkt + 13, opus, SPEAKER_BYTES);
    } else {
        pkt[0] = 0x36;
        pkt[1] = (d->seq & 0x0F) << 4;
        // 0x11 config: mask 0xFE (Bit0 clear = KEIN Mic-Capture/Duplex -> kein d4-
        // Stream im Input-Channel). DS5_Bridge nutzt 0xFF (Bit0=1) fuer Voice-Chat-
        // Duplex; wir wollen nur Speaker -> Bit0 raus. Verifiziert mit init_probe.py.
        // Maske 0xFE = nur Speaker (kein Mic-Duplex). 0xFF = Mic-Duplex AN (Voice-In),
        // bringt aber den d4-Stream zurueck -> Gamepad-Input wird verseucht.
        pkt[2] = 0x11 | 0x80;  pkt[3] = 7;  pkt[4] = d->cfg.microphone ? 0xFF : 0xFE;
        pkt[8] = d->compact_prefix8;
        pkt[9] = d->neo_headset_fe;
#ifdef EDGE_RESEARCH_MATCHED_SLOT
        pkt[9] = atomic_load_explicit(&research_control_slot, memory_order_relaxed);
#endif
        pkt[10] = d->counter;
        pkt[11] = 0x10 | 0x80; pkt[12] = STATE_SNAP_SIZE;
        if (!d->speaker_route) {
            memcpy(pkt + 13, STATE_SNAPSHOT, STATE_SNAP_SIZE);
            unsigned gain = atomic_load_explicit(&d->headphone_volume, memory_order_relaxed);
            pkt[13 + 4] = gain;
            if (d->volume_only_state) {
                memset(pkt + 13, 0, STATE_SNAP_SIZE);
                pkt[13] = 0x10; pkt[13 + 4] = gain;
            } else if (d->minimal_state) {
                // Experimental: retain audio route and volume validity only. This
                // does not promise microphone hardware is muted or gamepad-safe.
                pkt[13] = 0xb0; pkt[14] = 0x80; pkt[13 + 38] = 0x00;
            }
        }
        if (d->cfg.microphone) {
            /* Setup requested mic gain and unmute once. Leave subsequent
               hardware mute/volume changes to the controller and its driver. */
            pkt[13] &= ~0x40;
            pkt[14] &= ~0x02;
        }
        pkt[76] = 0x12 | 0x80; pkt[77] = HAPTIC_N;
        build_haptic(d, block512, pkt + 78);               // Haptik = Subwoofer-Bass
        pkt[142] = (d->cfg.jack ? 0x16 : 0x13) | 0x80;     // 0x13 Speaker / 0x16 Klinke
        pkt[143] = SPEAKER_BYTES;
        memcpy(pkt + 144, opus, n);                         // Rest ist 0 (CBR=200)
    }
    uint32_t crc = ds_crc(pkt, size - 4);
    for (size_t i = 0; i < 4; ++i) pkt[size - 4 + i] = (uint8_t)(crc >> (8 * i));

#ifdef EDGE_LOCAL_PACKET_TELEMETRY
    uint64_t started_us = (d->phase_pacing || d->packet_stats_path ||
        atomic_load_explicit(&d->pacing_ms, memory_order_relaxed)) ? pace_next_report(d) : 0;
#endif
    if (!reserve_output(d)) return;
#ifdef EDGE_GATE_TEST_HOOK
    edge_gate_test_before_write();
#endif
    ssize_t result = write(d->hidraw_fd, pkt, size);
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
    if (d->packet_stats_path)
        packet_record_write(d, pkt, started_us, result == (ssize_t)size);
    else
        d->packet_last_attempt_us = started_us;
#endif
    if (result != (ssize_t)size) {
        // Controller weg -> nach ~0.5s aufgeben, systemd startet uns neu.
        close_output_gate(d);
        d->research_failed = 1;
        complete_output(d);
        pw_main_loop_quit(d->loop);
        return;
    } else {
        complete_output(d);
        d->write_errors = 0;
    }
    d->seq = (d->seq + 1) & 0x0F;
    d->counter = (d->counter + 1) & 0xFF;

    if ((d->feature_analyser || d->cfg.leds) && ++d->led_ctr >= 5) {
        d->led_ctr = 0;
        analyser_compute(d, block512, pkt[0] == 0x36 ? pkt + 78 : NULL);
        if (d->cfg.leds && reserve_output(d)) {
            if (send_led(d)) {
                atomic_store_explicit(&d->led_touched, true, memory_order_release);
            } else {
                close_output_gate(d);
                d->research_failed = 1;
                pw_main_loop_quit(d->loop);
            }
            complete_output(d);
        }
    }
}

#ifdef RESEARCH_WORKER
// Linearize stop vs full-queue failure in the existing output gate.
#define OUTPUT_QUEUE_FAILED 4u
static void stop_for_queue_full(struct data *d) {
    unsigned state=atomic_load_explicit(&d->output_gate,memory_order_acquire);
    for (;;) {
        if (state & OUTPUT_STOP) return;
        unsigned desired=state | OUTPUT_STOP | OUTPUT_QUEUE_FAILED;
        if (atomic_compare_exchange_weak_explicit(&d->output_gate,&state,desired,
                memory_order_acq_rel,memory_order_acquire)) {
            atomic_store_explicit(&d->research_failed,1,memory_order_release);
            return;
        }
    }
}
// SPSC queue: producer is PipeWire callback; worker alone encodes/writes.
static int worker_push(struct data *d, const float *block, unsigned generation) {
    unsigned h = atomic_load_explicit(&d->queue_head, memory_order_relaxed);
    unsigned t = atomic_load_explicit(&d->queue_tail, memory_order_acquire);
    if (h - t == 8u) return -1;
    memcpy(d->worker_slots[h % 8], block, sizeof(d->worker_slots[0]));
    if (d->phase_pacing) d->phase_slot_ready[h % 8] = packet_clock_us();
    d->slot_generation[h % 8] = generation;
    atomic_store_explicit(&d->queue_head, h + 1, memory_order_release);
    return 0;
}

/* Only the writer changes the read index, encoder and fade state. */
static bool reprime_worker_tick(struct data *d, unsigned *generation, uint64_t *deadline) {
    unsigned requested = atomic_load_explicit(&d->reprime_requested, memory_order_acquire);
    if (requested != *generation) {
        uint64_t now = packet_clock_us();
        if (!now) goto failure;
        *generation = requested;
        *deadline = now + 60000;
        atomic_store_explicit(&d->reprime_started, requested, memory_order_release);
    }
    if (!*deadline) return false;
    unsigned head = atomic_load_explicit(&d->queue_head, memory_order_acquire);
    atomic_store_explicit(&d->queue_tail, head, memory_order_release);
    if (packet_clock_us() < *deadline) return true;
    switch_encoder(d);
    if (opus_encoder_ctl(d->enc, OPUS_RESET_STATE) != OPUS_OK) goto failure;
    d->fade_pos = 0;
    if (d->phase_pacing) d->phase_last_ready = 0;
    *deadline = 0;
    atomic_store_explicit(&d->reprime_resumed, *generation, memory_order_release);
    return false;
failure:
    atomic_store_explicit(&d->research_failed, 1, memory_order_release);
    close_output_gate(d);
    return true;
}
static int worker_poll_policy(const char *value) {
    if (!value) return 0;
    if (!strcmp(value, "1000")) return 1000;
    if (!strcmp(value, "250")) return 250;
    return -1;
}

static unsigned worker_poll_interval(struct data *d, uint64_t now) {
    if (d->worker_poll_us != 250 || !d->phase_last_ready || now < d->phase_last_ready)
        return 1000;
    uint64_t age = now - d->phase_last_ready;
    /* Only tighten polling around the next nominal 10.667 ms producer block. */
    return age >= 8500 && age <= 13000 ? 250 : 1000;
}

static void worker_wait_empty(struct data *d, const struct timespec *ordinary) {
    unsigned interval = d->worker_poll_us == 250 && d->phase_pacing && d->phase_last_ready
        ? worker_poll_interval(d, packet_clock_us()) : 1000;
    if (interval == 1000) {
        nanosleep(ordinary, NULL);
        return;
    }
    const struct timespec active = {.tv_sec = 0, .tv_nsec = 250000};
    nanosleep(&active, NULL);
}

static void *worker_main(void *opaque) {
    struct data *d = opaque;
    float block[INPUT_BLOCK * SINK_CH];
    struct timespec nap = {.tv_sec=0, .tv_nsec=1000000};
    unsigned generation = 0;
    uint64_t reprime_deadline = 0;
    for (;;) {
        if (atomic_load_explicit(&d->output_gate, memory_order_acquire) & OUTPUT_STOP) break;
        if (reprime_worker_tick(d, &generation, &reprime_deadline)) {
            nanosleep(&nap, NULL);
            continue;
        }
        unsigned t = atomic_load_explicit(&d->queue_tail, memory_order_relaxed);
        unsigned h = atomic_load_explicit(&d->queue_head, memory_order_acquire);
        if (t == h) { worker_wait_empty(d, &nap); continue; }
        if (d->slot_generation[t % 8] != generation) {
            atomic_store_explicit(&d->queue_tail, t + 1, memory_order_release);
            continue;
        }
        memcpy(block, d->worker_slots[t % 8], sizeof(block));
        if (d->phase_pacing) d->phase_ready = d->phase_slot_ready[t % 8];
        atomic_store_explicit(&d->queue_tail, t + 1, memory_order_release);
        if (atomic_load_explicit(&d->output_gate, memory_order_acquire) & OUTPUT_STOP) break;
        send_block(d, block);
    }
#ifdef EDGE_EXPERIMENT_SETUP_COLLISION_CAS
    if (atomic_load_explicit(&d->output_gate, memory_order_acquire) & (OUTPUT_QUEUE_FAILED | OUTPUT_SETUP_FAILED))
#else
    if (atomic_load_explicit(&d->output_gate, memory_order_acquire) & OUTPUT_QUEUE_FAILED)
#endif
        atomic_store_explicit(&d->research_failed, 1, memory_order_release);
    if (atomic_load_explicit(&d->research_failed, memory_order_acquire)) {
#ifdef EDGE_EXPERIMENT_QUIT_FAIL_EXIT
        if (pw_main_loop_quit(d->loop) < 0) {
            close_output_gate(d);
            _Exit(125); // loop termination not confirmed; skip unsafe cleanup
        }
#else
        pw_main_loop_quit(d->loop);
#endif
    }
    atomic_store_explicit(&d->worker_done, 1, memory_order_release);
    return NULL;
}
static int wait_worker_done(struct data *d, long limit_ms) {
    struct timespec start, now, nap={.tv_sec=0,.tv_nsec=1000000};
    if (clock_gettime(CLOCK_MONOTONIC,&start)) return -1;
    while (!atomic_load_explicit(&d->worker_done, memory_order_acquire)) {
        if (clock_gettime(CLOCK_MONOTONIC,&now)) return -1;
        long long elapsed=(now.tv_sec-start.tv_sec)*1000000000LL+now.tv_nsec-start.tv_nsec;
        if (elapsed >= limit_ms*1000000LL) return -1;
        nanosleep(&nap,NULL);
    }
    return 0;
}
#endif

// --- 0x31 Speaker-Enable ------------------------------------------------------
/* DSZ build_audio_control: keep ordinary input enabled in both directions. */
static int mic_write_control(struct data *d, bool enable) {
    uint8_t packet[142] = {0x32, (uint8_t)(d->seq << 4), 0x91, 0x01,
                           enable ? 0x03 : 0x02};
    uint32_t crc = ds_crc(packet, sizeof(packet) - 4);
    for (unsigned i = 0; i < 4; ++i) packet[138 + i] = crc >> (8 * i);
    d->seq = (d->seq + 1) & 15;
    return write(d->hidraw_fd, packet, sizeof(packet)) == sizeof(packet) ? 0 : -1;
}

/* Called after the normal writer has stopped. A short write is ambiguous. */
static int mic_end_duplex(struct data *d) {
    if (!d->mic_dirty) return 0;
    int rc = mic_write_control(d, false);
    uint8_t state[78] = {0x31, (uint8_t)(d->seq << 4), 0x10, 0x40, 0x02};
    state[12] = 0x10; /* power_save_control.MIC_MUTE */
    uint32_t crc = ds_crc(state, 74);
    for (unsigned i = 0; i < 4; ++i) state[74 + i] = crc >> (8 * i);
    ssize_t wrote = write(d->hidraw_fd, state, sizeof(state));
    return rc == 0 && wrote == sizeof(state) ? 0 : -1;
}

static int send_setup(struct data *d) {
    int fd = d->hidraw_fd;
    uint8_t r[78]; memset(r, 0, sizeof(r));
    r[0]=0x31; r[1]=0x10;
    r[3]=0xA0;  // valid_flag0: AUDIO_CONTROL_ENABLE|SPEAKER_VOLUME_ENABLE
    r[4]=0x80;  // valid_flag1: AUDIO_CONTROL2_ENABLE
    r[8] = d->speaker_route ? 48 : 0x64;  // speaker_volume
    r[10]=0x30; // audio_control = PATH_SPEAKER
    r[40]=0x02; // audio_control2 = preamp
    if (d->cfg.jack && d->volume_only_state) {
        // Experimental headset-volume-only 0x31; does not set route or mic.
        memset(r, 0, sizeof(r));
        r[0]=0x31; r[1]=0x10; r[2]=0x10; r[3]=0x10;
        r[7]=d->headphone_volume;
    }
    if (d->neo_headset && d->cfg.jack) {
        unsigned gain = atomic_load_explicit(&d->headphone_volume, memory_order_relaxed);
        atomic_store_explicit(&d->neo_headset_gain, gain, memory_order_relaxed);
        // Invert Neo's floor(volume * 127 / 255) to preserve the requested jack gain.
        unsigned volume = (gain * 255 + 126) / 127;
        memset(r, 0, sizeof(r));
        r[0] = 0x31;
        r[2] = 0x10;
        r[3] = 0xf0;
        r[4] = 0x82;
        r[7] = gain;
        r[8] = volume * 100 / 255;
        r[12] = 0x10;
    }
    if (d->cfg.microphone) {
        d->mic_dirty = true;
        r[2] = 0x10;
        r[3] |= 0x40;
        r[4] |= 0x02;
        r[9] = MIC_VOL;
        r[12] &= ~0x10;
    }
    uint32_t crc = ds_crc(r, 74);
    r[74]=crc&0xFF; r[75]=(crc>>8)&0xFF; r[76]=(crc>>16)&0xFF; r[77]=(crc>>24)&0xFF;
    if (write(fd, r, 78) != 78) return -1;
    return d->cfg.microphone ? mic_write_control(d, true) : 0;
}

#ifdef RESEARCH_CHUNK_DIAG
static void diag_add(struct data *d, _Atomic unsigned *counter, unsigned n) {
    if (!d->diag_enabled) return;
    unsigned old=atomic_fetch_add_explicit(counter,n,memory_order_relaxed);
    if (old > UINT_MAX-n) atomic_store_explicit(&d->diag_wrapped,1,memory_order_relaxed);
}

// Called only after writer and stream teardown. On a dedicated pipe, never
// wait for a stalled reader; an absent/partial summary is explicitly unknown.
static void diag_emit_nonblocking(struct data *d) {
    if (!d->diag_enabled) return;
    char line[320];
    int n=snprintf(line,sizeof(line),"LINUXAUDIO_CHUNK_DIAG seen=%u corrupt=%u empty=%u invalid_buffer=%u rejected_geometry=%u queue_full=%u unadmitted_frames=%u wrapped=%u\n",
        atomic_load_explicit(&d->diag_seen,memory_order_relaxed), atomic_load_explicit(&d->diag_corrupt,memory_order_relaxed),
        atomic_load_explicit(&d->diag_empty,memory_order_relaxed), atomic_load_explicit(&d->diag_invalid_buffer,memory_order_relaxed),
        atomic_load_explicit(&d->diag_rejected_geometry,memory_order_relaxed), atomic_load_explicit(&d->diag_queue_full,memory_order_relaxed),
        atomic_load_explicit(&d->diag_unadmitted_frames,memory_order_relaxed), atomic_load_explicit(&d->diag_wrapped,memory_order_relaxed));
    if (n<=0 || (size_t)n>=sizeof(line)) return;
    struct stat st;
    if (fstat(STDERR_FILENO,&st) || !S_ISFIFO(st.st_mode)) return;
    sigset_t blocked;
    if (sigemptyset(&blocked) || sigaddset(&blocked,SIGPIPE) || pthread_sigmask(SIG_BLOCK,&blocked,NULL)) return;
    int flags=fcntl(STDERR_FILENO,F_GETFL);
    if (flags<0 || fcntl(STDERR_FILENO,F_SETFL,flags|O_NONBLOCK)<0) return;
    (void)write(STDERR_FILENO,line,(size_t)n);
    // A pending SIGPIPE remains blocked until this thread returns from main.
}
#endif

// --- PipeWire process-callback ------------------------------------------------
static void on_process(void *userdata) {
    struct data *d = userdata;
    struct pw_buffer *b = pw_stream_dequeue_buffer(d->stream);
    if (!b) return;
    struct spa_buffer *buf = b->buffer;
    if (d->research_failed || !d->output_ready) goto out;
#ifdef RESEARCH_WORKER
    if (atomic_load_explicit(&d->output_gate, memory_order_acquire) & OUTPUT_STOP) goto out;
#endif
    if (!buf || !buf->n_datas || !buf->datas || !buf->datas[0].data || !buf->datas[0].chunk) {
#ifdef RESEARCH_CHUNK_DIAG
        diag_add(d,&d->diag_invalid_buffer,1);
#endif
        goto invalid;
    }
    struct spa_data *p = &buf->datas[0];
#ifdef RESEARCH_CHUNK_DIAG
    diag_add(d,&d->diag_seen,1);
    if (p->chunk->flags & SPA_CHUNK_FLAG_CORRUPTED) diag_add(d,&d->diag_corrupt,1);
    if (p->chunk->flags & SPA_CHUNK_FLAG_EMPTY) diag_add(d,&d->diag_empty,1);
#endif
    uint32_t offset = p->chunk->offset, size = p->chunk->size;
    int32_t stride = p->chunk->stride;
    const size_t frame_size = sizeof(float) * SINK_CH;
    if (offset > p->maxsize || size > p->maxsize - offset || size % frame_size ||
        (stride != 0 && stride != frame_size) ||
        ((uintptr_t)p->data + offset) % _Alignof(float)) {
#ifdef RESEARCH_CHUNK_DIAG
        diag_add(d,&d->diag_rejected_geometry,1);
#endif
        goto invalid;
    }
    const float *samples = (const float *)((const uint8_t *)p->data + offset);
    uint32_t n_frames = size / frame_size;
    if (n_frames) {
        atomic_store_explicit(&d->block_observed, n_frames, memory_order_relaxed);
        if (n_frames != INPUT_BLOCK)
            atomic_fetch_add_explicit(&d->non512_callbacks, 1, memory_order_relaxed);
    }
#ifdef RESEARCH_WORKER
    unsigned generation = atomic_load_explicit(&d->reprime_requested, memory_order_acquire);
    if (generation != d->producer_generation) {
        d->producer_generation = generation;
        d->acc_frames = 0;
    }
    if (generation != atomic_load_explicit(&d->reprime_resumed, memory_order_acquire)) goto out;
#endif
    for (uint32_t f = 0; f < n_frames && !d->research_failed; f++) {
#ifdef RESEARCH_WORKER
        if (atomic_load_explicit(&d->output_gate, memory_order_acquire) & OUTPUT_STOP) break;
#endif
        d->acc[d->acc_frames*SINK_CH + CH_MEMBRANE] = samples[f*SINK_CH + CH_MEMBRANE];
        d->acc[d->acc_frames*SINK_CH + CH_HAPTIC] = samples[f*SINK_CH + CH_HAPTIC];
        if (++d->acc_frames >= INPUT_BLOCK) {
#ifdef RESEARCH_WORKER
            if (generation != atomic_load_explicit(&d->reprime_requested, memory_order_acquire)) {
                d->acc_frames = 0;
                goto out;
            }
            if (worker_push(d, d->acc, generation)) {
                if (generation != atomic_load_explicit(&d->reprime_requested, memory_order_acquire)) {
                    d->acc_frames = 0;
                    goto out;
                }
#ifdef RESEARCH_CHUNK_DIAG
                diag_add(d,&d->diag_queue_full,1);
                // The current complete block and the rest of this mapped chunk
                // were not admitted to the worker queue. Later gated callbacks
                // are unknown, as are samples already in the queue.
                diag_add(d,&d->diag_unadmitted_frames,INPUT_BLOCK + n_frames - f - 1);
#endif
                // Fail closed instead of silently playing an unbounded stale backlog.
                stop_for_queue_full(d);
                d->acc_frames = 0;
                goto out;
            }
#else
            send_block(d, d->acc);
#endif
            d->acc_frames = 0;
        }
    }
    goto out;
invalid:
    d->research_failed = 1;
    close_output_gate(d);
#ifndef RESEARCH_WORKER
    pw_main_loop_quit(d->loop);
#endif
out:
    if (d->acc_frames != 0)
        atomic_fetch_add_explicit(&d->staging_carry_events, 1, memory_order_relaxed);
    pw_stream_queue_buffer(d->stream, b);
}


/* Private diagnostic: one owned input sink drives at -160 ppm, 512 frames.
 * This is a rational absolute timer, not a 511/513-frame supply pattern. */
#define EDGE_PULL_PPM (-64)
#define EDGE_FEEDBACK_SLEW 64
#define EDGE_PULL_NUM ((uint64_t)INPUT_BLOCK * 1000000000ULL * 1000000ULL)
#define EDGE_PULL_DEN(d) ((uint64_t)SRC_RATE * (1000000 + (d)->feedback_ppm))
static uint64_t edge_pull_now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
    return (uint64_t)ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}

static int valid_input_subtype(const uint8_t *report, size_t size, unsigned subtype) {
    if (size != 78 || report[0] != 0x31 || (report[1] & 0x0f) != subtype) return 0;
    uint8_t seed = 0xa1;
    uLong crc = crc32(0L, &seed, 1);
    crc = crc32(crc, report, 74);
    uint32_t given = (uint32_t)report[74] | ((uint32_t)report[75] << 8) |
        ((uint32_t)report[76] << 16) | ((uint32_t)report[77] << 24);
    return (uint32_t)crc == given;
}

static int feedback_input_ok(const uint8_t *report, size_t size) {
    return valid_input_subtype(report, size, 1);
}

static void mic_decode_report(struct data *d, const uint8_t *report, size_t size) {
    if (!d->mic_decoder || size != 78 || report[3] != MIC_TOC ||
        !valid_input_subtype(report, size, 2)) return;
    int16_t pcm[MIC_FRAME];
    if (opus_decode(d->mic_decoder, report + 3, 71, pcm, MIC_FRAME, 0) != MIC_FRAME) return;
    double squares = 0.0;
    pthread_mutex_lock(&d->mic_lock);
    for (unsigned i = 0; i < MIC_FRAME; ++i) {
        float f = pcm[i] / 32768.f;
        squares += (double)f * f;
        if (d->mic_streaming) {
            d->mic_ring[d->mic_w] = f;
            d->mic_w = (d->mic_w + 1) % MIC_RING_FRAMES;
            if (d->mic_w == d->mic_r) d->mic_r = (d->mic_r + 1) % MIC_RING_FRAMES;
        }
    }
    pthread_mutex_unlock(&d->mic_lock);
    pthread_mutex_lock(&d->lock);
    d->ana_mic = db_to_level((float)sqrt(squares / MIC_FRAME), -70.f);
    pthread_mutex_unlock(&d->lock);
    atomic_fetch_add_explicit(&d->mic_decoded, 1, memory_order_relaxed);
    atomic_store_explicit(&d->mic_last_ms, packet_clock_us() / 1000, memory_order_release);
}

static int64_t mic_age(struct data *d, uint64_t now_ms) {
    uint64_t last = atomic_load_explicit(&d->mic_last_ms, memory_order_acquire);
    return last ? (int64_t)(now_ms >= last ? now_ms - last : 0) : -1;
}

static void mic_input_failed(void *userdata, uint64_t count) {
    (void)count;
    struct data *d = userdata;
    close_output_gate(d);
    d->research_failed = 1;
    pw_main_loop_quit(d->loop);
}

/* The candidate byte is read only after the complete input CRC/type gate. */
static void feedback_offer(struct data *d, struct feedback_bin bins[32],
                           uint64_t now, uint64_t last_valid) {
    if (!last_valid || now < last_valid || now - last_valid > 300000000ULL) return;
    uint64_t current = now / EDGE_FEEDBACK_BIN_NS;
    if (current < 22) return;
    uint64_t end = current - 3; /* last complete bin ended >=200 ms ago */
    uint64_t sum = 0;
    unsigned reads = 0, buckets = 0;
    for (uint64_t index = end - 19; index <= end; ++index) {
        struct feedback_bin *bin = &bins[index % 32];
        if (bin->index != index || !bin->count) continue;
        if (bin->count > 10000 || reads > UINT_MAX - bin->count) return;
        reads += bin->count;
        sum += bin->sum;
        buckets++;
    }
    if (reads < 900 || buckets < 18 || bins[end % 32].index != end ||
            !bins[end % 32].count) return;
    double mean = (double)sum / reads;
    double command = EDGE_FEEDBACK_BASE_PPM + 120.0 * (EDGE_FEEDBACK_TARGET - mean);
    int ppm = command <= EDGE_FEEDBACK_MIN_PPM ? EDGE_FEEDBACK_MIN_PPM :
              command >= EDGE_FEEDBACK_MAX_PPM ? EDGE_FEEDBACK_MAX_PPM : (int)lround(command);
    unsigned sequence = atomic_load_explicit(&d->feedback_seq, memory_order_relaxed);
    if (sequence > UINT_MAX - 2 || sequence & 1) return;
    atomic_store_explicit(&d->feedback_seq, sequence + 1, memory_order_release);
    atomic_store_explicit(&d->feedback_requested_ppm, ppm, memory_order_relaxed);
    atomic_store_explicit(&d->feedback_mean100, (int)lround(mean * 100), memory_order_relaxed);
    atomic_store_explicit(&d->feedback_window_reads, reads, memory_order_relaxed);
    atomic_store_explicit(&d->feedback_window_buckets, buckets, memory_order_relaxed);
    atomic_store_explicit(&d->feedback_candidate_ns, now, memory_order_relaxed);
    atomic_store_explicit(&d->feedback_seq, sequence + 2, memory_order_release);
    d->feedback_valid_windows++;
}

static void *feedback_reader(void *opaque) {
    struct data *d = opaque;
    int fd = open(d->hidraw_path, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) { d->feedback_reader_status = 1; goto failed; }
    if (verify_open_handle(fd, d->feedback_address)) {
        d->feedback_reader_status = 2;
        goto done;
    }
    struct feedback_bin bins[32];
    for (unsigned i = 0; i < 32; ++i) bins[i] = (struct feedback_bin){.index=UINT64_MAX};
    struct pollfd poller = {.fd=fd,.events=POLLIN};
    uint64_t last_valid=0, last_offer_bin=UINT64_MAX;
    while (!atomic_load_explicit(&d->feedback_stop, memory_order_acquire)) {
        int ready = poll(&poller, 1, 100);
        if (ready < 0) { if (errno == EINTR) continue; d->feedback_reader_status=3; break; }
        if (ready > 0 && poller.revents & (POLLERR | POLLHUP | POLLNVAL)) {
            d->feedback_reader_status=4; break;
        }
        if (ready > 0 && poller.revents & POLLIN) {
            for (unsigned n=0; n<64; ++n) {
                uint8_t report[1024];
                ssize_t size=read(fd,report,sizeof(report));
                if (size < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) break;
                if (size <= 0) { d->feedback_reader_status=5; goto done; }
                uint64_t stamp=edge_pull_now();
                if (!stamp) { d->feedback_reader_status=6; goto done; }
                if (d->cfg.microphone) mic_decode_report(d, report, (size_t)size);
                if (!feedback_input_ok(report,(size_t)size)) continue;
                uint64_t index=stamp / EDGE_FEEDBACK_BIN_NS;
                struct feedback_bin *bin=&bins[index % 32];
                if (bin->index != index) *bin=(struct feedback_bin){.index=index};
                if (bin->count >= 10000 || d->feedback_valid_reports == UINT64_MAX) {
                    d->feedback_reader_status=7; goto done;
                }
                bin->sum += report[65];
                bin->count++;
                d->feedback_valid_reports++;
                last_valid=stamp;
                atomic_store_explicit(&d->feedback_last_valid_ns, stamp, memory_order_release);
            }
        }
        uint64_t now=edge_pull_now();
        if (!now) { d->feedback_reader_status=6; break; }
        uint64_t index=now / EDGE_FEEDBACK_BIN_NS;
        if (index != last_offer_bin) {
            last_offer_bin=index;
            feedback_offer(d,bins,now,last_valid);
        }
    }
done:
    close(fd);
failed:
    if (d->cfg.microphone && d->feedback_reader_status)
        pw_loop_signal_event(pw_main_loop_get_loop(d->loop), d->mic_error_event);
    return NULL;
}

static uint64_t edge_pull_deadline(struct data *d, uint64_t tick) {
    __uint128_t elapsed = (__uint128_t)tick * EDGE_PULL_NUM;
    uint64_t den=EDGE_PULL_DEN(d);
    return d->pull_anchor_ns + (uint64_t)((elapsed + den/2) / den);
}
static bool edge_pull_has_margin(uint64_t at, uint64_t next) {
    return next > at && next-at >= 1000000ULL;
}
static bool edge_pull_one_late_ok(uint64_t at, uint64_t expected,
                                  uint64_t next, bool previous_late) {
    return at >= expected && at-expected <= 8750000ULL && !previous_late &&
           next > expected && edge_pull_has_margin(at,next);
}
static int edge_pull_schedule(struct data *d) {
    uint64_t next = edge_pull_deadline(d, d->pull_tick);
    struct timespec when = { .tv_sec = next / 1000000000ULL,
                             .tv_nsec = next % 1000000000ULL };
    return pw_loop_update_timer(pw_main_loop_get_loop(d->loop), d->pull_timer,
                                &when, NULL, true);
}
static void edge_pull_stop(struct data *d) {
    d->pull_armed = false;
    if (d->pull_timer)
        pw_loop_update_timer(pw_main_loop_get_loop(d->loop), d->pull_timer,
                             NULL, NULL, false);
}
static void edge_pull_fail(struct data *d) {
    edge_pull_stop(d);
    close_output_gate(d);
    d->research_failed = 1;
    pw_main_loop_quit(d->loop);
}
static void edge_pull_note(struct data *d, unsigned reason, uint64_t now,
                           uint64_t expected, uint64_t expirations, int gate, int rc) {
    if (d->pull_fail_reason) return;
    d->pull_fail_reason = reason;
    d->pull_fail_now = now;
    d->pull_fail_expected = expected;
    d->pull_fail_expirations = expirations;
    d->pull_fail_tick = d->pull_tick;
    d->pull_fail_gate = gate;
    d->pull_fail_rc = rc;
}
static void edge_pull_timeout(void *userdata, uint64_t expirations) {
    struct data *d = userdata;
    uint64_t now = edge_pull_now();
    uint64_t expected = edge_pull_deadline(d, d->pull_tick);
    unsigned reason = 0;
    int gate = -1, rc = 0;
    if (!d->pull_armed) reason = 1;
    else if (!now) reason = 2;
    else if (!expirations) reason = 3;
    else if (now < expected) reason = 4;
    else if (now - expected > 5000000ULL &&
              (d->pull_tick == UINT64_MAX || d->pull_late_count == UINT64_MAX ||
               !edge_pull_one_late_ok(now, expected,
                   edge_pull_deadline(d, d->pull_tick + 1),
                   d->pull_previous_late))) reason = 5;
    else if ((gate = atomic_load_explicit(&d->output_ready, memory_order_acquire)) != 1) reason = 6;
    else if (!pw_stream_is_driving(d->stream)) reason = 7;
    else if ((rc = pw_stream_trigger_process(d->stream)) < 0) reason = 8;
    if (reason) {
        edge_pull_note(d, reason, now, expected, expirations, gate, rc);
        edge_pull_fail(d);
        return;
    }
    if (now - expected > 5000000ULL) {
        uint64_t late = now - expected;
        uint64_t after = edge_pull_now();
        uint64_t next = edge_pull_deadline(d, d->pull_tick + 1);
        if (!after || !edge_pull_has_margin(after,next)) {
            edge_pull_note(d, after ? 16 : 15, after, next, expirations, gate, rc);
            edge_pull_fail(d);
            return;
        }
        d->pull_previous_late = 1;
        if (!d->pull_late_count) {
            d->pull_late_first_tick = d->pull_tick;
            d->pull_late_first_now_ns = now;
            d->pull_late_first_expected_ns = expected;
        }
        d->pull_late_count++;
        if (late > d->pull_late_max_ns) d->pull_late_max_ns = late;
        d->pull_late_last_tick = d->pull_tick;
    } else {
        d->pull_previous_late = 0;
    }
    if (d->feedback_total_triggers == UINT64_MAX) {
        edge_pull_note(d,18,now,expected,expirations,gate,rc);
        edge_pull_fail(d); return;
    }
    d->feedback_total_triggers++;

    /* Apply only on a successful old-rate 512-frame trigger. The old
     * deadline becomes the next phase anchor; there is no duplicate tick. */
    if (expected >= d->feedback_next_control_ns) {
        d->feedback_next_control_ns = expected + EDGE_FEEDBACK_CONTROL_NS;
        int raw = EDGE_FEEDBACK_BASE_PPM, mean100=0;
        unsigned reads=0, buckets=0;
        uint64_t last=atomic_load_explicit(&d->feedback_last_valid_ns,memory_order_acquire);
        unsigned seq0=atomic_load_explicit(&d->feedback_seq,memory_order_acquire);
        if (last && now >= last && now-last <= 300000000ULL && !(seq0 & 1)) {
            uint64_t candidate=atomic_load_explicit(&d->feedback_candidate_ns,memory_order_relaxed);
            int requested=atomic_load_explicit(&d->feedback_requested_ppm,memory_order_relaxed);
            int sample=atomic_load_explicit(&d->feedback_mean100,memory_order_relaxed);
            unsigned count=atomic_load_explicit(&d->feedback_window_reads,memory_order_relaxed);
            unsigned available=atomic_load_explicit(&d->feedback_window_buckets,memory_order_relaxed);
            unsigned seq1=atomic_load_explicit(&d->feedback_seq,memory_order_acquire);
            if (seq0 == seq1 && candidate && now >= candidate &&
                    now-candidate <= 300000000ULL && count >= 900 && available >= 18 &&
                    requested >= EDGE_FEEDBACK_MIN_PPM && requested <= EDGE_FEEDBACK_MAX_PPM) {
                raw=requested; mean100=sample; reads=count; buckets=available;
            }
        }
        /* The original clipped requested rate remains the fallback. */
        if (d->forecast_count == UINT64_MAX) {
            edge_pull_note(d,24,now,expected,expirations,gate,rc);
            edge_pull_fail(d); return;
        }
        uint64_t fi=d->forecast_count++;
        uint64_t ei=d->feedback_epoch_decisions++;
        unsigned valid=reads >= 900 && buckets >= 18;
        int base_raw=raw, prior4=0, lead100=0;
        unsigned used=0, history_age_ms=0;
        if (valid && ei >= 2) {
            const struct forecast_sample *middle=&d->forecast_history[(ei-1)%3];
            const struct forecast_sample *old=&d->forecast_history[(ei-2)%3];
            if (middle->valid && old->valid && middle->decision == ei-1 &&
                    old->decision == ei-2 && expected >= old->expected_ns &&
                    expected >= middle->expected_ns &&
                    expected-old->expected_ns >= 3500000000ULL &&
                    expected-old->expected_ns <= 4500000000ULL &&
                    expected-middle->expected_ns >= 1500000000ULL &&
                    expected-middle->expected_ns <= 2500000000ULL) {
                double forecast_mean=(double)mean100/100.0;
                double lead=0.5*(forecast_mean-(double)old->mean100/100.0);
                if (lead > 0.5) lead=0.5;
                if (lead < -0.5) lead=-0.5;
                forecast_mean += lead;
                double command=EDGE_FEEDBACK_BASE_PPM +
                    120.0*(EDGE_FEEDBACK_TARGET-forecast_mean);
                raw=command <= EDGE_FEEDBACK_MIN_PPM ? EDGE_FEEDBACK_MIN_PPM :
                    command >= EDGE_FEEDBACK_MAX_PPM ? EDGE_FEEDBACK_MAX_PPM :
                    (int)lround(command);
                used=1;
                prior4=old->mean100;
                lead100=(int)lround(lead*100.0);
                history_age_ms=(unsigned)((expected-old->expected_ns)/1000000ULL);
                /* Row counters increment only for the retained prefix. */
            }
        }
        /* No trend: cold -64 ppm. Falling trend: do not plunge below
         * -64 ppm. A reliable flat/rising trend releases this once forever. */
        unsigned guard_code=0;
        int trend100=0, before_guard=raw;
        if (!d->startup_guard_released) {
            if (!used) {
                raw=EDGE_FEEDBACK_BASE_PPM;
                guard_code=1;
            } else {
                trend100=mean100-prior4;
                if (trend100 < 0) {
                    if (raw < -16) raw=-16;
                    guard_code=2;
                } else {
                    d->startup_guard_released=1;
                    d->startup_guard_release_decision=fi;
                    guard_code=3;
                }
            }
        }
        if (guard_code == 1 || guard_code == 2) d->startup_guarded_decisions++;
        if (fi < 256) d->startup_guard_rows[(unsigned)fi]=(struct startup_guard_row){
            .decision=(unsigned)fi,.code=guard_code,.trend100=trend100,
            .before_raw=before_guard,.after_raw=raw};
        d->forecast_history[ei%3]=(struct forecast_sample){
            .decision=ei,.expected_ns=expected,.mean100=mean100,.valid=valid};
        if (fi < 256) {
            d->forecast_rows[(unsigned)fi]=(struct forecast_row){
                .expected_ns=expected,.decision=(unsigned)fi,.current_valid=valid,.used=used,
                .reads=reads,.buckets=buckets,.mean100=mean100,
                .prior4_mean100=prior4,.lead100=lead100,.base_raw=base_raw,
                .chosen_raw=raw,.history_age_ms=history_age_ms};
            d->forecast_retained=(unsigned)fi+1;
            if (used) d->forecast_used++;
        }
        int next=raw;
        if (next > d->feedback_ppm + EDGE_FEEDBACK_SLEW) next=d->feedback_ppm + EDGE_FEEDBACK_SLEW;
        if (next < d->feedback_ppm - EDGE_FEEDBACK_SLEW) next=d->feedback_ppm - EDGE_FEEDBACK_SLEW;
        if (fi < 256) d->forecast_rows[(unsigned)fi].applied_ppm=next;
        if (next != d->feedback_ppm) {
            if (d->feedback_steps_total == UINT64_MAX ||
                    expected > UINT64_MAX - EDGE_FEEDBACK_CONTROL_NS) {
                edge_pull_note(d,17,now,expected,expirations,gate,rc);
                edge_pull_fail(d);
                return;
            }
            if (d->feedback_steps_count < 256) {
                d->feedback_steps[d->feedback_steps_count++] = (struct feedback_step){
                    .tick=d->feedback_total_triggers, .expected_ns=expected, .old_ppm=d->feedback_ppm,
                    .new_ppm=next, .raw_ppm=raw, .mean100=mean100,
                    .reads=reads, .buckets=buckets};
            }
            d->feedback_steps_total++;
            d->feedback_ppm=next;
            d->pull_anchor_ns=expected;
            d->pull_tick=1;
        } else {
            d->pull_tick++;
        }
    } else {
        d->pull_tick++;
    }
    rc = edge_pull_schedule(d);
    if (rc < 0) {
        edge_pull_note(d, 9, now, edge_pull_deadline(d, d->pull_tick), expirations, gate, rc);
        edge_pull_fail(d);
    }
}
static int edge_pull_start(struct data *d) {
    uint64_t now = edge_pull_now();
    unsigned reason = 0;
    int gate = -1, rc = 0;
    if (!now) reason = 10;
    else if (!d->pull_timer) reason = 11;
    else if ((gate = atomic_load_explicit(&d->output_ready, memory_order_acquire)) != 1) reason = 12;
    else if (!pw_stream_is_driving(d->stream)) reason = 13;
    if (reason) {
        edge_pull_note(d, reason, now, 0, 0, gate, rc);
        return -1;
    }
    /* New streaming epoch: reset only controller state before first timer. */
    int prior_ppm=d->feedback_ppm;
    d->feedback_ppm=EDGE_FEEDBACK_BASE_PPM;
    d->startup_guard_released=0;
    d->startup_guard_release_decision=UINT_MAX;
    d->feedback_epoch_decisions=0;
    memset(d->forecast_history,0,sizeof d->forecast_history);
    d->pull_anchor_ns = now + 1000000ULL;
    d->pull_tick = 0;
    d->feedback_next_control_ns = d->pull_anchor_ns + 8000000000ULL;
    d->pull_armed = true;
    rc = edge_pull_schedule(d);
    if (rc < 0) edge_pull_note(d, 14, now, edge_pull_deadline(d, d->pull_tick), 0, gate, rc);
    else {
        uint64_t ai=d->feedback_activation_total++;
        if (ai < 16) d->feedback_activations[ai]=(struct feedback_activation){
            .arm_mono_ns=now,.first_deadline_ns=d->pull_anchor_ns,
            .forecast_start_total=d->forecast_count,
            .steps_start_total=d->feedback_steps_total,.prior_ppm=prior_ppm};
    }
    return rc;
}

static void on_state_changed(void *userdata, enum pw_stream_state old,
                             enum pw_stream_state state, const char *error) {
    struct data *d = userdata;
    (void)old;
    if (state != PW_STREAM_STATE_STREAMING) edge_pull_stop(d);
    if (state == PW_STREAM_STATE_ERROR) {
        (void)error;
        close_output_gate(d);
        d->research_failed = 1;
        pw_main_loop_quit(d->loop);
    } else if (state == PW_STREAM_STATE_PAUSED && !d->setup_attempted && !d->research_failed) {
#ifdef EDGE_EXPERIMENT_SETUP_GATE
        if (!reserve_output(d)) {
#ifdef EDGE_EXPERIMENT_SETUP_COLLISION_CAS
            if (stop_for_setup_collision(d)) {
                d->research_failed = 1;
                pw_main_loop_quit(d->loop);
            }
#else
            if (!(atomic_load_explicit(&d->output_gate, memory_order_seq_cst) & OUTPUT_STOP)) {
                close_output_gate(d);
                d->research_failed = 1;
                pw_main_loop_quit(d->loop);
            }
#endif
            return;
        }
#endif
        d->setup_attempted = 1;
        int setup_error = send_setup(d);
#ifdef EDGE_EXPERIMENT_SETUP_GATE
        if (setup_error) close_output_gate(d);
#ifdef EDGE_SETUP_GATE_TEST_HOOK
        edge_setup_before_complete(d, setup_error);
#endif
        complete_output(d);
#endif
        if (setup_error) {
            close_output_gate(d);
            d->research_failed = 1;
            pw_main_loop_quit(d->loop);
        } else {
#ifdef EDGE_EXPERIMENT_SETUP_GATE
            if (!(atomic_load_explicit(&d->output_gate, memory_order_seq_cst) & OUTPUT_STOP))
#endif
                d->output_ready = 1;
        }
    } else if (state == PW_STREAM_STATE_STREAMING && edge_pull_start(d) < 0) {
        edge_pull_fail(d);
    }
}
static const struct pw_stream_events stream_events = {
    .version = PW_VERSION_STREAM_EVENTS,
    .state_changed = on_state_changed,
    .process = on_process,
};

// --- hidraw finden ------------------------------------------------------------
static int find_hidraw(char *out, size_t outlen) {
    glob_t g;
    if (glob("/sys/class/hidraw/hidraw*/device/uevent", 0, NULL, &g) != 0) return -1;
    int found = -1;
    for (size_t i = 0; i < g.gl_pathc; i++) {
        FILE *f = fopen(g.gl_pathv[i], "r");
        if (!f) continue;
        char line[256]; int hit = 0;
        while (fgets(line, sizeof(line), f))
            if (strstr(line, "HID_ID=0005:0000054C:00000CE6")) { hit = 1; break; }
        fclose(f);
        if (hit) {
            char node[32];
            if (sscanf(g.gl_pathv[i], "/sys/class/hidraw/%31[^/]", node) == 1) {
                snprintf(out, outlen, "/dev/%s", node);
                found = 0;
            }
            break;
        }
    }
    globfree(&g);
    return found;
}

// ============================ Web/API + Analyser ==============================
// Eingebetteter HTTP+WebSocket-Server (nur 127.0.0.1). Kein externer Dep.
// Browser-UI: Analyser (Membran/Haptik-Split) + Config-Tweak per WebSocket.

static void sha1(const uint8_t *msg, size_t len, uint8_t out[20]) {
    uint32_t h0=0x67452301,h1=0xEFCDAB89,h2=0x98BADCFE,h3=0x10325476,h4=0xC3D2E1F0;
    size_t ml = len * 8, total = ((len + 8) / 64 + 1) * 64;
    uint8_t *m = calloc(total, 1);
    if (!m) return;
    memcpy(m, msg, len); m[len] = 0x80;
    for (int i = 0; i < 8; i++) m[total-1-i] = (uint8_t)((ml >> (8*i)) & 0xFF);
    for (size_t off = 0; off < total; off += 64) {
        uint32_t w[80];
        for (int i = 0; i < 16; i++)
            w[i] = (m[off+4*i]<<24)|(m[off+4*i+1]<<16)|(m[off+4*i+2]<<8)|m[off+4*i+3];
        for (int i = 16; i < 80; i++) { uint32_t v=w[i-3]^w[i-8]^w[i-14]^w[i-16];
            w[i]=(v<<1)|(v>>31); }
        uint32_t a=h0,b=h1,c=h2,d=h3,e=h4;
        for (int i = 0; i < 80; i++) {
            uint32_t f,k;
            if (i<20){f=(b&c)|((~b)&d);k=0x5A827999;}
            else if (i<40){f=b^c^d;k=0x6ED9EBA1;}
            else if (i<60){f=(b&c)|(b&d)|(c&d);k=0x8F1BBCDC;}
            else {f=b^c^d;k=0xCA62C1D6;}
            uint32_t t=((a<<5)|(a>>27))+f+e+k+w[i];
            e=d;d=c;c=(b<<30)|(b>>2);b=a;a=t;
        }
        h0+=a;h1+=b;h2+=c;h3+=d;h4+=e;
    }
    free(m);
    uint32_t hs[5]={h0,h1,h2,h3,h4};
    for (int i=0;i<5;i++){ out[4*i]=(hs[i]>>24)&0xFF; out[4*i+1]=(hs[i]>>16)&0xFF;
        out[4*i+2]=(hs[i]>>8)&0xFF; out[4*i+3]=hs[i]&0xFF; }
}

static void b64(const uint8_t *in, int n, char *out) {
    static const char *t="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    int i, o=0;
    for (i=0;i+2<n;i+=3){ out[o++]=t[in[i]>>2]; out[o++]=t[((in[i]&3)<<4)|(in[i+1]>>4)];
        out[o++]=t[((in[i+1]&15)<<2)|(in[i+2]>>6)]; out[o++]=t[in[i+2]&63]; }
    int rem=n-i;
    if (rem==1){ out[o++]=t[in[i]>>2]; out[o++]=t[(in[i]&3)<<4]; out[o++]='='; out[o++]='='; }
    else if (rem==2){ out[o++]=t[in[i]>>2]; out[o++]=t[((in[i]&3)<<4)|(in[i+1]>>4)];
        out[o++]=t[(in[i+1]&15)<<2]; out[o++]='='; }
    out[o]=0;
}

static const char PAGE[] =
"<!doctype html><html lang=de><head><meta charset=utf-8>"
"<meta name=viewport content='width=device-width,initial-scale=1'>"
"<title>DualSense BT Speaker</title><style>"
"body{font-family:system-ui,sans-serif;background:#d6d6d6;color:#222;margin:0;padding:18px}"
".card{background:#f0f0f0;border:1px solid #bbb;border-radius:10px;padding:16px;"
"max-width:760px;margin:0 auto 14px;box-shadow:0 1px 3px rgba(0,0,0,.12)}"
"h1{font-size:19px;margin:0 0 2px}.sub{color:#666;font-size:13px;margin:0 0 12px}"
"#stat{font-size:12px;color:#777}"
"canvas{width:100%;height:200px;background:#fafafa;border:1px solid #ccc;border-radius:6px;display:block}"
".legend{font-size:12px;color:#555;margin-top:6px}"
".sw{display:inline-block;width:11px;height:11px;border-radius:2px;vertical-align:middle;margin:0 4px 0 12px}"
".meter{height:16px;background:#e2e2e2;border:1px solid #c4c4c4;border-radius:4px;overflow:hidden;margin:3px 0 10px}"
".meter>div{height:100%;width:0;transition:width .05s}"
".row{display:flex;align-items:center;gap:10px;margin:10px 0}"
".row label{width:92px;font-size:14px}.row output{width:64px;text-align:right;font-variant-numeric:tabular-nums}"
"input[type=range]{flex:1;accent-color:#3a7ca5}"
"input[type=checkbox]{width:18px;height:18px;accent-color:#3a7ca5}"
"</style></head><body>"
"<div class=card><h1>DualSense BT Speaker</h1>"
"<p class=sub>Rumble as Subwoofer &middot; analyser &amp; tweak &middot; <span id=stat>connecting&hellip;</span></p>"
"<canvas id=cv width=720 height=200></canvas>"
"<div class=legend><span class=sw style=background:#d98a2b></span>Haptic (bass &lt; cutoff)"
"<span class=sw style=background:#3a7ca5></span>Membrane (&ge; cutoff)"
"<span style=color:#c0392b;margin-left:12px>&#9474;</span> cutoff</div></div>"
"<div class=card>"
"<div style='font-size:13px;color:#555'>Membrane level</div><div class=meter><div id=mm style=background:#3a7ca5></div></div>"
"<div style='font-size:13px;color:#555'>Haptic level</div><div class=meter><div id=mh style=background:#d98a2b></div></div>"
"<div style='font-size:13px;color:#555'>Mic level</div><div class=meter><div id=mi style=background:#5a9e5a></div></div>"
"<div class=row><label>Output</label><input type=checkbox id=jack><output id=jack_v></output></div>"
"<div style='font-size:11px;color:#999;margin-top:-4px'>Headphone jack (on) instead of the internal membrane (off). Jack = true stereo.</div>"
"<div class=row><label>Subwoofer</label><input type=checkbox id=on><output id=on_v></output></div>"
"<div class=row><label>Cutoff</label><input type=range id=cut min=40 max=400 step=5><output id=cut_v></output></div>"
"<div class=row><label>Gain</label><input type=range id=gain min=0 max=8 step=0.1><output id=gain_v></output></div>"
"<div class=row><label>Amp cap</label><input type=range id=amp min=1 max=127 step=1><output id=amp_v></output></div>"
"<div class=row><label>Microphone</label><input type=checkbox id=mic><output id=mic_v></output></div>"
"<div style='font-size:11px;color:#999;margin-top:-4px'>Voice-in recording device. Note: disturbs the gamepad input.</div>"
"<div class=row><label>LED analyser</label><input type=checkbox id=leds><output id=leds_v></output></div>"
"<div style='font-size:11px;color:#999;margin-top:-4px'>Lightbar colour = spectrum (bass=blue, mid=red, high=white), 5 LEDs = VU.</div>"
"</div><script>"
"let ws,bf=null,init=false;"
"const cv=document.getElementById('cv'),cx=cv.getContext('2d');"
"function st(s){document.getElementById('stat').textContent=s;}"
"function send(k,v){if(ws&&ws.readyState==1)ws.send(JSON.stringify({k:k,v:v}));}"
"function bind(id,key,fmt){let el=document.getElementById(id),o=document.getElementById(id+'_v');"
"el.addEventListener('input',()=>{o.textContent=fmt(el.value);send(key,parseFloat(el.value));});}"
"document.getElementById('on').addEventListener('change',e=>{"
"document.getElementById('on_v').textContent=e.target.checked?'on':'off';send('on',e.target.checked?1:0);});"
"document.getElementById('mic').addEventListener('change',e=>{"
"document.getElementById('mic_v').textContent=e.target.checked?'on':'off';send('mic',e.target.checked?1:0);});"
"document.getElementById('jack').addEventListener('change',e=>{"
"document.getElementById('jack_v').textContent=e.target.checked?'Jack':'Membrane';send('jack',e.target.checked?1:0);});"
"document.getElementById('leds').addEventListener('change',e=>{"
"document.getElementById('leds_v').textContent=e.target.checked?'on':'off';send('leds',e.target.checked?1:0);});"
"bind('cut','cut',v=>v+' Hz');bind('gain','gain',v=>(+v).toFixed(1));bind('amp','amp',v=>v);"
"function draw(b,cut){let W=cv.width,H=cv.height;cx.clearRect(0,0,W,H);if(!bf)return;"
"let n=b.length,bw=W/n;for(let i=0;i<n;i++){let h=b[i]/100*H;"
"cx.fillStyle=(bf[i]<cut)?'#d98a2b':'#3a7ca5';cx.fillRect(i*bw+1,H-h,bw-2,h);}"
"let ci=0;for(let i=0;i<n;i++){if(bf[i]>=cut){ci=i;break;}}let x=ci*bw;"
"cx.strokeStyle='#c0392b';cx.lineWidth=2;cx.beginPath();cx.moveTo(x,0);cx.lineTo(x,H);cx.stroke();}"
"function update(m){document.getElementById('mm').style.width=m.mem+'%';"
"document.getElementById('mh').style.width=m.hap+'%';"
"document.getElementById('mi').style.width=(m.miclv||0)+'%';draw(m.b,m.cut);"
"if(!init){init=true;let on=document.getElementById('on');on.checked=!!m.on;"
"document.getElementById('on_v').textContent=m.on?'on':'off';"
"let mc=document.getElementById('mic');mc.checked=!!m.mic;"
"document.getElementById('mic_v').textContent=m.mic?'on':'off';"
"let jk=document.getElementById('jack');jk.checked=!!m.jack;"
"document.getElementById('jack_v').textContent=m.jack?'Jack':'Membrane';"
"let ld=document.getElementById('leds');ld.checked=!!m.leds;"
"document.getElementById('leds_v').textContent=m.leds?'on':'off';"
"let c=document.getElementById('cut');c.value=m.cut;document.getElementById('cut_v').textContent=m.cut+' Hz';"
"let g=document.getElementById('gain');g.value=m.gain;document.getElementById('gain_v').textContent=(+m.gain).toFixed(1);"
"let a=document.getElementById('amp');a.value=m.amp;document.getElementById('amp_v').textContent=m.amp;}}"
"function conn(){ws=new WebSocket('ws://'+location.host+'/ws');"
"ws.onopen=()=>st('connected');ws.onclose=()=>{st('disconnected \\u2014 reconnecting\\u2026');init=false;setTimeout(conn,1000);};"
"ws.onmessage=e=>{let m=JSON.parse(e.data);if(m.bf){bf=m.bf;return;}update(m);};}"
"function fit(){cv.width=cv.clientWidth;cv.height=cv.clientHeight;}"
"addEventListener('resize',fit);fit();conn();</script></body></html>";

static char g_bf_json[512];   // {"bf":[..]} einmal pro Client gesendet

static int ws_send(int fd, const char *msg) {
    size_t len = strlen(msg);
    uint8_t hdr[4]; int hl;
    if (len < 126) { hdr[0]=0x81; hdr[1]=(uint8_t)len; hl=2; }
    else { hdr[0]=0x81; hdr[1]=126; hdr[2]=(len>>8)&0xFF; hdr[3]=len&0xFF; hl=4; }
    if (send(fd, hdr, hl, MSG_NOSIGNAL) < 0) return -1;
    if (send(fd, msg, len, MSG_NOSIGNAL) < 0) return -1;
    return 0;
}

// Eingehende WS-Config-Nachricht: {"k":"cut","v":150} (whitespace-tolerant).
static void web_apply(struct data *d, const char *payload) {
    char k[16] = {0}; double v;
    const char *kp = strstr(payload, "\"k\"");
    const char *vp = strstr(payload, "\"v\"");
    if (!kp || !vp) return;
    kp = strchr(kp + 3, ':'); if (!kp) return;
    while (*kp == ':' || *kp == ' ' || *kp == '"') kp++;
    int i = 0; while (*kp && *kp != '"' && i < 15) k[i++] = *kp++;
    k[i] = 0;
    vp = strchr(vp + 3, ':'); if (!vp) return;
    v = atof(vp + 1);
    pthread_mutex_lock(&d->lock);
    if (!strcmp(k, "cut")) {
        d->cfg.cutoff = (float)(v < 20 ? 20 : (v > 2000 ? 2000 : v));
        d->cfg_apply = 1;
    } else if (!strcmp(k, "gain")) {
        d->cfg.gain = (float)(v < 0 ? 0 : (v > 8 ? 8 : v));
    } else if (!strcmp(k, "amp")) {
        int a = (int)v; d->cfg.amp = a < 1 ? 1 : (a > 127 ? 127 : a);
    } else if (!strcmp(k, "on")) {
        d->cfg.enabled = (v != 0);
    } else if (!strcmp(k, "mic")) {
        d->cfg.microphone = (v != 0);
    } else if (!strcmp(k, "jack")) {
        d->cfg.jack = (v != 0);
    } else if (!strcmp(k, "leds")) {
        d->cfg.leds = (v != 0);
    }
    save_config(d);                 // persistieren (+ cfg_mtime, kein Reload-Echo)
    pthread_mutex_unlock(&d->lock);
}

static int http_read(int fd, char *buf, int cap) {
    int n = 0;
    while (n < cap - 1) {
        int r = recv(fd, buf + n, cap - 1 - n, 0);
        if (r <= 0) break;
        n += r;
        buf[n] = 0;
        if (strstr(buf, "\r\n\r\n")) break;
    }
    buf[n] = 0;
    return n;
}

// Neue Verbindung annehmen: WebSocket-Handshake oder die Seite ausliefern.
// Rueckgabe: fd (>=0) wenn es ein WS-Client wurde, sonst -1 (Seite + close).
static int web_accept(int lfd) {
    struct sockaddr_in ca; socklen_t cl = sizeof(ca);
    int fd = accept(lfd, (struct sockaddr*)&ca, &cl);
    if (fd < 0) return -1;
    struct timeval tv = {3, 0};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    char req[2048];
    if (http_read(fd, req, sizeof(req)) <= 0) { close(fd); return -1; }
    char *key = strstr(req, "Sec-WebSocket-Key:");
    if (!key) {                                   // normale HTTP-Anfrage -> Seite
        char hdr[256];
        int len = (int)strlen(PAGE);
        int hl = snprintf(hdr, sizeof(hdr),
            "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
            "Content-Length: %d\r\nConnection: close\r\n\r\n", len);
        send(fd, hdr, hl, MSG_NOSIGNAL);
        send(fd, PAGE, len, MSG_NOSIGNAL);
        close(fd);
        return -1;
    }
    key += 18;
    while (*key == ' ') key++;
    char k[128]; int i = 0;
    while (*key && *key != '\r' && *key != '\n' && i < 100) k[i++] = *key++;
    k[i] = 0;
    char cat[200]; snprintf(cat, sizeof(cat),
        "%s258EAFA5-E914-47DA-95CA-C5AB0DC85B11", k);
    uint8_t dig[20]; sha1((uint8_t*)cat, strlen(cat), dig);
    char acc[40]; b64(dig, 20, acc);
    char resp[256];
    int rl = snprintf(resp, sizeof(resp),
        "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n", acc);
    send(fd, resp, rl, MSG_NOSIGNAL);
    tv.tv_sec = 0; setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    fcntl(fd, F_SETFL, O_NONBLOCK);
    ws_send(fd, g_bf_json);                       // Band-Frequenzen einmalig
    return fd;
}

// Eingehende WS-Frames verarbeiten. -1 = Verbindung schliessen. Mehrere Frames
// koennen TCP-koalesziert in einem recv() ankommen -> alle im Puffer abarbeiten.
static int web_recv(struct data *d, int fd) {
    uint8_t b[4096];
    int n = recv(fd, b, sizeof(b), 0);
    if (n <= 0) return (n == 0) ? -1 : (errno == EAGAIN ? 0 : -1);
    int pos = 0;
    while (pos + 2 <= n) {
        int opcode = b[pos] & 0x0F, masked = b[pos+1] & 0x80;
        int len = b[pos+1] & 0x7F, idx = pos + 2;
        if (len == 126) { if (pos + 4 > n) break; len = (b[pos+2]<<8)|b[pos+3]; idx = pos + 4; }
        if (opcode == 0x8) return -1;             // close
        if (!masked || len > 1024 || idx + 4 + len > n) break;
        uint8_t *mask = b + idx, *pl = b + idx + 4;
        for (int i = 0; i < len; i++) pl[i] ^= mask[i & 3];
        uint8_t saved = pl[len]; pl[len] = 0;
        if (opcode == 0x1) web_apply(d, (char*)pl);  // Text -> Config
        pl[len] = saved;
        pos = idx + 4 + len;
    }
    return 0;
}

static void *web_thread(void *arg) {
    struct data *d = arg;
    int lfd = socket(AF_INET, SOCK_STREAM, 0);
    if (lfd < 0) return NULL;
    int one = 1; setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in a; memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);   // nur 127.0.0.1
    a.sin_port = htons((uint16_t)d->cfg.web_port);
    if (bind(lfd, (struct sockaddr*)&a, sizeof(a)) < 0 || listen(lfd, 8) < 0) {
        fprintf(stderr, "Web-UI: Port %d nicht bindbar (%s) — UI aus.\n",
                d->cfg.web_port, strerror(errno));
        close(lfd); return NULL;
    }
    fprintf(stderr, "Web-UI: http://localhost:%d\n", d->cfg.web_port);

    int cfd[WEB_MAX_CLIENTS]; for (int i = 0; i < WEB_MAX_CLIENTS; i++) cfd[i] = -1;
    struct timespec last; clock_gettime(CLOCK_MONOTONIC, &last);
    for (;;) {
        struct pollfd pfd[WEB_MAX_CLIENTS + 1];
        pfd[0].fd = lfd; pfd[0].events = POLLIN;
        int nf = 1;
        for (int i = 0; i < WEB_MAX_CLIENTS; i++)
            if (cfd[i] >= 0) { pfd[nf].fd = cfd[i]; pfd[nf].events = POLLIN; nf++; }
        poll(pfd, nf, 50);

        if (pfd[0].revents & POLLIN) {
            int slot = -1;
            for (int i = 0; i < WEB_MAX_CLIENTS; i++) if (cfd[i] < 0) { slot = i; break; }
            int nfd = web_accept(lfd);
            if (nfd >= 0) {
                if (slot < 0) { close(nfd); }      // voll -> ablehnen
                else { cfd[slot] = nfd; d->web_clients++; }
            }
        }
        for (int p = 1; p < nf; p++) {
            if (!(pfd[p].revents & (POLLIN|POLLHUP|POLLERR))) continue;
            int fd = pfd[p].fd;
            if (web_recv(d, fd) < 0) {
                for (int i = 0; i < WEB_MAX_CLIENTS; i++) if (cfd[i] == fd) cfd[i] = -1;
                close(fd); d->web_clients--;
            }
        }
        // ~20x/s Analyser+Config an alle Clients senden
        struct timespec now; clock_gettime(CLOCK_MONOTONIC, &now);
        double ms = (now.tv_sec-last.tv_sec)*1000.0 + (now.tv_nsec-last.tv_nsec)/1e6;
        if (ms >= 45.0) {
            last = now;
            char msg[768]; int o;
            pthread_mutex_lock(&d->lock);
            o = snprintf(msg, sizeof(msg),
                "{\"on\":%d,\"cut\":%.0f,\"gain\":%.2f,\"amp\":%d,\"mic\":%d,\"jack\":%d,\"leds\":%d,"
                "\"mem\":%d,\"hap\":%d,\"miclv\":%d,\"b\":[",
                d->cfg.enabled, d->cfg.cutoff, d->cfg.gain, d->cfg.amp,
                d->cfg.microphone, d->cfg.jack, d->cfg.leds,
                d->ana_mem, d->ana_hap, d->ana_mic);
            for (int bnd = 0; bnd < NBANDS; bnd++)
                o += snprintf(msg+o, sizeof(msg)-o, "%s%d", bnd?",":"", d->ana_bands[bnd]);
            pthread_mutex_unlock(&d->lock);
            o += snprintf(msg+o, sizeof(msg)-o, "]}");
            for (int i = 0; i < WEB_MAX_CLIENTS; i++)
                if (cfd[i] >= 0 && ws_send(cfd[i], msg) < 0) {
                    close(cfd[i]); cfd[i] = -1; d->web_clients--;
                }
        }
    }
    return NULL;
}

static void web_ui_start(struct data *d) {
    analyser_init();                              // Band-Frequenzen bereitstellen
    int o = snprintf(g_bf_json, sizeof(g_bf_json), "{\"bf\":[");
    for (int b = 0; b < NBANDS; b++)
        o += snprintf(g_bf_json+o, sizeof(g_bf_json)-o, "%s%d", b?",":"",
                      (int)(g_band_hz[b] + 0.5f));
    snprintf(g_bf_json+o, sizeof(g_bf_json)-o, "]}");
    pthread_t th;
    pthread_create(&th, NULL, web_thread, d);
    pthread_detach(th);
}

// ============================ Voice-In (Mikrofon) =============================
// PipeWire-Source-Callback: Mono-PCM aus dem Ring in den Graph schieben.
static void on_process_src(void *userdata) {
    struct data *d = userdata;
    struct pw_buffer *b = pw_stream_dequeue_buffer(d->src_stream);
    if (!b) return;
    struct spa_buffer *buf = b->buffer;
    if (!buf || !buf->datas || !buf->n_datas || !buf->datas[0].chunk) {
        pw_stream_queue_buffer(d->src_stream, b);
        return;
    }
    buf->datas[0].chunk->size = 0;
    float *dst = buf->datas[0].data;
    if (dst) {
        uint32_t maxf = buf->datas[0].maxsize / sizeof(float);
        // Quantum: was der Graph anfordert. b->requested gibt's erst ab PipeWire
        // 0.3.49; aeltere (z.B. Ubuntu 22.04 fuer den prebuilt Release) haben es
        // nicht -> maxf, das durch node.latency "512/48000" begrenzt ist.
#if defined(PW_CHECK_VERSION) && PW_CHECK_VERSION(0, 3, 49)
        uint32_t req = (b->requested && (uint32_t)b->requested <= maxf)
                       ? (uint32_t)b->requested : maxf;
#else
        uint32_t req = maxf;
#endif
        pthread_mutex_lock(&d->mic_lock);
        uint32_t avail = (uint32_t)((d->mic_w - d->mic_r + MIC_RING_FRAMES) % MIC_RING_FRAMES);
        if (!d->mic_ready && avail >= MIC_PREBUF) d->mic_ready = 1;  // Polster voll -> los
        for (uint32_t i = 0; i < req; i++) {            // IMMER volle req Frames liefern
            if (d->mic_ready && d->mic_r != d->mic_w) {
                dst[i] = d->mic_ring[d->mic_r];
                d->mic_r = (d->mic_r + 1) % MIC_RING_FRAMES;
            } else {
                dst[i] = 0.f;                           // Prebuffer / echter Underrun
                d->mic_ready = 0;                       // -> Polster neu aufbauen
            }
        }
        pthread_mutex_unlock(&d->mic_lock);
        b->size = req;
        buf->datas[0].chunk->offset = 0;
        buf->datas[0].chunk->stride = sizeof(float);
        buf->datas[0].chunk->size = req * sizeof(float);
    }
    pw_stream_queue_buffer(d->src_stream, b);
}

static void mic_source_state(void *userdata, enum pw_stream_state old,
                             enum pw_stream_state state, const char *error) {
    (void)old;
    (void)error;
    struct data *d = userdata;
    pthread_mutex_lock(&d->mic_lock);
    d->mic_streaming = state == PW_STREAM_STATE_STREAMING;
    d->mic_r = d->mic_w = d->mic_ready = 0;
    pthread_mutex_unlock(&d->mic_lock);
    if (state == PW_STREAM_STATE_ERROR) mic_input_failed(d, 1);
}

static const struct pw_stream_events src_stream_events = {
    .version = PW_VERSION_STREAM_EVENTS,
    .state_changed = mic_source_state,
    .process = on_process_src,
};

static bool mic_start(struct data *d, struct pw_core *core) {
    if (!d->cfg.microphone) return true;
    int err;
    d->mic_decoder = opus_decoder_create(MIC_RATE, 1, &err);
    if (!d->mic_decoder || err != OPUS_OK) return false;
    struct pw_loop *loop = pw_main_loop_get_loop(d->loop);
    d->mic_error_event = pw_loop_add_event(loop, mic_input_failed, d);
    if (!d->mic_error_event) return false;
    struct pw_properties *properties = pw_properties_new(
            PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, "Capture",
            PW_KEY_MEDIA_CLASS, "Audio/Source", PW_KEY_NODE_NAME, "ds5_edge_mic_lab",
            PW_KEY_NODE_DESCRIPTION, "DualSense Edge microphone (BT lab)",
            "priority.session", "0", PW_KEY_NODE_LATENCY, "512/48000", NULL);
    if (!properties) return false;
    d->src_stream = pw_stream_new(core, "DualSense Edge microphone (BT lab)", properties);
    if (!d->src_stream) return false;
    pw_stream_add_listener(d->src_stream, &d->mic_listener, &src_stream_events, d);
    uint8_t storage[512];
    struct spa_pod_builder builder = SPA_POD_BUILDER_INIT(storage, sizeof(storage));
    struct spa_audio_info_raw info = {
        .format = SPA_AUDIO_FORMAT_F32, .rate = MIC_RATE, .channels = 1,
        .position = { SPA_AUDIO_CHANNEL_MONO },
    };
    const struct spa_pod *param = spa_format_audio_raw_build(&builder, SPA_PARAM_EnumFormat, &info);
    return param && pw_stream_connect(d->src_stream, PW_DIRECTION_OUTPUT, PW_ID_ANY,
                                      PW_STREAM_FLAG_MAP_BUFFERS, &param, 1) >= 0;
}

static void mic_destroy(struct data *d) {
    if (d->src_stream) pw_stream_destroy(d->src_stream);
    if (d->mic_error_event)
        pw_loop_destroy_source(pw_main_loop_get_loop(d->loop), d->mic_error_event);
    if (d->mic_decoder) opus_decoder_destroy(d->mic_decoder);
}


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
    int gain = bass_setting("EDGE_AUDIO_BASS_GAIN_TENTHS", 10, 0, 80);
    int leds = bass_setting("EDGE_AUDIO_LEDS", 0, 0, 1);
    int analyser = bass_setting("EDGE_AUDIO_ANALYSER", 0, 0, 1);
    if (gain < 0 || leds < 0 || analyser < 0) return false;
    if ((getenv("EDGE_AUDIO_LEDS") && strlen(getenv("EDGE_AUDIO_LEDS")) != 1) ||
        (getenv("EDGE_AUDIO_ANALYSER") && strlen(getenv("EDGE_AUDIO_ANALYSER")) != 1)) return false;
    d->cfg.gain = gain / 10.f;
    d->cfg.leds = leds;
    d->feature_analyser = analyser;
    d->meter_path = analyser ? getenv("EDGE_AUDIO_METER_FILE") : NULL;
    d->feature_tuning_path = getenv("EDGE_AUDIO_FEATURE_TUNING_FILE");
    unsigned initial = pack_bass(level, cutoff, gain);
    atomic_init(&d->bass_wanted, initial);
    atomic_init(&d->bass_applied, initial);
    atomic_init(&d->led_touched, false);
    refresh_bass(d);
    d->cfg.cutoff = (float)cutoff;
    return true;
}

static bool configure_microphone(struct data *d) {
    const char *value = getenv("EDGE_AUDIO_MIC");
    if (value && strcmp(value, "0") && strcmp(value, "1")) {
        fprintf(stderr, "EDGE_AUDIO_MIC must be 0 or 1.\n");
        return false;
    }
    d->cfg.microphone = value && !strcmp(value, "1");
    return true;
}

static bool configure_output_route(struct data *d) {
    const char *route = getenv("EDGE_AUDIO_ROUTE");
    if (route && strcmp(route, "jack") && strcmp(route, "speaker")) {
        fprintf(stderr, "EDGE_AUDIO_ROUTE must be jack or speaker.\n");
        return false;
    }
    d->speaker_route = route && !strcmp(route, "speaker");
    d->cfg.jack = !d->speaker_route;
    return true;
}

int main(int argc, char **argv) {
    const char *trial = getenv("EDGE_AUDIO_PREFIX8_NEIGHBOR_TRIAL");
    const char *product = getenv("EDGE_AUDIO_PREFIX8_WORKER_LOWER");
    const char *product_prefix = getenv("EDGE_AUDIO_COMPACT_PREFIX8");
    const char *product_margin = getenv("EDGE_AUDIO_PHASE_PACING_US");
    const char *product_slot = getenv("EDGE_RESEARCH_CONTROL_SLOT");
    int slot = product_slot ? parse_control_slot(product_slot, strlen(product_slot)) : -1;
    if (!product || strcmp(product, "1") || !product_prefix || strcmp(product_prefix, "32") ||
            !product_margin || strcmp(product_margin, "400") || !product_slot || (slot < 0 || slot > 28) ||
            worker_poll_policy(getenv("EDGE_AUDIO_WORKER_POLL_US")) != 250 ||
            getenv("EDGE_AUDIO_WRITE_TRACE_FILE") || getenv("EDGE_AUDIO_PREFIX8_TIMING_TRIAL")) return 79;
    if (!trial || strcmp(trial, "1") || !getenv("EDGE_AUDIO_COMPACT_PREFIX8") ||
            !getenv("EDGE_AUDIO_REPRIME_FILE")) return 79;
#ifdef EDGE_RESEARCH_MATCHED_SLOT
    if (research_control_slot_init()) {
        fprintf(stderr, "Set EDGE_RESEARCH_CONTROL_SLOT to an integer from 0 through 255.\n");
        return 2;
    }
#endif
    pw_init(&argc, &argv);
    struct data d; memset(&d, 0, sizeof(d));
    d.worker_poll_us = 250;
    atomic_init(&d.neo_headset_gain, 0);
    const char *report = getenv("EDGE_AUDIO_HEADSET_REPORT");
    const char *fe28 = getenv("EDGE_AUDIO_NEO35_EXPLORATORY_FE28");
    const char *nearby = getenv("EDGE_AUDIO_NEO34_NEARBY_FE");
    const char *upper = getenv("EDGE_AUDIO_NEO34_UPPER_FE");
    if ((nearby && (!report || fe28 || upper || strcmp(nearby, "1"))) ||
            (upper && (!report || fe28 || strcmp(upper, "1")))) return 2;
    if (fe28 && (!report || strcmp(fe28, "1"))) {
        fprintf(stderr, "Exploratory FE28 requires neo35 and the explicit value 1.\n");
        return 2;
    }
    if (report) {
#ifdef EDGE_RESEARCH_MATCHED_SLOT
        unsigned fe = atomic_load_explicit(&research_control_slot, memory_order_relaxed);
        if (!strcmp(report, "neo35") && (nearby ? neo34_nearby_fe(fe) : upper ? neo34_upper_fe(fe) :
                 neo_headset_supported_fe(fe, fe28 != NULL))) {
            d.neo_headset = true;
            d.neo_headset_fe = fe;
        } else
#endif
        {
            fprintf(stderr, "The Neo report supports FE32, FE48 or FE255, explicit exploratory FE28, or an explicit compact trial range.\n");
            return 2;
        }
    }
    const char *short_report = getenv("EDGE_AUDIO_NEO34_SHORT");
    if (short_report) {
        if (strcmp(short_report, "1") || !d.neo_headset ||
                (d.neo_headset_fe != 32 && d.neo_headset_fe != 28 && !nearby && !upper)) return 2;
        d.neo34_headset = true;
    }
    const char *prefix8 = getenv("EDGE_AUDIO_COMPACT_PREFIX8");
    if (prefix8) {
        if (!d.neo34_headset || !neo34_nearby_fe(d.neo_headset_fe) ||
                (strcmp(prefix8, "24") && strcmp(prefix8, "28") &&
                 strcmp(prefix8, "32"))) return 2;
        d.compact_prefix8 = (unsigned)strtoul(prefix8, NULL, 10);
    }
    atomic_init(&d.research_failed, 0);
    atomic_init(&d.output_ready, 0);
    atomic_init(&d.output_gate, 0);
#ifdef RESEARCH_CHUNK_DIAG
    const char *diag_env=getenv("LINUXAUDIO_EXPERIMENT_CHUNK_DIAG");
    if (diag_env && strcmp(diag_env,"0") && strcmp(diag_env,"1")) return 1;
    d.diag_enabled=diag_env && !strcmp(diag_env,"1");
    atomic_init(&d.diag_seen,0); atomic_init(&d.diag_corrupt,0); atomic_init(&d.diag_empty,0);
    atomic_init(&d.diag_invalid_buffer,0); atomic_init(&d.diag_rejected_geometry,0);
    atomic_init(&d.diag_queue_full,0); atomic_init(&d.diag_unadmitted_frames,0); atomic_init(&d.diag_wrapped,0);
    if (!atomic_is_lock_free(&d.diag_seen) || !atomic_is_lock_free(&d.diag_corrupt) ||
        !atomic_is_lock_free(&d.diag_empty) || !atomic_is_lock_free(&d.diag_invalid_buffer) ||
        !atomic_is_lock_free(&d.diag_rejected_geometry) || !atomic_is_lock_free(&d.diag_queue_full) ||
        !atomic_is_lock_free(&d.diag_unadmitted_frames) || !atomic_is_lock_free(&d.diag_wrapped)) return 1;
#endif
#ifdef RESEARCH_WORKER
    atomic_init(&d.reprime_requested, 0);
    atomic_init(&d.reprime_started, 0);
    atomic_init(&d.reprime_resumed, 0);
    if (!atomic_is_lock_free(&d.reprime_requested) || !atomic_is_lock_free(&d.reprime_started)
            || !atomic_is_lock_free(&d.reprime_resumed)) return 1;
    atomic_init(&d.queue_head, 0); atomic_init(&d.queue_tail, 0);
    atomic_init(&d.worker_done, 0);
    if (!atomic_is_lock_free(&d.queue_head) || !atomic_is_lock_free(&d.queue_tail) ||
        !atomic_is_lock_free(&d.worker_done) || !atomic_is_lock_free(&d.research_failed) ||
        !atomic_is_lock_free(&d.output_ready)) return 1;
#endif

    // Fail closed: this experimental binary only accepts one explicit device.
    if ((argc != 8 && !(argc == 9 && (!strcmp(argv[8], "--minimal-state") || !strcmp(argv[8], "--volume-only-state")))) || strcmp(argv[1], "--audio-only-research") ||
        strcmp(argv[2], "--device") || strcmp(argv[4], "--controller-address") ||
        strcmp(argv[6], "--headphone-volume") || !*argv[7] ||
        strspn(argv[7], "0123456789") != strlen(argv[7]) || strlen(argv[7]) > 3 ||
        atoi(argv[7]) > 127 || !device_ok(argv[3]) || !address_ok(argv[5])) {
        fprintf(stderr, "Usage: %s --audio-only-research --device /dev/hidrawN --controller-address AA:BB:CC:DD:EE:FF --headphone-volume 0..127 [--minimal-state|--volume-only-state]\n", argv[0]);
        return 2;
    }
    if (!atomic_is_lock_free(&d.output_gate)) {
        fprintf(stderr, "Output gate is not lock-free\n"); return 1;
    }
    d.research_audio_only = 1;
    d.minimal_state = argc == 9 && !strcmp(argv[8], "--minimal-state");
    d.volume_only_state = argc == 9 && !strcmp(argv[8], "--volume-only-state");
    if (!configure_bass(&d)) return 79;
    struct tuning tuning = {(unsigned)atoi(argv[7]), 0, 250, 512, 0};
    d.preset_path = getenv("EDGE_RESEARCH_PRESET_FILE");
    d.reprime_path = getenv("EDGE_AUDIO_REPRIME_FILE");
    if (d.reprime_path && !*d.reprime_path) d.reprime_path = NULL;
    read_reprime_command(&d, 0, true);
    d.tuning_path = getenv("EDGE_AUDIO_TUNING_FILE");
    read_tuning(d.tuning_path, &tuning);
    atomic_init(&d.headphone_volume, tuning.gain);
    atomic_init(&d.pacing_ms, tuning.pacing);
    atomic_init(&d.block_observed, 0);
    atomic_init(&d.non512_callbacks, 0);
    atomic_init(&d.staging_carry_events, 0);
    const char *margin = getenv("EDGE_AUDIO_PHASE_PACING_US");
    if (margin) {
        size_t length = strlen(margin);
        if (length < 1 || length > 4 || strspn(margin, "0123456789") != length ||
                atoi(margin) > 1500) {
            fprintf(stderr, "Phase pacing margin must be 0 to 1500 microseconds.\n");
            return 2;
        }
        d.phase_pacing = true;
        d.phase_margin_us = (unsigned)atoi(margin);
    }
    d.block_requested = d.block_attempted = tuning.frames;
    if (!d.neo_headset || !d.neo34_headset || d.neo_headset_fe != 24 ||
            d.compact_prefix8 != 32 || tuning.frames != 512 || tuning.low_delay != 1 ||
            !d.phase_pacing || d.phase_margin_us != 400) return 79;
    d.feedback_ppm = EDGE_FEEDBACK_BASE_PPM;
    atomic_init(&d.feedback_stop,false);
    atomic_init(&d.feedback_last_valid_ns,0);
    atomic_init(&d.feedback_candidate_ns,0);
    atomic_init(&d.feedback_seq,0);
    atomic_init(&d.feedback_window_reads,0);
    atomic_init(&d.feedback_window_buckets,0);
    atomic_init(&d.feedback_requested_ppm,EDGE_FEEDBACK_BASE_PPM);
    atomic_init(&d.feedback_mean100,0);
    if (!configure_microphone(&d) || !configure_output_route(&d)) return 79;
    d.hidraw_fd = open(argv[3], O_WRONLY | O_CLOEXEC);
    if (d.hidraw_fd < 0) { perror("open hidraw"); return 1; }
    if (verify_open_handle(d.hidraw_fd, argv[5])) {
        fprintf(stderr, "Opened handle is not the explicitly selected Bluetooth Edge.\n");
        close(d.hidraw_fd); return 1;
    }
    snprintf(d.hidraw_path, sizeof(d.hidraw_path), "%s", argv[3]);
    snprintf(d.feedback_address, sizeof(d.feedback_address), "%s", argv[5]);
    pthread_mutex_init(&d.mic_lock, NULL);
    fprintf(stderr, "Research Edge: %s\n", d.hidraw_path);

    if (!init_encoders(&d, tuning.low_delay)) {
        fprintf(stderr, "opus configuration failed\n");
        close(d.hidraw_fd); pw_deinit(); return 1;
    }

    // Subwoofer-Defaults + Config (~/.DS5/config beim ersten Start anlegen).
    pthread_mutex_init(&d.lock, NULL);
    d.cfg.web = 0;
    if (d.feature_analyser || d.cfg.leds) analyser_init();
    sub_set_cutoff(&d, d.cfg.cutoff);
    // Setup is deferred until the stream becomes PAUSED.
    // Preroll: Stille-Frames laufen einfach mit (acc startet leer -> Stille)
    (void)PREROLL_PKTS;

    d.loop = pw_main_loop_new(NULL);
    if (!d.loop) { close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1; }
    if (!pw_loop_add_signal(pw_main_loop_get_loop(d.loop), SIGINT, stop_loop, &d) ||
        !pw_loop_add_signal(pw_main_loop_get_loop(d.loop), SIGTERM, stop_loop, &d)) {
        fprintf(stderr, "PipeWire signal setup failed\n");
        pw_main_loop_destroy(d.loop); close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }
#ifdef EDGE_RESEARCH_MATCHED_SLOT
    if (start_control_slot_timer(&d, pw_main_loop_get_loop(d.loop)) < 0) {
        fprintf(stderr, "FE preset timer setup failed\n");
        pw_main_loop_destroy(d.loop); close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }
#endif
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
    start_packet_stats(&d, pw_main_loop_get_loop(d.loop), tuning.sample_ms);
#endif
    char latency_request[24];
    snprintf(latency_request, sizeof(latency_request), "%u/%u", tuning.frames, SRC_RATE);
    struct pw_properties *sink_props = pw_properties_new(
            PW_KEY_MEDIA_TYPE, "Audio",
            PW_KEY_MEDIA_CATEGORY, "Playback",
            PW_KEY_MEDIA_CLASS, "Audio/Sink",
            PW_KEY_NODE_NAME, getenv("EDGE_FEATURE_PICKER_NAMES") ? (d.speaker_route ? "DualSense Edge speaker (BT lab)" : "DualSense Edge headphones (BT-LL)") : (d.speaker_route ? "ds5_edge_speaker_lab" : "ds5_edge_research_only"),
            "priority.session", "0",
            PW_KEY_NODE_DESCRIPTION, d.speaker_route ? "DualSense Edge speaker (BT lab)" : "DualSense Edge headphones (BT-LL)",
            PW_KEY_NODE_LATENCY, latency_request,
            PW_KEY_NODE_GROUP, "edge-headphones-bt-private",
            PW_KEY_PRIORITY_DRIVER, "3000",
            PW_KEY_NODE_WANT_DRIVER, "true",
            PW_KEY_NODE_FORCE_QUANTUM, "512",
            NULL);
    if (!sink_props) {
        fprintf(stderr, "PipeWire properties allocation failed\n");
        pw_main_loop_destroy(d.loop); close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }
    struct pw_context *edge_context = pw_context_new(pw_main_loop_get_loop(d.loop), NULL, 0);
    struct pw_core *edge_core = edge_context ? pw_context_connect(edge_context, NULL, 0) : NULL;
    d.stream = edge_core ? pw_stream_new(edge_core, d.speaker_route ? "DualSense Edge speaker (BT lab)" : "Edge Headphones (BT)", sink_props) : NULL;
    struct spa_hook edge_listener;
    if (d.stream) pw_stream_add_listener(d.stream, &edge_listener, &stream_events, &d);
    else if (!edge_core) pw_properties_free(sink_props);
    if (!d.stream) {
        fprintf(stderr, "PipeWire stream creation failed\n");
        if (edge_core) pw_core_disconnect(edge_core);
        if (edge_context) pw_context_destroy(edge_context);
        pw_main_loop_destroy(d.loop); close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }

    d.pull_timer = pw_loop_add_timer(pw_main_loop_get_loop(d.loop),
                                     edge_pull_timeout, &d);
    if (!d.pull_timer) {
        fprintf(stderr, "Edge private pull timer creation failed.\n");
        pw_stream_destroy(d.stream);
        pw_core_disconnect(edge_core); pw_context_destroy(edge_context);
        pw_main_loop_destroy(d.loop); close(d.hidraw_fd);
        destroy_encoders(&d); pw_deinit(); return 1;
    }

    uint8_t buffer[1024];
    struct spa_pod_builder bld = SPA_POD_BUILDER_INIT(buffer, sizeof(buffer));
    struct spa_audio_info_raw info = {
        .format = SPA_AUDIO_FORMAT_F32,
        .rate = SRC_RATE,
        .channels = SINK_CH,                 // FL = Membran, FR = Haptik
        .position = { SPA_AUDIO_CHANNEL_FL, SPA_AUDIO_CHANNEL_FR },
    };
    const struct spa_pod *params[1];
    params[0] = spa_format_audio_raw_build(&bld, SPA_PARAM_EnumFormat, &info);

    int connect_result = pw_stream_connect(d.stream,
        PW_DIRECTION_INPUT,                 // Sink = empfaengt Audio
        PW_ID_ANY,
        PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS |
        PW_STREAM_FLAG_RT_PROCESS | PW_STREAM_FLAG_DRIVER,
        params, 1);
    if (connect_result < 0) {
        fprintf(stderr, "PipeWire stream connect failed: %d\n", connect_result);
        pw_loop_destroy_source(pw_main_loop_get_loop(d.loop), d.pull_timer);
        pw_stream_destroy(d.stream);
    pw_core_disconnect(edge_core); pw_context_destroy(edge_context); pw_main_loop_destroy(d.loop);
        close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }

    atomic_init(&d.mic_decoded, 0);
    atomic_init(&d.mic_last_ms, 0);
    if (!mic_start(&d, edge_core) ||
        pthread_create(&d.feedback_thread, NULL, feedback_reader, &d)) {
        mic_destroy(&d);
        pw_loop_destroy_source(pw_main_loop_get_loop(d.loop), d.pull_timer);
        pw_stream_destroy(d.stream);
        pw_core_disconnect(edge_core); pw_context_destroy(edge_context); pw_main_loop_destroy(d.loop);
        close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }
    d.feedback_thread_started = true;
#ifdef RESEARCH_WORKER
    if (pthread_create(&d.worker, NULL, worker_main, &d)) {
        atomic_store_explicit(&d.feedback_stop,true,memory_order_release);
        if (pthread_join(d.feedback_thread,NULL)) _Exit(124);
        mic_destroy(&d);
        pw_loop_destroy_source(pw_main_loop_get_loop(d.loop), d.pull_timer);
        pw_stream_destroy(d.stream);
    pw_core_disconnect(edge_core); pw_context_destroy(edge_context); pw_main_loop_destroy(d.loop);
        close(d.hidraw_fd); destroy_encoders(&d); pw_deinit(); return 1;
    }
#endif
    fprintf(stderr, "Edge sink active, microphone %s.\n", d.cfg.microphone ? "on" : "off");
    int loop_result = pw_main_loop_run(d.loop);
    close_output_gate(&d);
    atomic_store_explicit(&d.feedback_stop,true,memory_order_release);
    if (d.feedback_thread_started && pthread_join(d.feedback_thread,NULL)) _Exit(124);
    if (wait_output_quiescent(&d, 250) < 0) {
        // Distinct status: no output quiescence established; no blocking log.
        _Exit(124);
    }
    if (loop_result < 0) {
        d.research_failed = 1;
    }
#ifdef RESEARCH_WORKER
    if (wait_worker_done(&d, 250) < 0) _Exit(124);
    if (pthread_join(d.worker, NULL)) _Exit(124);
#endif
#ifdef EDGE_LOCAL_PACKET_TELEMETRY
    if (d.packet_stats_path) {
        publish_packet_stats(&d, 0);
        unsigned failed = atomic_load_explicit(&d.packet_failed, memory_order_relaxed);
        unsigned full = atomic_load_explicit(&d.diag_queue_full, memory_order_relaxed);
        if (failed || full)
            fprintf(stderr, "Edge packet summary: write failures=%u queue overflows=%u\n", failed, full);
    }
#endif
    if (d.cfg.microphone) {
        int off = mic_end_duplex(&d);
        fprintf(stderr, "EDGE_MIC decoded=%" PRIu64 " off_write=%s\n",
                atomic_load(&d.mic_decoded), !d.mic_dirty ? "unused" : off ? "failed" : "completed");
        if (off) d.research_failed = 1;
        mic_destroy(&d);
    }
    edge_pull_stop(&d);
    pw_loop_destroy_source(pw_main_loop_get_loop(d.loop), d.pull_timer);
    pw_stream_destroy(d.stream);
    pw_core_disconnect(edge_core); pw_context_destroy(edge_context);
    pw_main_loop_destroy(d.loop);
    destroy_encoders(&d);
    close(d.hidraw_fd);
    pw_deinit();
#ifdef RESEARCH_CHUNK_DIAG
    diag_emit_nonblocking(&d);
#endif
    fprintf(stderr, "EDGE_BYTE65_ACTIVATIONS_V1 total=%llu retained=%u\n",
            (unsigned long long)d.feedback_activation_total,
            (unsigned)(d.feedback_activation_total < 16 ? d.feedback_activation_total : 16));
    for (unsigned i=0;i<d.feedback_activation_total && i<16;i++) {
        const struct feedback_activation *a=&d.feedback_activations[i];
        fprintf(stderr, "EDGE_BYTE65_ACTIVATION_V1 epoch=%u arm_mono_ns=%llu "
                "first_deadline_ns=%llu forecast_start_total=%llu "
                "steps_start_total=%llu prior_ppm=%d initial_ppm=%d\n",
                i,(unsigned long long)a->arm_mono_ns,
                (unsigned long long)a->first_deadline_ns,
                (unsigned long long)a->forecast_start_total,
                (unsigned long long)a->steps_start_total,a->prior_ppm,
                EDGE_FEEDBACK_BASE_PPM);
    }
    fprintf(stderr, "EDGE_BYTE65_TELEMETRY_V1 forecast_total=%llu forecast_retained=%u "
            "steps_total=%llu steps_retained=%u\n",
            (unsigned long long)d.forecast_count,d.forecast_retained,
            (unsigned long long)d.feedback_steps_total,d.feedback_steps_count);
    fprintf(stderr, "EDGE_BYTE65_STARTUP_GUARD_V1 released=%u release_decision=%u "
            "guarded_decisions=%u decisions=%u\n",d.startup_guard_released,
            d.startup_guard_released ? d.startup_guard_release_decision : UINT_MAX,
            d.startup_guarded_decisions,d.forecast_retained);
    for (unsigned i=0;i<d.forecast_retained;i++) {
        const struct startup_guard_row *row=&d.startup_guard_rows[i];
        fprintf(stderr, "EDGE_BYTE65_STARTUP_GUARD_DECISION_V1 decision=%u code=%u "
                "trend100=%d before_raw=%d after_raw=%d\n",
                row->decision,row->code,row->trend100,row->before_raw,row->after_raw);
    }
    fprintf(stderr, "EDGE_BYTE65_FORECAST_V1 decisions=%u usable=%u fallback=%u\n",
            d.forecast_retained,d.forecast_used,d.forecast_retained-d.forecast_used);
    for (unsigned i=0;i<d.forecast_retained;i++) {
        const struct forecast_row *row=&d.forecast_rows[i];
        fprintf(stderr, "EDGE_BYTE65_FORECAST_DECISION_V1 decision=%u expected_ns=%llu "
                "current_valid=%u used=%u reads=%u buckets=%u mean100=%d "
                "prior4_mean100=%d history_age_ms=%u lead100=%d "
                "base_raw=%d chosen_raw=%d applied_ppm=%d\n",
                row->decision,(unsigned long long)row->expected_ns,
                row->current_valid,row->used,row->reads,row->buckets,row->mean100,
                row->prior4_mean100,row->history_age_ms,row->lead100,
                row->base_raw,row->chosen_raw,row->applied_ppm);
    }
    fprintf(stderr, "EDGE_BYTE65_FEEDBACK_V1 slew=%d valid_reports=%llu valid_windows=%u "
            "reader_status=%u steps=%u final_ppm=%d\n", EDGE_FEEDBACK_SLEW,
            (unsigned long long)d.feedback_valid_reports, d.feedback_valid_windows,
            d.feedback_reader_status,d.feedback_steps_count,d.feedback_ppm);
    for (unsigned i=0;i<d.feedback_steps_count;i++) {
        const struct feedback_step *step=&d.feedback_steps[i];
        fprintf(stderr, "EDGE_BYTE65_STEP_V1 tick=%llu expected_ns=%llu old=%d new=%d "
                "raw=%d mean100=%d reads=%u buckets=%u\n",
                (unsigned long long)step->tick,(unsigned long long)step->expected_ns,
                step->old_ppm,step->new_ppm,step->raw_ppm,step->mean100,
                step->reads,step->buckets);
    }
    fprintf(stderr, "EDGE_PULL_RECOVERY_V1 count=%llu max_ns=%llu last_tick=%llu "
                "first_tick=%llu first_now_ns=%llu first_expected_ns=%llu\n",
                (unsigned long long)d.pull_late_count, (unsigned long long)d.pull_late_max_ns,
                (unsigned long long)d.pull_late_last_tick, (unsigned long long)d.pull_late_first_tick,
                (unsigned long long)d.pull_late_first_now_ns, (unsigned long long)d.pull_late_first_expected_ns);
    if (d.pull_fail_reason)
        fprintf(stderr, "EDGE_PULL_FAILURE_V1 reason=%u now_ns=%llu expected_ns=%llu "
                "expirations=%llu tick=%llu gate=%d rc=%d\n",
                d.pull_fail_reason, (unsigned long long)d.pull_fail_now,
                (unsigned long long)d.pull_fail_expected,
                (unsigned long long)d.pull_fail_expirations,
                (unsigned long long)d.pull_fail_tick, d.pull_fail_gate, d.pull_fail_rc);
    return d.research_failed ? 1 : 0;
}
