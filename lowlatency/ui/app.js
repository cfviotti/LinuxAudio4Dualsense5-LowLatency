"use strict";

const loadedPanelRevision = new URL(document.currentScript.src).searchParams.get("v");
const el = (id) => document.getElementById(id);
const form = el("profile");
const ready = el("apply");
let options;
let snapshot;
let editingRevision;
let editingService;
let draftEdits = 0;
let latestDraftLoad;
let reloadRequired = false;
let stateAvailable = false;
let pending = false;
let controllerPending = false;
let scanPending = false;
let senderActionPending = false;
let refreshIssued = 0;
let refreshApplied = 0;
let readbackKey;
const profileSaves = new Map();
const groups = new Map();
const timeFormat = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });
const startupResetLabels = {
  waiting_for_telemetry: "Waiting for sender data",
  waiting_for_audio: "Waiting for playback",
  callback_mismatch: "Waiting for 512-frame callbacks",
  waiting_for_profile: "Waiting for the sender to report the requested settings",
  waiting_for_acknowledgment: "Waiting for the sender to resume",
  acknowledgment_unconfirmed: "No reset confirmation yet",
  confirmed: "Confirmed by sender",
};
const telemetryLabels = {
  stopped: "Sender stopped",
  sender_changed: "Waiting for the current sender",
  stale: "Sender telemetry is stale",
  waiting: "Waiting for sender telemetry",
  current: "Waiting for playback data",
};

function list(element, entries) {
  const fields = Object.entries(entries);
  const children = element.children;
  if (children.length === fields.length * 2 && fields.every(([label], index) => children[index * 2].textContent === label)) {
    fields.forEach(([, value], index) => {
      const description = children[index * 2 + 1];
      const content = value == null ? "" : String(value);
      if (description.textContent !== content) description.textContent = content;
    });
    return;
  }
  const rows = fields.flatMap(([label, value]) => {
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    return [term, description];
  });
  element.replaceChildren(...rows);
}

