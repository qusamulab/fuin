import { sendJson } from "../api.js";
import { renderTags } from "./card.js";

export async function editBuild(card, button, reload) {
  const favorite = button.dataset.action === "favorite";
  const tags = card.querySelector(".edit-tags");
  const note = card.querySelector(".edit-note");
  const status = card.querySelector(".edit-status");
  const body = favorite ? { favorite: button.getAttribute("aria-pressed") !== "true" } : {
    tags: tags.value.split(",").map(value => value.trim()).filter(Boolean), note: note.value,
  };
  button.disabled = true;
  if (!favorite) tags.disabled = note.disabled = true;
  try {
    const data = await sendJson(`/apps/${card.dataset.appId}`, "PATCH", body);
    if (favorite) {
      button.setAttribute("aria-pressed", String(data.favorite));
      button.textContent = data.favorite ? "★" : "☆";
      if (document.getElementById("favorites").checked && !data.favorite) reload();
    } else {
      card.querySelector(".tags").innerHTML = renderTags(data.tags);
      tags.value = data.tags.join(", ");
      status.textContent = "Saved";
    }
  } catch (err) {
    if (favorite) alert(err.message);
    else status.textContent = err.message;
  } finally {
    button.disabled = false;
    if (!favorite) tags.disabled = note.disabled = false;
  }
}
