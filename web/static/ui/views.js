// Drawings of the club at address (loft from the toe, roll from the front), the tempo bar and the health card.
import { $, h, s } from "../core/dom.js";
import { f0, f1, f2, isNum, mean, rollWord, sg1, sg2 } from "../core/fmt.js";
import { info, swingFull } from "../core/state.js";
import { niceTicks } from "./chart.js";

// ------------------------------------------------------------------ setup (address) visuals
function toeView(loft, ghostLoft) {
  const W = 200, H = 150, gy = 124, le = [132, gy];
  const shape = (L) => {
    const r = (L * Math.PI) / 180, F = 66;
    const top = [le[0] - F * Math.sin(r), gy - F * Math.cos(r)];
    const back = Math.min(top[0] - 10, le[0] - 64);
    const pts = [le, top, [top[0] - 8, top[1] + 5], [back - 2, gy - 24], [back + 4, gy - 4], [back + 12, gy]];
    return { top, d: "M" + pts.map((p) => p.map((v) => v.toFixed(1)).join(" ")).join(" L") + " Q " + (le[0] - 20) + " " + (gy + 2) + " " + le[0] + " " + gy + " Z" };
  };
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Loft ${f1(loft)} degrees` });
  svg.append(s("line", { class: "ground", x1: 10, x2: W - 10, y1: gy, y2: gy }));
  if (isNum(ghostLoft)) svg.append(s("path", { class: "ghost", d: shape(ghostLoft).d }));
  if (!isNum(loft)) return svg;
  const sh = shape(loft);
  svg.append(s("path", { class: "head", d: sh.d }));
  svg.append(s("line", { class: "face", x1: le[0], y1: le[1], x2: sh.top[0], y2: sh.top[1] }));
  svg.append(s("line", { class: "ref", x1: le[0], y1: gy, x2: le[0], y2: 30 }));
  const R = 34, r = (loft * Math.PI) / 180;
  const a = [le[0], gy - R], b = [le[0] - R * Math.sin(r), gy - R * Math.cos(r)];
  svg.append(s("path", { class: "arc", d: `M${a[0]} ${a[1]} A${R} ${R} 0 0 0 ${b[0].toFixed(1)} ${b[1].toFixed(1)}` }));
  const mid = r / 2;
  svg.append(s("text", { x: le[0] - (R + 14) * Math.sin(mid), y: gy - (R + 10) * Math.cos(mid), "text-anchor": "middle", style: "fill:var(--accent);font-weight:700;font-size:11px" }, f1(loft) + "°"));
  svg.append(s("text", { x: W - 12, y: gy + 16, "text-anchor": "end" }, "target →"));
  svg.append(s("text", { x: 12, y: gy + 16 }, "seen from the toe"));
  return svg;
}

function faceView(roll, ghostRoll) {
  const W = 200, H = 150, gy = 112, cx = 96;
  const HEAD = "M -40 0 L 36 0 Q 46 0 46 -10 L 45 -24 Q 18 -30 -30 -45 Q -58 -54 -67 -36 Q -72 -14 -58 -4 Q -50 0 -40 0 Z";
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Roll ${f1(roll)} degrees` });
  svg.append(s("line", { class: "ground", x1: 10, x2: W - 10, y1: gy, y2: gy }));
  if (isNum(ghostRoll)) svg.append(s("path", { class: "ghost", d: HEAD, transform: `translate(${cx} ${gy}) rotate(${-ghostRoll})` }));
  if (!isNum(roll)) return svg;
  const g = s("g", { transform: `translate(${cx} ${gy}) rotate(${-roll})` });
  g.append(s("line", { class: "shaft", x1: 44, y1: -20, x2: 62, y2: -58 }));
  g.append(s("line", { class: "shaft", x1: 62, y1: -58, x2: 76, y2: -88, style: "stroke-width:2;opacity:.6" }));
  g.append(s("path", { class: "head", d: HEAD }));
  for (const y of [-7, -13, -19, -25, -31]) {
    const xl = -58 + Math.max(0, (-y - 20) * 0.2), xr = 34 - Math.max(0, (-y - 16) * 0.9);
    g.append(s("line", { class: "groove", x1: xl, x2: xr, y1: y, y2: y }));
  }
  g.append(s("line", { class: "face", x1: -60, x2: 60, y1: 0, y2: 0, style: "stroke-width:1.5;stroke-dasharray:5 3" }));
  svg.append(g);
  svg.append(s("text", { x: 22, y: gy + 16 }, "toe"));
  svg.append(s("text", { x: 170, y: gy + 16, "text-anchor": "end" }, "heel"));
  svg.append(s("text", { x: 12, y: 16 }, "seen from the target"));
  return svg;
}

