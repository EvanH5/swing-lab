// Lab · Sensor health: every swing with a health problem (clipping, bus failures, overruns, gaps, short capture).
import { h } from "../core/dom.js";
import { clock, f0 } from "../core/fmt.js";
import { S, swingFull, swingHref } from "../core/state.js";
import { issueTags } from "../ui/tables.js";
import { boardBadge } from "../ui/v2.js";
import { emptyState } from "../ui/empty.js";

async function pageHealth(main) {
  const bad = S.all.map((x) => ({ x, tags: issueTags(x) })).filter((r) => r.tags.length).reverse();
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Sensor health"),
    h("p", { class: "lede" }, `Swings where the board reported a problem: clipping, bus read failures, timing overruns, sample gaps or a short capture. ${bad.length} of ${S.all.length} swings.`))));
  if (!bad.length) { main.append(emptyState("All clear", "No swing has a health problem.", null)); return; }
  const tb = h("tbody");
  for (const { x, tags } of bad) tb.append(h("tr", { class: "click", onclick: () => { location.hash = swingHref(x.session, x.swing); } },
    h("td", null, h("b", null, swingFull(x.session, x.swing)), " ", boardBadge(x)), h("td", { class: "muted" }, clock(x.time)),
    h("td", { class: "r" }, f0(x.max_axis_dps)), h("td", null, tags), h("td", { class: "mono small muted" }, `${x.session} #${x.swing}`)));
  main.append(h("div", { class: "card" }, h("div", { class: "tbl-wrap" }, h("table", null,
    h("thead", null, h("tr", null, h("th", null, "Swing"), h("th", null, "Time"), h("th", { class: "r" }, "Largest axis °/s"), h("th", null, "Problems"), h("th", null, "Data file"))), tb))));
}

export { pageHealth };
