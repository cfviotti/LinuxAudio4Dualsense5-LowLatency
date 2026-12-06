# Measurement rig and physical signal paths

The Steam Deck's normal headphone output is the wired reference. The
controller is either paired over Bluetooth or connected as a native USB
audio device. When comparing the two modes, use the same recorder,
probe, levels and channels. The user-facing Bluetooth setup only needs
the Deck, the Edge and headphones.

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

A mono or single-ear setup is useful for detecting a specific cut, but
cannot establish stereo imaging. A separate direct stereo recording
from the Edge jack is the appropriate setup to check left/right
identity. Insert ordinary headphones independently for a listening
check. Remote controller wake and the original KVM-triggered button
press were lab conveniences. Their event timing was outside the
latency measurement, which begins at the software probe release.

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
