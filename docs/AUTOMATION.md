# Automate comparisons through the local panel

Scripts and the browser use the same service at `http://127.0.0.1:43131`.
Run a script on the Deck or forward this port to the same local port over
SSH. [Open the panel from another computer](INSTALL.md#open-the-panel-from-another-computer)

Read `/api/options` for the current settings, capture choices and a
per-service token. POST requests use the `Origin`, `X-Edge-Control` and
`Content-Type` headers shown below. Refresh the token after restarting
the service. The `service_id` in options and state distinguishes service
sessions whose numeric profile revisions happen to match. Options also
reports `panel_revision`, the fingerprint of the served browser assets.
On a `403`
with `connection_expired`, read the current state and options before
deciding whether to resend the action.

A successful profile write confirms that the recipe was saved. Check
`/api/state` for sender readback and `last_restore`. When the service
restores the last working profile, this field records `failed_revision`,
`restored_revision` and a reason in the current service session. Match the
failed revision to the write receipt and check the current revision to
see which profile is now saved.

Send `{"settings": …, "revision": …, "restart": true}` to `/api/profile`
to commit an edit and request a fresh sender in one action. The response
includes `restart_requested` and `sender_generation`. Check state and
confirmed readback before treating that new sender as active. The optional
flag leaves an unchanged recipe alone. Use `/api/restart` with the saved
revision and running generation to restart that unchanged recipe.

## Preview an ordered comparison

This example only validates the plan. Starting a sweep also needs a
[configured two-channel recorder](../research/RECORDER.md) and the Edge
headphone output. A started sweep plays the selected probe while it measures.

```python
import json
from urllib.request import Request, urlopen

origin = "http://127.0.0.1:43131"

def get(path):
    with urlopen(origin + path, timeout=10) as response:
        return json.load(response)

options = get("/api/options")

def post(path, body):
    headers = {"Origin": origin, "X-Edge-Control": options["token"],
               "Content-Type": "application/json"}
    request = Request(origin + path, json.dumps(body).encode(), headers)
    with urlopen(request, timeout=10) as response:
        return json.load(response)

plan = {
    "base": options["default"] | {"mode": "adjustable"},
    "variants": [{"fe": 23}, {}, {"fe": 25, "phase_margin_us": 700}],
    "capture": {"probe": "program", "duration_s": 6},
    "restart_each": True,
    "keep_windows": True,
}
print(json.dumps(post("/api/sweep/preview", plan), indent=2))
```

The example previews four arms. The service adds the base first, then
applies each variant to that base. An empty variant repeats it. For a grid,
replace `variants` with `axes`, such as `{"fe": [23, 24, 25]}`. The grid
tries all combinations and deduplicates equivalent recipes. The API allows
256 total arms and up to 32 KiB per sweep request. Read `fields` from
`/api/options` for allowed types and dependencies. The reference and all
candidates use the Bluetooth headphone route.

Set `keep_windows` to retain the full capture-window metadata for each
arm that produces data. The default keeps the smaller sweep receipt.

When a variant changes which settings apply, the service resets any
inherited settings that become inactive. For example, a variant can
select `spacing` from a `phase` reference and set `min_spacing_ms`
without carrying over the reference's phase margin. Explicit values for
inactive settings must still equal their defaults. Use a custom sequence
when different branches need different dependent settings.

`harness.one_pass` gives the probe value, required capture duration and
maximum scored duration for PRBS. Its 30-second capture scores up to
16 seconds of probe audio. Both the manual form and the Sweep preview use
the same selected Harness settings.

## Start, follow and save a run

For manual captures, send `probe_route` as `bluetooth`, `usb`, or
`steam_default` to `POST /api/harness/start`. Omitting the field keeps
the SteamOS-default behavior. The response and window export identify the
actual route once it is resolved. Sweeps use Bluetooth throughout.

| Request | What it returns or changes |
|---|---|
| `POST /api/sweep/start` with the previewed plan | Starts the run and returns its `run` ID. The panel follows it live. |
| `GET /api/sweep` | Returns the current sweep ID, design, status, progress and up to 50 arm records, newest first. |
| `GET /api/sweeps` | Lists saved run IDs, newest first. Pass the returned `earlier_before` as `?before=<id>` for older saved runs. |
| `GET /api/sweep?run=<id>` | Returns the newest arm page for a specific live or saved run. Add `&before=<earlier_before>` to get an earlier arm page for that same run. |
| `GET /api/harness` | Returns recent live probe measurements and recorder ownership. A blank value indicates unavailable timing. |
| `POST /api/harness/game-phase` | Send the active manual `recording` ID and `phase` set to `game_running` or `after_game`, in that order. The reply includes the marker and the per-phase window summaries. Capture exports retain both. |
| `GET /api/harness/latest-windows` | Downloads the latest saved manual window export. It remains available after restarting the service. Add `?recording=<id>` to request a specific recording. The endpoint returns `409` if the latest file contains a different recording. |
| `GET /api/harness/completed-windows` | Downloads the most recent manual capture that reached its scheduled end. A partial capture can replace the latest download and leaves this one available. It accepts the same optional `recording` ID. |
| `POST /api/harness/recorder` | Saves `{"settings":{"ssh_host":"…","line_in":"…"},"revision":"…"}`. Use the revision from `GET /api/harness` → `recorder`. Hardware and endpoint checks occur when a probe starts. |
| `POST /api/sweep/stop` with `{"run":"<id>"}` | Cancels the selected run if it still owns the sweep. Use `{}` to cancel whichever run is current. Wait for `active` to clear and check playback. |
| `GET /api/sweep/receipt` | Returns the current run's saved receipt after it stops. Pass `?run=<id>` to download a specific saved run. Receipts are stored in `dualsense-edge-lowlatency/sweeps` under `XDG_STATE_HOME` or `~/.local/state`. |
| `GET /api/sweep/windows?run=<id>&arm=<number>` | Downloads a completed arm's retained `.windows.json.gz` file, including during the sweep. Read `capture.window_export` on the arm for its compressed byte count, SHA-256 and number of windows. |

Harness status reports `archive_recording_id` and
`completed_archive_recording_id` for these saved files. Pass the
corresponding ID when a download needs to match a previously observed
capture. Keep the URL unqualified to request whichever capture is in
that slot when the request arrives.

Sweep result pages include `reference`, the first recorded arm, even
when it is outside the requested page. It is `null` until the reference
arm has been recorded. `capture_settings`, `restart_each` and
`profile_schema` describe the selected run. Older receipts may have
`null` for fields they did not record.

The service saves the original request under `plan` before the first
arm. Pass it to `/api/sweep/preview` to check it against the current
version before running it again. `planned_variants` records the exact arm
order after validation and any grid deduplication. It records changes
relative to `plan.base` and leaves the automatic reference implicit.
`arms` holds the outcomes collected so far. A cancelled or interrupted
run can have a plan and zero outcomes. Older receipts may only contain
the arms that ran.

The run keeps recipes temporary. When it ends, the service requests the
saved profile again. Poll `/api/state` to see the saved `settings`,
`playback.running`, `playback.output_ready`, and `playback.confirmed_settings`.
A client that builds its plan from the saved profile can add
`saved_revision` from that same state response to the start request.
It applies only to that service session and is omitted from saved plans.
If the revision changed, the service rejects the start with `409`.
If it changes during startup, the sweep stops before the first sender
change and records why. A client supplying its own base can omit the field.
A sender change takes effect asynchronously. A configured value and a fresh
sender readback may arrive in different polls. A completed short arm is a
screening result. Compare matched coverage, interruption counts, window
flags and reference conditions before promoting a candidate. An
`interrupted` status identifies a recovered checkpoint whose final
outcome was never written.

`playback.telemetry_status` describes the current readback. A current
sample can contain zero `confirmed.window_sent` writes in its
`confirmed.window_ms` interval even when the lifetime `confirmed.sent`
counter is positive. The packet trace retains recent sender samples
separately from this state.

If a write returns `409`, refresh state and resolve the conflict before
retrying. The panel and API share the same recorder and audio controls.
Avoid retrying a start after a connection loss until you have checked
whether it already created a run. [Capture formats](../research/CAPTURE-FORMAT.md)
