# Low-latency Bluetooth audio for DualSense Edge on Steam Deck

**Plug wired headphones into your DualSense Edge and play wirelessly from your Steam Deck.**

An **experimental Linux audio sender for Steam Deck**, built on the
community's reverse-engineered DualSense protocol. It combines carefully
timed packet delivery, independent PipeWire scheduling, and timing
correction based on controller feedback to keep playback delay low.
It uses the Deck's built-in Bluetooth and stock controller firmware.

This fork starts from GeorgLegato's LinuxAudio4Dualsense5 and builds on
work by SAxense, DS5_Bridge, DS5Dongle and other contributors.
[Upstream project](https://github.com/GeorgLegato/LinuxAudio4Dualsense5) · [Community credits](#earlier-work-and-related-projects)

**Check your controller first.** This release supports the **DualSense
Edge**. If you own a regular DualSense and like experimenting with code,
there's already an upstream headphone implementation you can start from.
[Try a standard DualSense port](#experimenting-with-a-standard-dualsense) · [Compatibility](docs/COMPATIBILITY.md)

## Install and play

1. Download the `.tar.gz` archive and `.sha256` checksum from the release's
   **Assets**. [v0.0.1 downloads](https://github.com/cfviotti/LinuxAudio4Dualsense5-LowLatency/releases/tag/v0.0.1) · [Verify and extract the package](docs/INSTALL.md#install-the-package)
2. Switch to Desktop Mode, open Konsole in the extracted folder, and
   run the installer. The default needs no administrator password.

   ```sh
   python3 -B install.py install
   ```

3. Pair **DualSense Edge Wireless Controller** in SteamOS Bluetooth settings
   and plug your headphones into the controller. In Gaming Mode, go to **Steam → Settings → Audio**
   and choose **DualSense Edge headphones (BT-LL)** as the output. It appears
   when the app detects the headphones.

You can play without opening the dashboard or connecting a Windows PC.

### Other install choices

- **Try the lowest-delay setup that passed two long tests.** Run
  `python3 -B install.py install --profile fe24-scan-hold`. The installer
  asks for your administrator password once. Other Classic Bluetooth
  devices may take longer to connect to the Deck while you use the Edge
  headphones. [What the helper changes](docs/RADIO.md)
- **Try lower delay without an administrator password.** Run
  `python3 -B install.py install --profile fe24-normal`. One long test
  flagged possible audio cuts with this option.
- **Switch back to the default.** Run
  `python3 -B install.py install --profile fe29` on an existing install.
  [Updates and removal](docs/INSTALL.md)

I vibe-coded this in my free time so I could stream PC games to my Deck
on the couch without noticing headphone delay. I'm sharing the software
and research so people and coding agents can reproduce the results and
use them in projects they maintain. I don't plan to actively maintain
this fork.

## How to read the measurements

In two eight-minute development tests with the optional Bluetooth helper,
the Edge headphone jack was **4.75–4.88 ms behind the Deck's wired jack
at p90**, with zero detected interruptions. P90 means about 90% of the
measured windows were at or below that much extra delay.

| Setup | Extra delay over the Deck jack at p90 | What happened in the eight-minute tests |
| --- | ---: | --- |
| Default without `sudo` (FE29) | 9.88 ms | One clean run. The repeat stopped early. |
| With the optional helper (FE24) | 4.75–4.88 ms | No detected cuts or unresolved windows in two runs. |
| Lower delay without `sudo` (FE24) | 5.62 ms | One run flagged four suspected interruptions and four unresolved windows. |

A single Windows stereo Line In recorded a known signal from both
physical jacks on the same clock. The analysis matched the signals
and measured how far the Edge trailed the Deck. Individual jack
timings include an uncalibrated offset from the recording setup. The
paired result describes the difference between jacks, with no direct
comparison to PS5, aptX Low Latency or button-to-ear timing.
[Capture and scoring method](research/CAPTURE-FORMAT.md) · [Wiring and automation](research/RIG.md)

The helper pauses Classic Bluetooth page scanning while the headset is
plugged into the Edge and the Edge output is selected. It restores the
original scan policy when you unplug, switch outputs or disconnect.
A shorter test on the same sender found similar delay with and without
the helper. The eight-minute runs are the stronger reason to consider it
for continuity. [Scan behavior and measurements](docs/RADIO.md)

- **Upstream baseline.** In a separate 30-second comparison, the upstream
  sender with only Edge detection added measured **47.62 ms median /
  50.00 ms p90** behind the Deck jack with ordinary scanning.
  [Baseline results](research/README.md) · [Comparison setup](research/HISTORY.md#4-qualification-and-its-limits)
- **The exact v0.0.1 download.** The packaged sender detected the plugged-in
  Edge and played through its jack. Separate 30-second probes measured
  **7.00 ms p90** for FE29 with normal scanning and **6.62 ms p90** for
  FE24 with the hold. Both had zero detected interruption clusters.
  The fresh-account check verified installation and startup. First
  pairing on a factory-clean Deck remains unverified.
  [Release results](https://github.com/cfviotti/LinuxAudio4Dualsense5-LowLatency/releases/tag/v0.0.1)
- **Game and streaming checks.** Earlier packages ran the same paired
  probe before, during and after local Sonic Mania and a Windows
  Resident Evil 4 stream. Those checks tested how game activity affected
  the audio path, with game audio muted during each probe.
  [Local Sonic Mania results](research/HISTORY.md#local-sonic-mania-with-the-scan-hold) · [Remote Play results](research/HISTORY.md#windows-remote-play-in-gaming-mode)

## How it works

The Deck compresses stereo audio with Opus and sends it inside Sony's
Bluetooth HID reports, the controller's own packet format. The stock
controller decodes the audio and plays it through its analog jack.

```text
Game or Remote Play client → PipeWire stereo audio → LowLatency sender
    → Opus in Bluetooth HID reports → DualSense Edge → headphone jack
```

**What FE24 means.** The number is the decimal value of an outgoing
control byte. The compact report has a fixed `0xFE` control mask at
zero-based byte 4. FE24 sets byte 9 to 24 decimal (`0x18`), with the
neighboring byte 8 set to 32. Community projects describe related
settings as buffer length. In our tests, lower values could reduce
delay at the cost of interruptions. The firmware's exact meaning and
units remain unknown. [Packet construction](lowlatency/sender/final_fe24.c#L1029-L1043) · [FE control tests](research/HISTORY.md#2-same-clock-measurements-and-the-fe-control) · [Adjacent-byte tests](research/PREFIX-ASSAY.md)

**Why 512 frames become 480 samples.** The sender takes roughly 10.67 ms
of 48 kHz input and resamples it to one 480-sample-per-channel Opus
frame. This cadence and conversion came from upstream. When the fork
tried feeding 480 unconverted samples at a nominal 10 ms cadence, the
Edge played the test tones at 93.75% of the expected pitch. The result
shows why the conversion matters and leaves the controller's internal
clock design open. [Upstream timing and code](lowlatency/sender/README.md) · [Pitch and short-frame tests](research/SHORT-FRAMES.md)

### What the fork changed to keep the delay low

Lower settings could make the Edge play sooner, but audio sometimes
cut out or settled into a slower state. Some FE20 and FE21 runs even
beat the wired jack to the recorder. The same settings produced cuts
on other starts. FE23 had a cut nearly six minutes into one test, long
after a quick check would have passed. Some 5 ms Opus variants encoded
correctly on the host but played incorrectly at the Edge jack.
[Rejected candidates](research/FAILED-CANDIDATES.md) · [Eight-minute comparison](research/HISTORY.md#3-lower-delay-and-game-callback-isolation) · [Short-frame results](research/SHORT-FRAMES.md)

- **Give the Edge a stable schedule.** A game could make a shared
  PipeWire graph switch from 512-frame to 256-frame callbacks. Returning
  to 512 could leave an older half-block in the sender and the audio
  several milliseconds later. The Edge now has its own 512-frame timer.
  The sender checks the actual callback size and how it accounts for
  partial blocks. [Frame recovery tests](research/FRAME-RECOVERY.md)
- **Use a compact headphone report and pace writes.** The headphone path
  sends a 270-byte `0x34` report in place of the upstream 398-byte
  `0x36` report. It carries 200 bytes of Opus in restricted low-delay
  mode. A worker handles resampling, encoding and HID writes outside
  the PipeWire callback.
  The sender follows the source blocks to keep its Bluetooth writes evenly spaced.
  The measurements cover these changes in combination. [Sender and recipe](lowlatency/sender/README.md)
- **Start cleanly and correct slow drift.** A startup reset clears
  queued work and resets the encoder. During playback, the sender uses
  a separate field, **byte 65 from incoming controller reports**, to
  make small adjustments to its timer. On one held-out start, averaging
  this byte predicted the paired delay with about 0.28 ms
  p90 absolute error, versus 2.25 ms for a constant predictor. That
  established a useful signal under those test conditions. Its firmware
  meaning remains open. [Feedback experiments and replay](research/FEEDBACK.md)

## Earlier work and related projects

This fork builds directly on GeorgLegato's LinuxAudio4Dualsense5.
The upstream project credits SAxense for the Bluetooth HID haptics
lead and learned its Opus framing and 512-to-480 timing from DS5_Bridge,
which descends from DS5Dongle. The fork focuses on keeping the Edge
headphone path at low delay and checking it at the physical jack.
[Upstream credits](docs/UPSTREAM.md#how-this-was-built-and-credits) · [SAxense](https://github.com/egormanga/SAxense) · [DS5_Bridge](https://github.com/SundayMoments/DS5_Bridge) · [DS5Dongle](https://github.com/awalol/DS5Dongle)

Related projects have reported similar behavior under their own
test conditions. Their results use different outputs and references
from the Edge headphone measurements above.

- A **PadForge** contributor tested both the regular DualSense and Edge
  using the controller speaker. Lower buffer settings reduced the
  measured delay relative to desktop speakers, with frequent dropouts
  at the lowest tabulated setting. [PadForge speaker experiment](https://github.com/hifihedgehog/PadForge/discussions/311)
- **Decky DualSense Wired** observed incoming byte 65 changing with
  playback and reported a steadier stream near 93.75 reports per second.
  Its interpretation of the byte as buffer fill is a useful lead.
  [Decky protocol findings](https://github.com/mrFunkill/decky-dualsense-wired/blob/main/research/FINDINGS.md)
- **DS5Dongle** users reported trouble at low buffer settings after
  switching to two audio frames per packet. The maintainer added a
  single-packet option. The reports describe stability and provide
  no calibrated latency result. [DS5Dongle batching report](https://github.com/awalol/DS5Dongle/issues/252)

**DualSense Neo** exposes controller audio through PipeWire, and **vDS**
presents a virtual USB controller backed by Bluetooth. Both helped
inform the investigation. [DualSense Neo](https://github.com/forgerpl/dualsense-neo) · [vDS](https://github.com/hurryman2212/vds) · [Prior art and comparison limits](research/PRIOR-ART.md)

### Experimenting with a standard DualSense

Have the regular PS5 controller and want to help? Upstream LinuxAudio4Dualsense5
already documents stereo Bluetooth playback through its headphone jack.
That gives you a working path to compare against while you try changes
in this fork. You can try the first checks with just your Steam Deck,
controller, and headphones. [Upstream headphone setup](docs/UPSTREAM.md)

1. **Start with detection.** The service looks for the Edge's Bluetooth ID
   (`054C:0DF2`). Upstream matches the standard DualSense (`054C:0CE6`).
   Try recognizing the standard model in a local build, then check what
   its jack status and supported Bluetooth audio reports actually show.
   [Device discovery](lowlatency/edge_audio/device.py) · [Jack and report checks](lowlatency/edge_audio/service.py)
2. **Start with a listening test.** Use upstream's headphone path as the
   starting point. Play a clip with distinct left and right sounds, then
   try unplugging the headphones, reconnecting the controller, and playing
   a game. If stereo playback holds up, try the timing changes one at a
   time. Check the compact audio report and byte-65 feedback on the
   standard controller before carrying over the Edge recipe.
   [Upstream sender](src/ds5_membrane_sink.c) · [Low-latency sender](lowlatency/sender/README.md) · [Build from source](docs/BUILD.md)
3. **Share what you hear.** The controller model, firmware version, and
   what worked or cut out at the jack are enough for a useful first
   report. If a familiar game's audio feels earlier or later, describe
   that as a listening impression.

## Tuning and research tools

Open **DualSense Edge Audio** from the Desktop Mode app menu to see the
saved profile, what the running sender confirms, and the output SteamOS
selected. The panel is a research tool with a learning curve. It has
saved recipes, packet timing, batch tests and a live chart for both
jacks when the Windows capture rig is connected. Speaker, microphone,
bass vibration, LEDs and spectrum are optional experiments with their
own hardware checks. [Tuning guide](docs/TUNING.md) · [Automation and sweeps](docs/AUTOMATION.md) · [Optional audio evidence](research/OPTIONAL-AUDIO.md)

- Follow the investigation from the first listening tests to the
  packaged sender. [Research timeline](research/HISTORY.md)
- Recreate the probe, inspect a saved interruption, or see how the DIY
  harness and controller wake automation were set up. [Replay and examples](research/README.md#reproduce-the-probe-and-inspect-an-example) · [Rig setup](research/RIG.md)
- Trace individual runs to their method and source revision.
  [Run index](research/index.json) · [Historical source](research/archive/README.md) · [Build from source](docs/BUILD.md)

This fork retains upstream's Git history and AGPL-3.0 license.
[Original project](https://github.com/GeorgLegato/LinuxAudio4Dualsense5) · [License](LICENSE)