function setupCard(sw, sessionSwings, moveG) {
  const a = sw.address;
  const card = h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "Head at setup"),
    h("span", { class: "muted small" }, "from address gravity, calibrated")));
  if (!a) { card.append(h("p", { class: "muted" }, "No address gravity for this swing.")); return card; }
  const others = (sessionSwings || []).filter((x) => x.address);
  const avgLoft = others.length > 1 ? mean(others.map((x) => x.address.loft_deg)) : null;
  const avgRoll = others.length > 1 ? mean(others.map((x) => x.address.roll_deg)) : null;
  card.append(h("div", { class: "setup" },
    h("figure", null, toeView(a.loft_deg, avgLoft), h("figcaption", null, h("b", null, f1(a.loft_deg) + "°"), "loft (face from vertical)")),
    h("figure", null, faceView(a.roll_deg, avgRoll), h("figcaption", null, h("b", null, f1(Math.abs(a.roll_deg)) + "° " + rollWord(a.roll_deg)), "roll (heel ↔ toe), to scale")),
  ));
  const bits = [];
  if (avgLoft != null) bits.push(h("span", null, "Dashed outline = this session's average (", f1(avgLoft), "° loft, ", sg1(avgRoll), "° roll). "));
  bits.push(h("span", null, "Gravity (g): X ", sg2(a.x_g), " · Y ", sg2(a.y_g), " · Z ", sg2(a.z_g), " (Z re-solved from |g| = 1)."));
  card.append(h("p", { class: "muted small", style: "margin:10px 0 0" }, bits));
  if (isNum(sw.address_change_g)) {
    const big = sw.address_change_g > moveG;
    card.append(h("div", { class: "note " + (big ? "warn" : ""), style: "margin-top:10px" },
      `Changed ${sw.address_change_g.toFixed(3)} g on X/Y since the previous arming`,
      big ? ` (more than ${moveG} g: the club was held differently, or the board moved).` : " (steady)."));
  }
  if (others.length > 1) card.append(h("div", { style: "margin-top:12px" }, h("h3", { style: "margin-bottom:6px" }, "Every arming this session"), addressScatter(others, sw)));
  return card;
}

