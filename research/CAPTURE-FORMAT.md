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
noise floor. `channel_levels` reports peak dBFS and the number of samples
at the digital limits in each channel. Reduce the level and record again
if either channel reaches full scale. The zero-skew check requires both
channels to stay below those limits. Positive `right_minus_left_samples`
means the right channel arrived later. A result of zero across the qualified windows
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

Owned captures save `source_geometry` after the probe starts. It records
the probe's preferred frame size, the most recently read graph cycle and
queued callback size, and the minimum and maximum positive cycle sizes
seen in the probe trace. Harness and the sweep arm inspector display those
values. They describe the probe stream. The Bluetooth sender's own callback
size and any game request are separate observations. The probe accepts
other valid cycle sizes when the graph runs at 48 kHz, so the same probe
can be used while a game changes its audio request.

The owned capture also records `probe_build` and `recorder_source_sha256`.
The first hashes the running native probe and compares it with the
installed manifest. The second hashes the generated C# bytes sent over
SSH to Windows. The release qualifier checks the Linux executable against
the verified archive. It also checks the C# template and generator files,
reconstructs the C# source and compares its digest to the capture. This
records which source the Deck sent. The sweep compares both recorded
digests across its arms.

After a live capture, **Save window data** saves the selected probe,
input sample rate, matched readings and ADC-relative event positions
from the current run. Use Program or Reference in the live harness to
replay waveform integrity with `replay.py score`. The export records
the requested duration even if the recording stopped early. The scorer
reports actual coverage. Window exports and examples contain derived
measurements. Keep raw audio and native packet traces separately if
you need to reanalyze the signal itself.

### Compare a cut with the sender trace

During a Program or Reference capture, use **Mark audible cut** in
Tuning when you hear an interruption. Save the packet trace soon after
the event. It retains at most the last minute. Save the recording's
Harness windows as well, or use the retained sweep-arm window export.

```sh
python3 -B research/methods/replay.py trace-incidents edge-capture.json \
  --trace edge-packet-trace.json
```

The capture's `host_clock_generation` matches `generation` in traces
saved by the same service session. Each window can contain
`edge_event_timing` entries. The zero-based `edge_event_index` refers
to `gap_comparison.edge_events` in that window. Its `onset_deck_ns` pair
gives the lower and upper Deck monotonic timestamps for the detector's
estimated onset. These bounds use the native ADC packet timestamp and
the bracketed Deck–Windows clock exchange. The detector's own onset
resolution is separate. A candidate can have clock bounds even when
the pair's audio delay is unavailable.

The replay lists overlapping sender-window IDs and keeps listening
markers as separate observations. The largest write gap is a summary
over its entire sender window. An overlap identifies where to look in
the trace. Bluetooth delivery and the time of an individual write within
that window remain unobserved. Overlapping waveform windows can repeat an
event. Use the continuity scorer for merged event counts. An empty list
of overlapping IDs can mean the trace no longer covers the onset.
Candidates without clock bounds are counted separately.

### Window readback and gameplay phases

Each new window records `edge_match_status` and `deck_match_status`
alongside its existing paired `reason`. A pair can lack timing even
when both inputs match, for example while a weak match awaits confirmation.
The Harness and sweep summaries count one primary reason per rejected
pair and retain per-input flag counts independently. A window can
contribute to both input counts. Older receipts may lack the input
breakdown.

The panel binds window downloads and Stop requests to the recording
displayed on the chart. For API use, read `id` from `GET /api/harness`,
then request `GET /api/harness/windows?recording=<id>` or send
`{"recording":"<id>"}` to `POST /api/harness/stop`. If another capture has
replaced it, the service responds with `409`. Omitting the ID targets
the current panel capture. Standalone captures have their own controls.

For a gameplay comparison, start a manual capture before opening the game.
Choose **Game running** after the game reaches the state you want to
measure. Choose **Game closed** after you exit it. Keep the probe playing
through all three phases. Harness shows each phase's timing and matched
window count, and draws the chosen boundaries on the chart. Take a fresh
capture for the next game. These labels are manual and do not detect the
game's exact launch or exit time. They leave the game's audio settings alone.

Exports with markers contain `game_markers` and `game_phases`. Each marker
uses the most recent analyzed window's ending frame on the resampled ADC
timeline, also reported as `t_s`. Phase summaries include only windows
fully inside that phase. Windows that straddle a marker and startup data
remain in the full export. Before the first marker the capture has the
ordinary full-run summary. Phase timing is descriptive and does not issue
a continuity or release qualification verdict.

Recompute the phase comparison from a saved export using the same
window boundaries as the panel.

```sh
python3 -B research/methods/replay.py gameplay edge-capture.json
```

For each phase the report gives the three latency series, paired window
counts and seconds covered by those windows, plus the median difference
from before gameplay. It also reports available waveform coverage, event
flags, sender epochs and observed Edge callback sizes when present.
Overlapping windows count
their shared time once. The report labels an incomplete pair of markers
and records the original capture state and export SHA-256.

