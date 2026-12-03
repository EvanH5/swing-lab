// A practice day in Player style, shared by Today and the day page: the day against the goals
// (rows + a small trend line) and the day's swings as a simple list. Detail levels add columns.
import { h, s } from "../core/dom.js";
import { clock, f1, f2, isNum, sg1 } from "../core/fmt.js";
import { swingHref } from "../core/state.js";
import { camIcon } from "./card.js";
import { atLeast } from "./detail.js";
import { evalMetric, onGoal, speedOf, statusIcon, tempoOf } from "./goalrows.js";
import { openGoalsSheet } from "./goalsform.js";
import { V2_CHECKED, isV2 } from "./v2.js";

const mean = (a) => (a.length ? a.reduce((p, q) => p + q, 0) / a.length : null);

/** A small trend line: values per swing, with the goal band when there is one. */
function sparkline(vals, band, label) {
  const W = 280, H = 44, P = 4;
  const v = vals.filter(isNum);
  if (v.length < 2) return null;
  let lo = Math.min(...v, ...(band || [])), hi = Math.max(...v, ...(band || []));
  if (hi - lo < 1e-6) { lo -= 1; hi += 1; }
  const X = (i) => P + (i / (vals.length - 1)) * (W - 2 * P), Y = (y) => H - P - ((y - lo) / (hi - lo)) * (H - 2 * P);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "spark", role: "img", "aria-label": label });
  if (band) svg.append(s("rect", { x: 0, y: Y(band[1]), width: W, height: Math.max(1, Y(band[0]) - Y(band[1])), class: "spark-band" }));
  let d = "";
  vals.forEach((y, i) => { if (isNum(y)) d += (d ? "L" : "M") + X(i).toFixed(1) + " " + Y(y).toFixed(1); });
  svg.append(s("path", { d, class: "spark-line" }));
  vals.forEach((y, i) => { if (isNum(y)) svg.append(s("circle", { cx: X(i), cy: Y(y), r: 2.4, class: "spark-dot" })); });
  return svg;
}

/** "Today vs goals" card: tempo on goal, average speed, face within goal (v2), and the trend line. */
function dayGoalsCard(sw, ctx, level, title) {
  const g = ctx.goals;
  const v2 = sw.some(isV2);
  const n = (pred) => sw.filter(pred).length;
  const withT = sw.filter((x) => isNum(tempoOf(x)));
  const tempoOk = n((x) => evalMetric("tempo", x, ctx).st === "good");
  const sumRow = (st, name, ctxText, val, unit) => h("div", { class: "grow" }, statusIcon(st),
    h("div", { class: "grow-name" }, h("span", null, name), ctxText && atLeast(level, "standard") ? h("span", { class: "grow-ctx" }, ctxText) : null),
    h("div", { class: "grow-val" }, h("span", { class: "serif" }, val), unit ? h("small", null, unit) : null));
  const rows = [sumRow(tempoOk === withT.length && withT.length ? "good" : tempoOk ? "warn" : null, "Tempo on goal",
    `goal ${g.tempo_ratio} : 1 ±${g.tempo_tol_pct} %`, `${tempoOk}`, ` / ${withT.length}`)];
  if (v2) {
    const sp = sw.map(speedOf).filter(isNum);
    rows.push(sumRow(g.speed_target_mph && sp.length ? (mean(sp) >= g.speed_target_mph ? "good" : "warn") : null, "Average speed",
      g.speed_target_mph ? `goal ${g.speed_target_mph} mph · best ${f1(Math.max(...sp))}` : sp.length ? `best ${f1(Math.max(...sp))}` : null, sp.length ? f1(mean(sp)) : "–", sp.length ? "mph" : ""));
    const withF = sw.filter((x) => isNum(x.v2_face_deg));
    const faceOk = n((x) => evalMetric("face", x, ctx).st === "good");
    rows.push(sumRow(withF.length ? (faceOk === withF.length ? "good" : "warn") : null, `Face within ${g.face_tol_deg}°`, "at impact", `${faceOk}`, ` / ${withF.length}`));
  }
  const std = atLeast(level, "standard");
  return h("div", { class: "card" },
    h("div", { class: "card-head" }, h("div", { class: "overline" }, title), h("button", { class: "link small", onclick: openGoalsSheet }, "Edit goals")),
    h("div", { class: "grows" }, rows),
    std ? (v2
      ? sparkline(sw.map(speedOf), g.speed_target_mph ? [g.speed_target_mph, g.speed_target_mph * 1.15] : null, "Club speed per swing")
      : sparkline(sw.map(tempoOf), [g.tempo_ratio * (1 - g.tempo_tol_pct / 100), g.tempo_ratio * (1 + g.tempo_tol_pct / 100)], "Tempo per swing")) : null,
    std && sw.length > 1 ? h("div", { class: "spark-cap" }, v2 ? "club speed per swing" : "tempo per swing, goal band shaded") : null,
    v2 && !V2_CHECKED.v2_speed_c_mps ? h("p", { class: "muted small", style: "margin:8px 0 0" }, "v2 numbers are estimates until a reference session checks them.") : null);
}

/** The day's swings, newest first: status icon, name, time; Standard adds speed and tempo, Full face and strike. */
function swingList(sw, ctx, level, opts = {}) {
  const v2 = sw.some(isV2);
  const showSp = v2 && atLeast(level, "standard"), showT = atLeast(level, "standard"), full = atLeast(level, "full");
  const head = h("div", { class: "slist-row slist-head", "aria-hidden": "true" }, h("span"), h("span", null, "Swing"), h("span", null, "Time"),
    showSp ? h("span", { class: "r" }, "Speed") : null, showT ? h("span", { class: "r" }, "Tempo") : null,
    full && v2 ? h("span", { class: "r" }, "Face") : null, full && v2 ? h("span", { class: "r" }, "Strike") : null, h("span"));
  const cols = ["24px", "minmax(0,1fr)", "auto", showSp ? "64px" : null, showT ? "56px" : null, full && v2 ? "60px" : null, full && v2 ? "52px" : null, "22px"].filter(Boolean).join(" ");
  const list = h("div", { class: "slist", style: `--cols:${cols}` }, head);
  for (const x of opts.oldestFirst ? sw : [...sw].reverse()) {
    const st = isNum(tempoOf(x)) ? (onGoal(x, ctx) ? "good" : "warn") : null;
    list.append(h("a", { class: "slist-row", href: swingHref(x.session, x.swing), "aria-label": `Swing ${x.day_n}, ${clock(x.time)}${st === "good" ? ", on goal" : st === "warn" ? ", off goal" : ""}` },
      statusIcon(st), h("span", { class: "nm" }, `Swing ${x.day_n}`), h("span", { class: "tm" }, clock(x.time)),
      showSp ? h("span", { class: "r num" }, isNum(speedOf(x)) ? f1(speedOf(x)) : "–") : null,
      showT ? h("span", { class: "r num" }, isNum(tempoOf(x)) ? f2(tempoOf(x)) : "–") : null,
      full && v2 ? h("span", { class: "r num" }, isNum(x.v2_face_deg) ? sg1(x.v2_face_deg) + "°" : "–") : null,
      full && v2 ? h("span", { class: "r" }, x.v2_ball === "yes" ? "ball" : x.v2_ball === "no" ? "air" : "–") : null,
      h("span", { class: "vd" }, x.video ? camIcon() : "")));
  }
  return list;
}

export { dayGoalsCard, sparkline, swingList };
