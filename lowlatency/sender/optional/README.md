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

The player service currently selects the reference or adjustable compact
sender. The optional build remains a separate target while its supported
settings and service integration are carried over.
