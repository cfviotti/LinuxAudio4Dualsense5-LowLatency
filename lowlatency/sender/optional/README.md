# Optional playback lab

`make -C lowlatency/sender labs` prepares the existing optional FE24
sender from the pinned reference. The transformation code adds the
speaker route, audio-driven bass vibration, spectrum, reactive LEDs and
experimental microphone support.

Use the regular Final FE24 sender for the qualified headphone path.
The optional sender was evaluated separately. Speaker and mic need
their own compatibility checks. In one physical mic trial the controller
disconnected before meaningful playback latency could be recorded. The
readback for bass reports what the host sent. Physical motor movement
was unconfirmed in the timed pulse trial.

Select **Optional playback and mic lab** in the player service to use
this separate executable. The reference and Compact tuning lab presets
keep the compact headphone path. The optional sender can use the larger
report when speaker, microphone or bass vibration is enabled.
[Feature evidence](../../../docs/COMPATIBILITY.md)
