import { downloadApp, getKey, request } from "../api.js";
import { packOptions } from "./preset.js";
import { getSelectedFile } from "./analysis.js";
import { refreshApps, reviewBuild } from "../history/list.js";
import { showProgress, showProgressError, updateProgress } from "./progress.js";
import { escHtml, fmtSize, infoCell, renderPermsHtml, renderSdkBadge } from "../ui.js";

function resetPackButton() {
  document.getElementById("file-input").disabled = false;
  const button = document.getElementById("pack-btn");
  button.disabled = false;
  button.textContent = "Pack APK";
}

export async function startPack() {
  const key = getKey();
  const selectedFile = getSelectedFile();
  if (!key) { alert("Set your API key first."); return; }
  if (!selectedFile) { alert("Select an APK first."); return; }

  const btn = document.getElementById("pack-btn");
  btn.disabled = true;
  document.getElementById("file-input").disabled = true;
  btn.textContent = "Packing…";

  showProgress();
  hideResult();

  const fd = new FormData();
  fd.append("file", selectedFile);
  for (const [key, value] of Object.entries(packOptions())) {
    fd.append(key, Array.isArray(value) ? value.join(",") : value);
  }
  const webhookUrl = document.getElementById("webhook-url").value.trim();
  if (webhookUrl) fd.append("webhook_url", webhookUrl);

  let jobId;
  try {
    const data = await request("/pack", { method: "POST", body: fd });
    jobId = data.job_id;
  } catch (err) {
    showError(err.message);
    resetPackButton();
    return;
  }

  const es = new EventSource(`/jobs/${jobId}/stream?api_key=${encodeURIComponent(key)}`);
  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    updateProgress(ev);
    if (ev.status === "done") {
      es.close();
      showResult(ev.result);
      resetPackButton();
      refreshApps();
    } else if (ev.status === "error") {
      es.close();
      showError(ev.error);
      resetPackButton();
    }
  };
  es.onerror = () => {
    es.close();
    showError("Connection lost. Check server logs.");
    resetPackButton();
  };
}

function renderReport({ size, encrypted_targets: targets, injected_assets: assets }) {
  const sign = size.delta_percent > 0 ? "+" : "";
  return `
    <div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--border)">
      <div style="font-size:11px;color:var(--muted);text-transform:uppercase;margin-bottom:8px">Pack Report</div>
      <div class="info-grid">
        ${infoCell("Size Change", `${fmtSize(size.before)} → ${fmtSize(size.after)} (${sign}${size.delta_percent}%)`)}
        ${infoCell("Encrypted", `${targets.count} DEX + ${assets.length} assets`)}
      </div>
    </div>`;
}

function showResult(result) {
  const info = result.analysis || {};
  const card = document.getElementById("result-card");
  const dexInfo = info.dex_count > 1
    ? `${info.dex_count} DEX files (multidex)` : `${info.dex_count || 1} DEX file`;
  const sdk = `<span style="display:flex;gap:6px;flex-wrap:wrap">
    ${renderSdkBadge(info.min_sdk, "min") || '<span style="color:var(--muted)">—</span>'}
    ${renderSdkBadge(info.target_sdk, "target")}</span>`;

  card.innerHTML = `
    <h3>✓ Packing complete</h3>
    <div class="info-grid">
      ${infoCell("Package", escHtml(result.package_name))}
      ${infoCell("Version", escHtml(info.version_name || "—"))}
      ${infoCell("SDK", sdk)}
      ${infoCell("DEX", escHtml(dexInfo))}
    </div>
    ${renderPermsHtml(info.permissions || [])}
    ${result.report ? renderReport(result.report) : ""}
    ${metaRow("SHA-256", result.apk_signature.substring(0, 32) + "…")}
    <button class="btn-sm" data-review-result>Review build</button>
    <button class="download-btn" data-download-result>
      ⬇ Download packed APK
    </button>
  `;
  card.querySelector("[data-review-result]").addEventListener("click", () => reviewBuild(result.app_id));
  card.querySelector("[data-download-result]").addEventListener("click", () => {
    downloadApp(result.app_id, result.package_name);
  });
  document.getElementById("result-section").style.display = "block";
  card.scrollIntoView({block:"nearest"});
}

function showError(msg) {
  const card = document.getElementById("result-card");
  card.innerHTML = `<h3 class="error-title">✗ Pack failed</h3>
    <div class="meta-row"><span class="val" style="color:var(--red)">${escHtml(msg)}</span></div>`;
  document.getElementById("result-section").style.display = "block";
  card.scrollIntoView({block:"nearest"});

  showProgressError();
}

function hideResult() {
  document.getElementById("result-section").style.display = "none";
}

function metaRow(k, v) {
  return `<div class="meta-row"><span class="key">${escHtml(k)}</span><span class="val">${escHtml(String(v))}</span></div>`;
}
