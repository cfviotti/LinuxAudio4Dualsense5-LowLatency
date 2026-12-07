# Receiver telemetry around audio gaps

The November 26, 2026 assay found that an Edge input byte dropped around
source positions associated with jack gaps. It did not establish an early
warning. Extending the probe to look for more events exposed a separate
limit in the historical capture interface.

## Compare byte 65 around mapped gaps

The passive observer read zero-based byte 65 from CRC-valid 78-byte
`0x31` subtype-1 Bluetooth input reports. The paired analog capture used
the Edge jack and a wired Deck reference. The reducer matched each analog
gap midpoint to its source position. It added that frame’s nominal offset
within the block to the start time of the corresponding successful write.
The writes and passive reads shared the Deck monotonic clock. Radio receipt
and analog playout had no independent timestamps on that clock.

On FE28 with 512-frame blocks, 19 Edge quiet gaps mapped to writes and the
wired reference stayed clean. The observer accepted 13,904 input reports.
Median byte change from 80–20 ms before to 20–80 ms after the mapped write
positions was −7 units. The same measure was +0.5 units at 19 spaced
clean-source controls. The pre-window medians were 26 and 26.5 respectively.
A separate gap-free FE60 start with 256-frame blocks yielded 14,676 valid reports.
Its byte values reached zero and ranged up to 66, with a median of 53.
The different FE and block settings limit the comparison. The byte’s
firmware meaning remains unknown.

The preregistered early-warning screen used the mapped write position of
the first affected source frame. It compared byte medians in windows
120–80 ms and 80–40 ms before that position, with at least four fresh
readings per window. It paired each event with a clean position at the
same 160 ms source phase in the same stream. At least six fresh pairs
were required. At least 75% of pairs had to show a drop of five or more
units and a drop at least five units stronger than the control.

Three short FE35 starts with a 45 ms re-prime quiet interval had no
detected gap to score. The first 32-second probe on that recipe retained
only 21.625 seconds of paired analog coverage before the analysis
deadline. Its one 58 ms Edge gap yielded one eligible pair. The byte
rose by 1.5 units before the mapped write and by 22 units at the control.
The FE28 receipt retained aggregate values only, so the strictly pre-write
screen could not be recomputed for those 19 events. The later FE24
experiments studied slower changes in paired jack delay. [FE24 feedback](FEEDBACK.md)

## Recover the full probe span

The longer probe used a finite 32-second PRBS21 source at 48 kHz.
PRBS20 would have repeated its sequence after about 21.85 seconds,
making the source position ambiguous. A native matcher addressed the
analysis deadline. The historical picker still returned only the last
240 windows from the analyzer’s 480-window history. With a 125 ms hop
and 250 ms windows, the returned span was exactly 30.125 seconds.
Adding four seconds of silent pre-roll left the span at 30.125 seconds
even though all 3,000 source-labeled writes validated in that run.

Allowing up to 320 windows for PRBS in an isolated picker copy cleared
the coverage gate on two fresh starts with the same FE35 compact `0x35`
recipe, a 45 ms re-prime quiet interval and a 400 µs phase margin. Both
returned 33.000 seconds of ADC history and at least 31 seconds of source
coverage on each analog branch. Each matched 252 of 263 timing windows,
validated 3,000 source-labeled writes and had zero detected gaps. Edge
minus Deck p90 was 19.62 ms on the first start and 21.88 ms on the second.
The picker change recovered coverage. The sub-20 ms result failed to
repeat, and neither start supplied an event for the early-warning screen.
[Other transport diagnostics](TRANSPORT-DIAGNOSTICS.md)

## Run the synthetic write-trace diagnostic

The archived classifier reports the first recognizable fault after a
scalar write trace fails validation. Its result always stays
`unverified`. For a trace that looks complete under its limited checks,
the stage is `validator_disagreement`. The synthetic fixture covers that
case, a skipped source step, an oversized write, and a truncated
trace footer. It uses generated rows in memory and needs Python 3.9 or
later with the standard library. Run it from the repository root.

```sh
python3 -I -B research/archive/analysis/edge-buffer-byte-assay/test_diagnose_writes.py
```

Both files are exact copies from `analysis/edge-buffer-byte-assay/` at
private research commit `f05e8a72800b34316c2aa464a399629ad456bdc8`.
Keep them in the same directory so the fixture can load the classifier.
The original physical experiment also used a device observer, a temporary
sender and picker, and the paired analog rig. Those inputs are outside
the synthetic fixture. [Classifier](archive/analysis/edge-buffer-byte-assay/diagnose_writes.py) · [Fixture](archive/analysis/edge-buffer-byte-assay/test_diagnose_writes.py) · [Evidence index](index.json)
