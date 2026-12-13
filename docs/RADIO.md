# Classic Bluetooth page scan experiment

The measurement harness can record the programmed scan interval and
window before an onboard Bluetooth probe. This read needs no helper or
policy change. Results appear in the capture details and exports when
SteamOS provides the values. The separate on/off readback continues
during capture. [Measurement fields](../research/CAPTURE-FORMAT.md)

Page scan lets other Classic Bluetooth devices initiate a connection to the
Deck. A pause may delay those connections. On the tested Deck it leaves the
current Edge connection available. Normal playback delegates radio policy to
SteamOS. The optional hold uses the built-in UART adapter. It leaves
Wi-Fi, LE discovery, pairing and the saved BlueZ configuration alone.

## Set up the optional helper

From an extracted release, `python3 -B install.py install --profile fe24-scan-hold`
sets up the helper and makes FE24 with the hold your startup choice. The
installer asks for administrator permission if the helper is missing. A
hold request waits for a connected Edge, a plugged-in jack, and the Edge
headphone output to be selected in SteamOS.

If you only want to install the helper for use in Diagnostics, run this
command. In a source checkout the script is under `lowlatency/radio/`.

```sh
bash radio/install_scan_hold_access.sh --install
```

This prompts for the Deck administrator password. It installs two fixed,
root-owned files under `/etc`, `edge-audio-scan-hold` and
`sudoers.d/zz-edge-audio-scan-hold`. They allow the `deck` account to verify,
start or stop the one bounded scan-hold unit. Helper logs are saved under the
Deck user's `~/.local/state/edge-audio/admin/` by default. The player checks
the installed helper's exact contents and uses noninteractive authorization.

For a temporary change, use **Diagnostics → Classic Bluetooth page scan**. The
adapter readback and its timestamp tell you whether page scan is physically
on or off. The experiment can be requested while it waits for the paired Edge
to connect, its 3.5 mm jack to be plugged in, and its headphone output to be
selected in SteamOS. It can hold while a game is silent. The hold requires the
reviewed 2048/18-slot Classic scan baseline and reports when the adapter
differs. The player's normal harness can measure while a hold is active.
An external capture holding the shared rig lock takes precedence. The hold
checks that the selected output belongs to the current LowLatency sender.

Turn the experiment off for the session, select a different output, unplug the Edge jack or
disconnect the controller to end the hold. The system unit restores the
original scan policy when the session ends. It also has a 520-second maximum
runtime if its connection to the player is lost. Long sessions can include a
lease renewal, which restores and then reacquires the hold. Use the actual
readback to interpret captures across that interval.
Restarting the audio sender also ends its hold. If the experiment is still
enabled, the replacement sender can acquire a new hold after restoration
has been confirmed and its own output is selected.

Before starting a hold, the player records the current adapter state for
the SteamOS user session. If the player is interrupted, the next start
waits for the previous hold to finish and checks the original state before
allowing another pause. Diagnostics keeps the adapter readback visible and
shows the last confirmed restoration time. Normal audio can start while
the radio check is pending.

To remove the optional system files, first select a normal-scanning profile
with the installer and wait for the adapter readback to show the restored
state. Then run the removal command from the extracted release.

```sh
bash radio/install_scan_hold_access.sh --remove
```

The removal checks that the files still match this helper. The ordinary
player installer and uninstaller manage the user's files and service. They
leave this separately installed system helper in place.

The fixed privileged helper is byte-for-byte the research helper recorded
in private revision `ff31149ac167f2eba55d104580cdf12a6934f078`. The release
adds lifecycle management around it and an explicit removal action. The
caller verifies the adapter flags, sysfs path, saved policy and BlueZ
management settings on restoration.

## What FE24 measurements support

One continuous physical FE24 capture switched **held → ordinary → held** on
the same sender and route. Each scored segment was 84 seconds. The paired
Edge-over-Deck p90 was **7.00 → 6.88 → 6.50 ms**. The slow swing stayed around
**4.1–4.3 ms**. The 280-second capture was clean across both switches. This
comparison did not establish a latency or drift benefit from holding page
scan.

The packaged `814c4cb` player later completed 480 scored seconds while
the optional scan hold stayed active. The Edge measured 4.50 ms median
and 4.88 ms p90 behind wired, with zero detected cuts and unresolved
windows. The adapter returned to its recorded normal scan settings after
that run. A separate normal-scan start with the same archive measured
4.62 ms median and 5.62 ms p90, with four suspected interruptions and
four unresolved windows.

Archive `5b521d7` repeated the held-scan test at **4.50 ms median
and 4.75 ms p90**, with zero detected cuts and unresolved windows in
480 scored seconds. In a separate recording on the same sender
stream, the player restored scanning, acquired a new hold and
restored scanning again when playback left the Edge output. The
57 scored seconds around that renewal had zero detected cuts and
unresolved windows. These checks cover one Deck and one renewal.
[Historical bracket method](../research/SYSTEM-POLICY.md#the-physical-scan-bracket) · [Release archive result](../research/examples/fe24-held-release-result.json)

### FE29 with normal scanning

The FE29 recipe used by the installer completed one 480-second run with normal scanning at
9.62 ms median and 9.88 ms p90 over wired, with zero detected cuts.
In the repeat, the sender stopped after waking too late for a playback
deadline. The capture ended after about 25 seconds, so repeatability
remains open. The reason for the late wake is unknown.
