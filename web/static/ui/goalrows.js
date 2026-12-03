// Goal rows: status icon, name, a small context line (goal or comparison) and the value in the serif.
// METRICS defines every Player metric once: value, unit, format, goal status and context, and the
// V2_CHECKED key that decides the "est" tag.
import { h, s } from "../core/dom.js";
import { f0, f1, f2, isNum, sg1 } from "../core/fmt.js";
import { V2_CHECKED, isV2 } from "./v2.js";

const MPH = 2.23694;
const mean = (a) => (a.length ? a.reduce((p, q) => p + q, 0) / a.length : null);

/** Status icon: "good" (check), "warn" (alert), anything else (dash). */
function statusIcon(st) {
  const svg = s("svg", { viewBox: "0 0 20 20", width: 20, height: 20, class: "st st-" + (st || "none"), "aria-hidden": "true" });
  if (st === "good") svg.append(s("circle", { cx: 10, cy: 10, r: 9 }), s("path", { d: "M6 10.3l2.6 2.6L14.2 7.4" }));
  else if (st === "warn") svg.append(s("circle", { cx: 10, cy: 10, r: 9 }), s("path", { d: "M10 5.6v5.4M10 13.9v.1" }));
  else svg.append(s("path", { d: "M6 10h8" }));
  return h("span", { class: "st-wrap", role: "img", "aria-label": st === "good" ? "within goal" : st === "warn" ? "outside goal" : "no goal" }, svg);
}

const tempoOf = (x) => (isV2(x) ? x.v2_ratio_1ms ?? x.tempo_ratio : x.tempo_ratio);
const speedOf = (x) => (isV2(x) && isNum(x.v2_speed_c_mps) ? x.v2_speed_c_mps * MPH : null);

/** ctx: { goals, day: [swings that day] }. Each metric: name, value(x), fmt, unit, key, status, context. */
const METRICS = {
  speed: { name: "Club speed", v2: true, unit: "mph", key: "v2_speed_c_mps", value: speedOf, fmt: f1,
    status: (v, c) => (c.goals.speed_target_mph && isNum(v) ? (v >= c.goals.speed_target_mph ? "good" : "warn") : null),
    context: (v, c) => { const a = mean(c.day.map(speedOf).filter(isNum)); return [c.goals.speed_target_mph ? `goal ${c.goals.speed_target_mph} mph` : null, isNum(a) ? `day avg ${f1(a)}` : null]; } },
  tempo: { name: "Tempo", unit: ": 1", key: (x) => (isV2(x) ? "v2_ratio_1ms" : null), value: tempoOf, fmt: f2,
    status: (v, c) => (isNum(v) ? (Math.abs(v / c.goals.tempo_ratio - 1) * 100 <= c.goals.tempo_tol_pct ? "good" : "warn") : null),
    context: (v, c) => [`goal ${c.goals.tempo_ratio} : 1 ±${c.goals.tempo_tol_pct} %${c.goals.tempo_confirmed ? "" : " (unconfirmed)"}`] },
  face: { name: "Face at impact", v2: true, unit: "°", key: "v2_face_deg", value: (x) => x.v2_face_deg,
    fmt: (v) => (isNum(v) ? `${f1(Math.abs(v))}` : "–"), suffix: (v) => (isNum(v) ? (Math.abs(v) < 0.05 ? " square" : v > 0 ? " closed" : " open") : ""),
    status: (v, c) => (isNum(v) ? (Math.abs(v) <= c.goals.face_tol_deg ? "good" : "warn") : null),
    context: (v, c) => [`goal ±${c.goals.face_tol_deg}°`] },
  strike: { name: "Strike", v2: true, unit: "", key: "v2_ball", value: (x) => x.v2_ball,
    fmt: (v) => (v === "yes" ? "Ball" : v === "no" ? "Air" : "–"),
    status: (v) => (v === "yes" ? "good" : null),
    context: (v) => [v === "yes" ? "ball struck" : v === "no" ? "air swing" : "not detected"] },
  loft: { name: "Loft at address", v2: true, unit: "°", key: "v2_address_loft_deg", value: (x) => x.v2_address_loft_deg, fmt: f1, context: () => ["face from vertical"] },
  lie: { name: "Lie at address", v2: true, unit: "°", key: "v2_address_lie_deg", value: (x) => x.v2_address_lie_deg, fmt: f1, context: () => ["shaft from level"] },
  shaft_lean: { name: "Shaft lean", v2: true, unit: "°", key: "v2_shaft_lean_deg", value: (x) => x.v2_shaft_lean_deg, fmt: sg1, context: () => ["at impact, + forward"] },
  dyn_loft: { name: "Dynamic loft", v2: true, unit: "°", key: "v2_dyn_loft_deg", value: (x) => x.v2_dyn_loft_deg, fmt: f1, context: () => ["at impact"] },
  dyn_lie: { name: "Dynamic lie", v2: true, unit: "°", key: "v2_dyn_lie_deg", value: (x) => x.v2_dyn_lie_deg, fmt: f1, context: () => ["at impact"] },
  path: { name: "Club path", v2: true, unit: "°", key: "v2_path_deg_experimental", experimental: true, value: (x) => x.v2_path_deg_experimental, fmt: sg1, context: () => ["experimental"] },
  attack: { name: "Attack angle", v2: true, unit: "°", key: "v2_attack_deg_experimental", experimental: true, value: (x) => x.v2_attack_deg_experimental, fmt: sg1, context: () => ["experimental"] },
  backswing: { name: "Backswing", unit: "ms", value: (x) => (isV2(x) ? x.v2_backswing_1ms ?? x.backswing_ms : x.backswing_ms), key: (x) => (isV2(x) ? "v2_backswing_1ms" : null), fmt: f0, context: () => ["takeaway to top"] },
  downswing: { name: "Downswing", unit: "ms", value: (x) => (isV2(x) ? x.v2_downswing_1ms ?? x.downswing_ms : x.downswing_ms), key: (x) => (isV2(x) ? "v2_backswing_1ms" : null), fmt: f0, context: () => ["top to impact"] },
  peak: { name: "Peak rate", unit: "°/s", value: (x) => x.peak_rate_dps, fmt: f0, context: () => ["fastest rotation"] },
};
const V2_DEFAULT_ROWS = ["speed", "tempo", "face", "strike"];
const V1_ROWS = ["tempo", "backswing", "downswing", "peak"];
const V2_CHOICES = ["speed", "tempo", "face", "strike", "loft", "lie", "shaft_lean", "dyn_loft", "dyn_lie", "backswing", "downswing", "path", "attack"];

