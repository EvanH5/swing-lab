// Clubs (Settings): each club's length, only where it isn't standard (the typical length shows
// faint); loft, lie and where the hands hold the grip use the club's standard values (user,
// 2026-11-26: the clubs will be standard; the assembled club's own measurements go in once it's
// measured). Also how long the club stays armed, and the 3D replay's clubhead model. Saved on the
// Mac (/api/settings club_specs, arm_timeout_s, head_model); server.py club_spec reads them.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { saveSettings } from "../core/settings.js";
import { clubKey } from "./clubpicker.js";

const FIELDS = [["length_in", "Length", "in", 0.25]];

function clubSpecsForm(s) {
  const mine = s.club_specs || {};
  const typical = s.club_typical || [];
  const fallback = typical.find((c) => c.key === "approachwedge") || typical[0] || {};
  const custom = ((s.ui && s.ui.clubs) || []).filter((c) => !typical.some((t) => t.key === clubKey(c)));
  const lastKey = clubKey(s.ui && s.ui.last_club);
  const clubs = [...typical.map((t) => ({ name: t.name, key: t.key, typ: t })),
    ...custom.map((c) => ({ name: c, key: clubKey(c), typ: null }))];
  // the club in use first
  clubs.sort((a, b) => (b.key === lastKey) - (a.key === lastKey));

  const inputs = new Map();
  const rows = clubs.map((c) => {
    const own = mine[c.key] || {};
    const cells = FIELDS.map(([f, label, unit, step]) => {
      const lim = (s.club_limits || {})[f] || [0, 100];
      const ph = c.typ ? c.typ[f] : fallback[f];
      const inp = h("input", { type: "number", step, min: lim[0], max: lim[1], inputmode: "decimal", value: own[f] ?? "",
        placeholder: ph ?? "", "aria-label": `${c.name} ${label.toLowerCase()} (${unit})`, class: "spec-in" });
      inputs.set(`${c.key}|${f}`, inp);
      return h("td", null, inp);
    });
    const tag = h("span", { class: own.length_in ? "tag good" : "tag" }, own.length_in ? "yours" : c.typ ? "standard" : "assumed");
    return h("tr", { "data-key": c.key, class: c.key === lastKey ? "current" : null },
      h("th", { scope: "row" }, c.name, c.key === lastKey ? h("small", { class: "muted" }, " · in use") : null), ...cells,
      h("td", { class: "spec-tag" }, tag));
  });

  const arm = h("input", { type: "number", step: 5, min: 10, max: 600, inputmode: "numeric", value: s.arm_timeout_s ?? "",
    placeholder: 60, class: "spec-in", "aria-label": "Stay armed without a swing (s)" });
  const model = h("select", { "aria-label": "Clubhead model" }, h("option", { value: "" }, "Newest in hardware/cad"));
  api("/api/headmodels").then((r) => {
    for (const m of r.models || []) model.append(h("option", { value: m.id }, `${m.name} (${m.folder})${m.frame_assumed ? ": frame assumed" : ""}`));
    model.value = s.head_model || "";
  }).catch(() => {});

  const msg = h("span", { class: "small muted", role: "status" });
  const form = h("form", { class: "club-specs" },
    h("div", { class: "tbl-wrap" }, h("table", { class: "compact spec-table" },
      h("thead", null, h("tr", null, h("th", null, "Club"), h("th", null, "Length (in)"), h("th", null, ""))),
      h("tbody", null, rows))),
    h("div", { class: "grid form-grid", style: "margin-top:14px" },
      h("label", { class: "field" }, "Stay armed without a swing", h("span", { class: "num-in" }, arm, h("small", null, "s (10–600, the club's default 60)"))),
      h("label", { class: "field" }, "Clubhead model (3D replay)", model)),
    h("div", { class: "row", style: "margin-top:14px" }, h("button", { class: "primary", type: "submit" }, "Save clubs"), msg));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const specs = {}, cur = s.club_specs || {};
    for (const c of clubs) {
      const row = { name: c.name };
      let any = false;
      for (const [f] of FIELDS) {
        const v = inputs.get(`${c.key}|${f}`).value.trim();
        if (v !== "") { row[f] = +v; any = true; }
      }
      if (any) specs[c.name] = row;
      else if (cur[c.key]) specs[c.name] = null;        // emptied: back to typical
    }
    const r = await saveSettings({ club_specs: specs, arm_timeout_s: arm.value.trim() === "" ? null : +arm.value, head_model: model.value });
    msg.textContent = r.ok ? "Saved. Replays use these from now on." : r.error || "Could not save.";
    msg.className = "small " + (r.ok ? "muted" : "bad");
    if (r.ok) {
      Object.assign(s, r);
      for (const tr of form.querySelectorAll("tbody tr")) {
        const own = (r.club_specs || {})[tr.dataset.key];
        const tag = tr.querySelector(".spec-tag .tag");
        const typ = clubs.find((c) => c.key === tr.dataset.key).typ;
        tag.className = own && own.length_in ? "tag good" : "tag";
        tag.textContent = own && own.length_in ? "yours" : typ ? "standard" : "assumed";
      }
    }
  });
  return form;
}

export { clubSpecsForm };
