// Swings page: practice days, newest first, each with its swings numbered through the day.
import { h } from "../core/dom.js";
import { clock, f2, fileName, fmtDay, isNum } from "../core/fmt.js";
import { S, dayHref, dayOfSession, skey, swingHref } from "../core/state.js";
import { camIcon } from "../ui/card.js";
import { getSettings } from "../core/settings.js";
import { onGoal, speedOf, statusIcon, tempoOf } from "../ui/goalrows.js";
import { isV2 } from "../ui/v2.js";
import { f1 } from "../core/fmt.js";
import { emptyState } from "../ui/empty.js";

// Practice days, newest first; each opens to its swings (Swing 1, 2, 3… numbered across the whole day,
// with the time of day, the tempo ratio and a camera when filmed).
function daysList(active = {}, goals = null) {
  const days = new Map();
  for (const x of S.all) { if (!days.has(x.day)) days.set(x.day, []); days.get(x.day).push(x); }
  for (const x of S.sessions) if (x.n_statics && !days.has(dayOfSession(x))) days.set(dayOfSession(x), []);
  const order = [...days.keys()].sort().reverse();
  if (active.day) S.openDays.add(active.day);
  else if (!S.openDays.size && order.length) S.openDays.add(order[0]);
  const list = h("div", { class: "days" });
  for (const d of order) {
    const sw = days.get(d);
    const nv = sw.filter((x) => x.video).length;
    const clubs = [...new Set(S.sessions.filter((x) => dayOfSession(x) === d).map((x) => x.club).filter(Boolean))];
    const ctx = goals ? { goals, day: sw } : null;
    const nGoal = ctx ? sw.filter((x) => isNum(tempoOf(x)) && onGoal(x, ctx)).length : null;
    const det = h("details", { class: "dayg" + (active.day === d && !active.key ? " on" : "") });
    det.open = S.openDays.has(d);
    det.addEventListener("toggle", () => { det.open ? S.openDays.add(d) : S.openDays.delete(d); });
    det.append(h("summary", null,
      h("span", { class: "dname" }, fmtDay(d + "T12:00")),
      h("span", { class: "dmeta" }, sw.length ? `${sw.length} swing${sw.length > 1 ? "s" : ""}` : "static tests only",
        nGoal != null && sw.length ? ` · ${nGoal} on goal` : "", nv ? h("span", { class: "vidn" }, " · ", camIcon(), ` ${nv}`) : "", clubs.length ? " · " + clubs.join(", ") : ""),
      h("a", { href: dayHref(d), class: "dopen", onclick: (e) => e.stopPropagation() }, "Open day →")));
    for (const x of sw) {
      const k = skey(x.session, x.swing);
      const st = ctx && isNum(tempoOf(x)) ? (onGoal(x, ctx) ? "good" : "warn") : null;
      det.append(h("a", { class: "swrow" + (active.key === k ? " on" : ""), href: swingHref(x.session, x.swing), title: `${x.session}, swing ${x.swing}` },
        h("span", { class: "nm" }, statusIcon(st), `Swing ${x.day_n}`, isV2(x) && isNum(speedOf(x)) ? h("span", { class: "muted small" }, ` · ${f1(speedOf(x))} mph`) : null),
        h("span", { class: "tm" }, clock(x.time)),
        h("span", { class: "rt" }, isNum(tempoOf(x)) ? f2(tempoOf(x)) : "–"),
        h("span", { class: "vd" }, x.video ? camIcon(fileName(x.video)) : "")));
    }
    list.append(det);
  }
  return { el: list, n: order.length };
}

async function pageSwings(main) {
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Swings"),
    h("p", { class: "lede" }, "Every practice day, newest first. Swings are numbered in the order you hit them that day, so Swing 3 is the third clip you filmed."))));
  const d = daysList({}, (await getSettings()).goals);
  if (!d.n) { main.append(emptyState("No swings yet", "Record a session and your swings appear here, one practice day at a time.", "Start your first session", "#/lab/record")); return; }
  main.append(h("div", { class: "card days-card" }, d.el));
}

export { daysList, pageSwings };
