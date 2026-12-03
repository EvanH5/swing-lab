// The sensor's clock against the board's crystal (G1). The sensor stamps its FIFO rows with
// its own clock, which runs a little fast or slow (bench board: +0.73 %). The FIFO parser
// corrects most of that with the chip's INTERNAL_FREQ_FINE reading; this measures what's
// left: the sensor's TIMESTAMP register and the board's micros() read together at the
// start of an arming and again when the swing is captured (a few seconds apart; each read
// pair is good to ~10 us, so a 3 s span gives a few ppm).
#pragma once
#include <stdint.h>

namespace sc {

class ClockCheck {
 public:
  void start(uint32_t ticks, uint32_t us) { t0_ = ticks; u0_ = us; t1_ = ticks; u1_ = us; started_ = true; }
  void sample(uint32_t ticks, uint32_t us) { if (started_) { t1_ = ticks; u1_ = us; } }
  uint32_t spanUs() const { return started_ ? u1_ - u0_ : 0; }
  bool ok(uint32_t min_span_us = 1000000) const { return started_ && spanUs() >= min_span_us; }
  // (sensor time with this count length / board time - 1) in ppm: 0 = the count length
  // matches the crystal. +7300 = the sensor time runs 0.73 % long.
  float ppm(uint32_t tick_ps) const {
    if (!ok(1)) return 0;
    double sensor_us = (double)(uint32_t)(t1_ - t0_) * (double)tick_ps / 1e6;
    return (float)((sensor_us / (double)spanUs() - 1.0) * 1e6);
  }
  // The count length the crystal measured (ps), for comparison.
  uint32_t measuredTickPs() const {
    uint32_t dt = t1_ - t0_;
    return dt ? (uint32_t)((double)spanUs() * 1e6 / (double)dt + 0.5) : 0;
  }

 private:
  uint32_t t0_ = 0, u0_ = 0, t1_ = 0, u1_ = 0;
  bool started_ = false;
};

}  // namespace sc
