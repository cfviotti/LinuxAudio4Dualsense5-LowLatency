# How FE24 used controller feedback

The final FE24 sender changes the rate of its private PipeWire timer by a
small amount. It keeps 512 input frames and encodes 480 Opus samples per
audio report. A measured association between one controller input byte and
jack delay informed this change. The meaning of the byte inside Sony's
firmware remains unknown. [Sender source](../lowlatency/sender/final_fe24.c)

## From a candidate byte to a measured signal

Earlier FE28 captures associated a byte drop with mapped source positions
around jack gaps. A stricter FE35 experiment found too few eligible events
to establish an early warning. The studies below ask a different question,
using the byte to estimate slower changes in jack delay.
[Early gap assay and coverage checks](BUFFER-ASSAY.md)

The receiver investigation counted byte 65 at zero-based offset 65 of a
78-byte Bluetooth input report. The reader accepts the `0x31` subtype-1
format with a valid CRC. The researchers first compared a sparse sample of
the byte against paired jack timing. An offline check of two recordings
found level correlations of 0.759 and 0.779. Four-second changes correlated
only 0.339 and 0.425. The second result fell below the 95th percentile of
its circularly shifted controls. The overlapping windows and shifts are
serially dependent, so that percentile serves as an exploratory comparison.
[Shifted-control receipt](examples/byte65-shift-control.json)

The next reader counted every accepted report in 100 ms buckets. It used
the mean over a trailing two-second window ending at least 200 ms before the
analog measurement window. Two fresh starts on the same FE24 configuration
gave 83 aligned points each. The model was fit on the first start only.

| Predictor | Held-out paired p90 absolute error | Held-out Edge p90 absolute error |
|---|---:|---:|
| Constant training median | 2.250 ms | 2.240 ms |
| Sparse byte samples | 1.986 ms | 1.944 ms |
| Mean across all accepted reports | 0.284 ms | 0.472 ms |

On a separate physical holdout with a 128-frame client, the all-report fit
had paired p90 errors of 0.286 ms before launch, 0.303 ms while active, and
0.304 ms after exit. The sender itself stayed at 512 frames and returned
2.12 ms farther behind the wired jack after exit. The fit was predictive
under those conditions. The separate rate experiments asked whether host
control could change the outcome. [Run and artifact index](index.json)

## Test and replay the rate response

An open-loop FE24 test changed the host timer between −160 and 0 ppm. The
first run rejected one of six intervals because its measured rate missed
the preset tolerance. The unchanged repeat verified all six rates and 399
paired windows over 100 scored seconds with zero detected cuts. Across five
rate transitions, raising the rate by 160 ppm increased the mean paired
delay slope by 0.21695 ms/s and the mean absolute Edge slope by 0.17345 ms/s.
The response rate varied across pivots. This is a physical result for the
FE24 test path and its capture ruler.

The portable replay below applies that measured mean response and the
weakest paired response to 103 previously recorded scalar points. It
assumes a one-second actuation lag, updates the command every two seconds,
and compares 16 and 64 ppm slew limits. Phase medians use 29 aligned points
each. It predicts a separate clock adjustment curve for each response.

```sh
python3 -B research/methods/byte65_replay.py research/examples/byte65-replay-input.json \
  | cmp - research/examples/byte65-replay-expected.json
```

The scalar input retains the original source hashes, timing points, model
fit and three phase starts. It contains neither audio nor raw HID reports.
The expected output is the historical model result. Under mean gain, the
64 ppm replay moved exit medians by +0.755 ms paired and +0.989 ms Edge from
its modeled baseline. The weakest paired pivot gave a larger miss. The
replay cannot score waveform continuity or substitute for a physical
closed-loop capture. [Replay input](examples/byte65-replay-input.json) · [Historical results](examples/byte65-replay-expected.json)

## Negative controls that narrowed the design

