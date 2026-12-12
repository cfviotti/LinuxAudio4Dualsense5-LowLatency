# Tune the DualSense Edge audio path

Open **Tuning** and choose **Compact tuning lab**. The controls below
start from the named FE24 recipe. **Settings readback** is available in
both Playback and Tuning. The Saved column shows the recipe persisted on
disk. Requested shows the values supplied to the current sender, including
temporary sweep recipes. Confirmed shows values available from fresh sender
telemetry. Each column uses its own settings to determine when a control is
**Inactive**, such as fixed trim with adaptive feedback. **Unconfirmed**
means the sender has supplied no current value. The Confirmed cell flags
any observed difference from the request. Fixed values such as the FE byte in the
reference recipe stay visible. Confirmation can lag a live change or remain
unavailable while audio is idle. The editor keeps a separate draft while a
sweep runs.

The panel retries its first connection while the audio service starts. An
open tab reconnects when the service restarts with the same interface and
settings schema.
Pending actions need a fresh check before retrying. If you were
editing, compare the draft with the saved values and choose **Keep this
draft** or **Reload saved profile**. Keeping a draft updates its reference
point. **Apply changes** still controls activation. If an update changes
the interface or settings schema, the tab pauses its controls and offers
**Reload panel**. Reloading clears unsaved edits and keeps saved profiles.

| Control | Scope |
|---|---|
| FE byte, compact byte 8 and headphone gain | Set when the compact sender starts. The lab accepts FE 0–255 and byte 8 values 24, 28, 32, 33 and 34. The compact sender confirms byte 8 before the startup reset. The reference profile uses 32. |
| Opus mode | Selects restricted low delay or audio encoding. The sender can change encoders during playback. |
| Packet timing | Choose cadence relative to the incoming source block, or enforce a fixed minimum spacing between writes. Switching timing policy restarts audio. |
| Phase margin and worker polling | Apply in phase pacing mode. Polling at 250 µs occurs close to the expected source block. The worker uses a 1,000 µs interval outside that region. |
| Fixed minimum spacing | Applies in fixed spacing mode. A value of zero leaves that pacing gate disabled. |
| Feedback | Use adaptive byte-65 correction or choose a fixed trim in the recorded experimental range. The diagnostic value is the active host rate correction. |
| Sender telemetry interval | Controls how often the sender publishes timing and packet statistics. The chart's screen refresh is independent. |
| Re-prime sender | Requests a bounded queue and encoder re-prime from the active sender. The acknowledgment counter shows whether the sender resumed. Expect a brief interruption. |
| Restart sender | Opens a fresh stream using the saved profile. Diagnostics offers this separately from re-prime for comparisons that need a fresh start. Finish any capture before restarting. |

The service can restore a previous working profile when the requested
sender fails to open. If the requested profile turns the microphone
off, a failed start keeps that setting off.

The sender retains the Edge-only 512-frame schedule and 512-to-480
sample conversion. Its format is compact report 0x34. The optional
playback and mic lab has different report requirements. Profiles verify
their mode and the settings available to it before applying. Exports
include the full recipe and schema version.

