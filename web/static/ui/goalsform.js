// Goals: the player's targets (tempo, face, speed), saved on the Mac (/api/settings goals).
// Used on the Settings page and in the Goals sheet opened from Today and Progress.
import { h } from "../core/dom.js";
import { route } from "../core/router.js";
import { getSettings, saveSettings } from "../core/settings.js";
import { openSheet } from "./sheet.js";

/** The goals form. opts.onSaved() after a save (Settings: nothing; the sheet: close and re-render). */
function goalsForm(s, opts = {}) {
  const g = s.goals, d = s.goal_defaults || {};
  const num = (k, step, min, max, unit) => h("label", { class: "field" }, METRIC_LABEL[k],
    h("span", { class: "num-in" }, h("input", { type: "number", name: k, step, min, max, value: g[k] ?? "", inputmode: "decimal", placeholder: k === "speed_target_mph" ? "none" : "" }), h("small", null, unit)));
  const confirmed = h("input", { type: "checkbox", name: "tempo_confirmed" });
  confirmed.checked = !!g.tempo_confirmed;
  const msg = h("span", { class: "small muted", role: "status" });
  const form = h("form", { class: "goals-form" },
    h("div", { class: "grid form-grid" },
      num("tempo_ratio", 0.1, 1, 6, ": 1"), num("tempo_tol_pct", 1, 1, 30, "%"),
      num("face_tol_deg", 0.5, 0.5, 15, "°"), num("speed_target_mph", 1, 10, 150, "mph")),
    h("label", { class: "row small", style: "margin-top:12px" }, confirmed, "I've confirmed the tempo target (it shows as unconfirmed until then)"),
    h("div", { class: "row", style: "margin-top:14px" }, h("button", { class: "primary", type: "submit" }, "Save goals"),
      h("button", { type: "button", onclick: async () => { await saveSettings({ goals: { ...d } }); opts.onSaved ? opts.onSaved() : route(); } }, "Reset to defaults"), msg));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = { tempo_confirmed: confirmed.checked };
    for (const k of ["tempo_ratio", "tempo_tol_pct", "face_tol_deg", "speed_target_mph"]) {
      const v = form.elements[k].value.trim();
      out[k] = v === "" ? (k === "speed_target_mph" ? null : g[k]) : +v;
    }
    const r = await saveSettings({ goals: out });
    msg.textContent = r.ok ? "Saved." : r.error || "Could not save.";
    msg.className = "small " + (r.ok ? "muted" : "bad");
    if (r.ok && opts.onSaved) opts.onSaved();
  });
  return form;
}
const METRIC_LABEL = { tempo_ratio: "Tempo target", tempo_tol_pct: "Tempo within ±", face_tol_deg: "Face at impact within ±", speed_target_mph: "Club speed target" };

/** The Goals sheet: the same form in a sheet; saving closes it and re-renders the page. */
async function openGoalsSheet() {
  const s = await getSettings();
  let close = () => {};
  const form = goalsForm(s, { onSaved: () => { close(); route(); } });
  close = openSheet("Goals", h("div", null, h("p", { class: "muted small", style: "margin:0 0 12px" },
    "The goal rows, verdicts and tips check each swing against these. Saved on the Mac, for every device."), form));
}

export { goalsForm, openGoalsSheet };
