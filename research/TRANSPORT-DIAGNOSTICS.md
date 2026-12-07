# What the transport diagnostics could measure

The slow change in Edge delay continued after the sender had a steady
512-frame callback. The checks below looked at the recorder, capture
network, host handoff or Bluetooth activity during playback.

| Diagnostic | Observation | Limit |
|---|---|---|
| Delay sending the Windows recording until capture finishes | In the live/deferred/live bracket, the paired p95−p05 spread was 2.64 / 4.00 / 3.25 ms. Each arm had 239 clean pairs over 60 seconds. Continuous PCM traffic was unnecessary for the swing. | Each arm had a fresh source start. The lower median in the deferred arm cannot establish a playback improvement. |
| Shift FE28 media start relative to a passive receive-gap pattern | The actual starts were 552.707 ms apart modulo the fitted 1.28 s pattern. Nearby input-gap coincidences rose from 8 to 120, with zero classified or unresolved events in either arm. | The held-out phase p90 error was 400.173 ms against a 75 ms requirement. The comparison did not isolate the cause of the earlier cuts. |
| Observe HCI metadata during a paired capture | A bounded 20-second research helper recorded 879 outgoing ACL records and 879 completion events, with no monitor drops reported. The analog marker check passed. | Fifteen timestamp arrival-order reversals invalidated the join. HCI completion events account for controller buffer credits. The event counts cannot identify an individual report's reception or playback time. |
| Sample host UART transmit counters during FE24 playback | Three interior windows had 843, 844 and 844 consecutive nearest-write phases. Paired analog medians spanned 4.26 ms. The bound on the host handoff phase spread was 1.135 ms modulo one report. With fixed compact byte 8 at 34 and a −64 ppm source, those spreads were 3.13 and 1.035 ms across six windows. | Counters cover the adapter and change inside a sampled interval. They cannot disambiguate a whole-report offset or measure radio retransmission and controller output. The instrument itself adds sampling work. |

These controls narrowed where to look. The measured sub-report host phase
could not explain the full analog swing in the observed windows. The
reports still passed through downstream queues and the Edge receiver.
The project later used the input-byte observation and an independent
rate intervention to develop a feedback controller.
[HCI evidence and synthetic replay](HCI-METADATA-REPLAY.md) · [Feedback experiments](FEEDBACK.md) · [Run provenance](index.json)

## The delay swing continued through a recorder reopen

On November 28, the FE24 sender kept playing the same stereo probe
while the Windows recorder closed and reopened. Playback ran for
194.42 seconds with 18,228 contiguous 512-frame callbacks. The sender
stream and re-prime generation stayed the same. The two recorder
openings were approximately 97.40 seconds apart on the Deck timeline.

| Recording | Scored duration | Timed pairs | Edge minus Deck median / p90 | Detected Edge-only cuts |
|---|---:|---:|---:|---:|
| Before reopen | 84 s | 335 of 335 | 4.50 / 6.75 ms | 0 |
| After reopen | 84 s | 335 of 335 | 4.50 / 6.62 ms | 0 |

A sinusoid fit to the first recording alone selected an 82-second period.
Applied to the second recording, it had a correlation of **0.995** when
the fit continued on the Deck timeline, and **0.299** when it restarted
at recorder open. Direct comparison at the same age since recorder open
also gave **0.298** correlation across 337 overlapping windows. The
delay pattern persisted through the reopen. That weakens recorder startup
as the cause of the slow swing in this run. The fit describes this run
and leaves the host, radio and controller as possible sources.

Two earlier controls explain why the reopen mattered. With about 20
extra seconds of silent playback before the probe, the independent review
found a correlation of 0.961 after shifting the curve by 20 seconds, and
0.431 when aligned at probe onset, across the same 274 windows. Its
direct 48 kHz waveform check agreed within 0.10 ms at six sampled times.
Starting only the recorder early gave a similar alignment effect
(0.776 versus 0.092 across 274 windows) even though the sender count
before the probe stayed near the ordinary run. Those two controls shifted
recorder age and elapsed time together. Reopening during continuous
playback separated them. [Run provenance](index.json)

## Rebuild the read-only UART observer

The archive contains the pinned C sampler, its 1 ms source generator
and the historical synthetic fixture. The sampler requires the QCA UART
adapter, one connected ACL link and an ordinary user. The fixture uses
an AF_UNIX socket and fabricated inputs. The observer receives no HCI
packets, issues no controller commands and emits numeric counter deltas.
It is separate from the player and its optional page-scan helper.

