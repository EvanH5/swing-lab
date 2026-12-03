#include "detector.h"
#include <math.h>

namespace sc {

void Detector::begin(const DetectorConfig &cfg, const real bias_counts[3]) {
  cfg_ = cfg;
  for (int i = 0; i < 3; i++) {
    bias_[i] = bias_counts[i];
    for (int j = 0; j < 3; j++) hist_[i][j] = 0;
  }
  ema_ = 0;
  binmax_ = 0;
  bincount_ = 0;
  bin_end_us_ = cfg.bin_us;
  for (uint16_t i = 0; i < RING_LEN; i++) ring_[i] = 0;
  head_ = filled_ = 0;
  total_ = 0;
  swinging_ = false;
  peak_ = 0;
  peak_ms_ = 0;
}

void Detector::closeBin() {
  ring_[head_] = (uint16_t)(binmax_ + (real)0.5);
  head_ = (uint16_t)((head_ + 1) % RING_LEN);
  if (filled_ < RING_LEN) filled_++;
  total_++;
  bincount_ = 0;
  binmax_ = 0;
}

bool Detector::step(const int32_t g[3], uint32_t t_us) {
  // Time-based bins (v2): a sample at or past the bin's end starts a new bin.
  if (cfg_.bin_us) {
    while (t_us >= bin_end_us_) {
      if (!bincount_) binmax_ = ema_;   // empty bin (lost samples): hold the last value
      closeBin();
      bin_end_us_ += cfg_.bin_us;
    }
  }

  // bias removal -> 3-point median per axis -> magnitude
  real sumsq = 0;
  for (int i = 0; i < 3; i++) {
    hist_[i][2] = hist_[i][1];
    hist_[i][1] = hist_[i][0];
    hist_[i][0] = (real)g[i] - bias_[i];
    real c = median3(hist_[i][0], hist_[i][1], hist_[i][2]);
    sumsq += c * c;
  }
  real mag = (real)sqrt(sumsq) / cfg_.lsb_per_dps;
  ema_ += cfg_.ema_alpha * (mag - ema_);
  if (ema_ > binmax_) binmax_ = ema_;
  bincount_++;
  if (!cfg_.bin_us && bincount_ >= cfg_.bin_samples) closeBin();

  // swing detection: trigger above trigger_dps, finish post_peak_ms after the peak
  uint32_t t_ms = t_us / 1000;
  bool done = false;
  if (!swinging_) {
    if (ema_ > cfg_.trigger_dps) { swinging_ = true; peak_ = ema_; peak_ms_ = t_ms; }
  } else {
    if (ema_ > peak_) { peak_ = ema_; peak_ms_ = t_ms; }
    if (t_ms - peak_ms_ >= cfg_.post_peak_ms) done = true;
  }
  return done;
}

uint16_t Detector::prof(uint16_t i) const {
  uint16_t base = (filled_ >= RING_LEN) ? head_ : 0;
  return ring_[(uint16_t)((base + i) % RING_LEN)];
}

void Detector::copyProfile(uint16_t *out) const {
  for (uint16_t i = 0; i < filled_; i++) out[i] = prof(i);
}

}  // namespace sc
