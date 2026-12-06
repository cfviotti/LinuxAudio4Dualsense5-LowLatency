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

Keep the same input gain, output volumes and recording mode when
comparing runs. Windows monitoring should be off. Charger and ground
noise can change the capture floor and may be audible without any
Bluetooth interruption.

## Configure SSH and the capture endpoint

Set up a normal OpenSSH alias on the Deck for the Windows recorder. The
alias must already work with key authentication and the correct host key
recorded. The harness runs standard Windows PowerShell under that account.
Keep the capture endpoint available in that account's Windows session.

Create `~/.config/dualsense-edge-lowlatency/recorder.json`, or the
equivalent under your `XDG_CONFIG_HOME`.

```json
{
  "ssh_host": "my-capture-pc",
  "line_in": "Line In (your device name)"
}
```

The endpoint must match one active Windows recording device by exact
name. The recorder verifies its Windows device ID before opening a
bounded stereo stream. The user chooses the USB or Bluetooth Edge
headphone output in SteamOS before starting. The player links its two
source channels directly to the two exact sinks.

## Read the chart

**Edge minus Deck** uses the two simultaneously captured signals.
The individual jack series also need agreement between the Deck source
timestamps and Windows capture timestamps. A gap in either absolute
series means that the timing data was insufficient. Recorder timing and
conversion affect the absolute reading. The summary counts overlapping
score windows, so multiple flags can describe one physical event.

All three lines show the current run. The service retains a bounded
number of measurements in memory and leaves the Windows PCM in the
capture pipeline. The Deck writes the synthetic probe and short-lived
source timing rows to its own cache during the run.

This is the first port of the live measurement workflow. Comparing
recorder implementations, selecting exclusive capture and automated
sweeps are covered by the research history and release checklist.
