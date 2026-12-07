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

## Known mutes through the acoustic path

An earlier November 9 trial zeroed three stereo PCM segments before the
Opus encoder and left the monitor reference intact. A separate 128-sample
fingerprint preceded each segment. All three fingerprints matched the
reference at 1.000 normalized correlation. The microphone analysis
counted flags that overlapped the scheduled intervention within 3 ms.

| Injected mute | Short similarity flag | Short energy flag |
|---|---|---|
| 1 ms | One microphone | Neither |
| 5 ms | Both microphones | Neither |
| 20 ms | Both microphones | One microphone |

This was a vDS playback component trial with a headset and the Deck
microphones. Each width occurred once. Earlier unchanged captures had
many similarity flags, so the observed overlaps can include coincidences.
The mute entered before encoding, and the acoustics can change its
duration and shape. The trial supplies no physical detection rate or
verified Bluetooth cut count. A separate fake device received 1,500
reports with valid checksums and showed reduced decoded energy near the
20 ms intervention. [Historical source pins](index.json)

The archive contains the original [component source](archive/analysis/vds-physical-cut-calibration/writer.cpp).
The protocol implementation and headers in the [vDS snapshot](VDS-LIFECYCLE.md)
match the two source hashes checked in the original build. To build and
run the component's generated-only check on Linux, use a C++20 compiler
and the Opus development headers from the checkout root.

```sh
lab=research/archive/analysis
protocol="$lab/vds-daemon-snapshot"
mkdir -p dist/research
c++ -std=c++20 -O2 -I "$protocol/src" -I "$protocol/include" \
  "$lab/vds-physical-cut-calibration/writer.cpp" "$protocol/src/vds_protocol.cc" \
  -o dist/research/vds-cut-writer -lopus -pthread
dist/research/vds-cut-writer --self-test
```

This entry point checks report structure and input validation using
generated data. The historical microphone run also needed its live rig
and capture wrapper.

## How to read a paired capture

A matched delay estimate says the two outputs carried enough of the
known signal to align the window. The continuity score checks for
waveform interruptions, repeats or skips. The capture separates
Edge-only events from shared events and unavailable windows. Multiple
overlapping windows may describe one event. Report detections together
with coverage and unknowns, and keep listening observations separate.
The final FE24 measurements refer to the reviewed signal and scorer.
[Capture procedure and replay](CAPTURE-FORMAT.md)

## Moving the probe feeder out of the matcher process

A November 26 experiment checked whether the Python waveform matcher
could be delaying probe delivery. A clean FE60 run at 256 frames
checked the wiring and probe. Three FE28 runs then used the same
temporary sender with 512-frame callbacks, low-delay Opus and a 400 µs
send-phase margin. The middle run fed the same probe to the same
player from a separate process with its own Python interpreter lock.
Each arm scored 15 seconds with 117–119 of 119 timing windows matched.

| Arm | Edge minus Deck median / p90 | Edge quiet gap | Edge-only / shared source / unresolved candidate windows |
|---|---:|---:|---:|
| FE60 reference | 47.25 / 47.88 ms | None flagged | 0 / 0 / 0 |
| FE28, threaded feeder | 9.88 / 10.75 ms | 45 ms | 11 / 0 / 7 |
| FE28, separate feeder process | 9.88 / 10.50 ms | 43 ms | 8 / 0 / 3 |
| FE28, threaded feeder again | 9.62 / 9.62 ms | 47 ms | 12 / 0 / 2 |

An Edge-only label required matching, intact Deck waveform at the
corresponding source interval. The wired branch had zero gap flags
across 119 checked windows in each arm. The Edge gap persisted with
the separate feeder, which weakened the case for a shared probe stall
caused by the matcher's Python work. The sender restarted in each FE28
arm, and the candidate counts describe overlapping windows within each
start. The result narrowed the investigation to Edge-specific paths,
where routing, encoding, transport, playback and capture remained possible
contributors. [Run provenance](index.json)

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

## A short energy dip can be a timing shift

An offline review of three FE32 paired Line In recordings found that the
original 5 ms energy screen flagged nothing in two recordings and 62
overlapping slices across 15 intervals in the other. The review matched
each flagged source slice within 25 ms of its expected arrival.
It recovered **34 slices at a different lag**, found **7 still low near
their bounded expected arrival**, and left **21 uncertain**. The same
source played backward matched none of the 62 flagged slices. The Deck
branch matched the source in all 120 checked 100 ms windows, and both
host monitors matched the full active source in the flagged recording.

Nearby source matches bounded the expected arrival for the low slices.
Allowing 2 ms beyond that bracket still left two roughly 10 ms low-energy
cores. This is evidence about the recorded Edge-side signal, not proof
that those source pieces disappeared. An independent search within
100 ms of the expected arrival recovered none of the low or uncertain
slices at the same correlation threshold. Farther shifts, changed
waveforms and faults confined to one capture branch remained possible.
Finding a slice at another lag does not make the shift benign. None
of these checks identifies which component caused the changes.
[Run provenance](index.json)

### Reproduce the generated timing controls

The [historical analyzer](archive/analysis/windows-wasapi-paired-b/piecewise_short_loss.py)
ships with two sets of generated controls. One checks a clean signal,
an inserted 12 ms mute, and a relocated slice. The other moves an
exact 12 ms source segment 35 ms later. The narrow search misses it,
while the wider source match recovers it and rejects the reversed
slice. A separate control shows why widening an energy-only window can
find unrelated audio without finding the missing source.

Use Python 3 and NumPy from a source checkout. The commands stage the
historical 44.1 kHz diagnostic under its original import name without
replacing the [earlier 48 kHz variant](archive/analysis/windows-b-fanout/b_diagnostics.py).
Both test scripts generate their own samples in memory.

```sh
archive="$PWD/research/archive/analysis"
mkdir -p dist/research
work=$(mktemp -d "$PWD/dist/research/wasapi-piecewise.XXXXXX")
mkdir "$work/windows-wasapi-paired-b" "$work/windows-b-fanout" "$work/loopback-audio"
cp "$archive"/windows-wasapi-paired-b/*.py "$work/windows-wasapi-paired-b/"
cp "$archive/windows-b-fanout/b_diagnostics_native.py" "$work/windows-b-fanout/b_diagnostics.py"
cp "$archive/loopback-audio/loopback_audio.py" "$work/loopback-audio/"
python3 -I -B -m unittest discover -s "$work/windows-wasapi-paired-b" -p 'test_piecewise_*.py'
```

The checks reproduce the method's behavior on known inputs. They do not
replay the physical results, which require the original private source,
paired Line In recording and host-monitor WAVs. No audio device or
Windows connection is needed for the generated controls.
