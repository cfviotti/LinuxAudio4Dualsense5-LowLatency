# Move from the research picker to the release package

The local research picker combines several generations of sender builds.
Two presets with the same FE can differ in the packet format, clock,
startup behavior, gain and radio policy. Recreating a value in the new
**Compact tuning lab** applies that value to the documented lab sender.
A measurement from an older executable still belongs to that executable.

| Old picker workflow | Release path and verification status |
|---|---|
| Final FE24 Feedback 512 | **Restore tested FE24** selects the sealed source recipe. The `814c4cb` and `5b521d7` packages passed the eight-minute waveform check with the optional scan hold. [Packaged measurements](../research/HISTORY.md#4-qualification-and-its-limits) |
| Final FE24 Lab | **Compact tuning lab** edits the whole recipe. It adds codec, packet pacing, polling, clock trim and telemetry cadence. The UI reads the sender's submitted settings when playback supplies fresh report data. |
| Live and restart comparisons while editing | **Start a fresh sender on Apply** forces a new sender even for an edit that would normally update live. **Diagnostics → Restart sender** reopens the same recipe. The compact sender restarts for FE changes. |
| Packet timing and listening markers | Tuning shows actual sender windows next to the controls. Browser refresh is independent of the sender interval. Listening markers stay on the host timeline, and jack timing comes from the separate paired capture. [Tuning guide](TUNING.md#watch-a-change-while-you-tune) |
| Original, FE29 compact, FE23/24/25 timed, and earlier experimental presets | **Tuning → Historical profiles** exposes the archived picker entries and compatible release drafts. Reproduce timing only with the exact matching source, executable and capture conditions. [Historical picker catalog](../research/PROFILE-CATALOG.md) |
| Advanced speaker, bass, LEDs, spectrum and microphone | **Optional playback and mic lab** supplies these controls. Speaker, bass and microphone may use the larger report. Hardware validation and ordinary game haptics remain separate checks. |
| Live harness on the Bluetooth or USB jack | **Harness** runs one probe and draws separate Deck, Edge and paired-delay series. The release port uses the user-configured Windows Line In recorder. Revalidate timing with the new package before comparing old and new results. |
| Follow a standalone research capture | **Harness** and **Tuning** display recent readings from a compatible standalone recorder. Start, stop and full-run export stay with the process that started the capture. [Chart feed format](../research/CAPTURE-FORMAT.md#follow-standalone-captures) |
| Quick Scan, multi-setting tests and newest-first log | **Sweeps** applies transient Bluetooth headphone recipes, displays the current capture, and writes per-arm receipts to disk. Exact historical diagnostics used their own fixtures and still require source review. |
| Classic page scan hold and HCI diagnostics | Diagnostics shows readback and the optional page scan pause. SteamOS controls scan by default. The broader HCI traces and original comparisons remain research workflows. [Scan experiment](RADIO.md) · [Radio evidence](../research/SYSTEM-POLICY.md) |
| SteamOS output and normal controller input | Select **DualSense Edge headphones (BT-LL)** for controller audio. The user service monitors the jack and SteamOS owns the system output choice. Native USB remains a distinct device. |

Probe sound, level and scoring settings define a capture. Stop the
current run and begin a new one to change them. Each saved result keeps
its own probe and settings.

Keep the old build and its saved settings available while switching
senders. Use its own stop command for a research install or follow the
upstream unit handoff for an ordinary LinuxAudio installation.
[Existing-install instructions](INSTALL.md#existing-bluetooth-audio-install)

## Where the output name came from

The earlier **Edge Headphones (BT)** preset changed the executable's
display string and kept its internal routing name. It had a short
physical check after a service restart. The later **DualSense Edge
headphones (BT-LL)** name below came from the sender's launch
environment. [Earlier executable and checks](../research/archive/senders/README.md#reconstruct-the-label-only-fe24-candidate)

The historical service set PipeWire's node name, description, nickname
and media name through its launch environment. The change retained the
same sender executable. A private graph with fake HID checked 38
registered sender configurations and their Pulse-visible output names
without operating the controller.

On the research Deck, Gaming Mode displayed **DualSense Edge headphones
(BT-LL)** alongside Speakers and the separate native USB entry. The
qualified FE24 profile reported its private 512-frame driver. A silent
routing check linked both harness channels, changed the default sink's
volume and restored the previous Edge volume and mute. These observations
describe the historical installation. The draft package `9aed5ac` used
the same output name in its Gaming Mode Remote Play test with an existing
pairing. Clean first setup, physical controller input and Steam menu
audio still need verification. [Packaged Remote Play check](../research/HISTORY.md#windows-remote-play-in-gaming-mode)
[Historical service override](../research/archive/product/local_winner_setup/50-output-name.conf) ·
[Original records](../research/index.json)
