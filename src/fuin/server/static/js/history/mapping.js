import { request, sendJson } from "../api.js";
import { refreshStorage } from "./storage.js";

export async function uploadMapping(appId, card, button) {
  const input = card.querySelector(".mapping-upload input[type=file]");
  const status = card.querySelector(".mapping-status");
  status.classList.remove("failed");
  if (!input.files[0]) {
    status.classList.add("failed");
    status.textContent = "Choose a mapping.txt file first.";
    input.focus();
    return;
  }
  const body = new FormData();
  body.append("file", input.files[0]);
  status.textContent = "Uploading…";
  card.querySelector('[data-action="retrace"]').disabled = true;
  input.disabled = button.disabled = true;
  try {
    await request(`/apps/${appId}/mapping/upload`, { method: "POST", body });
    card.querySelector(".mapping").hidden = false;
    card.querySelector(".mapping-hint").hidden = true;
    card.querySelector(".retrace").hidden = false;
    card.querySelector(".retrace pre").textContent = "";
    card.querySelector('[data-action="copy-trace"]').hidden = true;
    refreshStorage();
    input.value = "";
    status.textContent = "Uploaded successfully";
  } catch (err) {
    status.classList.add("failed");
    status.textContent = "Upload failed. " + err.message;
  } finally {
    card.querySelector('[data-action="retrace"]').disabled = false;
    input.disabled = button.disabled = false;
  }
}

export async function retrace(card, button) {
  const input = card.querySelector(".retrace textarea");
  const result = card.querySelector(".retrace pre");
  const copy = card.querySelector('[data-action="copy-trace"]');
  const upload = card.querySelector('[data-action="mapping-upload"]');
  if (!input.value.trim()) { input.focus(); return; }
  upload.disabled = input.disabled = button.disabled = true;
  copy.hidden = true;
  result.textContent = "Retracing…";
  try {
    const data = await sendJson(`/apps/${card.dataset.appId}/retrace`, "POST", { stack_trace: input.value });
    result.textContent = data.stack_trace;
    copy.textContent = "Copy result";
    copy.hidden = false;
  } catch (err) {
    result.textContent = err.message;
  } finally {
    upload.disabled = input.disabled = button.disabled = false;
  }
}

export async function copyTrace(card, button) {
  const result = card.querySelector(".retrace pre");
  try {
    await navigator.clipboard.writeText(result.textContent);
    button.textContent = "Copied";
  } catch {
    window.getSelection()?.selectAllChildren(result);
    button.textContent = "Selected · copy manually";
  }
}
