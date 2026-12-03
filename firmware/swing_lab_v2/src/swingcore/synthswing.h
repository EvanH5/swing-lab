// A synthetic swing as sensor rows, for a dry run of the board's whole swing pipeline without
// moving the board ('S' on the board: no one at the desk, 2026-11-26) and for the host test
// that predicts what the board should print. Not a real swing: one rotation axis (gyro x),
// gravity on z, no noise.
//   0-3000 ms   still (arming: 1.5 s settle + 0.5 s still check, then 1 s armed before the takeaway)
//   3000-4200   backswing: +x, a half sine up to 300 dps
//   4200-4300   pause at the top (rate 0)
//   4300-4700   downswing: -x, ramping to -1500 dps at "impact" (4700)
//   4700-5075   slowing down to 0, then still
#pragma once
#include <math.h>
#include "v2swing.h"

namespace sc {

inline real synthSwingDps(real t_ms) {
  if (t_ms < 3000) return 0;
  if (t_ms < 4200) return (real)300 * (real)sin((real)3.14159265 * (t_ms - 3000) / 1200);
  if (t_ms < 4300) return 0;
  if (t_ms < 4700) return (real)-1500 * (t_ms - 4300) / 400;
  if (t_ms < 5075) return (real)-1500 + 4 * (t_ms - 4700);
  return 0;
}

// Row k at odr_hz (counts at the v2 scales).
inline V2Row synthSwingRow(uint32_t k, real odr_hz) {
  V2Row r = {};
  r.t_us = (uint32_t)((real)k * (real)1e6 / odr_hz + (real)0.5);
  real dps = synthSwingDps((real)r.t_us / 1000);
  real c = dps * 1000 / V2_GYRO_MDPS_PER_LSB;
  r.g[0] = (int16_t)(c < 0 ? c - (real)0.5 : c + (real)0.5);
  r.a[2] = (int16_t)(1000 / V2_XL_MG_PER_LSB + (real)0.5);
  r.h[2] = (int16_t)(1000 / V2_HG_MG_PER_LSB + (real)0.5);
  return r;
}

const uint32_t SYNTH_SWING_MS = 8000;   // rows to feed (the capture ends ~300 ms after the peak)

}  // namespace sc
