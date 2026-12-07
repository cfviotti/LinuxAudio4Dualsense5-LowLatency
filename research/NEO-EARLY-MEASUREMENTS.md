# Early Neo measurements and held-start checks

## Physical acoustic reference

On November 9, 2026, the first single-case Neo reference played a known
stereo noise signal through a Bluetooth Edge headset placed over the
Steam Deck microphones. It used FE48, a requested 30 ms Neo host buffer
and a requested headphone volume of 140 on Neo's 0–255 scale. The
ratio between that setting and acoustic loudness was uncalibrated.
The recorder captured 25 seconds at 48 kHz. The retained result is
an aggregate from an in-memory analysis.

| Monitor-to-microphone measurement | Pair 1 | Pair 2 |
|---|---:|---:|
| Median offset | 107.510 ms | 107.521 ms |
| Median absolute correlation | 0.5228 | 0.4717 |
| Eligible correlation coverage | 100% | 100% |
| Low-similarity duration, 20 ms scan | 0.58 s | 0.91 s |
| Low-similarity duration, exploratory short scan | 6.00 s | 5.48 s |

Both scans flagged zero low-energy windows. The low-similarity flags
could reflect acoustic coupling, crossfeed, alignment or the detector
itself. The offsets include the host graph, analog output, acoustic path
and Deck recorder. The single trial gives an acoustic setup reference
with unknown ambient contamination and unverified exclusive HID
ownership. The later [paired electrical recordings](ALTERNATE-PATHS.md)
use a different timing reference and can compare the two jacks on one ADC.
[Detector controls](DETECTOR-CONTROLS.md)

## Synthetic route and feed checks

A separate prepared Neo runner withheld the signal in the player pipe
until a sampled graph showed the expected player, two stereo links to
the selected sink and the recorder's two expected monitor links. Player
and recorder nodes were checked against their processes' client PIDs.
In the fabricated graph controls, an additional player output, an extra
sink input or a monitor link to a different destination invalidated the
route. The capture and playback bindings were changes to the prepared
runner. The physical reference above used the earlier runner.

The feeder streamed blocks of at most 4,096 WAV frames and marked
cancellation and short writes as unknown. Its evidence describes what
the sampled graph showed before writing to the pipe. Graph changes can
occur between the snapshot and playback. A completed pipe write leaves
callback timing and actual controller output to separate observation.

The final prepared caller was also exercised on a private PipeWire
graph with fake HID and an unrelated synthetic microphone signal. It
recorded 2,927 CRC-checked fake reports and the analyzer returned
inconclusive. That establishes how the selected synthetic control was
classified. It leaves acoustic quality and teardown outside those
test schedules open.

## Replay the portable controls

The preserved [graph guard](archive/analysis/neo-single-fe48-physical/single_graph.py)
and [held feeder](archive/analysis/neo-single-fe48-physical/held_feed.py)
use the standard library. From this repository, these fixtures exercise
fabricated graph objects and generated WAV data through a fake pipe.
They import the archived snapshot parser without invoking its live
`pw-dump` entry point.

```sh
python3 -I -B research/archive/analysis/neo-single-fe48-physical/test_single_graph.py
python3 -I -B research/archive/analysis/neo-single-fe48-physical/test_held_feed.py
```

The source files retain their original Git contents and relative
layout. The full prepared caller required a separate pinned Neo binary,
generated runtime and private PipeWire environment. The portable fixture
covers the graph and feeder decisions in isolation. [Run index](index.json)