function showPage({ focus = false } = {}) {
  const id = ["playback", "tuning", "harness", "sweeps", "diagnostics"].find((page) => location.hash === "#" + page) || "playback";
  document.querySelectorAll("main section").forEach((page) => { page.hidden = page.id !== id; });
  const table = el("profile-readback");
  const destination = el(id === "tuning" ? "tuning-readback" : "playback-readback");
  if (table.parentElement !== destination) destination.append(table);
  document.querySelectorAll("nav a").forEach((link) => {
    if (link.hash === "#" + id) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  if (focus) {
    const heading = el(id).querySelector("h2");
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    heading.scrollIntoView({ block: "start" });
  }
}

function label(recipe) {
  return recipe ? options.modes[recipe.mode] + " · FE " + recipe.fe : "No sender active";
}

function settingApplies(field, values, { allowUnknown = false } = {}) {
  const matches = (key, expected) => values[key] === expected || (allowUnknown && values[key] === undefined);
  return (!field.route || matches("route", field.route))
    && (!field.requires || matches(field.requires, true))
    && Object.entries(field.when || {}).every(([key, value]) => matches(key, value));
}

function editable(field, recipe) {
  return field.modes.includes(recipe.mode) && settingApplies(field, recipe);
}

function fieldValue(id, field) {
  const input = el(id);
  if (field.type === "boolean") return input.checked;
  if (field.type === "integer") return input.valueAsNumber;
  return input.value;
}

function formRecipe() {
  return { mode: el("mode").value, ...Object.fromEntries(Object.entries(options.fields).map(([id, field]) => [
    id, fieldValue(id, field),
  ])) };
}

function sameProfile(first, second) {
  return Object.keys(first).every((key) => first[key] === second[key]);
}

function draftIsCurrent(state) {
  return editingRevision === state.revision && editingService === state.service_id;
}

function bindDraft(state) {
  editingRevision = state.revision;
  editingService = state.service_id;
}

function restoredAfterSave(state, service, revision) {
  return state.service_id === service && state.last_restore?.failed_revision === revision
    ? state.last_restore : null;
}

function drawRestoration(state) {
  const restore = state.last_restore;
  const notice = el("profile-restoration");
  const message = restore?.restored_revision === state.revision
    ? "Previous profile restored. " + restore.reason : "";
  notice.hidden = !message;
  if (notice.textContent !== message) notice.textContent = message;
  for (const [result, saved] of profileSaves) {
    if (!restoredAfterSave(state, saved.service, saved.revision)) continue;
    if (result.textContent === saved.message) result.textContent = "Previous profile restored. " + restore.reason;
    profileSaves.delete(result);
  }
}

function preview() {
  const recipe = formRecipe();
  const delta = Object.keys(recipe).filter((id) => recipe[id] !== snapshot.settings[id]);
  const valid = Object.keys(options.fields).every((id) => el(id).validity.valid);
  const blocked = !stateAvailable || pending || reloadRequired || snapshot.external_capture || snapshot.sweep_active;
  ready.disabled = !delta.length || !valid || blocked;
  const restartControl = el("restart-on-apply");
  restartControl.disabled = blocked;
  const outdated = !draftIsCurrent(snapshot);
  ready.disabled ||= outdated;
  document.querySelectorAll(".restore").forEach((button) => {
    button.disabled = blocked;
  });
  el("reload-profile").hidden = !outdated;
  el("reload-profile").disabled = !stateAvailable || reloadRequired;
  el("keep-draft").hidden = !outdated;
  el("keep-draft").disabled = !stateAvailable || pending || reloadRequired;
  const names = delta.map((id) => options.fields[id]?.label || "Mode").join(", ");
  const restart = options.restart_on_apply && restartControl.checked
    || delta.some((id) => options.fields[id]?.apply !== "live");
  el("changes").textContent = delta.length
    ? names + (!snapshot.playback.running ? " will change the next time Edge audio starts."
      : restart ? " will change. Active Edge audio restarts." : " will change during playback.")
    : "The editor matches your saved profile.";
  if (outdated) el("changes").textContent = "Review your draft against the current saved settings before applying.";
  if (snapshot.external_capture) el("changes").textContent = "Profile changes can be applied after the standalone capture ends.";
  if (snapshot.sweep_active) el("changes").textContent = "The sweep is applying temporary profiles. Your draft can be applied after it ends.";
  if (!stateAvailable) el("changes").textContent = "Your draft is still here. Wait for the audio service before applying changes.";
  el("profile-report").textContent = recipe.route === "speaker" || recipe.bass || recipe.mic
    ? "Draft packet format · Extended (0x36)"
    : "Draft packet format · Compact (0x34)";
}

function fill(recipe) {
  draftEdits += 1;
  el("mode").value = recipe.mode;
  for (const [id, field] of Object.entries(options.fields)) {
    const input = el(id);
    const visible = editable(field, recipe);
    const value = visible ? recipe[id] : field.default;
    if (field.type === "boolean") input.checked = value;
    else input.value = String(value);
    input.disabled = !visible;
    groups.get(id).hidden = !visible;
  }
  for (const section of el("fields").querySelectorAll("fieldset")) {
    section.hidden = [...section.querySelectorAll(".setting")].every((group) => group.hidden);
  }
  preview();
}

function drawMeters(meter, analyserEnabled) {
  const spectrum = el("spectrum");
  spectrum.hidden = !meter;
  const note = el("meter-note");
  note.hidden = !!meter;
  if (!meter) {
    note.textContent = !stateAvailable ? "Live levels are unavailable."
      : analyserEnabled ? "Waiting for fresh playback levels."
      : "Enable spectrum and meters in the optional playback lab.";
    list(el("levels"), {});
    return;
  }
  [...spectrum.children].forEach((bar, index) => { bar.value = meter.bands[index]; });
  list(el("levels"), { Audio: meter.audio + "%", "Outgoing bass vibration": meter.haptic + "%" });
}

function drawMicrophone(playback, settings) {
  const visible = settings.mic || playback.running?.mic;
  const guide = el("microphone-guide");
  const card = el("microphone-card");
  guide.hidden = card.hidden = !visible;
  if (!visible) return;
  if (!stateAvailable) {
    guide.textContent = "Live microphone status is unavailable.";
    list(el("microphone-readback"), { Status: guide.textContent });
    return;
  }

  const mic = playback.microphone;
  const available = mic?.available;
  let message = "Waiting for the optional microphone sender.";
  if (available === true) {
    message = mic.default === true ? mic.description + " is the SteamOS default input."
      : mic.default === false ? "Choose " + mic.description + " in SteamOS or in your app."
        : mic.description + " is available. Check the selected input in SteamOS or your app.";
  } else if (available === false) {
    message = "The Edge microphone is not available in SteamOS yet.";
  } else if (mic) {
    message = "Could not verify the Edge microphone input in SteamOS.";
  }
  guide.textContent = message;
  const status = mic?.configured === true ? "On" : mic?.configured === false ? "Off" : "Waiting for sender telemetry";
  const age = mic?.last_decode_age_ms;
  list(el("microphone-readback"), {
    "Sender microphone setting": status,
    "Input availability": available === true ? mic.description
      : available === false ? "No owned input listed" : "Unverified",
    "SteamOS default input": mic?.default === true ? "Edge microphone"
      : mic?.default === false ? "Another input" : "Unverified",
    "Decoded microphone reports": mic?.decoded ?? "Unavailable",
    "Decoded signal level": Number.isFinite(mic?.level) ? mic.level + "%" : "Unavailable",
    "Last decoded report": Number.isFinite(age)
      ? (age < 1000 ? Math.round(age) + " ms ago" : (age / 1000).toFixed(1) + " s ago")
      : mic?.decoded === 0 ? "None decoded yet" : "Unavailable",
  });
}

function drawEvents(entries) {
  el("events").replaceChildren(...entries.map((event) => {
    const item = document.createElement("li");
    item.textContent = timeFormat.format(event.timestamp_ms) + " · " + event.status;
    return item;
  }));
}

function formatSetting(field, value, active) {
  if (!active) return "Inactive";
  if (value === undefined) return "Unconfirmed";
  if (field.type === "boolean") return value ? "On" : "Off";
  return field.choices?.[value] ?? value;
}

function drawSettings(saved, playback) {
  const requested = playback.running;
  const reported = playback.confirmed_settings;
  const status = el("readback-source");
  const note = !stateAvailable ? "Live sender readback is unavailable. Saved values are from the last successful check."
    : playback.running_trial ? "Temporary sweep recipe. Saved values stay separate."
    : requested ? "Requested shows the active sender’s recipe. Confirmed values come from fresh telemetry."
    : "Waiting for an active sender. Saved values are available below.";
  if (status.textContent !== note) status.textContent = note;
  const key = JSON.stringify([saved, requested, reported]);
  if (key === readbackKey) return;
  readbackKey = key;
  el("saved-values").replaceChildren(...Object.entries(options.fields).map(([id, field]) => {
    const row = document.createElement("tr");
    const title = document.createElement("th");
    title.scope = "row";
    title.textContent = field.label;
    row.append(title);
    const requestedActive = requested && settingApplies(field, requested);
    const reportedActive = requested && settingApplies(field, reported, { allowUnknown: true });
    const differs = requested && (reportedActive
      ? reported[id] !== undefined && (!requestedActive || reported[id] !== requested[id])
      : requestedActive);
    const confirmed = requested ? formatSetting(field, reported[id], reportedActive) : "—";
    const columns = [
      formatSetting(field, saved[id], settingApplies(field, saved)),
      requested ? formatSetting(field, requested[id], requestedActive) : "—",
      differs ? confirmed + " · Differs from request" : confirmed,
    ];
    for (const value of columns) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    if (differs) row.classList.add("setting-diff");
    return row;
  }));
}

function captureBlocker() {
  if (snapshot.sweep_active) return "Wait for the sweep to finish.";
  if (snapshot.external_capture) return "Wait for the standalone recording to finish.";
  if (snapshot.capture_active) return "Stop the current probe first.";
  return "";
}

function drawController(state) {
  const select = el("controller");
  if (!stateAvailable) {
    el("attached-controller").textContent = "Unavailable";
    el("controller-discovery").textContent = "Unavailable";
    select.disabled = true;
    return;
  }
  el("attached-controller").textContent = state.attached_label || "No controller selected for audio";
  el("controller-discovery").textContent = state.discovery_complete ? "Verified" : "Incomplete · checking again";
  if (controllerPending) return;
  const choices = [{ id: "", label: "Automatic" }, ...state.available];
  if (state.preferred && !state.available.some((item) => item.id === state.preferred)) {
    const status = state.preferred_connected === null ? " (connection unverified)" : " (disconnected)";
    choices.push({ id: state.preferred, label: state.preferred_label + status });
  }
  if (choices.length !== select.options.length || choices.some((item, i) =>
    item.id !== select.options[i].value || item.label !== select.options[i].text)) {
    select.replaceChildren(...choices.map((item) => new Option(item.label, item.id)));
  }
  select.value = state.preferred || "";
  const blocker = captureBlocker();
  select.disabled = !!blocker;
  el("controller-help").textContent = blocker
    || "Automatic selection waits for exactly one connected Edge. Changing controllers can interrupt playback.";
  el("controller-picker").hidden = state.available.length === 0 && !state.preferred;
}

function drawOutput(playback, settings) {
  const output = el("edge-output");
  const available = playback.edge_output;
  output.hidden = !available;
  output.textContent = available || "";
  el("system-output").textContent = playback.output_label || playback.output || "Unavailable";

  const controller = playback.controller;
  const jack = playback.headset_jack;
  el("headset-jack").textContent = !stateAvailable ? "Unavailable"
    : jack === true ? "Plugged in" : jack === false ? "Unplugged"
      : controller.attached_label ? "Waiting for jack report" : "No controller active for audio";
  let help = "";
  if (!stateAvailable) {
    help = "Check the SteamOS audio menu for the current output.";
  } else if (playback.controller_access_denied) {
    help = "The audio service needs read and write access to the Edge. Reconnect it in SteamOS Bluetooth settings.";
  } else if (available) {
    if (!playback.output) help = "Check the SteamOS audio menu to confirm which output is selected.";
    else help = playback.output === available ? "SteamOS has selected this output."
      : "Choose this output in the SteamOS audio menu.";
  } else if (controller.preferred && controller.preferred_connected === false) {
    help = "Reconnect the selected Edge, or choose another controller below.";
  } else if (controller.discovery_complete === false) {
    help = "SteamOS could not confirm the Bluetooth connection. Checking again.";
  } else if (!controller.available.length) {
    help = "Wake your Edge and check its connection in SteamOS Bluetooth settings. Pair it there if this is the first time.";
  } else if (!controller.preferred && controller.available.length > 1) {
    help = "Choose which Edge should play audio.";
  } else if (playback.running) {
    help = "Waiting for the selected output to appear in SteamOS.";
  } else if (settings.route === "jack" && jack === false) {
    help = "Plug your headphones into the Edge jack.";
  } else if (settings.route === "jack" && controller.attached_label && jack === null) {
    help = "SteamOS sees the Edge. Waiting for its headphone jack to report.";
  }
  const guidance = el("output-help");
  guidance.hidden = !help;
  guidance.textContent = help;
}

function pageScanLabel(value) {
  return value === true ? "On" : value === false ? "Off" : "Unavailable";
}

function scanTimingLabel(timing) {
  if (!Number.isInteger(timing?.interval_slots) || !Number.isInteger(timing?.window_slots)) return "Unavailable";
  return timing.interval_slots + "-slot interval · " + timing.window_slots + "-slot window";
}

function drawClassicScan(scan) {
  const control = el("classic-scan-toggle");
  control.indeterminate = !stateAvailable;
  if (!stateAvailable) {
    el("scan-overview").textContent = "Unavailable";
    list(el("classic-scan-readback"), { Status: "Live adapter readback is unavailable." });
    el("classic-scan-note").textContent = "Wait for the audio service to check the adapter.";
    control.disabled = true;
    return;
  }
  const observed = scan.observed_at_ms ? timeFormat.format(scan.observed_at_ms) : "Unavailable";
  const readback = scan.page_scan === null ? "Unavailable" : scan.page_scan ? "Page scan on" : "Page scan off";
  el("scan-overview").textContent = readback;
  list(el("classic-scan-readback"), {
    "Built-in adapter": readback,
    "Read from adapter at": observed,
    "At service startup": scan.requested_at_start ? "Request a pause" : "SteamOS controls scanning",
    ...(scan.restored_at_ms ? { "Last confirmed restoration": timeFormat.format(scan.restored_at_ms) } : {}),
    "Experiment": scan.message,
  });
  if (scanPending) return;
  control.checked = scan.requested;
  const blocker = scan.requested ? "" : captureBlocker();
  control.disabled = !scan.requested && (!scan.helper_available || scan.state === "restoring" || !!blocker);
  el("classic-scan-note").textContent = blocker
    || (scan.helper_available ? "This switch applies to the current session. An active hold ends when you unplug the Edge headset, switch outputs, or close the service."
      : "The optional Deck scan helper is required to enable this experiment.");
}

function draw() {
  const { settings } = snapshot;
  const playback = stateAvailable ? snapshot.playback : { confirmed: {}, confirmed_settings: {} };
  el("connection").textContent = stateAvailable ? playback.status
    : reloadRequired ? "Panel reload required" : "Audio service unavailable";
  drawOutput(playback, settings);
  el("saved").textContent = label(settings) + (stateAvailable ? "" : " · Last read");
  el("running").textContent = stateAvailable
    ? label(playback.running) + (playback.running_trial ? " · Temporary sweep" : "") : "Unavailable";
  drawController(playback.controller);
  drawClassicScan(snapshot.classic_scan);
  drawSettings(settings, playback);
  drawSweepStart();
  if (stateAvailable) drawRestoration(snapshot);
  drawMicrophone(snapshot.playback, settings);
  const packet = playback.confirmed;
  const observedPlayback = Number.isInteger(packet.fe)
    && Number.isInteger(packet.block_observed) && packet.block_observed > 0 && packet.sent > 0;
  const readbackStatus = stateAvailable ? telemetryLabels[playback.telemetry_status] ?? "Unavailable" : "Unavailable";
  el("verified").textContent = observedPlayback
    ? "FE " + packet.fe + " · " + packet.block_observed + " frames"
      + (packet.window_sent === 0 ? " · No writes in latest window" : "")
    : readbackStatus;
  const startupReset = startupResetLabels[playback.startup_prime_status];
  el("startup-reset").textContent = stateAvailable && !playback.running ? "Sender stopped" : startupReset ?? "Unavailable";
  el("startup-reset-help").hidden = playback.startup_prime_status !== "acknowledgment_unconfirmed"
    || !playback.restart_ready || snapshot.capture_active || snapshot.sweep_active || snapshot.external_capture;
  const build = playback.sender_build;
  const digest = build?.executable_sha256;
  const buildStatus = el("sender-build");
  const comparison = build?.package_digest_match === true ? " · Matches package"
    : build?.package_digest_match === false ? " · Differs from package" : "";
  buildStatus.textContent = digest ? digest.slice(0, 12) + comparison
    : !stateAvailable ? "Unavailable" : playback.running ? "Executable hash unavailable" : "Waiting for playback";
  buildStatus.title = digest || "";
  list(el("telemetry"), {
    ...(observedPlayback ? {
      "FE byte": packet.fe,
      "Observed callback": packet.block_observed + " frames",
      "Requested callback": packet.block_requested + " frames",
      "Successful writes": packet.sent,
      ...(Number.isInteger(packet.window_sent) && Number.isInteger(packet.window_ms)
        ? { "Writes in latest window": packet.window_sent + " in " + packet.window_ms + " ms" } : {}),
      "Failed writes": packet.failed,
      "Maximum write gap": packet.max_gap_us + " µs",
      "Maximum write time": packet.max_write_us + " µs",
      "Queue full": packet.queue_full,
      "Telemetry interval": packet.sample_period_ms + " ms",
      "Sender rate correction": Number.isInteger(packet.lab_rate_ppm) ? packet.lab_rate_ppm + " ppm" : "Unconfirmed",
      "Re-prime completed": packet.reprime_resumed ?? "Unconfirmed",
      "Unexpected callback sizes": packet.non512_callbacks,
      "Frame carryovers": packet.staging_carry_events,
      "Audio report": Number.isInteger(packet.headset_report_id) ? "0x" + packet.headset_report_id.toString(16) : "Unavailable",
    } : { Status: readbackStatus }),
    ...(packet.feature_route ? { "Sender playback route": packet.feature_route,
      "Bass vibration configured": packet.feature_bass ? "On" : "Off",
      "Reactive LEDs configured": packet.feature_leds ? "On" : "Off",
      "Spectrum configured": packet.feature_analyser ? "On" : "Off",
      ...(packet.feature_bass ? {
        "Bass level": packet.feature_bass_level,
        "Bass cutoff": packet.feature_bass_cutoff_hz + " Hz",
        "Bass gain": packet.feature_bass_gain_tenths / 10 + "×",
      } : {}),
    } : {}),
    ...(Number.isFinite(playback.age_ms) ? { "Last data": Math.round(playback.age_ms) + " ms ago" } : {}),
  });
  drawMeters(playback.meter, playback.running?.analyser ?? settings.analyser);
  drawEvents(snapshot.playback.events);
  const profileLocked = snapshot.external_capture || snapshot.sweep_active;
  el("reprime").disabled = senderActionPending || !playback.reprime_ready || profileLocked;
  el("restart-sender").disabled = senderActionPending || !playback.restart_ready || profileLocked || snapshot.capture_active;
}

async function request(path, { signal, timeoutMs = 8000, ...init } = {}) {
  if (reloadRequired && path !== "/api/state" && path !== "/api/options") {
    throw new Error("Reload the panel to see current data.");
  }
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (signal?.aborted) cancel();
  else signal?.addEventListener("abort", cancel, { once: true });
  let timedOut = false;
  const deadline = setTimeout(() => {
    timedOut = true;
    cancel();
  }, timeoutMs);
  try {
    const response = await fetch(path, { ...init, signal: controller.signal });
    const result = response.headers.get("Content-Type")?.includes("application/json") ? await response.json() : null;
    if (!response.ok) throw Object.assign(new Error(result?.error || response.statusText), { code: result?.code });
    if (result === null) throw new Error("The audio service did not return panel data.");
    return result;
  } catch (error) {
    if (!timedOut) throw error;
    const message = init.method === "POST"
      ? "The audio service did not confirm the request. Check the current state before trying again."
      : "The audio service took too long to respond.";
    throw Object.assign(new Error(message), { code: "request_timeout" });
  } finally {
    clearTimeout(deadline);
    signal?.removeEventListener("abort", cancel);
  }
}

async function post(path, body) {
  if (reloadRequired) throw new Error("Reload this tab to use the updated panel.");
  const { token, service_id: service } = options;
  try {
    const result = await request(path, {
      method: "POST",
      timeoutMs: 15000,
      headers: { "Content-Type": "application/json", "X-Edge-Control": token },
      body: JSON.stringify(body),
    });
    if (options.service_id !== service) throw new Error("Check the current state after the audio service restarted.");
    return result;
  } catch (error) {
    if (error.code === "connection_expired" || error.code === "request_timeout") {
      // Refresh readback only. This action may have changed audio or started a capture.
      try { await refresh(); } catch { /* The regular poll can still reconnect. */ }
    }
    throw error;
  }
}

function saveJson(filename, value) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2) + "\n"], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const isActive = (state) => ["starting", "waiting", "measuring", "stopping"].includes(state);
const traceSeries = [
  ["deck_ms", "#88cbfa"], ["edge_ms", "#f4ac7e"], ["delay_ms", "#c4f477"],
];
const gamePhaseNames = { before_game: "Before game", game_running: "Game running", after_game: "After closing game" };
let captureSnapshot;
let captureStateAvailable = false;
let captureActionPending = false;
let captureChange = 0;
let sweepPreview;
let latestSweep;
let sweepStateAvailable = false;
let earlierSweep;
let savedSweepId = "";
let loadedSweepBefore;
let sweepPageRequest;
let sweepPageError;
let renderedSweepRange;
let renderedSweepReference;
let inspectedSweepArm;
let sweepArmCopyPending = false;
let sweepActionPending = false;
let packetTrace;

