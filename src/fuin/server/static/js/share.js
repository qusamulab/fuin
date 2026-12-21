const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
if (/^[\w-]{43}$/.test(token)) {
  document.querySelector("[name=token]").value = token;
  document.querySelector("button").disabled = false;
} else {
  document.querySelector("[role=alert]").textContent = "Open the complete link or scan the QR code again.";
}
