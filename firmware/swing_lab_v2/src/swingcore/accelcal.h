// Low-g accelerometer calibration (B6): offset + scale per axis from still
// positions, least-squares fit of |(m - offset) / scale| = 1 g (Gauss-Newton), the
// same "diag" model as analysis/accel_calibration.py. The board stores the result
// in flash; corrected = (raw_g - offset) / scale.
// Use at least 6 positions, ideally each axis up and down once (the project notes'
// 6-position routine), plus a few odd angles.
#pragma once
#include "config.h"

namespace sc {

struct AccelCal {
  bool ok = false;
  real offset[3] = {0, 0, 0};
  real scale[3] = {1, 1, 1};
  real rms_g = 0;       // |corrected| - 1 over the positions used
  real max_g = 0;
  uint8_t iterations = 0;
};

// means: n still-position means in g (sensor axes). Needs n >= 6.
AccelCal fitAccelCal(const real (*means)[3], uint16_t n);

// True when the positions point each axis up and down at least once (|component| > 0.7 g
// both ways), so offset and scale are both pinned down.
bool calCoversAxes(const real (*means)[3], uint16_t n);

// Calibration as stored in the flash meta blob (DeviceMeta::cal, first 64 bytes; the rest is
// kept for the club axes). Versioned little-endian format (64 bytes, version 1):
//   0  u16 version (1)          2  u16 length (64)
//   4  f32 xl_offset_g[3]       16 f32 xl_scale[3]       (corrected = (raw_g - offset) / scale)
//   28 f32 hg_offset_g[3]       (high-g minus corrected low-g, mean over the positions)
//   40 f32 rms_g   44 f32 max_g (|corrected| - 1 over the positions)
//   48 u8 positions, 3 x 0      52 u32 boot (restart count when saved)
//   56 f32 temp_c               60 u32 reserved (0)
const uint16_t CAL_VERSION = 1;
const uint16_t CAL_BYTES = 64;

struct StoredCal {
  float xl_offset_g[3] = {0, 0, 0};
  float xl_scale[3] = {1, 1, 1};
  float hg_offset_g[3] = {0, 0, 0};
  float rms_g = 0, max_g = 0, temp_c = 0;
  uint8_t positions = 0;
  uint32_t boot = 0;
};

uint16_t encodeCal(const StoredCal &c, uint8_t *out);   // writes CAL_BYTES
// False (c unchanged) for an empty blob, another version, or values out of range
// (offset > 0.1 g, scale outside 0.95-1.05, high-g offset > 2 g, NaN).
bool decodeCal(const uint8_t *p, uint16_t n, StoredCal &c);

}  // namespace sc
