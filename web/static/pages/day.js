// Day page (#/d/<day>): one practice day in Player style: the day against the goals and its swings.
// Full detail adds the overlay of every swing's rotation curve and the head at setup. The session
// files the day was recorded in are listed at the bottom (each opens its Lab session page).
import { h } from "../core/dom.js";
import { clock, fmtDay, isNum } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, dayOfSession } from "../core/state.js";
import { fold } from "../ui/card.js";
import { dayGoalsCard, swingList } from "../ui/daycards.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { emptyState } from "../ui/empty.js";
import { onGoal, tempoOf } from "../ui/goalrows.js";
import { overlayChart, setupAverage } from "../ui/tables.js";

async function pageDay(main, day) {
  const settings = await getSettings();
  const sw = S.all.filter((x) => x.day === day);
  const parts = S.sessions.filter((x) => dayOfSession(x) === day).reverse();
  if (!sw.length && !parts.length) { main.append(emptyState("Nothing recorded on this day", null, "See all practice days", "#/swings")); return; }
  const level = getDetail("day");
  const ctx = { goals: settings.goals, day: sw };
  const clubs = [...new Set(parts.map((x) => x.club).filter(Boolean))];
  const nGoal = sw.filter((x) => isNum(tempoOf(x)) && onGoal(x, ctx)).length;
  main.append(h("div", { class: "page-head" }, h("div", null,
    h("div", { class: "crumbs" }, h("a", { href: "#/swings" }, "Swings"), " / ", fmtDay(day + "T12:00")),
    h("h1", null, fmtDay(day + "T12:00")),
    h("p", { class: "lede" }, [clubs.join(", "), sw.length ? `${sw.length} swing${sw.length === 1 ? "" : "s"}` : "static tests only",
      sw.length ? `${nGoal} on goal` : null, sw.length ? `${clock(sw[0].time)} – ${clock(sw[sw.length - 1].time)}` : null].filter(Boolean).join(" · "))),
    h("div", { class: "row" }, detailSwitch("day", () => route()),
      sw.length ? h("a", { class: "btn", href: "#/compare?k=" + sw.slice(0, 8).map((x) => x.session + ":" + x.swing).join(",") }, "Compare") : null)));
  if (sw.length) {
    main.append(h("div", { class: "grid day-grid" },
      h("div", { class: "card slist-card" }, h("div", { class: "card-head" }, h("h2", null, "Swings"), h("span", { class: "muted small" }, "in the order you hit them")),
        swingList(sw, ctx, level, { oldestFirst: true })),
      dayGoalsCard(sw, ctx, level, "THE DAY VS GOALS")));
    if (atLeast(level, "full")) {
      main.append(fold("Every swing, lined up at impact", "rotation rate overlay", () => overlayChart(sw)));
      const su = setupAverage(sw);
      if (su) main.append(fold("Head at setup", su.sub, su.build));
    }
  }
  main.append(h("p", { class: "muted small day-files" }, `Recorded in ${parts.length} session file${parts.length === 1 ? "" : "s"}: `,
    parts.map((p, i) => [i ? ", " : "", h("a", { href: `#/s/${p.name}` }, p.name)])));
}

export { pageDay };
