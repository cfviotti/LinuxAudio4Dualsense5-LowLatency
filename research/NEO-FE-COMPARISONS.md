# Neo FE48 and FE255 acoustic comparisons

On November 9, 2026, changing Neo’s requested headset control byte from
FE255 to FE48 consistently shortened the measured monitor-to-microphone
offset in the arms that passed the evidence gate. This was an early
acoustic experiment on one Bluetooth DualSense Edge. The later paired
electrical measurements used a different timing reference.
[Single-run acoustic reference](NEO-EARLY-MEASUREMENTS.md) ·
[Paired electrical comparisons](ALTERNATE-PATHS.md)

## Compare both settings in the same setup

Both sequences used the same `0x35` headset-only candidate, a requested
30 ms Neo host buffer, headphone volume 140 on Neo’s 0–255 scale, the
same generated stereo noise, and the same headset placement over the
Steam Deck microphones. The recorder collected two Neo sink-monitor
references and two microphone channels at 48 kHz for 25 seconds per arm.
Analysis skipped approximately the first two seconds. The analyzer matched
the microphone channels to distinct references by correlation. Each
reported offset includes graph, playback, acoustic and recorder delays.

| Forward arm | Requested FE | Median offset, mic 1 / mic 2 | 20 ms low-similarity flags, mic 1 / mic 2 |
| --- | ---: | ---: | ---: |
| 1 | 255 | 274.781 / 274.781 ms | 0.34 / 0.34 s |
| 2 | 48 | 110.885 / 110.885 ms | 0.49 / 0.31 s |
| 3 | 48 | 122.240 / 122.240 ms | 0.02 / 0.02 s |
| 4 | 255 | 261.823 / 261.844 ms | 0.17 / 0.09 s |

All four arms passed the observation and analysis gates. Every selected
pairing covered all eligible correlation windows. The 20 ms detector
flagged no near-silence, and the low-similarity durations varied without a
consistent ordering by FE. Acoustic coupling, alignment and crossfeed can
affect these flags, so the durations cannot establish audible-cut rates.
[Detector controls](DETECTOR-CONTROLS.md)

## Reverse order and keep the failed arm visible

| Reverse arm | Requested FE | Median offset, mic 1 / mic 2 | Evidence status |
| --- | ---: | ---: | --- |
| 1 | 48 | 120.250 / 120.250 ms | Passed |
| 2 | 255 | 267.021 / 267.021 ms | Passed |
| 3 | 255 | 246.667 / 246.667 ms | Passed |
| 4 | 48 | 108.479 / 108.479 ms | Observational only, coexistence check failed |

The fourth arm recorded all 1,200,000 frames and produced usable
correlations. Its sampled Steam coexistence monitor reported a change or
an unknown state, leaving the overall reverse sequence inconclusive. A
separate synthetic check reproduced one plausible teardown race in which
an in-flight observation saw the owned writer’s descriptor after it
closed. The retained physical summary cannot distinguish that race from
other observation failures. Steam held a visible descriptor during the
nonexclusive trials. Samples cannot establish which process wrote reports
or rule out writes by unobserved processes or the kernel.

Across the seven eligible arms, FE48 offsets ranged from 110.885 to
122.240 ms and FE255 offsets ranged from 246.667 to 274.781 ms. The
direction persisted in the eligible reverse arms. The runs were short and
nonrandomized, and each began with fresh process and queue state. The FE
labels describe the requested byte, without a physical trace verifying
the setting applied by the controller. These offsets support a relative
association in the acoustic setup and leave absolute game-to-ear latency
and the byte’s firmware meaning open.

## Archived evidence checks

The exact [aggregate validator](archive/analysis/neo-fe-physical-lab/assess_aggregate.py)
checks four-channel signal levels, two distinct reference matches,
coverage, correlation and a synthetic negative control for each selected
pair. Both historical comparison runtimes used this validator. It
determines whether the analyzer output is usable. The separate observation
gate can still reject a complete capture, as in reverse arm 4.

The exact [coexistence observer](archive/analysis/neo-fe-physical-lab/steam_observational.py)
and [synthetic fixture](archive/analysis/neo-fe-physical-lab/test_steam_observational.py)
exercise the distinction between a visible matching Steam descriptor and
exclusive ownership. The fixture supplies fabricated process and file
descriptor metadata. It checks changed or extra holders, uninspectable
processes, and incomplete shutdown acknowledgment using the Python 3
standard library. It does not inspect the host process table or open an
audio or controller device.

```sh
python3 -B research/archive/analysis/neo-fe-physical-lab/test_steam_observational.py
```

The original capture runner and physical recordings are outside this
archive. [Git provenance](index.json)
