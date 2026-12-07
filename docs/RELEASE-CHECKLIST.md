# Release checklist

The current branch stages the first usable headphone workflow and a new
settings interface. The milestones below are part of the same release project.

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
- Reconcile install paths, dependencies, versions, source, executable hashes,
  and attribution. Check compatibility with a pre-existing upstream service.

## Verify when the hardware rig is available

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
- Run the source-based archive verifier against each candidate and the
  final downloaded artifact. Record its JSON receipt. Use disposable
  copies to verify that a different source revision, broken checksum,
  unexpected archive entry, or altered source is detected. The verifier
  runs independently of the installer and playback.
- In a disposable archive, change the recorded glibc requirement for a
  binary and update the manifest and archive checksums to match. Verify
  that the release verifier still rejects the dependency mismatch. Check
  the extracted native probe source and Makefile against the same Git tag.
- On clean SteamOS, exercise installation before pairing, volume, normal
  audio outputs, controller input, jack changes, sleep/reconnect, updates,
  rollback, reboot and uninstall. Use the regular logged-in account.
- Interrupt uninstall after the unit file is removed and again after some
  package files are deleted. Retry from the extracted package. Check for
  a clean service removal, a completed cleanup and retained user recipes.
  Confirm a version directory containing unrecognized files is preserved.
- Exercise the read-only package check with a clean Deck and before pairing.
  Use a disposable copy to verify checksum errors and invalid package
  entries. Confirm installer failure happens before file staging or a service
  change when a playback prerequisite is missing.
- Verify the conflict check with upstream's Bluetooth unit active and
  with it enabled but stopped. Confirm LowLatency activation works once
  the upstream unit is stopped and disabled. Compare upstream's unit and
  saved configuration before and after switching both ways.
- During an update on the verification system, occupy the panel's port
  temporarily. Verify the installer reports the launch error and returns
  the previous install. Release the port and verify a normal update.
- Verify that rollback restores the previous package and unit after an
  update with a unit change, preserves a locally edited unit, and restores
  the previous enablement and running state after a failed update. Cover an
  existing disabled service and an existing enabled but stopped service.
- In an isolated user service manager, check a missing unit, an alternate
  same-name unit, an alias and a runtime mask. Confirm setup distinguishes
  each from an owned service and leaves the other unit alone. Check the
  resolved path after reload and the enabled and active states after
  activation. Include recovery after writing the unit but before its first
  reload, recovery when the manager cannot find the installed directory,
  a failed first start with a stale runtime record, and a conflicting unit
  that appears during an interrupted update.
- On a verification system, terminate the installer during first install and
  update after the links change and before startup completes. Confirm `status`
  reports the pending activation. Run `recover`, verify the old package links,
  unit, enablement and running state, and retry the intended install or update.
  Also check that recovery preserves an unexpected edit to the unit and that a
  second interrupted recovery can resume from the pending record.
- Connect two Edges and verify that **Automatic** waits. Select each Edge
  in turn, then disconnect and reconnect the preferred one. Verify the
  output has one sender at a time, never follows the other controller
  while the preference is set, and preserves the preference after reboot.
- Check live readback in multiple browser windows, reconnects, mode changes,
  invalid imports, and an unsuccessful apply. Check keyboard, touch and
  controller navigation at Deck and desktop widths.
- Compare Saved, Requested and Confirmed in Playback and Tuning during an
  API-driven sweep. Include a temporary arm with the same values as the
  saved recipe, a disconnected controller and a sender handoff. Delay an
  older state response and edit a draft during Apply to check that newer
  state and newer draft edits survive. Check that old sender telemetry is
  cleared as the service hands over to the new stream.
- Restart the service with two tabs open, one with a dirty draft and one
  with a clean editor. Verify that matching numeric revisions across service
  sessions still require a draft review, and that clean tabs update their
  controls. Submit with an expired control token and verify the panel
  refreshes state without replaying the write. Check the reload notice
  when an upgrade changes the editor controls.
- Compare Playback's reported headset jack, available Edge output and SteamOS
  default with the physical jack and audio menu. Cover unplugged headphones,
  the optional speaker profile and selection of a different SteamOS output.
- Review the historical catalog in Tuning. Check that copying a compact
  recipe changes only the draft, that unsupported historical engines stay
  read-only, and that the sealed FE24 recipe remains available directly.
- Save, load, replace, export and remove a named recipe. Check duplicate
  names and stale edits from a second browser. Confirm that **Apply changes**
  controls activation. Reinstall and check retention, then import an old
  export and one from a different build and inspect the editor's notices.
- While tuning, compare the packet chart with fresh telemetry at different
  browser and sender intervals. Check missed windows, a stopped stream,
  reconnect, a service restart and export. Confirm a listening marker
  appears on host timing and stays distinct from the paired analog chart.
- Restart the active sender without editing the saved profile. Confirm
  it opens a new stream, rejects a duplicate request for the old
  generation, and leaves the saved profile and its revision intact.
