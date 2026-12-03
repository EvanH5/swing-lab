#include "v2swing.h"
#include "accelcal.h"
#include "detector.h"
#include "health.h"

namespace sc {

static const real G0 = (real)9.80665;
static const real RAD = (real)0.017453292519943295;

static Vec3 rowW(const V2Row &r, const V2Scales &s) {
  return v3(r.g[0] * s.gyro_dps_per_lsb, r.g[1] * s.gyro_dps_per_lsb, r.g[2] * s.gyro_dps_per_lsb);
}
Vec3 lowG(const V2Row &r, const V2Scales &s) {
  return v3((r.a[0] * s.xl_g_per_lsb - s.xl_offset_g[0]) / s.xl_scale[0],
            (r.a[1] * s.xl_g_per_lsb - s.xl_offset_g[1]) / s.xl_scale[1],
            (r.a[2] * s.xl_g_per_lsb - s.xl_offset_g[2]) / s.xl_scale[2]);
}

static Vec3 rowA(const V2Row &r, const V2Scales &s) { return lowG(r, s); }

void applyCal(const StoredCal &c, V2Scales &s) {
  for (int i = 0; i < 3; i++) {
    s.xl_offset_g[i] = (real)c.xl_offset_g[i];
    s.xl_scale[i] = (real)c.xl_scale[i];
  }
}
static Vec3 rowH(const V2Row &r, const V2Scales &s) {
  return v3(r.h[0] * s.hg_g_per_lsb, r.h[1] * s.hg_g_per_lsb, r.h[2] * s.hg_g_per_lsb);
}

// ------------------------------------------------------------------ alignment
ClubAxes alignFromCal(const V2Row *rows, uint32_t n, const V2Scales &sc) {
  ClubAxes ax;
  uint32_t W = (uint32_t)(sc.odr_hz / 2), step = (uint32_t)(sc.odr_hz / 10);
  if (n < 2 * W) return ax;
  // still windows: gyro wobble < 3 dps on every axis and |a| within 5 % of 1 g
  int32_t down = -1, addr = -1;
  real down_z = 2, addr_z = -2;
  Vec3 down_a = v3(0, 0, 0), addr_a = v3(0, 0, 0), bias = v3(0, 0, 0);
  for (uint32_t s = 0; s + W <= n; s += step) {
    Vec3 mn = v3(1e9, 1e9, 1e9), mx = v3(-1e9, -1e9, -1e9), sa = v3(0, 0, 0), sg = v3(0, 0, 0);
    for (uint32_t k = s; k < s + W; k++) {
      Vec3 w = rowW(rows[k], sc);
      if (w.x < mn.x) mn.x = w.x; if (w.y < mn.y) mn.y = w.y; if (w.z < mn.z) mn.z = w.z;
      if (w.x > mx.x) mx.x = w.x; if (w.y > mx.y) mx.y = w.y; if (w.z > mx.z) mx.z = w.z;
      sa = sa + rowA(rows[k], sc);
      sg = sg + w;
    }
    Vec3 a = sa * ((real)1 / W);
    real wob = mx.x - mn.x;
    if (mx.y - mn.y > wob) wob = mx.y - mn.y;
    if (mx.z - mn.z > wob) wob = mx.z - mn.z;
    real g = norm(a);
    if (wob > 3 || g < (real)0.95 || g > (real)1.05) continue;
    Vec3 u = unit(a);
    if (u.z < down_z) { down_z = u.z; down = (int32_t)s; down_a = u; bias = sg * ((real)1 / W); }
    if (u.z > addr_z) { addr_z = u.z; addr = (int32_t)s; addr_a = u; }
  }
  if (down < 0 || down_z > (real)-0.5) return ax;          // no face-down still stretch
  ax.face = down_a * (real)-1;                              // face down: the face normal points down

  // roll axis: principal axis of the (bias-removed) rotation rate while |w| > 30 dps
  real M[3][3] = {{0, 0, 0}, {0, 0, 0}, {0, 0, 0}};
  uint32_t used = 0;
  for (uint32_t k = 0; k < n; k++) {
    Vec3 w = rowW(rows[k], sc) - bias;
    if (norm(w) < 30) continue;
    real v[3] = {w.x, w.y, w.z};
    for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) M[i][j] += v[i] * v[j];
    used++;
  }
  if (used < (uint32_t)(sc.odr_hz / 2)) return ax;          // need at least 0.5 s of roll
  Vec3 s = v3(0, 1, 0);
  for (int it = 0; it < 60; it++) {
    Vec3 t = v3(M[0][0] * s.x + M[0][1] * s.y + M[0][2] * s.z, M[1][0] * s.x + M[1][1] * s.y + M[1][2] * s.z,
                M[2][0] * s.x + M[2][1] * s.y + M[2][2] * s.z);
    s = unit(t);
  }
  Vec3 ref = (addr >= 0 && addr_z > (real)0.3) ? addr_a : v3(0, 1, 0);   // shaft points up toward the grip
  if (dot(s, ref) < 0) s = s * (real)-1;
  // how well the roll stayed on one axis
  real sum = 0;
  uint32_t m = 0;
  for (uint32_t k = 0; k < n; k++) {
    Vec3 w = rowW(rows[k], sc) - bias;
    if (norm(w) < 30) continue;
    real d = angleDeg(w, s);
    if (d > 90) d = 180 - d;
    sum += d;
    m++;
  }
  ax.shaft = s;
  ax.toe = unit(cross(ax.face, ax.shaft));
  ax.roll_spread_deg = m ? sum / m : 0;
  ax.ok = true;
  return ax;
}

