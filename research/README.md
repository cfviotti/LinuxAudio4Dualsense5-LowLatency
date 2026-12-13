# DualSense Edge latency research

The governing measurement compares two analog outputs captured by one
stereo ADC. The Deck headphone jack is the wired reference. The Edge
headphone jack is the test output.

| Condition | Edge minus Deck median / p90 | Continuity |
|---|---:|---|
| Final FE24, page scanning held off | 5.50 / 5.88 ms | Zero detected cuts in 480 scored seconds |
| Final FE24, ordinary page scanning | 6.25 / 7.50 ms | One detected interruption in 30 scored seconds |
| [Packaged FE24 candidate, ordinary scan](examples/fe24-ordinary-scan-package-result.json) | 5.00 / 6.38 ms | Seven suspected Edge-only interruption clusters in 480 scored seconds |
| [Package 814c4cb, ordinary scan](examples/fe24-package-scan-and-game-result.json) | 4.62 / 5.62 ms | Four suspected Edge-only interruptions in 480 scored seconds |
| [Package 814c4cb, optional scan hold](HISTORY.md#normal-scan-and-the-optional-hold-on-the-same-package) | 4.50 / 4.88 ms | Zero detected cuts and unresolved windows in 480 scored seconds |
| Upstream LinuxAudio adapted to recognize the Edge device ID, ordinary scan | 47.62 / 50.00 ms | Zero detected cuts in the same 30-second comparison |
| [Native USB Edge audio, separate 30-second run](MEASUREMENT-HISTORY.md#native-usb-and-bluetooth-through-the-same-recorder) | 43.00 / 43.12 ms | Zero detected cuts |

The [Gaming Mode Remote Play test](HISTORY.md#windows-remote-play-in-gaming-mode)
compared FE24 before, during and after one live Windows stream with
the optional scan hold. It includes the paired delay and both individual
jack estimates.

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
Use continuous playback for the bench measurement. Offline WAV matching
uses FFTW for correlation and libsamplerate to convert the native
recording to the analysis rate. [Replay dependencies](CAPTURE-FORMAT.md)

The [historical endurance example](examples/fe24-endurance-result.json)
contains the full held-scan result. The [packaged ordinary-scan example](examples/fe24-ordinary-scan-package-result.json)
contains the public verifier summary for a separate run that failed
continuity. The [dropout example](examples/short-dropout-window-excerpt.json)
contains four seconds of detector windows from the ordinary-scan comparison.
It retains interval and signal evidence used by the scorer and replaces the
capture ID and time origin. It contains no audio. The excerpt illustrates
the detected event and cannot establish run-wide continuity by itself.

## Browse the research

### Playback and qualification

- Development milestones, input-block changes and the final qualification. [History and findings](HISTORY.md) · [Frame recovery](FRAME-RECOVERY.md)
- From tapping to paired electrical timing, including the local and streamed game runs. [Measurement history](MEASUREMENT-HISTORY.md)
- Early settings that measured faster but still had cuts, along with speaker, bass and microphone checks. [Failed candidates](FAILED-CANDIDATES.md) · [Optional audio experiments](OPTIONAL-AUDIO.md)

### Rig and replay

- Wiring and capture setup. [Physical rig](RIG.md) · [Recorder guide](RECORDER.md)
- Why early microphone readings gave way to two-channel electrical capture, plus synthetic controls for room noise. [Probe comparisons](PROBE-COMPARISONS.md)
- Charger noise and controller shutdown during unattended runs. [Capture rig calibration](RIG-CALIBRATION.md) · [Controller idle shutdown](RIG.md#controller-idle-shutdown-during-a-recording)
- Replay from saved windows or WAVs and check what the detectors can distinguish. [Capture formats and replay](CAPTURE-FORMAT.md) · [Detector controls](DETECTOR-CONTROLS.md) · [Archived fixtures](archive/README.md)

### Sender and controller experiments

- Neo, stock LinuxAudio and vDS comparisons, including virtual USB and Bluetooth ownership. [Alternate sender paths](ALTERNATE-PATHS.md) · [Full vDS lifecycle](VDS-LIFECYCLE.md)
- Early Neo headset-to-microphone measurements and generated route-guard controls. [Early Neo measurements](NEO-EARLY-MEASUREMENTS.md)
- Neo's user-service startup, its watchdog stops and the proposed retained-descriptor check. [Integrated Neo](INTEGRATED-NEO.md)
- Early LinuxAudio controls for shutdown races, child ownership and unknown graph state. [Service recovery](SERVICE-RECOVERY.md)
- LinuxAudio queue-age experiments, what stale-block drops cost, and why a two-tone phase test can miss a gap. [Queue and continuity controls](QUEUE-AND-CONTINUITY.md)
- Forward and reverse Neo FE48 and FE255 measurements, including the coexistence check that rejected one arm. [Neo FE comparisons](NEO-FE-COMPARISONS.md)
- Controller feedback, rate changes, Bluetooth and recorder timing, and the scan-policy tests. [Controller feedback and clock replay](FEEDBACK.md) · [Transport diagnostics](TRANSPORT-DIAGNOSTICS.md) · [Radio policy and permissions](SYSTEM-POLICY.md)
- How host HCI metadata was reduced and why it could not establish wireless delivery timing. [HCI observations and synthetic replay](HCI-METADATA-REPLAY.md)
- Early byte-65 checks around jack gaps and the picker limit that shortened a long probe. [Receiver telemetry around audio gaps](BUFFER-ASSAY.md)
- How rate changes affected both jacks, what the no-client controls and shorter waveform windows showed, and when an early rejection was justified. [Clock experiments and early rejection](CLOCK-AND-SCREENING.md)
- A two-clock FIFO rig that separated the Deck reference from Edge scheduling. [Split-clock experiments](SPLIT-CLOCK-EXPERIMENTS.md)
- Short Opus frames, pitch controls and rapid profile screening. [Short frames and rapid screening](SHORT-FRAMES.md)
- Startup gaps that fell before the regular scoring window, and the original 50-row Quick Scan history. [Sweep screening](SWEEP-SCREENING.md)
- FE28 compact report comparisons and the investigation of a repeat mute near 51 seconds. [Audio header assay](PREFIX-ASSAY.md)

### Source and run records

- Evidence type and original Git references for each indexed milestone. [Run index](index.json)
- Executable hashes, settings and available source for saved profiles. [Historical picker catalog](PROFILE-CATALOG.md)
- Community measurements, firmware update packages, Windows updater and PS5 source reviews. [Prior art](PRIOR-ART.md) · [Firmware investigation](FIRMWARE-BOUNDARIES.md)

Use the catalog from a source checkout or extracted package. Search terms
match names, evidence types, measurements and original source paths.
Use `show` with a run ID to see its findings, examples and source pins.

```sh
python3 -B research/methods/catalog.py find FE24 byte8
python3 -B research/methods/catalog.py show fe24-outgoing-byte8-step-control
python3 -B research/methods/catalog.py --json check
```

`check` verifies that indexed files and examples are present, and compares
each packaged exact source copy to its pinned Git blob. The source IDs for
private inputs are pointers back to the original research checkout. Replay
and new hardware measurements use the separate methods linked above.

The archive covers the reviewed milestones above. The wider experiment
inventory still needs per-item provenance and release review.
