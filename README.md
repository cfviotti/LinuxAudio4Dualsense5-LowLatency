# LinuxAudio4Dualsense5-LowLatency

I built this because I wanted to stream games from my PC to my Steam Deck
on the couch and use the headphone jack on my DualSense Edge without
hearing obvious audio delay. I vibe-coded it in my free time for my own
setup. In one eight-minute test with Classic Bluetooth page scanning
held off, the Edge jack was about **6 ms behind the Deck’s wired jack**.
I’m sharing the software and the investigation so people and coding
agents can reproduce the measurements, question the results and bring
useful changes to projects they maintain. I don’t plan to actively
maintain this fork.

Playback uses the Steam Deck’s built-in Bluetooth, a DualSense Edge, and
headphones plugged into the controller. The standard DualSense remains
untested in this fork. The fork retains the original project’s Git history
and AGPL license. The upstream sender was modified during November and
December 2026. [GeorgLegato’s LinuxAudio4Dualsense5](https://github.com/GeorgLegato/LinuxAudio4Dualsense5) · [Upstream README](docs/UPSTREAM.md) · [License](LICENSE) · [Compatibility](docs/COMPATIBILITY.md)

## Install and play

The first LowLatency download is pending verification on a clean Steam Deck.
To prepare a local candidate, start by building the package from this branch.
[Build from source](docs/BUILD.md)

1. Verify and extract the package. Run the installer once from your regular
   SteamOS account.
2. Pair your DualSense Edge in SteamOS and plug headphones into the Edge.
3. Choose **DualSense Edge headphones (BT-LL)** in the Gaming Mode audio
   menu. The service detects the headset jack and makes the output available.
   SteamOS owns the output selection.

The installer adds a user service and a **DualSense Edge Audio** launcher
in Desktop Mode. It stores the program and recipes in your home
directory. Install, update, rollback and uninstall run from the
regular account. SteamOS keeps its normal Bluetooth scanning policy by
default. The optional scan experiment uses a separate administrator step
and can delay new Classic Bluetooth connections during a pause.
[Installation, rollback and removal](docs/INSTALL.md) · [Bluetooth scan experiment](docs/RADIO.md)

## What changed from upstream

The fork inherits the original sender’s PipeWire input, Opus encoder and
Bluetooth HID transport. The FE24 profile uses compact report `0x34` and
the Edge’s jack status. A separate PipeWire driver gives the sender its
512-frame schedule even when a game requests a different size. The sender
converts each 512-frame input block to 480 samples for Opus and schedules
its Bluetooth writes against that stream.

That schedule addressed one source of extra delay after a game closed.
The final recipe also primes the stream at startup and uses the controller’s
input-report byte 65 to make small rate corrections. The exact firmware
meaning of that byte remains open. The changes run in the Deck sender and
its user service, which communicate with the stock Edge firmware.
[Sender implementation](lowlatency/sender/README.md) · [Frame recovery](research/FRAME-RECOVERY.md) · [Controller feedback](research/FEEDBACK.md)

## What we measured

Both jacks played a known probe that one Windows Line In recorded on
the same clock. The analysis matched the captured signals to the probe
and screened for interruptions on the Edge branch. The table includes
historical research builds and one packaged FE24 candidate. Full playback
qualification for the release remains open.

| Condition | Edge minus Deck median / p90 | Continuity |
|---|---:|---|
| FE24, page scan held off | **5.50 / 5.88 ms** | Zero detected cuts in 480 scored seconds |
| FE24 with ordinary scanning | **6.25 / 7.50 ms** | One detected interruption in 30 scored seconds |
| Packaged FE24 candidate, ordinary scanning | **5.00 / 6.38 ms** | Seven suspected Edge-only interruption clusters in 480 scored seconds. Continuity failed. |
| Upstream sender with only Edge identification added, ordinary scanning | **47.62 / 50.00 ms** | Zero detected cuts in the matched 30-second comparison |

P90 is the value that about 90% of measured windows were at or below.
The individual jack readings also include an uncalibrated offset from
the Windows capture setup. The paired difference is the clearest result
from this rig. Game input timing, the Remote Play network path, and direct
comparisons with PS5 or aptX LL remain outside these measurements.
[Full endurance readings](research/HISTORY.md#4-qualification-and-its-limits) · [Results and evidence](research/README.md) · [Capture method](research/CAPTURE-FORMAT.md)

## Advanced tuning and diagnostics

Open the local control panel on the Deck to see the selected profile,
attached controller and actual SteamOS output. Tuning shows the saved
recipe, the settings requested from the sender and confirmed readback
side by side. It marks changes that restart the sender. **Restore tested
FE24** switches to the reference recipe.

The panel is a lab tool. It includes host packet timing, re-prime and
restart controls, saved recipes, short sweeps and a live chart for both
jacks. The jack measurements require the separate Windows capture rig.
I focused on headphone latency. The speaker, bass vibration, LEDs,
spectrum and microphone are optional, and their compatibility checks
are tracked separately. [Tuning guide](docs/TUNING.md) · [Automation and sweeps](docs/AUTOMATION.md) · [Optional audio evidence](research/OPTIONAL-AUDIO.md)

## Explore the research

- Follow how the work moved from listening tests through Neo, vDS and
  LinuxAudio to the final FE24 sender. The history includes candidates
  that measured faster but had cuts. [Investigation history](research/HISTORY.md) · [Failed candidates](research/FAILED-CANDIDATES.md)
- Recreate the two-channel measurement or inspect a short saved dropout.
  The rig guide records the wiring, headphones used for pass-through and
  Fingerbot wake setup. [Wiring and automation](research/RIG.md) · [Offline replay and examples](research/README.md#reproduce-the-probe-and-inspect-an-example)
- Trace a result to its method and original source revision. The run index
  describes the evidence type and links to the reviewed source or summary.
  The broader archive review and recovery of the original wiring images are
  still open. [Machine-readable run index](research/index.json) · [Historical source](research/archive/README.md)
