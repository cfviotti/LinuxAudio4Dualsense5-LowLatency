# Tune the DualSense Edge audio path

Open **Tuning** and choose **Compact tuning lab**. The controls below
start from the named FE24 recipe. The current setup and readback panels
show the saved recipe, the requested recipe of the running sender, and
measurements reported by that sender.

| Control | Scope |
|---|---|
| FE byte, compact byte 8 and headphone gain | Set when the compact sender starts. FE and byte 8 are controller report values with empirical effects. |
| Opus mode | Selects restricted low delay or audio encoding. The sender can change encoders during playback. |
| Packet timing | Choose cadence relative to the incoming source block, or enforce a fixed minimum spacing between writes. Switching timing policy restarts audio. |
| Phase margin and worker polling | Apply in phase pacing mode. Polling at 250 µs occurs close to the expected source block. The worker uses a 1,000 µs interval outside that region. |
| Fixed minimum spacing | Applies in fixed spacing mode. A value of zero leaves that pacing gate disabled. |
| Feedback | Use adaptive byte-65 correction or choose a fixed trim in the recorded experimental range. The diagnostic value is the active host rate correction. |
| Sender telemetry interval | Controls how often the sender publishes timing and packet statistics. The chart's screen refresh is independent. |
| Re-prime sender | Requests a bounded queue and encoder re-prime from the active sender. The acknowledgment counter shows whether the sender resumed. Expect a brief interruption. |

The sender retains the Edge-only 512-frame schedule and 512-to-480
sample conversion. Its format is compact report 0x34. The optional
playback and mic lab has different report requirements. Profiles verify
their mode and the settings available to it before applying. Exports
include the full recipe and schema version.

**Restore tested FE24** selects the exact reference recipe. Sweeps keep
their profiles in memory while the saved player profile remains on
disk. Use the measured jack chart and interruption evidence to judge
an experiment. Sender telemetry measures host activity and does not
establish Bluetooth delivery or jack continuity. [Recorder setup](../research/RECORDER.md)
