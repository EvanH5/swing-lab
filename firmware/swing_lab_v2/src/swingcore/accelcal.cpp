#include "accelcal.h"
#include <string.h>
#include <math.h>

namespace sc {

// Solve the 6x6 system A x = b in place (Gaussian elimination, partial pivoting).
static bool solve6(real A[6][6], real b[6], real x[6]) {
  for (int c = 0; c < 6; c++) {
    int p = c;
    for (int r = c + 1; r < 6; r++) if (fabs((double)A[r][c]) > fabs((double)A[p][c])) p = r;
    if (fabs((double)A[p][c]) < 1e-12) return false;
    if (p != c) {
      for (int k = 0; k < 6; k++) { real t = A[c][k]; A[c][k] = A[p][k]; A[p][k] = t; }
      real t = b[c]; b[c] = b[p]; b[p] = t;
    }
    for (int r = c + 1; r < 6; r++) {
      real f = A[r][c] / A[c][c];
      for (int k = c; k < 6; k++) A[r][k] -= f * A[c][k];
      b[r] -= f * b[c];
    }
  }
  for (int r = 5; r >= 0; r--) {
    real s = b[r];
    for (int k = r + 1; k < 6; k++) s -= A[r][k] * x[k];
    x[r] = s / A[r][r];
  }
  return true;
}

AccelCal fitAccelCal(const real (*m)[3], uint16_t n) {
  AccelCal c;
  if (n < 6) return c;
  real o[3] = {0, 0, 0}, s[3] = {1, 1, 1};
  for (int it = 0; it < 30; it++) {
    // residual r_i = |u_i| - 1, u = (m - o) / s; Jacobian wrt o and s
    real JTJ[6][6] = {{0}}, JTr[6] = {0};
    for (uint16_t i = 0; i < n; i++) {
      real u[3], nu = 0;
      for (int a = 0; a < 3; a++) { u[a] = (m[i][a] - o[a]) / s[a]; nu += u[a] * u[a]; }
      nu = (real)sqrt(nu);
      if (nu < (real)1e-9) continue;
      real r = nu - 1;
      real J[6];
      for (int a = 0; a < 3; a++) {
        J[a] = -(u[a] / nu) / s[a];            // d|u| / d o_a
        J[3 + a] = -(u[a] / nu) * u[a] / s[a]; // d|u| / d s_a
      }
      for (int p = 0; p < 6; p++) {
        JTr[p] += J[p] * r;
        for (int q = 0; q < 6; q++) JTJ[p][q] += J[p] * J[q];
      }
    }
    for (int p = 0; p < 6; p++) { JTJ[p][p] *= (real)1.0001; JTr[p] = -JTr[p]; }   // tiny damping
    real dx[6];
    if (!solve6(JTJ, JTr, dx)) return c;
    real step = 0;
    for (int a = 0; a < 3; a++) { o[a] += dx[a]; s[a] += dx[3 + a]; step += dx[a] * dx[a] + dx[3 + a] * dx[3 + a]; }
    c.iterations = (uint8_t)(it + 1);
    if (step < (real)1e-14) break;
  }
  real ss = 0, mx = 0;
  for (uint16_t i = 0; i < n; i++) {
    real nu = 0;
    for (int a = 0; a < 3; a++) { real u = (m[i][a] - o[a]) / s[a]; nu += u * u; }
    real e = (real)sqrt(nu) - 1;
    ss += e * e;
    if (fabs((double)e) > mx) mx = (real)fabs((double)e);
  }
  for (int a = 0; a < 3; a++) { c.offset[a] = o[a]; c.scale[a] = s[a]; }
  c.rms_g = (real)sqrt(ss / n);
  c.max_g = mx;
  c.ok = true;
  return c;
}

bool calCoversAxes(const real (*m)[3], uint16_t n) {
  for (int a = 0; a < 3; a++) {
    bool up = false, down = false;
    for (uint16_t i = 0; i < n; i++) {
      up |= m[i][a] > (real)0.7;
      down |= m[i][a] < (real)-0.7;
    }
    if (!up || !down) return false;
  }
  return true;
}

static void putf(uint8_t *p, float f) { memcpy(p, &f, 4); }   // both ends little-endian IEEE
static float getf(const uint8_t *p) { float f; memcpy(&f, p, 4); return f; }
static bool in(float v, float lo, float hi) { return v >= lo && v <= hi; }   // false for NaN

uint16_t encodeCal(const StoredCal &c, uint8_t *o) {
  memset(o, 0, CAL_BYTES);
  o[0] = (uint8_t)CAL_VERSION;
  o[2] = (uint8_t)CAL_BYTES;
  for (int a = 0; a < 3; a++) {
    putf(o + 4 + 4 * a, c.xl_offset_g[a]);
    putf(o + 16 + 4 * a, c.xl_scale[a]);
    putf(o + 28 + 4 * a, c.hg_offset_g[a]);
  }
  putf(o + 40, c.rms_g);
  putf(o + 44, c.max_g);
  o[48] = c.positions;
  memcpy(o + 52, &c.boot, 4);
  putf(o + 56, c.temp_c);
  return CAL_BYTES;
}

bool decodeCal(const uint8_t *p, uint16_t n, StoredCal &c) {
  if (n < CAL_BYTES) return false;
  uint16_t ver = (uint16_t)(p[0] | (p[1] << 8)), len = (uint16_t)(p[2] | (p[3] << 8));
  if (ver != CAL_VERSION || len != CAL_BYTES) return false;
  StoredCal t;
  for (int a = 0; a < 3; a++) {
    t.xl_offset_g[a] = getf(p + 4 + 4 * a);
    t.xl_scale[a] = getf(p + 16 + 4 * a);
    t.hg_offset_g[a] = getf(p + 28 + 4 * a);
    if (!in(t.xl_offset_g[a], -0.1f, 0.1f) || !in(t.xl_scale[a], 0.95f, 1.05f) ||
        !in(t.hg_offset_g[a], -2.0f, 2.0f))
      return false;
  }
  t.rms_g = getf(p + 40);
  t.max_g = getf(p + 44);
  t.positions = p[48];
  memcpy(&t.boot, p + 52, 4);
  t.temp_c = getf(p + 56);
  if (!in(t.rms_g, 0.0f, 1.0f) || !in(t.max_g, 0.0f, 1.0f) || t.positions < 6) return false;
  c = t;
  return true;
}

}  // namespace sc
