import { apiFetch, downloadApp, downloadFile, getKey, request } from "../api.js";
import { renderAppCard } from "./card.js";
import { clearComparison, compareBuild, updateCompareButtons } from "./comparison.js";
import { editBuild } from "./annotations.js";
import { copyTrace, retrace, uploadMapping } from "./mapping.js";
import { refreshStorage } from "./storage.js";

const PAGE_SIZE = 10;
const list = document.getElementById("apps-list");
const search = document.getElementById("apps-search");
const favorites = document.getElementById("favorites");
const count = document.getElementById("apps-count");
const pages = document.getElementById("apps-pages");
const prev = document.getElementById("apps-prev");
const next = document.getElementById("apps-next");
const connection = document.getElementById("connection");

let offset = 0;
let pending;
let searchTimer;

export function initApps() {
  document.getElementById("refresh-apps-btn").addEventListener("click", () => refreshApps(offset));
  favorites.addEventListener("change", () => loadApps());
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
  refreshApps();
}

export function refreshApps(start = 0) {
  refreshStorage();
  loadApps(start);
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
    connection.textContent = "API key required";
    connection.classList.remove("online");
    showMessage("Save your API key above to access build history.");
    return;
  }

  pending = new AbortController();
  if (!connection.classList.contains("online")) connection.textContent = "Connecting…";
  const { signal } = pending;
  const q = search.value.trim();
  const params = new URLSearchParams({ q, limit: PAGE_SIZE, offset: start });
  if (favorites.checked) params.set("favorites", "true");
  prev.disabled = next.disabled = true;
  list.setAttribute("aria-busy", "true");
  count.textContent = "Loading…";
  try {
    const res = await apiFetch(`/apps?${params}`, { signal });
    if (res.status === 401) throw new Error("Invalid API key. Check the key and save it again.");
    if (!res.ok) throw new Error(`Unable to load apps (HTTP ${res.status}).`);
    const apps = await res.json();
    if (signal.aborted) return;
    connection.textContent = "Connected";
    connection.classList.add("online");
    const total = Number(res.headers.get("X-Total-Count"));
    // A deletion can remove the last entry on the current page.
    if (!apps.length && start > 0 && start >= total) {
      return loadApps(Math.max(0, Math.ceil(total / PAGE_SIZE) - 1) * PAGE_SIZE);
    }
    offset = start;
    if (!apps.length) {
      showMessage(q || favorites.checked ? "No matching apps. Try a different filter." : "No packed apps yet.");
      return;
    }
    const end = offset + apps.length;
    count.textContent = `${offset + 1}–${end} of ${total}`;
    pages.hidden = total <= PAGE_SIZE;
    prev.disabled = offset === 0;
    next.disabled = end >= total;
    list.innerHTML = apps.map(renderAppCard).join("");
    updateCompareButtons();
  } catch (err) {
    if (!signal.aborted) {
      connection.textContent = "Disconnected";
      connection.classList.remove("online");
      showMessage(err.message);
    }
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
    case "favorite":
    case "save": editBuild(card, button, () => loadApps(offset)); break;
    case "retrace": retrace(card, button); break;
    case "copy-trace": copyTrace(card, button); break;
    case "compare": compareBuild(card); break;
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

async function deleteApp(appId, pkg) {
  if (!confirm(`Delete ${pkg} (build ${appId.slice(0, 8)}) and its mapping? This cannot be undone.`)) return;
  try {
    await request(`/apps/${appId}`, { method: "DELETE" });
    clearComparison();
    refreshApps(offset);
  } catch (err) {
    alert("Delete failed: " + err.message);
  }
}