- In a disposable audio graph, confirm the sealed, adjustable and optional
  senders expose their own selectable sink. Include the optional mic so its
  source name is checked separately. Interrupt output listing once and
  verify that an unknown readback does not restart the sender. Then remove
  a confirmed sink while the child stays alive. Confirm recovery reaps the
  old child before starting a new one, preserves the saved profile, and
  refuses a different sink with the same name. Check that it does not move
  an app or override the selected output during recovery.
- Run a short sweep with a live Opus or telemetry change and a sender
  restart. Verify that only arms with stable matching readback produce
  comparison values and that the saved profile returns afterward.
- Repeat the sweep with **Restart the sender every time**. Confirm the
  reference starts a new stream even when its settings match the active
  sender, each arm records a new acknowledged stream, and cancellation
  returns playback to the saved profile.
- Preview and start a custom sequence with two different multi-setting arms
  and a repeated reference between them. Check exact order and count in the
  panel and receipt. Repeat through the local API and verify that the panel
  follows that run live. Check that preview leaves the current sender alone
  and that malformed rows or an incompatible setting never start a sweep.
- Stay on Sweeps during an API-started run. Check that its live chart shows
  the same three jack series and most recent paired reading as Harness
  for the current arm. Check the starting state, the gap between arms, a
  recorder error, and a standalone or manual capture following the sweep.
- In a sweep with more than 50 arms, verify numeric ranges, earlier arm
  pages, and returning to Follow latest while an earlier request is
  pending. Check restored pages after the service restarts and that a new
  sweep replaces the previous run in the live view.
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
- Follow an external recorder from both Harness and Tuning. Check a
  paired-only feed, a three-series feed, an expired feed while the recorder
  still holds the lock, and a retained finished chart. Verify ownership
  conflicts in both directions, including between sweep arms, and confirm
  the panel can start and export a new local run after the lock is released.
- Verify the latest-window readout during a local matched window and
  a quiet or clipped branch. Confirm the timestamp of the latest absolute
  timing uncertainty and that a scalar-only feed keeps unavailable details
  out of its readout.
- During a probe with a game open, verify that the panel counts other
  linked playback streams per jack. Check stereo links count once, a
  muted but linked stream can still appear, and stopping the probe leaves
  app routing and mute untouched. Compare the latest and peak counts in
  the capture export and sweep receipt.
- Export live Program windows and replay their timing and event coverage.
  Match a stereo PCM copy independently and compare the paired delay over
  the same capture interval. Use the direct stereo calibration to check the
  channel orientation and retain its measured lag. [Capture guide](../research/CAPTURE-FORMAT.md)
- Run the portable byte-65 scalar replay from a fresh checkout and compare
  with the historical model result. Review the physical controls separately.
  [Replay and interpretation](../research/FEEDBACK.md#test-and-replay-the-rate-response)
- Compare latency and continuity on a shared capture clock with the final
  package's ordinary Bluetooth scan policy, using representative local and
  streamed game transitions. Report both absolute readings and paired delay
  with recorder and coverage details. Check upstream and optional modes
  against the same reference before adding performance claims.
- Verify optional page scan helper install and removal on the supported
  Deck account. Check physical readback when enabling, changing outputs,
  removing the jack, disconnecting, closing the service, and renewing a
  lease. Check the restoration path after an interrupted process and the
  behavior when an external capture holds the rig lock. [Scan experiment](RADIO.md)
- Restart the player after an interrupted scan lease. Verify that the
  next process retains the prior baseline, reports pending restoration,
  and allows a new hold only after the current adapter matches the saved
  state. Check that an unrelated active hold is left to its owner, and
  that regular playback still works while the radio check is pending.
- Review the status and documentation of microphone, speaker, bass, LEDs,
  spectrum, headset types and regular DualSense separately.
- In the optional playback lab, confirm headphone gain readback after
  startup and in a sweep. Confirm the microphone reports actual decoded
  frames when available and clears the level when fresh input stops.

## Publish

Keep one verification record for the candidate you intend to publish.

| Record | Evidence to retain |
|---|---|
| Source and package | Full Git commit, package SHA-256, extracted `MANIFEST.json` and `BUILD.json`, and the historical FE24 reference digest for comparison. |
| Installation | Deck model and SteamOS version, regular user account, check/install/update/rollback/uninstall outcomes, and the visible SteamOS output before and after. Include the upstream handoff if exercised. |
| Gameplay | Built-in Bluetooth, actual jack and profile state, game or stream and its observed PipeWire frames, and whether controller input and other Steam audio worked. |
| Measurements | Recorder mode and period, probe and source hash, page scan state, precise interval, coverage, paired median and p90, and detected or unresolved events. Include individual jack estimates only when available, with their timing basis. |
| Optional features | For each exercised feature, record the sender mode, observed output or input, restoration outcome and distinct limitations. Keep untested combinations identified. |

Review the source and Git history for private data and third-party
material. Stage the public branch against the upstream fork. Upload the
verified archive and its checksum with the matching source tag. Compare
the download checksum with the verification record and check the public
README links. Link the verified download from the installation section
once it is available. Keep historical results labeled with their original build
and conditions when the release verification uses a different setup.
