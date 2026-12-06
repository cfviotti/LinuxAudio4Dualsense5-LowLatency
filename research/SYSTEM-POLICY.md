# Bluetooth scan policy and permissions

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

The lab used a narrowly scoped privileged helper to set the adapter
state and return to the initial policy at the end of a lease. During
physical validation, unplugging the jack restored ordinary page scan
while the Edge remained connected. Replugging resumed the held state
under the conditions of that experiment. Those host-global radio
settings can affect other Classic Bluetooth connections. The new player
package defaults to ordinary scanning and has no automatic admin setup.

Earlier helper installation attempts failed on SteamOS policy details.
The first misread the expected modes on existing rule includes. The
second did not achieve the intended grant, because the general rule
evaluated after the scoped rule. Both attempts rolled back their own
files. These observations concern the test helper. The standard package
uses the user service and stock device permissions.