- **Constant rate correction.** None of 201 candidate offsets between
  −25 and +25 ppm passed the frozen timing screen on two recorded starts
  under the additive model. The best worst error was 1.1259 times its
  limit. [Cross-start replay aggregate](examples/fe24-constant-rate-cross-start.json)
- **Input notification pacing.** A diagnostic waited for an incoming
  report before sending. Its nominal 900 µs wait reached 2.832 ms on the
  host. The two arms with 119 matched pairs each gave 5.50 and 7.50 ms
  paired p90. The second had a 91 ms Edge-only cluster. This candidate
  failed the repeatability gate. [Physical receipt](examples/byte65-rx-pacing-repeatability.json)
- **5 GHz network receive load.** Over three 84-second windows on the same
  association, receive rates were 0.418, 4.567, and 0.409 MiB/s. Paired
  two-second median ranges were 4.88, 4.13, and 4.00 ms. All windows matched,
  with zero detected cuts. The slow swing occurred under this verified
  load and in both quieter controls. Fast interference, channel changes,
  and other wireless conditions remain open. [Physical traffic receipt](examples/fe24-wifi-traffic-bracket.json)

## Changing the outgoing control byte during playback

A November 28 FE24 diagnostic switched outgoing byte 8 from 32 to 33
and back within one compact `0x34` stream. A separate start held 32
throughout and used the same report ordinals for comparison. Both
streams kept their encoder and callback settings. The host write trace
confirmed the actual byte, report sequence and unchanged re-prime
generation at both boundaries. The comparison used four seconds on
either side of each switch, with a 750 ms guard on each side.

| Switch | Control paired change | Treatment paired change | Paired change beyond control | Edge jack change beyond control |
|---|---:|---:|---:|---:|
| 32 to 33 | −0.12 ms | −0.56 ms | −0.44 ms | +0.01 ms |
| 33 to 32 | +0.25 ms | +0.88 ms | +0.63 ms | +0.90 ms |

Each run matched 259 windows over 65 scored seconds with zero detected
cuts or unresolved windows. Whole-run p90 was 7.25 ms for the control
and 6.38 ms for the treatment, and the starts already differed before
the first switch. The local paired changes were under 1 ms relative to
the control, while the individual Edge estimate barely moved at the
first switch. One bracket leaves the repeatability of that small paired
response open. The clock bounds locate each switch on the analog
timeline, and the paired time difference uses the same ADC for both jacks.

The [archived scalar checker](archive/analysis/fe24-byte8-step/check_trace.py)
checks the emitted schedule, report counters, full host writes and
re-prime generation. Its generated CSV fixture exercises both schedules
and verifies that a wrong byte at the switch is rejected. The fixture
uses Python's standard library. The physical comparison relies on the
original paired recordings and sender build. [Run provenance](index.json)

```sh
python3 -I -B research/archive/analysis/fe24-byte8-step/test_check_trace.py
```

## What the final sender changed

The packaged source applies a bounded controller based on the byte mean
and a four-second trend. It requires at least 900 accepted reports across
18 bins and recent valid input. Missing trend evidence holds the startup
rate at −64 ppm. While a reliable startup trend is falling, a −16 ppm floor
limits the requested correction. A flat or rising trend releases that
guard. Later commands use the −160 to 0 ppm range with a 64 ppm slew limit
per control decision. The activation path resets its startup state, and
the bounded diagnostic history leaves the control loop running after
its retained rows fill. [Exact C and historical executable pin](../lowlatency/sender/README.md)

The qualified local sender passed the seven-phase 128/256/1024-frame
request and recovery comparison with 119 timed pairs per phase and zero
detected cuts. Its paired medians after all three exits were 5.62 ms
against a 5.12 ms baseline. The result belongs to the installed historical
build and the qualification recorder. Hardware timing for the release
package remains a separate verification step. [Game and recorder evidence](MEASUREMENT-HISTORY.md#following-a-game-launch-and-exit)