/** Which rows a swing shows: v2 from the player's choice (settings ui.goal_rows), v1 always the four it has. */
function rowsFor(x, settings) {
  if (!isV2(x)) return V1_ROWS;
  const pick = ((settings && settings.ui && settings.ui.goal_rows) || V2_DEFAULT_ROWS).filter((k) => METRICS[k]);
  return pick.length ? pick : V2_DEFAULT_ROWS;
}

/** One metric's numbers for a swing: {st, value, text, unit, ctx, tag}. */
function evalMetric(k, x, ctx) {
  const m = METRICS[k];
  const v = m.value(x);
  const key = typeof m.key === "function" ? m.key(x) : m.key;
  const st = m.status ? m.status(v, ctx) : null;
  const has = v != null && v !== "" && (typeof v !== "number" || isFinite(v));
  const tag = !has || !isV2(x) || !key ? null : m.experimental ? "experimental" : V2_CHECKED[key] ? null : "est";
  return { k, m, v, has, st: has ? st : null, text: has ? m.fmt(v) : "–", suffix: m.suffix ? m.suffix(v) : "", unit: m.unit, ctx: m.context ? m.context(v, ctx).filter(Boolean) : [], tag };
}

/** A goal row. opts.context: show the context line (Standard and Full). */
function goalRow(k, x, ctx, opts = {}) {
  const e = evalMetric(k, x, ctx);
  return h("div", { class: "grow", "data-metric": k },
    statusIcon(e.st),
    h("div", { class: "grow-name" }, h("span", null, e.m.name),
      opts.context && e.ctx.length ? h("span", { class: "grow-ctx" }, e.ctx.join(" · ")) : null),
    h("div", { class: "grow-val" }, h("span", { class: "serif" }, e.text), e.has && e.unit ? h("small", null, e.unit === ": 1" ? " : 1" : e.unit) : null,
      e.suffix ? h("small", null, e.suffix) : null,
      e.tag ? h("span", { class: "est" + (e.tag === "experimental" ? " exp" : ""), title: e.tag === "est" ? "estimate: not yet checked against a reference" : "experimental: sign and scale unchecked" }, e.tag) : null));
}

/** True when every goal-backed row of the swing is within its goal (tempo, face). */
function onGoal(x, ctx) {
  const st = ["tempo", ...(isV2(x) ? ["face"] : [])].map((k) => evalMetric(k, x, ctx).st);
  return st.every((v) => v === "good");
}

export { METRICS, V1_ROWS, V2_CHOICES, V2_DEFAULT_ROWS, evalMetric, goalRow, onGoal, rowsFor, speedOf, statusIcon, tempoOf };
