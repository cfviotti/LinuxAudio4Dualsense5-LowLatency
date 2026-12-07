# Windows Line In recorder

Use the Windows WASAPI stream when measuring both jack outputs on one
hardware clock. The Deck's normal audio service and player controls work
without a recorder. Enable **Harness** only when the electrical capture
rig is connected and Windows input monitoring is off.

## Connect the two channels

The tested rig sent the Edge's jack to the left input channel and the
Deck's 3.5 mm jack to the right. Use a stereo Line In and a breakout
that exposes separate signal conductors. Verify the map by sending a
quiet signal from each device alone. A stereo cable into a single
controller jack is useful for testing stereo fidelity, while the two
branches described here compare the timing of two separate devices.
[Breakout contacts and solo playback](RIG.md#wire-the-three-plugs)

Keep the same input gain, output volumes and recording mode when
comparing runs. Windows monitoring should be off. Charger and ground
noise can change the capture floor and may be audible without any
Bluetooth interruption.

## Configure SSH and the capture endpoint

Set up a normal OpenSSH alias on the Deck for the Windows recorder. The
alias must already work with key authentication and the correct host key
recorded. The harness runs standard Windows PowerShell under that account.
Keep the capture endpoint available in that account's Windows session.

In **Harness → Windows recorder**, enter the Deck SSH alias and the exact
Windows input name, then select **Save recorder**. The first probe checks
the SSH connection and endpoint. The same setup is available to Sweeps,
which keeps the recorder selected when the sweep starts for all of its arms.

The panel stores these fields in
`~/.config/dualsense-edge-lowlatency/recorder.json`, or the equivalent under
your `XDG_CONFIG_HOME`. You can also create the file directly.

```json
{
  "ssh_host": "my-capture-pc",
  "line_in": "Line In (your device name)"
}
```

The endpoint must match one active Windows recording device by exact
name. The recorder verifies its Windows device ID before opening a
bounded stereo stream. In **Harness → Probe output**, choose **Edge
Bluetooth**, **Edge native USB**, or **Follow SteamOS output**. For
Bluetooth, wait until Playback shows the LowLatency headphone output.
For native USB, plug in the controller's USB data cable. If multiple
native Edge outputs are available, select the intended one in SteamOS.
The probe links its two channels directly to the Deck and Edge jacks and
leaves game audio on its existing route. The measurement summary shows
which route the probe actually used. The Harness checks that
the output belongs to the current sender before opening the recorder. If
the sender or its probe links change during measurement, the Harness
ends that run and keeps the windows it already captured.

If recorder startup fails, Harness reports the last stage it confirmed.
An SSH key error points to the saved alias and Windows account. An input
lookup error points to the exact active Line In name. If Windows verifies
the input and stops before streaming, check the stereo mix format and
whether another app has the input in exclusive mode. A separate message
reports unsuccessful cleanup. The panel displays fixed diagnostic messages.
The Deck keeps a small prefix of the error output in memory during the attempt.

## Read the chart

**Edge minus Deck** uses the two simultaneously captured signals.
The individual jack series also need agreement between the Deck source
timestamps and Windows capture timestamps. A gap in either absolute
series means that the timing data was insufficient. Recorder timing and
conversion affect the absolute reading. The summary counts overlapping
score windows, so multiple flags can describe one physical event.

**Windows without paired timing** groups the primary reasons for missing
delay readings. **Edge input flags** and **Deck input flags** count
the matches checked on each side. One window can flag both inputs.
Clipping means the captured digital samples were near full scale. It
can make a timing window unusable. The Edge-only continuity screen
tracks a separate set of waveform events.

A mid-stream Windows data-discontinuity flag or a jump between trustworthy
device positions stops the probe and preserves the earlier readings.
A timestamp error can leave a gap in the individual jack estimates while
paired audio still matches. [Windows capture flags](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/ne-audioclient-_audclnt_bufferflags)

All three lines show the current run. The service retains a bounded
number of measurements in memory and leaves the Windows PCM in the
capture pipeline. The Deck writes the synthetic probe and short-lived
source timing rows to its own cache during the run.

**Other linked streams** counts the applications connected to each
measured output at the last route check. If a game or music makes the
probe hard to match, turn its audio down in the app and keep the probe
on the same outputs. Linked streams can be muted or silent. The packaged
probe does not change another app's mute or output. [Game measurement history](MEASUREMENT-HISTORY.md#remote-play-and-persisted-mute)

For a clean bench run, let the Steam side-menu sound finish after waking
the controller, then start the probe. Mixer audio can cover part of a
probe window on just one branch. The historical recordings include a
case where the probe was still present beneath the menu sound.
[Source-matched example](TRANSPORT-DIAGNOSTICS.md#when-the-steam-side-menu-interrupted-probe-matching)

The staged recorder uses WASAPI shared mode. The
[recorder comparisons](MEASUREMENT-HISTORY.md#why-the-individual-jack-numbers-moved)
also cover the exclusive-mode research measurements. Refer to
[offline replay](CAPTURE-FORMAT.md) to analyze a saved WAV without the rig
or to inspect the live stream and saved window formats.

## Why the early recorder changed

On November 10 the first quiet WASAPI trial returned stereo at 44.1 kHz
with 32-bit float samples. It logged 219,618 frames in 498 packets, with
a discontinuity only on packet zero and no later device-position gaps
or QPC reversals. Two short DirectShow attempts requested stereo at
48 kHz and 16-bit. They timed out at the 15-second readiness gate before
either produced an accepted recording. The gate watched WAV growth and
could not distinguish a slow writer from missing input. The guarded
retry verified cleanup of its own writer and temporary output.

The files that succeeded came from different times and stream formats.
This established a usable WASAPI capture path and exposed a limitation in
the older readiness check. It did not measure an API effect on capture
gain or headset latency.

## Sweeps

Use **Sweeps** to preview how many profiles a set of axes produces.
In Compact tuning lab, choose the FE byte and enter 23, 24, 25, 28.
Use the six-second Harness option for screening and repeat promising
settings under longer matched conditions before drawing reliability
conclusions. The reference profile is first. Each candidate temporarily
changes the running recipe while preserving the saved player profile.
Sweeps use the Bluetooth headphone sink as the explicit destination.
Each arm plays the probe to start the sender, then waits for fresh
settings readback and a completed re-prime. The receipt records the
readback used at the start of scoring. If a sender never confirms its
settings or the readback changes mid-arm, the sweep records the reason
without comparing its timing. The Harness page displays the current arm.

The sweep retains complete per-arm recipes and aggregate measurements
under `~/.local/state/dualsense-edge-lowlatency/sweeps/`, or the
equivalent under `XDG_STATE_HOME`. The results table follows the current
run and shows up to 50 arms at a time. Choose a saved run to review its
measurements and export its receipt after a restart or during a new sweep.
An unavailable or partly matched arm should be interpreted with its
measurement coverage. Use the short-screen counts and p90 to select
candidates for endurance runs. Sender readback verifies the requested
configuration on the host. The paired Line In capture measures the
electrical output.
