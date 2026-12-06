# DualSense Edge latency research

The governing measurement compares two analog outputs captured by one
stereo ADC. The Deck headphone jack is the wired reference. The Edge
headphone jack is the test output.

| Condition | Edge minus Deck median / p90 | Continuity |
|---|---:|---|
| Final FE24, page scanning held off | 5.50 / 5.88 ms | Zero detected cuts in 480 scored seconds |
| Final FE24, ordinary page scanning | 6.25 / 7.50 ms | One detected interruption in 30 scored seconds |
| Upstream LinuxAudio adapted to recognize the Edge device ID, ordinary scan | 47.62 / 50.00 ms | Zero detected cuts in the same 30-second comparison |
| Native USB Edge audio, separate 30-second run | 43.00 / 43.12 ms | Zero detected cuts |

The wired and Edge absolute readings include the Windows capture timing
reference and an uncalibrated common offset. The difference uses the
same ADC clock. It does not measure game input, streaming network delay,
or button-to-ear delay. There was no direct aptX or PS5 comparison.

On short runs, the Edge sometimes resumed farther behind after a dip.
In seven measured cases it resumed 6.88–8.38 ms behind the wired jack.
This pattern occurred with and without the optional playback build. It
does not establish why the cut occurred. The passing endurance run and
these shorter results describe different runs.

## Reproduce the probe and inspect an example

Record Windows Line In with the Edge wired to the left capture channel
and the Deck wired to the right. Route the generated probe's left
source channel to the Deck jack and its right source channel to the
Edge jack. Verify both paths with individual channel playback before
starting the comparison. Keep the same signal, gain, capture mode and
switching policy across arms. Report the actual correlation coverage.

```sh
python3 -B research/methods/replay.py probe program.wav
python3 -B research/methods/replay.py score research/examples/short-dropout-window-excerpt.json
```

The probe command writes one synthetic 48 kHz stereo period. The
historical packed PCM SHA-256 was
`e1c1793d144a73ae6f8269b82cb0ae2d9104223bc2a76e6b193e33ad675a108a`.
Use continuous playback for the bench measurement. The waveform
matching code needs the FFTW shared library when it runs the correlation.

The [endurance example](examples/fe24-endurance-result.json) contains
the measurements reported for the full run. The [dropout example](examples/short-dropout-window-excerpt.json)
contains four seconds of detector windows from the ordinary-scan comparison.
It retains interval and signal evidence used by the scorer and replaces the
capture ID and time origin. It contains no audio. The excerpt illustrates
the detected event and cannot establish run-wide continuity by itself.

## Follow the investigation

- [History and findings](HISTORY.md) traces the experiments, unsuccessful approaches and qualification.
- [Alternate sender paths](ALTERNATE-PATHS.md) records the vDS, Neo and stock LinuxAudio comparisons and their evidence limits.
- [Full vDS lifecycle](VDS-LIFECYCLE.md) traces the virtual USB ownership, guest audio and input, Bluetooth handoff and queue timing experiments.
- [Measurement history](MEASUREMENT-HISTORY.md) explains the tapping experiment, game transition results, and the effect of recorder timing.
- [Capture rig calibration](RIG-CALIBRATION.md) records the channel map, charger controls, and how the inline device affects comparisons.
- [Optional audio experiments](OPTIONAL-AUDIO.md) records headset timing, bass packet readback, speaker controls and microphone limitations.
- [Detector controls](DETECTOR-CONTROLS.md) explains why the early acoustic flags could not measure crackles and preserves the original synthetic benchmarks.
- [Failed candidates](FAILED-CANDIDATES.md) explains negative relative readings, repeated cuts and the controls that separated startup drift from game transitions.
- [Controller feedback and clock replay](FEEDBACK.md) traces the byte-65 observation, the physical rate response, and the controls that led to the final FE24 sender.
- [Frame recovery](FRAME-RECOVERY.md) shows how the startup controls and the seven-phase capture separated a frame-size bug from variation between starts.
- [Transport diagnostics](TRANSPORT-DIAGNOSTICS.md) records the Windows transfer control, Bluetooth receive timing, HCI metadata and a reproducible read-only UART observer.
- [Short frames and rapid screening](SHORT-FRAMES.md) follows the 5 ms Opus attempts, pitch control and hundreds of quick comparison arms.
- [Run index](index.json) connects the reviewed milestones to their original Git revisions and evidence types.
- [Historical picker catalog](PROFILE-CATALOG.md) maps each saved profile to its executable hash, launch settings and available source.
- [Physical rig](RIG.md) shows the wiring and timing points. [Recorder guide](RECORDER.md) covers setup.
- [Capture formats and replay](CAPTURE-FORMAT.md) covers exported windows, saved WAV analysis and calibration of the two inputs.
- [Radio policy and permissions](SYSTEM-POLICY.md) explains the held-scan experiment and the standard install.
- [Prior art](PRIOR-ART.md) records community sources and what their measurements cover.
- [Firmware investigation](FIRMWARE-BOUNDARIES.md) records what the update-package, Windows updater and PS5 source reviews established.

The archive covers the reviewed milestones above. The wider experiment
inventory still needs per-item provenance and release review.
