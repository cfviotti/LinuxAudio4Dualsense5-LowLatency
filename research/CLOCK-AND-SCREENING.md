# Clock experiments and early rejection

On November 28, a test sender drove a private PipeWire graph from its own
timer. This let us change the pace of the existing 512-frame FE24 audio
path and examine two questions. Could a small rate change steer the delay
swing? Would the Edge return to the same latency after clients asked for
different callback sizes?

## Changing the probe clock also moved the reference

The synthetic PipeWire and fake-HID fixture measured −160.03 parts per
million (ppm) against the Deck's monotonic clock. In a separate physical
run, the source and both analog outputs followed the same pull driver.
All 335 paired windows matched in the 84-second scoring interval with
zero detected cuts. The Edge measured 2.50 ms median and 4.12 ms p90 over
the Deck. The slow swing in that difference still spanned 4.26 ms.

| Physical check | Observation | What it established |
|---|---|---|
| Six clock segments on the same stream | All five rate changes moved the paired slope in the expected direction. Its mean change was 0.275 ms/s, compared with 0.114 ms/s maximum for shifts applied to unchanged-rate recordings. | Both jacks moved. The Edge slope rose by 0.209 ms/s and the wired slope fell by 0.065 ms/s. |
| Separate rate witness with controller input | The mean paired slope response was 0.269 ms/s. The wired reference accounted for about 38% of that response. | The byte-65 model trained on the same sender start missed the 1 ms target. Held-out p90 errors were 2.261 ms for Edge and 2.198 ms for Edge minus Deck. |
| Independent driver experiment using stock loopback | The branch drivers stayed separate and all five timer changes fired. The Edge PCM supply matched zero of six intended rates within 10 ppm. There were seven discontinuities in the exact source labels and three detected Edge interruption clusters. | The run missed the requested PCM rates and failed the exact block-sequence check. The analog result cannot establish a receiver response to those intended rates. |

## Staying at 512 frames still left a measurable recovery shift

In the −160 ppm mixed-client run, actual 128, 256 and 1024-frame
clients opened and closed while the sender kept processing 512-frame
callbacks with zero reported carryover or write failures. The wired
median moved by at most 0.09 ms. After client exit the median Edge
delay relative to wired was 1.88, 1.75 and 1.38 ms higher than the
baseline, respectively. Each exceeded the 1.00 ms recovery limit.
The active 1024 phase also missed one absolute timing match. Together
these results kept callback sizing, analog recovery and capture
coverage as separate checks.

## Fixed and adjacent rate controls

At about −64 ppm, a separate 84-second fixed-rate recording matched all
335 pairs with zero detected cuts. Its paired median/p90 was 5.12/6.38 ms
and its slow span was 2.24 ms. The −160 ppm clean run had a 4.26 ms span.
The two runs began on different sender starts. The fixed-rate follow-up
at −64 ppm repeated two clean 30-second baselines. Its mixed-client run
met the recovery limit after the 128-frame client, then ended after the
256-frame client closed and the sender stopped. There is no scored
256-frame recovery or 1024-frame observation for that run.

A separate, uninterrupted run compared two adjacent rates. One sender,
Bluetooth connection, Program probe and ADC spanned both pivots.
Each scored arm had 247 matched pairs. The full 208-second interval had
831 matched pairs and zero detected cuts or unresolved events.

| Arm | Observed ppm | Deck median / p90 | Edge median / p90 | Edge minus Deck median / p90 | Central 90% delay span |
|---|---:|---:|---:|---:|---:|
| Opening −64 | −63.692 | 73.23 / 73.43 ms | 76.66 / 78.73 ms | 3.38 / 5.62 ms | 4.052 ms |
| Treatment −48 | −47.989 | 73.21 / 73.46 ms | 77.29 / 78.86 ms | 4.00 / 5.62 ms | 2.740 ms |
| Return −64 | −63.922 | 73.31 / 73.51 ms | 77.49 / 78.94 ms | 4.38 / 5.88 ms | 3.000 ms |

The −48 ppm arm had a narrower span than both controls. The two −64 ppm
arms differed by 1.052 ms themselves, four times the treatment-to-return
difference of 0.260 ms. The slow cycle persisted in all three arms.
This single rate bracket gives limited evidence for a fixed-rate advantage.
Jack values share the uncalibrated recorder offset. [Run index](index.json)

## Rescoring the slow delay swing

