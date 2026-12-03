// Swing phases from full-rate gyro data (v1 raw 1 kHz captures; v2 raw swings).
//
// The v1 tempo events (5 ms bins, analyzeTempo) are the anchors; this refines
// them to sample resolution and adds the phases the bins can't give:
//   address     still stretch (rate < start_dps) that ends at the takeaway
//   takeaway    last sample <= start_dps before the backswing maximum (rate
//               smoothed over 15 samples, like v1's 3-bin mean)
//   top         (a) valley of the filtered rate magnitude (v1's top, refined)
//               (b) reversal of the backswing rotation: the rate along the
//                   backswing's mean rotation axis crosses zero (step 8)
//   transition  pause = time around the top with rate < pause_frac x the
//               backswing maximum rate (the top is a V, ~20-30 dps at the bottom);
//               transition = backswing reversal -> rate above 25 % of peak
//   impact      peak of the filtered rate (impact proxy; v2: high-g spike)
//   finish      club back to rest: rate < finish_dps for finish_hold_ms
// plus backswing/downswing times, tempo ratio and rotation angles from the
// integrated orientation. Every number except the v1 events is an ESTIMATE
// until it's checked against video.
#pragma once
#include "config.h"
#include "orient.h"

namespace sc {

struct PhaseConfig {
  real ema_alpha       = EMA_ALPHA_1KHZ;  // same filter as the detector
  real start_dps       = START_DPS;
  real pause_frac      = (real)0.25;      // "pause" = rate below 25 % of the backswing max
  real trans_frac      = (real)0.25;      // downswing under way above 25 % of peak
  real finish_dps      = 100;
  uint32_t finish_hold_ms = 200;
  uint32_t refine_ms   = 25;              // search window around the v1 events
  uint32_t smooth_half = 7;               // takeaway/address use a 15-sample mean (= v1's 3 x 5 ms)
};

// Gyro samples for findPhases: time (us, gaps allowed) and rotation rate (dps, bias
// removed, sensor axes). The board reads them straight from the capture ring.
class GyroSamples {
 public:
  virtual ~GyroSamples() {}
  virtual uint32_t tUs(uint32_t i) const = 0;
  virtual Vec3 w(uint32_t i) const = 0;
};

// Samples in arrays (v1 raw captures, host tests).
class GyroArrays : public GyroSamples {
 public:
  GyroArrays(const uint32_t *t_us, const real (*w)[3]) : t_(t_us), w_(w) {}
  uint32_t tUs(uint32_t i) const override { return t_[i]; }
  Vec3 w(uint32_t i) const override { return v3(w_[i][0], w_[i][1], w_[i][2]); }
 private:
  const uint32_t *t_;
  const real (*w_)[3];
};

struct PhaseInput {
  uint32_t n;
  const GyroSamples *s;    // n samples
  // v1 tempo events, ms on the same clock as t_us / 1000
  uint32_t v1_start_ms, v1_top_ms, v1_peak_ms;
  Vec3 shaft;              // shaft direction in sensor axes (unit, toward the grip); 0 = unknown
};

struct Phases {
  bool ok;
  const char *why;
  // sample indices
  int32_t address_start, takeaway, back_max, top_valley, top_reversal, impact, finish;  // -1 = not found
  int32_t pause_start, pause_end, trans_end;
  real peak_dps;
  // times, ms (on the input clock)
  real address_ms;             // still time before the takeaway
  real back_ms, down_ms, ratio;               // with top = valley (v1-like)
  real back_rev_ms, down_rev_ms, ratio_rev;   // with top = backswing reversal
  real pause_ms, transition_ms, follow_ms;    // follow = impact -> finish
  // angles, degrees (integrated from the takeaway)
  real back_total_deg;         // total club rotation takeaway -> top
  real back_shaft_swing_deg;   // how far the shaft direction turned (needs shaft)
  real back_roll_deg;          // rotation about the shaft (face opening), signed
  real impact_vs_address_deg;  // total rotation takeaway -> impact (0 = back at address)
  real impact_roll_deg;        // rotation about the shaft takeaway -> impact
};

// rate_out: n values of filtered rate magnitude (dps), caller-provided scratch.
Phases findPhases(const PhaseInput &in, const PhaseConfig &cfg, real *rate_out);

// Filtered rate magnitude, the detector's per-sample pipeline (median3 -> |w| -> EMA).
void filteredRate(const GyroSamples &s, uint32_t n, real ema_alpha, real *out);

// Shaft direction from the address gravity ("up" in sensor axes) for a sensor whose
// +X points to the heel along the face (v1 mounting): the level heel direction
// tilted up by the lie angle. Same as analysis/speed_estimate.py shaft_axis().
Vec3 shaftFromAddress(Vec3 up, real lie_deg, Vec3 heel_axis);

}  // namespace sc
