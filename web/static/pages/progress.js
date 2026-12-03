// Progress (#/progress?club=&range=): trends over practice days for one club (or all), against the goals.
// Simple: tempo (and club speed for v2). Standard: + face, strike and a table of days. Full: + every
// Player metric as optional charts. Each chart has a text summary. Compare is reached from here on phones.
import { h, s } from "../core/dom.js";
import { f0, f1, f2, fmtDay, isNum, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S } from "../core/state.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { emptyState } from "../ui/empty.js";
import { evalMetric, onGoal, speedOf, tempoOf } from "../ui/goalrows.js";
import { openGoalsSheet } from "../ui/goalsform.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";

const mean = (a) => (a.length ? a.reduce((p, q) => p + q, 0) / a.length : null);
const clubKey = (c) => String(c || "").toLowerCase().replace(/\s+/g, "");
const shortDay = (d) => { const x = new Date(d + "T12:00"); return isNaN(x) ? d : x.toLocaleDateString(undefined, { month: "short", day: "numeric" }); };
const RANGES = [["7", "7 days"], ["30", "30 days"], ["all", "All"]];

/** Per-day series of one metric: [{day, v, n}] from the day's swings (values via get(x), averaged). */
function series(days, get, agg = mean) {
  return days.map(([day, sw]) => { const v = sw.map(get).filter(isNum); return { day, v: v.length ? agg(v) : null, n: v.length }; }).filter((p) => p.n);
}

/** Trend chart: one dot per practice day, a line through them, the goal band shaded. */
function trendChart(pts, o) {
  const W = 640, H = 190, M = { l: 44, r: 12, t: 12, b: 28 };
  const vals = pts.map((p) => p.v);
  let lo = Math.min(...vals, ...(o.band || [])), hi = Math.max(...vals, ...(o.band || []));
  const pad = (hi - lo) * 0.15 || Math.abs(hi) * 0.1 || 1;
  lo -= pad; hi += pad;
  if (o.zero) lo = Math.min(0, lo);
  if (o.max != null) hi = Math.min(o.max, hi);
  const X = (i) => M.l + (pts.length < 2 ? (W - M.l - M.r) / 2 : (i / (pts.length - 1)) * (W - M.l - M.r));
  const Y = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "trend", role: "img", "aria-label": `${o.label}: ${o.summary}` });
  if (o.band) svg.append(s("rect", { class: "trend-band", x: M.l, width: W - M.l - M.r, y: Y(o.band[1]), height: Math.max(1, Y(o.band[0]) - Y(o.band[1])) }));
  if (o.line != null) svg.append(s("line", { class: "trend-goal", x1: M.l, x2: W - M.r, y1: Y(o.line), y2: Y(o.line) }));
  for (let k = 0; k <= 3; k++) {
    const v = lo + (k / 3) * (hi - lo);
    svg.append(s("line", { class: "trend-grid", x1: M.l, x2: W - M.r, y1: Y(v), y2: Y(v) }));
    svg.append(s("text", { class: "trend-ax", x: M.l - 6, y: Y(v) + 3, "text-anchor": "end" }, o.fmt(v)));
  }
  const step = Math.ceil(pts.length / 8);
  pts.forEach((p, i) => {
    if (!(i % step === 0 || i === pts.length - 1)) return;
    const anchor = pts.length < 2 ? "middle" : i === 0 ? "start" : i === pts.length - 1 ? "end" : "middle";
    svg.append(s("text", { class: "trend-ax", x: X(i) + (anchor === "start" ? -4 : anchor === "end" ? 4 : 0), y: H - 8, "text-anchor": anchor }, shortDay(p.day)));
  });
  svg.append(s("path", { class: "trend-line", d: pts.map((p, i) => (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(p.v).toFixed(1)).join("") }));
  pts.forEach((p, i) => {
    const c = s("circle", { class: "trend-dot", cx: X(i), cy: Y(p.v), r: 4.5 });
    c.append(s("title", null, `${fmtDay(p.day + "T12:00")}: ${o.fmt(p.v)}${o.unit ? " " + o.unit : ""} (${p.n} swing${p.n === 1 ? "" : "s"})`));
    c.addEventListener("click", () => { location.hash = `#/d/${p.day}`; });
    svg.append(c);
  });
  return svg;
}

