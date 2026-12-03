// Club geometry for the replays, from /api/v2orient (o): quaternions q (sensor -> world: +Z up, +X the
// face's level direction at address ≈ target, +Y = Z × X, the golfer's side), the club's axes in the
// sensor frame (o.axes.shaft toward the grip, o.axes.face square to the shaft), the club's length /
// loft / lie from Settings > Clubs (o.club) and the CAD head (o.head, headmodel.py).
//
// The club frame (same as headmodel.py and the replay's club group): origin where the shaft axis meets
// the ground, +Y the shaft (toward the grip), +Z the face direction square to the shaft, +X = Y × Z.
// The replay swings the club about the middle of the hands, o.club.length_m above that origin.
//
// readouts() follows v2swing.cpp's impact geometry: face + = closed (right-hander), loft and lie =
// the face normal's and the shaft's angle above level, shaft lean + = grip ahead toward the target.
// Unlike the board, the face is measured from its direction at address (taken as square there).
const DEG = 180 / Math.PI;

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => { const n = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / n, a[1] / n, a[2] / n]; };
const add = (...vs) => vs.reduce((s, v) => [s[0] + v[0], s[1] + v[1], s[2] + v[2]], [0, 0, 0]);
const mul = (v, k) => [v[0] * k, v[1] * k, v[2] * k];
const level = (v) => [v[0], v[1], 0];

function qrot(q, v) {
  const [w, x, y, z] = q;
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

/** World directions of the club at orientation q: s shaft, f face (square), x = s × f. */
function axesAt(o, q) {
  const s = qrot(q, o.axes.shaft), f = qrot(q, o.axes.face);
  return { s, f, x: cross(s, f) };
}
/** A club-frame point (m) in world coordinates, relative to the hands (the pivot). */
function toWorld(o, ax, p) {
  return add(mul(ax.s, p[1] - o.club.length_m), mul(ax.x, p[0]), mul(ax.f, p[2]));
}
/** Middle of the face, club frame (the CAD head's, else a typical iron's). */
function faceCentre(o) {
  return (o.head && o.head.face_centre) || [-0.035, 0.012, 0.008];
}

/** The face normal with the club's loft, club frame. At address (the club soled, as the sensor found
 *  it) loft tilts the square face's level direction straight up by the loft angle, about the level
 *  heel-toe line; that direction is then fixed in the club. */
function loftedNormal(o) {
  if (o._n) return o._n;
  const loft = (o.club && o.club.loft_deg != null ? o.club.loft_deg : 30) / DEG;
  const a0 = axesAt(o, o.q[0]);
  const t0 = unit(level(a0.f));
  const n = [t0[0] * Math.cos(loft), t0[1] * Math.cos(loft), Math.sin(loft)];
  o._n = [dot(n, a0.x), dot(n, a0.s), dot(n, a0.f)];
  return o._n;
}
function normalAt(o, ax) {
  const n = loftedNormal(o);
  return unit(add(mul(ax.x, n[0]), mul(ax.s, n[1]), mul(ax.f, n[2])));
}

/** The target direction: the face's level direction at address. The replay's club axes assume the
 *  nominal mount (orient.py; the board's sensor-to-club alignment comes at G2), so the face is taken
 *  as square at address and the face angle is measured from there. */
function targetDir(o) {
  if (o._t) return o._t;
  const a0 = axesAt(o, o.q[0]);
  o._t = unit(level(a0.f));
  o._sh0 = level(a0.s);
  // shaft lean is measured as on the board: along the direction square to the shaft's address plane
  let ts = unit(cross([0, 0, 1], o._sh0));
  if (dot(ts, o._t) < 0) ts = mul(ts, -1);
  o._ts = ts;
  return o._t;
}

/** Face (+ closed), loft, lie and shaft lean at orientation q, degrees (estimates). */
function readouts(o, q) {
  const ax = axesAt(o, q), up = [0, 0, 1];
  const t = targetDir(o), n = normalAt(o, ax), fh = level(n);
  let face = Math.atan2(dot(up, cross(t, fh)), dot(t, fh)) * DEG;
  if (dot(cross(t, o._sh0), up) < 0) face = -face;
  const st = dot(ax.s, o._ts);
  return {
    face_deg: face,
    loft_deg: Math.asin(Math.max(-1, Math.min(1, n[2]))) * DEG,
    lie_deg: Math.asin(Math.max(-1, Math.min(1, ax.s[2]))) * DEG,
    lean_deg: Math.atan2(st, Math.sqrt(Math.max(0, 1 - st * st))) * DEG,
  };
}

/** The face centre's path from t0 on (world, relative to the hands) and its speed from the club's
 *  rotation alone (m/s; the hands' own speed isn't measured). */
function headPath(o, t0) {
  const fc = faceCentre(o), T = [], P = [], V = [];
  for (let i = 0; i < o.t_ms.length; i++) {
    if (o.t_ms[i] < t0) continue;
    T.push(o.t_ms[i]);
    P.push(toWorld(o, axesAt(o, o.q[i]), fc));
  }
  for (let i = 0; i < P.length; i++) {
    const a = Math.max(0, i - 2), b = Math.min(P.length - 1, i + 2);
    const d = [P[b][0] - P[a][0], P[b][1] - P[a][1], P[b][2] - P[a][2]];
    V.push(b > a ? Math.hypot(...d) / ((T[b] - T[a]) / 1000) : 0);
  }
  return { T, P, V };
}

export { DEG, axesAt, cross, dot, faceCentre, headPath, loftedNormal, normalAt, qAt, qrot, readouts, toWorld, unit };
