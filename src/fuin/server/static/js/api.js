export function getKey() {
  return localStorage.getItem("fuin_api_key") || "";
}

export function saveKey(value) {
  localStorage.setItem("fuin_api_key", value.trim());
}

export function apiFetch(url, options = {}) {
  return fetch(url, {
    ...options,
    headers: { "X-API-Key": getKey(), ...options.headers },
  });
}

export function saveBlob(blob, filename) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

export async function downloadFile(url, filename) {
  try {
    const res = await apiFetch(url);
    if (!res.ok) { alert("Download failed: " + res.statusText); return; }
    saveBlob(await res.blob(), filename);
  } catch (err) { alert("Download error: " + err.message); }
}

export async function request(url, options) {
  const response = await apiFetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(Array.isArray(detail) ? detail[0].msg : detail || response.statusText);
  }
  return data;
}

export function sendJson(url, method, body) {
  return request(url, { method, body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
}

export function downloadApp(appId, pkg) {
  return downloadFile(`/apps/${appId}/download`, `${pkg}_packed.apk`);
}
