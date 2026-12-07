# Compact FE28 audio header assay

The November 27, 2026 experiment varied zero-based outgoing report byte 8 while
holding byte 9 at FE28 in the 270-byte `0x34` headset report. The lower
latency seen with byte 8 = 32 did not hold with uninterrupted playback
across starts. The firmware meaning of the adjacent byte remains unknown.
This outgoing field is separate from the incoming byte 65 measured in
the receiver assay. [Receiver assay](BUFFER-ASSAY.md)

## Short screens and sustained starts

The first same-binary bracket returned byte 8 from 0 to 28 and back to
0. The three 58.50-second captures measured 11.38, 10.25 and 11.88 ms
Edge-minus-wired p90. The return control had an Edge interruption. A
fresh byte-28 arm stopped after an Edge-only mute with the Deck reference
and Bluetooth link intact. It scored 401.50 seconds at 11.00 ms p90.

The next bracket held FE28 in byte 9, used 512-frame callbacks, low-delay
Opus and a 400 µs send margin, and verified one completed startup re-prime
per arm. The four starts shared the same sender binary and built-in
Bluetooth link. No Edge events were detected or left unresolved.

| Byte 8 in run order | Contiguous waveform | Edge-minus-wired p90 |
| --- | ---: | ---: |
| 28, opening control | 58.50 s | 11.38 ms |
| 24 | 58.00 s | 12.12 ms |
| 32 | 58.50 s | 9.75 ms |
| 28, return control | 58.50 s | 12.38 ms |

The project required two independent byte-32 runs with uninterrupted
waveform and p90 strictly below 11 ms in a fixed 480-second scored window.
Only the first of the three temporary starts passed.

| Byte-32 start | Contiguous waveform | Edge-minus-wired p90 | Result |
| --- | ---: | ---: | --- |
| First | 484.50 s | 10.38 ms in the fixed window | All 1,937 timing windows matched, with no detected or unresolved events. |
| Second | 51.25 s | 10.00 ms over the partial span | Stopped after two confirmed Edge-only mutes near 51 s. The wired jack stayed intact and no Bluetooth disconnect was observed. |
| Third | 455.50 s | 11.00 ms over the partial span | No detected or unresolved events. Stopped when the live latency counts ruled out a passing fixed window. |

A separate same-binary bracket held byte 9 at FE29 and changed byte 8
from 0 to 32 and back to 0. The 58.50-second p90 values were 12.00,
11.75 and 12.00 ms. The byte-32 arm was clean and missed the latency
screen. The opening control had one mute cluster and the return was
clean. [Other failed candidates](FAILED-CANDIDATES.md)

## Test the 51-second explanation against the measurements

At 48 kHz and 512 source samples per report the sender produces 93.75
reports per second. If each report supplied exactly 10 ms of output audio
with no rate correction or replenishment, the receiver would lose 62.5 ms
of audio per second. A 15–25 ms reserve would empty in 0.24–0.40 seconds.
The clean eight-minute start rules out that uncorrected-rate model. It
leaves the actual playback rate and any correction mechanism open.

The ordinary 8-bit report counter wraps every 2.731 seconds at that rate.
At 51.2 seconds the nominal count is 4,800 reports, or 192 modulo 256.
The failed byte-32 start kept analog data and aggregate sender telemetry,
so its exact event counter is unavailable. Separately traced standard
FE28 gaps near 51.7 and 67.0 seconds covered counters 173–178 and 69–72.
Those guards weaken a general ordinary-counter-wrap explanation. The
cause of the distinct byte-32 mute remains open.

Clean starts also reached deeper timing troughs. Among bins with clean
windows, the lowest five-second median was 6.50 ms on the partial
recheck and 8.38 ms on the start that muted. The strongest recurrence was
65 seconds in the first clean start and 75 seconds in the recheck. The
recheck’s first half favored 60 seconds. These descriptive lags do not
establish a fixed period or predict a cut.

## Archived source and offline analysis

The guarded sender source can be generated from the pinned FE30 input
and the archived compact-report transforms. The three generators cover
the initial FE28 bracket, the FE28 neighborhood and the FE29 combination.
The resulting C files are source artifacts. Matching a historical
executable would also require its compiler environment.

```sh
prefix=research/archive/analysis/fe28-prefix8
mkdir -p dist/research
prefix_out=$(mktemp -d "$PWD/dist/research/fe28-prefix-source.XXXXXX")
python3 -I -B "$prefix/prepare.py" research/archive/senders/fe30-live.c \
  "$prefix_out/fe28-first.c" --isolated-trial
python3 -I -B "$prefix/prepare_neighbor.py" research/archive/senders/fe30-live.c \
  "$prefix_out/fe28-neighbor.c" --isolated-trial
python3 -I -B "$prefix/prepare_fe29.py" research/archive/senders/fe30-live.c \
  "$prefix_out/fe29-combination.c" --isolated-trial
```

The delay reducer reads the historical 8 kHz `windows.jsonl` format and
requires Python 3.10 or later. It groups matched, gap-free windows with
waveform checks on both channels into five-second bins, removes a linear
trend and checks autocorrelation at lags from 50 to 130 seconds. The
recurrence analysis requires at least 60 sufficiently sampled bins. The
`--distribution` option summarizes shorter spans. The historical inputs
differ from current saved recorder receipts.
[Delay reducer](archive/analysis/fe28-prefix8/compare_delay_period.py)

The Program pitch scorer found the same coarse peaks in the clean and
interrupted byte-32 runs, at 440.0/347.5 Hz on Edge and 391.0/495.5 Hz
on Deck. This checks for gross pitch errors and leaves ppm drift and the mute
cause unresolved. The synthetic fixture writes a temporary stereo WAV and
matching anchors for nominal tones and a +6.67% Edge-only frequency shift.
It needs only Python 3’s standard library and the adjacent scorer.
[Pitch scorer](archive/analysis/fe28-prefix8/program_pitch.py) ·
[Synthetic fixture](archive/analysis/fe28-prefix8/test_program_pitch.py)

```sh
mkdir -p dist/research
TMPDIR="$PWD/dist/research" python3 -I -B research/archive/analysis/fe28-prefix8/test_program_pitch.py
```

The physical capture media are outside the archive. The source and
measurement revisions are pinned in the [evidence index](index.json).