Earlier 500 ms probe windows showed a slow delay swing. An offline
reanalysis used 96 ms windows and two captured templates, each matched
independently. Two grids placed 48 ms apart each accepted 2,333 paired
windows in both the mixed-client recording and its no-client control.
The one-second native curve correlated at 0.9988–0.9990 with the original
curve. Neither grid flagged a persistent step of at least 1 ms.

The descriptive fits gave periods of around 62.5 and 63.5 seconds and
amplitudes of around 1.37 and 1.38 ms in the mixed and no-client runs,
respectively. The fitted amplitude is measured from the center of the
wave. A window-placement error in the original scorer became less
plausible, and the no-client run showed that a game exit was unnecessary
for the swing. Both methods use the same recorded samples. They leave
the responsible clock or playback mechanism unresolved. Another offline
control used four-second slopes of input-report byte 65 to predict the
next start's measured drift. Its held-out p90 error was 206.03 ppm
versus 196.19 ppm for a zero-drift prediction. That specific predictor
gave no useful lead for steering the clock. [Run index](index.json)

### Inspect the native matcher

The [exact C matcher](archive/analysis/fe24-native-phase/match.c) takes one
raw 49,152-frame stereo signed 16-bit reference period at 48 kHz and a
raw 48 kHz stereo float32 ADC capture. The source is Deck then Edge.
The capture is Edge then Deck. On little-endian Linux, build and feed
ordered rows of `adc_start_frame deck_source_phase edge_source_phase`
with all values in 48 kHz frames. Use the original coarse probe match to
supply each branch's phase. The output gives each peak and its validity.

```sh
cc -O3 -Wall -Wextra research/archive/analysis/fe24-native-phase/match.c -lm -o native-phase-match
./native-phase-match program.s16le adc.f32le < anchors.txt > peaks.csv
```

For the historical reanalysis, the indexed Python driver prepared two
templates from the sealed ADC, rejected disagreements beyond 12 samples
and removed the templates' constant relative offset. The exact historical
ADC, anchors and executable remain private. A local build of the matcher
can inspect new recordings that use the same waveform and input format.

## Byte 34 and one anomalous Edge window

The FE24 prototype tested compact header byte 8 at 34 while retaining
the −64 ppm timer and 512-frame callbacks. The first mixed run missed
the absolute recovery limit after the 128-frame client by 0.21 ms.
One 1024-frame phase window also lacked a valid integrity result.
The independent waveform review found a 48 ms Edge block at 190.632 s
with 8.219 times the reference RMS. It still contained the original
Program component, and the wired channel remained correlated at 0.997.
The clock-aligned sender trace placed the tolerated late timer wake about
21 seconds later. The source of the extra energy is open.

The same-build replication found no burst. All three exit checks passed,
while two active-phase limits still failed. With no client, the same
build reproduced an Edge increase of 1.04 ms at the scheduled post-128
position and 1.91 ms at the scheduled active-256 position. The first run,
repeat and no-client control had different stream starts. The comparison
separates the isolated burst from the slow timing drift and leaves any
smaller effect tied specifically to an exit unresolved. [Run index](index.json)

## Stop when a complete phase can no longer pass

The chronological recovery test scored 119 valid windows per phase.
When 60 finalized readings already exceed the same side of the allowed
range, the full phase median will also exceed that limit. Each reading
must lie inside the phase under every remaining clock bound. This rejects
a proven failure while keeping the full duration for candidates that can
still pass.

Seven sealed replays found the first provable failure 57.5–80.5 seconds
from the start of baseline scoring. Those are ADC times. Two live runs
stopped at 63.75 and 87.63 seconds of capture. The first had an active
Edge median shift of at least +1.52 ms against a 1.50 ms limit. The second
had a recovery shift of at least +1.63 ms against a 1.00 ms limit.

A simpler rule that judged each phase by its first five seconds missed
9 of 20 failing checks and flagged 7 checks that eventually passed.
Short trials still help identify immediate interruptions or wrong
callback sizes. They leave slow latency changes unresolved.

The original [proof and replay checker](archive/analysis/fe24-frozen-ruler/early_reject.py)
and [generated fixture](archive/analysis/fe24-frozen-ruler/test_early_reject.py)
use Python 3.11 or later. The fixture creates its own timing and capture
rows. Replay of the physical proof needs the original clock echoes,
ADC timestamps, transition records, finalized windows, and the source
and audio files sealed by the original recorder. Those inputs remain
private. [Run IDs and source pins](index.json)

```sh
python3 -I -B research/archive/analysis/fe24-frozen-ruler/test_early_reject.py
```