function drawChart(canvas, rows, series, { from, until, min, max, guide, markers = [] }) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width < 80 || height < 80) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const context = canvas.getContext("2d");
  context.scale(dpr, dpr);
  const left = 40, right = width - 14, top = 14, bottom = height - 28;
  const x = (time) => left + (right - left) * (time - from) / (until - from);
  const y = (value) => bottom - (bottom - top) * (value - min) / (max - min);
  context.font = "12px system-ui";
  context.lineWidth = 1;
  for (let index = 0; index <= 4; index += 1) {
    const value = min + index * (max - min) / 4;
    context.strokeStyle = "#41493c";
    context.beginPath();
    context.moveTo(left, y(value));
    context.lineTo(right, y(value));
    context.stroke();
    context.fillStyle = "#b8bdb1";
    context.textAlign = "right";
    context.fillText(value.toFixed(1), left - 7, y(value) + 4);
  }
  context.fillStyle = "#b8bdb1";
  context.textAlign = "left";
  context.fillText(from.toFixed(0) + " s", left, height - 7);
  context.textAlign = "right";
  context.fillText(until.toFixed(0) + " s", right, height - 7);
  if (guide !== undefined) {
    context.setLineDash([3, 4]);
    context.strokeStyle = "#b8bdb1";
    context.beginPath();
    context.moveTo(left, y(guide));
    context.lineTo(right, y(guide));
    context.stroke();
    context.setLineDash([]);
  }
  context.strokeStyle = "#f2cf75";
  for (const mark of markers) {
    context.beginPath();
    context.moveTo(x(mark), top);
    context.lineTo(x(mark), bottom);
    context.stroke();
  }
  for (const [key, color] of series) {
    context.strokeStyle = color;
    context.lineWidth = 2;
    context.beginPath();
    let previous = null;
    const isolated = [];
    let single = null;
    for (const row of rows) {
      if (!Number.isFinite(row[key])) {
        if (single) isolated.push(single);
        previous = null;
        single = null;
        continue;
      }
      if (previous === null || row.stream !== previous.stream || row.epoch !== previous.epoch
          || row.t_s - previous.t_s > (row.maxStep ?? 1)) {
        if (single) isolated.push(single);
        context.moveTo(x(row.t_s), y(row[key]));
        single = row;
      } else {
        context.lineTo(x(row.t_s), y(row[key]));
        single = null;
      }
      previous = row;
    }
    context.stroke();
    if (single) isolated.push(single);
    context.fillStyle = color;
    for (const point of isolated) {
      context.beginPath();
      context.arc(x(point.t_s), y(point[key]), 2.5, 0, Math.PI * 2);
      context.fill();
    }
  }
}

function renderPlot() {
  if (!captureSnapshot) return;
  const last = captureSnapshot.samples.at(-1)?.t_s ?? 0;
  const until = Math.max(20, last);
  const from = Math.max(0, until - 60);
  const rows = captureSnapshot.samples.filter((row) => row.t_s >= from);
  const values = rows.flatMap((row) => traceSeries.map(([key]) => row[key]).filter(Number.isFinite));
  const min = 10 * Math.floor(Math.min(0, ...values) / 10);
  const max = 10 * Math.ceil(Math.max(10, ...values) / 10);
  const markers = (captureSnapshot.game_markers || []).map((mark) => mark.t_s)
    .filter((time) => from <= time && time <= until);
  for (const id of ["latency-plot", "tuning-latency-plot", "sweep-latency-plot"]) {
    drawChart(el(id), rows, traceSeries, { from, until, min, max, markers });
  }
}

function renderPacketPlot() {
  if (!packetTrace) return;
  const { rows, now_ms: now, window_ms: length } = packetTrace;
  const sender = rows.filter((row) => row.kind === "sender").map((row) => ({
    t_s: (row.sample_ms - now) / 1000,
    gap: row.max_gap_us > 0 ? row.max_gap_us / 1000 : null,
    write: row.max_write_us > 0 || (row.window_sent > 0 && row.max_write_us === 0) ? row.max_write_us / 1000 : null,
    stream: row.stream,
    maxStep: 1.7 * (row.sample_period_ms || 250) / 1000,
  }));
  const marks = rows.filter((row) => row.kind === "heard_cut").map((row) => (row.sample_ms - now) / 1000);
  const max = 5 * Math.ceil(Math.max(12, ...sender.flatMap((row) => [row.gap || 0, row.write || 0])) / 5);
  drawChart(el("packet-plot"), sender, [["gap", "#f4ac7e"], ["write", "#88cbfa"]], {
    from: -length / 1000, until: 0, min: 0, max, guide: 512000 / 48000, markers: marks,
  });
}

function drawPackets(status) {
  const { latest, fresh, sender_active: active, latest_current: current, now_ms: now } = status;
  let caption = active ? "Waiting for this sender’s first sample" : "No sender running";
  if (fresh) {
    caption = "Live host write timing";
    if (latest.window_ms > 0) caption += " · " + latest.window_ms + " ms window";
  } else if (current) {
    caption = "No recent telemetry from the running sender";
  }
  if (latest && !fresh) caption += " · Last recorded sample " + Math.floor(Math.max(0, now - latest.sample_ms) / 1000) + " s ago";
  el("packet-status").textContent = caption;
  const microseconds = (value) => Number.isFinite(value) ? (value / 1000).toFixed(2) + " ms" : "Unavailable";
  const count = (value) => Number.isInteger(value) ? value : "—";
  const frame = (value) => value > 0 ? value : "—";
  const report = latest?.headset_report_id > 0 ? "0x" + latest.headset_report_id.toString(16) : "—";
  list(el("packet-summary"), latest ? {
    "Longest gap / write": latest.max_gap_us > 0 || latest.max_write_us > 0 || latest.window_sent > 0
      ? microseconds(latest.max_gap_us || null) + " / " + microseconds(latest.max_write_us) : "No write measured",
    "Reports per second": Number.isFinite(latest.window_sent) && latest.window_ms > 0
      ? (latest.window_sent * 1000 / latest.window_ms).toFixed(1) : "Unavailable",
    "Report format / FE": report + " / " + (latest.sent > 0 ? count(latest.fe) : "—"),
    "Opus mode": latest.codec_applied === 1 ? "Restricted low delay" : latest.codec_applied === 0 ? "Audio" : "Unavailable",
    "Frames observed / requested": frame(latest.block_observed) + " / " + frame(latest.block_requested),
    "Other callback sizes / partial blocks carried forward": count(latest.non512_callbacks) + " / " + count(latest.staging_carry_events),
    "Late gaps in window": latest.late_gaps ?? "Unavailable",
    "Failed writes / full-queue events": count(latest.failed) + " / " + count(latest.queue_full),
    "Source frames not queued": count(latest.unadmitted_frames),
    "Last report counter": latest.sent > 0 ? count(latest.counter) : "Unavailable",
    "Re-primes requested / started / resumed": [latest.reprime_requested, latest.reprime_started, latest.reprime_resumed].map(count).join(" / "),
  } : {});
  el("packet-export").disabled = !packetTrace.rows.length;
  renderPacketPlot();
}

function setupPacketTrace() {
  const report = (message) => {
    const result = el("packet-action-result");
    result.textContent = message;
    result.hidden = false;
  };
  const marker = el("packet-mark");
  marker.disabled = false;
  marker.addEventListener("click", async () => {
    marker.disabled = true;
    try {
      const mark = await post("/api/packets/mark", {});
      report("Listening marker added at " + timeFormat.format(mark.timestamp_ms) + ".");
    } catch (error) {
      report(error.message);
    } finally {
      marker.disabled = false;
    }
  });
  el("packet-export").addEventListener("click", async () => {
    const displayed = packetTrace;
    if (!displayed?.rows.length) return;
    try {
      const current = await request("/api/packets", { timeoutMs: 1000 }).catch(() => null);
      const rows = Array.isArray(current?.rows) ? current.rows : [];
      const currentIds = new Set(rows.map((row) => row.id));
      const includesDisplayed = current?.generation === displayed.generation &&
        current.cursor >= displayed.cursor && displayed.rows.every((row) => currentIds.has(row.id));
      saveJson("edge-packet-trace.json", includesDisplayed ? current : displayed);
      report(includesDisplayed ? "Saved packet trace." : "Saved the trace shown on the chart.");
    } catch (error) {
      report(error.message);
    }
  });
  window.addEventListener("resize", renderPacketPlot);
  async function pollPackets() {
    try {
      if (!document.hidden && !el("tuning").hidden) {
        const path = "/api/packets";
        let next = await request(packetTrace ? path + "?after=" + packetTrace.cursor : path);
        const restarted = packetTrace && next.generation !== packetTrace.generation;
        if (restarted && !next.reset) next = await request(path);
        const history = next.reset || restarted ? [] : packetTrace.rows;
        next.rows = history.concat(next.rows).filter((row) => row.sample_ms >= next.now_ms - next.window_ms).slice(-600);
        packetTrace = next;
        drawPackets(next);
      }
    } catch {
      el("packet-status").textContent = packetTrace?.latest
        ? "Could not read sender telemetry · Showing the last recorded sample" : "Could not read sender telemetry";
    } finally {
      setTimeout(pollPackets, Number(el("packet-refresh").value));
    }
  }
  pollPackets();
}

const inputFlagLabels = { clipped: "Input clipped", quiet: "Input too quiet",
  ambiguous: "Ambiguous probe match", weak: "Weak probe match" };

function windowReason(reason) {
  const common = { matched: "Both probes matched", corroborated: "Consistent matches across windows",
    confirming: "Waiting for a confirming window", out_of_range: "Outside the supported delay range",
    weak_match: "Probe match too weak" };
  const [branch, issue] = (reason || "").split("_");
  if ((branch === "edge" || branch === "deck") && inputFlagLabels[issue]) {
    return (branch === "edge" ? "Edge" : "Deck") + " · " + inputFlagLabels[issue].toLowerCase();
  }
  return common[reason];
}

function captureDiagnostics(summary) {
  const describe = (counts, reasonLabel) => Object.entries(counts ?? {})
    .sort((first, second) => second[1] - first[1])
    .map(([reason, count]) => (reasonLabel(reason) ?? "Reason unavailable") + " (" + count + ")")
    .join(" · ");
  const pairs = describe(summary?.pair_rejections, windowReason);
  const inputLabel = (reason) => inputFlagLabels[reason];
  const edge = describe(summary?.input_flags?.edge, inputLabel);
  const deck = describe(summary?.input_flags?.deck, inputLabel);
  return {
    ...(pairs ? { "Windows without paired timing": pairs } : {}),
    ...(edge ? { "Edge input flags": edge } : {}),
    ...(deck ? { "Deck input flags": deck } : {}),
  };
}

function continuityLabel(screen) {
  if (!screen) return "Unavailable";
  const events = Number.isInteger(screen.candidate_clusters) ? String(screen.candidate_clusters) : "Unscored";
  return events + " · " + screen.assessed_seconds.toFixed(2) + " s assessed"
    + (screen.unresolved_windows ? " · " + screen.unresolved_windows + " unresolved windows" : "");
}

function captureReading(state) {
  const latest = state.samples.at(-1);
  if (!latest) return "";
  const time = " at " + latest.t_s.toFixed(2) + " s";
  return Number.isFinite(latest.delay_ms) ? "Edge minus Deck " + latest.delay_ms.toFixed(2) + " ms" + time
    : (windowReason(state.latest_window?.reason) || "No paired reading") + time;
}

function drawSweepCapture(state) {
  if (!sweepStateAvailable) state = undefined;
  const arm = state?.sweep_arm;
  const matches = state?.sweep_owned && latestSweep?.active && arm?.run === latestSweep.run
    && arm.number === latestSweep.index;
  const active = matches && isActive(state.state);
  const status = el("sweep-capture-status");
  let message = "Could not read the sweep capture status.";
  if (state) {
    if (latestSweep?.stopping) message = "Stopping the sweep and restoring the saved profile.";
    else if (active || matches && state.state === "error") message = "Arm " + arm.number + " · " + state.message;
    else if (latestSweep?.active || state.sweep_owned) message = "Waiting for the current sweep arm.";
    else message = "No sweep capture is running.";
  }
  if (status.textContent !== message) status.textContent = message;
  const readout = el("sweep-capture-readout");
  const wasHidden = readout.hidden;
  readout.hidden = !active || !state.samples.length;
  el("sweep-capture-reading").textContent = readout.hidden ? "" : captureReading(state);
  return wasHidden && !readout.hidden;
}

let recorderSaved;
let recorderShown;
let recorderBusy = true;
let recorderSaving = false;
let recorderChange = 0;

function recorderFields() {
  return { ssh_host: el("recorder-host").value, line_in: el("recorder-endpoint").value };
}

