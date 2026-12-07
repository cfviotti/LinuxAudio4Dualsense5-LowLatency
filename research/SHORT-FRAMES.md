# Shorter Opus frames and rapid screening

The sender's usual report consumes 512 source samples per channel at
48 kHz, converts them to 480 samples and encodes them as one 10 ms Opus
frame. The host emits one report per roughly 10.667 ms of source audio.
Shorter encoding would be useful only if the physical receiver played
the expected signal at the intended cadence.

## Playback format checks

| Candidate | Bench result | Physical result |
|---|---|---|
| Single 5 ms frame padded to 200 bytes | The fake writer decoded 448 stereo reports of 240 samples from the same input that gave 224 ordinary 480-sample reports. Frame length, report size and CRC checks passed. | At FE32, the short sender's maximum sampled write gap was 5.65 ms. The Deck reference retained its expected pitch, while the Edge matched neither pilot nor the known waveform in 23 analyzed windows. Both 10 ms controls recovered. |
| Two 5 ms frames in one Opus payload | The candidate kept one headset report covering two short codec frames. | The Edge matched zero of 23 windows in both the Reference and tone-pilot brackets. The surrounding ordinary-frame arms recovered usable matches. |
| One native 5 ms frame with no padding | The encoder produced a 200-byte code-0 packet at 320 kb/s. The staged binary used a 160 kb/s control and held the outer 398-byte Bluetooth report fixed. | In the 10 → 5 → 10 bracket, telemetry showed about 5.333 ms report spacing in the short arm. Edge audio level remained similar, yet neither pilot matched and the timing matcher found 0 of 23 matches. The returning 10 ms arm matched both pilots and 23 of 23 windows. |
| 480 source samples with no 512-to-480 conversion | Kept a single 480-sample codec frame and requested 10 ms pacing. | Both Edge pilot frequencies appeared at 93.75% of their expected pitch. The Deck pilot stayed at 100%. The timing matcher found 0 of 23 matches. The result supports a mismatch with the established cadence and does not establish the controller's clock mechanism. |
| Ordinary 10 ms frame padded to 200 bytes | Used a lower bitrate with the established report cadence. | The Edge reproduced the waveform, including all ten windows in the first comparison. Its short recheck had a 44 ms analog gap candidate. Padding alone cannot explain the short-format failures. |

An audible signal or a correctly encoded host report is an incomplete
compatibility check. The failed physical arms above have no usable
latency estimate. These results apply to the tested formats and FE
settings.

## Opus application mode and physical delay

With the same 10 ms frame size, the research libopus build reported
312 samples of encoder lookahead in Audio mode and 120 in Restricted
Lowdelay mode. At 48 kHz the difference is 4 ms. This is a property
of the encoder configuration. The analog comparison also includes the
sender queue, radio, controller, wired reference and recorder.

The November 11 vDS comparison changed Opus application mode in the
isolated audio component. Each arm used the same probe with 12 active
seconds and omitted the feed-latency override. The table preserves both
rejected controls as well as the accepted signal measurements.

| Arm | Edge minus Deck median | Evidence status |
|---|---:|---|
| Audio, opening | 79.206 ms | Exploratory analog result. The host monitor differed from the source, and the sender reported an untimed pacing reanchor. |
| Restricted Lowdelay | 70.703 ms | Passed source and host checks. |
| Audio, middle | 91.995 ms | Passed source and host checks. |
| Restricted Lowdelay, repeat | Unavailable | Neither analog channel matched the source. Both contained high-level broadband energy while the upstream host monitor matched exactly. |
| Audio, closing | 76.712 ms | Passed source and host checks. |

