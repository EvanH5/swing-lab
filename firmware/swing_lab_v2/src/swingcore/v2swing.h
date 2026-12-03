// v2 swing analysis (LSM6DSV320X data): alignment to club axes, address angles,
// impact from the high-g accel, orientation from address to impact, club speed
// three ways, per-swing health. Hardware-independent; inputs are raw counts.
//
// ALL OUTPUTS ARE ESTIMATES until checked against a reference (radar, angle gauge,
// 240 fps video, launch monitor) and scored against Measurable performance goals.
#pragma once
#include "config.h"
#include "orient.h"
#include "phases.h"
#include "tempo.h"

namespace sc {

struct V2Row {
  uint32_t t_us;
  int16_t g[3], a[3], h[3];
};

// Read access to a swing's rows. On the board the analysis reads straight from the
// capture ring (SwingCapture): 131 KB of rows can't be copied into the RAM that's left.
// Rows are mostly read in order; a reader should make that the fast case.
class RowReader {
 public:
  virtual ~RowReader() {}
  virtual uint32_t size() const = 0;
  virtual V2Row row(uint32_t i) const = 0;
};

// Rows in an array (host tests, replays).
class ArrayRows : public RowReader {
 public:
  ArrayRows(const V2Row *rows, uint32_t n) : p_(rows), n_(n) {}
  uint32_t size() const override { return n_; }
  V2Row row(uint32_t i) const override { return p_[i]; }
 private:
  const V2Row *p_;
  uint32_t n_;
};

struct V2Scales {
  real odr_hz = 1920;
  real gyro_dps_per_lsb = V2_GYRO_MDPS_PER_LSB / 1000;
  real xl_g_per_lsb = V2_XL_MG_PER_LSB / 1000;
  real hg_g_per_lsb = V2_HG_MG_PER_LSB / 1000;
  real gyro_fs_dps = 4000, xl_fs_g = 16, hg_fs_g = 320;
  // low-g accel calibration (6-position fit, stored in flash):
  //   g = (counts * lsb - offset) / scale
  real xl_offset_g[3] = {0, 0, 0};
  real xl_scale[3] = {1, 1, 1};
  // detector trigger (the club setting; v1: 600 dps)
  real trigger_dps = TRIGGER_DPS;
};

// Low-g acceleration of a row in g, calibration applied: (counts * lsb - offset) / scale.
// (What the analysis uses for address gravity and the integrated speed.)
Vec3 lowG(const V2Row &r, const V2Scales &s);

// The stored accel calibration (accelcal.h, flash) into the analysis scales.
struct StoredCal;
void applyCal(const StoredCal &c, V2Scales &s);

// Club directions in sensor axes (from the alignment calibration).
struct ClubAxes {
  bool ok = false;
  Vec3 shaft;     // toward the grip
  Vec3 face;      // face normal, out of the face
  Vec3 toe;       // face x shaft (heel -> toe, roughly)
  real roll_spread_deg = 0;   // how far the roll axis wandered (quality)
};

// Settings the user can change (assumed until measured).
struct ClubSettings {
  real grip_to_face_m = (real)0.89;   // hands (grip centre) to face centre
  real grip_speed_mps = (real)6.2;    // step 9 video: 5.7-6.8 m/s at impact (assumed)
  Vec3 sensor_to_face_m = {0, 0, 0};  // face centre minus sensor position, sensor axes
};

struct AddressAngles {
  real loft_deg;   // face normal elevation (presented loft)
  real lie_deg;    // shaft elevation
  real face_deg;   // face turned vs square to the shaft (+ = closed, right-hander)
};

struct V2Result {
  bool ok = false;
  const char *why = "";
  // false: no club alignment yet (bench, before G2). Tempo, phases, impact, address
  // gravity, speed c at the sensor and health are still found; the club angles, path /
  // attack and speeds a and b need the club axes and are left at 0.
  bool aligned = false;
  // tempo (v1 method on the 5 ms profile) and phases at sample resolution
  Tempo tempo;
  uint32_t v1_start_ms = 0, v1_top_ms = 0, v1_peak_ms = 0;
  uint32_t profile_t0_ms = 0;   // time of profile bin 0 on the rows' clock (ms from the first row)
  // phase events at sample resolution, ms from the first row (-1 = not found)
  real address_start_ms = -1, takeaway_ms = -1, top_ms = -1, top_valley_ms = -1, finish_ms = -1;
  Phases ph;
  // address
  Vec3 up_address;            // gravity direction at address, sensor axes
  AddressAngles address;
  // impact
  bool ball = false;          // high-g shock found
  int32_t impact = -1;        // sample index used as impact
  real impact_ms = 0, impact_shock_g = 0;
  real face_deg = 0, dyn_loft_deg = 0, dyn_lie_deg = 0, shaft_lean_deg = 0;
  real face_rate_dps = 0;     // rotation about the shaft at impact (+ = closing)
  // EXPERIMENTAL (C12): direction of the face-centre velocity at impact
  real path_deg = 0;          // + = in-to-out (right of the target for a right-hander)
  real attack_deg = 0;        // + = upward
  // speed, m/s: a = gyro model, b = centripetal a/w, c = integrated accel
  real speed_a_impact = 0, speed_b_impact = 0, speed_c_impact = 0;
  real speed_b_peak = 0, speed_c_peak = 0;
  real speed_b_peak_ms = 0, speed_c_peak_ms = 0;
  real w_perp_impact_dps = 0;
  // health
  uint32_t gyro_clip = 0, xl_clip = 0, hg_clip = 0, sample_gaps = 0;
  real hg_offset_g[3] = {0, 0, 0};   // high-g minus low-g at address (re-zeroed each swing)
  real gyro_bias_dps[3] = {0, 0, 0};
  // v1-compatible summary values
  real peak_filtered_dps = 0;
  real max_abs_gyro_dps[3] = {0, 0, 0};
  real xl_peak_g = 0, hg_peak_g = 0;
  int32_t xl_first_clip_ms_before_peak = -1;   // -1 = none
  const uint16_t *profile = nullptr;           // 200 Hz rate profile (detector), valid until the next call
  uint16_t profile_n = 0;
};

// Alignment from a calibration recording: a still stretch with the face flat on a
// level table (face down), then a slow roll about the shaft.
ClubAxes alignFromCal(const V2Row *rows, uint32_t n, const V2Scales &sc);

// Address angles from the gravity direction ("up", sensor axes).
AddressAngles addressAngles(Vec3 up, const ClubAxes &ax);

// Whole swing. rate_scratch: rows.size() values, caller-owned (the only copy the
// analysis makes: 27 KB for a 3.5 s capture). Gyro and times are read from the rows
// as needed. Without club axes (ax.ok false) see V2Result::aligned.
V2Result analyzeV2(const RowReader &rows, const V2Scales &sc, const ClubAxes &ax,
                   const ClubSettings &set, real *rate_scratch);

}  // namespace sc
