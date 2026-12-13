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

## What the extended report established

A November 28 FE24 diagnostic used the 398-byte `0x36` report with
silent haptic samples, the usual 512-frame callbacks and the paired
headphone probe. An 84-second run with the four state-clock bytes set to
zero matched all 335 windows with no detected cuts at the Edge jack. In a
separate run, one continuous sender held the field at zero, filled it
with a local PCM-ready timestamp, then returned it to zero. The sender
recalculated the checksum as usual.

| Capture | Scored audio | Edge minus Deck median / p90 | Paired delay span |
|---|---:|---:|---:|
| Separate zero-clock run | 84 s | 6.25 / 8.25 ms | 5.06 ms |
| Bracket, zero before | 84 s | 6.75 / 8.00 ms | 2.24 ms |
| Bracket, PCM-ready timestamp | 84 s | 7.75 / 8.50 ms | 2.74 ms |
| Bracket, zero after | 84 s | 6.62 / 8.75 ms | 3.63 ms |

All 335 pairs matched in each bracket phase. A separate continuity score
covered 272 seconds across both switches with no detected cuts or
unresolved windows. The timestamps did not remove the delay swing.
All 940 sampled state reports in the active phase echoed a distinct
transmitted stamp. From completed host write to userspace read, echo time
was 16.545 ms median and 21.391 ms p90. That is a state echo, not an
audio delivery acknowledgement or a playback clock. The interval includes
host handoff, controller handling, return transport and read scheduling.

This established extended-format headphone playback in one idle setup.
It did not test audible bass vibration, the physical speaker, game input
or a live microphone, and does not qualify those features for sustained
use. [Historical aggregate](examples/fe24-extended-report-clock.json)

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

The `76417cb` release archive repeated the physical check with only
the microphone option enabled and no playback. The exact sender
owned a source and decoded **37 frames**. Steam logged five Guide
notifications in the same second as the controller disconnect.
There was no intentional button press during the check. The short
receiver did not complete its delivery check, and the trial kept
no microphone samples. The original pairing reconnected after a
PS-button press, the temporary source disappeared, and the original
input and headphone output returned. [Release-build result](examples/optional-mic-app-delivery.json)

A proposed Linux `hid-playstation` patch filters microphone reports
before they reach the gamepad parser. That mechanism could explain
the Guide notifications. The test did not trace individual reports
through Steam or exercise the proposed patch on SteamOS. [Linux input driver patch discussion](https://lkml.iu.edu/hypermail/linux/kernel/2611.3/03724.html)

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

## Strict mic decoding and passive subtype observation

On November 11 the Neo V0 source experiment put all three reader call
sites behind one optional decoder helper. In strict mode it checked a
modeled 78-byte `0x31` subtype-`02` report, validated its checksum, and
gave the Opus decoder the 71-byte payload. It accepted 480 decoded samples
at 48 kHz. With strict mode off, the old slice included the four trailing
checksum bytes and still produced 480 samples. The generated sequence
then differed from the proper-slice reference at 47,998 of 48,000 samples.

The strict tests recovered the reference PCM, rejected malformed reports,
and checked that a rejected frame left a fresh decoder unchanged. They
also rejected a generated, valid 20 ms Opus packet under the 10 ms policy.
The 10 ms and subtype-`02` restrictions were experimental assumptions.
The V0 source build exercised the helper using generated audio. It left
physical microphone framing, source selection and running-reader behavior
unverified.

The archive includes the [exact Rust helper and its generated tests](archive/analysis/neo-mic-strict-lab/mic_input.rs).
A small Cargo manifest allows running the helper tests separately with
the historical `opus` wrapper version 0.3.1. The standalone manifest is a
release adaptation. It uses the local libopus build and leaves the full
historical Neo build outside this replay.

```sh
cargo test --manifest-path research/archive/analysis/neo-mic-strict-lab/Cargo.toml
cargo test --manifest-path research/archive/analysis/neo-mic-strict-lab/Cargo.toml --features research-strict-mic
```

A separate independent review checked a closed observer that counted
subtypes `02` and `03` by CRC status. Its fake supervisor and child tests
covered three cases. Four additional cases used an independent bitwise
CRC, varied the high nibble, and checked aggregate-only collection and
limits against a fake input backend. The observer remained closed on the
Deck. These results do not reclassify the 933 earlier physical reports or
establish that those reports carried microphone data. The analog harness
measured headphone output. Testing a headset microphone needs a verified
microphone signal path and a receiving app.
[Run provenance](index.json)
