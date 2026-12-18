import { getKey, saveKey } from "./api.js";
import { initAnalysis, retryAnalysis } from "./pack/analysis.js";
import { initApps, refreshApps } from "./history/list.js";
import { clearComparison } from "./history/comparison.js";
import { startPack } from "./pack/job.js";
import { renderSteps } from "./pack/progress.js";

const keyInput = document.getElementById("api-key");
keyInput.value = getKey();
document.getElementById("key-form").addEventListener("submit", event => {
  event.preventDefault();
  const changed = keyInput.value.trim() !== getKey();
  saveKey(keyInput.value);
  clearComparison();
  refreshApps();
  if (changed) retryAnalysis();
});
document.getElementById("pack-btn").addEventListener("click", startPack);
document.addEventListener("click", event => {
  const button = event.target.closest("[data-toggle-permissions]");
  if (button) button.nextElementSibling.classList.toggle("open");
});

initAnalysis();
renderSteps(null);
initApps();
