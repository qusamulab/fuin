import { countLabel, escHtml } from "../ui.js";

export function renderChecks(report) {
  const labels = { pass: "Pass", warning: "Review", error: "Error", skipped: "Skipped" };
  const row = item => `<div class="check">
    <span class="state ${escHtml(item.status)}">${labels[item.status]}</span>
    <strong>${escHtml(item.name)}</strong><span>${escHtml(item.message)}</span>
  </div>`;
  const device = report.checks.find(item => item.name === "Device test");
  const issues = report.checks.filter(item => ["warning", "error"].includes(item.status));
  issues.sort((a, b) => Number(b.status === "error") - Number(a.status === "error"));
  const other = report.checks.filter(item => item !== device && ["pass", "skipped"].includes(item.status));
  const pending = device?.status === "skipped";
  const state = report.errors ? "error" : report.warnings ? "warning" : pending ? "pending" : "pass";
  const summary = [
    report.errors && countLabel(report.errors, "error"),
    report.warnings && countLabel(report.warnings, "warning"),
  ].filter(Boolean).join(" · ") || (pending ? "Device test pending" : "No issues found");
  const baseline = report.base_id
    ? `${report.baseline} · ${report.base_id.slice(0, 8)}`
    : "No baseline";
  return `<section class="checks">
    <div class="panel-title"><h3>Release checks</h3>
      <span class="check-summary ${state}">${summary}</span>
    </div>
    <p class="hint">${escHtml(report.artifact || "Input APK")} · ${escHtml(report.package_name)} · ${escHtml(baseline)}</p>
    ${issues.map(row).join("")}
    ${device && !issues.includes(device) ? row(device) : ""}
    ${other.length ? `<details class="check-details">
      <summary>${other.filter(item => item.status === "pass").length} passed · ${other.filter(item => item.status === "skipped").length} skipped</summary>
      ${other.map(row).join("")}
    </details>` : ""}
    ${report.artifact ? "" : `<small class="hint">${issues.length ? "You can still pack this APK. " : ""}Check the signed APK under Review before release.</small>`}
  </section>`;
}
