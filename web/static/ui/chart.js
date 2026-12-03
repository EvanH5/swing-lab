// Rotation-rate chart: draws the curve with the swing phases shaded and the takeaway, top and peak marked.
import { $, h, s } from "../core/dom.js";
import { f0, isNum } from "../core/fmt.js";
import { S } from "../core/state.js";

const PHASES = [
  { key: "addr", name: "Address", fill: "--addr", ink: "--muted" },
  { key: "back", name: "Backswing", fill: "--back", ink: "--back-ink" },
  { key: "down", name: "Downswing", fill: "--down", ink: "--down-ink" },
  { key: "follow", name: "Follow-through", fill: "--follow", ink: "--muted" },
];
const PALETTE = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `var(--c${i})`);

function peakOf(sw, pts) {
  if (isNum(sw.tempo_peak_ms)) return sw.tempo_peak_ms;
  if (!pts || !pts.length) return 0;
  return pts.reduce((a, b) => (b[1] > a[1] ? b : a))[0];
}
function rateAt(pts, t) {
  if (!pts.length) return null;
  let lo = 0, hi = pts.length - 1;
  if (t <= pts[0][0]) return pts[0][1];
  if (t >= pts[hi][0]) return pts[hi][1];
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (pts[m][0] <= t) lo = m; else hi = m; }
  const [t0, v0] = pts[lo], [t1, v1] = pts[hi];
  if (t1 - t0 > 20) return null;   // serial drop-out gap
  return v0 + (v1 - v0) * (t - t0) / (t1 - t0);
}
function phaseAt(sw, t) {
  if (!isNum(sw.tempo_start_ms)) return null;
  if (t < sw.tempo_start_ms) return PHASES[0];
  if (t < sw.tempo_top_ms) return PHASES[1];
  if (t < sw.tempo_peak_ms) return PHASES[2];
  return PHASES[3];
}

// ------------------------------------------------------------------ chart
function niceTicks(lo, hi, count = 6) {
  const span = hi - lo;
  if (!(span > 0)) return [lo];
  const raw = span / count, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((st) => st >= raw) || raw;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
  return out;
}

/**
 * makeChart(el, cfg) - SVG line chart that redraws on resize.
 * cfg: height, x:[a,b], y:[a,b], series:[{pts:[[x,y]], color, width, dash, opacity}],
 *      bands:[{x0,x1,fill}], markers:[{x,label,color,dash,row}], xLabel, yLabel,
 *      onScrub(x), cursorSeries (index of the series the cursor dot follows)
 */
