"use strict";

const el = (id) => document.getElementById(id);
const form = el("profile");
const ready = el("apply");
let options;
let snapshot;
let editingRevision;
let pending = false;
const groups = new Map();
const timeFormat = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });

function list(element, entries) {
  const rows = Object.entries(entries).flatMap(([label, value]) => {
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    return [term, description];
  });
  element.replaceChildren(...rows);
}

function showPage() {
  const id = ["playback", "tuning", "diagnostics"].find((page) => location.hash === "#" + page) || "playback";
  document.querySelectorAll("main section").forEach((page) => { page.hidden = page.id !== id; });
  document.querySelectorAll("nav a").forEach((link) => {
    if (link.hash === "#" + id) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

function label(recipe) {
  return recipe ? options.modes[recipe.mode] + " · FE " + recipe.fe : "No sender active";
}

function editable(field, recipe) {
  return field.modes.includes(recipe.mode) && (!field.route || field.route === recipe.route)
    && (!field.requires || recipe[field.requires]);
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

function preview() {
  const recipe = formRecipe();
  const delta = Object.keys(recipe).filter((id) => recipe[id] !== snapshot.settings[id]);
  const valid = Object.keys(options.fields).every((id) => el(id).validity.valid);
  ready.disabled = !delta.length || !valid || pending;
  const outdated = editingRevision !== snapshot.revision;
  ready.disabled ||= outdated;
  el("reload-profile").hidden = !outdated;
  const names = delta.map((id) => options.fields[id]?.label || "Mode").join(", ");
  const restart = delta.some((id) => options.fields[id]?.apply !== "live");
  el("changes").textContent = delta.length
    ? names + (restart ? " will change. Active Edge audio restarts." : " will change during playback.")
    : "The editor matches your saved profile.";
  if (outdated) el("changes").textContent = "A newer profile was saved. Reload it to continue editing.";
  el("profile-report").textContent = recipe.route === "speaker" || recipe.bass || recipe.mic
    ? "Uses the extended Bluetooth report (0x36)."
    : "Uses the compact Bluetooth report (0x34).";
}

function fill(recipe) {
  el("mode").value = recipe.mode;
  for (const [id, field] of Object.entries(options.fields)) {
    const input = el(id);
    const value = field.modes.includes(recipe.mode) && (!field.route || field.route === recipe.route)
      ? recipe[id] : field.default;
    if (field.type === "boolean") input.checked = value;
    else input.value = String(value);
    const visible = editable(field, recipe);
    input.disabled = !visible;
    groups.get(id).hidden = !visible;
  }
  preview();
}

function drawMeters(meter) {
  const spectrum = el("spectrum");
  spectrum.hidden = !meter;
  el("meter-note").hidden = !!meter;
  if (!meter) {
    list(el("levels"), {});
    return;
  }
  [...spectrum.children].forEach((bar, index) => { bar.value = meter.bands[index]; });
  list(el("levels"), { Audio: meter.audio + "%", "Outgoing bass vibration": meter.haptic + "%",
    "Decoded mic signal": meter.mic + "%" });
}

function drawEvents(entries) {
  el("events").replaceChildren(...entries.map((event) => {
    const item = document.createElement("li");
    item.textContent = timeFormat.format(event.timestamp_ms) + " · " + event.status;
    return item;
  }));
}

function draw() {
  const { playback, settings } = snapshot;
  el("connection").textContent = playback.status;
  el("system-output").textContent = playback.output || "Unavailable";
  el("saved").textContent = label(settings);
  el("running").textContent = label(playback.running);
  list(el("saved-values"), Object.fromEntries(Object.entries(options.fields).map(([id, field]) => [
    field.label, field.type === "boolean" ? (settings[id] ? "On" : "Off") : field.choices?.[settings[id]] ?? settings[id],
  ])));
  const packet = playback.confirmed;
  const audioActive = Number.isInteger(packet.block_observed) && packet.block_observed > 0 && packet.sent > 0;
  el("verified").textContent = audioActive
    ? "FE " + packet.fe + " · " + packet.block_observed + " frames"
    : "Waiting for playback data";
  list(el("telemetry"), audioActive ? {
    "FE byte": packet.fe,
    "Observed callback": packet.block_observed + " frames",
    "Requested callback": packet.block_requested + " frames",
    "Successful writes": packet.sent,
    "Failed writes": packet.failed,
    "Maximum write gap": packet.max_gap_us + " µs",
    "Maximum write time": packet.max_write_us + " µs",
    "Queue full": packet.queue_full,
    "Unexpected callback sizes": packet.non512_callbacks,
    "Frame carryovers": packet.staging_carry_events,
    "Audio report": Number.isInteger(packet.headset_report_id) ? "0x" + packet.headset_report_id.toString(16) : "Unavailable",
    ...(packet.feature_route ? { "Observed route": packet.feature_route,
      "Observed bass": packet.feature_bass ? "On" : "Off",
      "Observed LEDs": packet.feature_leds ? "On" : "Off",
      "Observed microphone": packet.feature_mic ? "On" : "Off",
      "Observed spectrum": packet.feature_analyser ? "On" : "Off",
      "Bass level / cutoff / gain": [packet.feature_bass_level, packet.feature_bass_cutoff_hz,
        packet.feature_bass_gain_tenths].join(" / "),
    } : {}),
    "Last data": Math.round(playback.age_ms) + " ms ago",
  } : { Status: "Waiting for fresh sender data" });
  drawMeters(playback.meter);
  drawEvents(playback.events);
}

async function request(path, init) {
  const response = await fetch(path, init);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || response.statusText);
  return result;
}

async function refresh() {
  const latest = await request("/api/state");
  const previous = snapshot;
  snapshot = latest;
  draw();
  if (!previous || editingRevision === previous.revision && !pending
      && sameProfile(formRecipe(), previous.settings)) {
    editingRevision = latest.revision;
    fill(latest.settings);
  } else {
    preview();
  }
}

async function apply(recipe, revision = editingRevision) {
  if (pending) return;
  pending = true;
  preview();
  try {
    const saved = await request("/api/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Edge-Control": options.token },
      body: JSON.stringify({ settings: recipe, revision }),
    });
    await refresh();
    editingRevision = saved.revision;
    fill(saved.settings);
    el("notice").textContent = "Profile saved. Check Current setup for sender confirmation.";
  } catch (error) {
    el("notice").textContent = error.message;
  } finally {
    pending = false;
    preview();
  }
}

async function init() {
  options = await request("/api/options");
  const mode = el("mode");
  for (const [id, name] of Object.entries(options.modes)) {
    mode.add(new Option(name, id));
  }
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
    el("fields").append(group);
  }
  el("spectrum").replaceChildren(...Array.from({ length: 28 }, () => {
    const bar = document.createElement("meter");
    bar.max = 100;
    return bar;
  }));
  list(el("fixed"), options.fixed);
  await refresh();
  mode.disabled = false;
  mode.addEventListener("change", () => fill(mode.value === "final" ? options.default : formRecipe()));
  el("route").addEventListener("change", () => fill(formRecipe()));
  el("bass").addEventListener("change", () => fill(formRecipe()));
  form.addEventListener("input", preview);
  form.addEventListener("submit", (event) => { event.preventDefault(); apply(formRecipe()); });
  document.querySelectorAll(".restore").forEach((button) => {
    button.disabled = false;
    button.addEventListener("click", () => apply(options.default, snapshot.revision));
  });
  el("export").disabled = false;
  el("reload-profile").addEventListener("click", () => {
    editingRevision = snapshot.revision;
    fill(snapshot.settings);
  });
  el("export").addEventListener("click", () => {
    const object = { schema: snapshot.schema, settings: snapshot.settings };
    const url = URL.createObjectURL(new Blob([JSON.stringify(object, null, 2) + "\n"], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "edge-audio-profile.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  el("import").disabled = false;
  el("import").addEventListener("change", async (event) => {
    try {
      const file = event.target.files[0];
      if (!file) return;
      if (file.size > 4096) throw new Error("This profile file is too large.");
      const imported = await request("/api/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Edge-Control": options.token },
        body: await file.text(),
      });
      editingRevision = snapshot.revision;
      fill(imported.settings);
      el("notice").textContent = "Profile loaded for review. Apply changes to save it.";
    } catch (error) {
      el("notice").textContent = error.message;
    } finally {
      event.target.value = "";
    }
  });
  async function poll() {
    try {
      if (!document.hidden) await refresh();
    } catch {
      el("connection").textContent = "Audio service unavailable";
    } finally {
      setTimeout(poll, 1250);
    }
  }
  setTimeout(poll, 1250);
}

window.addEventListener("hashchange", showPage);
showPage();
init().catch((error) => { el("connection").textContent = "Could not load settings"; el("notice").textContent = error.message; });