function chartCard(title, pts, o) {
  if (!pts.length) return null;
  return h("div", { class: "card trend-card" }, h("div", { class: "card-head" }, h("h2", null, title),
    o.tag ? h("span", { class: "est" }, o.tag) : null), trendChart(pts, o), h("p", { class: "trend-sum" }, o.summary));
}

async function pageProgress(main, query) {
  const settings = await getSettings();
  const g = settings.goals;
  const level = getDetail("progress");
  const clubs = new Map();
  for (const x of S.all) if (x.club && !clubs.has(clubKey(x.club))) clubs.set(clubKey(x.club), x.club);
  let club = query.get("club") || "";
  let range = query.get("range") || "all";
  const setQ = (c, r) => { const q = new URLSearchParams(); if (c) q.set("club", c); if (r !== "all") q.set("range", r); location.hash = "#/progress" + (q.toString() ? "?" + q : ""); };

  const cutoff = range === "all" ? "" : new Date(Date.now() - (+range) * 864e5).toISOString().slice(0, 10);
  const sw = S.all.filter((x) => (!club || clubKey(x.club) === club) && (!cutoff || x.day >= cutoff));
  const byDay = new Map();
  for (const x of sw) { if (!byDay.has(x.day)) byDay.set(x.day, []); byDay.get(x.day).push(x); }
  const days = [...byDay.entries()].sort((a, b) => a[0].localeCompare(b[0]));

  const clubSel = h("select", { "aria-label": "Club", onchange: () => setQ(clubSel.value, range) },
    h("option", { value: "" }, "All clubs"), [...clubs].map(([k, v]) => h("option", { value: k, selected: k === club }, v)));
  const rangeSeg = h("div", { class: "seg", role: "radiogroup", "aria-label": "Date range" },
    RANGES.map(([v, l]) => h("button", { class: v === range ? "on" : "", role: "radio", "aria-checked": v === range ? "true" : "false", onclick: () => setQ(club, v) }, l)));
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Progress"),
    h("p", { class: "lede" }, `${days.length} practice day${days.length === 1 ? "" : "s"} · ${sw.length} swing${sw.length === 1 ? "" : "s"}${club ? " · " + clubs.get(club) : ""}`)),
    h("div", { class: "row" }, detailSwitch("progress", () => route()), h("a", { class: "btn", href: "#/compare" }, "Compare swings"))),
    h("div", { class: "row filters" }, clubSel, rangeSeg, h("span", { class: "spacer" }), h("button", { class: "link small", onclick: openGoalsSheet }, "Edit goals")));
  if (!days.length) { main.append(emptyState("No swings in this range", "Pick another club or a longer date range.", null)); return; }

  const v2 = sw.some(isV2);
  const est = (k) => (V2_CHECKED[k] ? null : "estimate");
  const tLo = g.tempo_ratio * (1 - g.tempo_tol_pct / 100), tHi = g.tempo_ratio * (1 + g.tempo_tol_pct / 100);
  const pct = (n, d) => (d ? Math.round((n / d) * 100) : 0);
  const cards = [];
  // tempo
  const tp = series(days, tempoOf);
  const withT = sw.filter((x) => isNum(tempoOf(x)));
  const tOk = withT.filter((x) => evalMetric("tempo", x, { goals: g, day: [] }).st === "good").length;
  cards.push(chartCard("Tempo", tp, { label: "Tempo per practice day", band: [tLo, tHi], fmt: f2, unit: ": 1",
    summary: `Average ${f2(mean(withT.map(tempoOf)))} : 1 against your ${g.tempo_ratio} : 1 goal (±${g.tempo_tol_pct} %); ${tOk} of ${withT.length} swings (${pct(tOk, withT.length)} %) on goal.` }));
  // club speed
  if (v2) {
    const sp = series(days, speedOf);
    const all = sw.map(speedOf).filter(isNum);
    cards.push(chartCard("Club speed", sp, { label: "Club speed per practice day", line: g.speed_target_mph || null, fmt: f1, unit: "mph", tag: est("v2_speed_c_mps"),
      summary: `Average ${f1(mean(all))} mph, best ${f1(Math.max(...all))} mph${g.speed_target_mph ? `; goal ${g.speed_target_mph} mph (dashed)` : ""}.` }));
  }
  if (atLeast(level, "standard") && v2) {
    const fp = series(days, (x) => x.v2_face_deg);
    const withF = sw.filter((x) => isNum(x.v2_face_deg));
    const fOk = withF.filter((x) => Math.abs(x.v2_face_deg) <= g.face_tol_deg).length;
    cards.push(chartCard("Face at impact", fp, { label: "Face at impact per practice day", band: [-g.face_tol_deg, g.face_tol_deg], fmt: sg1, unit: "°", tag: est("v2_face_deg"),
      summary: `+ closed, − open. ${fOk} of ${withF.length} swings (${pct(fOk, withF.length)} %) within ±${g.face_tol_deg}°.` }));
    const bp = series(days, (x) => (x.v2_ball === "yes" ? 100 : x.v2_ball === "no" ? 0 : null));
    const withB = sw.filter((x) => x.v2_ball === "yes" || x.v2_ball === "no");
    cards.push(chartCard("Strike", bp, { label: "Ball strikes per practice day", fmt: f0, unit: "%", zero: true, max: 100, tag: est("v2_ball"),
      summary: `${withB.filter((x) => x.v2_ball === "yes").length} of ${withB.length} swings struck a ball (the rest were air swings).` }));
  }
  if (atLeast(level, "full")) {
    const extra = [
      ["Backswing", (x) => (isV2(x) ? x.v2_backswing_1ms ?? x.backswing_ms : x.backswing_ms), f0, "ms"],
      ["Downswing", (x) => (isV2(x) ? x.v2_downswing_1ms ?? x.downswing_ms : x.downswing_ms), f0, "ms"],
      ["Loft at address", (x) => (x.address ? x.address.loft_deg : x.v2_address_loft_deg), f1, "°"],
      ["Peak rotation rate", (x) => x.peak_rate_dps, f0, "°/s"],
    ];
    if (v2) extra.push(["Shaft lean at impact", (x) => x.v2_shaft_lean_deg, sg1, "°"], ["Dynamic loft", (x) => x.v2_dyn_loft_deg, f1, "°"]);
    for (const [name, get, fmt, unit] of extra) {
      const pts = series(days, get);
      const all = sw.map(get).filter(isNum);
      if (pts.length) cards.push(chartCard(name, pts, { label: `${name} per practice day`, fmt, unit, summary: `Average ${fmt(mean(all))} ${unit}, from ${fmt(Math.min(...all))} to ${fmt(Math.max(...all))} ${unit}.` }));
    }
  }
  main.append(h("div", { class: "grid trend-grid2" }, cards.filter(Boolean)));

  if (atLeast(level, "standard")) {
    const tb = h("tbody");
    for (const [day, x] of [...days].reverse()) {
      const ctx = { goals: g, day: x };
      const t = x.map(tempoOf).filter(isNum), sp = x.map(speedOf).filter(isNum);
      tb.append(h("tr", { class: "click", onclick: () => { location.hash = `#/d/${day}`; } },
        h("td", null, h("b", null, fmtDay(day + "T12:00"))), h("td", { class: "r" }, x.length),
        h("td", { class: "r" }, `${x.filter((y) => isNum(tempoOf(y)) && onGoal(y, ctx)).length}`),
        h("td", { class: "r" }, t.length ? f2(mean(t)) : "–"), v2 ? h("td", { class: "r" }, sp.length ? f1(mean(sp)) : "–") : null));
    }
    main.append(h("div", { class: "card", style: "margin-top:16px" }, h("h2", null, "Practice days"),
      h("div", { class: "tbl-wrap" }, h("table", null, h("thead", null, h("tr", null, h("th", null, "Day"), h("th", { class: "r" }, "Swings"),
        h("th", { class: "r" }, "On goal"), h("th", { class: "r" }, "Tempo"), v2 ? h("th", { class: "r" }, "Speed mph") : null)), tb))));
  }
}

export { pageProgress };
