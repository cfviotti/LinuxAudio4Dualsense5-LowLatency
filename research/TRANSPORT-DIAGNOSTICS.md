# What the transport diagnostics could measure

The slow change in Edge delay continued after the sender had a steady
512-frame callback. Four checks looked at the capture network, host
handoff, or Bluetooth activity during real audio. Each observed a
different point in the chain.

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
[Feedback experiments](FEEDBACK.md) · [Run provenance](index.json)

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
