# What the early audio probes could distinguish

The acoustic tests compared the Deck microphones with a monitor of the
signal feeding the sender. Headphone placement, room sound and alignment
could change that comparison. The later electrical tests recorded the
Deck and Edge jacks on one stereo ADC. That made relative timing easier
to attribute to the output paths while leaving the analog and capture
hardware in the measurement. [Physical rig](RIG.md)

## Acoustic tests of two noise seeds

On November 9, the project used two deterministic 28-second stereo
noise signals at 48 kHz PCM16. They had the same shaping and amplitude
bound, with different random seeds and therefore different samples.
Changing the seed tested whether an apparent event might depend on the
probe or matcher. A new seed alone cannot distinguish a real cut from
a capture artifact. The source WAV digests identify generated audio.

| Seed set | Left / right seeds | Generated WAV SHA-256 |
|---|---:|---|
| Baseline | 491 / 942 | `e0e51f11beed318a0ed694a647d96721d2d8cd86d6aceb03a8a303fa0db6ea82` |
| Alternate | 1491 / 1942 | `e3126c2318983aa34b96c27809734c9b96ef1bd176081b5072f307d5e91af131` |

The first alternate attempt collected 25 seconds of microphone data.
The Steam/HID coexistence monitor returned an ambiguous state. The
wrapper withheld cleanup confirmation and discarded the capture before
analysis. The baseline arm was skipped. The monitor's uncertainty did
not identify a conflicting writer or tell us what the headphones played.

A separate stop-order candidate completed new alternate and baseline
runs in that order. Both used the same off-ear setup and requested
headphone volume. Each captured 25 seconds. The reported offsets include
the software and acoustic paths to the Deck microphones.

| Run | Matched coverage, mic 1 / 2 | Correlation, mic 1 / 2 | Monitor-to-mic median, mic 1 / 2 | Standard 20 ms near-silence flags |
|---|---:|---:|---:|---:|
| Alternate | 100% / 100% | 0.5401 / 0.4150 | 113.927 / 113.938 ms | 0 / 0 |
| Baseline | 100% / 98.84% | 0.5185 / 0.4070 | 112.844 / 112.875 ms | 0 / 0 |

Two older same-seed results shared a low-similarity flag near 13.44 s.
It was absent from the new runs' first five retained flags, and a
different flag appeared near 13.7 s in the alternate run. The analysis
retained only the first five intervals, had approximate source onsets,
and did not counterbalance the order. These results leave stimulus
dependence and audible defects unresolved. Neither run calibrated
sound pressure or measured gameplay latency. [Run provenance](index.json)

## Electrical captures with the same source

On November 10, the early LinuxAudio and Neo candidates played the same
16-second, 48 kHz nonperiodic left-channel probe. Each 22-second Windows
recording retained about 12 active seconds and quiet guards. The Deck
ran on battery. Solo-output checks had established Edge left on Windows
left and Deck left on Windows right. The analysis matched half-second
windows for timing, then screened 20 ms intervals and overlapping 5 ms
slices for low Edge energy against an active Deck reference.

| Candidate | Edge minus Deck medians by run | Edge level relative to Deck | Observed interruption screen |
|---|---|---:|---|
| Early LinuxAudio audio-only sender | 56.135, 57.240, 55.365 ms | −4.65 to −4.64 dB | Zero settled 20 ms flags. One 5 ms flag near the probe's end. |
| Neo, two 5 ms buffer requests then two 8 ms requests | 44.219, 39.042, 41.531, 39.510 ms | +0.36 to +0.43 dB | The final run had roughly 40 ms of Edge-channel near-silence while the wired reference stayed active. |

The same probe and wiring gave a common reference, but the sender
sessions were sequential and the captured levels differed by about
5 dB. The timing values describe these runs. The small sample and
unequal levels leave a general speed or reliability ranking open.
The end-of-probe flag could reflect an offset or settling artifact.
The 40 ms event is evidence about the recorded Edge channel, with its
cause still open. [Paired branch diagnostics](archive/analysis/windows-b-fanout/b_diagnostics.py) · [Run provenance](index.json)

## Synthetic ambient-noise controls

A generated-only experiment fit two aligned reference channels to
one artificial microphone window. It reported fitted gain separately
from energy the fit could not explain. In a 32-seed family, a 5 ms mute
and added independent noise produced the same unexplained-energy label.
A full mute and exact cancellation produced the same attenuation label.
Those cases show why a deviation flag cannot assign a cause.

An independent 64-seed stress sweep added filtering, echoes, speech-like
interference and timing shifts. At one gain, the clean filtered windows
and short mutes received the same flag in every case. At a lower gain
with the same signal-to-interference ratio, the model missed every 5 ms
mute. A later calibration model flagged all 48 generated 5 ms mutes but
only 18 of 48 one-millisecond mutes. It also flagged 28 of 48
interference-only cases and every 0.125 ms alignment shift. Each count
describes its modeled case family. The studies used invented audio and
provide no real-room error rates. [Run provenance](index.json)

### Replay the generated controls

The exact studies and expected scalar summaries are in the archive.
Run these commands from the source tree with Python's standard library.

```sh
probe_archive="$PWD/research/archive/analysis"
python3 -I -B "$probe_archive/ambient-noise-triage-lab/triage.py"
python3 -I -B "$probe_archive/ambient-triage-stress-lab/study.py" \
  | cmp - "$probe_archive/ambient-triage-stress-lab/results.json"
python3 -I -B "$probe_archive/ambient-triage-calibrated-lab/study.py" \
  | cmp - "$probe_archive/ambient-triage-calibrated-lab/results.json"
```

## Independent checks of the noise model

The independent review replayed the calibrated study with its pinned
inputs and reproduced the saved result. The review then held the
simulated noise floor constant while lowering the reference-derived
signal. At gain 1, none of the 48 rooms flagged. At gain 0.03, all 48
flagged even though the cases had no injected mute. The original gain
stress scaled both signal and noise, which kept their ratio fixed.

The exploratory implementation also returned `consistent` for a sample
replaced with NaN or infinity, raised an exception on a truncated trial,
and returned `consistent` when an exactly modeled trial's level was
doubled or quadrupled. Its gain rule only flagged drops. These cases are
limits of the historical model with generated inputs. They provide no
estimate of errors on physical captures. [Historical source pins](index.json)

Replay these controls with Python's standard library. The script checks
the archived study and its results against their expected SHA-256s before
running the generated cases.

```sh
python3 -I -B research/archive/analysis/ambient-triage-independent-review/test_controls.py \
  research/archive
```

## What made the later timing measurements usable

Nonrepeating broadband content gave the matcher distinctive windows.
Quiet guards let the analysis test each channel's noise floor. Separate
channel checks confirmed which jack each recording channel carried. The
same known signal, routing, capture mode and comparable levels make
changes easier to attribute across runs. A clean alignment qualifies
timing only for the matched interval. Continuity screens have their own
coverage and can miss distortion, brief cuts or faults that leave
signal energy intact. [Capture formats and replay](CAPTURE-FORMAT.md) · [Detector controls](DETECTOR-CONTROLS.md)
