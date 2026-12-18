import { escHtml, renderPermsHtml, renderSdkBadge } from "./ui.js";

export function renderAppCard(app) {
  const { analysis, app_id, package_name, apk_signature, created_at } = app;
  const info = analysis || {};
  const id = escHtml(app_id);
  const pkg = escHtml(package_name);
  const metadata = [
    info.version_name && `v${info.version_name}`,
    info.min_sdk != null && `min API ${info.min_sdk}`,
    info.target_sdk != null && `target API ${info.target_sdk}`,
    info.dex_count > 1 && `${info.dex_count} DEX`,
    created_at && new Date(created_at).toLocaleDateString(),
  ].filter(Boolean).map(value => `<span>${escHtml(value)}</span>`).join("");

  return `
    <article class="app-card" data-app-id="${id}" data-package="${pkg}">
      <div class="app-card-header">
        <div class="app-card-info">
          <h3 class="app-card-pkg" title="${pkg}">${pkg}</h3>
          <div class="app-card-meta">
            ${metadata}
            <span class="app-card-sig">${escHtml(apk_signature.slice(0, 16))}…</span>
          </div>
        </div>
        <div class="app-card-actions">
          <button class="btn-sm" data-action="details" aria-expanded="false" aria-controls="details-${id}">Details</button>
          <button class="btn-sm" data-action="download">Download</button>
          <button class="btn-sm danger" data-action="delete">Delete</button>
        </div>
      </div>
      <div class="app-card-details" id="details-${id}" hidden>
        ${renderMetadata(info)}
        <dl class="app-identifiers">
          <dt>App ID</dt><dd>${id}</dd>
          <dt>SHA-256</dt><dd>${escHtml(apk_signature)}</dd>
        </dl>
        ${renderPermsHtml(info.permissions || [])}
        <div class="mapping-section">
          <h4>ProGuard mapping</h4>
          <button class="btn-sm mapping" data-action="mapping-download" ${app.has_mapping ? "" : "hidden"}>Download mapping.txt</button>
          <div class="mapping-upload">
            <input type="file" aria-label="Mapping file for ${pkg}" accept=".txt,.map" />
            <button class="btn-sm" data-action="mapping-upload">Upload mapping.txt</button>
          </div>
          <div class="mapping-status" role="status"></div>
        </div>
      </div>
    </article>`;
}

function renderMetadata(info) {
  const components = ["activities", "services", "receivers", "providers"]
    .map(name => `${escHtml(info[name] || 0)} ${name}`).join(" · ");
  return `
    <div class="info-grid">
      <div class="info-cell">
        <div class="ic-label">Version</div>
        <div class="ic-val">${escHtml(info.version_name || "—")}</div>
      </div>
      <div class="info-cell">
        <div class="ic-label">SDK</div>
        <div class="ic-val">
          ${renderSdkBadge(info.min_sdk, "min") || "—"}
          ${renderSdkBadge(info.target_sdk, "target")}
        </div>
      </div>
      <div class="info-cell">
        <div class="ic-label">Components</div>
        <div class="ic-val">${components}</div>
      </div>
      <div class="info-cell">
        <div class="ic-label">DEX</div>
        <div class="ic-val">${escHtml((info.dex_files || []).join(", ") || "—")}</div>
      </div>
    </div>`;
}
