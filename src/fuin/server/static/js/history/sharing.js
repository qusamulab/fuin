import { request, sendJson } from "../api.js";

export function showSharing(content, url) {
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
        showLink(output, await sendJson(url + "/share", "POST", { minutes }));
      } else {
        await copyLink(output.querySelector("input"), button);
      }
    } catch (e) { output.textContent = e.message; }
    finally { buttons.forEach(b => { b.disabled = false; }); }
  });
}

function showLink(output, data) {
  const local = ["localhost", "127.0.0.1", "0.0.0.0", "[::1]"].includes(new URL(data.url).hostname);
  output.innerHTML = `<img alt="Scan to download the APK" width="185" height="185">
          <div><b>Expires ${new Date(data.expires_at).toLocaleString()}</b>
          ${local ? '<p class="growth">This address only works on this computer. Set FUIN_PUBLIC_URL to a device-accessible address.</p>' : ""}
          <input readonly aria-label="APK download link"><button class="btn-sm" data-copy>Copy link</button></div>`;
  output.querySelector("img").src = data.qr;
  output.querySelector("input").value = data.url;
}

async function copyLink(input, button) {
  input.select();
  try { await navigator.clipboard.writeText(input.value); button.textContent = "Copied"; }
  catch { button.textContent = "Link selected · copy manually"; }
}
