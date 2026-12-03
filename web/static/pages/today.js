// Today: the latest practice day. Header with the day's count and Start recording; the last swing
// (verdict + its key rows) and the day against the goals; then the day's swings as a simple list.
// (The live view while recording arrives with phase 3.)
import { api } from "../core/api.js";
import { h, s } from "../core/dom.js";
import { clock, f1, f2, fmtDay, isNum, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, swingHref } from "../core/state.js";
import { verdict } from "../tips.js";
import { camIcon } from "../ui/card.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { emptyState } from "../ui/empty.js";
import { evalMetric, goalRow, onGoal, speedOf, statusIcon, tempoOf } from "../ui/goalrows.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";
import { dayGoalsCard, swingList } from "../ui/daycards.js";
import { pageLive, startRecordingSheet } from "./live.js";

const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

async function pageToday(main) {
  const st = await api("/api/record/status").catch(() => null);
  if (st && st.active) return pageLive(main, st);     // while recording: the live view
  const settings = await getSettings();
  const g = settings.goals;
  const last = S.all.length ? S.all[S.all.length - 1] : null;
  if (!last) {
    main.append(emptyState("Start your first session", "Arm the club, swing, and each swing shows up here with its tempo and a replay.", "Start recording", null, startRecordingSheet));
    return;
  }
  const day = last.day;
  const sw = S.all.filter((x) => x.day === day);
  const level = getDetail("today");
  const ctx = { goals: g, day: sw };
  const v2 = sw.some(isV2);
  const clubs = [...new Set(sw.map((x) => x.club).filter(Boolean))];
  const nGoal = sw.filter((x) => onGoal(x, ctx)).length;
  const isToday = day === todayIso();

  main.append(h("div", { class: "page-head today-head" },
    h("div", null, h("h1", null, isToday ? "Today's practice" : "Last practice"),
      h("p", { class: "lede" }, [isToday ? null : fmtDay(day + "T12:00"), clubs.join(", "), `${sw.length} swing${sw.length === 1 ? "" : "s"}`, `${nGoal} on goal`].filter(Boolean).join(" · "))),
    h("div", { class: "row" }, detailSwitch("today", () => route()), h("button", { class: "primary", onclick: startRecordingSheet }, h("span", { class: "rec-ico", "aria-hidden": "true" }), "Start recording"))));

  // last swing
  const tip = verdict(last, { goals: g, day: sw, checked: (k) => !!V2_CHECKED[k] });
  const lastRows = isV2(last) ? ["speed", "tempo"] : ["tempo", "backswing"];
  const lastCard = h("a", { class: "card link-card", href: swingHref(last.session, last.swing) },
    h("div", { class: "overline" }, `LAST SWING · #${last.day_n}`, h("span", { class: "muted" }, ` · ${clock(last.time)}`)),
    h("p", { class: "verdict" }, tip.verdict, tip.estimate ? h("span", { class: "est" }, "estimate") : null),
    h("div", { class: "grows" }, lastRows.map((k) => goalRow(k, last, ctx, { context: atLeast(level, "standard") }))),
    h("div", { class: "more" }, "Open swing →"));

  main.append(h("div", { class: "grid g2e today-cards" }, lastCard, dayGoalsCard(sw, ctx, level, isToday ? "TODAY VS GOALS" : "THAT DAY VS GOALS")));
  main.append(h("div", { class: "card slist-card" }, h("div", { class: "card-head" }, h("h2", null, "Swings"),
    h("a", { class: "small", href: `#/d/${day}` }, "Day page →")), swingList(sw, ctx, level)));
}

export { pageToday };