function makeChart(el, cfg) {
  const wrap = h("div", { class: "chart" });
  el.append(wrap);
  const H = cfg.height || 300;
  const hasTopLabels = (cfg.markers || []).some((m) => !m.row);
  const M = { l: 50, r: 14, t: hasTopLabels ? 24 : 10, b: 36 };
  let W = 0, cursor = null, X, Y, cursorG;

  function draw() {
    W = Math.max(280, wrap.clientWidth || 600);
    const [x0, x1] = cfg.x, [y0, y1] = cfg.y;
    const pw = W - M.l - M.r, ph = H - M.t - M.b;
    X = (v) => M.l + ((v - x0) / (x1 - x0)) * pw;
    Y = (v) => M.t + ph - ((v - y0) / (y1 - y0)) * ph;
    const svg = s("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}` });
    const clipId = "c" + Math.random().toString(36).slice(2);
    svg.append(s("defs", null, s("clipPath", { id: clipId }, s("rect", { x: M.l, y: M.t, width: pw, height: ph }))));
    const plot = s("g", { "clip-path": `url(#${clipId})` });
    for (const b of cfg.bands || []) {
      const a = Math.max(X(b.x0), M.l), z = Math.min(X(b.x1), M.l + pw);
      if (z > a) plot.append(s("rect", { x: a, y: M.t, width: z - a, height: ph, style: `fill:var(${b.fill})` }));
    }
    // grid + axes
    const g = s("g", { class: "axis" });
    for (const v of niceTicks(y0, y1, Math.max(3, Math.round(ph / 55)))) {
      g.append(s("line", { class: "gridl", x1: M.l, x2: M.l + pw, y1: Y(v), y2: Y(v) }));
      g.append(s("text", { x: M.l - 8, y: Y(v) + 4, "text-anchor": "end" }, f0(v)));
    }
    for (const v of niceTicks(x0, x1, Math.max(3, Math.round(pw / 90)))) {
      g.append(s("line", { x1: X(v), x2: X(v), y1: M.t + ph, y2: M.t + ph + 4 }));
      g.append(s("text", { x: X(v), y: M.t + ph + 16, "text-anchor": "middle" }, cfg.xFmt ? cfg.xFmt(v) : f0(v)));
    }
    g.append(s("line", { x1: M.l, x2: M.l + pw, y1: M.t + ph, y2: M.t + ph }));
    if (cfg.xLabel) g.append(s("text", { x: M.l + pw / 2, y: H - 4, "text-anchor": "middle" }, cfg.xLabel));
    if (cfg.yLabel) g.append(s("text", { x: 12, y: M.t + ph / 2, transform: `rotate(-90 12 ${M.t + ph / 2})`, "text-anchor": "middle" }, cfg.yLabel));
    svg.append(g);
    // markers
    for (const m of cfg.markers || []) {
      const x = X(m.x);
      if (x < M.l - 1 || x > M.l + pw + 1) continue;
      plot.append(s("line", { x1: x, x2: x, y1: M.t, y2: M.t + ph, style: `stroke:${m.color};stroke-width:1.3;${m.dash ? "stroke-dasharray:4 3" : ""}` }));
    }
    // series
    (cfg.series || []).forEach((se) => {
      let d = "", prev = null;
      for (const [x, y] of se.pts) {
        const gap = prev != null && x - prev > (se.gap || 20);
        d += (d === "" || gap ? "M" : "L") + X(x).toFixed(1) + " " + Y(y).toFixed(1);
        prev = x;
      }
      plot.append(s("path", { d, fill: "none", style: `stroke:${se.color};stroke-width:${se.width || 1.8};stroke-linejoin:round;${se.dash ? "stroke-dasharray:" + se.dash + ";" : ""}opacity:${se.opacity ?? 1}` }));
    });
    svg.append(plot);
    // marker labels (outside clip)
    for (const m of cfg.markers || []) {
      const x = X(m.x);
      if (x < M.l - 1 || x > M.l + pw + 1 || !m.label) continue;
      const y = m.row ? M.t + ph - 6 - (m.row - 1) * 13 : M.t - 8;
      svg.append(s("text", { x: x + (m.row ? 4 : 0), y, "text-anchor": m.row ? "start" : "middle", style: `fill:${m.color};font-weight:600` }, m.label));
    }
    cursorG = s("g");
    svg.append(cursorG);
    if (cfg.onScrub) {
      const hit = s("rect", { class: "scrub", x: M.l, y: M.t, width: pw, height: ph, fill: "transparent" });
      let down = false;
      const at = (e) => {
        const r = svg.getBoundingClientRect();
        const px = e.clientX - r.left;
        cfg.onScrub(Math.min(x1, Math.max(x0, x0 + ((px - M.l) / pw) * (x1 - x0))));
      };
      hit.addEventListener("pointerdown", (e) => { down = true; hit.setPointerCapture(e.pointerId); at(e); });
      hit.addEventListener("pointermove", (e) => { if (down) at(e); });
      hit.addEventListener("pointerup", () => { down = false; });
      svg.append(hit);
    }
    wrap.replaceChildren(svg);
    renderCursor();
  }
  function renderCursor() {
    if (!cursorG) return;
    cursorG.replaceChildren();
    if (cursor == null) return;
    const [x0, x1] = cfg.x;
    if (cursor < x0 || cursor > x1) return;
    const x = X(cursor);
    cursorG.append(s("line", { class: "cursor", x1: x, x2: x, y1: M.t, y2: H - M.b }));
    const se = (cfg.series || [])[cfg.cursorSeries || 0];
    if (se) {
      const v = rateAt(se.pts, cursor);
      if (v != null) cursorG.append(s("circle", { cx: x, cy: Y(v), r: 4.5, style: `fill:${se.color};stroke:var(--panel);stroke-width:2` }));
    }
  }
  const ro = new ResizeObserver(() => { if (Math.abs((wrap.clientWidth || 0) - W) > 2) draw(); });
  ro.observe(wrap);
  S.cleanup.push(() => ro.disconnect());
  draw();
  return { setCursor(x) { cursor = x; renderCursor(); }, redraw: draw, el: wrap };
}

export { PALETTE, PHASES, makeChart, niceTicks, peakOf, phaseAt, rateAt };