The three accepted arms each matched 23 of 23 source windows and had
zero severe 5 ms or 20 ms energy flags. The accepted Audio controls
were 15.283 ms apart. The first Restricted Lowdelay arm was 21.292 ms
earlier than the middle control and 6.009 ms earlier than the closing
control. A valid low-delay repeat was missing, so the test could not
resolve a repeatable physical codec advantage in this component.
[Earlier vDS component results](ALTERNATE-PATHS.md#vds-audio-component) · [Run provenance](index.json)

On November 28, a separate FE24 diagnostic used Audio mode with compact
byte 8 fixed at 32, a 400 µs send margin and 512-frame callbacks. It
matched 335 windows over 84 seconds with zero detected Edge-only cuts.
Its paired median and p90 were 9.25 and 11.00 ms, with a 4.24 ms swing.
It missed the strict p90 target of less than 11 ms. This single run
checks that mode against the target and leaves the size of any
mode-related change in FE24 open. [Run provenance](index.json)

### Check the codec lookahead locally

The archived [lookahead probe](archive/analysis/vds-opus-lowdelay-component/lookahead.cpp)
queries libopus with 48 kHz stereo, 160 kb/s CBR, complexity zero and
10 ms framing. It needs a C++ compiler and the libopus development package.

```sh
opus_probe_dir=$(mktemp -d "$PWD/opus-lookahead.XXXXXX")
c++ -O2 $(pkg-config --cflags opus) \
  research/archive/analysis/vds-opus-lowdelay-component/lookahead.cpp \
  -o "$opus_probe_dir/lookahead" $(pkg-config --libs opus)
"$opus_probe_dir/lookahead"
```

## How the quick screen filtered candidates

The November 27 checkpoint counted 208 completed short arms across 121
distinct combinations of FE, compact byte 8, phase margin, page scan,
callback size, worker polling and codec. The total includes inconclusive
arms with saved results. FE27 with byte 8 = 28 measured 6.75 ms p90 in an
ordinary-scan short arm with no confirmed gaps. A subsequent ordinary
start at those settings measured 7.25 ms p90 with clean short coverage.
Neither establishes an eight-minute result.

Repetition was necessary even for a clean opening. In a separate
November 26 sweep, the FE30 point with default Opus prediction had a
clean 2.5-second screen at 17.75 ms p90. Its 20-second follow-up was
12.38 ms p90, with a 36 ms quiet-gap candidate, a replay candidate and
145 of 159 matched windows. The wired reference remained clear in
all 159 windows. A failed recorder launch, incomplete match or rejected
startup stays in the record with its own reason.
[Fastest failed candidates](FAILED-CANDIDATES.md) · [Run index](index.json)

## Reproduce the host-side probe

The archive includes the historical [FE30 base](archive/senders/fe30-live.c),
[offline source generator](archive/analysis/linuxaudio-short-frame-offline/prepare.py)
and [fake-writer probe](archive/analysis/linuxaudio-short-frame-offline/probe.c).
The generator creates control and short C files whose normal entry point
exits before opening a device. The probe exercises their accumulator,
packet builder and local Opus decoder with generated PCM. Build it with
GCC, PipeWire, Opus and zlib development headers.

```sh
short_lab=research/archive/analysis/linuxaudio-short-frame-offline
mkdir -p dist/short-frames/control dist/short-frames/short
for mode in control short; do
  build="dist/short-frames/$mode"
  python3 -I -B "$short_lab/prepare.py" research/archive/senders/fe30-live.c "$mode" "$build/candidate.c"
  cc -O2 -DEDGE_RESEARCH_MATCHED_SLOT -DRESEARCH_WORKER -DRESEARCH_CHUNK_DIAG \
    -DEDGE_EXPERIMENT_EXACT_RATIO -DEDGE_EXPERIMENT_SETUP_GATE \
    -DEDGE_EXPERIMENT_SETUP_COLLISION_CAS -DEDGE_EXPERIMENT_QUIT_FAIL_EXIT \
    -DEDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT -DEDGE_LOCAL_PACKET_TELEMETRY \
    -I"$build" "$short_lab/probe.c" -o "$build/probe" \
    $(pkg-config --cflags --libs libpipewire-0.3 opus) -lz -lm -lpthread
  "$build/probe"
done
```

The historical probe used GCC 16.2.1 and libopus 1.6.1. In the native
single-frame branch, the [unpadded generator](archive/analysis/linuxaudio-five-code0/prepare.py)
adds its own framing checks and emits an offline fixture alongside the
trial source. Its fake-writer control and short build used the same
retained FE30 base. Receiver compatibility requires the paired physical
test described above. The clean-checkout build of these archived sources
remains queued for release verification.
