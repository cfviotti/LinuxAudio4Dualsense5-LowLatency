# Compatibility and feature evidence

Use **Tested FE24** for the reference Bluetooth headphone settings.
Open **Optional playback and mic lab** to try the other audio features.
This table describes observations on the research Deck and where the
release package still needs its own hardware checks.

| Feature | Research evidence and implementation | What needs verification |
|---|---|---|
| Bluetooth Edge headphones | Archives `814c4cb` and `5b521d7` each passed eight minutes with the scan hold. The latter restored scanning at renewal, reacquired the hold, and restored normal scanning when the output changed. The earlier archive flagged four suspected Edge-only interruptions with ordinary scanning. | Fresh setup on SteamOS and longer playback across multiple renewals. |
| Existing Bluetooth bond | A targeted disconnect removed the Edge sink and restored normal scan. Pressing PS brought back the paired Edge and its previous gain. Both scored probe intervals passed. [Reconnect measurements](../research/HISTORY.md#reconnecting-the-existing-bluetooth-bond) | First pairing, recovery after idle sleep or Deck suspend, and physical headphone jack changes. |
| Controller input and native Steam audio | The service launches the sender in audio-only mode. On `5b521d7` with the hold, local Sonic Mania carried audio to the Edge sink. A single probe measured 6.00, 3.62 and 4.88 ms p90 over wired before, during and after play. A physical PS press opened Steam's side menu during the exact draft probe. [PS input measurement](../research/HISTORY.md#physical-ps-input-during-fe24-playback) | In-game face buttons and sticks and haptics, normal game audio at the physical jack, Steam interface sounds. |
| Windows Remote Play | On draft archive `9aed5ac`, Resident Evil 4 streamed in Gaming Mode with FE24 and the optional scan hold. The shared probe measured 5.25, 5.50 and 6.00 ms p90 over wired before, during and after the stream. [Remote Play measurements](../research/HISTORY.md#windows-remote-play-in-gaming-mode) | Physical control response during the stream, longer sessions and overall game-to-ear latency. |
| Deck wired headphone volume | In Gaming Mode, the software slider changed the measured analog level before, during and after installing draft `9aed5ac`. [Wired volume measurement](../research/HISTORY.md#gaming-mode-volume-on-the-wired-jack) | Physical volume buttons and the Deck's own speakers. |
| Edge controller speaker | The lab offers a separate output without requiring a headset. It retains upstream's left-channel speaker and right-channel bass-vibration mapping. | Physical response to left and right playback, usable volume and return to the headphone route. |
| Audio-driven bass vibration | A stereo pulse test verified outgoing bass-vibration bytes while the headphone path played. | Physical motor response in that test and interaction with ordinary game rumble. |
| Reactive LEDs and spectrum | The optional configuration produced visible LEDs and live spectrum updates. | The same controls across a release install, mode changes and reconnect. |
| Controller microphone | Experimental. The Edge disconnected in two physical trials, after 34 and 37 decoded frames. The release build confirmed that the optional sender owned the input and left the SteamOS default input unchanged. [Microphone test results](../research/OPTIONAL-AUDIO.md#microphone-output-and-coexistence) | Delivery to a receiving app, sustained input, stable simultaneous playback and game input. Headset boom microphones need their own check. |
| Native USB Edge | SteamOS exposes it as a separate audio device. The research rig measured its jack in a separate comparison. | Verify USB selection in the recorder. This package enables the Bluetooth jack. |
| Standard DualSense and USB adapters | The service expects the Bluetooth DualSense Edge device ID. The measured player configuration uses built-in Deck Bluetooth. | The original project has separate hardware paths. Other combinations need qualification. |

Read the [research measurements](../research/README.md) for the exact
conditions and the [tuning guide](TUNING.md) before applying experimental
settings. **Restore tested FE24** returns to the reference recipe.
[Optional audio experiments](../research/OPTIONAL-AUDIO.md)
