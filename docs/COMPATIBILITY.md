# Compatibility and feature evidence

Use **Tested FE24** for the reference Bluetooth headphone settings.
Open **Optional playback and mic lab** to try the other audio features.
This table describes observations on the research Deck and where the
release package still needs its own hardware checks.

| Feature | Research evidence and implementation | What needs verification |
|---|---|---|
| Bluetooth Edge headphones | Stereo output worked. A held-scan run passed the eight-minute dropout check. A shorter ordinary-scan run had one detected interruption. | Clean SteamOS install, audio with the default scan policy, and reproducibility from the release build. |
| Controller input and native Steam audio | The service launches the sender in audio-only mode and exposes one output for the selected Edge. | Game buttons and haptics, Steam interface sounds, and output routing while installing, switching profiles and uninstalling. |
| Edge controller speaker | The lab offers a separate output without requiring a headset. It retains upstream's left-channel speaker and right-channel bass-vibration mapping. | Physical response to left and right playback, usable volume and return to the headphone route. |
| Audio-driven bass vibration | A stereo pulse test verified outgoing bass-vibration bytes while the headphone path played. | Physical motor response in that test and interaction with ordinary game rumble. |
| Reactive LEDs and spectrum | The optional configuration produced visible LEDs and live spectrum updates. | The same controls across a release install, mode changes and reconnect. |
| Controller microphone | A physical trial decoded 34 microphone frames before Steam requested a controller disconnect. Diagnostics distinguishes sender configuration, the sender-owned input in SteamOS, and fresh decoded frames and signal level. The sender can report its mic setting before playback starts. | Delivery to a receiving app, sustained input, stable simultaneous playback and game input. Headset boom microphones need their own check. |
| Native USB Edge | SteamOS exposes it as a separate audio device. The research rig measured its jack in a separate comparison. | Verify USB selection in the recorder. This package enables the Bluetooth jack. |
| Standard DualSense and USB adapters | The service expects the Bluetooth DualSense Edge device ID. The measured player configuration uses built-in Deck Bluetooth. | The original project has separate hardware paths. Other combinations need qualification. |

Read the [research measurements](../research/README.md) for the exact
conditions and the [tuning guide](TUNING.md) before applying experimental
settings. **Restore tested FE24** returns to the reference recipe.
[Optional audio experiments](../research/OPTIONAL-AUDIO.md)
