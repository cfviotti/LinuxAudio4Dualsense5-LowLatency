# What the rapid sweep missed before scoring

The November 27, 2026 Quick Scan scored matched Program windows from
the Edge and wired Deck jacks on one ADC. Audio could already be playing
before the first window qualified for scoring. The startup audit examined
that earlier interval and kept its findings alongside the regular p90.
[Rapid screening](SHORT-FRAMES.md#how-the-quick-screen-filtered-candidates)

## One startup gap, two identical short p90s

In a five-second-tier FE21 capture, both branches matched the source by
690 ms on the ADC clock. The startup audit found an Edge-only gap from
730 to 780 ms, with the wired branch still matched. The first regular
scored window began at 998 ms and the regular score showed no interruption.
The 50 ms lower bound describes a gap in the ADC recording. The mapping
does not identify its cause or put the Deck launch on the ADC clock.

Three later runs held compact FE28, byte 8 at 34, the 400 µs send margin
and ordinary Classic page scan. Both short results had zero events in the
regular scored windows and passed the gross pitch check on both jacks.

| Run | Contiguous scored audio | Edge-minus-Deck p90 | Outcome |
| --- | ---: | ---: | --- |
| First 30-second-tier start | 31.50 s | 10.12 ms | A confirmed startup Edge gap of at least 60 ms disqualified the run. |
| Fresh 30-second-tier start | 31.00 s | 10.12 ms | No confirmed post-lock startup gap. Passed the short screen. |
| Three-minute follow-up | 178.50 s | 11.00 ms | No detected or unresolved scored events. Reached the strict latency limit and missed the below-11-ms target. |

The three-minute run also passed the post-lock startup audit. Its host
telemetry recorded 16,758 reports without write failures, queue overflows,
late-gap or unadmitted-frame counts. These are host-side observations.
The physical continuity result comes from the paired jack recording.

## Separate recent results from repeat evidence

The historical Quick Scan displayed the newest 50 sanitized results,
including scored, inconclusive and startup-fault arms. It kept repeated
clean evidence separately. The catalog screen required two eligible clean
starts with at least 28 scored seconds each, p90 strictly below 11 ms and
verified startup coverage. A confirmed startup fault counted against the
exact recipe even when it was too short to earn clean credit. The history
did not select a playback profile. [Other candidate failures](FAILED-CANDIDATES.md)

## Reproduce the startup audit on generated audio

The [audit](archive/analysis/experimental-fe-capture/startup-audit/audit.py)
uses the first waveform-scored window to project each branch’s source
phase backward on the shared ADC clock. It calibrates gain and polarity
from that window. Before scoring, it requires prior matches on both branches
and a recent paired match. At least two consecutive 10 ms bins must show
the Edge at least 20 dB below the expected signal while the wired branch
matches. The Edge must recover before regular scoring. The duration is
a lower bound over complete bins. Shared silence, missing source lock and
unverified recovery can leave startup coverage inconclusive. Silence before
the first verified lock cannot establish whether any first content was lost.

The [fixture](archive/analysis/experimental-fe-capture/startup-audit/audit_test.py)
uses Python 3.9 or later and generates its own paired WAV and timing rows.
It checks a 50 ms early Edge gap, shared silence, a missing Edge onset and
a clean post-lock interval. The exact historical fixture uses a temporary
directory under `~/.cache/edge-research/work-tmp` and removes its generated
files when each case finishes.

```sh
python3 -I -B research/archive/analysis/experimental-fe-capture/startup-audit/audit_test.py
```

The public archive contains the source, generated fixture and reviewed
aggregates. Physical replay requires the original 8 kHz stereo Program WAV,
branch references, run metadata and scored-window export. The originals,
private receipt locations, device identifiers and raw logs stay private.
The current recorder’s saved sweep summaries use their own schema.
[Capture format](CAPTURE-FORMAT.md) · [Git provenance](index.json)
