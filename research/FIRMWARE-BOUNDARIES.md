# What the firmware investigation established

The Steam Deck sender was developed using physical playback tests with
stock controller firmware. Separate source-only investigations examined
the Windows updater, public update packages and published PS5 projects.
They did not recover the Edge audio implementation.

| Investigation | Evidence retained | Open question |
|---|---|---|
| Identify public Edge packages | A pinned Sony Accessories `0044 / 0x0213` package matched the archived package digest. The format review identified `VenomH` and `BettyHNT` headers and opaque regions. | The body start was inferred from the container. Executable boundaries, processor architecture and load addresses remain unknown. |
| Distinguish opaque data from executable code | An independent review recalculated aligned blocks, entropy and compression statistics. It also compressed a known Windows executable section and found similar statistics. | Statistical similarity cannot establish how the package is encoded, whether it contains encrypted material, or whether a raw disassembly is real code. |
| Trace the Windows updater | A selected managed file-to-buffer path reached updater calls. The reviewed native writer showed a copy-shaped buffer path with HID framing and a checksum. | Static paths leave transformations in other code, execution branches and controller-side processing unresolved. |
| Check a separate cryptographic routine | The managed resource-transform audit examined callers and searched for a data-flow connection to the identified firmware buffer. | The selected review found no verified connection between the routine and those package bytes. It could not characterize every indirect caller or native module. |
| Look for the PS5's controller-jack path | The reviewed PS5 homebrew captured a full mix and used its own A2DP egress. A separate public report observed Bluetooth device lifecycle events. | Neither observation provides a native Sony mixer-to-controller audio trace. The search did not establish a Sony clock-sync method or a PS5 latency figure. |

The November 10 public search covered indexed source with specific
component names and candidate controller-audio symbols. It found public
update containers and client code. Unindexed artifacts and different
names fall outside that result.
[Run index and original source provenance](index.json)

The FE and byte-65 findings in this repository come from controlled
changes and observations on the Steam Deck rig. The sealed sender uses
those results without changing the controller firmware.
[Feedback evidence](FEEDBACK.md) · [Physical playback comparisons](README.md) · [Related projects](PRIOR-ART.md)
