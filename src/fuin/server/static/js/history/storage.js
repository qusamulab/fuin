import { getKey, request } from "../api.js";
import { countLabel, fmtSize } from "../ui.js";

const dashboard = document.getElementById("storage");
let measuring;

export async function refreshStorage() {
  measuring?.abort();
  const totalBuilds = document.getElementById("total-builds");
  if (!getKey()) { totalBuilds.textContent = ""; dashboard.hidden = true; return; }
  measuring = new AbortController();
  const { signal } = measuring;
  try {
    const { builds, total_bytes: total, apks, mappings, cleanup_days: days } =
      await request("/apps/storage", { signal });
    if (signal.aborted) return;
    const missing = apks.missing + mappings.missing;
    totalBuilds.textContent = builds;
    dashboard.innerHTML = `
      <div class="panel-title">
        <h3>Storage · ${fmtSize(total)}</h3>
        <span class="hint">${days ? days + "-day cleanup · Production retained" : "Cleanup disabled"}</span>
      </div>
      <div class="storage-bar" aria-hidden="true">
        <span style="width:${total ? 100 * apks.bytes / total : 0}%"></span>
        <span style="width:${total ? 100 * mappings.bytes / total : 0}%"></span>
      </div>
      <div class="storage-key">
        <span>${countLabel(apks.files, "APK")} · ${fmtSize(apks.bytes)}</span>
        <span>${countLabel(mappings.files, "mapping")} · ${fmtSize(mappings.bytes)}</span>
        ${missing ? `<strong>${countLabel(missing, "file")} unavailable</strong>` : ""}
      </div>`;
    dashboard.hidden = false;
  } catch {
    if (!signal.aborted) { totalBuilds.textContent = ""; dashboard.hidden = true; }
  }
}
