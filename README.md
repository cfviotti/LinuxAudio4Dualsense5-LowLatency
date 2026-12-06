# LinuxAudio4Dualsense5-LowLatency

I built this because I wanted to stream games from my PC to my Steam Deck
on the couch and use the headphone jack on my DualSense Edge without
hearing obvious audio delay. I vibe-coded it in my free time for my own
setup. I’m sharing the software and the investigation so people can
reproduce the results and bring useful changes upstream. I don’t plan
to actively maintain the fork.

This is a fork of GeorgLegato's LinuxAudio4Dualsense5. It uses the Steam
Deck's built-in Bluetooth to send stereo Opus audio to the DualSense Edge
headphone jack. The original project, its credit and its other audio
paths are documented in the [upstream README](docs/UPSTREAM.md).

## Getting started

The player package is being prepared. The target is one user-level
installation. Pair the controller, plug headphones into the Edge, then
choose **DualSense Edge headphones (BT-LL)** in Gaming Mode.
[Installation guide](docs/INSTALL.md)

## What changed

The FE24 sender adds Edge jack detection and uses compact Bluetooth
audio reports. A dedicated 512-frame PipeWire driver isolates the
sender's callback size from game requests. Startup priming, send pacing
and a controller feedback signal help manage the audio queue. The
firmware meaning of the feedback field remains open.
[Sender source and build](lowlatency/sender/README.md) · [Frame recovery evidence](research/FRAME-RECOVERY.md)

The control panel gives playback, tuning and diagnostics their own
views. One action restores the tested recipe. In the tuning lab you can
adjust FE, gain, Opus mode, pacing and clock correction. The panel shows
which values you saved and which values the sender reports. It also
shows which changes take effect live and which restart the sender.
[Tuning guide](docs/TUNING.md)

## What we measured

On one tested Edge and Deck, FE24 added **5.50 ms median and 5.88 ms p90**
over the wired Deck jack, with zero detected cuts over eight minutes
when Bluetooth page scanning was held off. One shorter comparison with
ordinary scanning found an interruption at **6.25 ms median and 7.50 ms
p90**. The comparison with upstream, the native USB result and the
measurement limits are in the [research notes](research/README.md).

The intended distribution default leaves scanning under SteamOS
control. The package still needs clean-Deck and hardware checks.
[Compatibility and feature evidence](docs/COMPATIBILITY.md)
