import { request, sendJson } from "../api.js";

const categories = ["native", "assets"];
const flags = ["root_detection", "emulator_detection", "encrypt_strings"];
const boxes = group => [...document.querySelectorAll(`input[data-category="${group}"]`)];
const option = flag => document.getElementById("opt-" + flag.replaceAll("_", "-"));

export function packOptions() {
  const settings = { app_class: document.getElementById("app-class").value.trim(), exclude_files: [] };
  for (const group of categories) {
    const files = boxes(group);
    const enabled = !files.length || files.some(box => box.checked);
    settings["encrypt_" + group] = enabled;
    if (enabled) settings.exclude_files.push(...files.filter(b => !b.checked).map(b => b.dataset.filename));
  }
  for (const flag of flags) settings[flag] = option(flag).checked;
  return settings;
}

function apply(settings) {
  document.getElementById("app-class").value = settings.app_class;
  const excluded = new Set(settings.exclude_files);
  for (const group of categories) {
    for (const box of boxes(group)) {
      box.checked = settings["encrypt_" + group] && !excluded.has(box.dataset.filename);
    }
  }
  for (const flag of flags) option(flag).checked = settings[flag];
}

export async function initPreset(section, pkg, update) {
  if (!pkg || pkg === "unknown") return;
  const url = "/presets/" + encodeURIComponent(pkg);
  section.innerHTML = `<div class="panel-title"><h4>Package preset</h4>
     <span role="status" class="hint">Checking…</span></div>
    <div class="tool-row"><button class="btn-sm" data-preset="apply" disabled>Apply</button>
      <button class="btn-sm" data-preset="save" disabled>Save current</button>
      <button class="btn-sm" data-preset="delete" disabled>Remove</button></div>
    <p class="hint">Saves file selections, options and application class. Webhooks stay private.</p>`;
  const status = section.querySelector("[role=status]");
  let preset;
  function refresh() {
    section.querySelectorAll("button").forEach(b => { b.disabled = b.dataset.preset !== "save" && !preset; });
  }
  try {
    preset = await request(url);
    status.textContent = preset ? "Available" : "None saved";
    refresh();
  } catch (err) { status.textContent = err.message; return; }
  section.addEventListener("click", async event => {
    const action = event.target.dataset.preset;
    if (!action) return;
    section.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      if (action === "apply") {
        apply(preset);
        update();
        status.textContent = "Applied";
      } else if (action === "save") {
        preset = await sendJson(url, "PUT", packOptions());
        status.textContent = "Saved";
      } else {
        await request(url, { method: "DELETE" });
        preset = null;
        status.textContent = "Removed";
      }
    } catch (err) { status.textContent = err.message; }
    finally { refresh(); }
  });
}
