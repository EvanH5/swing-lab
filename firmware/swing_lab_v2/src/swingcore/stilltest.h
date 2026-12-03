// Still test statistics (bench test 4, v1 step 2): mean and standard deviation per axis of
// gyro, low-g and high-g counts, plus the timing of the sample stream (gaps between
// timestamps). Hardware-independent; the sketch feeds it the FIFO rows and prints it.
#pragma once
#include <math.h>
#include <stdint.h>

namespace sc {

class StillStats {
 public:
  enum Ch { GYRO = 0, XL = 1, HG = 2 };

  explicit StillStats(float period_us = 1e6f / 1920.0f) : period_us_(period_us) { reset(); }

  void reset() {
    n_ = 0; gaps_ = 0; max_step_ = 0; first_t_ = last_t_ = 0;
    for (int c = 0; c < 3; c++)
      for (int a = 0; a < 3; a++) mean_[c][a] = m2_[c][a] = 0;
  }

  // One sample (counts) at sensor time t_us.
  void add(uint32_t t_us, const int16_t g[3], const int16_t xl[3], const int16_t hg[3]) {
    if (n_ == 0) first_t_ = t_us;
    else {
      uint32_t step = t_us - last_t_;
      if (step > max_step_) max_step_ = step;
      if ((float)step > 1.5f * period_us_) gaps_++;
    }
    last_t_ = t_us;
    n_++;
    const int16_t *v[3] = {g, xl, hg};
    double inv = 1.0 / (double)n_;
    for (int c = 0; c < 3; c++)
      for (int a = 0; a < 3; a++) {        // Welford: stable over minutes of samples
        double x = (double)v[c][a], d = x - mean_[c][a];
        mean_[c][a] += d * inv;
        m2_[c][a] += d * (x - mean_[c][a]);
      }
  }

  uint32_t count() const { return n_; }
  double mean(Ch c, int axis) const { return mean_[c][axis]; }                   // counts
  double sd(Ch c, int axis) const { return n_ > 1 ? sqrt(m2_[c][axis] / (double)(n_ - 1)) : 0.0; }
  uint32_t gaps() const { return gaps_; }            // timestamp steps > 1.5 sample periods
  uint32_t maxStepUs() const { return max_step_; }
  uint32_t spanUs() const { return last_t_ - first_t_; }
  // Sample rate by the sensor's own clock (the parser's nominal 21.7 us per count).
  double rateHz() const { return n_ > 1 && spanUs() ? (double)(n_ - 1) * 1e6 / (double)spanUs() : 0.0; }

 private:
  float period_us_;
  uint32_t n_, gaps_, max_step_, first_t_, last_t_;
  double mean_[3][3], m2_[3][3];
};

}  // namespace sc
