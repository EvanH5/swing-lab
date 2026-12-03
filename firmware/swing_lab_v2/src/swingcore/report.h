// USB serial report for swing_lab_v2 (D14), compatible with v1's session_logger.py:
//
//   SWING_BEGIN
//   # key: value ...      the v1 keys (same names), then v2_* keys (all estimates)
//   t_ms,rate_dps         the 200 Hz profile, as v1
//   ...
//   SWING_END
//   RAW_BEGIN swing=N rows=M format=1
//   # odr_hz=... gyro_mdps_per_lsb=... (the v2 raw swing format header)
//   t_us,gx,gy,gz,ax,ay,az,hx,hy,hz,temp
//   ...
//   RAW_END
//
// The raw block comes after SWING_END because session_logger.py treats every line
// after "t_ms," inside a SWING block as a profile row. Outside a block it ignores
// non-# lines, so an older logger keeps working (the raw data is then only in
// serial.log).
#pragma once
#include "config.h"
#include "v2swing.h"

namespace sc {

struct Out {   // text sink (Serial on the board, a string or file on the Mac)
  virtual void write(const char *s) = 0;
  virtual ~Out() {}
};

struct ReportInfo {
  const char *fw = "swing_lab_v2";
  uint32_t swing_no = 0;
  uint32_t bus_read_failures = 0;
  uint32_t fifo_overruns = 0;
  real temp_c = -999;      // -999 = unknown
  real battery_v = -1;     // -1 = unknown
  bool pre_short = false;  // capture didn't reach 1 s before the takeaway
  // sensor clock: us per timestamp count used (from INTERNAL_FREQ_FINE; 0 = not given) and
  // what the board's crystal says about it over the arming (ppm; checked = measured)
  real ts_us_per_tick = 0;
  bool clock_checked = false;
  real clock_check_ppm = 0;
  int32_t analysis_ms = -1;   // how long the analysis took on the board (-1 = not given)
  uint32_t sensor_resets = 0; // the sensor reset (power dip) and was restarted during this arming
  bool cut_short = false;     // the sensor stopped mid-swing: the capture ends there
};

void writeSwingReport(Out &o, const V2Result &r, const V2Scales &sc, const ReportInfo &info);
void writeRawBlock(Out &o, const RowReader &rows, const V2Scales &sc, uint32_t swing_no, int16_t temp_raw);

}  // namespace sc