Use Python 3, a C compiler, and the Linux and BlueZ development headers.
From the release source tree, choose a new output directory.

```sh
uart_build="$PWD/uart-observer-build"
mkdir -m 700 "$uart_build"
observer=research/archive/analysis/fe24-uart-phase-observer
python3 -I -B "$observer/generate.py" "$uart_build/sample.c"
cc -std=gnu11 -O2 -Wall -Wextra -Werror -I"$uart_build" \
  "$observer/fixture.c" -o "$uart_build/fixture"
"$uart_build/fixture"
cc -std=gnu11 -O2 -Wall -Wextra -Werror -static \
  "$uart_build/sample.c" -o "$uart_build/uart-observer"
```

The historical generated source SHA-256 was
`125c76ee2eb32b99a323bd4e40d195dc52aa10fc8692a74e755088d05412ce1e`.
The historical executable SHA-256 was
`3d54fc85041d632baad42dc6f5eb73cb65a3c27c93b94789cebe9c94db15d21e`.
That executable used a pinned compiler image. The local recipe may
produce different executable bytes. The original physical capture
runner also depends on the private calibration and recorder fixtures.

The reducer retained a counter change only when its whole sampling
bracket belonged to one nearest-write phase and the sequence stayed
consecutive. It discarded the first and last half-second of each counter
burst. Jack summaries used waveform matches in the burst interiors.
The first UART run was rescored at its predeclared ADC second 6
start after the original analysis mistakenly selected an earlier
usable window. All three counter bursts had completed.

## Follow an analog dropout back to the sender

