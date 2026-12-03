// Gyro bias from still data.
//  - ArmingCal: v1's doCalibration() (0.5 s at arming, integer bias, fails if
//    any axis wobbles more than STILL_DPS).
//  - stillestWindow(): analysis/raw_tempo.py's still_bias() (stillest 500-sample
//    window of a recording, searched in steps of 50), for replaying raw captures.
#pragma once
#include "config.h"

namespace sc {

class ArmingCal {
 public:
  void begin() {
    for (int i = 0; i < 3; i++) { sumg_[i] = suma_[i] = 0; gmin_[i] = INT32_MAX_; gmax_[i] = -INT32_MAX_; }
    n_ = 0;
  }
  void add(const int32_t g[3], const int32_t a[3]) {
    for (int i = 0; i < 3; i++) {
      sumg_[i] += g[i]; suma_[i] += a[i];
      if (g[i] < gmin_[i]) gmin_[i] = g[i];
      if (g[i] > gmax_[i]) gmax_[i] = g[i];
    }
    n_++;
  }
  uint32_t count() const { return n_; }
  // Largest per-axis wobble (max - min) in counts, and which axis.
  int32_t wobble(int *axis) const {
    int32_t w = 0; int ax = 0;
    for (int i = 0; i < 3; i++) if (gmax_[i] - gmin_[i] > w) { w = gmax_[i] - gmin_[i]; ax = i; }
    if (axis) *axis = ax;
    return w;
  }
  bool still(real lsb_per_dps, real still_dps = STILL_DPS) const {
    return wobble(0) <= (int32_t)(still_dps * lsb_per_dps);
  }
  // v1 bias: integer mean (C division truncates toward zero, like the sketch).
  void gyroBiasInt(int32_t out[3]) const { for (int i = 0; i < 3; i++) out[i] = (int32_t)(sumg_[i] / (int64_t)n_); }
  void accelMean(real out[3]) const { for (int i = 0; i < 3; i++) out[i] = (real)suma_[i] / (real)n_; }
  void gyroMean(real out[3]) const { for (int i = 0; i < 3; i++) out[i] = (real)sumg_[i] / (real)n_; }

 private:
  static const int32_t INT32_MAX_ = 2147483647;
  int64_t sumg_[3], suma_[3];
  int32_t gmin_[3], gmax_[3];
  uint32_t n_;
};

struct StillWindow {
  uint32_t start;       // index of the first sample
  real spread_dps;      // largest |g - mean| over the window, dps
  real bias[3];         // mean, counts
};

// g = n samples of 3 axes (counts). win = 500, step = 50 as raw_tempo.py.
// Returns false if n <= win.
bool stillestWindow(const int32_t (*g)[3], uint32_t n, real lsb_per_dps, StillWindow &out,
                    uint32_t win = 500, uint32_t step = 50);

}  // namespace sc
