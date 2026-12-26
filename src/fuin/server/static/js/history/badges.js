export const stageNames = { development: "Development", qa: "QA", staging: "Staging", production: "Production", archived: "Archived" };

export function stageLabel(app) {
  return `<span class="stage ${app.stage}">${stageNames[app.stage]}</span>`;
}

export function launchBadge(passed) {
  if (passed == null) return "";
  return passed ? '<span class="state pass">Launch passed</span>' : '<span class="state error">Launch failed</span>';
}
