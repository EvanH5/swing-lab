// Lab · Sessions: totals, the latest swings, the address at every arming, and every session file.
import { h } from "../core/dom.js";
import { clock, fmtDay, fmtWhen } from "../core/fmt.js";
import { S } from "../core/state.js";
import { fold } from "../ui/card.js";
import { pageOverview } from "../pages/overview.js";

async function pageSessions(main) {
  await pageOverview(main);
  const head = main.querySelector(".page-head h1");
  if (head) head.textContent = "Sessions";
  const lede = main.querySelector(".page-head p");
  if (lede) lede.textContent = "Everything logged so far. Each session file is one USB connection; a practice day can have several.";
  const files = [...S.sessions].reverse();
  main.append(fold("Session files", `${files.length} in data/raw/`, () => {
    const tb = h("tbody");
    for (const p of files) tb.append(h("tr", { class: "click", onclick: () => { location.hash = `#/s/${p.name}`; } },
      h("td", { class: "mono small" }, p.name), h("td", { class: "muted" }, fmtDay((p.start || p.name).slice(0, 10) + "T12:00"), " ", clock(p.start)),
      h("td", null, p.club || ""), h("td", { class: "r" }, p.n_swings || 0), h("td", { class: "r" }, p.n_statics || ""),
      h("td", { class: "muted small" }, p.version || ""), h("td", { class: "muted small" }, p.notes || "")));
    return h("div", { class: "tbl-wrap" }, h("table", null, h("thead", null, h("tr", null, h("th", null, "Session file"), h("th", null, "Started"),
      h("th", null, "Club"), h("th", { class: "r" }, "Swings"), h("th", { class: "r" }, "Static tests"), h("th", null, "Version"), h("th", null, "Notes"))), tb));
  }, { open: true }));
}

export { pageSessions };