function loadRecorderFields() {
  recorderShown = recorderSaved;
  for (const [id, key] of [["recorder-host", "ssh_host"], ["recorder-endpoint", "line_in"]]) {
    const input = el(id);
    const value = recorderShown?.settings?.[key] ?? "";
    if (input.value !== value) input.value = value;
  }
}

function drawRecorderForm() {
  const form = el("recorder-form");
  const writable = !!recorderSaved?.revision;
  const stale = recorderShown?.revision !== recorderSaved?.revision;
  const blocked = !writable || recorderBusy || recorderSaving;
  el("recorder-host").disabled = blocked;
  el("recorder-endpoint").disabled = blocked;
  el("reload-recorder").hidden = !stale;
  el("reload-recorder").disabled = recorderSaving;
  el("save-recorder").disabled = blocked || stale || !form.checkValidity()
    || sameProfile(recorderFields(), recorderShown?.settings || { ssh_host: "", line_in: "" });
  el("recorder-status").textContent = stale ? "The saved recorder changed. Reload its fields to continue."
    : recorderSaved?.message || "Reading the saved recorder setup";
}

function drawRecorder(setup, busy) {
  if (!setup) return;
  const clean = !recorderShown || sameProfile(recorderFields(), recorderShown.settings || { ssh_host: "", line_in: "" });
  recorderSaved = setup;
  recorderBusy = busy;
  if (clean && !recorderSaving) loadRecorderFields();
  drawRecorderForm();
}

function setupRecorderForm() {
  const form = el("recorder-form");
  const result = el("recorder-result");
  form.addEventListener("input", drawRecorderForm);
  el("reload-recorder").addEventListener("click", () => {
    loadRecorderFields();
    drawRecorderForm();
    result.textContent = "";
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (el("save-recorder").disabled) return;
    const payload = { settings: recorderFields(), revision: recorderShown.revision };
    recorderSaving = true;
    recorderChange++;
    drawRecorderForm();
    el("start-capture").disabled = true;
    drawSweepStart();
    result.textContent = "Saving recorder…";
    try {
      recorderSaved = await post("/api/harness/recorder", payload);
      loadRecorderFields();
      result.textContent = "Recorder setup saved.";
    } catch (error) {
      result.textContent = error.message;
    } finally {
      recorderChange++;
      recorderSaving = false;
      drawRecorderForm();
    }
  });
}

function drawCapture(state) {
  captureSnapshot = state;
  captureStateAvailable = true;
  const running = isActive(state.state);
  drawRecorder(state.recorder, running || !!state.sweep_owned);
  el("capture-status").textContent = state.available || running || state.external || state.sweep_owned
    ? state.message : "The Windows recorder needs setup.";
  if (state.sweep_owned && !running) {
    el("capture-status").textContent = "The sweep is between measurements. The chart retains the last readings.";
  }
  el("capture-sweep-link").hidden = !state.sweep_owned;
  el("capture-route").textContent = state.external ? "Standalone recorder · Read-only"
    : state.route ? state.route + " headphone output" + (state.sweep_arm ? " · Sweep arm " + state.sweep_arm.number : "")
      : "Waiting for a measurement";
  el("start-capture").disabled = captureActionPending || !state.available || running || !!state.sweep_owned || recorderSaving;
  drawSweepStart(state);
  el("stop-capture").disabled = captureActionPending || !running || state.state === "stopping" || !!state.external || !!state.sweep_owned;
  drawGamePhases(state);
  el("export-capture").disabled = captureActionPending || !state.id || state.summary.windows === 0
    || running || !!state.external || !!state.sweep_owned;
  for (const [id, slot, recording] of [
    ["capture-archive", "latest", state.archive_recording_id],
    ["completed-capture-archive", "completed",
      state.distinct_completed_archive ? state.completed_archive_recording_id : null],
  ]) {
    const section = el(id);
    const link = section.querySelector("a");
    section.hidden = !recording;
    if (recording) link.href = "/api/harness/" + slot + "-windows?recording=" + encodeURIComponent(recording);
    else link.removeAttribute("href");
  }
  el("capture-archive-error").hidden = !state.archive_error || !!state.sweep_owned;
  for (const control of el("capture-fields").querySelectorAll("select")) control.disabled = running || !!state.sweep_owned;
  el("capture-duration_s").disabled ||= el("capture-probe").value === options.harness.one_pass.probe;
  const format = (stats) => stats
    ? stats.median_ms.toFixed(2) + " ms median · " + stats.p90_ms.toFixed(2) + " ms p90"
    : "No matched readings";
  const otherPlayback = state.other_playback?.latest;
  list(el("capture-summary"), {
    "Edge minus Deck": format(state.summary.delay_ms),
    "Deck jack": format(state.summary.deck_ms),
    "Edge jack": format(state.summary.edge_ms),
    [state.external ? "Recent chart windows matched" : "Matched windows"]:
      (state.summary.delay_ms?.count ?? 0) + " of " + state.summary.windows,
    ...captureDiagnostics(state.summary),
    ...(state.external ? {} : { "Flagged Edge-only windows": state.summary.flagged_edge_only_windows }),
    ...(state.summary.continuity ? { "Edge-only candidates": continuityLabel(state.summary.continuity) } : {}),
    ...(otherPlayback ? { "Other linked streams, last check": "Deck " + otherPlayback.deck + " · Edge " + otherPlayback.edge } : {}),
    ...probeGeometry(state.source_geometry),
    ...(state.route && !state.external ? { "Probe executable": probeBuildLabel(state.capture_format?.probe_build) } : {}),
    ...(state.route === "Bluetooth" ? { "Scan timing before probe": scanTimingLabel(state.page_scan_timing) } : {}),
  });
  const context = state.context.latest;
  const captureContext = el("capture-context");
  captureContext.hidden = !context;
  if (context) {
    const sender = context.sender;
    const badges = [sender?.settings.fe === undefined ? "Sender readback unavailable" : "FE " + sender.settings.fe,
      "Page scan " + pageScanLabel(context.page_scan).toLowerCase()];
    if (Number.isInteger(sender?.frames)) badges.splice(1, 0, sender.frames + " frames");
    captureContext.textContent = badges.join(" · ") + (context.id > 1
      ? ". Sender or scan readback changed during the run. The timing above includes every matched window."
      : "");
  }
  const latest = state.samples.at(-1);
  const latestWindow = state.latest_window;
  el("capture-window").hidden = !latest;
  if (latest) {
    const timed = state.samples.reduce((last, row) => Number.isFinite(row.uncertainty_ms) ? row : last, undefined);
    const scalar = (value, suffix) => Number.isFinite(value) ? value.toFixed(2) + suffix : "Unavailable";
    list(el("capture-window-details"), {
      "Window ends at": scalar(latest.t_s, " s"),
      "Paired delay": scalar(latest.delay_ms, " ms"),
      ...(latestWindow ? {
        "Probe check": windowReason(latestWindow.reason) || "Unavailable",
        "Deck input": scalar(latestWindow.deck_db, " dBFS"),
        "Edge input": scalar(latestWindow.edge_db, " dBFS"),
        "Deck / Edge match": scalar(latestWindow.deck_match, "") + " / " + scalar(latestWindow.edge_match, ""),
        ...(latestWindow.edge_match_status && latestWindow.deck_match_status ? {
          "Edge input check": inputFlagLabels[latestWindow.edge_match_status] ?? "Matched",
          "Deck input check": inputFlagLabels[latestWindow.deck_match_status] ?? "Matched",
        } : {}),
        ...(latestWindow.edge_only ? { "Waveform flag": "Edge-only candidate in this window" } : {}),
      } : {}),
      "Latest jack timing uncertainty": timed
        ? "±" + scalar(timed.uncertainty_ms, " ms") + " at " + scalar(timed.t_s, " s") : "Unavailable",
    });
  }
  const reading = captureReading(state);
  const chartStatus = el("capture-status").textContent;
  el("tuning-capture-status").textContent = reading
    ? chartStatus + " · " + (running ? "Latest window · " : "Last window · ") + reading : chartStatus;
  el("tuning-latency-plot").hidden = !latest;
  el("tuning-latency-legend").hidden = !latest;
  drawSweepCapture(state);
  renderPlot();
}

function drawGamePhases(state) {
  const markers = state.game_markers || [];
  const manual = !state.external && !state.sweep_owned && ["waiting", "measuring"].includes(state.state);
  const ready = manual && captureStateAvailable && !captureActionPending && !!state.samples.length;
  el("capture-game-controls").hidden = !manual;
  el("mark-game-running").disabled = !ready || markers.length > 0;
  el("mark-game-closed").disabled = !ready || markers.length !== 1 || state.samples.at(-1).t_s <= markers[0].t_s;
  const phases = state.game_phases || [];
  el("capture-game-results").hidden = phases.length === 0;
  const timing = (value) => value ? value.median_ms.toFixed(2) + " / " + value.p90_ms.toFixed(2) : "—";
  el("capture-game-rows").replaceChildren(...phases.map((phase) => {
    const row = document.createElement("tr");
    const header = document.createElement("th");
    header.scope = "row";
    header.textContent = gamePhaseNames[phase.phase] || phase.phase;
    row.append(header);
    const cells = [phase.start_s.toFixed(2) + " s", timing(phase.delay_ms), timing(phase.deck_ms), timing(phase.edge_ms),
      (phase.delay_ms?.count ?? 0) + " of " + phase.windows, phase.flagged_edge_only_windows];
    for (const value of cells) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }));
}

function markCaptureUnavailable() {
  captureStateAvailable = false;
  const message = "Could not read the measurement status."
    + (captureSnapshot?.samples.length ? " The chart retains earlier readings." : "");
  el("capture-status").textContent = message;
  el("tuning-capture-status").textContent = message;
  el("capture-window").hidden = true;
  for (const id of ["start-capture", "stop-capture", "export-capture", "mark-game-running", "mark-game-closed"]) {
    el(id).disabled = true;
  }
  recorderBusy = true;
  drawRecorderForm();
  drawSweepStart(null);
  drawSweepCapture();
}

function captureOptions() {
  const values = Object.fromEntries([...el("capture-fields").querySelectorAll("select")]
    .map((control) => [control.name, control.value]));
  for (const key of ["level_db", "window_ms", "duration_s"]) values[key] = Number(values[key]);
  return values;
}

