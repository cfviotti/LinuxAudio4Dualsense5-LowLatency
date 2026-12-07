# What the capture rig measured

The [wiring guide](RIG.md) shows the three physical configurations.
These controls explain which measurements can be compared. They use the
Windows Line In and analog cables as research equipment. Normal playback
uses the Deck's built-in Bluetooth and the controller headphone jack.

## First paired-channel check

A 16-second generated signal ran through each jack separately. Deck-only
playback came in on Windows right at −52.19 dBFS versus −82.55 dBFS on
left. Edge-only playback came in on Windows left at −51.75 dBFS versus
−81.52 dBFS on right. The roughly 30 dB separation distinguishes the two
branches. The readings include the silent guard, so they do not establish
an active loudness match to a fraction of a decibel.

With Neo FE32 and an 8 ms host buffer, three subsequent paired captures
gave Edge-minus-Deck medians of **37.823, 42.010 and 34.479 ms**. Each
accepted 50 correlated half-second windows. The spread belongs in the
result. These were relative electrical measurements using one ADC clock.
They do not split the Deck and Edge processing paths into individual delays.

## Interference persisted without playback

The noisy Deck reference was already present in the quiet guards of
three rejected Neo captures. An electrical Line In control then checked
the same wiring with no intended playback. Windows left carried the
Edge branch and right carried the Deck reference.

| Quiet control | Windows left RMS | Windows right RMS | Left/right correlation |
|---|---:|---:|---:|
| Idle, Neo stopped | −65.59 dBFS | −43.03 dBFS | −0.970 |
| Deck headphone output digitally muted | −67.95 dBFS | −45.48 dBFS | −0.948 |
| DirectShow capture requested at 44.1 kHz | −67.21 dBFS | −44.68 dBFS | −0.961 |
| Deck headphone sink suspended, capture at 48 kHz | −65.30 dBFS | −42.73 dBFS | −0.972 |

The reference was much louder than the other branch, and the two quiet
waveforms rose and fell in opposite directions. The interference did
not require an active Neo stream, and changing the requested capture rate
did not remove it. Digital mute or suspension does not electrically isolate
the jack. These results do not identify an electrical source or rule
out Windows processing. They also explain why matching the total levels
of the noisy recordings would have been misleading. The excess in the
reference channel was already there before the probe played.

The separate physical power controls below showed that removing the
Deck charger could restore a quiet floor. Neither series establishes a
specific ground-loop mechanism or a defect audible in the headset.
[Quiet control aggregates](examples/line-in-quiet-control-matrix.json)

## Charger connection and inline device

The November 10 silent captures kept the Edge powered and both audio
branches connected. The Windows right channel carried the Deck reference.

| Deck power and reference setup | Windows left / right quiet RMS |
|---|---:|
| Charger unplugged | −79.57 / −79.49 dBFS |
| Charger connected, charging | −72.23 / −54.87 dBFS |
| Charger connected, software charge limit stopped charging | −62.20 / −43.93 dBFS |
| Charger connected, original charge setting restored | −66.28 / −48.33 dBFS |
| Charger connected, device inserted in series on the Deck branch | −79.94 / −80.00 dBFS |

Stopping the battery from charging left the electrical interference in
the connected capture. The noise varied across the plugged-in controls.
That variation cannot be assigned to the charge-limit value. With the
inline device in place, solo and paired playback confirmed the expected
channel map and usable signal on both inputs. The quiet check measures
the recorder's input, so it cannot establish what a listener heard.

## The fixed offset remains unmeasured

An offline audit aligned the same known source in two separate Deck-only
recordings made before and after inserting the device. The post-insertion
RMS was **0.210 dB lower** across the aligned active excerpt. The band
differences ranged from −0.208 to −0.175 dB across the tested bands from
125 Hz to 18 kHz. The recorded power, gain and timing conditions between
those runs were incompletely controlled. The differences describe the
full capture path. They do not isolate the inline device's gain or delay.

A fixed delay on the Deck branch would reduce the measured Edge-minus-Deck
value by that delay. It would cancel when comparing two runs that keep that
branch unchanged. Separate recorder starts cannot measure the device offset.
The later [direct stereo calibration](CAPTURE-FORMAT.md#calibrate-the-two-input-channels)
checked combined channel skew under its own wiring. It did not isolate a
device placed in one leg of the paired harness. The proposed device-specific
control was a single analog source sent to both Line In inputs, with a bypass
on one leg and the device on the other, then a second capture with the legs
swapped. That controlled comparison remains unverified. [Analysis source](archive/README.md#inline-device-magnitude-audit)

## Timing in captures rejected for noise

Three Neo captures requested a 5 ms host buffer while charger noise raised
the Deck quiet guard to about −44 to −43 dBFS. The original analyzer
rejected all three for quality and direct ranking. A later offline check
matched the known waveform separately in each analog branch and ran a
time-reversed probe as a negative control. Raw and high-pass matching
found similar lag centers, with the reversed probe substantially weaker.

The recovered Edge-minus-Deck medians were **38.573, 46.354 and 38.896 ms**.
One file stepped by more than 13 ms. The matching supports exploratory
timing within those files, while the noise and filter leave crackle and cut
counts unassessed. The earlier clean 8 ms-buffer captures had different
conditions, so this comparison gives no clean estimate of the buffer change.
[Analysis source](archive/README.md#timing-under-capture-noise)

## A shared gap can cancel from relative timing

In the first accepted FE32 paired WASAPI capture, an independent analysis
matched the known probe to both analog outputs in **21 windows per branch**.
The Edge followed the Deck by **36.893 ms median**, with a fifth-to-95th
percentile range of **36.417–37.166 ms** across those windows. The strongest
time-reversed probe correlation was about 0.108 in absolute value.

The Deck's two host monitor recordings matched each other sample for
sample. Both contained the same **256-frame zero insertion** where the
source had signal, about 11.53 seconds into the source. The insertion
spanned **5.333 ms** at 48 kHz. Both analog branches shifted by roughly
that amount relative to the source, and their paired difference stayed
smooth through the event. This is evidence of a shared upstream event.
The trace alone cannot establish whether a listener heard a cut or what
caused the insertion. It shows why Windows packet continuity and a stable
Edge-minus-Deck chart cannot replace a source or host-monitor check.
[Independent analysis fixture](archive/README.md#first-paired-wasapi-source-check)