// ------------------------------------------------------------------ address
static Vec3 squareDir(Vec3 up, Vec3 shaft, Vec3 face) {
  Vec3 sh = shaft - up * dot(shaft, up);         // shaft, level part
  Vec3 t = unit(cross(up, sh));
  Vec3 fh = face - up * dot(face, up);
  if (dot(t, fh) < 0) t = t * (real)-1;
  return t;
}

static real signedAngleAbout(Vec3 axis, Vec3 from, Vec3 to) {
  return (real)atan2(dot(axis, cross(from, to)), dot(from, to)) * DEG;
}

AddressAngles addressAngles(Vec3 up, const ClubAxes &ax) {
  AddressAngles r;
  up = unit(up);
  r.loft_deg = (real)asin(dot(ax.face, up)) * DEG;
  r.lie_deg = (real)asin(dot(ax.shaft, up)) * DEG;
  // face vs the direction square to the shaft: the shaft's level part is taken as
  // square to the target line (no heading without a magnetometer)
  Vec3 sh = ax.shaft - up * dot(ax.shaft, up);
  Vec3 t = unit(cross(up, sh));
  Vec3 fh = ax.face - up * dot(ax.face, up);
  if (dot(t, fh) < 0) t = t * (real)-1;
  // + = closed for a right-hander: the face turns toward the golfer's side, which is
  // the side the shaft's level part points to
  real a = signedAngleAbout(up, t, fh);
  if (dot(cross(t, sh), up) < 0) a = -a;
  r.face_deg = a;
  return r;
}

// ------------------------------------------------------------------ swing
// Gyro (dps, bias removed) and times (us from the first row), read from the rows on
// demand instead of copied (the board has no RAM for a copy).
namespace {
class SwingGyro : public GyroSamples {
 public:
  SwingGyro(const RowReader &r, real lsb, Vec3 bias, uint32_t t0) : r_(r), lsb_(lsb), b_(bias), t0_(t0) {}
  uint32_t tUs(uint32_t i) const override { return r_.row(i).t_us - t0_; }
  Vec3 w(uint32_t i) const override { return of(r_.row(i)); }
  Vec3 of(const V2Row &x) const { return v3(x.g[0] * lsb_ - b_.x, x.g[1] * lsb_ - b_.y, x.g[2] * lsb_ - b_.z); }
 private:
  const RowReader &r_;
  real lsb_;
  Vec3 b_;
  uint32_t t0_;
};
}  // namespace

