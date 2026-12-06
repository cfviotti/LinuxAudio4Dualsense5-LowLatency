# Bluetooth scan policy and permissions

For the separate historical HCI and UART timing observations, see
[Transport diagnostics](TRANSPORT-DIAGNOSTICS.md).

The standard SteamOS package is designed to leave Classic Bluetooth page
scanning under system control. The Deck on which the setup was audited
granted the logged-in user access to the Bluetooth Edge HID device with
its stock permission rules. The packaged sender still needs a clean
SteamOS install check.

## The physical scan bracket

A November 28 bracket on the fixed FE24 sender compared three consecutive
periods in one paired capture. The control held Classic page scanning
off, the middle arm restored ordinary scanning, and the last arm held it
off again. Paired median/p90 were **5.12/7.00 ms**, **5.00/6.88 ms** and
**4.38/6.50 ms**. This bracket showed less than a millisecond of difference
between adjacent results and did not establish an advantage from holding
scan off. The November 29 endurance pass itself used held scanning.

The bracket retained one sender, one frozen reference signal, 512-frame
callbacks and the same default route and Windows 48 kHz stereo ADC. No game
or synthetic frame-size client ran. Each arm used 335 fully timed pairs over
84 complete seconds, excluding the scan changes and an extra guard second
on each side. A separate 280-second scoring window covered both changes.
All 1,119 pairs in that window were clean. The relative two-second median
range stayed between 4.13 and 4.25 ms across the three conditions. The
absolute readings include the historical recording reference offset.
[Exact aggregate receipt and capture hashes](examples/fe24-scan-bracket-20261128.json)

To repeat the comparison, use the same wired and Bluetooth destinations
and one uninterrupted capture. Start with held scan confirmed. Release the
hold after about 94 seconds and reapply it after about 188 seconds. Log the
request and first matching hardware readback and exclude those transitions
from per-arm timing comparisons. Check continuity separately across both
switches. The historical receipt refers to private raw waveform and host
metadata. The [capture guide](CAPTURE-FORMAT.md) describes acquiring new data.

The lab used a narrowly scoped privileged helper to set the adapter
state and return to the initial policy at the end of a lease. During
physical validation, unplugging the jack restored ordinary page scan
while the Edge remained connected. Replugging resumed the held state
under the conditions of that experiment. Those host-global radio
settings can affect other Classic Bluetooth connections. The new player
package defaults to ordinary scanning and has no automatic admin setup.
[Optional helper setup and trade-offs](../docs/RADIO.md)

Earlier helper installation attempts failed on SteamOS policy details.
The first misread the expected modes on existing rule includes. The
second did not achieve the intended grant, because the general rule
evaluated after the scoped rule. Both attempts rolled back their own
files. These observations concern the test helper. The standard package
uses the user service and stock device permissions.
