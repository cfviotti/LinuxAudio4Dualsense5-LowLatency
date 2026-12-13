# Steam Deck setup

Download the x86-64 package and its SHA-256 checksum from GitHub.
[Releases](https://github.com/cfviotti/LinuxAudio4Dualsense5-LowLatency/releases) · [Build from source](BUILD.md)

## Choose how to run playback

| Option | What to expect |
| --- | --- |
| **1. FE29 · default without `sudo`** | **9.88 ms p90 over wired** in one clean eight-minute run. The repeat stopped early after a sender timing error. [FE29 results](RADIO.md#fe29-with-normal-scanning) |
| **2. FE24 · lowest verified delay with clean runs** | **4.75–4.88 ms p90 over wired**, with zero detected interruptions in two eight-minute runs. The installer sets up a scoped helper with `sudo` once. Incoming Classic Bluetooth connections may take longer while the pause is active. [Setup and measurements](RADIO.md) |
| **3. FE24 · lower delay without `sudo`** | **5.62 ms p90 over wired**, with four suspected interruptions in one eight-minute run. Choose this if you want to try the lower delay with ordinary scanning. [FE24 results](RADIO.md#what-fe24-measurements-support) |

These are measurements on the research Deck relative to its wired jack. All
three options install a ready-to-use profile from the terminal.

## Install the package

Put the archive and its `.sha256` file in the same directory. Open a
terminal there and verify the archive.

```sh
sha256sum -c dualsense-edge-lowlatency-x86_64.tar.gz.sha256
```

Extract the verified archive in a regular SteamOS user terminal.

```sh
tar -xzf dualsense-edge-lowlatency-x86_64.tar.gz
cd dualsense-edge-lowlatency
```

Run the read-only check first if you want to see readiness and optional
recorder dependencies before installing.

```sh
python3 -B install.py check
```

The check verifies package files, x86-64 playback senders, their recorded
libraries and glibc requirement, and access to the session sound server and
user service manager. It uses the same SteamOS Python as the service and
checks libraries with loader overrides cleared. It works before pairing.
The recorder has its own probe binary, libraries and SSH tools.
The check reports missing recorder
requirements separately. The installer repeats the playback checks before
staging files or switching the service. If extracting the archive lost
execute permissions, extract it again on the Deck before installing.
When LowLatency is stopped or absent, the check also looks for another
program using the panel's local port 43131. Close that program before
retrying. A running LowLatency service already uses this port.

Run **one** command from the extracted package:

| Choose | Command |
| --- | --- |
| FE29 without `sudo` | `python3 -B install.py install --profile fe29` |
| FE24 with the scan helper | `python3 -B install.py install --profile fe24-scan-hold` |
| FE24 without the helper | `python3 -B install.py install --profile fe24-normal` |

`python3 -B install.py install` selects FE29 on an empty account. On an
existing install, it keeps the saved profile. To switch later, run the
command with the profile you want. This replaces the active settings and
restarts the player. Saved entries in **My recipes** are kept. The scan-hold
choice requests the pause each time the player starts. The other choices
leave scanning to SteamOS. The in-panel switch applies for the current
session.

Pair and connect a DualSense Edge over Bluetooth in SteamOS. Plug your headphones into the
controller and choose **DualSense Edge headphones (BT-LL)** as your
audio output. Pairing may happen before or after installation. The
service waits for one connected Edge with headphones and publishes a
selectable PipeWire output. SteamOS manages the default audio route and
exposes the controller's native USB audio separately when connected by cable.
On the prepared Deck, the draft installed and waited with the existing
Edge disconnected. The headphone output appeared when that Edge
reconnected. First pairing on clean SteamOS remains unverified.
[Installation observations](../research/HISTORY.md#installation-with-a-disconnected-edge)

Open **DualSense Edge Audio** from the Desktop Mode application menu.
It opens the Deck’s browser at <http://127.0.0.1:43131/>. You can also enter
that address directly. The launcher lives in your user applications
directory. Update and rollback keep the packaged launcher in sync with
the active version. Uninstall removes it if its contents still match a
verified installed version. Setup keeps any launcher you edit yourself.
[Desktop entry specification](https://specifications.freedesktop.org/desktop-entry/latest/recognized-keys.html)
**Playback** shows the saved profile, the running sender, the controller's
headset-jack report and the default output that SteamOS reports. When the
selected profile creates an output, Playback shows its name as it appears
in the audio menu. The full **Settings readback** table follows the
current sender in both Playback and Tuning. Use **Bluetooth controller** if
you have more than one connected Edge. The service remembers your
choice and waits for that controller. **Automatic** starts audio when
exactly one Edge is connected. Each choice uses the same SteamOS output
name. Switching controllers briefly interrupts playback.
If Bluetooth discovery briefly becomes unavailable, Playback shows
**Incomplete · checking again**. An open headset stream can keep playing
while SteamOS confirms the connection. The service queries BlueZ only when
Linux exposes a Bluetooth Edge. It verifies adapter ownership and connection
state from the same device-property reply before opening a new sender.
[BlueZ device properties](https://github.com/bluez/bluez/blob/master/doc/org.bluez.Device.rst) ·
[D-Bus property replies](https://dbus.freedesktop.org/doc/dbus-specification.html#standard-interfaces-properties)

**Startup reset** shows whether the sender has finished its automatic
re-prime. The output can be visible in SteamOS before the sender has
received playback, seen the expected 512-frame callbacks and confirmed
that it resumed. This is sender feedback. Use Harness to measure the
audio at the jack.

If a sent reset stays unconfirmed, the panel shows **No reset confirmation
yet** after about three seconds. The player keeps listening for that reset's
acknowledgment. You can choose **Restart sender** in Diagnostics to try
again when the recorder is idle.

If a new profile fails to start, the service can restore the last
profile it confirmed for this controller on the same Bluetooth adapter.
It keeps that fallback across reconnects during the same service session.
Playback reports the restoration so you can see which settings returned.

**Sender readback** distinguishes a stopped sender, stale telemetry, and
a live sender with no writes in its latest reporting window. The startup
reset records the result for that sender's launch. A live update from the
sender measures host activity. Use Harness to check the analog jack.

If the Edge is connected and Playback says **Waiting for jack report**,
wake the controller and check that the headphone plug is fully seated.
If the output is available and SteamOS uses another default, select
**DualSense Edge headphones (BT-LL)** again in the audio menu. If the
panel says it cannot read the Edge’s audio capabilities after a reconnect,
turn the controller off and on and check the panel again.

If Playback says SteamOS denied access to the Edge audio device,
reconnect the controller in SteamOS Bluetooth settings from your logged-in
Deck session. The service checks again for access. This check happens
after Bluetooth connects, so the package's read-only check can succeed
before a controller is present. On the SteamOS 3.10.1 research Deck,
Valve's packaged device rules granted read and write access to the
active local session. The installer adds no device-access rule.

**Tuning** lets you load, modify
and export a compact headphone profile. **Restore tested FE24**
selects the full reference configuration. The regular Deck volume
controls remain available for everyday level changes. See the
[tuning guide](TUNING.md) for the editable settings and their apply behavior.

Use `python3 -B install.py status` for a shareable summary of the
service state, automatic start and pending installer recovery. It uses
systemd's state fields. Playback is checked separately in the control
panel. Run
`python3 -B install.py update` from a new extracted package.
Run `python3 -B install.py rollback` to select the last installed
version, or `python3 -B install.py uninstall` to remove the program.
The active profile and **My recipes** are kept in the SteamOS user's
configuration directory for reinstall. During an update the installer waits
for the new control panel to start. If startup fails, it restores the
previous package, service file, and prior running and boot-start settings.
If the installer process was interrupted and `status` shows a pending
activation, run `python3 -B install.py recover` from the extracted package
before retrying. Recovery returns to the install state before the attempt and
keeps saved recipes. On a first install, it removes the partial activation.
While recovery is pending, `status` exits unsuccessfully even when
systemd reports a running service. If the upstream Bluetooth service
becomes active or enabled during an update, recovery can restore the
LowLatency files and wait to re-enable or start the old service. The
installer reports the conflict. Resolve it using the existing-install
section below, then retry `recover`.
If uninstall was interrupted, run uninstall again from the extracted package
to finish removing the remaining verified files.
Confirm playback after connecting an Edge and headset. [Build details](BUILD.md)

The installer checks the service file, launch command and service type that
systemd resolves for LowLatency. Setup stops if another service, alias,
mask or launch override conflicts with the packaged service. To inspect
active overrides, run `systemctl --user cat dualsense-edge-lowlatency.service`.
[Systemd service files and overrides](https://www.freedesktop.org/software/systemd/man/257/systemd.unit.html#Description)

If the panel reports that the old sender could not stop, it won't open
a second stream. Restart the LowLatency user service from the Deck with
`systemctl --user restart dualsense-edge-lowlatency.service`. This won't
change the saved profile.

The installer targets the normal SteamOS user account. It uses stock
HID access, PipeWire, BlueZ and the user's systemd session. FE29 and
FE24 with normal scanning leave Bluetooth scanning under system control.

Playback checks that the selectable Edge output belongs to the current
sender. If SteamOS cannot report outputs, the panel shows that it is
checking. If two successful checks find that the output disappeared, the
player reopens its sender with the current recipe. It leaves route and
default-output decisions to SteamOS. This uses a per-stream property read
through PipeWire's PulseAudio compatibility server. [PipeWire stream properties](https://docs.pipewire.org/page_man_pipewire_1.html) · [Sink property export](https://github.com/PipeWire/pipewire/blob/master/src/modules/module-protocol-pulse/pulse-server.c#L3467)

**Diagnostics → Classic Bluetooth page scan** reports the built-in adapter's
actual scan state when SteamOS exposes it. An optional Deck-only helper lets
you pause page scan for a selected Edge headset. Everyday installation and
playback require no helper. [Scan setup, removal and evidence](RADIO.md)

The optional playback lab enables the controller speaker, audio-driven bass
vibration, reactive LEDs, spectrum and an experimental controller microphone.
Speaker, bass and mic can switch to the larger Bluetooth report. The mode
change is shown before applying. Bass level, cutoff and gain can update
during playback when bass is active. The diagnostics panel reports the host's
measured audio and its outgoing vibration signal. Physical motor movement
needs its own check.

When the microphone is enabled and its input appears, select **DualSense
Edge microphone (BT lab)** in SteamOS or in the app that should use it.
Enabling the feature does not change the default input. The Microphone card
shows source availability, decoded frames and recent signal level separately,
even when Spectrum is off. A decoded frame does not prove that the app
received it. In an earlier mic trial Steam disconnected the controller, so
microphone compatibility remains open. Restore the tested profile to go
back to the qualified headphone configuration.
[Feature evidence](COMPATIBILITY.md)

Set up the optional Windows recorder in **Harness** using the Deck's SSH
alias and the Windows Line In name. Select the Edge Bluetooth or native
USB probe output in Harness to measure it with the separate capture rig.
You can also follow the current SteamOS output. [Recorder guide](../research/RECORDER.md)

## Open the panel from another computer

If you already have SSH access to the Deck, open PowerShell or a terminal
on the computer where you want to use the panel. Replace
`deck@steamdeck.local` with the user and address you normally use to reach
your Deck.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:43131:127.0.0.1:43131 deck@steamdeck.local
```

Keep that terminal open and visit <http://127.0.0.1:43131/> on the same
computer. Keep port `43131` on both sides because the panel expects that
address. Close the tunnel with Ctrl+C. Playback continues on the Deck.

## Saved profile recovery

Setup checks your saved profile with the version you are about to install
or restore. A damaged file or a profile saved by a newer version may fail
that check. The file stays in `~/.config/dualsense-edge-lowlatency/profile.json`,
or the equivalent under `XDG_CONFIG_HOME`.

To start with FE24, move `profile.json` to a new backup name in the same
directory before retrying. Keep the backup so you can import it from a
version that supports its format. The named recipes and recorder setup
have separate files and can stay in place.

## Existing Bluetooth audio install

Use one Bluetooth audio sender at a time. The package check, install,
update and rollback stop before activation if the upstream Bluetooth
unit is running, enabled for automatic start, or has a job waiting in
systemd. The installer keeps the upstream files and settings in your home
directory. If systemd cannot confirm that the upstream unit is absent or
stopped and disabled, setup stops. If LowLatency activation had already
begun, setup attempts to restore its prior service state after verifying
the upstream service is inactive. Inspect the upstream unit's `LoadState`,
`ActiveState`, `UnitFileState` and `Job` using `systemctl --user show ds5-membrane-sink.service`.
[Systemd unit states and jobs](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.systemd1.html)

To switch from the upstream Bluetooth service, run this as your
SteamOS user before installing LowLatency.

```sh
systemctl --user disable --now ds5-membrane-sink.service
```

To switch back, disable LowLatency and start the existing upstream unit.

```sh
systemctl --user disable --now dualsense-edge-lowlatency.service
systemctl --user enable --now ds5-membrane-sink.service
```

If you launched a research sender by hand or use a differently named
service, stop it using its own controls. If Playback is waiting for the
controller lock, it checks again after you stop the research sender. When
Playback reports that a previous sender requires cleanup, use the
research install's recovery procedure. Keep its existing configuration
for switching back. [Research picker migration](MIGRATION.md)
