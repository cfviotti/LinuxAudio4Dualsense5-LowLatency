# What dropping old audio blocks changes

An early LinuxAudio experiment asked whether discarding old blocks
could keep a short host stall from leaving the sender behind. On
November 9, 2026, the team ran the sender worker with generated stereo
tones, a private PipeWire graph and a fake HID peer. These checks did
not use a radio, a physical controller or the headset jack.

## Queue age and a stalled write

The worker used an eight-slot queue of 512-frame blocks. The test
timestamped a complete block when it entered the queue and measured
its age when the worker admitted it, before encoding. The experimental
policy dropped blocks older than 14 ms. The test injected a 45 ms
hold in a write already in progress.

| Stalled case | Maximum admitted queue age | Source blocks dropped | Gap at fake peer |
|---|---:|---:|---:|
| Original run, baseline | 35.199 ms | 0 | 55.813 ms |
| Original run, 14 ms cutoff | 3.492 ms | 3 | 55.806 ms |
| Independent rerun, baseline | 34.731 ms | 0 | 55.867 ms |
| Independent rerun, 14 ms cutoff | 13.883 ms | 2 | 56.014 ms |

Neither normal case in the independent rerun dropped a block. All
four cases in that rerun used the same implementation and local
container. The cutoff reduced the backlog admitted after the stall
and discarded about 21 to 32 ms of source audio in the two recorded
cutoff runs. It could not shorten a write that had already stalled.
The admitted-age measurement excludes block assembly, encoding,
the write itself and everything after it.

The fake peer decoded the reports and checked channel tones,
selected CRCs, sequence counters and source IDs. Those checks caught
source drops in the fixture. They do not establish continuity at a
physical jack. The graphs ran sequentially and the timing instrumentation
itself can change scheduling.

## Why two tones missed some constructed gaps

A separate generated control applies the same finite-window phase
calculation to 440 and 660 Hz tones without running Opus. At 660 Hz,
25 omitted blocks span a whole number of cycles, so the residual on
that channel matches the clean control. After 75 omitted blocks,
both channels match it. The omissions are illustrative controls,
beyond what the queue dropped in the worker runs.

| Omitted source blocks | Maximum left / right phase residual |
|---:|---:|
| 0 | 0.059615 / 0.002804 rad |
| 1 | 1.917243 / 0.246505 rad |
| 25 | 2.085177 / 0.002804 rad |
| 75 | 0.059615 / 0.002804 rad |

An apparently clean phase residual on periodic test tones can hide
a gap. The paired electrical method elsewhere in the archive uses
a nonperiodic probe and checks coverage as well as timing.
[Capture method](CAPTURE-FORMAT.md)

## Smoothing the first sample after a drop

A follow-up put a 96-sample stereo blend in the worker just before
Opus encoding. It blended from the previous locally accepted
block's final sample to the new audio after a stale block was
discarded. The blend covers 2 ms at 48 kHz. It removes the tested
encoder-input endpoint step, but it cannot replace missing source
time. The isolated helper also suppresses a one-sample attack at
the boundary. In the private worker comparisons, the fake-peer gap
still lasted about 55.8 to 56.1 ms. The decoded-tone phase measurements
did not establish an improvement.

## Reproduce the standalone controls

Run these commands from the repository root or extracted package.
The Python control uses the standard library. The C control builds a
small local executable using the archived helper.

```sh
python3 -B research/archive/analysis/linuxaudio-freshness-independent-review/phase_alias.py
sources=research/archive/analysis/linuxaudio-splice-candidate
cc -std=c11 -Wall -Wextra -Werror "$sources/test_splice.c" -o splice-boundary-check
./splice-boundary-check
```

The archived sources are exact copies. The run index also pins the
legacy worker generators and private experiment notes. Repeating the
full worker comparison requires the original generator chain and
private graph configuration. Its container was mutable. The
standalone checks cover the phase calculation and splice boundaries.
Neither the 14 ms cutoff nor this splice is part of the released
FE24 profile. [Indexed provenance](index.json)
