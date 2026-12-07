# Measurement rig and physical signal paths

The Steam Deck's normal headphone output is the wired reference. The
controller is either paired over Bluetooth or connected as a native USB
audio device. When comparing the two modes, use the same recorder,
probe, levels and channels. The user-facing Bluetooth setup only needs
the Deck, the Edge and headphones. The diagrams below reconstruct the
signal paths from the wiring handoff and the channel checks.

## Check the Edge jack in stereo

```mermaid
flowchart LR
    Headphones["Edge headphone jack"] -->|"Stereo TRS cable"| PC["Windows stereo Line In"]
    PC --> WAV["Left and right recorded separately"]
```

Run one quiet tone on the left, then one on the right. Verify both
channels in the recording before interpreting gain or quality. A stereo
TRS cable worked in the tested Edge headset jack. With a DIY breakout,
verify the contacts and insulate each unused conductor. Wire colors
vary by cable. The direct stereo route checks both Edge channels and
leaves the Deck jack free.

## Paired timing measurement

```mermaid
flowchart LR
    Probe["Synthetic stereo probe on the Deck"] -->|"Source L → headphone L"| Deck["Deck headphone jack"]
    Probe -->|"Source R → headphone L"| Edge["DualSense Edge headphone jack"]
    Deck -->|"Right input"| ADC["Windows stereo Line In"]
    Edge -->|"Left input"| ADC
    ADC --> Match["Match both recorded waveforms"]
```

These channel assignments reflect the verified capture map. Verify your
own cable with one probe branch at a time before applying that map.
Use a stereo Line In, a breakout with dedicated conductors for the two
signals, and leave Windows **Listen to this device** off. Calibrate any
inline attenuator, adapter or isolation device on both branches. A
reversed map appears as an apparent sign change.

A single Edge channel can reveal a cut in that channel. Use the direct
stereo route to check left/right identity. The original wiring handoff
had the paired-capture channels reversed. The solo Deck and Edge runs
established the Windows orientation shown here.

## Listen while capturing the Edge

```mermaid
flowchart LR
    Edge["Edge headphone jack"] -->|"Headphone cable"| Earcup["Beyerdynamic Custom Street headphones"]
    Earcup -->|"Spare earcup jack to Edge branch"| Windows["Windows Line In left"]
    Deck["Deck headphone jack"] -->|"Deck branch"| Right["Windows Line In right"]
```

The spare earcup connection passed game audio to the recorder while the
listener wore the headphones. It verified capture of the Edge signal.
A latency comparison still requires the matched probe on both outputs.
Verify pass-through electrically before assuming another headset works
the same way.

## Power, noise and automated wake

On the measured rig, the wired reference had a higher quiet floor when
the Deck charger was connected. Stopping battery charging while the
charger stayed connected did not remove the interference. An inline
noise device on the Deck branch brought the quiet floor back to about
−80 dBFS. Solo controls then confirmed both branches still passed audio.
The device's circuit, frequency response and group delay are unknown.
The [capture controls](RIG-CALIBRATION.md) record the level changes, the
assumptions behind comparisons and what remains uncalibrated.

The GLKVM Fingerbot pressed the PS button to wake the Edge between runs.
The recorder then checked for the expected connection and jack signal.
The button press was outside the measurement, which starts with the
software probe. Neither automation nor the Windows PC takes part in
ordinary playback.

### Controller idle shutdown during a recording

On the November 26 research Deck, Steam logged three idle-controller
shutdowns about 15 minutes after connection. One came about 28 seconds
into an FE28 playback capture, while the controller's idle timer was
still running. At a later shutdown BlueZ reported reason `Local`, and
the built-in pairing remained saved.
A fresh PS press brought the controller back before the next capture.
The rig used fresh wakes for individual eight-minute arms and kept the
existing controller power settings.

During a separate FE28 run, the link observer reported a connected
controller throughout. That capture had 243 waveform-scored seconds
and a 14.25 ms attenuation on the Edge branch. The link and waveform
observations let the investigators distinguish a shutdown from an audio
interruption while connected. [Run provenance](index.json)

## Original illustrations

| Source item | Archive status |
|---|---|
| Generated direct TRS wiring illustration | The private handoff records a ChatGPT Library reference. The image is still unavailable in the release checkout. |
| DIY breakout photograph and Windows Line In wiring reference | The handoff records the photo orientation. The original photo still needs recovery and visual review. The measured channel map is shown above. |

The [asset inventory](assets/manifest.json) tracks each original and its
reconstructed signal path. The Library lookup in the available browser
session required sign-in. The original chat's attachment list is empty.
The downloaded Markdown preserves the direct-wiring reference and the
breakout description.

## What each observation establishes

| Observation | What it measures |
|---|---|
| Edge waveform minus wired waveform | Relative electrical audio arrival on one recording clock |
| Probe release to either recorded waveform | Estimated individual path delay with recorder and clock uncertainty included |
| Sender callback geometry and packet writes | Host scheduling or transmission symptoms |
| Dropout annotation | A candidate or classified electrical event in the measured coverage |
| Listener report | What someone heard under the particular volume, route and test conditions |

A synthetic controller or isolated PipeWire graph can exercise packet,
routing or cleanup behavior. The real analog capture is needed for a
latency or continuity claim about the physical Edge. Use silence and a
Deck-only reference to check charger or room-noise confounds before
attributing a signal dip to Bluetooth. Keep Windows processing and gain
constant within a bracket. [Configure the recorder](RECORDER.md)
