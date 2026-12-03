// "Customise rows": which measurements are the goal rows on v2 swings, and their order.
import { h } from "../core/dom.js";
import { route } from "../core/router.js";
import { saveSettings } from "../core/settings.js";
import { METRICS, V2_CHOICES, rowsFor } from "./goalrows.js";
import { openSheet } from "./sheet.js";

/** Sheet: pick and order the goal rows of v2 swings (settings ui.goal_rows). onSaved() after a change (default: re-render). */
function customiseRows(settings, onSaved = route) {
  const cur = rowsFor({ board: "v2" }, settings).slice();
  const list = h("div", { class: "pick-rows" });
  const order = [...cur, ...V2_CHOICES.filter((k) => !cur.includes(k))];
  const chosen = new Set(cur);
  const paint = () => list.replaceChildren(...order.map((k, i) => {
    const cb = h("input", { type: "checkbox", id: "gr-" + k });
    cb.checked = chosen.has(k);
    cb.addEventListener("change", () => { cb.checked ? chosen.add(k) : chosen.delete(k); });
    const move = (dir) => { const j = i + dir; if (j < 0 || j >= order.length) return; [order[i], order[j]] = [order[j], order[i]]; paint(); };
    return h("div", { class: "pick-row" }, cb, h("label", { for: "gr-" + k }, METRICS[k].name, METRICS[k].experimental ? h("span", { class: "est exp" }, "experimental") : null),
      h("button", { class: "icon small", "aria-label": `Move ${METRICS[k].name} up`, onclick: () => move(-1) }, "↑"),
      h("button", { class: "icon small", "aria-label": `Move ${METRICS[k].name} down`, onclick: () => move(1) }, "↓"));
  }));
  paint();
  openSheet("Goal rows", h("div", null, h("p", { class: "muted small" }, "Pick the measurements shown under the verdict on v2 swings, in order. Saved on this Mac for every device."), list), [
    { label: "Reset", onclick: async () => { await saveSettings({ ui: { goal_rows: null } }); onSaved(); } },
    { label: "Save", primary: true, onclick: async () => {
      const pick = order.filter((k) => chosen.has(k));
      if (!pick.length) return false;
      await saveSettings({ ui: { goal_rows: pick } }); onSaved();
    } },
  ]);
}

export { customiseRows };
