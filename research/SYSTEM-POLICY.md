# Bluetooth scan policy and permissions

For the separate historical HCI and UART timing observations, see
[Transport diagnostics](TRANSPORT-DIAGNOSTICS.md).

The standard SteamOS package is designed to leave Classic Bluetooth page
scanning under system control. The Deck on which the setup was audited
granted the logged-in user access to the Bluetooth Edge HID device with
its stock permission rules. The packaged sender still needs a clean
SteamOS install check.

## Earlier FE35 and FE33 trials

The November 26 trials used the Deck's built-in Bluetooth adapter and
the same-clock Windows Line In rig. With `FastConnectable` enabled, the
adapter reported a page scan interval of 256 slots (160 ms) and a
window of 18 slots (11.25 ms). CRC-valid controller input reached the
host in bursts with gaps that also recurred every 160 ms. With
`FastConnectable` disabled, page scanning continued at 2,048 slots
(1,280 ms) with the same 18-slot window. The host input gaps followed
that new interval. Ordinary Bluetooth discovery was already off.
[BlueZ setting](https://github.com/bluez/bluez/blob/5.87/src/main.conf#L57-L63)
· [Linux implementation](https://code.googlesource.com/linux/torvalds/linux/+/23eb7901811a06805ec7d6e766dd82f083d03204/net/bluetooth/hci_sync.c#3519)

| Historical sender and radio state | Verified duration | Edge minus Deck p90 | Continuity outcome |
| --- | ---: | ---: | --- |
| FE35, fast page scan, holdout | 484.50 s | 20.50 ms | Three Edge-only mute clusters in the first 480 s |
| FE35, standard page scan, independent starts | 484.50 s each | 18.38 and 18.50 ms | No detected Edge-only or unresolved events in either run |
| FE35, installed standard scan after adapter power cycle and reconnect | 58.00 s | 18.75 ms | No detected Edge-only or unresolved events |
| FE33, standard scan, incomplete run | 423.75 s longest span | 15.88 ms | Two 250 ms gaps in verified coverage after overlaps |
| FE33, standard scan, two independent qualifying starts | 484.50 s each | 16.00 ms each | No detected Edge-only or unresolved events in either run |

The long-run gate used the first 480 seconds of verified continuous
coverage and required distinct sender starts for each pair. The
earlier FE33 pair failed the gate even though both runs had timing
estimates below 18 ms. An offline review partially recovered the
missing waveform matches and found extra tonal energy in the Edge
branch. Its source remained open. A separate FE33 arm ended in a
Bluetooth disconnect. The slowdown and continuity results apply to
these historical senders and this adapter. The old persistent
configuration was checked by powering the adapter off and on, with
a full SteamOS reboot outside that check.

The FE35 host input trace offered a way to narrow the investigation.
The two exploratory recordings put all three first cut-source writes
in an 11–15 ms band before a host receive gap. The long holdout included
all three first cut-source writes within a band that covered 912 of
45,463 comparable writes. The endpoint is the start of a host receive
gap, and the cut's source write was matched by waveform. Those clocks
and the probe phase limit attribution of an exact analog cut to a
particular radio event.

The next test asked whether the sender could write early enough to
clear that band. For each consecutive report, the optimistic bound
took the later of encoder readiness or the earliest preceding write
plus 9.7 ms, capped at the actual write time. It allowed moving prior
writes and assumed advance knowledge of receiver gaps. In a new
physical readiness trace, zero of 32 risk-band writes could clear
the band with a 1 ms guard. The p90 calculated advance among those
writes was 4 µs. This rules out meaningful headroom for that specific
steering method with the measured writer and encoder readiness.

The historical standard-scan configuration and the optional FE24
scan hold are distinct. Standard scan still accepts incoming Classic
Bluetooth connections. The FE24 hold temporarily pauses page scan.
The FE24 bracket below is the direct evidence for the release
default. [Historical recipe identities](PROFILE-CATALOG.md)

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
