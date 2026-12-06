"use strict";

const el = (id) => document.getElementById(id);
const form = el("profile");
const ready = el("apply");
let options;
let snapshot;
let editingRevision;
let pending = false;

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

function formRecipe() {
  return { mode: el("mode").value, ...Object.fromEntries(Object.keys(options.fields).map((id) => [
    id, el(id).valueAsNumber,
  ])) };
}

function preview() {
  const recipe = formRecipe();
  const delta = Object.keys(recipe).filter((id) => recipe[id] !== snapshot.settings[id]);
  const valid = el("mode").value === "final" || Object.keys(options.fields).every((id) => el(id).validity.valid);
  ready.disabled = !delta.length || !valid || pending;
  el("changes").textContent = delta.length
    ? delta.map((id) => options.fields[id]?.label || "Mode").join(", ") + " will change. Active Edge audio restarts."
    : "The editor matches your saved profile.";
}

function fill(recipe) {
  el("mode").value = recipe.mode;
  for (const id of Object.keys(options.fields)) {
    el(id).value = String(recipe[id]);
    el(id).disabled = recipe.mode === "final";
  }
  preview();
}

function draw() {
  const { playback, settings } = snapshot;
  el("connection").textContent = playback.status;
  el("system-output").textContent = playback.output || "Unavailable";
  el("saved").textContent = label(settings);
  el("running").textContent = label(playback.running);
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
    "Last data": Math.round(playback.age_ms) + " ms ago",
  } : { Status: "Waiting for fresh sender data" });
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
      && Object.entries(formRecipe()).every(([key, value]) => value === previous.settings[key])) {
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
    const label = document.createElement("label");
    label.htmlFor = id;
    label.textContent = spec.label;
    const input = document.createElement("input");
    Object.assign(input, { id, name: id, type: "number", min: spec.min, max: spec.max, step: 1, required: true });
    el("fields").append(label, input);
  }
  list(el("fixed"), options.fixed);
  await refresh();
  mode.disabled = false;
  mode.addEventListener("change", () => fill(mode.value === "final" ? options.default : formRecipe()));
  form.addEventListener("input", preview);
  form.addEventListener("submit", (event) => { event.preventDefault(); apply(formRecipe()); });
  document.querySelectorAll(".restore").forEach((button) => {
    button.disabled = false;
    button.addEventListener("click", () => apply(options.default, snapshot.revision));
  });
  el("export").disabled = false;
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
      const recipe = JSON.parse(await file.text());
      if (recipe.schema !== snapshot.schema || !options.modes[recipe.settings?.mode] ||
          !Object.entries(options.fields).every(([key, field]) =>
            Number.isInteger(recipe.settings[key]) && recipe.settings[key] >= field.min && recipe.settings[key] <= field.max)) {
        throw new Error("This file is not a supported Edge audio profile.");
      }
      editingRevision = snapshot.revision;
      fill(recipe.settings);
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