In a separate November 26 experiment, the Edge jack showed recurring
level drops while the wired reference stayed intact. Windows Line In
captured Edge left and Deck right on one ADC clock. The test used the
earlier FE35 (`0x35`) and FE38 (`0x36`) profiles, not the final FE24
release sender. It was separate from the [page scan bracket](SYSTEM-POLICY.md#earlier-fe35-and-fe33-trials).

| Arm | Matched analog span | Edge minus Deck median / p90 | Edge-only clusters |
|---|---:|---:|---:|
| FE35, Reference | 478.04 s | 18.62 / 19.75 ms | 6 |
| FE38, Reference, interrupted by disconnect | 171.04 s | 22.62 / 24.88 ms | 2 before the disconnect |
| FE38, Reference, completed repeat | 478.05 s | 23.82 / 25.50 ms | 4 |
| FE35, alternate Program probe with PCM retained | 478.0 s | 18.62 / 21.12 ms | 15 |

On the alternate probe, direct PCM checks measured 9.33–29.99 dB of
Edge loss in marked windows. The aligned Deck signal stayed within
−0.14 to +0.20 dB. Overlapping windows can mark the same event. The
15 cluster onsets lined up at similar phases of 160 ms, both on the
ADC timeline and on the matched source timeline. The circular
concentrations were 0.956 and 0.957 at 160 ms, compared with 0.126
and 0.121 at 170.667 ms. The completed Reference runs also showed
concentration at 160 ms in both formats. This does not show that a
drop occurred every cycle, establish the cause of the period, or rank
the two profiles' failure rates from one completed Reference run each.

The FE35 write trace used a coarse Deck clock estimate to select a
repeat of the probe, then used the exact source phase to identify the
submitted reports. Each marked interval was compared with intact
analog coverage at the same source phase one loop later. In the
completed trace, all 21 distinct mute intervals and all 21 controls
joined uniquely. Both sets had full 334-byte writes and consecutive
block tickets, source positions and report counters. The largest
start-to-start spacing was 11.217 ms around cuts and 11.078 ms around
controls. The covered host writes completed with similar spacing in both
sets. The write trace ends before reception at the controller.

A separate three-minute FE35 run decoded the exact submitted Opus
payloads locally after capture. The three mute intervals had guards
of five, six and eight reports. Every payload in those guards decoded
to 480 frames. Encoder-input power and decoded left-channel power,
including each 240-frame half, matched the intact controls to the
trace's precision. No wholesale mute, silent padding or decode failure
was visible in those payloads. These checks leave Bluetooth delivery,
the Edge decoder and playback, and channel-specific analog or recorder
effects open. The decoder check is not a sample-for-sample fidelity test.

### Inspect the original analysis

The historical [PCM inspector](archive/analysis/fe32-gameplay-profile/inspect_quality_pcm.py)
and [write and decode join](archive/analysis/fe32-gameplay-profile/join_quality_trace.py)
use only Python's standard library. They read saved files and do not
open audio devices or change service settings. The inspector expects
the original capture directory format with stereo `line-in.wav`,
`references.json` and `windows.jsonl`. The join needs `run.json`,
`windows.jsonl`, the writer CSV, and the decoder CSV for `--shadow`.
The historical rig captured stereo signed 16-bit PCM at the harness's
8 kHz analysis rate. The current recorder's saved window export does
not replace these inputs.

The archive retains only the aggregate results and offline code.
Original PCM, annotated windows and traces remain private. The original
live capture and diagnostic build also relied on the installed research
harness and sender inputs and a pinned local compiler image. Replaying
the physical measurements requires the original captures. The
[index](index.json) pins the build and capture sources for provenance.

## When the Steam side menu interrupted probe matching

A November 26 analysis compared disturbed windows from physical FE29 and
FE33 recordings with the locally installed Steam side-menu opening sound.
It found the sound in three FE29 probe coverage gaps and four FE33
disturbances. In the seven positive intervals, the correlation against
the captured Edge branch was **0.994–0.998** after fitting the recurring
probe. A clean FE29 control measured **0.030**.

The three FE29 positive windows compared poorly with clean repeats of
the same probe material before the fit (**0.391–0.435** correlation).
After subtracting the fitted menu sound they matched at **0.974–0.987**.
The fitted probe level stayed within 0.996–1.011 of the local control and
the wired branch stayed within 0.3 dB. The result identifies added audio
at those positions. It leaves the initiating input and any shorter
overlapping playback interruption unresolved.

The archived matcher reads saved 16-bit stereo PCM at 8 kHz, with the
Edge on the left. Pass known ADC frame positions and a local copy of the
matching Steam sound. It checks the asset digest and fits the menu clip
alongside a clean repetition of the 8,192-frame probe. Use a clean
window as a negative control. This specific matcher depends on that
historical probe period and asset. Its result leaves the original
continuity scores in place.

```sh
python3 -I -B research/archive/analysis/fe32-gameplay-profile/match_steam_menu_clip.py \
  /path/to/paired-8khz.wav 271584 285751 318351 352080 \
  --asset /path/to/local/deck_ui_side_menu_fly_in.wav
```

The example positions belong to the historical FE29 capture. Use positions
from your own recording if repeating the method. The archive includes the
analysis code and source pins. The original PCM and the Steam asset stay
outside the package. [Run provenance](index.json)

## An alternate radio did not remove slow delay changes

A November 26 comparison kept the installed FE29 sender recipe, Edge
controller, dock and paired Line In rig. It used compact `0x34` reports,
512-frame callbacks, low-delay Opus and a 400 µs send-phase margin.
Classic page scan was active on the built-in radio with a 2,048-slot
interval and 18-slot window. It was off on USB, even though that radio
reported a 256-slot interval and 18-slot window.

| Arm | Continuous verified audio | Edge minus Deck p90 | Continuity observation |
|---|---:|---:|---|
| Built-in Bluetooth, short control | 58.50 s | 12.38 ms | No detected cuts |
| UGREEN USB, short comparison | 58.00 s | 12.12 ms | No detected interruptions or unresolved events |
| UGREEN USB, fresh longer run | 178.00 s | 11.25 ms | No detected interruptions or unresolved events |

The short-arm difference of 0.26 ms was smaller than prior variation
between built-in starts. The scan policy and pairing slot differed, and
the attempted return did not produce a matched built-in arm. The partial
bracket and the longer USB run show playback on this adapter in the
tested configuration. They do not show that the adapter is faster or
more reliable under a matched policy.

During 100 seconds of the longer USB run, the host observer accepted
34,343 controller input reports and saw one receive gap of at least
12 ms. An earlier built-in trace had receive gaps recurring at about
1.28 seconds. These are host input observations, not counts of outgoing
audio reports lost over the air. Slow analog delay changes remained
visible on both radios. After subtracting a linear trend and smoothing
with 12-window medians, the Edge p90–p10 span was 3.880 ms in a separate
built-in FE29 recording and 3.863 ms in the longer USB recording. The
wired spans were only 0.082 and 0.076 ms. This puts the slow change on the
Edge branch in those captures without establishing which component
caused it.

These FE29 runs were not a Wi-Fi load test or an endurance qualification
of the final FE24 sender on default SteamOS. Built-in Bluetooth remained
the qualification target. [Historical aggregates](examples/fe29-alternate-radio.json)
· [Separate FE24 Wi-Fi load check](FEEDBACK.md#negative-controls-that-narrowed-the-design)
