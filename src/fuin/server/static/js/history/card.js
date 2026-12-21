import { buildTools, stageLabel, launchBadge } from "./release.js";
import { escHtml, fmtSize, renderPermsHtml, renderSdkBadge } from "../ui.js";

export function renderAppCard(app) {
  const { analysis, app_id, package_name, apk_signature, created_at } = app;
  const info = analysis || {};
  const id = escHtml(app_id);
  const pkg = escHtml(package_name);
  // SQLite's CURRENT_TIMESTAMP is UTC and has no offset in the API response.
  const time = created_at && new Date(/[+-]\d\d:\d\d$|Z$/.test(created_at) ? created_at : created_at + "Z");
  const metadata = [
    info.version_name && `v${info.version_name}`,
    info.version_code != null && `#${info.version_code}`,
    info.file_size_bytes != null && fmtSize(info.file_size_bytes),
    time && time.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }),
  ].filter(Boolean).map(value => `<span>${escHtml(value)}</span>`).join("");

  return `
    <article class="app-card" data-app-id="${id}" data-package="${pkg}" data-stage="${app.stage}">
      <div class="app-card-header">
        <div class="app-card-info">
          <div class="build-name">
            <button class="star" data-action="favorite" aria-label="Favorite ${pkg}" aria-pressed="${app.favorite}">${app.favorite ? "★" : "☆"}</button>
            <h3 class="app-card-pkg" title="${pkg}">${pkg}</h3>
            ${stageLabel(app)}
          </div>
          <div class="app-card-meta">
            ${metadata}
            <span class="app-card-sig" title="Build ID">${escHtml(app_id.slice(0, 8))}</span>
          </div>
          <div class="status-line"><span class="launch-badge">${launchBadge(app.launch_passed)}</span>
            ${app.published_at ? '<span class="retained" title="APK and mapping are excluded from cleanup">Retained</span>' : ""}
          </div>
          <div class="tags">${renderTags(app.tags)}</div>
        </div>
        <div class="app-card-actions">
          <button class="btn-sm" data-action="compare">Compare</button>
          <button class="btn-sm" data-action="review" aria-expanded="false" aria-controls="tools-${id}">Review</button>
          <button class="btn-sm" data-action="download" aria-label="Download ${pkg}" title="Download APK"><svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" stroke-width="2" fill="none"><path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/></svg>Download</button>
        </div>
      </div>
      <div id="tools-${id}" class="review-pane" hidden>
        ${buildTools()}
        <div class="app-card-details" id="details-${id}" hidden>
          ${renderMetadata(info)}
          <dl class="app-identifiers">
            <dt>App ID</dt><dd>${id}</dd>
            <dt>SHA-256</dt><dd>${escHtml(apk_signature)}</dd>
          </dl>
          ${renderPermsHtml(info.permissions || [])}
          <section class="build-editor">
            <label>Tags <small class="hint">Separate with commas</small>
              <input class="edit-tags" type="text" value="${escHtml(app.tags.join(", "))}" placeholder="release, QA" />
            </label>
            <label>Note<textarea class="edit-note" rows="2" maxlength="2000" placeholder="What changed in this build?">${escHtml(app.note)}</textarea></label>
            <div><button class="btn-sm" data-action="save">Save details</button>
              <span role="status" class="edit-status hint"></span>
            </div>
          </section>
          <div class="mapping-section">
            <h4>ProGuard mapping &amp; Retrace</h4>
            <p class="hint mapping-hint" ${app.has_mapping ? "hidden" : ""}>Upload this build’s mapping.txt to restore crash reports.</p>
            <button class="btn-sm mapping" data-action="mapping-download" ${app.has_mapping ? "" : "hidden"}>Download mapping.txt</button>
            <div class="mapping-upload">
              <input type="file" aria-label="Mapping file for ${pkg}" accept=".txt,.map" />
              <button class="btn-sm" data-action="mapping-upload">Upload mapping.txt</button>
            </div>
            <div class="mapping-status" role="status"></div>
            <details class="retrace" ${app.has_mapping ? "" : "hidden"}>
              <summary>Retrace a crash</summary>
              <label>Stack trace<textarea rows="5" maxlength="65536" spellcheck="false" placeholder="at a.b(SourceFile:2)"></textarea></label>
              <button class="btn-sm" data-action="retrace">Retrace</button>
              <button class="btn-sm" data-action="copy-trace" hidden>Copy result</button>
              <pre aria-live="polite"></pre>
            </details>
          </div>
          <div class="delete-row"><button class="btn-sm danger" data-action="delete" ${app.stage === "production" ? "disabled" : ""}>Delete build</button></div>
        </div>
      </div>
    </article>`;
}

export function renderTags(tags) {
  return tags.map(tag => `<span>${escHtml(tag)}</span>`).join("");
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
