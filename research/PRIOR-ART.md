# Prior art and comparison boundaries

| Source | Relevance |
|---|---|
| [LinuxAudio4Dualsense5](https://github.com/GeorgLegato/LinuxAudio4Dualsense5/tree/54c543ad78e17dd957d71051a5950327c09bb499) | The upstream Linux sender supplies the PipeWire sink and Opus audio path. The revision used for this work documents the 512-to-480 resampling convention. |
| [DualSense Neo](https://github.com/forgerpl/dualsense-neo/blob/main/SPEC.md) | The protocol notes describe jack recordings, pitch checks and glitches. These are relevant examples of using physical playback rather than a host timing target to judge a sender. |
| [vDS](https://github.com/hurryman2212/vds) | Virtual USB plus a host bridge was another tested architecture. The early listening runs demonstrated output and exposed continuity issues. Its older public timing discussions describe separate software and hardware states. |
| [Decky DualSense Wired protocol notes](https://github.com/mrFunkill/decky-dualsense-wired/blob/main/research/FINDINGS.md) | A separate controller integration supplied leads about report scheduling and a status field that changed during playback. Its report interpretation did not establish exact Edge buffer depth. |
| [PadForge contributor comparison](https://github.com/hifihedgehog/PadForge/discussions/311) | A Windows speaker comparison reported lower measured delay and more cuts at lower parameter values. Its physical outputs and reference differ from the Deck headphone measurement. |
| [DS5Dongle](https://github.com/awalol/DS5Dongle) | A Pico-based bridge is relevant to cross-platform headset routing and radio architecture. The Steam Deck release runs on the built-in radio. |
| [ZerkSense5 benchmarks](https://github.com/florinp93/ZerkSense5#latency-and-jitter) | Its virtual controller timing measures a gamepad input pipeline. It cannot be used as a headphone latency figure. |

Sony's internal firmware and the exact semantics of the tuning fields
remain unverified. No matched comparison with a native PS5 headset path
or an aptX LL transmitter and receiver is part of this release evidence.
[Firmware and updater investigation](FIRMWARE-BOUNDARIES.md)
