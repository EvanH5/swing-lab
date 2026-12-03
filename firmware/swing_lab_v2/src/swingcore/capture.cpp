#include "capture.h"
#include <math.h>

namespace sc {

void SwingCapture::begin(PackedRow *buf, uint32_t capacity, const CaptureConfig &cfg, const real bias[3]) {
  buf_ = buf;
  cap_ = capacity;
  head_ = count_ = dropped_ = 0;
  t_first_ = t_last_ = 0;
  cfg_ = cfg;
  DetectorConfig dc;
  dc.lsb_per_dps = 1 / cfg.gyro_dps_per_lsb;
  dc.ema_alpha = 1 - (real)pow((real)0.5, (real)1000 / cfg.odr_hz);
  dc.bin_us = 5000;
  dc.post_peak_ms = cfg.post_peak_ms;
  dc.trigger_dps = cfg.trigger_dps;
  det_.begin(dc, bias);
  state_ = CAP_ARMED;
  first_out_ = n_out_ = t_out0_ = 0;
  pre_short_ = false;
  take_us_ = peak_us_ = 0;
  t0_ = 0;
  last_i_ = 0xFFFFFFFFUL;
  last_t_ = 0;
  tempo_.status = TEMPO_BUFFER_SHORT;
}

CaptureState SwingCapture::push(const V2Row &r) {
  if (state_ == CAP_DONE) return state_;
  PackedRow p;
  uint32_t d = count_ ? r.t_us - t_last_ : 0;
  p.dt_us = (uint16_t)(d > 65535 ? 65535 : d);
  for (int i = 0; i < 3; i++) { p.g[i] = r.g[i]; p.a[i] = r.a[i]; p.h[i] = r.h[i]; }
  if (count_ == cap_) {                         // overwrite the oldest
    uint32_t oldest = head_;                    // == the slot we're about to write
    uint32_t next = (oldest + 1) % cap_;
    t_first_ += buf_[next].dt_us;               // the new oldest row's time
    dropped_++;
  } else {
    if (count_ == 0) { t_first_ = r.t_us; t0_ = r.t_us; }
    count_++;
  }
  buf_[head_] = p;
  head_ = (head_ + 1) % cap_;
  t_last_ = r.t_us;
  int32_t g[3] = {r.g[0], r.g[1], r.g[2]};
  bool done = det_.step(g, r.t_us - t0_);
  if (state_ == CAP_ARMED && det_.swinging()) state_ = CAP_SWINGING;
  if (done) finish();
  return state_;
}

void SwingCapture::finish() {
  state_ = CAP_DONE;
  static uint16_t prof[RING_LEN];
  det_.copyProfile(prof);
  tempo_ = analyzeTempo(prof, det_.size(), true);
  uint32_t off_ms = (det_.binsTotal() - det_.size()) * BIN_MS;
  peak_us_ = t0_ + (off_ms + BIN_MS * (uint32_t)tempo_.peak) * 1000;
  take_us_ = tempo_.status == TEMPO_OK ? t0_ + (off_ms + BIN_MS * (uint32_t)tempo_.start) * 1000 : 0;
  // keep from takeaway - pre_takeaway_ms (or the oldest row) to the end
  uint32_t want = take_us_ > cfg_.pre_takeaway_ms * 1000 ? take_us_ - cfg_.pre_takeaway_ms * 1000 : 0;
  pre_short_ = tempo_.status == TEMPO_OK && want < t_first_;   // the ring didn't reach back far enough
  uint32_t oldest = count_ == cap_ ? head_ : 0;
  uint32_t t = t_first_, i = 0;
  while (i < count_ && t < want) {              // walk forward to the first row at/after "want"
    i++;
    if (i < count_) t += buf_[(oldest + i) % cap_].dt_us;
  }
  if (i >= count_) i = 0;
  first_out_ = (oldest + i) % cap_;
  n_out_ = count_ - i;
  t_out0_ = t;
  for (uint32_t k = 0; k < n_out_; k++) {        // time index for random access
    if (k) t += buf_[(first_out_ + k) % cap_].dt_us;
    if (k % TIDX_STEP == 0 && k / TIDX_STEP < TIDX_MAX) tidx_[k / TIDX_STEP] = t;
  }
  last_i_ = 0xFFFFFFFFUL;
}

V2Row SwingCapture::row(uint32_t i) const {
  // times are rebuilt from the deltas (rows are normally read in order)
  uint32_t t;
  if (i == 0) t = t_out0_;
  else if (i == last_i_) t = last_t_;
  else if (i == last_i_ + 1) t = last_t_ + buf_[(first_out_ + i) % cap_].dt_us;
  else {
    uint32_t b = i / TIDX_STEP;
    if (b >= TIDX_MAX) b = TIDX_MAX - 1;
    uint32_t k0 = b * TIDX_STEP;
    t = tidx_[b];
    for (uint32_t k = k0 + 1; k <= i; k++) t += buf_[(first_out_ + k) % cap_].dt_us;
  }
  last_i_ = i;
  last_t_ = t;
  const PackedRow &p = buf_[(first_out_ + i) % cap_];
  V2Row r;
  r.t_us = t;
  for (int k = 0; k < 3; k++) { r.g[k] = p.g[k]; r.a[k] = p.a[k]; r.h[k] = p.h[k]; }
  return r;
}

}  // namespace sc
