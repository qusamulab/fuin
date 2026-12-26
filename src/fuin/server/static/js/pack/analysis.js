import { initPreset } from "./preset.js";
import { sizeBreakdown } from "../insights.js";
import { renderChecks } from "../checks.js";
import { getKey, request, saveBlob } from "../api.js";
import { countLabel, escHtml, fmtSize, renderPermsHtml } from "../ui.js";

let selectedFile = null;
let pending;

export function getSelectedFile() {
  return selectedFile;
}

export function initAnalysis() {
  const dz = document.getElementById("dropzone");
  const fi = document.getElementById("file-input");

  dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("hover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("hover"));
  dz.addEventListener("drop", e => {
    e.preventDefault();
    dz.classList.remove("hover");
    const f = e.dataTransfer.files[0];
    if (f) setFile(f);
  });
  fi.addEventListener("change", () => {
    if (fi.files[0]) setFile(fi.files[0]);
    fi.value = "";
  });
  const content = document.getElementById("analyze-content");
  content.addEventListener("click", event => {
    const button = event.target.closest("[data-toggle-category]");
    if (button) toggleCategory(button.dataset.toggleCategory);
  });
  content.addEventListener("input", event => {
    if (event.target.matches("[data-filter-files]")) filterFiles(event.target);
  });
  content.addEventListener("change", event => {
    if (event.target.matches("input[data-filename]")) updateSelectionSummary();
  });
}

// ── Drop zone ──────────────────────────────────────────────────────────────

function setFile(f) {
  const dz = document.getElementById("dropzone");
  if (document.getElementById("file-input").disabled) return;
  const error = document.getElementById("upload-error");
  error.textContent = "";
  const bundle = f.name.toLowerCase().endsWith(".aab");
  if (!bundle && !f.name.endsWith(".apk")) { error.textContent = "Please choose an .apk or .aab file."; return; }
  document.querySelector(".pack-options").hidden = bundle;
  document.getElementById("pack-btn").hidden = bundle;
  if (selectedFile) document.getElementById("app-class").value = "";
  selectedFile = f;
  dz.classList.add("has-file");
  dz.querySelector("p").innerHTML =
    `<strong>${escHtml(f.name)}</strong>${fmtSize(f.size)} · <span>Change file</span>`;
  document.getElementById("progress-section").style.display = "none";
  document.getElementById("result-section").style.display = "none";
  analyzeFile(f);
}

export function retryAnalysis() {
  if (selectedFile && !document.getElementById("file-input").disabled) analyzeFile(selectedFile);
}

// ── Analyze ───────────────────────────────────────────────────────────────
async function analyzeFile(file) {
  pending?.abort();
  pending = new AbortController();
  const { signal } = pending;
  const key = getKey();
  document.getElementById("analyze-section").style.display = "block";
  document.getElementById("analyze-content").innerHTML = '<div class="analyze-loading">Analyzing file…</div>';
  document.getElementById("pack-btn").disabled = true;
  if (!key) {
    document.getElementById("analyze-content").textContent = "Save an API key to analyze this file.";
    document.getElementById("api-key").focus();
    return;
  }

  const fd = new FormData();
  fd.append("file", file);
  fd.append("check_release", "true");

  try {
    const data = await request("/analyze", { method: "POST", body: fd, signal });
    if (signal.aborted) return;
    renderAnalysis(data);
    document.getElementById("pack-btn").disabled = Boolean(data.bundle);
  } catch (err) {
    if (signal.aborted) return;
    document.getElementById("analyze-content").innerHTML =
      `<div style="color:var(--red);font-size:13px">Analysis failed: ${escHtml(err.message)}</div>`;
  }
}

function renderAnalysis(data) {
  const content = document.getElementById("analyze-content");
  content.innerHTML = [
    data.release ? renderChecks(data.release) : "",
    data.bundle ? renderBundle(data.bundle) : "",
    renderInventory(data),
  ].join("");
  content.querySelector("[data-bom]").addEventListener("click", () => {
    saveBlob(new Blob([JSON.stringify(data.sbom, null, 2)], { type: "application/json" }), "fuin.cdx.json");
  });
  if (data.bundle) return;

  content.insertAdjacentHTML("beforeend", [
    '<section class="preset"></section><h3>Encryption targets</h3>',
    // DEX files are always encrypted, so they are listed for information only.
    renderFileCategory("dex", "DEX Files", data.dex.files, false),
    renderFileCategory("native", "Native Libraries (.so)", data.native_libs.files, true),
    renderFileCategory("assets", "User Assets", data.assets.files, true),
    renderProtectionOptions(),
    `<div class="analyze-summary">
      <span id="selection-summary"></span>
      <span style="color:var(--muted)">APK: ${fmtSize(data.summary.apk_size)}</span>
    </div>`,
  ].join(""));
  initPreset(content.querySelector(".preset"), data.release?.package_name, updateSelectionSummary);
  updateSelectionSummary();
}

function renderBundle(info) {
  return `<h3>Android App Bundle</h3>
      <p>v${escHtml(info.version_name || "—")} · #${escHtml(info.version_code ?? "—")} · ${info.dex_count} DEX</p>
      <p class="hint">Modules · ${escHtml(info.modules.join(", "))}</p>
      <p class="hint">Base API ${info.min_sdk ?? "—"} → ${info.target_sdk ?? "—"} · Analysis only</p>
      ${renderPermsHtml(info.permissions)}`;
}

function renderInventory({ bundle, release, sizes, sbom }) {
  return `<details class="inventory" ${bundle ? "open" : ""}>
    <summary>Size breakdown &amp; SBOM</summary>
    ${sizeBreakdown(sizes, release?.baseline ? "vs " + release.baseline : "")}
    <button class="btn-sm" data-bom>Download SBOM</button>
    <p class="hint">${countLabel(sbom.components.length, "component")} identified from archive metadata. Some dependencies may be missing.</p>
    </details>`;
}

function renderProtectionOptions() {
  const option = (id, label, attributes = "") => `<label class="option-check">
          <input type="checkbox" id="opt-${id}" ${attributes} />
          <span>${label}</span>
        </label>`;
  return `<div class="protection-options">
      <h4>Runtime Protection</h4>
      <div class="option-checks">
        ${option("root-detection", "Root detection")}
        ${option("emulator-detection", "Emulator detection")}
        ${option("encrypt-strings", "String obfuscation")}
        ${option("anti-tamper", "Anti-tamper (cert check)", "checked disabled")}
      </div>
    </div>`;
}

function renderFileCategory(id, title, files, selectable) {
  if (!files.length) return "";
  const size = files.reduce((total, f) => total + f.size, 0);
  const toggle = selectable
    ? `<button class="select-all-btn" data-toggle-category="${id}">toggle all</button>` : "";
  const filter = files.length > 8
    ? `<div class="file-filter"><input type="search" data-filter-files placeholder="Filter by path" aria-label="Filter ${escHtml(title)}"><span class="hint file-matches" role="status"></span></div>`
    : "";
  const rows = files.map((f, index) => `<div class="file-item">
        <input type="checkbox" id="file-${id}-${index}" data-category="${id}" data-filename="${escHtml(f.name)}" checked ${selectable ? "" : "disabled"} />
        <label for="file-${id}-${index}">${escHtml(f.name)}</label>
        <span class="file-size">${fmtSize(f.size)}</span>
      </div>`).join("");
  return `<div class="file-category">
    <div class="file-category-header">
      <h4>${escHtml(title)}</h4>
      <span class="badge">${countLabel(files.length, "file")} · ${fmtSize(size)}</span>${toggle}
    </div>
    ${filter}
    <div class="file-list">${rows}</div>
  </div>`;
}

function filterFiles(filter) {
  const category = filter.closest(".file-category");
  const term = filter.value.toLowerCase();
  let matches = 0;
  for (const row of category.querySelectorAll(".file-item")) {
    row.hidden = !row.querySelector("input").dataset.filename.toLowerCase().includes(term);
    if (!row.hidden) matches++;
  }
  category.querySelector(".file-matches").textContent = term ? countLabel(matches, "result") : "";
  const button = category.querySelector("[data-toggle-category]");
  if (button) {
    button.disabled = !matches;
    button.textContent = term ? "toggle visible" : "toggle all";
  }
}

function toggleCategory(category) {
  const boxes = document.querySelectorAll(`.file-item:not([hidden]) input[data-category="${category}"]`);
  const allChecked = Array.from(boxes).every(b => b.checked);
  boxes.forEach(b => { b.checked = !allChecked; });
  updateSelectionSummary();
}

function updateSelectionSummary() {
  const allBoxes = document.querySelectorAll('#analyze-content input[type=checkbox][data-filename]');
  const checked = Array.from(allBoxes).filter(b => b.checked);
  const el = document.getElementById("selection-summary");
  if (el) {
    el.innerHTML = `<span class="selected-count">${checked.length}</span> / ${allBoxes.length} files selected for encryption`;
  }
}
