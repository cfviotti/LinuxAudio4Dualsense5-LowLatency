# Optional audio experiments

The optional sender adds an experimental speaker, bass vibration, LEDs,
spectrum and microphone. The reference FE24 profile retains its own tested
sender. Turning every optional feature off keeps the optional executable
running with compact `0x34` packets. Choosing **Restore tested FE24**
switches executables. [Compatibility and release status](../docs/COMPATIBILITY.md)

## Compact playback with the optional build

On November 30, two completed short runs used the same soft probe and
paired analog fixture. Both accepted 225 windows. Each delay pair below
is median / p90 in milliseconds. The individual jack figures include the
recorder timing reference. The difference is calculated per paired window.

| Selected sender | Deck jack | Edge jack | Edge minus Deck | Detected mid-playback dips |
|---|---:|---:|---:|---:|
| Reference build, repeat | 27.89 / 28.63 | 31.91 / 34.04 | 4.12 / 6.62 | 1 |
| Optional build, all switches off | 28.51 / 29.24 | 33.09 / 35.45 | 4.38 / 7.12 | 1 |

Each dip was annotated by overlapping windows. The latter also had an
early quiet flag before one second, outside the mid-playback count. These
short runs describe the observed build-to-build variation. The final FE24
endurance result belongs to the reference build and its original scan policy.

## Bass, LEDs, spectrum and speaker

The ordinary latency probe sends sound into the left Edge channel.
Because audio-driven bass uses the right channel, the later check added
right-channel 80 Hz pulses while leaving the timing probe on the left.
With bass, LEDs and spectrum enabled, that 24-second run yielded 92 matched
windows, **6.38 ms median / 8.25 ms p90** Edge minus Deck, and no flagged
gaps in that interval. The outgoing bass meter peaked at **53/100**. In a
separate two-level playback check the sender meter peaked at 53 and 90,
while playback peaked at 67 in both arms. These numbers describe sender
output. Physical vibration was not independently confirmed in those runs.

The user reported seeing the reactive LEDs, and the spectrum supplied
live readings. Generated controls verified mono speaker routing and the
right-channel bass mapping. Physical speaker loudness, latency, and
coexistence with ordinary game rumble still need their own checks. The
paired cable captures the headphone jack and cannot measure the speaker.

## Microphone output and coexistence

The optional microphone publishes a 48 kHz mono PipeWire source. The host
uses the input report checksum and subtype before decoding. In the historical
device-free combined build, the fake controller supplied 100 valid Opus
reports and 100 checksum-corrupt copies. The sender decoded the 100 valid
reports. The private PipeWire client found 91 matching 10 ms tone windows.
The fake controller observed duplex-off and mute requests on orderly exit.
This covers the exercised software path, including the [generated tone fixture](archive/README.md#generated-microphone-tone-reports).

The physical mic attempt decoded **34 frames** before Steam requested a
Bluetooth disconnect. It yielded **zero matched playback windows**.
The exact cause of the disconnect and which physical microphone supplied
the signal remain unconfirmed. The powered-off or abruptly disconnected
controller may never receive the shutdown reports. The opt-in feature
exposes input to local apps without saving microphone audio itself.

## Earlier microphone checks across senders

The inspected Neo decoder used all bytes after its three-byte header.
The inspected LinuxAudio reader removed four trailing bytes but used a
looser marker check. The research vDS parser recognized subtypes `02` and
`03` with the 71-byte slice and lacked its own checksum gate. These are
source observations scoped to the pinned versions in the index.

With 100 generated 71-byte Opus packets, the correct slice decoded the
reference PCM. Including the four trailer bytes still returned 480 samples
per packet, yet changed **47,998 of 48,000** decoded samples in the stateful
sequence. A decoder returning the expected length can therefore miss a
packet-boundary error. The experiment does not establish the physical
Edge's mic frame shape or identify its microphone input.

A passive physical check saw **933** input reports that the older
subtype-`02` classifier could not identify. It did not retain subtypes or
send a mic-enable command. A separate Deck-kernel guest experiment exposed
phantom face-button events when it replayed generated checksum-valid reports
of simulated microphone subtypes. A test-only filter suppressed those
events and preserved the sampled normal input control. That guest had no
physical controller or Steam/game consumer. Its result gives a concrete
mechanism to investigate separately from the physical disconnect.