function setupCapture() {
  el("recorder-setup").hidden = options.harness.recorder_setup !== true;
  setupRecorderForm();
  const labels = { probe_route: "Probe output", probe: "Probe sound", level_db: "Probe level (dBFS)",
    window_ms: "Match window (ms)", duration_s: "Capture duration (s)" };
  const choiceLabels = {
    probe_route: { steam_default: "Follow SteamOS output", bluetooth: "Edge Bluetooth", usb: "Edge native USB" },
    probe: { program: "Program (music-like)", soft: "Soft noise", reference: "Reference",
      pilot: "Pilot tones", prbs: "One-pass noise (PRBS)" },
  };
  for (const [field, values] of Object.entries(options.harness.choices)) {
    const group = document.createElement("div");
    const label = document.createElement("label");
    label.htmlFor = "capture-" + field;
    label.textContent = labels[field];
    const input = document.createElement("select");
    input.id = label.htmlFor;
    input.name = field;
    for (const value of values) input.add(new Option(choiceLabels[field]?.[value] ?? String(value), value));
    input.value = options.harness.defaults[field];
    group.append(label, input);
    el("capture-fields").append(group);
  }
  const captureForm = el("capture-form");
  el("capture-probe_route").setAttribute("aria-describedby", "capture-route-note");
  const probe = el("capture-probe");
  const duration = el("capture-duration_s");
  let continuousDuration = duration.value;
  probe.setAttribute("aria-describedby", "capture-probe-note");
  duration.setAttribute("aria-describedby", "capture-probe-note");
  function syncProbe() {
    const rule = options.harness.one_pass;
    const onePass = probe.value === rule.probe;
    duration.value = onePass ? String(rule.duration_s) : continuousDuration;
    duration.disabled = onePass || probe.disabled;
    const note = el("capture-probe-note");
    note.hidden = !onePass;
    note.textContent = onePass ? "This probe plays once. The " + rule.duration_s + " s capture scores up to "
      + rule.scored_seconds + " s of probe audio." : "";
    el("sweep-probe-summary").textContent = probe.selectedOptions[0].textContent + " · " + duration.value
      + " s capture per arm" + (onePass ? " · up to " + rule.scored_seconds + " s scored" : "") + ".";
  }
  captureForm.addEventListener("change", (event) => {
    if (event.target === duration) continuousDuration = duration.value;
    if (event.target === probe || event.target === duration) syncProbe();
  });
  syncProbe();
  const result = el("capture-action-result");
  async function changeCapture(action, payload, button) {
    if (captureActionPending || button.disabled) return;
    captureActionPending = true;
    captureChange++;
    button.disabled = true;
    result.textContent = "";
    let updated;
    try {
      updated = await post("/api/harness/" + action, payload);
    } catch (error) {
      if (error.code === "request_timeout") markCaptureUnavailable();
      result.textContent = error.message;
    } finally {
      captureActionPending = false;
      if (updated) drawCapture(updated);
      else if (captureStateAvailable && captureSnapshot) drawCapture(captureSnapshot);
      if (action !== "game-phase") await refresh().catch(() => {});
    }
  }
  captureForm.addEventListener("submit", (event) => {
    event.preventDefault();
    changeCapture("start", captureOptions(), el("start-capture"));
  });
  el("stop-capture").addEventListener("click", () => {
    const recording = captureSnapshot?.id;
    if (recording) changeCapture("stop", { recording }, el("stop-capture"));
  });
  for (const [id, phase] of [["mark-game-running", "game_running"], ["mark-game-closed", "after_game"]]) {
    const button = el(id);
    button.addEventListener("click", () => {
      const recording = captureSnapshot?.id;
      if (recording) changeCapture("game-phase", { recording, phase }, button);
    });
  }
  el("export-capture").addEventListener("click", async () => {
    const result = el("capture-export-result");
    const recording = captureSnapshot?.id;
    if (!recording || el("export-capture").disabled) return;
    try {
      const data = await request("/api/harness/windows?recording=" + encodeURIComponent(recording), { timeoutMs: 30000 });
      if (data.recording !== recording) throw new Error("The measurement changed. Review the current chart.");
      saveJson("edge-capture-" + recording + ".json", data);
      result.textContent = "Window data downloaded. The file contains measurement metadata.";
    } catch (error) {
      result.textContent = error.message;
    }
    result.hidden = false;
  });
  window.addEventListener("resize", renderPlot);
  window.addEventListener("hashchange", renderPlot);
  async function pollCapture() {
    const change = captureChange;
    const revision = recorderChange;
    try {
      if (!captureActionPending && !document.hidden && ["harness", "tuning", "sweeps"].some((id) => !el(id).hidden)) {
        const capture = await request("/api/harness");
        if (change === captureChange && revision === recorderChange) drawCapture(capture);
      }
    } catch {
      if (change === captureChange && revision === recorderChange) markCaptureUnavailable();
    } finally {
      setTimeout(pollCapture, 900);
    }
  }
  pollCapture();
}

function sweepBase() {
  const base = snapshot.settings;
  return base.mode === "final" ? { ...base, mode: "adjustable" } : base;
}

function drawSweepStart(capture = captureSnapshot) {
  el("sweep-recorder-setup").hidden = !capture || capture.available;
  if (snapshot) {
    const base = "Base for a new sweep · " + label(sweepBase()) + (stateAvailable ? "" : " · Last read");
    if (el("sweep-base").textContent !== base) el("sweep-base").textContent = base;
  }
  const canPreview = stateAvailable && sweepStateAvailable && !latestSweep?.active && !sweepActionPending;
  el("preview-sweep").disabled = !canPreview;
  el("start-sweep").disabled = !canPreview || !captureStateAvailable
    || !capture?.available || isActive(capture.state) || !!capture.sweep_owned
    || recorderBusy || recorderSaving || !sweepPreview || sweepPreview.saved_revision !== snapshot.revision
    || !!snapshot?.external_capture;
}

function markSweepUnavailable(message) {
  sweepStateAvailable = false;
  el("stop-sweep").disabled = true;
  el("sweep-status").textContent = message;
  drawSweepStart();
  drawSweepCapture();
}

function drawSweep(sweep) {
  const reconnected = !sweepStateAvailable && latestSweep !== undefined;
  if (!savedSweepId && latestSweep?.run !== sweep.run) {
    sweepPageRequest?.abort();
    sweepPageRequest = undefined;
    earlierSweep = undefined;
    loadedSweepBefore = undefined;
    sweepPageError = undefined;
  }
  latestSweep = sweep;
  sweepStateAvailable = true;
  if (drawSweepCapture(captureStateAvailable ? captureSnapshot : undefined)) renderPlot();
  for (const control of el("sweep-axes").querySelectorAll("input, select, button")) control.disabled = sweep.active;
  el("add-sweep-axis").disabled = sweep.active;
  el("sweep-design").disabled = sweep.active;
  el("sweep-variants").disabled = sweep.active;
  el("sweep-switch").disabled = sweep.active;
  el("sweep-keep-windows").disabled = sweep.active;
  drawSweepStart();
  el("stop-sweep").disabled = !sweep.active || sweep.stopping || sweepActionPending;
  el("sweep-recorder-busy").hidden = !snapshot.external_capture;
  if (reconnected || sweep.run && (sweep.active || !sweepPreview)) el("sweep-status").textContent = sweep.message;
  drawSweepPage();
}

function sweepResultPage() {
  return earlierSweep || (savedSweepId ? null : latestSweep);
}

function sweepSettingEntry(key, value) {
  const field = Object.hasOwn(options.fields, key) ? options.fields[key] : undefined;
  const choices = key === "mode" ? options.modes : field?.choices;
  const name = key === "mode" ? "Playback mode" : field?.label ?? key;
  let display = value;
  if (typeof value === "string" && choices && Object.hasOwn(choices, value)) display = choices[value];
  else if (typeof value === "boolean") display = value ? "On" : "Off";
  else if (value === null || typeof value === "object") display = JSON.stringify(value);
  return [name, display];
}

function sweepTiming(reading) {
  return reading ? reading.median_ms + " / " + reading.p90_ms + " ms" : "Unavailable";
}

function probeGeometry(value) {
  if (!value) return {};
  const { preferred_frames: preferred, latest_cycle_frames: cycle, latest_chunk_frames: chunk,
    min_cycle_frames: minCycle, max_cycle_frames: maxCycle } = value;
  const range = minCycle === maxCycle ? minCycle : minCycle + "–" + maxCycle;
  return {
    "Probe frame request": preferred + " frames",
    "Probe graph cycle": Number.isInteger(cycle) ? cycle + " frames (latest)" : "Unavailable",
    ...(Number.isInteger(minCycle) ? { "Probe graph cycle range": range + " frames" } : {}),
    "Probe frames queued": chunk + " frames (latest callback)",
  };
}

function probeBuildLabel(build) {
  if (!build?.executable_sha256) return "Unavailable";
  if (build.package_digest_match === true) return "Matches package";
  if (build.package_digest_match === false) return "Differs from package";
  return "Package comparison unavailable";
}

function sweepArmStatus(capture) {
  if (capture.state !== "idle") {
    const observed = capture.observed_summary;
    const reason = capture.message || capture.state;
    return observed?.delay_ms || observed?.deck_ms || observed?.edge_ms ? "Observed only · " + reason : reason;
  }
  return capture.summary?.delay_ms ? "Timing measured" : "No matched timing";
}

function drawSweepReference(page) {
  const reference = page?.reference;
  el("sweep-reference").hidden = !reference;
  const run = reference ? page.run : undefined;
  if (renderedSweepReference === run) return;
  renderedSweepReference = run;
  if (!reference) return;
  const { capture, profile } = reference;
  const timing = capture.summary?.delay_ms;
  const mode = sweepSettingEntry("mode", profile.mode)[1] ?? "Mode unavailable";
  list(el("sweep-reference-summary"), {
    "Requested recipe": mode + (Number.isInteger(profile.fe) ? " · FE " + profile.fe : ""),
    "Edge minus Deck (median / p90)": sweepTiming(timing),
    "Matched windows": capture.summary ? (timing?.count ?? 0) + " of " + capture.summary.windows : "Unavailable",
    "Edge-only candidates": continuityLabel((capture.summary || capture.observed_summary)?.continuity),
    "Page scan": pageScanLabel(capture.context?.first?.page_scan),
    "Result": sweepArmStatus(capture),
    ...(capture.window_export_error ? { "Window retention": capture.window_export_error } : {}),
  });
}

function inspectSweepArm(page, row) {
  if (sweepResultPage()?.run !== page.run) return;
  inspectedSweepArm = { run: page.run, schema: page.profile_schema, row };
  const { capture, profile } = row;
  const settings = page.capture_settings;
  const observed = capture.summary ?? capture.observed_summary;
  const format = capture.capture_format;
  const windowExport = capture.window_export;
  const sender = capture.sender_at_start || capture.context?.first?.sender;
  const unit = (value, suffix) => Number.isFinite(value) ? value + suffix : "Unavailable";
  const heading = el("sweep-arm-heading");
  heading.textContent = row.number === 1 ? "Reference recipe · Arm 1" : "Arm " + row.number + " recipe";
  list(el("sweep-arm-recipe"), Object.fromEntries(Object.entries(profile).map(([key, value]) => sweepSettingEntry(key, value))));
  list(el("sweep-arm-capture"), {
    "Probe": [...el("capture-probe").options].find((probe) => probe.value === settings?.probe)?.text
      ?? settings?.probe ?? "Unavailable",
    "Probe level": unit(settings?.level_db, " dBFS"),
    "Match window": unit(settings?.window_ms, " ms"),
    "Requested capture duration": unit(settings?.duration_s, " s"),
    ...(Number.isFinite(format?.duration_seconds) && format.duration_seconds !== settings?.duration_s
      ? { "Probe analysis duration": unit(format.duration_seconds, " s") } : {}),
    "Recorder mode": format?.recorder_mode === "wasapi_shared" ? "WASAPI shared" : format?.recorder_mode ?? "Unavailable",
    "Recorder input rate": unit(format?.input_sample_rate, " Hz"),
    "Analysis rate": unit(format?.analysis_rate, " Hz"),
    ...probeGeometry(capture.source_geometry),
    "Probe PCM SHA-256": format?.source_pcm_sha256 ?? "Unavailable",
    "Probe executable SHA-256": format?.probe_build?.executable_sha256 ?? "Unavailable",
    "Probe executable provenance": probeBuildLabel(format?.probe_build),
    "Windows recorder source SHA-256": format?.recorder_source_sha256 ?? "Unavailable",
    "Restart policy": page.restart_each === true ? "Restart before every arm"
      : page.restart_each === false ? "Restart when settings require it" : "Unavailable",
    "Page scan": pageScanLabel(capture.context?.first?.page_scan),
    "Scan timing before probe": scanTimingLabel(capture.page_scan_timing),
    "Sender executable SHA-256": sender?.build?.executable_sha256 ?? "Unavailable",
    "Result": sweepArmStatus(capture),
    ...(observed ? {
      "Observed Deck jack (median / p90)": sweepTiming(observed.deck_ms),
      "Observed Edge jack (median / p90)": sweepTiming(observed.edge_ms),
      "Observed Edge minus Deck (median / p90)": sweepTiming(observed.delay_ms),
      "Observed paired windows": (observed.delay_ms?.count ?? 0) + " of " + observed.windows,
    } : {}),
    ...captureDiagnostics(observed),
    ...(windowExport ? {
      "Saved windows": unit(windowExport.windows, ""),
      "Compressed size": unit(windowExport.bytes, " bytes"),
      "Window file SHA-256": windowExport.sha256 ?? "Unavailable",
    } : {}),
  });
  const download = el("sweep-arm-download");
  download.parentElement.hidden = !windowExport;
  if (windowExport) {
    download.href = "/api/sweep/windows?run=" + encodeURIComponent(page.run) + "&arm=" + row.number;
    download.textContent = "Download window data for arm " + row.number + " (.json.gz)";
  } else {
    download.removeAttribute("href");
  }
  const copy = el("copy-sweep-arm");
  copy.hidden = !Number.isInteger(page.profile_schema);
  copy.disabled = sweepArmCopyPending;
  el("sweep-arm-result").textContent = "";
  el("sweep-arm-inspector").hidden = false;
  heading.focus();
}

