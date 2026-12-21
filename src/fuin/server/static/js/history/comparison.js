import { sizeBreakdown } from "../insights.js";
import { request } from "../api.js";
import { escHtml, fmtSize } from "../ui.js";

const panel = document.getElementById("compare-panel");
const output = document.getElementById("comparison");
let base;
let comparing;

export function clearComparison() {
  comparing?.abort();
  base = null;
  panel.hidden = true;
  output.replaceChildren();
  updateCompareButtons();
}

document.getElementById("clear-compare").addEventListener("click", clearComparison);

export function updateCompareButtons() {
  for (const button of document.querySelectorAll('[data-action="compare"]')) {
    const { appId, package: pkg } = button.closest(".app-card").dataset;
    const selected = base?.appId === appId;
    button.disabled = pkg === "unknown" || (!!base && base.package !== pkg);
    button.classList.toggle("selected", selected);
    button.textContent = selected ? "Baseline" : base && !button.disabled ? "Compare to" : "Compare";
  }
}

export async function compareBuild(card) {
  const { appId, package: pkg } = card.dataset;
  if (base?.appId === appId) { clearComparison(); return; }
  panel.hidden = false;
  panel.scrollIntoView({ block: "nearest" });
  if (!base) {
    base = { appId, package: pkg };
    output.textContent = `Baseline ${pkg} · ${appId.slice(0, 8)}. Choose another build of this package. You can search or change pages.`;
    updateCompareButtons();
    return;
  }
  comparing?.abort();
  comparing = new AbortController();
  const { signal } = comparing;
  output.textContent = "Comparing…";
  try {
    const query = new URLSearchParams({ base_id: base.appId });
    const diff = await request(`/apps/${encodeURIComponent(appId)}/compare?${query}`, { signal });
    if (signal.aborted) return;
    output.innerHTML = renderComparison(diff);
    panel.scrollIntoView({ block: "nearest" });
  } catch (err) {
    if (!signal.aborted) output.textContent = err.message;
  }
}

function renderComparison(diff) {
  const labels = {
    version_name: "Version", version_code: "Version code", file_size_bytes: "Input APK",
    dex_count: "DEX files", min_sdk: "Min API", target_sdk: "Target API",
    activities: "Activities", services: "Services", receivers: "Receivers", providers: "Providers",
  };
  const rows = Object.entries(labels).map(([key, label]) => {
    const { before, after } = diff.fields[key];
    const size = key === "file_size_bytes";
    const format = value => value == null || value === "" ? "—" : size ? escHtml(fmtSize(value)) : escHtml(value);
    const pct = diff.size_delta_percent;
    const change = size && pct != null ? ` (${pct > 0 ? "+" : ""}${pct}%)` : "";
    const changed = before != null && after != null && before !== "" && after !== "" && before !== after;
    return `<tr class="${changed ? "changed" : ""}"><th>${label}</th>
      <td>${format(before)}</td><td>${format(after)}${change}</td></tr>`;
  }).join("");
  const permissions = diff.permissions;
  const changes = permissions && [
    ...permissions.added.map(p => `<li class="added">+ ${escHtml(p)}</li>`),
    ...permissions.removed.map(p => `<li class="removed">− ${escHtml(p)}</li>`),
  ].join("");
  return `<strong>${escHtml(diff.package_name)}</strong>
    <table><thead><tr><th>Input data</th>
      <th>From · ${escHtml(diff.base_id.slice(0, 8))}</th>
      <th>To · ${escHtml(diff.app_id.slice(0, 8))}</th>
    </tr></thead><tbody>${rows}</tbody></table>
    <strong>Permissions</strong>
    ${changes ? `<ul>${changes}</ul>` : permissions ? " · No changes" : " · Unavailable"}
    ${diff.sizes ? sizeBreakdown(diff.sizes, "vs selected baseline") : ""}`;
}
