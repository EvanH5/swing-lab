// Per-swing health and range statistics, counted on the unfiltered samples.
// v1: max |gyro| per axis, gyro/accel clip counts, accel vector peak, first
// accel clip time. Clip limits are set per channel from its full scale (v1
// used |raw| >= 32700; the v2 gyro at +/-4000 dps tops out at +/-28571 counts).
#pragma once
#include "config.h"

namespace sc {

struct ChannelStats {
  int32_t  clip_raw;          // |raw| >= this counts as clipped
  uint32_t max_abs[3];        // counts
  uint32_t clip_samples;      // samples with any axis clipped
  uint32_t clip_axis[3];      // per axis
  real     peak_sq;           // peak x^2+y^2+z^2, counts^2
  uint32_t first_clip_ms;     // NONE if never
  static const uint32_t NONE = 0xFFFFFFFFUL;

  void begin(int32_t clip) {
    clip_raw = clip;
    for (int i = 0; i < 3; i++) { max_abs[i] = 0; clip_axis[i] = 0; }
    clip_samples = 0;
    peak_sq = 0;
    first_clip_ms = NONE;
  }
  void add(const int32_t v[3], uint32_t t_ms) {
    bool any = false;
    real sq = 0;
    for (int i = 0; i < 3; i++) {
      int32_t a = v[i] < 0 ? -v[i] : v[i];
      if (v[i] == -32768) a = 32767;          // v1's absRaw()
      if ((uint32_t)a > max_abs[i]) max_abs[i] = (uint32_t)a;
      if (v[i] >= clip_raw || v[i] <= -clip_raw) { any = true; clip_axis[i]++; }
      sq += (real)v[i] * (real)v[i];
    }
    if (sq > peak_sq) peak_sq = sq;
    if (any) {
      clip_samples++;
      if (first_clip_ms == NONE) first_clip_ms = t_ms;
    }
  }
};

// Clip limit from a full scale: counts at full scale minus a small margin.
inline int32_t clipFromFullScale(real full_scale, real units_per_lsb) {
  real counts = full_scale / units_per_lsb;
  if (counts > (real)32767) counts = (real)32767;
  return (int32_t)(counts * (real)0.998);      // 32767 * 0.998 = 32701 ~ v1's 32700
}

struct SwingHealth {
  uint32_t read_failures = 0;   // bus reads that failed (after retry)
  uint32_t timing_overruns = 0; // loop iterations that missed their slot
  uint32_t sample_gaps = 0;     // missing samples found from timestamps / counter
  uint32_t fifo_overruns = 0;   // v2 FIFO overflow events
};

}  // namespace sc
