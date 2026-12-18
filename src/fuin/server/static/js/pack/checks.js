import { countLabel, escHtml } from "../ui.js";

export function renderChecks(report) {
  const labels = { pass: "Pass", warning: "Review", error: "Error", skipped: "Skipped" };
  const row = item => `<div class="check">
    <span class="state ${escHtml(item.status)}">${labels[item.status]}</span>
    <strong>${escHtml(item.name)}</strong><span>${escHtml(item.message)}</span>
  </div>`;
  const issues = report.checks.filter(item => ["warning", "error"].includes(item.status));
  const other = report.checks.filter(item => ["pass", "skipped"].includes(item.status));
  const baseline = report.base_id
    ? "Compared with " + report.base_id.slice(0, 8)
    : "First build · no baseline";
  return `<section class="checks">
    <div class="panel-title"><h3>Release checks</h3>
      <span class="hint">${countLabel(report.errors, "error")} · ${countLabel(report.warnings, "warning")}</span>
    </div>
    <p class="hint">Input APK · ${escHtml(report.package_name)} · ${escHtml(baseline)}</p>
    ${issues.map(row).join("")}
    ${other.length ? `<details class="check-details">
      <summary>${other.filter(item => item.status === "pass").length} passed · ${other.filter(item => item.status === "skipped").length} skipped</summary>
      ${other.map(row).join("")}
    </details>` : ""}
    <small class="hint">${issues.length ? "You can still pack this APK. " : ""}Verify the final signature before publishing.</small>
  </section>`;
}
