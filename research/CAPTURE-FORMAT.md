# Capture formats and offline replay

Use the [rig guide](RIG.md) to verify the connections with solo playback first.
The offline commands work from a source checkout on little-endian Linux.
Matching requires the FFTW and libsamplerate shared libraries.

## Measure relative delay from a WAV

Generate a source WAV. Route its left channel to the Deck jack and its
right channel to the Edge jack. Repeat the whole file continuously for
the measurement. The recorder sees **Edge on input left** and **Deck on
input right**. Preserve both channels from one stereo capture at 44.1 or
48 kHz. Use signed 16-bit PCM, without normalization, separate per-channel
edits or a change of recording gain.

```sh
python3 -B research/methods/replay.py probe program.wav
python3 -B research/methods/replay.py match capture.wav \
  --start 6 --duration 30 --probe program --level-db -30 --window-ms 500 \
  --windows windows.json
```

Use the probe family and level from the actual source. Pick the recorded
interval that contains your test. The example starts at capture second
six. Matching uses half-overlapping windows and reports the portion that
matched. **`added_ms`** contains relative timing from windows with both
signals and waveform checks. **`edge_only_clusters`** merges overlapping
Edge-only annotations from the same captured interval. One event can
affect multiple windows. Incomplete matches and ambiguous events stay
visible in the summary.

The optional window file can be scored again with `replay.py score
windows.json`. The command records the probe PCM hash and the analyzed
ADC positions. It has no Deck queue timestamp or Windows native packet
flags, so it leaves absolute jack delay and verified native packet
continuity unavailable. A WAV that has already been edited or resampled
can hide capture faults. Save the original WAV and note its provenance.

## Calibrate the two input channels

Connect the Deck headphone jack directly to Windows Line In with a
stereo TRS cable. If the test uses an inline device, include it in the
calibration. Use the Deck headphone output and leave Windows monitoring
off. Generate and play the calibration WAV once at a steady level.

```sh
python3 -B research/methods/replay.py calibration-probe channel-probe.wav
# Record one playback on Line In at 48 kHz stereo PCM16, including its quiet tail.
python3 -B research/methods/replay.py calibrate channel-capture.wav
```

The probe plays left only, then right only, then the same broadband
signal on both channels. It ends with two seconds of silence. The
analysis uses the recording's final second to estimate each channel's
noise floor. Positive `right_minus_left_samples` means the right
channel arrived later. A result of zero across the qualified windows
bounds the measured difference at the 48 kHz sample resolution, about
20.8 µs. The check covers the Deck DAC, cable or inline device, and
Windows ADC together. Restore the two separate branches and check the
Edge/Deck channel map afterward.

On November 28, 2026, the historical calibration through the inline noise
device found four left-only and six right-only windows. Sixteen
common-signal windows gave zero measured sample lag with correlations
from 0.99607 to 0.99700. This is a record of those measurements.
[Historical run index](index.json)

## Read an instrumented capture

The live program reads `EWASAPI1` from the Windows recorder's stdout.
The parser in the repository's `lowlatency/harness/wasapi_stream.py`
defines the wire format.

| Record | Fields in order |
|---|---|
| 28-byte header | Eight-byte magic, 16-bit version and header size, then 32-bit sample rate, channel count, frame size and encoding ID. Version 1 uses two interleaved float32 channels and encoding ID 1. |
| 36-byte packet prefix | 32-bit payload byte count and frame count, then 64-bit stream frame index, device position and QPC position, followed by 32-bit flags. Float32 little-endian samples follow the prefix. |
| Final record | Zero payload and frame counts, the next stream frame index, zero device and QPC positions, and flag `0x80000000`. |

All integers are little-endian. The device position describes the
capture frame clock. The QPC value is in 100 ns units on Windows.
The low bits of the flags signal data discontinuity, silence and
timestamp error. Separately, the Deck feeder records its clock brackets
around each block of queued PCM. The resampler maps output sample centers
into the retained native packet spans. Recurring clock exchanges place
Windows QPC within a bounded interval on the Deck clock. Absolute
estimates depend on those bounds and the signal match. They include
the recorder timing reference as well as the audio path.

After a live capture, **Save window data** saves the selected probe,
input sample rate, matched readings and ADC-relative event positions
from the current run. Use Program or Reference in the live harness to
replay waveform integrity with `replay.py score`. The export records
the requested duration even if the recording stopped early. The scorer
reports actual coverage. Window exports and examples contain derived
measurements. Keep raw audio and native packet traces separately if
you need to reanalyze the signal itself.

Bluetooth captures include `capture_context` observations with the sender's
reported settings, frame size, stream and re-prime generation, plus the
onboard adapter's observed Classic page scan state. The save includes the
first and up to 128 most recent observations. Missing or stale readback is
`null`. Native USB captures have no Bluetooth sender or scan context.

Each window's `capture_context_id` identifies the latest observed context
when the Deck processed that window. `host_elapsed_s` uses the Deck's
monotonic clock from the start of processing. ADC positions use the Windows
capture clock. Changes can occur between polls or inside a correlation
window. Use a guard interval around changes before attributing timing to a
particular sender or scan setting. The live summary combines all matched
windows, including windows across changes.

```sh
python3 -B research/methods/replay.py score exported-windows.json --context 2
```

This scores only the windows labeled with observation 2. Coverage still
uses the requested full capture duration, so a selected part of a longer
run can have partial coverage. Without `--context`, replay includes all
saved windows and reports the number of observed settings or scan states.

**Sweeps → Save sweep data** exports all recorded arms, including those
older than the 50 rows shown in the panel. Each arm records the requested
profile and its first and latest observations. If page scan changes during
an arm, the panel marks that arm unconfirmed. If the scan state differs from
the reference arm, the JSON retains observed timing under `observed_summary`
and the comparison table leaves timing blank for that arm. When unavailable
throughout, page scan remains explicitly unverified for the comparison.

The [measurement history](MEASUREMENT-HISTORY.md) shows how capture
period changes affected the absolute readings.
