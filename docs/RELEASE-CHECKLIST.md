# Release checklist

The current branch stages the first usable headphone workflow and a new
settings interface. The milestones below are part of the same release project.

## Complete the package and archive

- Wire the lab controls for speaker, bass vibration, microphone, LEDs and
  spectrum to the optional sender. Preserve checked startup and teardown.
  Expose capability constraints and keep ordinary game rumble independent.
- Inventory supported settings and add the remaining independently editable
  packet, scheduling and audio controls. Use one schema for the UI, API and
  sweeps. Preserve the measured reference and safe recovery.
- Port the Windows recorder, clock alignment and chart, including native USB
  routing, scored cuts, packet timing, bounded event history and sweeps.
  Replace machine-specific aliases, paths and dependencies with explicit
  configuration. Keep these tools available independently of the player
  install. Confirm that game tests restore the exact starting mute state.
- Inventory all experiments and review their public evidence and license
  boundaries. Add wiring illustrations, methods, build recipes, dead ends
  and references. Keep raw examples small, distinct and replayable.
- Reconcile install paths, dependencies, versions, source, executable hashes,
  and attribution. Check compatibility with a pre-existing upstream service.

## Verify when the hardware rig is available

- Compare the package build to the archived exact reference and document
  differences in compiler, dependencies or binary. Confirm the default
  profile fully represents the measured sender settings.
- On clean SteamOS, exercise installation before pairing, volume, normal
  audio outputs, controller input, jack changes, sleep/reconnect, updates,
  rollback, reboot and uninstall. Use the regular logged-in account.
- Check live readback in multiple browser windows, reconnects, mode changes,
  invalid imports, and an unsuccessful apply. Check keyboard, touch and
  controller navigation at Deck and desktop widths.
- Compare latency and continuity on a shared capture clock with the final
  package's ordinary Bluetooth scan policy, using representative local and
  streamed game transitions. Report both absolute readings and paired delay
  with recorder and coverage details. Check upstream and optional modes
  against the same reference before adding performance claims.
- Review the status and documentation of microphone, speaker, bass, LEDs,
  spectrum, headset types and regular DualSense separately.

## Publish

Review the source and history for private data and third-party material.
Stage the public branch against a genuine upstream GitHub fork. Upload the
tested release and its checksum with the matching source and version tag.
Check that the public README links resolve and that the download matches
the exact package that was verified.
