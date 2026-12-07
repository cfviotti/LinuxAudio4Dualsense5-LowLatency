# Why the FE24 sender recovers after games change block size

The original failure outlasted the game. In one paired capture, the Edge
median rose from 35.33 to 40.43 ms when the shared PipeWire graph moved
from 512 to 256 frames. It stayed at 41.25 ms after the graph returned to
512. The wired jack was 28.34 ms before and 28.11 ms afterward. A frame
counter alone would have marked the graph as recovered.
[Original transition](HISTORY.md#3-lower-delay-and-game-callback-isolation)

## What each intervention established

| Intervention | What happened | What the run could establish |
|---|---|---|
| Give the Edge a private 512-frame driver | The Edge kept 512-frame callbacks with zero carry events while the other client requested 128, 256 or 1024 frames. One build still ended +1.27 ms slower at the Edge after the 256-frame client and +1.07 ms after the 1024-frame client. | Callback isolation removed the half-block mechanism. The analog output still needed its own recovery check. |
| Repeat the same schedule with zero clients | In the same executable, Edge medians rose +0.49, +0.66 and +0.39 ms at the corresponding exit times. Two independent 30-second baselines differed by 1.02 ms at the Edge. | Delay could shift without a frame-size request. The timing of a shift alone was insufficient to attribute it to game exit. |
| Reset clock correction on each audio activation | Both activations reported the intended initialization. The second run ended after an observed 7.36 ms late wake about 9.21 seconds into that activation. | This run showed the reset happened. It could not qualify repeatability. |
| Bound the startup correction from byte 65 | Two clean baselines from the final executable gave paired medians of 4.62 and 4.00 ms, with p90 of 6.12 ms in both. On the first mixed run, recovery passed in each exit interval, but the active 128-frame phase was 1.82 ms earlier at the Edge than baseline, outside the historical ±1.5 ms active window. | The stricter screen detected a faster active phase as a change. It did not identify an audible cut or a lasting slowdown. |
| Move the 128-frame client about 20.5 seconds later | The first low-delay trough still appeared at the earlier source age. The delayed client's active and exit checks passed. The contemporaneous no-client control started in a higher-delay state. | The trough could precede the client. The controls did not establish which controller or radio state set its initial depth. |
| Re-run the full sequence with the original entry times | The exact final sender passed its baseline and mixed-client checks. All 224 scored seconds had matched continuity with zero detected Edge-only clusters or unresolved windows. | This qualifies the observed sequence for that sender and rig. Later game and endurance runs have separate receipts. |

The final source combines callback isolation, bounded handling of late
timer wakes, correction-state initialization per audio activation, and a
startup floor for the byte-65 feedback controller. It uses the feedback
as an observed timing signal. The project did not recover the field's
firmware definition. [Feedback design and controls](FEEDBACK.md)

## Measure what the client and sender actually receive

On November 28 a diagnostic fixture ran a silent client on its own
driver while the Edge remained on a 512-frame driver. A 128-frame
request initially produced 6,023 actual 256-frame callbacks under the
Deck's 256-frame minimum. The probe stayed alive after that client and
driver closed, but the requested geometry had not occurred. For an
actual 128-frame comparison, the fixture temporarily lowered the
runtime minimum to 128 and verified its restoration afterward.

Three separate captures verified their client callback sizes and
followed the same Program probe from baseline through exit. Each phase
lasted 30 seconds with 119 matched analog pairs. The sender held 512
frames throughout, with zero carryover, write failures or detected
Edge-only cuts. Changes below are exit medians minus each run's baseline.

| Actual client frames | Verified client callbacks | Edge median change | Edge minus Deck median change |
|---:|---:|---:|---:|
| 128 | 12,169 | +1.05 ms | +1.12 ms |
| 256 | 6,039 | +1.91 ms | +2.00 ms |
| 1024 | 1,502 | +1.39 ms | +1.75 ms |

Each arm exceeded the ±1 ms recovery limit for both medians. In the
256-frame arm the narrow window around teardown moved +0.74 ms on Edge
and +0.62 ms paired. In a fresh run with the same sender, probe and
schedule but no client, the full recovery changes were +1.70 and
+1.87 ms. The paired delay curves had a descriptive correlation of
0.998 at matching recorder ages over 375 windows. This control
reproduced most of the shift without a client. A small change at
teardown and the cause of the broader movement remained open.
[Run provenance](index.json)

### A client linked directly to the FE24 sink

A separate geometry check linked each silent client directly to the
then-installed FE24 sink for about two seconds. It used the temporary
128-frame runtime minimum and left the global forced quantum at zero.
The client recorded the requested buffer size returned by PipeWire, the
cycle size and the frames it queued. All three measurements were 512 in
every verified callback. The Edge sender also reported 512 frames.

| Client's `node.latency` request | Observed client frames | Observed Edge frames | Verified client callbacks |
|---:|---:|---:|---:|
| 128 | 512 | 512 | 196 |
| 256 | 512 | 512 | 197 |
| 1024 | 512 | 512 | 195 |

The direct-link check measured callback geometry. The analog exit results
above used the independent-client fixture. Later game results cover the
tested local and Remote Play paths separately.
[Game measurements](MEASUREMENT-HISTORY.md#following-a-game-launch-and-exit) · [Run provenance](index.json)

The archived [trace validator](archive/analysis/fe24-direct-callback-witness/trace.py)
checks a complete callback CSV for compatible frame counts, monotonic
times and clean shutdown. Its historical fixture supplies generated
rows for that path, including unavailable timing, empty buffers and
invalid frame counts. Run it with Python's standard library from the
release source tree.

```sh
python3 -I -B research/archive/analysis/fe24-direct-callback-witness/test_trace.py
```

## An idle control reproduced two apparent recovery failures

On November 28, an FE24 candidate kept the existing sender logic and
Opus payload while moving from the 270-byte `0x34` report to a 334-byte
`0x35` report. The change covered the report ID, zero padding and
checksum. Two 30-second idle captures on the candidate had 119 matched
pairs each, zero detected cuts and paired p90 values of 7.12 and 7.62 ms.

During a seven-phase comparison with 128-, 256- and 1024-frame clients,
the sender held 512-frame callbacks with zero carry events or failed
writes. Each phase had 119 matched pairs and zero detected cuts. The
paired medians after the first two client exits exceeded the ±1 ms
recovery limit. A separate run on the same sender used the same timing
schedule with no clients. The measurements below show median shifts
from each run's own baseline.

| Checkpoint in schedule | Edge jack change with / without client | Paired change with / without client |
|---|---:|---:|
| After 128-frame phase | +1.77 / +1.87 ms | +2.00 / +1.75 ms |
| After 256-frame phase | +1.48 / +2.00 ms | +1.75 / +2.00 ms |
| After 1024-frame phase | +0.58 / −1.80 ms | +0.50 / −1.62 ms |

The idle run reproduced the increases at the first two checkpoints,
placing them within the observed drift during uninterrupted playback.
The final checkpoint diverged between runs. The idle capture had 118
of 119 timed pairs in the nominal 128-frame active phase. All three
recovery checkpoints retained 119 pairs. These observations left the
source of the drift unresolved. [Run provenance](index.json)

## Passing mixed-client capture

All values are median / p90 in milliseconds. Jack estimates are from the
same software release reference to the Windows ADC on the slower capture
configuration. The common recorder offset is uncalibrated, so those
absolute columns cannot be compared directly with the earlier 35.33 ms
capture. The paired column summarizes same-window differences.

| Phase | Deck jack | Edge jack | Edge minus Deck |
|---|---:|---:|---:|
| Baseline | 72.96 / 73.24 | 78.21 / 78.44 | 5.12 / 5.75 |
| 128 requested | 72.97 / 73.10 | 78.52 / 78.80 | 5.62 / 5.75 |
| After 128 | 73.06 / 73.18 | 78.65 / 78.89 | 5.62 / 5.75 |
| 256 requested | 73.07 / 73.24 | 78.65 / 79.04 | 5.62 / 5.88 |
| After 256 | 73.05 / 73.24 | 78.62 / 78.99 | 5.62 / 5.88 |
| 1024 requested | 73.14 / 73.27 | 78.68 / 78.91 | 5.50 / 5.75 |
| After 1024 | 73.05 / 73.19 | 78.64 / 79.01 | 5.62 / 5.88 |

Each row has 119 paired windows across 30 seconds. The continuity check
also covered the transitions between the rows. The Edge sent compact
report 0x34 and observed 512 frames throughout, with zero reported
carry events and write failures. The historical binary SHA-256 was
`7a2f3fa69264e6a11a713176b89a2ebd353aa2c8f2df7ffdd41b35e31b934b72`.
The public release build still needs an equivalent verification.
[Game and recorder comparisons](MEASUREMENT-HISTORY.md) · [Source and run index](index.json)
