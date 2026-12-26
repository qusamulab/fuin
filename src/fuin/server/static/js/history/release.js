import { request, sendJson } from "../api.js";
import { renderChecks } from "../checks.js";
import { escHtml, notify } from "../ui.js";
import { launchBadge, stageNames } from "./badges.js";

export async function showRelease(content, url, stage, reload) {
  const report = await request(url + "/checks");
  if (report.test_recorded_at) {
    const test = report.checks.find(item => item.name === "Device test");
    if (test) test.message += " Reported " + new Date(report.test_recorded_at).toLocaleString() + ".";
  }
  content.innerHTML = renderChecks(report) + `
    <details class="test-report"><summary>Record a device test</summary>
      <p>Run this on a test device with the downloaded APK, then select the resulting JSON file.</p>
      <code>fuin-pack smoke-test app.apk --serial DEVICE &gt; test.json</code>
      <input type="file" accept=".json" aria-label="Device test JSON">
      <p role="status"></p>
    </details>` + renderPromotion(report, stage);
  content.querySelector(".test-report input").addEventListener("change", event => {
    const file = event.target.files[0];
    if (file) recordTest(content, file, url, stage, reload);
  });
  content.addEventListener("click", event => {
    const channel = event.target.closest("[data-channel]")?.dataset.channel;
    if (channel) promote(content, url, channel, report.base_id, reload);
  });
}

function renderPromotion(report, stage) {
  if (stage === "production") {
    return '<p>Current Production build. Its APK and mapping are retained.</p>';
  }
  const actions = ["qa", "staging", "production"].filter(c => c !== stage).map(c =>
    `<button class="btn-sm" data-channel="${c}" ${c === "production" && report.errors ? "disabled" : ""}>
      ${c === "production" ? "Promote to Production" : "Move to " + stageNames[c]}</button>`).join("");
  const signer = !report.expected_certificate && report.certificate
    ? `<p class="hint">First release · verify this signer before promotion</p><code>${escHtml(report.certificate)}</code>` : "";
  return `<p class="hint">Production keeps the APK and mapping. Test the downloaded APK on a device before promotion.</p>
       ${signer}
       <div class="tool-row">${actions}</div><p role="status"></p>`;
}

async function recordTest(content, file, url, stage, reload) {
  const status = content.querySelector(".test-report [role=status]");
  status.textContent = "Checking report…";
  try {
    if (file.size > 4096) throw new Error("Choose a fuin smoke-test JSON file.");
    const result = await sendJson(url + "/smoke-test", "PUT", JSON.parse(await file.text()));
    const card = content.closest(".app-card");
    if (!card) return;
    card.querySelector(".launch-badge").innerHTML = launchBadge(result.status === "pass");
    notify("Device test recorded");
    const updated = document.createElement("section");
    content.replaceWith(updated);
    try { await showRelease(updated, url, stage, reload); }
    catch (err) { updated.textContent = err.message; }
  } catch (err) { status.textContent = err.message; }
}

async function promote(content, url, channel, baseId, reload) {
  if (channel === "production" && !confirm("Set this build as Production and send configured release notifications?")) return;
  const buttons = [...content.querySelectorAll("button:enabled")];
  buttons.forEach(b => { b.disabled = true; });
  try {
    await sendJson(url + "/release", "PUT", { channel, base_id: baseId });
    notify(`Build moved to ${stageNames[channel]}`);
    reload();
  } catch (err) {
    content.querySelector(':scope > [role="status"]').textContent = err.message;
    buttons.forEach(b => { b.disabled = false; });
  }
}
