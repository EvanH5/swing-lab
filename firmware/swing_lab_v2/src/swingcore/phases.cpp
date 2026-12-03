#include "phases.h"
#include "detector.h"   // median3

namespace sc {

void filteredRate(const GyroSamples &src, uint32_t n, real ema_alpha, real *out) {
  real h[3][3] = {{0, 0, 0}, {0, 0, 0}, {0, 0, 0}};
  real ema = 0;
  for (uint32_t k = 0; k < n; k++) {
    real ss = 0;
    Vec3 wk = src.w(k);
    const real wv[3] = {wk.x, wk.y, wk.z};
    for (int i = 0; i < 3; i++) {
      h[i][2] = h[i][1];
      h[i][1] = h[i][0];
      h[i][0] = wv[i];
      real c = median3(h[i][0], h[i][1], h[i][2]);
      ss += c * c;
    }
    ema += ema_alpha * ((real)sqrt(ss) - ema);
    out[k] = ema;
  }
}

Vec3 shaftFromAddress(Vec3 up, real lie_deg, Vec3 heel_axis) {
  up = unit(up);
  Vec3 h = unit(heel_axis - up * dot(heel_axis, up));     // heel, level
  real a = lie_deg / DEG;
  return unit(h * (real)cos(a) + up * (real)sin(a));
}

// first index with t >= t_ms (binary search); n if none
static uint32_t idxAt(const GyroSamples &s, uint32_t n, real t_ms) {
  real tu = t_ms * 1000;
  uint32_t lo = 0, hi = n;
  while (lo < hi) {
    uint32_t mid = (lo + hi) / 2;
    if ((real)s.tUs(mid) < tu) lo = mid + 1; else hi = mid;
  }
  return lo;
}

// Centred mean of the rate over +/- half samples: the 1 ms equivalent of v1's
// 3-bin (15 ms) mean, so a rate hovering at the threshold doesn't move the takeaway.
static real smoothRate(const real *rate, int32_t i, int32_t n, int32_t half) {
  int32_t a = i - half < 0 ? 0 : i - half, b = i + half >= n ? n - 1 : i + half;
  real s = 0;
  for (int32_t k = a; k <= b; k++) s += rate[k];
  return s / (real)(b - a + 1);
}

static real msBetween(const GyroSamples &s, int32_t a, int32_t b) {
  return ((real)s.tUs((uint32_t)b) - (real)s.tUs((uint32_t)a)) / 1000;
}

Phases findPhases(const PhaseInput &in, const PhaseConfig &cfg, real *rate) {
  Phases p;
  p.ok = false;
  p.why = "";
  p.address_start = p.takeaway = p.back_max = p.top_valley = p.top_reversal = p.impact = p.finish = -1;
  p.pause_start = p.pause_end = p.trans_end = -1;
  p.peak_dps = 0;
  p.address_ms = p.back_ms = p.down_ms = p.ratio = 0;
  p.back_rev_ms = p.down_rev_ms = p.ratio_rev = 0;
  p.pause_ms = p.transition_ms = p.follow_ms = 0;
  p.back_total_deg = p.back_shaft_swing_deg = p.back_roll_deg = 0;
  p.impact_vs_address_deg = p.impact_roll_deg = 0;

  const uint32_t n = in.n;
  if (n < 100) { p.why = "too few samples"; return p; }
  const GyroSamples &S = *in.s;
  filteredRate(S, n, cfg.ema_alpha, rate);

  // impact proxy: filtered peak near the v1 peak
  real r = (real)cfg.refine_ms;
  uint32_t a = idxAt(S, n, (real)in.v1_peak_ms - r), b = idxAt(S, n, (real)in.v1_peak_ms + 5 + r);
  if (a >= n) { p.why = "peak outside the data"; return p; }
  if (b > n) b = n;
  int32_t ip = (int32_t)a;
  for (uint32_t i = a; i < b; i++) if (rate[i] > rate[ip]) ip = (int32_t)i;
  p.impact = ip;
  p.peak_dps = rate[ip];

  // top (a): valley near the v1 top
  a = idxAt(S, n, (real)in.v1_top_ms - r);
  b = idxAt(S, n, (real)in.v1_top_ms + 5 + r);
  if (b > (uint32_t)ip) b = (uint32_t)ip;
  if (a >= b) { p.why = "top outside the data"; return p; }
  int32_t iv = (int32_t)a;
  for (uint32_t i = a; i < b; i++) if (rate[i] < rate[iv]) iv = (int32_t)i;
  p.top_valley = iv;

  // backswing maximum, then the takeaway (last sample <= start_dps before it)
  a = idxAt(S, n, (real)in.v1_start_ms);
  if (a >= (uint32_t)iv) a = 0;
  int32_t im = (int32_t)a;
  for (int32_t i = (int32_t)a; i < iv; i++) if (rate[i] > rate[im]) im = i;
  p.back_max = im;
  const int32_t N = (int32_t)n, H = (int32_t)cfg.smooth_half;
  int32_t it = im;
  while (it > 0 && smoothRate(rate, it, N, H) > cfg.start_dps) it--;
  if (smoothRate(rate, it, N, H) > cfg.start_dps) { p.why = "takeaway before the data"; return p; }
  p.takeaway = it;

  // address: the still stretch that ends at the takeaway
  int32_t ia = it;
  while (ia > 0 && smoothRate(rate, ia - 1, N, H) <= cfg.start_dps) ia--;
  p.address_start = ia;
  p.address_ms = msBetween(S, ia, it);

  // top (b): reversal of the backswing rotation. u = mean backswing rotation axis;
  // the 5-sample mean of w.u crosses from > 0 to <= 0; take the crossing closest
  // to the valley.
  Vec3 u = v3(0, 0, 0);
  for (int32_t i = it; i <= iv; i++) u = u + S.w((uint32_t)i);
  u = unit(u);
  int32_t best = -1;
  real prev = 0;
  for (int32_t i = im + 4; i <= ip; i++) {
    real s = 0;
    for (int32_t k = i - 4; k <= i; k++) { Vec3 wk = S.w((uint32_t)k); s += wk.x * u.x + wk.y * u.y + wk.z * u.z; }
    s /= 5;
    if (i > im + 4 && prev > 0 && s <= 0) {
      int32_t c = i - 2;   // centre of the 5-sample window
      if (best < 0 || (c > iv ? c - iv : iv - c) < (best > iv ? best - iv : iv - best)) best = c;
    }
    prev = s;
  }
  p.top_reversal = best;

  // pause around the valley, transition from the reversal
  real pth = cfg.pause_frac * rate[im];
  int32_t ps = iv, pe = iv;
  if (rate[iv] < pth) {
    while (ps > it && rate[ps - 1] < pth) ps--;
    while (pe < ip && rate[pe + 1] < pth) pe++;
    p.pause_ms = msBetween(S, ps, pe);
  }
  p.pause_start = ps;
  p.pause_end = pe;
  int32_t from = best >= 0 ? best : iv;
  real tth = cfg.trans_frac * p.peak_dps;
  for (int32_t i = from; i <= ip; i++) if (rate[i] > tth) { p.trans_end = i; break; }
  if (p.trans_end >= 0) p.transition_ms = msBetween(S, from, p.trans_end);

  // finish: back to rest after the impact
  uint32_t hold = cfg.finish_hold_ms * 1000;
  for (uint32_t i = (uint32_t)ip; i < n; i++) {
    if (rate[i] >= cfg.finish_dps) continue;
    uint32_t j = i;
    while (j < n && rate[j] < cfg.finish_dps && S.tUs(j) - S.tUs(i) < hold) j++;
    if (j < n && rate[j] < cfg.finish_dps) { p.finish = (int32_t)i; break; }
    i = j;
  }
  if (p.finish >= 0) p.follow_ms = msBetween(S, ip, p.finish);

  // tempo
  p.back_ms = msBetween(S, it, iv);
  p.down_ms = msBetween(S, iv, ip);
  p.ratio = p.down_ms > 0 ? p.back_ms / p.down_ms : 0;
  if (best >= 0) {
    p.back_rev_ms = msBetween(S, it, best);
    p.down_rev_ms = msBetween(S, best, ip);
    p.ratio_rev = p.down_rev_ms > 0 ? p.back_rev_ms / p.down_rev_ms : 0;
  }

  // angles: body-frame integration from the takeaway
  bool have_shaft = norm(in.shaft) > (real)0.5;
  Vec3 s = unit(in.shaft);
  Quat q = qIdentity();
  real roll = 0;
  uint32_t tprev = S.tUs((uint32_t)it);
  for (int32_t i = it + 1; i <= ip; i++) {
    uint32_t ti = S.tUs((uint32_t)i);
    real dt = ((real)ti - (real)tprev) * (real)1e-6;
    tprev = ti;
    Vec3 w = S.w((uint32_t)i);
    q = qIntegrate(q, w, dt);
    if (have_shaft) roll += dot(w, s) * dt;
    if (i == iv) {
      p.back_total_deg = qAngleDeg(q);
      if (have_shaft) {
        p.back_shaft_swing_deg = angleDeg(s, qRotate(q, s));
        p.back_roll_deg = roll;
      }
    }
  }
  p.impact_vs_address_deg = qAngleDeg(q);
  if (have_shaft) p.impact_roll_deg = roll;
  p.ok = true;
  return p;
}

}  // namespace sc
