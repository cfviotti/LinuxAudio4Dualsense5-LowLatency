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