V2Result analyzeV2(const RowReader &rows, const V2Scales &sc, const ClubAxes &ax,
                   const ClubSettings &set, real *rate) {
  V2Result R;
  const uint32_t n = rows.size();
  R.aligned = ax.ok;
  if (n < (uint32_t)sc.odr_hz) { R.why = "too few samples"; return R; }
  const real dt0 = 1 / sc.odr_hz;
  const uint32_t t0 = rows.row(0).t_us;

  // gyro bias from the stillest half second (as at arming)
  uint32_t W = (uint32_t)(sc.odr_hz / 2), step = (uint32_t)(sc.odr_hz / 20);
  real best = 1e9;
  Vec3 bias = v3(0, 0, 0);
  for (uint32_t s = 0; s + W < n; s += step) {
    Vec3 m = v3(0, 0, 0);
    for (uint32_t k = s; k < s + W; k++) m = m + rowW(rows.row(k), sc);
    m = m * ((real)1 / W);
    real spread = 0;
    for (uint32_t k = s; k < s + W; k++) {
      Vec3 v = rowW(rows.row(k), sc);
      real d0 = v.x - m.x, d1 = v.y - m.y, d2 = v.z - m.z;
      if (d0 < 0) d0 = -d0; if (d1 < 0) d1 = -d1; if (d2 < 0) d2 = -d2;
      if (d0 > spread) spread = d0; if (d1 > spread) spread = d1; if (d2 > spread) spread = d2;
    }
    if (spread < best) { best = spread; bias = m; }
  }
  R.gyro_bias_dps[0] = bias.x; R.gyro_bias_dps[1] = bias.y; R.gyro_bias_dps[2] = bias.z;
  const SwingGyro G(rows, sc.gyro_dps_per_lsb, bias, t0);

  // v1 detector + tempo on the 5 ms profile (time bins), as the board runs it. Static: the
  // board's loop task has a 4 KB stack and the detector's ring alone is 1 KB.
  static Detector det;
  DetectorConfig dc;
  dc.lsb_per_dps = 1 / sc.gyro_dps_per_lsb;
  dc.trigger_dps = sc.trigger_dps;
  dc.ema_alpha = 1 - (real)pow((real)0.5, (real)1000 / sc.odr_hz);   // same time constant as v1 at 1 kHz
  dc.bin_us = 5000;
  dc.post_peak_ms = 300;
  real bc[3] = {bias.x / sc.gyro_dps_per_lsb, bias.y / sc.gyro_dps_per_lsb, bias.z / sc.gyro_dps_per_lsb};
  det.begin(dc, bc);
  for (uint32_t k = 0; k < n; k++) {
    V2Row r = rows.row(k);
    int32_t g[3] = {r.g[0], r.g[1], r.g[2]};
    if (det.step(g, r.t_us - t0)) break;
  }
  static uint16_t prof[RING_LEN];
  det.copyProfile(prof);
  R.profile = prof;
  R.profile_n = det.size();
  R.peak_filtered_dps = det.peak();
  uint32_t off = (det.binsTotal() - det.size()) * BIN_MS;
  R.profile_t0_ms = off;

  // health (also when no tempo is found: the report still shows clipping and gaps)
  ChannelStats cg, ca, ch;
  cg.begin(clipFromFullScale(sc.gyro_fs_dps, sc.gyro_dps_per_lsb));
  ca.begin(clipFromFullScale(sc.xl_fs_g, sc.xl_g_per_lsb));
  ch.begin(clipFromFullScale((real)341, sc.hg_g_per_lsb));
  {
    uint32_t tprev = t0;
    for (uint32_t k = 0; k < n; k++) {
      V2Row r = rows.row(k);
      int32_t g[3] = {r.g[0], r.g[1], r.g[2]};
      int32_t a[3] = {r.a[0], r.a[1], r.a[2]};
      int32_t h[3] = {r.h[0], r.h[1], r.h[2]};
      uint32_t tms = (r.t_us - t0) / 1000;
      cg.add(g, tms); ca.add(a, tms); ch.add(h, tms);
      if (k && (real)(r.t_us - tprev) > (real)1.5e6 / sc.odr_hz) R.sample_gaps++;
      tprev = r.t_us;
    }
  }
  for (int i = 0; i < 3; i++) R.max_abs_gyro_dps[i] = cg.max_abs[i] * sc.gyro_dps_per_lsb;
  R.xl_peak_g = (real)sqrt(ca.peak_sq) * sc.xl_g_per_lsb;
  R.hg_peak_g = (real)sqrt(ch.peak_sq) * sc.hg_g_per_lsb;
  R.gyro_clip = cg.clip_samples;
  R.xl_clip = ca.clip_samples;
  R.hg_clip = ch.clip_samples;
  uint32_t first_clip_ms = ca.first_clip_ms;
  auto setFirstClip = [&](uint32_t peak_ms) {
    if (first_clip_ms != ChannelStats::NONE)
      R.xl_first_clip_ms_before_peak = (int32_t)peak_ms - (int32_t)first_clip_ms;
  };

  R.tempo = analyzeTempo(prof, det.size(), true);
  if (R.tempo.status != TEMPO_OK) {
    setFirstClip(det.peakMs());
    R.why = tempoReason(R.tempo.status);
    return R;
  }
  R.v1_start_ms = off + BIN_MS * R.tempo.start;
  R.v1_top_ms = off + BIN_MS * R.tempo.top;
  R.v1_peak_ms = off + BIN_MS * R.tempo.peak;

  // phases at sample resolution (times relative to the first row)
  PhaseInput in;
  in.n = n;
  in.s = &G;
  in.v1_start_ms = R.v1_start_ms;
  in.v1_top_ms = R.v1_top_ms;
  in.v1_peak_ms = R.v1_peak_ms;
  in.shaft = ax.ok ? ax.shaft : v3(0, 0, 0);
  PhaseConfig pc;
  pc.ema_alpha = dc.ema_alpha;
  pc.smooth_half = (uint32_t)(7 * sc.odr_hz / 1000);
  R.ph = findPhases(in, pc, rate);
  if (!R.ph.ok) { setFirstClip(det.peakMs()); R.why = R.ph.why; return R; }
  const Phases &P = R.ph;
  {
    auto ms = [&](int32_t i) { return i < 0 ? (real)-1 : (real)G.tUs((uint32_t)i) / 1000; };
    R.address_start_ms = ms(P.address_start);
    R.takeaway_ms = ms(P.takeaway);
    R.top_ms = ms(P.top_reversal);
    R.top_valley_ms = ms(P.top_valley);
    R.finish_ms = ms(P.finish);
  }
  setFirstClip(G.tUs((uint32_t)P.impact) / 1000);

  // address: gravity + high-g offset over the still stretch before the takeaway. The
  // window ends 150 ms before the takeaway: in the last tens of ms below 20 dps the
  // head already accelerates (~1 g along its path), which tilts "up" by ~2 degrees.
  int32_t gap = (int32_t)(sc.odr_hz * 0.15f), minw = (int32_t)(sc.odr_hz / 10);
  int32_t a1 = P.takeaway - gap;
  if (a1 < minw) a1 = P.takeaway > minw ? P.takeaway - minw : P.takeaway;   // short address: best effort
  int32_t a0 = P.address_start;
  if (a0 < a1 - (int32_t)(sc.odr_hz / 2)) a0 = a1 - (int32_t)(sc.odr_hz / 2);   // last 0.5 s of it
  if (a1 - a0 < minw) a0 = a1 > minw * 2 ? a1 - minw * 2 : 0;
  Vec3 sa = v3(0, 0, 0), shg = v3(0, 0, 0);
  for (int32_t k = a0; k < a1; k++) { V2Row r = rows.row((uint32_t)k); sa = sa + rowA(r, sc); shg = shg + rowH(r, sc); }
  real inv = (real)1 / (real)(a1 - a0 > 0 ? a1 - a0 : 1);
  Vec3 up = unit(sa * inv);
  Vec3 hoff = shg * inv - sa * inv;
  R.hg_offset_g[0] = hoff.x; R.hg_offset_g[1] = hoff.y; R.hg_offset_g[2] = hoff.z;
  R.up_address = up;
  if (ax.ok) R.address = addressAngles(up, ax);

  // impact: a one-sample jump of the high-g magnitude near the rate peak = ball strike
  int32_t win = (int32_t)(sc.odr_hz * 0.04f);
  int32_t lo = P.impact - win < 8 ? 8 : P.impact - win, hi = P.impact + win >= (int32_t)n ? (int32_t)n - 1 : P.impact + win;
  real best_jump = 0;
  int32_t ib = -1;
  for (int32_t k = lo; k <= hi; k++) {
    real base = 0;
    for (int32_t j = k - 8; j <= k - 2; j++) base += norm(rowH(rows.row((uint32_t)j), sc) - hoff);
    base /= 7;
    real jump = norm(rowH(rows.row((uint32_t)k), sc) - hoff) - base;
    if (jump > best_jump) { best_jump = jump; ib = k; }
  }
  R.ball = best_jump > 40 && ib >= 0;
  // A short shock can straddle a sample boundary: the sample before the biggest jump may
  // already hold part of it, and its magnitude can hide that (the vector turns). Before
  // contact the high-g vector changes by well under 1 g per sample, so contact starts at
  // the first sample that differs from the one before it by more than 5 g; "at impact" is
  // the sample before that.
  if (R.ball) {
    while (ib - 2 > lo && norm(rowH(rows.row((uint32_t)(ib - 1)), sc) - rowH(rows.row((uint32_t)(ib - 2)), sc)) > (real)5) ib--;
  }
  // air swing: the peak of the unfiltered rate (3-point median per axis), which has
  // no EMA lag (the filtered peak trails it by ~2 ms at 1.92 kHz)
  int32_t iraw = P.impact;
  {
    int32_t l = P.impact - (int32_t)(sc.odr_hz * 0.01f), h2 = P.impact + 2;
    if (l < 1) l = 1;
    if (h2 > (int32_t)n - 2) h2 = (int32_t)n - 2;
    real bestm = -1;
    Vec3 wm = G.w((uint32_t)(l - 1)), w0 = G.w((uint32_t)l);
    for (int32_t k = l; k <= h2; k++) {
      Vec3 wp = G.w((uint32_t)(k + 1));
      const real A[3] = {wm.x, wm.y, wm.z}, B[3] = {w0.x, w0.y, w0.z}, C[3] = {wp.x, wp.y, wp.z};
      real m2 = 0;
      for (int a3 = 0; a3 < 3; a3++) {
        real c = median3(A[a3], B[a3], C[a3]);
        m2 += c * c;
      }
      if (m2 > bestm) { bestm = m2; iraw = k; }
      wm = w0;
      w0 = wp;
    }
  }
  R.impact = R.ball ? ib : iraw;
  R.impact_shock_g = R.ball ? best_jump : 0;
  R.impact_ms = (real)G.tUs((uint32_t)R.impact) / 1000;

  // orientation + speed: integrate from the end of the address window (club still:
  // v = 0, orientation = the address gravity's) to impact
  Quat q = qIdentity();
  Vec3 v = v3(0, 0, 0);
  int32_t i_end = R.ball ? R.impact - 1 : R.impact;      // the sample before the shock
  int32_t i_peak0 = P.top_reversal >= 0 ? P.top_reversal : P.top_valley;
  real xl_lim = (real)0.95 * sc.xl_fs_g;
  uint32_t tprev = G.tUs((uint32_t)a1);
  Vec3 wprev = G.w((uint32_t)a1);
  for (int32_t k = a1 + 1; k <= i_end; k++) {
    V2Row rk = rows.row((uint32_t)k);
    uint32_t tk = rk.t_us - t0;
    real dt = ((real)tk - (real)tprev) * (real)1e-6;
    tprev = tk;
    if (dt <= 0 || dt > 10 * dt0) dt = dt0;
    Vec3 wk = G.of(rk);
    Vec3 wmid = (wk + wprev) * (real)0.5;   // trapezoid
    wprev = wk;
    q = qIntegrate(q, wmid, dt);
    Vec3 al = rowA(rk, sc);
    bool lowok = (al.x < xl_lim && al.x > -xl_lim && al.y < xl_lim && al.y > -xl_lim && al.z < xl_lim && al.z > -xl_lim);
    Vec3 f = lowok ? al : rowH(rk, sc) - hoff;               // specific force, g, sensor axes
    Vec3 up_s = qRotate(qConj(q), up);                        // world up in sensor axes now
    Vec3 alin = (f - up_s) * G0;                              // m/s^2, sensor axes
    v = v + qRotate(q, alin) * dt;                            // world (address sensor axes)
    Vec3 wr = wk * RAD;
    Vec3 vface = v + qRotate(q, cross(wr, set.sensor_to_face_m));
    real vc = norm(vface);
    // (b) centripetal: acceleration toward the grip over the rotation across the shaft
    Vec3 wperp = v3(0, 0, 0);
    real wp = 0, vb = 0;
    if (ax.ok) {
      wperp = wr - ax.shaft * dot(wr, ax.shaft);
      wp = norm(wperp);
      vb = wp > 3 ? dot(alin, ax.shaft) / wp : 0;
    }
    if (k >= i_peak0) {
      if (vc > R.speed_c_peak) { R.speed_c_peak = vc; R.speed_c_peak_ms = (real)tk / 1000; }
      if (vb > R.speed_b_peak) { R.speed_b_peak = vb; R.speed_b_peak_ms = (real)tk / 1000; }
    }
    if (k == i_end) {
      R.speed_c_impact = vc;
      if (ax.ok) {
        // EXPERIMENTAL path / attack: the face-centre velocity at impact, in the address frame
        Vec3 tgt = squareDir(up, ax.shaft, ax.face);
        Vec3 right = cross(tgt, up);
        Vec3 shl = ax.shaft - up * dot(ax.shaft, up);
        if (dot(right, shl) > 0) right = right * (real)-1;   // "right" is away from the golfer (the shaft's side)
        R.path_deg = (real)atan2(dot(vface, right), dot(vface, tgt)) * DEG;
        R.attack_deg = vc > 0 ? (real)asin(dot(vface, up) / vc) * DEG : 0;
        R.speed_b_impact = vb;
        R.w_perp_impact_dps = wp * DEG;
        R.speed_a_impact = wp * set.grip_to_face_m + set.grip_speed_mps;
        R.face_rate_dps = dot(wk, ax.shaft);
      }
    }
  }

  // impact geometry in the address frame
  if (ax.ok) {
    Vec3 s_w = qRotate(q, ax.shaft), f_w = qRotate(q, ax.face);
    Vec3 t = squareDir(up, ax.shaft, ax.face);
    Vec3 fh = f_w - up * dot(f_w, up);
    real fa = signedAngleAbout(up, t, fh);
    Vec3 sh0 = ax.shaft - up * dot(ax.shaft, up);
    if (dot(cross(t, sh0), up) < 0) fa = -fa;
    R.face_deg = fa;
    R.dyn_loft_deg = (real)asin(dot(f_w, up)) * DEG;
    R.dyn_lie_deg = (real)asin(dot(s_w, up)) * DEG;
    real st = dot(s_w, t);
    R.shaft_lean_deg = (real)atan2(st, (real)sqrt(1 - st * st)) * DEG;
  }
  R.ok = true;
  return R;
}

}  // namespace sc