function addressScatter(swings, current, opts = {}) {
  const W = opts.width || 360, H = opts.height || 180, M = { l: 40, r: 10, t: 10, b: 30 };
  const xs = swings.map((x) => x.address.roll_deg), ys = swings.map((x) => x.address.loft_deg);
  const pad = 1.5;
  let x0 = Math.min(...xs) - pad, x1 = Math.max(...xs) + pad, y0 = Math.min(...ys) - pad, y1 = Math.max(...ys) + pad;
  if (x1 - x0 < 6) { const c = (x0 + x1) / 2; x0 = c - 3; x1 = c + 3; }
  if (y1 - y0 < 6) { const c = (y0 + y1) / 2; y0 = c - 3; y1 = c + 3; }
  const X = (v) => M.l + ((v - x0) / (x1 - x0)) * (W - M.l - M.r);
  const Y = (v) => H - M.b - ((v - y0) / (y1 - y0)) * (H - M.t - M.b);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, style: `width:100%;max-width:${W}px;height:auto;display:block` });
  const g = s("g", { class: "axis" });
  for (const v of niceTicks(x0, x1, 5)) { g.append(s("line", { class: "gridl", x1: X(v), x2: X(v), y1: M.t, y2: H - M.b })); g.append(s("text", { x: X(v), y: H - M.b + 14, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, sg1(v))); }
  for (const v of niceTicks(y0, y1, 4)) { g.append(s("line", { class: "gridl", x1: M.l, x2: W - M.r, y1: Y(v), y2: Y(v) })); g.append(s("text", { x: M.l - 6, y: Y(v) + 3, "text-anchor": "end", style: "fill:var(--muted);font-size:10px" }, f0(v))); }
  g.append(s("text", { x: (M.l + W - M.r) / 2, y: H - 3, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, "roll °  (− toe up · + heel up)"));
  g.append(s("text", { x: 10, y: (M.t + H - M.b) / 2, transform: `rotate(-90 10 ${(M.t + H - M.b) / 2})`, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, "loft °"));
  svg.append(g);
  for (const x of swings) {
    const on = current && x.session === current.session && x.swing === current.swing;
    const c = s("circle", { cx: X(x.address.roll_deg), cy: Y(x.address.loft_deg), r: on ? 6 : 4.5,
      style: on ? "fill:var(--accent);stroke:var(--panel);stroke-width:2" : "fill:var(--muted);opacity:.55", cursor: "pointer" });
    c.append(s("title", null, `${swingFull(x.session, x.swing)}: loft ${f1(x.address.loft_deg)}°, roll ${sg1(x.address.roll_deg)}°`));
    c.addEventListener("click", () => { location.hash = `#/s/${x.session}/${x.swing}`; });
    svg.append(c);
    if (!opts.noLabels) svg.append(s("text", { x: X(x.address.roll_deg) + 7, y: Y(x.address.loft_deg) + 3, style: "fill:var(--muted);font-size:9px" }, opts.label ? opts.label(x) : (info(x.session, x.swing) || { day_n: x.swing }).day_n));
  }
  return svg;
}

function tempoCard(sw) {
  const card = h("div", { class: "card" }, h("h2", null, "Tempo"));
  if (!isNum(sw.tempo_ratio)) {
    card.append(h("div", { class: "note warn" }, "Tempo not found: ", sw.tempo_note || "no reason given by the sketch"));
    return card;
  }
  const b = sw.backswing_ms, d = sw.downswing_ms;
  card.append(
    h("div", { class: "tempo-bar" },
      h("div", { class: "b", style: `flex:${b}` }, `backswing ${f0(b)} ms`),
      h("div", { class: "d", style: `flex:${d}` }, `down ${f0(d)}`)),
    h("p", { class: "muted small", style: "margin:10px 0 0" },
      `Ratio ${f2(sw.tempo_ratio)} : 1 (backswing ÷ downswing). Takeaway is the sketch's rule: last time the rate was under ${f0(sw.cfg_start_dps ?? 20)} °/s before the backswing. Checked against face-on video it lands within a few tens of ms of the clubhead's first visible move; see Video vs sensor.`),
  );
  return card;
}

function healthCard(sw) {
  const card = h("div", { class: "card" }, h("h2", null, "Sensor health"));
  const mx = sw.max_axis_dps, pct = isNum(mx) ? mx / 2000 : null;
  const cls = sw.gyro_clip_samples > 0 || pct >= 0.95 ? "bad" : pct >= 0.8 ? "warn" : "";
  const rowEl = (label, val, tagEl, gauge) => h("div", { class: "hrow" }, h("span", null, label), h("span", null, val, " ", tagEl || ""), gauge || null);
  card.append(
    rowEl("Largest gyro axis", f0(mx) + " °/s", isNum(pct) ? h("span", { class: "tag " + (cls || "good") }, `${f0((1 - pct) * 100)}% headroom`) : null,
      isNum(pct) ? h("div", { class: "gauge" }, h("span", { class: cls, style: `width:${Math.min(100, pct * 100)}%` })) : null),
    rowEl("Gyro clip samples", f0(sw.gyro_clip_samples), h("span", { class: "tag " + (sw.gyro_clip_samples > 0 ? "bad" : "good") }, sw.gyro_clip_samples > 0 ? "clipped" : "none")),
    rowEl("Accel peak / clip samples", `${f1(sw.accel_peak_g)} g · ${f0(sw.accel_clip_samples)}`, sw.accel_clip_samples > 0 ? h("span", { class: "tag warn", title: "±16 g range; known to clip on every swing" }, "clips (±16 g)") : h("span", { class: "tag good" }, "none")),
    rowEl("I²C failures", f0(sw.i2c_read_failures), h("span", { class: "tag " + (sw.i2c_read_failures > 0 ? "bad" : "good") }, sw.i2c_read_failures > 0 ? "check wiring" : "ok")),
    rowEl("Timing overruns", f0(sw.timing_overruns), h("span", { class: "tag " + (sw.timing_overruns > 0 ? "warn" : "good") }, sw.timing_overruns > 0 ? "late samples" : "ok")),
    rowEl("Axes max (x / y / z)", `${f0(sw.max_abs_gyro_dps_x)} / ${f0(sw.max_abs_gyro_dps_y)} / ${f0(sw.max_abs_gyro_dps_z)} °/s`),
    rowEl("Gyro bias at arming", `${f2(sw.gyro_bias_dps_x)} / ${f2(sw.gyro_bias_dps_y)} / ${f2(sw.gyro_bias_dps_z)} °/s`),
  );
  return card;
}

export { addressScatter, faceView, healthCard, setupCard, tempoCard, toeView };
