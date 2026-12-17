import { apiFetch, downloadFile, getKey } from "./api.js";
import { renderAppCard } from "./app-card.js";

const PAGE_SIZE = 10;
const list = document.getElementById("apps-list");
const search = document.getElementById("apps-search");
const count = document.getElementById("apps-count");
const pages = document.getElementById("apps-pages");
const prev = document.getElementById("apps-prev");
const next = document.getElementById("apps-next");

let offset = 0;
let pending;
let searchTimer;

export function initApps() {
  document.getElementById("refresh-apps-btn").addEventListener("click", () => loadApps(offset));
  prev.addEventListener("click", () => loadApps(offset - PAGE_SIZE));
  next.addEventListener("click", () => loadApps(offset + PAGE_SIZE));
  search.addEventListener("input", () => {
    pending?.abort();
    clearTimeout(searchTimer);
    offset = 0;
    prev.disabled = next.disabled = true;
    searchTimer = setTimeout(loadApps, 250);
  });
  list.addEventListener("click", handleAction);
  loadApps();
}

function showMessage(message) {
  list.removeAttribute("aria-busy");
  count.textContent = "";
  pages.hidden = true;
  const state = document.createElement("div");
  state.className = "empty-state";
  state.setAttribute("role", "status");
  state.textContent = message;
  list.replaceChildren(state);
}

export async function loadApps(start = 0) {
  clearTimeout(searchTimer);
  pending?.abort();
  if (!getKey()) {
    showMessage("Save your API key to view packed apps.");
    return;
  }

  pending = new AbortController();
  const { signal } = pending;
  const q = search.value.trim();
  const params = new URLSearchParams({ q, limit: PAGE_SIZE, offset: start });
  prev.disabled = next.disabled = true;
  list.setAttribute("aria-busy", "true");
  count.textContent = "Loading…";
  try {
    const res = await apiFetch(`/apps?${params}`, { signal });
    if (res.status === 401) throw new Error("Invalid API key. Check the key and save it again.");
    if (!res.ok) throw new Error(`Unable to load apps (HTTP ${res.status}).`);
    const apps = await res.json();
    if (signal.aborted) return;
    const total = Number(res.headers.get("X-Total-Count"));
    // A deletion can remove the last entry on the current page.
    if (!apps.length && start > 0 && start >= total) {
      return loadApps(Math.max(0, Math.ceil(total / PAGE_SIZE) - 1) * PAGE_SIZE);
    }
    offset = start;
    if (!apps.length) {
      showMessage(q ? "No matching apps. Try a different search." : "No packed apps yet.");
      return;
    }
    const end = offset + apps.length;
    count.textContent = `${offset + 1}–${end} of ${total}`;
    pages.hidden = total <= PAGE_SIZE;
    prev.disabled = offset === 0;
    next.disabled = end >= total;
    list.innerHTML = apps.map(renderAppCard).join("");
  } catch (err) {
    if (!signal.aborted) showMessage(err.message);
  } finally {
    if (!signal.aborted) list.removeAttribute("aria-busy");
  }
}

function handleAction(event) {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const card = button.closest(".app-card");
  const { appId, package: pkg } = card.dataset;
  switch (button.dataset.action) {
    case "details": {
      const details = card.querySelector(".app-card-details");
      details.hidden = !details.hidden;
      button.setAttribute("aria-expanded", String(!details.hidden));
      break;
    }
    case "download": downloadApp(appId, pkg); break;
    case "delete": deleteApp(appId, pkg); break;
    case "mapping-download": downloadFile(`/apps/${appId}/mapping`, `${pkg}_mapping.txt`); break;
    case "mapping-upload": uploadMapping(appId, card, button); break;
  }
}

async function uploadMapping(appId, card, button) {
  const input = card.querySelector("input[type=file]");
  if (!input.files[0]) { alert("Select a mapping.txt first."); return; }
  const body = new FormData();
  body.append("file", input.files[0]);
  const status = card.querySelector(".mapping-status");
  status.textContent = "";
  input.disabled = button.disabled = true;
  try {
    const res = await apiFetch(`/apps/${appId}/mapping/upload`, { method: "POST", body });
    if (!res.ok) throw new Error((await res.json()).detail);
    card.querySelector(".mapping").hidden = false;
    input.value = "";
    status.textContent = "Uploaded successfully";
  } catch (err) {
    alert("Upload failed: " + err.message);
  } finally {
    input.disabled = button.disabled = false;
  }
}

export function downloadApp(appId, pkg) {
  return downloadFile(`/apps/${appId}/download`, `${pkg}_packed.apk`);
}

async function deleteApp(appId, pkg) {
  if (!confirm(`Delete this build of ${pkg} and its mapping?`)) return;
  try {
    const res = await apiFetch(`/apps/${appId}`, { method: "DELETE" });
    if (!res.ok) throw new Error((await res.json()).detail);
    loadApps(offset);
  } catch (err) {
    alert("Delete failed: " + err.message);
  }
}
