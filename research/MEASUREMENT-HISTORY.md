# How the latency measurements evolved

## Listening and tapping

Early listening found audible Edge output through several senders. It
helped make crackling and loss of game input visible to the investigation.
A later tapping prototype measured the phase of Cross presses against a
metronome at 144 BPM. Four taps gave the listener time to settle. The
fifth began each 30-second round. The browser scheduled the beats and
the Deck's read-only evdev listener timestamped the button presses.

On November 10, one ordered comparison gave a median phase of +102.60 ms
over Edge headphones and +73.82 ms over the Deck speakers. Both rounds
recorded 73 taps. The difference of medians was +28.78 ms in that
comparison. Anticipation, different listening levels, browser scheduling
and input delivery can all shift these numbers. At 144 BPM, timing wraps
at about ±208 ms around each scheduled beat.

An unblinded 10 → 8 → 10 → 8 ms Neo host-setting bracket gave median tap
phases of +135.09, +88.56, +120.38 and +85.36 ms. The 8 ms profile also
changed the buffer geometry. One faster pacing trial ended before any
timing result because the listener heard immediate crackling.

These observations helped rank follow-up experiments. The later Line In
rig measured a different quantity, the electrical arrival of two
simultaneously recorded signals. Do not pool the tapping and Line In
results. [Archived tapping prototype](archive/analysis/rhythm-tap-v4/README.md)

The early microphone work included known cut and no-cut controls.
The high number of flags during no-cut intervals and failed local
alignment led to the paired electrical capture method.
[Detector controls](DETECTOR-CONTROLS.md)

## Following a game launch and exit

