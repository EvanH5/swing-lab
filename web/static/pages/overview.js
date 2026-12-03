// Overview page: totals and the latest swings.
import { $, h, s } from "../core/dom.js";
import { f0, f2, isNum, median } from "../core/fmt.js";
import { S, swingFull } from "../core/state.js";
import { fold, tile } from "../ui/card.js";
import { swingsTable } from "../ui/tables.js";
import { addressScatter } from "../ui/views.js";

// ------------------------------------------------------------------ pages
async function pageOverview(main) {
  const all = S.all;
  const withT = all.filter((x) => isNum(x.tempo_ratio));
  const days = [...new Set(all.map((x) => x.day))];
  main.append(
    h("div", { class: "page-head" }, h("div", null, h("h1", null, "Swings"),
      h("p", { class: "lede" }, "Pick a practice day on the left. Each day's swings are numbered in the order you hit them, so Swing 3 is the third clip you filmed that day."))),
    h("div", { class: "grid g4", style: "margin-bottom:16px" },
      tile("Swings logged", all.length, null, `over ${days.length} days`),
      tile("Median tempo", f2(median(withT.map((x) => x.tempo_ratio))), ": 1", "backswing ÷ downswing"),
      tile("Median downswing", f0(median(withT.map((x) => x.downswing_ms))), "ms"),
      tile("Filmed", all.filter((x) => x.video).length, `/ ${all.length}`, "swings with a video")),
  );
  const recent = all.slice(-8).reverse();
  main.append(h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Latest swings"),
    h("a", { href: "#/compare?k=" + recent.slice(0, 5).map((x) => x.session + ":" + x.swing).join(",") }, "Compare the last 5 →")),
    swingsTable(recent, { showDay: true })));
  const pts = all.filter((x) => x.address);
  if (pts.length > 1) main.append(fold("Address at every arming", "loft and roll of the head at setup, every swing",
    () => h("div", null, addressScatter(pts, null, { width: 760, height: 260, noLabels: true, label: (x) => swingFull(x.session, x.swing) }),
      h("p", { class: "muted small", style: "margin:6px 0 0" }, "Click a dot to open the swing."))));
}

export { pageOverview };
