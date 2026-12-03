// swingcore: hardware-independent swing logic for swing_lab v2.
// Compiles for the XIAO nRF52840 (Arduino) and on the Mac (host tests).
// No Arduino headers anywhere in swingcore/.
#pragma once
#include <stdint.h>

// The host tests build twice: SC_REAL=double (bit-for-bit against the Python
// reference scripts) and SC_REAL=float (what the nRF52's FPU runs).
#ifndef SC_REAL
#define SC_REAL float
#endif

namespace sc {

typedef SC_REAL real;

// v1 (swing_lab.ino) values. Kept here so the v1 port and v2 share them.
const real     V1_LSB_PER_DPS = (real)16.4;  // MPU-6050 at +/-2000 dps
const real     TRIGGER_DPS    = 600;         // downswing detected above this
const real     START_DPS      = 20;          // takeaway threshold
const uint32_t POST_PEAK_MS   = 250;         // stop this long after the peak
const real     EMA_ALPHA_1KHZ = (real)0.5;   // v1 smoothing at 1 kHz
const real     STILL_DPS      = 10;          // max wobble during arming calibration
const uint16_t BIN_MS         = 5;           // profile bin = 5 ms (200 Hz)
const uint16_t RING_LEN       = 500;         // 500 bins = 2.5 s of profile

// v2 sensor (LSM6DSV320X), sensitivities from ST's lsm6dsv320x-pid driver.
// To be checked against the datasheet before they're trusted.
const real V2_GYRO_MDPS_PER_LSB = (real)140.0;    // +/-4000 dps
const real V2_XL_MG_PER_LSB     = (real)0.488;    // low-g +/-16 g
const real V2_HG_MG_PER_LSB     = (real)10.417;   // high-g +/-320 g

}  // namespace sc