The earlier FE26 trials recorded game input, the jack lifecycle and
different latency outcomes when Sonic changed the graph. See the
[FE26 Gaming Mode predecessor](FRAME-RECOVERY.md#the-fe26-gaming-mode-predecessor).

The final FE24 qualification kept the same known stereo Program probe
for each before, active and after window. The test checked each game's
actual PipeWire client frames and scoped any mute to the observed game
streams. The Edge sender held 512 frames in all the timed conditions.
The game conditions were Sonic Mania locally, Resident Evil 4 locally
and Resident Evil 4 streamed to the Deck through Steam Remote Play.

| Condition | Active client frames | Before median / p90 added | Active median / p90 added | After median / p90 added |
|---|---:|---:|---:|---:|
| Sonic Mania | 256 | 4.75 / 6.25 ms | 5.62 / 5.75 ms | 5.50 / 5.75 ms |
| Resident Evil 4 | 256 | 3.88 / 5.62 ms | 4.50 / 5.12 ms | 4.38 / 5.00 ms |
| Resident Evil 4, Steam Remote Play | 960 | 5.12 / 5.50 ms | 5.38 / 6.00 ms | 5.50 / 5.75 ms |

Each 30-second window retained 119 timed pairs with zero detected
Edge-only interruptions. In the Remote Play run, the median individual
Edge reading rose 0.55 ms from before to after and the paired median
rose 0.38 ms. The test starts with playback on the Deck. It measures
neither interactive input timing nor video and audio transit from the
host PC. The [game-transition example](examples/fe24-game-transitions.json)
includes both individual jack readings and the paired values.

The unmuted continuity checks were separate from the timed probes. See
the [one-launch controls](GAME-MEASUREMENT-CONTROLS.md) for the follow-up
fixtures that examined how to combine both without changing the clock
or handing an unrelated game stream to the diagnostic software.

### Remote Play and persisted mute

A later RE4 Remote Play session reopened on the expected output at full
volume with its stream muted. Unmuting it restored stereo playback. This
is a reported recovery. The historical timed-game script also has a
concrete cleanup gap. Its normal completion could stop the streaming
client before it restored the mute applied for measurement. Cleanup
could only restore a matching stream that still existed. The evidence
does not identify which component remembered the mute across launches.

This is why the packaged probe leaves application mute and routing to
the user. It reports other linked streams alongside the capture instead.
The earlier isolated [routing experiments](ALTERNATE-PATHS.md#reconnect-stream-routing-and-output-readiness)
also distinguish successful stream restoration from overwriting a newer
user choice.

### Muting the owned probe

A separate November 28 test used the Program source with no game running.
It muted and restored only the test-owned probe. The paired analog
envelope confirmed the change on both jacks.

| Probe state | Deck | Edge |
|---|---:|---:|
| Before | −52.50 dBFS | −44.20 dBFS |
| Muted | −86.45 dBFS | −83.10 dBFS |
| Restored | −52.50 dBFS | −44.40 dBFS |

The recorder shut down cleanly and the sender was verified afterward.
This confirms control of the probe in that run. It does not establish
safe mutation or restoration of other apps' streams.

### Unmuted gameplay continuity

The separate unmuted checks used actual game audio. They compared the
game monitor with the Edge jack's left analog channel on Windows Line
In. The scorer looked for an energy deficit above 12 dB in 20 ms
slices with reliable waveform matches on both sides. The screen could
miss shorter events or distortion that preserves energy.

| Game | Assessable audio | Attenuation candidates | Coverage notes |
|---|---:|---:|---|
| Sonic Mania | 24.44 seconds | 0 | 1,222 assessable slices and 28 low-level unknown slices in the selected 25-second domain of a valid recording prefix. |
| Furi | 15.90 seconds | 0 | 795 distinct assessable slices. Overlapping analysis crops were deduplicated. The rest of the recording remained unassessed. |

The user accepted the specific Furi recording in place of the second
20-second playback check. Other recorded attempts had shorter coverage
or could not be aligned. These are totals of assessable slices, which
can be noncontiguous. This check used the Edge jack and game monitor as
an attenuation screen. It supplied no paired Deck-jack or latency result.
[Run provenance](index.json)

## Why the individual jack numbers moved

The earlier continuous probe timed each jack against the source queue.
A two-source test used a common release marker and included wait time
before each audio callback. Recorder settings moved the individual
estimates as well.

| Final FE24 recorder comparison | Deck median / p90 | Edge median / p90 | Paired median / p90 |
|---|---:|---:|---:|
| Original shared-mode polling | 29.34 / 29.80 ms | 33.45 / 35.34 ms | 4.12 / 5.50 ms |
| Experimental shared-mode event-driven | 28.94 / 29.18 ms | 33.92 / 34.93 ms | 5.00 / 5.88 ms |

Each comparison retained 119 timed pairs over 30 seconds. In a separate
exclusive-mode trial, reducing the recorder period from 30 to 10 ms
moved both jack estimates about 19 ms earlier. The recording had a
discontinuity and incomplete coverage. That trial could not separate
buffering from the recorder's timestamp behavior.

The paired estimate subtracts the two time points within each matched
measurement on the same ADC. It is the strongest comparison available in
this setup. A shared capture clock cannot calibrate its own analog input
delay. The archived qualification found no detectable channel skew at
one-sample resolution. [Recorder setup](RECORDER.md) · [Rig](RIG.md)

A separate test reopened the Windows recorder during continuous FE24
playback. The slow change in the paired delay continued through the
reopen. [Recorder reopen comparison](TRANSPORT-DIAGNOSTICS.md#the-delay-swing-continued-through-a-recorder-reopen)

## Native USB and Bluetooth through the same recorder

The November 29 native USB run and the earlier FE24 shared-polling run
used the same −30 dBFS Program probe and the original shared-mode Windows
recorder. The USB run fed the front left channel of the SteamOS native
Sony output, which exposed 48 kHz four-channel playback. Windows recorded
the Edge jack on left and the Deck reference on right. Its runner captured
42 seconds and selected 30 scored seconds after the first six seconds.

| Route | Deck jack median / p90 | Edge jack median / p90 | Edge minus Deck median / p90 |
|---|---:|---:|---:|
| Native USB | 28.11 / 28.38 ms | 71.09 / 71.45 ms | 43.00 / 43.12 ms |
| Bluetooth FE24, earlier run | 29.34 / 29.80 ms | 33.45 / 35.34 ms | 4.12 / 5.50 ms |

Both runs retained 119 timed pairs for the full scored interval. Each
had zero detected Edge-only interruptions and zero unresolved windows.
The individual estimates include the recorder timing reference. Reported
alignment uncertainty was 1.46 ms median for USB and 1.47 ms for FE24.

These runs compared two working audio paths in separate sessions. The
USB path used SteamOS's native device and the Bluetooth path used the
tuned sender. The difference can include each route's buffering and
graph behavior. The runs do not isolate the delay of the two transports.
The earlier November 9 ALSA and PipeWire inventory only showed a USB
endpoint with an advertised 1 ms packet interval. It collected no jack
latency, and the two controllers in that inventory were reported to have
different firmware. [Historical source pins](index.json)

To repeat the path comparison, select each output in SteamOS before
starting a Program capture in Harness. Use the same controller and
firmware when comparing transports, and hold the wiring, gain, probe
and recorder mode fixed. Save each result along with the selected route
and the interval scored. [Recorder setup](RECORDER.md) · [Offline scoring](CAPTURE-FORMAT.md)
