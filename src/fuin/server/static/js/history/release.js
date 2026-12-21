import { request, sendJson } from "../api.js";
import { renderHistory, sizeBreakdown } from "../insights.js";
import { renderChecks } from "../pack/checks.js";
import { escHtml, notify } from "../ui.js";

const labels = { development: "Development", qa: "QA", staging: "Staging", production: "Production", archived: "Archived" };

export function stageLabel(app) {
  return `<span class="stage ${app.stage}">${labels[app.stage]}</span>`;
}

export function launchBadge(passed) {
  if (passed == null) return "";
  return passed ? '<span class="state pass">Launch passed</span>' : '<span class="state error">Launch failed</span>';
}

export function buildTools() {
  return `<div class="review-tabs" role="group" aria-label="Review build">
    <button data-action="release">Release</button>
    <button data-action="insights">Insights</button>
    <button data-action="share">Share QR</button>
    <button data-action="details">Details</button>
  </div><div class="tool-panel" hidden></div>`;
}

export async function openTool(card, button, reload) {
  const pane = card.querySelector(".review-pane");
  const review = card.querySelector('[data-action="review"]');
  if (button === review) {
    pane.hidden = !pane.hidden;
    review.setAttribute("aria-expanded", String(!pane.hidden));
    review.textContent = pane.hidden ? "Review" : "Close";
    if (pane.hidden) return;
    button = pane.querySelector('.review-tabs [aria-pressed="true"]') || pane.querySelector("button");
  }
  for (const item of pane.querySelectorAll(".review-tabs button")) {
    item.setAttribute("aria-pressed", String(item === button));
  }
  const details = button.dataset.action === "details";
  card.querySelector(".app-card-details").hidden = !details;
  const panel = pane.querySelector(".tool-panel");
  panel.hidden = details;
  const content = document.createElement("section");
  panel.replaceChildren(content);
  if (details) return;
  const url = `/apps/${encodeURIComponent(card.dataset.appId)}`;
  content.textContent = "Loading…";
  try {
    switch (button.dataset.action) {
      case "release": await release(content, url, card.dataset.stage, reload); break;
      case "share": share(content, url); break;
      case "insights": await insights(content, url); break;
    }
  } catch (e) { content.textContent = e.message; }
}

async function release(content, url, stage, reload) {
  const report = await request(url + "/checks");
  if (report.test_recorded_at) {
    const test = report.checks.find(item => item.name === "Device test");
    if (test) test.message += " Reported " + new Date(report.test_recorded_at).toLocaleString() + ".";
  }
  const channels = ["qa", "staging", "production"].filter(c => c !== stage);
  const actions = channels.map(c =>
    `<button class="btn-sm" data-channel="${c}" ${c === "production" && report.errors ? "disabled" : ""}>
      ${c === "production" ? "Promote to Production" : "Move to " + labels[c]}</button>`).join("");
  content.innerHTML = renderChecks(report) + `
    <details class="test-report"><summary>Record a device test</summary>
      <p>Run this on a test device with the downloaded APK, then select the resulting JSON file.</p>
      <code>fuin-pack smoke-test app.apk --serial DEVICE &gt; test.json</code>
      <input type="file" accept=".json" aria-label="Device test JSON">
      <p role="status"></p>
    </details>` + (stage === "production"
    ? '<p>Current Production build. Its APK and mapping are retained.</p>'
    : `<p class="hint">Production keeps the APK and mapping. Test the downloaded APK on a device before promotion.</p>
       ${!report.expected_certificate && report.certificate ? `<p class="hint">First release · verify this signer before promotion</p><code>${escHtml(report.certificate)}</code>` : ""}
       <div class="tool-row">${actions}</div><p role="status"></p>`);
  const test = content.querySelector(".test-report");
  test.querySelector("input").addEventListener("change", async event => {
    const file = event.target.files[0];
    if (!file) return;
    const status = test.querySelector('[role=status]');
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
      try { await release(updated, url, stage, reload); }
      catch (err) { updated.textContent = err.message; }
    } catch (err) { status.textContent = err.message; }
  });
  content.addEventListener("click", async event => {
    const channel = event.target.closest("[data-channel]")?.dataset.channel;
    if (!channel) return;
    if (channel === "production" && !confirm("Set this build as Production and send configured release notifications?")) return;
    const buttons = [...content.querySelectorAll("button:enabled")];
    buttons.forEach(b => { b.disabled = true; });
    try {
      await sendJson(url + "/release", "PUT", { channel, base_id: report.base_id });
      notify(`Build moved to ${labels[channel]}`);
      reload();
    } catch (err) {
      content.querySelector(':scope > [role="status"]').textContent = err.message;
      buttons.forEach(b => { b.disabled = false; });
    }
  });
}

function share(content, url) {
  content.innerHTML = `<h4>Share packed APK</h4>
    <p class="hint">Anyone with the link can download this APK. Creating a link revokes the previous one.</p>
    <div class="tool-row">
      <select aria-label="Download link lifetime">
        <option value="15">15 minutes</option><option value="60" selected>1 hour</option>
        <option value="1440">24 hours</option><option value="10080">7 days</option>
      </select>
      <button class="btn-sm" data-create>Create QR</button>
      <button class="btn-sm" data-revoke>Revoke link</button>
    </div><div class="share-result" role="status"></div>`;
  const output = content.querySelector(".share-result");
  content.addEventListener("click", async event => {
    const button = event.target.closest("button");
    if (!button) return;
    const buttons = content.querySelectorAll("button");
    buttons.forEach(b => { b.disabled = true; });
    try {
      if (button.hasAttribute("data-revoke")) {
        await request(url + "/share", { method: "DELETE" });
        output.textContent = "Link revoked.";
      } else if (button.hasAttribute("data-create")) {
        const minutes = Number(content.querySelector("select").value);
        const data = await sendJson(url + "/share", "POST", { minutes });
        const host = new URL(data.url).hostname;
        const local = ["localhost", "127.0.0.1", "0.0.0.0", "[::1]"].includes(host);
        output.innerHTML = `<img alt="Scan to download the APK" width="185" height="185">
          <div><b>Expires ${new Date(data.expires_at).toLocaleString()}</b>
          ${local ? '<p class="growth">This address only works on this computer. Set FUIN_PUBLIC_URL to a device-accessible address.</p>' : ""}
          <input readonly aria-label="APK download link"><button class="btn-sm" data-copy>Copy link</button></div>`;
        output.querySelector("img").src = data.qr;
        output.querySelector("input").value = data.url;
      } else {
        const input = output.querySelector("input");
        input.select();
        try { await navigator.clipboard.writeText(input.value); button.textContent = "Copied"; }
        catch { button.textContent = "Link selected · copy manually"; }
      }
    } catch (e) { output.textContent = e.message; }
    finally { buttons.forEach(b => { b.disabled = false; }); }
  });
}

async function insights(content, url) {
  const history = await request(url + "/history");
  let sizes;
  try { sizes = await request(url + "/size"); }
  catch (err) { content.textContent = err.message; }
  if (sizes) {
    content.innerHTML = sizeBreakdown(sizes, sizes.base_id ? "vs Production" : "") +
      '<button class="btn-sm" data-action="sbom">Download input SBOM</button>';
  }
  content.insertAdjacentHTML("beforeend", renderHistory(history));
}