function drawSweepPage() {
  const page = sweepResultPage();
  const resultRun = savedSweepId ? page : latestSweep;
  const run = savedSweepId || page?.run;
  const scope = savedSweepId ? "Saved sweep" : resultRun?.active ? "Current sweep" : "Latest sweep";
  const design = resultRun?.design === "ordered" ? "Custom sequence" : resultRun?.design === "grid" ? "Settings grid" : null;
  el("sweep-run").textContent = run ? [scope, design, run].filter(Boolean).join(" · ") : "Waiting for a sweep";
  drawSweepReference(page);
  if (inspectedSweepArm && inspectedSweepArm.run !== run) {
    inspectedSweepArm = undefined;
    el("sweep-arm-inspector").hidden = true;
  }
  const savedStatus = el("saved-sweep-status");
  savedStatus.hidden = !savedSweepId || !page;
  savedStatus.textContent = savedSweepId ? page?.message ?? "" : "";
  el("sweep-earlier").disabled = !page?.earlier_before || !!sweepPageRequest;
  el("sweep-latest").disabled = !loadedSweepBefore && !sweepPageRequest && !(savedSweepId && !page);
  el("export-sweep").disabled = !page?.receipt_available || !!sweepPageRequest || !!resultRun?.active;
  const rows = page?.recent || [];
  const range = rows.length ? "Arms " + rows.at(-1).number + "–" + rows[0].number
    + " of " + resultRun.completed + " recorded"
    + (resultRun.completed < resultRun.total ? " · " + resultRun.total + " planned." : ".")
    : resultRun?.receipt_available && !resultRun.active ? "No recorded arms. The saved receipt includes the plan."
      : "No recorded arms yet.";
  const message = sweepPageRequest ? "Loading sweep results…" : sweepPageError || range;
  if (el("sweep-page-status").textContent !== message) el("sweep-page-status").textContent = message;
  const pageKey = [page?.run, rows[0]?.number, rows.at(-1)?.number].join("/");
  if (pageKey === renderedSweepRange) return;
  renderedSweepRange = pageKey;
  const table = el("sweep-results");
  const active = document.activeElement;
  const focusedArm = table.contains(active) ? active.dataset.sweepArm : undefined;
  let replacement;
  table.replaceChildren(...rows.map((row) => {
    const result = row.capture;
    const stats = result.summary?.delay_ms;
    const continuity = (result.summary || result.observed_summary)?.continuity;
    const changes = Object.entries(row.changes).map(([key, value]) => sweepSettingEntry(key, value).join(" "));
    const cells = [changes.length ? changes.join(" · ") : row.number === 1 ? "Reference" : "Reference repeat",
      sweepTiming(result.summary?.deck_ms), sweepTiming(result.summary?.edge_ms), sweepTiming(stats),
      result.summary ? (stats?.count ?? 0) + " of " + result.summary.windows : "—",
      continuityLabel(continuity),
      pageScanLabel(result.context?.first?.page_scan),
      sweepArmStatus(result)];
    const tr = document.createElement("tr");
    const arm = document.createElement("th");
    arm.scope = "row";
    const inspect = document.createElement("button");
    inspect.type = "button";
    inspect.className = "secondary";
    inspect.textContent = String(row.number);
    inspect.dataset.sweepArm = page.run + "/" + row.number;
    if (inspect.dataset.sweepArm === focusedArm) replacement = inspect;
    inspect.setAttribute("aria-label", "Inspect arm " + row.number);
    inspect.addEventListener("click", () => inspectSweepArm(page, row));
    arm.append(inspect);
    tr.append(arm);
    for (const value of cells) {
      const cell = document.createElement("td");
      cell.textContent = value;
      tr.append(cell);
    }
    return tr;
  }));
  if (focusedArm) (replacement ?? table.closest(".table-scroll")).focus();
}

async function readSweepPage(run, before) {
  sweepPageRequest?.abort();
  const controller = new AbortController();
  sweepPageRequest = controller;
  sweepPageError = undefined;
  drawSweepPage();
  const query = new URLSearchParams({ run });
  if (before) query.set("before", before);
  try {
    const response = await request("/api/sweep?" + query, { signal: controller.signal });
    if (sweepPageRequest === controller && run === (savedSweepId || latestSweep?.run)) {
      if (response.run !== run) throw new Error("The service returned a different sweep.");
      earlierSweep = response;
      loadedSweepBefore = before;
    }
  } catch (error) {
    if (sweepPageRequest === controller) sweepPageError = error.message;
  } finally {
    if (sweepPageRequest === controller) {
      sweepPageRequest = undefined;
      drawSweepPage();
    }
  }
}

function setupSavedSweeps() {
  const select = el("saved-sweep");
  const refresh = el("refresh-saved-sweeps");
  const older = el("older-saved-sweeps");
  const status = el("saved-sweep-list-status");
  let cursor;
  let pending = false;
  const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

  async function load(before) {
    if (pending) return;
    pending = true;
    refresh.disabled = true;
    older.disabled = true;
    try {
      const query = before ? "?" + new URLSearchParams({ before }) : "";
      const page = await request("/api/sweeps" + query);
      cursor = page.earlier_before;
      const ids = [...new Set([...(savedSweepId ? [savedSweepId] : []), ...page.runs])];
      const choices = ids.map((id) => {
        const match = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z-([0-9a-f]{8})$/.exec(id);
        const date = match && new Date(match[1] + "-" + match[2] + "-" + match[3] + "T"
          + match[4] + ":" + match[5] + ":" + match[6] + "Z");
        const name = date && Number.isFinite(date.valueOf()) ? dateFormat.format(date) + " · " + match[7] : id;
        return new Option(name, id);
      });
      select.replaceChildren(new Option("Follow current sweep", ""), ...choices);
      select.value = savedSweepId;
      status.textContent = page.runs.length ? "" : before ? "No older saved sweeps." : "No saved sweeps yet.";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      pending = false;
      refresh.disabled = false;
      older.disabled = !cursor;
    }
  }

  select.addEventListener("change", () => {
    sweepPageRequest?.abort();
    sweepPageRequest = undefined;
    earlierSweep = undefined;
    loadedSweepBefore = undefined;
    sweepPageError = undefined;
    savedSweepId = select.value;
    if (savedSweepId) readSweepPage(savedSweepId);
    else drawSweepPage();
  });
  refresh.addEventListener("click", () => load());
  older.addEventListener("click", () => load(cursor));
  return load;
}

function setupSweeps() {
  let rowNumber = 0;
  let draftGeneration = 0;
  let actionGeneration = 0;
  const axes = el("sweep-axes");
  const planStatus = el("sweep-plan-status");
  let editedBase;
  let savedListRevision;
  const refreshSavedSweeps = setupSavedSweeps();

  el("inspect-sweep-reference").addEventListener("click", () => {
    const page = sweepResultPage();
    if (page?.reference) inspectSweepArm(page, page.reference);
  });
  const copyArm = el("copy-sweep-arm");
  copyArm.addEventListener("click", async () => {
    const selected = inspectedSweepArm;
    if (!selected || !Number.isInteger(selected.schema) || sweepArmCopyPending) return;
    const intent = beginDraftLoad();
    const result = el("sweep-arm-result");
    const { row, schema } = selected;
    const sender = row.capture.sender_at_start || row.capture.context?.first?.sender;
    sweepArmCopyPending = true;
    copyArm.disabled = true;
    result.textContent = "Checking the recorded recipe…";
    try {
      const checked = await post("/api/preview", { schema, settings: row.profile, package: sender?.build });
      if (selected !== inspectedSweepArm) return;
      result.textContent = "";
      if (el("sweeps").hidden || !checkDraftLoad(intent)) return;
      location.hash = "#tuning";
      showPage();
      loadDraft(checked.settings);
      el("tuning-profile-result").textContent = "Loaded sweep arm " + row.number + ". " + previewMessage(checked);
    } catch (error) {
      if (selected === inspectedSweepArm) {
        result.textContent = latestDraftLoad === intent ? error.message : "";
      }
    } finally {
      sweepArmCopyPending = false;
      copyArm.disabled = false;
    }
  });

  function available(base = sweepBase()) {
    return Object.entries(options.fields).filter(([id, field]) => id !== "route" && editable(field, base));
  }

  function valuesFor(input, field) {
    if (field.type === "boolean") return [...input.querySelectorAll(":checked")].map((box) => box.value === "true");
    if (field.type === "choice") return [...input.querySelectorAll(":checked")].map((box) => box.value);
    const values = new Set();
    for (const token of input.value.split(",")) {
      const interval = /^(-?\d+)(?:\s*-\s*(-?\d+))?$/.exec(token.trim());
      if (!interval) throw new Error(field.label + " needs whole numbers or ranges such as 23-28.");
      const start = Number(interval[1]);
      const end = Number(interval[2] ?? interval[1]);
      if (start < field.min || end > field.max || end < start) {
        throw new Error(field.label + " ranges must increase within " + field.min + " to " + field.max + ".");
      }
      if (end - start >= options.sweep_max_arms) throw new Error("Choose a shorter range.");
      for (let value = start; value <= end; value += 1) {
        values.add(value);
        if (values.size > options.sweep_max_arms) throw new Error("Choose fewer values for this setting.");
      }
    }
    return [...values];
  }

  function draft() {
    const base = sweepBase();
    const plan = { base, capture: { ...captureOptions(), probe_route: "bluetooth" },
      restart_each: el("sweep-switch").value === "restart",
      keep_windows: el("sweep-keep-windows").checked };
    if (el("sweep-design").value === "ordered") {
      let variants;
      try {
        variants = JSON.parse(el("sweep-variants").value);
      } catch {
        throw new Error('Enter a JSON list of recipe changes, such as [{"fe":23}, {}].');
      }
      return { ...plan, variants };
    }
    const matrix = {};
    const choices = new Map(available(base));
    for (const row of axes.children) {
      const key = row.querySelector("select").value;
      const field = choices.get(key);
      if (!field) throw new Error(options.fields[key].label + " is unavailable for this base. Change or remove that setting.");
      if (key in matrix) throw new Error("Choose each sweep setting once.");
      const input = row.querySelector(".axis-values");
      const values = valuesFor(input, field);
      if (!values.length) throw new Error("Select a value for " + field.label + ".");
      matrix[key] = [...new Set(values)];
    }
    return { ...plan, axes: matrix };
  }

  function invalidate() {
    draftGeneration += 1;
    sweepPreview = undefined;
    el("start-sweep").disabled = true;
    planStatus.textContent = "";
  }

  function setAxisChoices(select, key, choices) {
    const items = choices.map(([id, field]) => new Option(field.label, id));
    if (!choices.some(([id]) => id === key)) {
      const unavailable = new Option(options.fields[key].label + " · Unavailable", key);
      unavailable.disabled = true;
      items.unshift(unavailable);
    }
    if (items.length === select.options.length && items.every((item, index) =>
      item.value === select.options[index].value && item.text === select.options[index].text
      && item.disabled === select.options[index].disabled)) return;
    select.replaceChildren(...items);
    select.value = key;
  }

  function syncBase() {
    const base = sweepBase();
    if (editedBase && sameProfile(editedBase, base)) return;
    const prior = editedBase;
    editedBase = { ...base };
    invalidate();
    if (!prior) {
      if (base.mode === "adjustable") addAxis("fe", [23, 24, 25, 28]);
      else addAxis();
      return;
    }
    const choices = available(base);
    for (const select of axes.querySelectorAll("fieldset > select")) {
      setAxisChoices(select, select.value, choices);
    }
    planStatus.textContent = "The saved profile changed. Your entries are still here. Preview again to use the new base.";
  }

  function addAxis(key = undefined, initial = undefined) {
    const choices = available();
    if (!choices.length) return;
    const selected = choices.find(([id]) => id === key)?.[0] || choices[0][0];
    const fieldset = document.createElement("fieldset");
    fieldset.className = "axis";
    const title = document.createElement("legend");
    title.textContent = "Setting " + (++rowNumber);
    const select = document.createElement("select");
    select.setAttribute("aria-label", title.textContent);
    setAxisChoices(select, selected, choices);
    const container = document.createElement("div");
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary";
    remove.textContent = "Remove this setting";
    remove.addEventListener("click", () => {
      fieldset.remove();
      invalidate();
    });
    fieldset.append(title, select, container, remove);
    axes.append(fieldset);
    function inputs(start) {
      const id = select.value;
      const field = options.fields[id];
      const baseline = sweepBase()[id];
      if (field.type === "integer") {
        const label = document.createElement("label");
        const input = document.createElement("input");
        input.id = "axis-" + title.textContent.replace(" ", "-");
        input.className = "axis-values";
        input.value = (start || [baseline]).join(", ");
        label.htmlFor = input.id;
        label.textContent = "Values or ranges (" + field.min + " to " + field.max + ")";
        container.replaceChildren(label, input);
      } else {
        const row = document.createElement("div");
        row.className = "axis-values choices";
        const values = field.choices || { false: "Off", true: "On" };
        for (const [value, name] of Object.entries(values)) {
          const label = document.createElement("label");
          const box = document.createElement("input");
          box.type = "checkbox";
          box.value = value;
          box.checked = (start || [String(baseline)]).includes(value);
          label.append(box, name);
          row.append(label);
        }
        container.replaceChildren(row);
      }
    }
    select.addEventListener("change", () => inputs());
    inputs(initial);
  }

  el("capture-form").addEventListener("change", (event) => {
    if (event.target.name !== "probe_route") invalidate();
  });
  el("sweep-switch").addEventListener("change", invalidate);
  el("sweep-keep-windows").addEventListener("change", invalidate);
  el("sweep-design").addEventListener("change", () => {
    const ordered = el("sweep-design").value === "ordered";
    el("sweep-grid").hidden = ordered;
    el("sweep-ordered").hidden = !ordered;
    invalidate();
  });
  el("sweep-variants").addEventListener("input", invalidate);
  axes.addEventListener("input", invalidate);
  el("add-sweep-axis").addEventListener("click", () => {
    addAxis();
    invalidate();
  });
  el("preview-sweep").addEventListener("click", async () => {
    if (el("preview-sweep").disabled) return;
    syncBase();
    const generation = draftGeneration;
    const revision = snapshot.revision;
    try {
      const requestBody = draft();
      const plan = await post("/api/sweep/preview", requestBody);
      if (generation !== draftGeneration || !stateAvailable) return;
      if (revision !== snapshot.revision) {
        syncBase();
        planStatus.textContent = "The saved profile changed. Preview the sweep again.";
        return;
      }
      sweepPreview = { ...requestBody, saved_revision: revision };
      planStatus.textContent = plan.profiles + " comparisons at "
        + plan.capture.duration_s + " seconds each, plus recorder setup."
        + (plan.restart_each ? " The sender restarts before each arm." : "");
      drawSweepStart();
    } catch (error) {
      if (generation !== draftGeneration) return;
      invalidate();
      planStatus.textContent = error.message;
    }
  });
  async function sweepAction(path, body) {
    if (sweepActionPending) return;
    actionGeneration += 1;
    sweepActionPending = true;
    el("preview-sweep").disabled = true;
    el("start-sweep").disabled = true;
    el("stop-sweep").disabled = true;
    try {
      const state = await post(path, body);
      if (path.endsWith("/start")) invalidate();
      sweepActionPending = false;
      drawSweep(state);
    } catch (error) {
      sweepActionPending = false;
      if (error.code === "request_timeout") markSweepUnavailable(error.message);
      else {
        if (latestSweep && sweepStateAvailable) drawSweep(latestSweep);
        el("sweep-status").textContent = error.message;
      }
    }
  }
  el("sweep-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (el("start-sweep").disabled || !sweepPreview) return;
    if (sweepPreview.saved_revision !== snapshot.revision) {
      invalidate();
      planStatus.textContent = "Preview again using the new saved profile.";
      return;
    }
    await sweepAction("/api/sweep/start", sweepPreview);
  });
  el("stop-sweep").addEventListener("click", async () => {
    const run = latestSweep?.run;
    if (run && !el("stop-sweep").disabled) await sweepAction("/api/sweep/stop", { run });
  });
  el("sweep-earlier").addEventListener("click", () => {
    const page = sweepResultPage();
    if (!page?.earlier_before || sweepPageRequest) return;
    readSweepPage(page.run, page.earlier_before);
  });
  el("sweep-latest").addEventListener("click", () => {
    if (savedSweepId) {
      readSweepPage(savedSweepId);
      return;
    }
    sweepPageRequest?.abort();
    sweepPageRequest = undefined;
    earlierSweep = undefined;
    loadedSweepBefore = undefined;
    sweepPageError = undefined;
    drawSweepPage();
  });
  async function pollSweep() {
    const generation = actionGeneration;
    try {
      if (!document.hidden && !el("sweeps").hidden && !sweepActionPending) {
        const value = await request("/api/sweep");
        if (actionGeneration !== generation) return;
        if (stateAvailable) syncBase();
        drawSweep(value);
        const revision = (value.run || "") + "/" + Number(value.active);
        if ((savedListRevision === undefined || !value.active && revision !== savedListRevision)
            && document.activeElement !== el("saved-sweep")) {
          savedListRevision = revision;
          refreshSavedSweeps();
        }
      }
    } catch {
      if (actionGeneration === generation) markSweepUnavailable("Could not read sweep status");
    } finally {
      setTimeout(pollSweep, 1250);
    }
  }
  pollSweep();
}