**Download latest saved manual capture** opens the most recent panel
capture with windows, including after a service restart. The service
also saves a capture that reaches its scheduled end as the last completed
run. If a later capture stops early, **Download last completed manual
capture** still opens the finished run. Both downloads contain derived data
and the capture ID. Reaching the scheduled end says how the recording ended.
Run the qualifier separately to check latency, coverage and continuity.

The files are `latest-capture.windows.json` and
`latest-completed-capture.windows.json` under the `dualsense-edge-lowlatency`
state directory (`XDG_STATE_HOME` or `~/.local/state`). Each has a 16 MiB
limit. When both names point to the same capture, they share one copy on
disk. A capture with no windows leaves previous files available. Use
**Save window data** to keep an individual run past the next capture.
The exported `state` distinguishes `idle` after reaching the scheduled end,
`cancelled` after Stop, and `error` after a failure. Earlier exports used
`idle` for both scheduled and manual stops. [API usage](../docs/AUTOMATION.md#start-follow-and-save-a-run)

Bluetooth captures include `capture_context` observations with the sender's
reported settings, frame size, stream and re-prime generation, plus the
onboard adapter's observed Classic page scan state and the panel's scan
experiment status. The save includes the
first and up to 128 most recent observations. Missing or stale readback is
`null`. Native USB captures have no Bluetooth sender or scan context.

For release qualification, a window must start at or after its context's
recorded boundary and end by the next context boundary. The scored
interval must keep one confirmed sender launch, stream and completed
re-prime generation. This ties each scored window to the recorder's
observations. The boundaries express when the host observed a state.

`page_scan_timing` holds one read of the onboard adapter's programmed
interval and window before the probe plays. Its timestamp is separate
from the scan enablement observations. Each slot is 0.625 ms. With
interlaced scanning, the programmed window alone does not give total
scan airtime. When the adapter does not supply values, timing stays
`null` and capture continues. If both sweep arms have a reading and
their programmed values differ, the timing comparison is marked
unconfirmed. Repeated readings of on/off state during the probe do
not repeat the interval and window query.

The sender observation includes a per-launch ID and, once the sender's
telemetry stream is bound to that launch, the SHA-256 read from its
running executable. The build record keeps the manifest's declared
executable hash, source revision and manifest digest separate. The
comparison is `null` when either executable hash is unavailable.
[Linux executable readback](https://man7.org/linux/man-pages/man5/proc_pid_exe.5.html)

Each window's `capture_context_id` identifies its sampled context.
If a window includes PCM received before the latest change was observed,
it carries `capture_context_boundary` and lacks a context ID. The context
records the converted frame position reached by the input when sampled
as `observed_after_adc_frame`. `host_elapsed_s` uses the Deck clock.
Windows may still have been buffered before delivery. Use a guard interval
when attributing a physical change to one precise time. The live summary
combines timing across the run. `last_sender_observation`
records the last actual poll and its host time even when the context did
not change. It describes the sender at that observation, which may precede
the final captured sample.

```sh
python3 -B research/methods/replay.py score exported-windows.json --context 2
```

This scores only the windows labeled with observation 2. Coverage still
uses the requested full capture duration, so a selected part of a longer
run can have partial coverage. Without `--context`, replay includes all
saved windows and reports the number of observed settings or scan states.
For the 488-second qualification recording, set the score span explicitly.
A settling allowance moves the start to the first fully timed window
within that allowance. The result reports whether it found a timing
window and how many opening windows it excluded. Coverage checks use
exact analysis frame counts before converting to seconds for display.

```sh
python3 -B research/methods/replay.py score exported-windows.json --duration 480 --settle 2
```

Use `qualify` with the archive verifier's JSON receipt to check the
release evidence. It matches the observed executed sender, manifest and
probe against the verified archive and checks the captured interval for
the expected mode, observed scan state, inactive scan experiment and
paired coverage. Qualification waits up to two seconds for a confirmed
paired window. Run the qualification from the extracted candidate or
from matching source files. It checks the loaded probe and scoring code
against the archive verifier receipt before scoring. The result records
those source digests, the window export digest and the archive
verification receipt digest so a review can use the same inputs.
[Release qualification procedure](../docs/RELEASE-CHECKLIST.md#qualify-the-default-headphone-profile)

Add `--public-summary` to generate a release attachment with the same
verdict and exit status. It includes aggregate timing, coverage and
event counts, the verified package and method digests, and scan
interval and window values if recorded. Keep the full report and window
export for private replay. The summary cannot be replayed by itself.

**Sweeps → Save sweep data** exports the selected run's recorded arms,
including those older than the 50 rows shown in the panel. A saved
checkpoint may have an interrupted status even if every planned arm
was written. Each arm records the requested
profile, sender observations and `capture_format` with recorder mode,
input and analysis rates, probe PCM digest, and timing basis. If page
scan changes during an arm, the panel marks that arm unconfirmed. If the
scan state, capture format or probe differs from the reference, the JSON
retains observed timing under `observed_summary`. The table excludes
that timing from comparison, and the arm inspector shows its median,
p90 and exclusion reason. An individual window download stores
`sweep_comparison_state` and `sweep_comparison_message` alongside the
recording state. When unavailable throughout, page scan remains
explicitly unverified for the comparison.

`sweep_arm` identifies the run and arm that produced a capture. Sweeps
shows the live chart once its capture matches the current run and arm.
Between arms, the panel can retain the previous data in Harness while
the next recipe starts.

### Replay a saved sweep arm

With **Keep window data for each arm** enabled, an arm with captured
windows keeps one `.windows.json.gz` file beside the run receipt in the
private Deck sweep state directory. The inspector shows the compressed
file's SHA-256, size and window count. Downloads preserve those compressed
bytes. Save the result receipt too if you need the original comparison
summary for all arms.

```sh
sha256sum downloaded-arm.windows.json.gz
gzip -dc downloaded-arm.windows.json.gz > downloaded-arm.windows.json
python3 -B research/methods/replay.py score downloaded-arm.windows.json
```

For an arm recorded using the 488-second capture setting, pass
`--duration 480` to score a 480-second span.

The arm file uses the same window format as Harness. It includes the
requested `sweep_profile` and `sweep_comparison_state` alongside the
recording metadata. A partial or unconfirmed arm can still have useful
timing windows. Its comparison status stays visible even when the
standalone scorer finds matches. Release qualification uses a Harness
capture of the saved player profile. The files contain derived measurements
without PCM recordings. A storage failure reports an error and stops the
sweep. Prior arm checkpoints remain available.

For Program and Reference, a finished arm includes `continuity` in its
summary. `assessed_seconds` is the union of windows with an accepted pair
and available waveform analysis on both branches. `candidate_clusters`
merges Edge-only event spans within the same capture epoch using a 100 ms
gap, so overlapping windows do not count the same event twice. A null
count means the screen could not assess a candidate count. The screen
also counts windows with an event whose branch could not be attributed.
This screening summary uses the retained windows. The offline scorer can
apply its own fixed interval and startup exclusion to a saved capture.
An interrupted or unconfirmed arm can retain its partial screening
summary under `observed_summary` without entering the timing comparison.

Local window exports and sweep arms can include `other_playback`. Its
`latest` and `peak` fields count distinct other playback streams linked
to each measured sink. `host_elapsed_s` is the time of the latest snapshot
since the consumer began, on the Deck host clock. The observation comes
from the probe's existing PipeWire route check. It neither measures audible
level nor identifies which Windows capture frames might contain a mix.
[PipeWire graph link fields](https://github.com/PipeWire/pipewire/blob/master/src/tools/pw-dump.c)

The [measurement history](MEASUREMENT-HISTORY.md) shows how capture
period changes affected the absolute readings.

## Follow standalone captures

The panel and the standalone recorder use the same Deck user's
`$XDG_RUNTIME_DIR/edge-paired-pcm.lock`. A recorder takes an exclusive
nonblocking `flock` before opening the probe and holds it through teardown.
The panel holds that reservation across all arms of a sweep. While an
external process holds the lock, the panel displays the standalone chart
and rejects new captures, profile application, controller selection,
manual re-prime and requests to enable the Classic page scan experiment.

A compatible recorder atomically replaces `edge-paired-chart.json` in the
same directory. Publish a regular file owned by the Deck user, with mode
`0600` and at most 128 KiB. The panel reads the following fields.

| Field | Meaning |
|---|---|
| `external_capture` | JSON `true` identifies the standalone feed. |
| `written_ms` | Deck monotonic time in milliseconds when the recorder published the file. |
| `state` | `starting`, `waiting`, `measuring`, `stopping`, `idle`, or `error`. |
| `samples` | A chronological list. The panel reads at most the most recent 240 rows. |
| Row `time` | Unix time in milliseconds, used for positioning points on the chart. |
| Row `delay_ms` or `delta_ms` | Paired Edge minus Deck delay in milliseconds. Negative values are valid. |
| Row `deck_ms`, `edge_ms`, `uncertainty_ms` | Optional estimates from the recorder. Omit unavailable values. |
| Row `epoch` | Optional nonnegative integer. Change it after a capture break so the chart doesn't draw a line across the gap. |

An active recorder that has published no fresh chart for 3.5 seconds appears
as waiting. After release, a final `idle` or `error` chart can remain visible
for up to ten minutes or until a newer panel run. Each summary describes the
displayed feed's recent windows. Older paired-only feeds leave individual
jack estimates empty. Full-run exports stay with the standalone recorder.
