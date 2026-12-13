# Release checklist

Use this checklist to qualify future builds and hardware setups. The
initial Edge release uses a clean-account installer check. First pairing
on a factory-clean Deck and standard DualSense compatibility remain open.
The detailed procedures cover those checks, recovery and measurements.

## Next release checks in order

The `9aed5ac` draft has evidence from a prepared Deck with an existing
Bluetooth bond. It waited correctly when the Edge was disconnected.
It also passed the Remote Play timing, PS-button, wired-volume-slider,
and physical Harness checks. The newer `3005af1` review build passed
live output-name checks. Keep each result with its source and manifest.
[Hardware results](../research/HISTORY.md#4-qualification-and-its-limits) · [Newest verified review build](https://github.com/cfviotti/LinuxAudio4Dualsense5-LowLatency/actions/runs/49055364358)

1. **Verify the archives.** Pick the shipping candidate and a distinct
   predecessor. Verify both against their source commits and compare the
   running sender to the candidate manifest. Preserve the existing
   research Deck pairing and use a separate unpaired SteamOS test setup
   for first-use qualification.
2. **Install and pair.** Install as the regular user before the first
   pairing. Confirm a new account starts with FE29, and that each explicit
   installer choice selects the expected recipe and startup scan setting.
   The service should wait with no Edge output. Pair in SteamOS,
   plug the headset into the Edge, choose the new output, and confirm
   stereo playback at the jack without launching a second sender.
3. **Exercise the everyday controls.** Hear ordinary game audio at the
   Edge jack and verify face buttons and both sticks in a local game
   and a Windows stream. Check native game rumble. Try headset unplug
   and replug, controller idle sleep and wake, Deck suspend and resume,
   and reboot. Confirm the expected output and sound return, gain and
   mute are preserved, and the scan hold restores or reapplies as
   appropriate. Check Steam menu sounds before and after game exit,
   physical volume buttons, and the Deck's speakers and wired jack.
   Check panel touch and controller navigation. Desktop Mode launcher
   testing is deferred.
4. **Run the exact candidate's latency and recovery checks.** With
   the tested FE24 scan hold, require 480 continuous scored seconds,
   paired p90 below 11 ms, zero detected Edge-only cuts, and zero
   unresolved windows. Check hold renewal and route-away restoration.
   Measure before, during and after one local game and one Windows
   stream using a consistent probe. Verify the actual sender profile
   and restore the game's audio settings.
5. **Exercise update, rollback, and removal.** Use the two distinct
   archives below. Verify the active manifest and launch path after each
   transition. Restore the normal SteamOS outputs after uninstall and
   verify actual menu audio and volume behavior there as well. For any
   optional feature described as working, retain its own physical result.
   [Compatibility and current limitations](COMPATIBILITY.md)
6. **Complete the release.** Review the public evidence and tag the source
   commit of the qualified archive. Verify the uploaded installer,
   checksum, receipt, and all public download links.

[Package and archive](#complete-the-package-and-archive) · [Clean install and rollback](#first-install-and-two-version-rollback) · [Detailed verification](#verify-when-the-hardware-rig-is-available) · [Headphone and gameplay qualification](#qualify-the-fe24-headphone-profile) · [Publication](#publish)

## Complete the package and archive

- Review the staged lab controls for speaker, bass vibration, microphone,
  LEDs and spectrum. Check startup, teardown, capability constraints and
  ordinary game-rumble behavior.
- Reconcile the [tuning controls](TUNING.md) with the archived picker
  catalog. Check which controls need their original sender or capture path.
  Review how each control applies and how the UI confirms it.
- Complete the capture workflow around the staged Windows recorder, clock
  alignment, USB/BT route selection and three-series chart. The staged sweep
  runner stores a receipt per arm. Review capture continuity, score validity,
  and how to retain the recorder profile and run metadata. Confirm that any
  game tests restore the exact starting mute state.
- Inventory all experiments and review their public evidence and license
  boundaries. Add wiring illustrations, methods, build recipes, dead ends
  and references. Keep raw examples small, distinct and replayable.
- Run `research/methods/catalog.py --json check` with Python in a fresh
  checkout and its extracted package. Follow a run ID to its result,
  example and original source pins. Reconstruct the stock baseline from
  the upstream C file included in the package.
- Reconcile install paths, dependencies, versions, source, executable hashes,
  and attribution. Check compatibility with a pre-existing upstream service.

## First install and two-version rollback

Keep the two verified archives in separate directories. Record each
package's source commit, archive SHA-256 and manifest SHA-256. The
manifest digests must differ. The installer uses that digest as the
version directory name. Applying the same archive twice cannot exercise
a transition between versions. [Verify a package](BUILD.md#verify-a-package-against-its-source)

1. On clean SteamOS, use your regular account. Record the starting
   audio output, then run `python3 -B install.py check` and
   `python3 -B install.py install` from the **candidate** package before
   pairing. Confirm the service starts. Pair the Edge, plug the headset
   into the controller and select **DualSense Edge headphones (BT-LL)**
   in Gaming Mode. Check menu sound, controller input and volume before
   starting the paired recorder. [Normal install](INSTALL.md)
2. Complete the candidate's [headphone and gameplay qualification](#qualify-the-fe24-headphone-profile).
   Save its evidence before changing packages. Keep that evidence with
   the candidate's receipt.
3. With playback idle and any capture closed, use the commands below.
   Run each command from the named package directory. After each
   transition, record the actual version IDs and run
   `python3 -B install.py status` from the candidate directory.

| From | Command | Expected active version | Expected rollback version |
|---|---|---|---|
| Candidate | `python3 -B install.py install` on the clean account | Candidate | Absent |
| Predecessor | `python3 -B install.py update` | Predecessor | Candidate |
| Candidate | `python3 -B install.py update` | Candidate | Predecessor |
| Candidate | `python3 -B install.py rollback` | Predecessor | Candidate |
| Candidate | `python3 -B install.py update` | Candidate | Predecessor |

The version links are under `~/.local/share/dualsense-edge-lowlatency`.
Read just their manifest IDs for the record.

```sh
root="$HOME/.local/share/dualsense-edge-lowlatency"
for name in current previous; do
  if [ -L "$root/$name" ]; then
    printf '%s %s\n' "$name" "$(basename "$(readlink "$root/$name")")"
  else
    printf '%s absent\n' "$name"
  fi
done
```

Check playback and the panel after returning to the candidate. To finish
the removal check, run `python3 -B install.py uninstall` from its
directory, verify the service and launcher are gone, and check ordinary
SteamOS audio. A two-version pass establishes the package-switch path.
The changed-launcher and changed-unit cases below require packages with
those differences and their own evidence.

## Verify when the hardware rig is available

Follow the [candidate qualification procedure](#qualify-the-fe24-headphone-profile)
for the playback result. The checks below also cover package integrity,
recovery and tuning behavior.

- Compare the package build to the archived exact reference and document
  differences in compiler, dependencies or binary. Confirm the default
  profile fully represents the measured sender settings.
- Compare two package archives from identical toolchains and input bytes.
  Inspect `BUILD.json` for the compiler, linked libraries and GLIBC
  versions. Compare the recorded source tree ID with the release commit.
  Compare a packaged source digest with the corresponding Git blob after
  a build from the frozen snapshot. Confirm a failed package assembly
  leaves its requested output path available for a retry.
  [Build procedure](BUILD.md)
- Compare the pinned-container build from independent clones, including a
  checkout whose directory name contains spaces. Add a disposable local
  Git export exclusion and inherited `MAKEFILES`, `CPATH` and
  `PKG_CONFIG_PATH` overrides. Confirm identical build and package bytes
  and that an output directory symlink is rejected. Record the observed
  archive and sender digests separately from the historical installation.
- Run the source-based archive verifier against each candidate and the
  final downloaded artifact. Record its JSON receipt. Use disposable
  copies to verify that a different source revision, broken checksum,
  unexpected archive entry, or altered source is detected. The verifier
  runs independently of the installer and playback.
- Remove the compiler or dependency versions, or change the Make targets,
  in a disposable build receipt and recompute the package checksums.
  Verify the archive check rejects the changed receipt.
- Compare the qualification method digests in the verified archive receipt.
  Try qualifying a disposable export with a changed scorer file and verify
  the command rejects the mismatch before scoring.
- In a disposable archive, change the recorded glibc requirement for a
  binary and update the manifest and archive checksums to match. Verify
  that the release verifier still rejects the dependency mismatch. Check
  the extracted native probe source and Makefile against the same Git tag.
  Substitute a relocatable object or a binary without the glibc
  interpreter and verify assembly and verification reject it.
- On clean SteamOS, exercise installation before pairing, volume, normal
  audio outputs, controller input, jack changes, sleep/reconnect, updates,
  rollback, reboot and uninstall. Use the regular logged-in account.
- Capture `install.py status` while an Edge is playing, with the service
  stopped, after uninstall, and with activation recovery pending. Confirm
  the summary reports service state, automatic start and pending recovery
  where applicable. Check that sharing it reveals no process arguments,
  controller address or journal lines. Check exit status for each state.
- Launch the panel from the Desktop Mode application menu with the
  installed service running. Check default and custom `XDG_DATA_HOME`
  settings. Install two packages with different launcher contents and
  verify update and rollback leave the launcher for the active version.
  Simulate an interruption after activation and before launcher update.
  Confirm a later update recognizes the untouched launcher. Uninstall from
  an older extracted package and confirm the current launcher is removed.
  Repeat with a user-edited entry or a symlink and confirm it is kept.
- Interrupt uninstall after the unit file is removed and again after some
  package files are deleted. Retry from the extracted package. Check for
  a clean service removal, a completed cleanup and retained user recipes.
  Confirm a version directory containing unrecognized files is preserved.
- Exercise the read-only package check with a clean Deck and before pairing.
  Use a disposable copy to verify checksum errors and invalid package
  entries. Confirm installer failure happens before file staging or a service
  change when a playback prerequisite is missing. Include a shell that can
  query systemctl without reaching the same user manager over D-Bus.
  Remove the execute bit from one lab sender in an extracted package and
  then in an existing staged version. Check that neither can be activated
  and that the current service continues using its previous package.
- With LowLatency absent or stopped, occupy its loopback port from an
  unrelated process. Verify Check and Install report the port and leave
  the install files and services alone. Close that process, then verify
  Check can proceed and Update accepts a running LowLatency service.
- In an isolated account, compare the read-only dependency report with the
  verified package receipt. Check a missing playback library and a missing
  recorder library independently. Verify that the playback dependency
  stops activation and that the recorder dependency only affects the
  optional readiness report. Include a recorder with a higher glibc
  requirement and a preview package that predates the dependency receipt.
  Expose a required library only through the caller's `LD_LIBRARY_PATH`
  and check that setup still rejects it. Check that an older or missing
  service interpreter fails preflight even with a supported caller Python.
- Verify the conflict check with upstream's Bluetooth unit active and
  with it enabled but stopped. Confirm LowLatency activation works once
  the upstream unit is stopped and disabled. Compare upstream's unit and
  saved configuration before and after switching both ways. Cover explicit
  `not-found` on a clean Deck and an unreadable or incomplete manager reply.
  Only the former should pass the absence check.
- Queue a job for the disabled upstream sender while staging and again
  immediately before LowLatency starts. Confirm that setup detects each
  job. If the previous LowLatency service was active or enabled, check
  that recovery restores the files and waits for the conflicting job or
  upstream enablement to clear before restoring playback or boot start.
  Confirm `status` reports pending recovery and returns a nonzero code.
  Clear the conflict in the verification account and retry `recover`.
  Repeat for a first install and confirm the partial service is removed.
  Change the LowLatency unit during staging and verify that setup preserves
  the edit.
- Start LowLatency while the old research sender holds the controller lock.
  Stop the research sender normally and confirm LowLatency connects without
  a service restart. In a disposable runtime directory, retain its cleanup
  marker after releasing the lock and verify LowLatency waits for the
  previous install's recovery.
- During an update on the verification system, occupy the panel's port
  temporarily. Verify the installer reports the launch error and returns
  the previous install. Release the port and verify a normal update.
- Verify that rollback restores the previous package and unit after an
  update with a unit change, preserves a locally edited unit, and restores
  the previous enablement and running state after a failed update. Cover an
  existing disabled service and an existing enabled but stopped service.
- Check installation and rollback with valid saved profiles in the
  candidate's format and older supported formats. Try a corrupt JSON file
  and a format newer than the rollback target, then confirm both are
  preserved and setup stops before changing the service.
- In an isolated user service manager, check a missing unit, an alternate
  same-name unit, an alias and a runtime mask. Confirm setup distinguishes
  each from an owned service and leaves the other unit alone. Check the
  resolved path after reload and the enabled and active states after
  activation. Include recovery after writing the unit but before its first
  reload, recovery when the manager cannot find the installed directory,
  a failed first start with a stale runtime record, and a conflicting unit
  that appears during an interrupted update.
- Add unit overrides in the isolated manager. Check that an unrelated
  setting can coexist with the package and that an override of `Type` or
  `ExecStart` stops activation, including changes to command prefixes.
  Cover first install, same-version reactivation and recovery to an early
  preview unit that used the default `simple` type. Include recovery from
  a queued start while the unit still reports `inactive`. Preserve the
  override files.
- On a verification system, terminate the installer during first install and
  update after the links change and before startup completes. Confirm `status`
  reports the pending activation. Run `recover`, verify the old package links,
  unit, enablement and running state, and retry the intended install or update.
  Also check that recovery preserves an unexpected edit to the unit and that a
  second interrupted recovery can resume from the pending record.
  Interrupt an update before it writes the candidate service file, then
  remove the candidate directory in the isolated account. Verify recovery
  can still restore the previous, intact package and service file.
  Repeat first install, same-version install and interrupted update recovery
  with a symlinked home data directory such as `~/.local/share` in the
  isolated account. Confirm the installer can still read its version links
  and uninstall cleanly.
- Connect two Edges and verify that **Automatic** waits. Select each Edge
  in turn, then disconnect and reconnect the preferred one. Verify the
  output has one sender at a time, never follows the other controller
  while the preference is set, and preserves the preference after reboot.
- Confirm a working profile, disconnect the Edge, then save a profile
  whose sender fails on the next connection. Reconnect the same Edge
  on the same adapter with a different HID node number and verify that
  playback restores the confirmed profile. Repeat with another Edge or
  adapter and verify the service does not use the original fallback.
  Exercise a temporary sweep arm failure and check the saved profile.
- Start and stop a manual probe from the panel. Check controller selection
  and page-scan enablement follow capture ownership when moving between
  Harness, Playback and Diagnostics. Repeat with an API-started sweep
  and standalone capture. Verify a requested scan hold can be disabled.
  Simulate a second tab taking ownership between readback and a write.
  Confirm the first tab displays the rejection and refreshes its controls.
- Interrupt a Bluetooth discovery reply while headphones are playing.
  Verify the active sender and output remain available and the panel shows
  unverified discovery. Repeat with a successful BlueZ reply that omits
  the controller while its existing HID node is still present. A new
  sender must wait for a verified connection. Then verify that a reported
  disconnect, jack removal or a change in controller selection still
  closes the sender. In the isolated device harness, check a reply with
  a mismatched adapter or missing or malformed connection property. Verify
  that the service skips BlueZ queries when the kernel shows no Bluetooth
  Edge and resumes discovery when the Edge's HID node appears.
- In the isolated device harness, return a truncated HID descriptor on
  connection. Confirm the panel stays open, reports the unreadable audio
  capabilities, and starts playback after a valid descriptor and jack
  report arrive. Check that the output guidance distinguishes waiting for
  the jack from selecting a ready output again after reconnect.
- Present a recognized Bluetooth Edge with read access and deny writes
  to its HID node in an isolated account. Confirm Playback reports the
  access problem before starting a sender. Restore access and check
  that playback starts through the normal connection and jack workflow.
- Check live readback in multiple browser windows, reconnects, mode changes,
  invalid imports, and an unsuccessful apply. Check keyboard, touch and
  controller navigation at Deck and desktop widths.
- At 320, 390 and 1280 CSS pixels, confirm all workspace links are visible
  without horizontal page scrolling. Open a workspace with Enter, then
  Tab. Focus should land on the destination heading first and continue
  into its controls. Check the same heading and active navigation state
  when using browser Back and Forward.
- While following a sweep, focus an arm's **Inspect** button and let new
  results arrive. Focus should stay on the same arm while it is listed.
  If the arm leaves the displayed results, focus should move to the
  scrollable results region. A refresh should leave focus elsewhere alone.
- Open Playback before any sound reaches the Edge. Check that SteamOS can
  show the output while **Startup reset** still waits. In the isolated
  sender harness, supply a different callback size, then a matching
  report at 512 frames. Confirm the panel describes each wait and reports
  completion only after the current sender acknowledges the reset.
  Check that a report from a different stream gives no confirmed values.
  Hold back a matching acknowledgment after the startup command was
  written. Verify that the panel shows unconfirmed state, keeps the
  output available and sends no duplicate request. Deliver a late matching
  report, then repeat with a report from a different sender stream.
  Verify that the manual re-prime route also requires the current stream.
- In the compact lab, select byte 8 values 33 and 34, then restore the
  tested FE24 recipe. Verify the requested and confirmed values in both
  panels and the exact readback in a sweep. Give the startup supervisor a
  compact report with the wrong byte value and confirm it waits for a match.
  Record separate hardware results for the experimental values.
- After successful playback, stop the probe or source and leave the sender
  open. Confirm that Playback reports no writes in the latest window when
  the sender reports zero, even with an earlier positive write count.
  Stop telemetry and check the stale status. Then stop the sender and
  verify that the panel shows it stopped and retains packet trace history.
- Save a packet trace and a capture with a waveform candidate and a
  listening marker. Run `replay.py trace-incidents` and compare the
  overlapping sender-window IDs with the reported onset bounds. Include
  an unpaired candidate with valid clock bounds and a candidate with
  unavailable clock bounds. Check incomplete trace coverage and reject
  a trace saved after a service restart.
- After confirming a working profile in the isolated sender harness,
  apply a profile whose sender fails before readback. Exercise failures
  before and after the first state refresh. Confirm restoration links
  the failed and restored revisions, the panel reports the reason, and
  the attempted settings remain in the editor. Include an unconfirmed
  live edit and a newer write from the second tab. Confirm recovery uses
  the last profile confirmed by the sender and respects the newer write.
- Delay a profile import response, then load a different recipe or edit
  a field. Repeat with saved, historical and sweep recipes. Confirm only
  the latest deliberate edit reaches the draft and Apply remains explicit.
- Interrupt the initial options request, then the initial state request.
  Verify the existing tab loads once both respond and each action fires
  once. Restart with an incompatible panel shape during the connection
  and verify the reload message.
- Interrupt polling after live Playback state is available. Verify the
  saved recipe and unsaved draft remain, live controls and readback are
  unavailable, and a fresh response restores the correct live state.
  Stall a reply to Playback, Harness, Sweeps and packet timing through the
  browser's deadline, including a reply that sends headers and then stops.
  Verify the retained readings are labeled and polls resume. Delay an
  acknowledgment to a write that already took effect. Verify the panel
  reports the unknown outcome, refreshes state, and sends no duplicate.
- Save an optional profile with non-default bass level, cutoff and gain.
  Turn bass off and apply the result. Confirm that the hidden controls
  return to their defaults and the saved bass-enabled recipe can be loaded
  again. Check that Apply and Restore report pending and final outcomes
  beside the correct button. Check error messages beside the Harness,
  Diagnostics and profile import controls that triggered them. Simulate
  a sender failure after Apply turns the mic off or after **Restore tested
  FE24**. Verify the saved profile and the next launch keep it off.
  Supply fresh mic telemetry before the first playback write. Confirm
  both readouts agree about the mic and that the panel still waits for
  playback confirmation.
- Compare Saved, Requested and Confirmed in Playback and Tuning during an
  API-driven sweep. Include a temporary arm with the same values as the
  saved recipe, a disconnected controller and a sender handoff. Delay an
  older state response and edit a draft during Apply to check that newer
  state and newer draft edits survive. Check that old sender telemetry is
  cleared as the service hands over to the new stream. Simulate a sender
  disconnect while the service reads packet data and again while it
  checks the SteamOS output. Confirm the response drops the old sender
  build, output and live controls. Confirm a replacement sender shows
  its own state while waiting for its first telemetry.
- Delay the readback after Apply, then save a different profile in a
  second tab. When the first tab receives the newer saved profile, check
  that the editor retains its draft and offers **Keep this draft** and
  **Reload saved profile**. Repeat with no second save and check that
  the editor follows its own acknowledged save.
- In the isolated panel, supply sender feedback with a different pacing
  policy or bass setting from the requested profile. Check that Confirmed
  shows the sender's dependent settings and describes the disagreement in
  text. Then omit the feedback fields and check that unavailable values
  read as unconfirmed. With a visible microphone and an unreadable default
  input, check that the panel asks the reader to verify the input selection.
- In a second tab, replace a capture or sweep while the first tab still
  displays it. Check that the first tab cannot stop or export the new
  recording using the old ID. Delay an old Harness poll across Start and
  Stop, and a live capture poll across two sweep arms. Verify the
  Sweeps chart appears only for the reported run and arm.
- Complete a manual capture, then cancel a second capture after it has
  windows. Confirm that the latest download returns the partial run and
  the completed download returns the first run by its ID. Restart the
  service and repeat both downloads. Complete a third run and confirm
  both unqualified API downloads return it while the panel shows only
  one link. Keep the old links from before the third run and confirm
  both reject the download instead of returning the third recording.
- Poll the Harness from two panels with a long capture in progress and
  after it stops. Add an absolute timing result to a previously matched
  window after the initial readback. Check that the live and completed
  summaries agree with the exported windows, the timing update is visible,
  and starting a new capture clears the previous chart immediately.
- Compare sweeps with window retention on and off. Download a completed
  arm during a sweep and after service restart. Match its compressed
  checksum, recording ID, run, arm and window count to the receipt.
  Rescore a complete arm and inspect a partial or unconfirmed arm.
  Check that missing or changed artifact files cannot be downloaded
  and that a storage failure retains already checkpointed results.
- Restart the service with two tabs open, one with a dirty draft and one
  with a clean editor. Verify that matching numeric revisions across service
  sessions still require a draft review, and that clean tabs update their
  controls. Submit with an expired control token and verify the panel
  refreshes state without replaying the write. Update to a package that
  changes only the panel assets and keep the same options schema. Verify
  both tabs pause their controls and that **Reload panel** opens the new
  version with the same saved profile. Check that its reload notice warns
  about unsaved edits. Repeat with a settings schema change and with an
  update between assets loading and the first options response.
- Compare Playback's reported headset jack, available Edge output and SteamOS
  default with the physical jack and audio menu. Cover unplugged headphones,
  the optional speaker profile and selection of a different SteamOS output.
- Deliver an unplugged jack report before the Edge sink disappears. Check
  that the optional scan pause loses eligibility on that report, and the
  capture stops attributing scan readback to an active Edge headset.
  Starting a new Bluetooth capture during that interval should stop
  before opening the recorder. During an active Bluetooth probe, keep the
  old node and packet sample visible and verify that the next route check
  stops playback, retains the earlier windows and clears the Bluetooth
  sender readback. A sweep must never score the interrupted arm.
- In the isolated graph, select a same-named output that belongs to a
  different sender. Confirm Bluetooth Harness setup stops before it opens
  the recorder. Replace the owned sink during a run and confirm it ends
  with its earlier windows preserved. With the Deck as the SteamOS default,
  explicitly select the paired Bluetooth sink or the native USB Edge for
  separate Harness runs. Check the route displayed and exported, the
  unchanged SteamOS default, and the unavailable-route error. Check USB with
  the Bluetooth sender stopped, and use the SteamOS default to disambiguate
  two native USB sinks. Confirm default-following captures still work and
  sweeps use the owned Bluetooth sink even if the Harness selector is on USB.
- Use a controlled recorder startup to exercise a rejected SSH key, a
  host-key failure, an incorrect Line In name and a failure to start the
  verified input. Check the stage-specific message. When startup and
  cleanup both fail, confirm both outcomes remain visible and the panel
  displays no raw account, endpoint or PowerShell error text. Confirm a
  pre-header timeout can retry only after exact cleanup succeeds.
- Review the historical catalog in Tuning. Check that copying a compact
  recipe changes only the draft, that unsupported historical engines stay
  read-only, and that the sealed FE24 recipe remains available directly.
  Confirm the two optional entries identify their routes. Compare the
  archived report and draft report for each entry with the report shown
  in the editor after copying. Check both executable pins for Original.
- Save, load, replace, export and remove a named recipe. Check duplicate
  names and stale edits from a second browser. Keep Tuning visible while
  adding, replacing or removing recipes from another tab. Check that an
  unrelated edit preserves selection, changing a selected recipe clears it,
  and the typed name and tuning draft stay in place. Delay a refresh until
  after a local save and check that the old response leaves the save visible.
  Confirm that **Apply changes** controls activation. Reinstall and check
  retention, then import an old export and one from a different build and
  inspect the editor's notices.
- While tuning, compare the packet chart with fresh telemetry at different
  browser and sender intervals. Check missed windows, a stopped stream,
  reconnect, a service restart and export. Confirm a listening marker
  appears on host timing and stays distinct from the paired analog chart.
  Stop or replace the sender immediately after a sample and check its
  readback changes from live to recorded before that sample ages out.
  Compare callback sizes, carryover, queue refusal and the three re-prime
  counts with the underlying sender receipt.
- Restart the active sender without editing the saved profile. Confirm
  it opens a new stream, rejects a duplicate request for the old
  generation, and leaves the saved profile and its revision intact.
- Apply an Opus or telemetry edit with **Start a fresh sender on Apply**
  off and compare its stream before and after. Turn the option on, apply
  another live-capable edit, and verify the recipe and restart request
  take effect together. Check the new stream, the reply generation,
  the stale revision case, and that no restart is issued for an unchanged
  recipe. Repeat through the API and review the panel's confirmed readback.
- In a disposable audio graph, confirm the sealed, adjustable and optional
  senders expose their own selectable sink. Include the optional mic so its
  source name is checked separately. Interrupt output listing once and
  verify that an unknown readback does not restart the sender. Then remove
  a confirmed sink while the child stays alive. Confirm recovery reaps the
  old child before starting a new one, preserves the saved profile, and
  refuses a different sink with the same name. Check that it does not move
  an app or override the selected output during recovery. Verify a child
  that can't be reaped produces an actionable error and the service owns
  the sender lock until stopped. An unexpected playback worker failure
  should take down the panel with the service rather than leave it healthy.
- Run a short sweep with a live Opus or telemetry change and a sender
  restart. Verify that only arms with stable matching readback produce
  comparison values and that the saved profile returns afterward.
- Repeat the sweep with **Restart the sender every time**. Confirm the
  reference starts a new stream even when its settings match the active
  sender, each arm records a new acknowledged stream, and cancellation
  returns playback to the saved profile.
- Change pacing from phase to fixed spacing in a sweep with a custom
  phase margin on the base. Confirm Preview and Start agree, the inherited
  margin becomes inactive, and a reference repeat retains the original
  values. Include a variant that explicitly assigns an incompatible value.
- Preview and start a custom sequence with two different multi-setting arms
  and a repeated reference between them. Check exact order and count in the
  panel and receipt. Repeat through the local API and verify that the panel
  follows that run live. Check that preview leaves the current sender alone
  and that malformed rows or an incompatible setting never start a sweep.
- Enter several sweep settings, then change the saved profile in another
  tab while a preview is pending. Verify that the grid preserves its
  values, flags any incompatible settings and rejects the old preview.
  Check the custom sequence too. Temporarily interrupt Playback state
  while sweep status still responds. Confirm Preview and Run wait for a
  current base and the panel keeps the draft.
- Send a start request tied to an earlier saved revision, then force a
  profile restoration between an accepted start and the first temporary
  profile. Confirm the first case returns 409 and the second records an
  error with no arms. Neither case should change the sender or start the
  recorder. Repeat with a current revision and with an explicit API
  plan that omits the revision. Check that both saved plans replay
  through Preview.
- Cancel a sweep before its first arm completes, then repeat with a service
  interruption before the first arm checkpoint. Confirm the saved receipt
  opens and downloads with the complete plan. Pass that plan to Preview
  and compare every resolved recipe and capture setting with the original.
  Include an ordered reference repeat and a grid that deduplicates to one arm.
  Check that failure to write the initial plan leaves the saved sender active.
- Stay on Sweeps during an API-started run. Check that its live chart shows
  the same three jack series and most recent paired reading as Harness
  for the current arm. Check the starting state, the gap between arms, a
  recorder error, and a standalone or manual capture following the sweep.
- In a sweep with more than 50 arms, verify numeric ranges, earlier arm
  pages, and returning to **Latest arms** while an earlier request is
  pending. Check restored pages after the service restarts. Pin an older
  saved run, start a new sweep, and verify that its live chart and controls
  follow the current run while the results table stays pinned. Export the
  pinned receipt and compare the run ID and arms with its disk file.
  Check saved-run list pagination and interrupted checkpoints. Select
  **Follow current sweep** to return to the live table.
- Keep the same run's reference visible while paging across more than 50
  arms. Inspect a candidate and compare its full recipe, probe and sender
  identity with the saved receipt. Copy a versioned arm into Tuning and
  verify the saved profile is unchanged until Apply. Switch runs during
  an outstanding copy and confirm the old response leaves the draft alone.
  Check that older receipts still show the data they recorded.
- Produce an arm with matched windows and a changed scan state or capture
  format. Check that the table labels it **Observed only** and leaves it
  outside the comparison. Confirm the inspector shows the recorded jack
  medians and p90s and explains the exclusion. Download its window data and
  match the comparison status and message to the sweep receipt. Include an
  interrupted arm with no matched windows.
- Compare the sweep's Edge-only candidates and assessed time with saved
  Program or Reference windows for a clean arm and a flagged arm. Verify
  one interruption across overlapping windows produces one cluster, a
  capture gap keeps epochs separate, and unknown coverage never displays
  as zero candidates. Check an unconfirmed arm in the receipt and the
  results layout at Deck and phone widths.
- During a manual capture, change a live sender setting and verify the
  window export marks the observed change without assigning it to an exact
  ADC frame. Check the unavailable readback case and verify that the sweep
  flags a scan transition or a mismatch against the reference arm. Save the
  sweep from the UI and compare its full arm list with the disk receipt.
- Compare the captured executable hash with a separate read of the running
  sender. Restart the sender and check that each observation stays bound
  to its own launch and telemetry stream. Check the last observation time
  on a stable run, and verify that a sweep arm with a different input rate
  or probe digest retains its timing only as an unconfirmed comparison.
- Follow an external recorder from both Harness and Tuning. Check a
  paired-only feed, a three-series feed, an expired feed while the recorder
  still holds the lock, and a retained finished chart. Verify ownership
  conflicts in both directions, including between sweep arms, and confirm
  the panel can start and export a new local run after the lock is released.
- Save the recorder from Harness before running a probe. Check legacy
  `recorder.json`, malformed JSON, a symlinked file and invalid fields.
  Edit from two tabs and check that the later save asks for a reload when
  the file changed. Confirm saves are blocked during capture and that a
  sweep retains the starting recorder after a manual edit on disk.
- Verify the latest-window readout during a local matched window and
  a quiet or clipped branch. Confirm the timestamp of the latest absolute
  timing uncertainty and that a scalar-only feed keeps unavailable details
  out of its readout. Include an isolated valid point and a capture epoch
  change with less than one second between points. No line should connect
  across either gap. Interrupt the chart poll while in Tuning and check
  that retained readings are clearly identified in every view.
- Screen one capture with both inputs clipped and one with only a quiet
  branch. Check that Harness and the sweep arm inspector show both
  inputs independently and count one reason per rejected pair. Confirm a
  normal timer finish with no match states that no delay was measured,
  keeps the private diagnostic windows, and shows no latency value.
  Open an earlier sweep receipt without branch statistics.
- Pick the one-pass PRBS probe and check the 30-second capture and 16-second
  scored-duration explanation in Harness and Sweeps. Switch back and verify
  the earlier duration returns. The API still rejects an invalid combination.
- During a probe with a game open, verify that the panel counts other
  linked playback streams per jack. Check stereo links count once, a
  muted but linked stream can still appear, and stopping the probe leaves
  app routing and mute untouched. Compare the latest and peak counts in
  the capture export and sweep receipt.
- Use the same Program probe before, during and after a client changes
  the graph cycle. Include an observed cycle outside 256 and 512 frames.
  Compare the probe's requested and actual frames in its window export
  with the Edge sender's own callback size and the game's frame request.
  Check paired timing and any reported coverage gaps through the change.
- Export live Program windows and replay their timing and event coverage.
  Match a stereo PCM copy independently and compare the paired delay over
  the same capture interval. Use the direct stereo calibration to check the
  channel orientation and retain its measured lag. [Capture guide](../research/CAPTURE-FORMAT.md)
- Stop a manual probe and confirm the partial download records `cancelled`.
  Let the next one reach its scheduled end and verify `idle`. Restart the
  user service, download the saved result, and check its recording ID and
  data. Confirm a failed start with no windows, a sweep, and a failed local
  save each preserve the previously saved capture. Try Stop while a sweep
  arm is cleaning up after its timer and check the receipt retains a
  completed arm and identifies the sweep itself as cancelled.
  Poll through archive finalization and verify terminal status appears
  after the saved file is ready or a save failure is reported. Request the
  new and previous recording IDs through the saved-window endpoint.
- Check the scorer with a Windows data-discontinuity flag, an unflagged
  jump in an otherwise valid native sample position, a clock-only timing
  error, and a sender or scan change across an overlapping window. Include
  an epoch wholly after the 480-second span and a run with no confirmed
  paired window in the first two seconds. Review retained partial results.
- Run the portable byte-65 scalar replay from a fresh checkout and compare
  with the historical model result. Review the physical controls separately.
  [Replay and interpretation](../research/FEEDBACK.md#test-and-replay-the-rate-response)
- Verify optional page scan helper install and removal on the supported
  Deck account. Check physical readback when enabling, changing outputs,
  removing the jack, disconnecting, closing the service, and renewing a
  lease. Check the restoration path after an interrupted process and the
  behavior when an external capture holds the rig lock. [Scan experiment](RADIO.md)
- Keep the default output name unchanged while replacing its sender instance
  or exposing a same-named foreign sink. Check that the original hold
  releases and only an output owned by the new sender can start another one.
  Interrupt the ownership readback once and verify that scanning restores.
- Restart the player after an interrupted scan lease. Verify that the
  next process retains the prior baseline, reports pending restoration,
  and allows a new hold only after the current adapter matches the saved
  state. Check that an unrelated active hold is left to its owner, and
  that regular playback still works while the radio check is pending.
- Review the status and documentation of microphone, speaker, bass, LEDs,
  spectrum, headset types and regular DualSense separately.
- In the optional playback lab, confirm headphone gain readback after
  startup and in a sweep. With both playback and Spectrum off, confirm
  the microphone shows a sender-owned input, reports decoded frames and
  clears the level when fresh input stops. Verify the default input does
  not change, and that an unknown default or same-named foreign source is
  not shown as confirmed. Select the microphone in a receiving app and
  check delivery independently of the sender count and alongside game input.

## Qualify the FE24 headphone profile

1. **Identify the running candidate.** Save the output of the archive
   verifier and the extracted `BUILD.json` and `MANIFEST.json`. Start
   the regular player with the headset plugged in. Check the running
   executable digest in **Current setup** and retain the full digest in
   the saved capture. It should match `bin/sender-bin` in the verified
   manifest. Check the probe executable against `bin/continuous-probe`.
   Check that observations spanning the scored interval refer
   to the same sender launch, stream and completed re-prime. Each scored
   window must fit within the recorded bounds of its sender and scan
   observation. Cross-check the hash by reading
   `/proc/<sender-pid>/exe` while the sender is running. The commands
   below list its PID and name without printing its device arguments.
   [Package verification](BUILD.md#verify-a-package-against-its-source)

   ```sh
   player_pid=$(systemctl --user show -p MainPID --value dualsense-edge-lowlatency.service)
   ps -o pid=,comm= --ppid "$player_pid"
   ```

2. **Confirm the route and scan condition.** Use the built-in adapter,
   the Edge headset jack and the sealed FE24 recipe. Check actual
   sender readback for FE 24, report `0x34`, compact byte 8 at 32,
   and 512 callback frames. To reproduce the qualified setup,
   enable the page-scan hold and check that Diagnostics and the
   saved capture confirm it is active. Verify restoration separately
   after the playback route, jack or controller changes. For an
   ordinary-scan comparison, confirm that page scanning is on and
   the hold is inactive. Record unknown radio readback as unknown.
   Retain the scan interval and window in slots where available.
   [Page-scan hold setup and restoration](RADIO.md)
3. **Measure sustained playback.** Calibrate the stereo channel
   map and keep the recorder, probe and gains fixed. In Harness choose
   Edge Bluetooth, Program, −30 dBFS, 500 ms windows and 488 seconds.
   Save window data.
   Score a fixed 480-second span with the command below. Allow
   up to two seconds from the first ADC anchor to the first confirmed
   paired window. Individual jack timing is optional. Report excluded
   startup windows and any startup clicks separately. A recorder data
   gap stops the probe. A sender epoch or unconfirmed scan state inside
   the scored span leaves the endurance result unqualified.
   [Recorder and calibration](../research/RECORDER.md)
4. **Check local and streamed gameplay separately.** With the same
   probe and scoring settings, measure before, during and after one
   representative local game and one Remote Play stream. Record the
   game's frame request when observable, the Edge callback size, the
   paired delay and coverage in each phase, and whether delay returned
   after closing the game. Check controller input, normal UI and game
   audio, and jack reconnect in actual use. Preserve the game's volume
   and mute setting after the measurement. Record any audible issue
   alongside the exact phase and route.
   Use Harness markers for a continuous recording when practical.
   Confirm phase exports exclude windows that overlap either marker,
   survive service restart in the saved manual capture, and reject
   duplicate or stale recording IDs. Keep those markings separate
   from independently observed launch and exit times.
   Recompute each saved phase with
   `python3 -B research/methods/replay.py gameplay <window-export.json>`.
   Compare its medians, p90s and matched counts with Harness. Check
   waveform coverage and context changes before interpreting the shift
   from the pre-game median. Include a run with one marker and a
   disposable copy with out-of-order markers.

Run the qualifier from a fresh source checkout or newly extracted package.
Use the saved Harness export and the separate verification receipt for
the archive you installed. If you extracted an Actions download beside
the receipt, that file is one directory above the extracted package.

```sh
python3 -B research/methods/replay.py qualify /path/to/exported-windows.json \
  --verification /path/to/verification.json --scan held
```

Use `--scan ordinary` for a normal-scanning comparison.
The offline command checks the scored windows, the exact probe executable
and the Windows recorder source against the verified archive. It checks
the selected scan state and whether the optional hold was requested.
It requires every expected 250 ms
detector step and both branch event lists. Record the local digest of the
source sent to Windows with the verdict. It identifies the bytes the
Deck uploaded. Record gameplay and startup listening outcomes separately.

Run the same command with `--public-summary` to prepare an endurance
attachment. Compare its verdict, p90, coverage, event counts and build
digests with the private result. Use a disposable export with unexpected
string fields in the probe and scan metadata to check that the public
output contains only the documented evidence. Review the final attachment
and use the private report and windows for replay.

For direct stereo calibration, retain the left and right peaks and digital
limit counts. In a disposable calibration WAV, put one channel at full
scale. Check that the analyzer identifies the affected channel and leaves
zero skew unconfirmed.

Remove an interior window, remove a branch event list, or replace the
probe or recorder digest in a disposable copy of a qualification export.
Verify the qualifier reports the corresponding evidence gap. Change one
recorder input in a disposable checkout and confirm qualification stops
before generating the recorder digest.
Repeat with a window labeled with a scan observation after it was replaced
by another one, a reordered observation list and an additional completed
re-prime in the scored span. Check that a final observation recorded after
the scored span leaves its earlier windows eligible.

Call the **sub-11 ms endurance result** qualified for its recorded scan condition only if
this run has continuous verified waveform coverage for 480 seconds in
one capture domain, Edge-minus-Deck p90 below 11 ms, and zero detected
Edge-only clusters or unresolved event windows. Report waveform flags and
listening observations in their own terms. Include absolute estimates
when their clock basis is available, and report their uncertainty. The
packaged held-scan capture passed those waveform and timing checks for
one lease. Verify a renewal on the shipping package before making a
claim about uninterrupted operation across leases.
[Historical results](../research/HISTORY.md#4-qualification-and-its-limits)

## Publish

Keep one verification record for the candidate you intend to publish.

| Record | Evidence to retain |
|---|---|
| Source and package | Full Git commit, package SHA-256, verifier receipt, extracted `MANIFEST.json` and `BUILD.json`, and the digest of the running sender matched to the manifest. Preserve the historical FE24 digest separately. |
| Installation | Deck model and SteamOS version, regular user account, check/install/update/rollback/uninstall outcomes, and the visible SteamOS output before and after. Include the upstream handoff if exercised. |
| Gameplay | Local game and streamed game separately, including their confirmed profiles, route, observed frames, recovery results, controller input and other Steam audio. |
| Measurements | Recorder mode and period, probe and source hash, page scan state, precise interval, coverage, paired median and p90, and detected or unresolved events. Include individual jack estimates only when available, with their timing basis. |
| Optional features | For each exercised feature, record the sender mode, observed output or input, restoration outcome and distinct limitations. Keep untested combinations identified. |

1. Review the newly reachable file versions and the final source tree
   for private data and third-party material. Include earlier versions
   of files that were changed or removed before release. Check local
   addresses, account labels, credentials, private chat links, media,
   recordings, and compiled build outputs. Inspect examples and licenses
   before deciding whether a flagged item is publishable. Review any
   qualification export separately, including its filenames and metadata.
   The release ref must contain the LowLatency package workflow in the
   personal fork. The upstream publisher runs if a tag points to a commit
   carrying its tag-triggered workflow.
   [Candidate workflow handoff](BUILD.md#transfer-a-candidate-from-github-actions)

   ```sh
   upstream_base=54c543ad78e17dd957d71051a5950327c09bb499
   candidate=$(git rev-parse HEAD)
   git merge-base --is-ancestor "$upstream_base" "$candidate"
   git rev-list --objects "$upstream_base..$candidate"
   git ls-tree -rl "$candidate"
   ```
2. Use a source tag that resolves to the exact commit in the archive
   verification receipt. Verify the tag's target separately. Upload
   the qualified archive, checksum and matching `verification.json` to
   a draft for that tag. The receipt is a separate download so a reviewer
   can run the same qualification from the extracted package. With
   GitHub CLI, `gh release create --draft --verify-tag` requires an
   existing tag and leaves the release unpublished.
   [GitHub CLI release options](https://cli.github.com/manual/gh_release_create)
3. Download the draft assets into a fresh directory and verify them
   against the tag. Compare the archive digest with the hardware
   qualification receipt and compare the downloaded verification receipt
   with the new verifier output. Review the release notes and asset list
   before publishing the draft. [GitHub CLI download](https://cli.github.com/manual/gh_release_download)
4. Download the public assets and repeat the verification and digest
   comparison. Add the verified download link to the installation
   section and check the public README links. Keep historical results
   labeled with their original build and conditions.
