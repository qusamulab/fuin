import { request } from "../api.js";
import { renderHistory, sizeBreakdown } from "../insights.js";
import { showRelease } from "./release.js";
import { showSharing } from "./sharing.js";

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
      case "release": await showRelease(content, url, card.dataset.stage, reload); break;
      case "share": showSharing(content, url); break;
      case "insights": await insights(content, url); break;
    }
  } catch (e) { content.textContent = e.message; }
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