async function waitForPanelData(path) {
  for (;;) {
    try {
      return await request(path);
    } catch {
      const connection = el("connection");
      const message = "Waiting for the audio service to respond";
      if (connection.textContent !== message) connection.textContent = message;
    }
    await new Promise((resolve) => setTimeout(resolve, 1250));
  }
}

function markStateUnavailable(sequence) {
  if (sequence < refreshApplied) return;
  refreshApplied = sequence;
  if (!snapshot || !stateAvailable) return;
  stateAvailable = false;
  draw();
  preview();
}

function showPanelSession(needsReload, message) {
  reloadRequired = needsReload;
  el("workspace").inert = needsReload;
  el("reload-panel").hidden = !needsReload;
  const status = el("panel-session");
  status.hidden = false;
  if (status.textContent !== message) status.textContent = message;
}

async function refresh(read = request) {
  const sequence = ++refreshIssued;
  let latest;
  let nextOptions;
  try {
    latest = await read("/api/state");
    if (sequence < refreshApplied) return;
    if (latest.service_id !== options.service_id) nextOptions = await read("/api/options");
  } catch (error) {
    markStateUnavailable(sequence);
    throw error;
  }
  if (sequence < refreshApplied) return;
  if (nextOptions) {
    if (nextOptions.service_id !== latest.service_id) {
      markStateUnavailable(sequence);
      return;
    }
    refreshApplied = sequence;
    const panelShape = (value) => JSON.stringify(Object.entries(value).filter(([key]) =>
      key !== "token" && key !== "service_id"));
    const needsReload = panelShape(nextOptions) !== panelShape(options);
    showPanelSession(needsReload, needsReload
      ? "The installed panel changed. Reload to use the new version. Unsaved edits will be cleared."
      : "Reconnected after the audio service restarted.");
    if (reloadRequired) {
      el("connection").textContent = "Panel reload required";
      if (!snapshot) throw new Error("Reload the tab to read the current settings.");
      stateAvailable = false;
      draw();
      preview();
      return;
    }
    options = nextOptions;
    sweepPreview = undefined;
    el("start-sweep").disabled = true;
  }
  refreshApplied = sequence;
  reloadRequired = false;
  const previous = snapshot;
  const localSave = [...profileSaves.values()].find((save) =>
    save.revision === previous?.revision && save.service === previous?.service_id);
  snapshot = latest;
  stateAvailable = true;
  draw();
  if (!previous || (latest.revision !== previous.revision || latest.service_id !== previous.service_id)
      && draftIsCurrent(previous) && !pending && sameProfile(formRecipe(), previous.settings)) {
    bindDraft(latest);
    const restore = localSave && restoredAfterSave(latest, localSave.service, localSave.revision);
    if (restore?.restored_revision === latest.revision) preview();
    else fill(latest.settings);
  } else {
    preview();
  }
}

async function apply(recipe, {
  baseline = { revision: editingRevision, service_id: editingService },
  result = el("tuning-profile-result"), restart = false,
} = {}) {
  if (!stateAvailable || pending || reloadRequired || snapshot.external_capture || snapshot.sweep_active) return;
  if (baseline.revision !== snapshot.revision || baseline.service_id !== snapshot.service_id) return;
  draftEdits += 1;
  const originalDraft = formRecipe();
  const service = snapshot.service_id;
  pending = true;
  result.textContent = "Saving profile…";
  preview();
  let acknowledged = false;
  try {
    const payload = { settings: recipe, revision: baseline.revision };
    if (restart && options.restart_on_apply) payload.restart = true;
    const saved = await post("/api/profile", payload);
    acknowledged = true;
    const savedMessage = (saved.restart_requested ? "Profile saved. Fresh sender requested."
      : "Profile saved.") + " Check Settings readback for sender confirmation.";
    result.textContent = savedMessage;
    profileSaves.set(result, { service, revision: saved.revision, message: savedMessage });
    await refresh();
    if (snapshot.service_id !== service || reloadRequired) {
      throw new Error("The audio service changed during Apply. Review the saved settings before trying again.");
    }
    if (!stateAvailable) return;
    const stillSaved = snapshot.revision === saved.revision && sameProfile(saved.settings, snapshot.settings);
    const restore = restoredAfterSave(snapshot, service, saved.revision);
    if (restore) {
      if (snapshot.revision === restore.restored_revision && sameProfile(formRecipe(), originalDraft)) {
        bindDraft(snapshot);
      }
      result.textContent = "Previous profile restored. " + restore.reason;
    } else if (stillSaved) {
      bindDraft(snapshot);
      if (sameProfile(formRecipe(), originalDraft)) fill(snapshot.settings);
    }
    if (!restore) {
      const message = stillSaved ? savedMessage : "The saved profile changed after Apply.";
      result.textContent = message;
      profileSaves.set(result, { service, revision: saved.revision, message });
    }
  } catch (error) {
    if (!acknowledged || snapshot.service_id !== service || reloadRequired) result.textContent = error.message;
  } finally {
    pending = false;
    preview();
  }
}

function beginDraftLoad() {
  const intent = { edits: draftEdits, revision: snapshot.revision, service: snapshot.service_id };
  latestDraftLoad = intent;
  return intent;
}

function checkDraftLoad(intent) {
  if (latestDraftLoad !== intent) return false;
  if (reloadRequired || intent.service !== snapshot.service_id || intent.revision !== snapshot.revision
      || intent.edits !== draftEdits) {
    throw new Error("The tuning draft or saved profile changed. Review the editor before loading this recipe again.");
  }
  return true;
}

function loadDraft(recipe) {
  bindDraft(snapshot);
  fill(recipe);
  const mode = el("mode");
  mode.scrollIntoView({ block: "center" });
  mode.focus({ preventScroll: true });
}

function previewMessage(result) {
  const changes = [];
  if (result.added_fields.length) {
    changes.push("Added current defaults for " + result.added_fields.map((id) => options.fields[id]?.label || id).join(", ") + ".");
  }
  if (result.package_changed) changes.push("This recipe was saved with a different sender build.");
  changes.push("Review the draft, then apply it to use it.");
  return changes.join(" ");
}

