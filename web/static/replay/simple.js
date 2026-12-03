// Simple replay (no library): the club as a line + head, seen face-on and down-the-line side by side,
// with a gold trail of the clubhead. Driven by /api/v2orient (quaternions, sensor -> world: +Z up,
// +X the face's level direction at address ≈ target, +Y = Z × X) and the swing page's playhead.
// The sensor measures the club's rotation, not where the hands go: the club pivots about the grip.
import { s } from "../core/dom.js";

function qrot(q, v) {
  const [w, x, y, z] = q;
  // v' = q v q*, expanded
  const tx = 2 * (y * v[2] - z * v[1]), ty = 2 * (z * v[0] - x * v[2]), tz = 2 * (x * v[1] - y * v[0]);
  return [v[0] + w * tx + (y * tz - z * ty), v[1] + w * ty + (z * tx - x * tz), v[2] + w * tz + (x * ty - y * tx)];
}
function nlerp(a, b, f) {
  const d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
  const sg = d < 0 ? -1 : 1;
  const q = a.map((v, i) => v + (sg * b[i] - v) * f);
  const n = Math.hypot(...q);
  return q.map((v) => v / n);
}

/** The track's orientation at time t (ms, raw clock). */
function qAt(o, t) {
  const T = o.t_ms;
  if (t <= T[0]) return o.q[0];
  if (t >= T[T.length - 1]) return o.q[T.length - 1];
  let lo = 0, hi = T.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; }
  return nlerp(o.q[lo], o.q[hi], (t - T[lo]) / (T[hi] - T[lo]));
}

/** Clubhead (relative to the grip) and toe direction in world coordinates at orientation q. */
function clubAt(o, q) {
  const L = o.club.length_m;
  const sh = qrot(q, o.axes.shaft), fc = qrot(q, o.axes.face);
  const head = [-sh[0] * L, -sh[1] * L, -sh[2] * L];
  // toe = face × shaft (v2swing.h), shown as a short line through the head
  const toe = [fc[1] * sh[2] - fc[2] * sh[1], fc[2] * sh[0] - fc[0] * sh[2], fc[0] * sh[1] - fc[1] * sh[0]];
  return { head, toe, face: fc };
}

const VIEWS = [
  // name, which world axes go right / up on the drawing
  // world +Y is the heel side (toward the golfer) for the nominal mount
  { name: "Face-on", right: (p) => p[0], up: (p) => p[2] },          // camera facing the golfer: target to the right
  { name: "Down the line", right: (p) => -p[1], up: (p) => p[2] },   // from behind the hands, looking at the target
];

/**
 * makeSimpleReplay(o, opts) -> { el, draw(t) }.  o = /api/v2orient. opts.events: {takeaway, impact}.
 */
function makeSimpleReplay(o, opts = {}) {
  const el = s("svg", { class: "simple-replay", viewBox: "0 0 320 180", role: "img",
    "aria-label": "Club replay seen face-on and down the line" });
  const L = o.club.length_m;
  const R = 62 / L;                 // px per metre: the club fills a panel
  const panels = VIEWS.map((v, i) => {
    const cx = 80 + i * 160, cy = 86;
    const clipId = "srclip" + i + Math.random().toString(36).slice(2, 7);
    el.append(s("defs", null, s("clipPath", { id: clipId }, s("rect", { x: cx - 78, y: 0, width: 156, height: 180 }))));
    const g = s("g", { "clip-path": `url(#${clipId})` });
    // ground at the address head height, and the target line
    const q0 = o.q[0], c0 = clubAt(o, q0);
    const gy = cy - c0.head[2] * R;
    g.append(s("line", { class: "sr-ground", x1: cx - 74, x2: cx + 74, y1: gy + 4, y2: gy + 4 }));
    if (i === 0) g.append(s("text", { class: "sr-label", x: cx + 72, y: gy + 14, "text-anchor": "end" }, "target →"));
    g.append(s("text", { class: "sr-label sr-name", x: cx, y: 174, "text-anchor": "middle" }, v.name));
    const trail = s("path", { class: "sr-trail" });
    const ghost = s("line", { class: "sr-ghost" });
    const shaft = s("line", { class: "sr-shaft" });
    const head = s("line", { class: "sr-head" });
    const grip = s("circle", { class: "sr-grip", r: 3.2, cx, cy });
    const p0 = [cx + v.right(c0.head) * R, cy - v.up(c0.head) * R];
    ghost.setAttribute("x1", cx); ghost.setAttribute("y1", cy); ghost.setAttribute("x2", p0[0]); ghost.setAttribute("y2", p0[1]);
    g.append(ghost, trail, shaft, head, grip);
    el.append(g);
    return { v, cx, cy, trail, shaft, head };
  });
  // trail points from the takeaway onwards, every sample
  const t0 = opts.events && opts.events.takeaway != null ? opts.events.takeaway - 50 : o.t_ms[0];
  const pts = [];
  for (let i = 0; i < o.t_ms.length; i++) if (o.t_ms[i] >= t0) pts.push([o.t_ms[i], clubAt(o, o.q[i]).head]);

  function draw(t) {
    const c = clubAt(o, qAt(o, t));
    for (const p of panels) {
      const X = (w) => p.cx + p.v.right(w) * R, Y = (w) => p.cy - p.v.up(w) * R;
      const hx = X(c.head), hy = Y(c.head);
      p.shaft.setAttribute("x1", p.cx); p.shaft.setAttribute("y1", p.cy); p.shaft.setAttribute("x2", hx); p.shaft.setAttribute("y2", hy);
      const tl = 0.075;      // head length drawn, m
      p.head.setAttribute("x1", hx); p.head.setAttribute("y1", hy);
      p.head.setAttribute("x2", X([c.head[0] + c.toe[0] * tl, c.head[1] + c.toe[1] * tl, c.head[2] + c.toe[2] * tl]));
      p.head.setAttribute("y2", Y([c.head[0] + c.toe[0] * tl, c.head[1] + c.toe[1] * tl, c.head[2] + c.toe[2] * tl]));
      let d = "";
      for (const [tt, hp] of pts) { if (tt > t) break; d += (d ? "L" : "M") + X(hp).toFixed(1) + " " + Y(hp).toFixed(1); }
      p.trail.setAttribute("d", d);
    }
  }
  draw(opts.t != null ? opts.t : o.t_ms[0]);
  return { el, draw };
}

export { makeSimpleReplay, qAt };