Byte 8 values 33 and 34 were used in earlier experiments. They need
their own latency and continuity measurements with this release sender.
[Historical byte-8 build checks](../research/archive/senders/README.md#how-the-timed-candidates-were-prepared)

Turning off bass vibration resets its level, cutoff and gain in the
draft. Save a bass-enabled recipe first if you want to recall those values.
Apply and Restore report their result beside the button. Confirm active
settings in **Settings readback** after the sender responds.
If the service restores a previously confirmed profile after a failed
Apply, the panel shows the reason in **Settings readback**. Your attempted
values stay in the editor so you can change them or save the draft.

The compact sender latches FE when it starts. Its guard stops audio if
the live control file disagrees with the latched report value. This is
why applying a different FE in this build restarts playback.

Turn on **Start a fresh sender on Apply** to restart for a comparison even
when the changed settings normally update live. The editor previews the
effect before saving. The choice applies to edits from this tab, and the
saved recipe keeps its usual format. Use **Restart sender** in Diagnostics
to repeat the same recipe without editing it. A restart can interrupt an
active probe if its Edge output disappears.

## Keep a recipe for later

In **Tuning → My recipes**, name the current draft and choose **Save draft
as new**. **Load into editor** opens it for review. Use **Apply changes** to
activate it. To update a saved entry, select it, review the editor, then
choose **Replace with current draft**. Remove applies to the named entry in
the library. Use **Restore tested FE24** when you want to apply the full
reference recipe.

My recipes refreshes while Tuning is visible. If another tab or API
client changes the selected recipe, the panel asks you to select it
again before replacing or removing it. Your draft and any name you typed
stay in place.

**Export recipe** includes the name, a resolved recipe, the settings schema,
the overrides relative to that version's defaults, and the sender build
identified by the package at save time. You can open the file on another
Deck with **Open profile**. The editor reports defaults added by migration
and a different sender build when both package hashes are available. Use
the recipe with an independent measurement before transferring results
between builds.

Controller selection and enabling the optional page-scan hold are
available after a measurement finishes. An active hold can be turned off
at any time. During a sweep, changing the scan state can invalidate the
current comparison.

Sweeps keep their profiles in memory while the saved player profile
remains on disk. Choose **Restart the sender every time** to include a
fresh sender session before every arm, including the reference. The
default restarts only when the settings need it. Receipts record the
choice and the sender stream observed during each arm. Enter individual
numbers and inclusive ranges together, for example `23-26, 28`.
If the saved profile changes, Sweeps keeps your entries. Change or remove
any setting marked **Unavailable**, then preview again with the new base.
To compare specific mixtures, choose **Run a custom sequence** and enter
an ordered JSON list such as `[{"fe":23}, {}, {"fe":25,"phase_margin_us":700}]`
with the compact lab as your base. The sweep plays the base first, then
applies each entry independently to that base. The empty object repeats
it. This keeps deliberate repeats and skips unscheduled combinations.
[Local automation guide](AUTOMATION.md)

The results table follows the current sweep by default. Use **Run to view**
to open a saved run while another sweep is active. **Earlier results**
steps back through the selected run, and **Latest arms** returns to its
newest 50 arms. Select **Follow current sweep** to return to the live results.
**Save sweep data** exports the selected saved receipt, including retained
arms from an interrupted run. A new receipt includes the full planned
sequence even if playback stopped before an arm finished.
**Older saved runs** pages through the list.

The reference result stays visible while you page through the selected
run. Select an arm number or **Inspect reference** to see its full
requested recipe and capture details. **Copy to tuning draft** checks
the recorded recipe against the installed controls before opening it in
Tuning. Use **Apply changes** to activate it. Earlier receipts without a
recorded profile version are available for inspection.

If a comparison is unavailable but the recorder measured delay, its row
shows **Observed only**. Open the arm to read the Deck, Edge and paired
median and p90, along with the reason the timing was excluded from the
comparison. Use the reference and its capture conditions when deciding
whether to repeat an arm.

Enable **Keep window data for each arm** before previewing to save
compressed measurement windows alongside the results. Open a completed
arm and select **Download window data** to rescore it offline. This adds
disk usage and retains derived measurements. The audio recordings stay
outside these downloads. [Replay and file format](../research/CAPTURE-FORMAT.md#replay-a-saved-sweep-arm)

For Program and Reference, the results show Edge-only interruption
candidates alongside the delay and the number of seconds the waveform
screen could assess. The detector merges adjacent observations of a
single interruption. A short or unscored interval gives limited evidence
about stability, even when latency is low.
Sender telemetry measures host activity and does not
establish Bluetooth delivery or jack continuity. [Recorder setup](../research/RECORDER.md)

## Watch a change while you tune

**Sender packet timing** shows the longest gap between host writes and the
longest write in each published window. The dashed line shows the nominal
10.67 ms cadence for 512 frames at 48 kHz. The display leaves gaps between
sender instances and where it missed samples. **Display refresh** controls
the browser's updates. The sender's telemetry interval controls how often
there is a new window to display.

The latest sample stays available after a stop or restart and is labeled
as recorded until the active sender supplies a new sample. The sender
reports its cumulative counts of callbacks with a size other than 512,
partial blocks carried into later callbacks, and source frames refused
when the queue fills. The re-prime counters show requests, starts, and
resumes separately. These counters describe the host path. Use Harness to
check whether a change affected the audio at the jack.

**Measured jack latency** shows the same three series as **Harness** while
a probe is running. It identifies an unavailable pair and a stopped
measurement separately. If the panel loses live readback, recorded
readings remain on the chart while live controls wait for a fresh
response. If a command times out, check the current state before trying
it again. Harness also shows the latest window's branch
levels, probe match scores and rejection reason when the local recorder
supplies them. The latest absolute timing uncertainty has its own
window timestamp. Use **Mark audible cut** to record what you heard
on the sender timeline. The marker uses the Deck's button-receipt time and
is separate from waveform event detection. **Save trace** exports the last
minute of host observations and markers. Save it shortly after a cut,
then save the Harness window data. The capture can place an Edge waveform
event on the sender timeline when the clock alignment supports it.
[Compare the two exports](../research/CAPTURE-FORMAT.md#compare-a-cut-with-the-sender-trace)
