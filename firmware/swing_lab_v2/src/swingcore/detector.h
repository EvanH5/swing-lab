// Swing detector: the v1 swing-mode pipeline (swing_lab.ino armedStep()).
//   bias removal -> 3-point median per axis -> magnitude -> EMA -> max per bin
//   -> 200 Hz profile ring; trigger above TRIGGER_DPS, done POST_PEAK_MS after
//   the peak.
// The sample time is passed in, so lost samples keep their place (as in
// analysis/raw_tempo.py, which times by the stream counter).
#pragma once
#include "config.h"

namespace sc {

struct DetectorConfig {
  real     lsb_per_dps   = V1_LSB_PER_DPS;  // gyro counts per dps
  real     trigger_dps   = TRIGGER_DPS;
  uint32_t post_peak_ms  = POST_PEAK_MS;
  real     ema_alpha     = EMA_ALPHA_1KHZ;
  // Bin by sample count (v1: 5 samples at 1 kHz). 0 = bin by time instead
  // (bin_us), for sample rates that don't divide 5 ms evenly (v2 1.92 kHz).
  uint8_t  bin_samples   = 5;
  uint32_t bin_us        = 0;
};

// Median of three, same as v1's median3().
template <typename T> inline T median3(T a, T b, T c) {
  T lo = a < b ? a : b;
  T hi = a < b ? b : a;
  T m = hi < c ? hi : c;
  return lo > m ? lo : m;
}

class Detector {
 public:
  void begin(const DetectorConfig &cfg, const real bias_counts[3]);

  // One gyro sample in raw counts at time t_us since arming.
  // Returns true once the swing is complete (POST_PEAK_MS after the peak).
  bool step(const int32_t g[3], uint32_t t_us);

  // Profile access: i = 0 is the oldest stored bin.
  uint16_t size() const { return filled_; }
  uint16_t prof(uint16_t i) const;
  void copyProfile(uint16_t *out) const;      // out must hold size() values
  uint32_t binsTotal() const { return total_; }  // bins made since begin()

  bool  swinging() const { return swinging_; }
  real  peak() const { return peak_; }        // filtered peak, dps
  uint32_t peakMs() const { return peak_ms_; }
  real  ema() const { return ema_; }

 private:
  void closeBin();

  DetectorConfig cfg_;
  real     bias_[3];
  real     hist_[3][3];
  real     ema_;
  real     binmax_;
  uint8_t  bincount_;
  uint32_t bin_end_us_;
  uint16_t ring_[RING_LEN];
  uint16_t head_, filled_;
  uint32_t total_;
  bool     swinging_;
  real     peak_;
  uint32_t peak_ms_;
};

}  // namespace sc
