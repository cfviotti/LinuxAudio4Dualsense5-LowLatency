# What counts as a cut in the measurements

Early experiments tried to detect interruptions through the Deck
microphones. The later rig fed both headphone jacks to one stereo Line
In. The change mattered because a low-energy window can come from the
program, the measurement path or the Edge. The paired rig lets the
same window be checked on a second physical output.

## Known interventions

| Control | What was observed | What it measures |
|---|---|---|
| Generated stereo-to-reference comparison with an exact 80 ms delay | The early detector flagged all thirty 5 ms mutes and all thirty 10 ms mutes. It flagged 29 of thirty 5 ms repeats and all thirty 10 ms repeats. It missed every modeled 1 and 2 ms event. All five clean controls were clear in the scored interval. | Five fixed signals and six intervention timings. The simulation had no codec, analog path, RF, noise or drift. |
| Generated stereo pilot through Opus and a simulated mix | The energy detector flagged 24 of 24 assessed 5 ms whole-output mutes. It missed all 24 assessed 1 ms mutes and every assessed content-only 20 ms mute with the pilot left intact. The highest modeled noise gave unknown outcomes. | Pilot continuity under exact alignment. The detector could miss a waveform defect while the pilot remained. |
| Randomized physical cut/no-cut control | The trial scheduled 30 events using an Edge headset and Deck microphones. For the first mic, the energy detector flagged 3 of 4 assessed 5 ms cuts and 2 of 4 matched no-cut controls. Both mics had substantial background flags. Five of fifteen scheduled cuts per mic could not be assessed. | A single off-ear acoustic arrangement with unresolved local alignments. Those flags cannot supply a trustworthy physical crackle count. |

The generated counts are finite cases, with shared signals and noise
across several arms. They do not estimate a real-world miss or false
alarm rate. The acoustic check showed why a threshold calibrated on
generated signals was insufficient for headphone qualification.
[Evidence sources](index.json)

## How to read a paired capture

A matched delay estimate says the two outputs carried enough of the
known signal to align the window. The continuity score checks for
waveform interruptions, repeats or skips. The capture separates
Edge-only events from shared events and unavailable windows. Multiple
overlapping windows may describe one event. Report detections together
with coverage and unknowns, and keep listening observations separate.
The final FE24 measurements refer to the reviewed signal and scorer.
[Capture procedure and replay](CAPTURE-FORMAT.md)

## Reproduce the early synthetic controls

These archived scripts operate on generated audio in memory. Run from
the source checkout with Python 3, NumPy and, for the pilot benchmark,
`libopus.so.0`. Each command writes a synthetic JSON report to stdout.

```sh
archive=research/archive/analysis
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B \
  "$archive/loopback-audio/detector_multiseed_sweep.py"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B \
  "$archive/pilot-continuity/benchmark.py"
```

The archived scripts implement the historical exploratory detectors.
Use the [current replay guide](CAPTURE-FORMAT.md) to score release
captures. The acoustic recordings are represented by their reviewed
aggregate observations.