function setupRecipeLibrary() {
  const select = el("personal-recipe");
  const name = el("personal-name");
  const status = el("personal-status");
  const details = el("personal-details");
  let library;
  let busy = false;
  let actionVersion = 0;
  let refreshing = false;
  let refreshError;
  const selected = () => library?.profiles.find((row) => row.id === select.value);

  function show() {
    const row = selected();
    select.disabled = busy || !library?.profiles.length;
    name.disabled = busy || !library;
    el("personal-save").disabled = busy || !library;
    for (const id of ["personal-load", "personal-export", "personal-remove", "personal-replace"]) {
      el(id).disabled = busy || !row;
    }
    details.hidden = !row;
    if (row) {
      const revision = row.package?.source_revision;
      details.textContent = label(row.settings) + (revision ? " · Saved with " + revision.slice(0, 8) : "");
      details.title = row.package?.executable_sha256 || "";
    }
  }

  function render(value, key = select.value) {
    library = value;
    select.replaceChildren(new Option("Choose a recipe", ""), ...value.profiles.map((row) => new Option(row.name, row.id)));
    select.value = value.profiles.some((row) => row.id === key) ? key : "";
    show();
  }

  function sync(value) {
    const row = selected();
    const updated = row && value.profiles.find((entry) => entry.id === row.id);
    const selectionChanged = row && JSON.stringify(updated) !== JSON.stringify(row);
    render(value, selectionChanged ? "" : select.value);
    if (selectionChanged) {
      status.textContent = updated
        ? "That recipe changed elsewhere. Select it again before replacing or removing it."
        : "That recipe was removed elsewhere. Your draft is still in the editor.";
    }
  }

  async function change(action, payload, message) {
    beginAction();
    try {
      const data = await post("/api/presets/" + action, { ...payload, revision: library.revision });
      render(data, data.saved_id || "");
      name.value = selected()?.name || "";
      status.textContent = message;
    } catch (error) {
      status.textContent = error.message;
      try {
        sync(await request("/api/presets"));
      } catch {
        library = undefined;
        select.value = "";
      }
    } finally {
      busy = false;
      show();
    }
  }

  function beginAction() {
    actionVersion += 1;
    busy = true;
    if (status.textContent === refreshError) status.textContent = "";
    refreshError = undefined;
    show();
  }

  select.addEventListener("change", () => {
    name.value = selected()?.name || "";
    status.textContent = "";
    show();
  });
  el("personal-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (busy || !library) return;
    const replace = event.submitter?.id === "personal-replace";
    const payload = { name: name.value, settings: formRecipe() };
    if (replace) payload.id = select.value;
    change("save", payload, replace ? "Saved recipe updated." : "Draft saved in My recipes.");
  });
  el("personal-load").addEventListener("click", async () => {
    const row = selected();
    if (!row || busy) return;
    const intent = beginDraftLoad();
    beginAction();
    try {
      const result = await post("/api/preview", row);
      if (!checkDraftLoad(intent)) return;
      loadDraft(result.settings);
      el("tuning-profile-result").textContent = previewMessage(result);
    } catch (error) {
      if (latestDraftLoad === intent) status.textContent = error.message;
    } finally {
      busy = false;
      show();
    }
  });
  el("personal-export").addEventListener("click", () => {
    const row = selected();
    if (!row) return;
    const { name, schema, settings, target, package: provenance, base, overrides } = row;
    saveJson("edge-audio-recipe.json", { name, schema, settings, target, package: provenance, base, overrides });
  });
  el("personal-remove").addEventListener("click", () => {
    const row = selected();
    if (row && !busy && window.confirm("Remove “" + row.name + "” from My recipes?")) {
      change("remove", { id: row.id }, "Recipe removed from My recipes.");
    }
  });
  const visible = () => !document.hidden && !el("tuning").hidden && !reloadRequired;
  async function refreshRecipes() {
    if (busy || refreshing || !visible()) return;
    const started = actionVersion;
    const service = options.service_id;
    const current = () => !busy && actionVersion === started && options.service_id === service && visible();
    refreshing = true;
    try {
      const latest = await request("/api/presets");
      if (!current()) return;
      if (status.textContent === refreshError) status.textContent = "";
      refreshError = undefined;
      if (latest.revision === library?.revision) return;
      if (!library && !latest.profiles.length) status.textContent = "Save a tuning draft to start your collection.";
      sync(latest);
    } catch (error) {
      if (current() && status.textContent !== error.message) {
        refreshError = error.message;
        status.textContent = refreshError;
      }
    } finally {
      refreshing = false;
    }
  }
  window.addEventListener("hashchange", refreshRecipes);
  document.addEventListener("visibilitychange", refreshRecipes);
  setInterval(refreshRecipes, 4000);
  refreshRecipes();
}

async function setupHistoricalProfiles() {
  const select = el("historical-profile");
  const button = el("historical-draft");
  const note = el("historical-note");
  const result = el("historical-result");
  const guidance = {
    reference: "Copy the release reference recipe. The measurements belong to the archived executable.",
    compact: "Copy compatible values into the current compact sender. This draft uses its own timing implementation and current radio policy.",
    features: "Copy the playback route into the current optional sender. Features start off.",
  };
  try {
    const data = await request("/api/catalog");
    const entries = new Map(data.profiles.map((row) => [row.id, row]));
    const routes = options.fields.route.choices;
    for (const row of entries.values()) {
      const route = row.draft_kind === "features" ? " · " + routes[row.draft_preview.route] : "";
      select.add(new Option(row.label + route, row.id));
    }
    function show() {
      const row = entries.get(select.value);
      const spec = row.spec;
      const draft = row.draft_preview;
      list(el("historical-details"), {
        "Recorded FE": row.saved_fe,
        "Archived callback request": spec.frames + " frames",
        "Archived report": Number.isInteger(spec.report) ? "0x" + spec.report.toString(16) : "Unavailable",
        "Historical executable SHA-256": spec.sha256,
        ...(spec.fallback_sha256 ? { "Historical fallback SHA-256": spec.fallback_sha256 } : {}),
        ...(draft ? {
          "Draft playback mode": options.modes[draft.mode],
          "Draft route": routes[draft.route],
          "Draft report": "0x" + draft.report.toString(16),
        } : {}),
      });
      note.textContent = guidance[row.draft_kind] || "This sender is available as a research reference.";
      button.disabled = !draft;
    }
    select.disabled = false;
    select.addEventListener("change", show);
    button.addEventListener("click", async () => {
      const intent = beginDraftLoad();
      button.disabled = true;
      select.disabled = true;
      result.textContent = "";
      try {
        const value = await post("/api/catalog/draft", { id: select.value });
        if (!checkDraftLoad(intent)) return;
        loadDraft(value.settings);
        el("tuning-profile-result").textContent = "Recipe loaded into the editor. Apply changes to use it.";
      } catch (error) {
        if (latestDraftLoad === intent) result.textContent = error.message;
      } finally {
        select.disabled = false;
        show();
      }
    });
    show();
  } catch (error) {
    note.textContent = error.message;
  }
}

async function senderAction(path, payload, message) {
  if (!stateAvailable || senderActionPending) return;
  senderActionPending = true;
  el("reprime").disabled = true;
  el("restart-sender").disabled = true;
  const result = el("sender-action-result");
  result.textContent = "Sending request…";
  try {
    await post(path, payload);
    result.textContent = message;
  } catch (error) {
    result.textContent = error.message;
  } finally {
    senderActionPending = false;
    await refresh().catch(() => {});
  }
}

async function init() {
  options = await waitForPanelData("/api/options");
  if (options.panel_revision !== loadedPanelRevision) {
    showPanelSession(true, "The panel changed while this tab was loading. Reload to continue.");
    el("connection").textContent = "Panel reload required";
    return;
  }
  setupCapture();
  setupPacketTrace();
  const mode = el("mode");
  for (const [id, name] of Object.entries(options.modes)) {
    mode.add(new Option(name, id));
  }
  const fieldsets = new Map();
  for (const [id, spec] of Object.entries(options.fields)) {
    const group = document.createElement("div");
    group.className = "setting";
    const label = document.createElement("label");
    label.htmlFor = id;
    label.textContent = spec.label;
    const input = document.createElement(spec.type === "choice" ? "select" : "input");
    Object.assign(input, { id, name: id });
    if (spec.type === "choice") {
      for (const [value, name] of Object.entries(spec.choices)) input.add(new Option(name, value));
    } else if (spec.type === "boolean") {
      input.type = "checkbox";
      group.classList.add("toggle");
    } else {
      Object.assign(input, { type: "number", min: spec.min, max: spec.max, step: 1, required: true });
    }
    group.append(label, input);
    if (spec.description) {
      const description = document.createElement("p");
      description.id = id + "-hint";
      description.textContent = spec.description;
      input.setAttribute("aria-describedby", description.id);
      group.append(description);
    }
    groups.set(id, group);
    if (spec.group) {
      if (!fieldsets.has(spec.group)) {
        const section = document.createElement("fieldset");
        const title = document.createElement("legend");
        title.textContent = spec.group;
        section.append(title);
        el("fields").append(section);
        fieldsets.set(spec.group, section);
      }
      fieldsets.get(spec.group).append(group);
    } else {
      el("fields").append(group);
    }
  }
  for (const section of fieldsets.values()) section.classList.add("advanced-fields");
  el("spectrum").replaceChildren(...Array.from({ length: 28 }, () => {
    const bar = document.createElement("meter");
    bar.max = 100;
    return bar;
  }));
  list(el("fixed"), options.fixed);
  do {
    await refresh(waitForPanelData);
  } while (!snapshot);
  setupRecipeLibrary();
  setupHistoricalProfiles();
  setupSweeps();
  el("export-sweep").addEventListener("click", async () => {
    const target = sweepResultPage()?.run;
    if (!target) return;
    try {
      const query = new URLSearchParams({ run: target });
      const { run, receipt } = await request("/api/sweep/receipt?" + query, { timeoutMs: 30000 });
      if (run !== target) throw new Error("The service returned a different sweep.");
      saveJson("edge-sweep-" + run + ".json", receipt);
    } catch (error) {
      if (sweepResultPage()?.run === target) {
        sweepPageError = error.message;
        drawSweepPage();
      }
    }
  });
  el("classic-scan-toggle").addEventListener("change", async (event) => {
    if (!stateAvailable) return;
    const control = event.target;
    const result = el("classic-scan-error");
    const enabled = control.checked;
    scanPending = true;
    control.disabled = true;
    result.hidden = true;
    try {
      await post("/api/radio/classic-scan", { enabled });
    } catch (error) {
      result.textContent = error.message;
      result.hidden = false;
    } finally {
      scanPending = false;
      await refresh().catch(() => {});
    }
  });
  el("controller").addEventListener("change", async (event) => {
    if (!stateAvailable) return;
    const control = event.target;
    const result = el("controller-result");
    controllerPending = true;
    control.disabled = true;
    try {
      const state = await post("/api/controller", { controller: control.value || null });
      result.textContent = state.preferred ? "Controller preference saved." : "Automatic selection enabled.";
    } catch (error) {
      result.textContent = error.message;
    } finally {
      controllerPending = false;
      result.hidden = false;
      await refresh().catch(() => {});
    }
  });
  mode.disabled = false;
  el("restart-on-apply-row").hidden = !options.restart_on_apply;
  mode.addEventListener("change", () => fill(mode.value === "final" ? options.default : formRecipe()));
  for (const field of ["route", "bass", "pacing", "feedback"]) {
    el(field).addEventListener("change", () => fill(formRecipe()));
  }
  form.addEventListener("input", (event) => {
    if (event.target !== el("restart-on-apply")) draftEdits += 1;
    preview();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    apply(formRecipe(), { restart: el("restart-on-apply").checked });
  });
  document.querySelectorAll(".restore").forEach((button) => {
    button.addEventListener("click", () => apply(options.default, { baseline: snapshot, result: el(button.dataset.result) }));
  });
  el("export").disabled = false;
  el("reprime").addEventListener("click", () => {
    senderAction("/api/reprime", {}, "Re-prime requested. Check the completion count above.");
  });
  el("restart-sender").addEventListener("click", () => {
    const { revision, playback } = snapshot;
    senderAction("/api/restart", { revision, generation: playback.sender_generation },
      "Restart requested. Playback shows when the output returns.");
  });
  el("reload-profile").addEventListener("click", () => {
    bindDraft(snapshot);
    fill(snapshot.settings);
  });
  el("keep-draft").addEventListener("click", () => {
    draftEdits += 1;
    bindDraft(snapshot);
    preview();
  });
  el("export").addEventListener("click", () => {
    saveJson("edge-audio-profile.json", { schema: snapshot.schema, settings: snapshot.settings });
  });
  el("import").disabled = false;
  el("import").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    const intent = beginDraftLoad();
    const result = el("profile-import-result");
    result.textContent = "";
    try {
      if (file.size > 4096) throw new Error("This profile file is too large.");
      const profileText = await file.text();
      if (!checkDraftLoad(intent)) return;
      const imported = await post("/api/preview", JSON.parse(profileText));
      if (!checkDraftLoad(intent)) return;
      loadDraft(imported.settings);
      el("tuning-profile-result").textContent = previewMessage(imported);
    } catch (error) {
      if (latestDraftLoad === intent) result.textContent = error.message;
    }
  });
  async function poll() {
    try {
      if (!document.hidden) await refresh().catch(() => {});
    } finally {
      setTimeout(poll, 1250);
    }
  }
  setTimeout(poll, 1250);
}

window.addEventListener("hashchange", () => showPage({ focus: true }));
el("reload-panel").addEventListener("click", () => location.reload());
showPage();
init().catch((error) => {
  if (!reloadRequired) el("connection").textContent = "Could not load settings";
  const result = el("panel-session");
  result.textContent = error.message;
  result.hidden = false;
});
