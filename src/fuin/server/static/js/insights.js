import { escHtml, fmtSize } from "./ui.js";

export function sizeBreakdown(report, baseline = "") {
  const bars = Object.entries(report.categories).filter(([, n]) => n > 0)
    .map(([label, n]) => `<div class="size-line"><span>${escHtml(label)}</span>
      <meter min="0" max="${report.size_bytes}" value="${n}"></meter><b>${fmtSize(n)}</b></div>`).join("");
  const files = report.largest.map(f => `<li><code>${escHtml(f.name)}</code><b>${fmtSize(f.bytes)}</b></li>`).join("");
  const changes = report.changes?.map(f => `<li><code>${escHtml(f.name)}</code>
    <b class="${f.delta_bytes > 0 ? "growth" : "shrink"}">${f.delta_bytes > 0 ? "+" : "−"}${fmtSize(Math.abs(f.delta_bytes))}</b></li>`).join("");
  return `<div class="size-info">
    <div class="panel-title"><h4>Input size · ${fmtSize(report.size_bytes)}</h4><span class="hint">Compressed bytes</span></div>
    ${bars}
    ${report.changes ? `<h4>Largest changes ${escHtml(baseline)}</h4><ul>${changes || "<li>No file size changes</li>"}</ul>` : ""}
    <details><summary>Largest files</summary><ul>${files}</ul></details>
  </div>`;
}

function chart(history, key, label) {
  const values = history.map(build => build[key]);
  const known = values.filter(n => n != null);
  if (!known.length) return "";
  const min = Math.min(...known);
  const max = Math.max(...known);
  const format = n => n == null ? "—" : key === "file_size_bytes" ? fmtSize(n) : n;
  let line = "", dots = "", previous = false;
  values.forEach((v, index) => {
    if (v == null) { previous = false; return; }
    const x = values.length === 1 ? 110 : 6 + index * 208 / (values.length - 1);
    const y = min === max ? 32 : 58 - (v - min) * 52 / (max - min);
    line += `${previous ? "L" : "M"} ${x} ${y} `;
    previous = true;
    const build = history[index];
    dots += `<circle cx="${x}" cy="${y}" r="3"><title>${escHtml(build.version_name || build.app_id.slice(0, 8))} · ${format(v)}</title></circle>`;
  });
  return `<div class="trend">
    <div class="panel-title"><span>${label}</span><b>${format(values.at(-1))}</b></div>
    <svg viewBox="0 0 220 64" role="img" aria-label="${label} over ${values.length} builds">
      <path d="${line}" fill="none" stroke="currentColor" stroke-width="2"/>${dots}</svg>
    <small class="hint">Min ${format(min)} · Max ${format(max)}</small>
  </div>`;
}

export function renderHistory(history) {
  const series = [["file_size_bytes", "APK size"], ["permissions", "Permissions"],
                  ["min_sdk", "Min API"], ["target_sdk", "Target API"]];
  const rows = history.map(b => `<tr><th>${escHtml(b.version_name || b.app_id.slice(0,8))} · #${escHtml(b.version_code ?? "—")}</th>
    <td>${b.file_size_bytes == null ? "—" : fmtSize(b.file_size_bytes)}</td><td>${b.permissions ?? "—"}</td>
    <td>${b.min_sdk ?? "—"} / ${b.target_sdk ?? "—"}</td></tr>`).join("");
  return `<h4>Input history</h4><p class="hint">Latest ${history.length} builds of this package · oldest to newest</p>
    <div class="trends">${series.map(([key, name]) => chart(history, key, name)).join("")}</div>
    <details><summary>Build values</summary><table><thead>
      <tr><th>Version</th><th>Size</th><th>Perms</th><th>Min / Target</th></tr></thead>
      <tbody>${rows}</tbody></table></details>`;
}
