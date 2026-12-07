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
