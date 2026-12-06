# Rhythm-tap comparison, v4

This prototype compares tap phase between two listening paths. It is not an absolute audio-latency meter. At 144 BPM, phase wraps at ±208 ms, so differences greater than that can have the wrong apparent sign. Predictive tapping, controller input, browser scheduling, audio device clock and route-specific buffering all contribute. Confirm ambiguous results independently. Avoid watching beat-synchronous cues; this interface displays only taps and elapsed progress.

Run from the repository root after independently revalidating the Bluetooth Edge input event:

```sh
python3 analysis/rhythm-tap-v4/serve.py --event event11 --port 8797 --output /tmp/rhythm-summary.jsonl
```

Open `http://127.0.0.1:8797/`. The browser must remain visible. A page volume slider defaults to 0.60, bounded at 0.65 peak amplitude; downstream gain or mixing can still clip. Start enables a continuous percussive 4/4 metronome. Four Cross presses warm up and the fifth starts a 30-second measurement, including that press. The timing grid remains anchored to the original scheduled beat. Press Stop after the measurement. Select a label and externally switch the audio route for each round; the label alone is no evidence of actual routing. Repeat rounds to assess stability. A non-grabbing, read-only Linux evdev device reports only Cross button presses; the output stores aggregate statistics only, with no microphone audio or raw event timestamps. Output file is created exclusively with mode 0600. A 120-second limit applies while awaiting warm-up and first measured press.

The metronome uses Web Audio scheduled ahead against a fixed context timeline. Its initial time is mapped to the monotonic input clock through the minimum-RTT of seven loopback exchanges. This is approximate, and can drift; device output timing is not automatically verified. Cross presses which desktop Steam maps to keyboard input have their default key actions suppressed during the test, but a separate mouse emulation mapping may still interact with the UI.

Run offline synthetic checks with `python3 analysis/rhythm-tap-v4/test_rhythm.py`. These do not establish that the physical controller or sound route works.
