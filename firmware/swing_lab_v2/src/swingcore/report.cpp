#include "report.h"
#include <stdio.h>

namespace sc {

// Own number formatting: newlib-nano's printf may lack %f on the board. buf: >= 16 chars.
static const char *fnum(char *buf, real v, int dec) {
  if (v != v) { snprintf(buf, 16, "nan"); return buf; }
  uint32_t scale = 1;
  for (int i = 0; i < dec; i++) scale *= 10;
  bool neg = v < 0;
  real av = neg ? -v : v;
  uint32_t sc_ = (uint32_t)(av * (real)scale + (real)0.5);
  if (sc_ == 0) neg = false;                       // no "-0.00"
  if (dec > 0)
    snprintf(buf, 16, "%s%lu.%0*lu", neg ? "-" : "", (unsigned long)(sc_ / scale), dec, (unsigned long)(sc_ % scale));
  else
    snprintf(buf, 16, "%s%lu", neg ? "-" : "", (unsigned long)sc_);
  return buf;
}

static void kv(Out &o, const char *k, const char *v) {
  o.write("# "); o.write(k); o.write(": "); o.write(v); o.write("\n");
}
static void kvr(Out &o, const char *k, real v, int dec) { char b[32]; kv(o, k, fnum(b, v, dec)); }
static void kvu(Out &o, const char *k, unsigned long v) { char b[16]; snprintf(b, sizeof b, "%lu", v); kv(o, k, b); }
static void kv3(Out &o, const char *k, const real *v, int dec) {
  char a[32], b[32], c[32], line[110];
  snprintf(line, sizeof line, "%s,%s,%s", fnum(a, v[0], dec), fnum(b, v[1], dec), fnum(c, v[2], dec));
  kv(o, k, line);
}

void writeSwingReport(Out &o, const V2Result &r, const V2Scales &sc, const ReportInfo &info) {
  char line[160];
  o.write("SWING_BEGIN\n");
  snprintf(line, sizeof line, "# fw: %s\n", info.fw);
  o.write(line);
  char odr[16];
  fnum(odr, sc.odr_hz, 2);   // the real rate (1932.48 on the bench board), not rounded
  snprintf(line, sizeof line, "# cfg: trigger_dps=%d start_dps=%d bin_ms=%d odr_hz=%s gyro_fs_dps=%d xl_fs_g=%d hg_fs_g=%d\n",
           (int)TRIGGER_DPS, (int)START_DPS, (int)BIN_MS, odr, (int)sc.gyro_fs_dps, (int)sc.xl_fs_g, (int)sc.hg_fs_g);
  o.write(line);
  // ---- v1 keys (same names as swing_lab v1)
  kv3(o, "gyro_bias_dps", r.gyro_bias_dps, 3);
  real up[3] = {r.up_address.x, r.up_address.y, r.up_address.z};
  kv3(o, "address_accel_g", up, 3);
  kvr(o, "peak_rate_dps(filtered)", r.peak_filtered_dps, 0);
  kv3(o, "max_abs_gyro_dps_xyz", r.max_abs_gyro_dps, 0);
  kvu(o, "gyro_clip_samples", r.gyro_clip);
  kvr(o, "accel_peak_g", r.xl_peak_g, 1);
  kvu(o, "accel_clip_samples", r.xl_clip);
  if (r.xl_first_clip_ms_before_peak < 0) kv(o, "accel_first_clip_ms_before_peak", "none");
  else kvu(o, "accel_first_clip_ms_before_peak", (unsigned long)r.xl_first_clip_ms_before_peak);
  kvu(o, "bus_read_failures", info.bus_read_failures);
  kvu(o, "timing_overruns", info.fifo_overruns);
  if (r.tempo.status == TEMPO_OK) {
    real back = (real)(r.v1_top_ms - r.v1_start_ms), down = (real)(r.v1_peak_ms - r.v1_top_ms);
    // on the profile's clock (bin 0 = 0 ms), as v1 reports them; + v2_profile_t0_ms = raw clock
    kvu(o, "tempo_start_ms", r.v1_start_ms - r.profile_t0_ms);
    kvu(o, "tempo_top_ms", r.v1_top_ms - r.profile_t0_ms);
    kvu(o, "tempo_peak_ms(impact proxy)", r.v1_peak_ms - r.profile_t0_ms);
    kvr(o, "backswing_ms", back, 0);
    kvr(o, "downswing_ms", down, 0);
    kvr(o, "tempo_ratio", back / down, 2);
  } else {
    snprintf(line, sizeof line, "# tempo: not computed - %s\n", tempoReason(r.tempo.status));
    o.write(line);
  }
  // ---- v2 keys: every value is an estimate until checked against a reference
  kv(o, "v2_status", !r.ok ? r.why
                            : r.aligned ? "ok (all v2_ values are estimates)"
                                        : "ok - no club alignment yet (club angles, path/attack and speeds a/b need it; "
                                          "v2_ values are estimates)");
  if (r.ok) {
    const Phases &p = r.ph;
    kvr(o, "v2_ratio_1ms", p.ratio_rev, 3);
    kvr(o, "v2_backswing_1ms", p.back_rev_ms, 1);
    kvr(o, "v2_downswing_1ms", p.down_rev_ms, 1);
    kvr(o, "v2_pause_ms", p.pause_ms, 0);
    kvr(o, "v2_transition_ms", p.transition_ms, 0);
    kvr(o, "v2_impact_ms", r.impact_ms, 2);
    // event times on the raw block's clock (ms from its first row), -1 = not found
    kvr(o, "v2_address_start_ms", r.address_start_ms, 2);
    kvr(o, "v2_takeaway_ms", r.takeaway_ms, 2);
    kvr(o, "v2_top_ms", r.top_ms, 2);
    kvr(o, "v2_top_valley_ms", r.top_valley_ms, 2);
    kvr(o, "v2_finish_ms", r.finish_ms, 2);
    kv(o, "v2_ball", r.ball ? "yes" : "no");
    kvr(o, "v2_impact_shock_g", r.impact_shock_g, 0);
  }
  if (r.ok && r.aligned) {
    const Phases &p = r.ph;
    kvr(o, "v2_address_loft_deg", r.address.loft_deg, 2);
    kvr(o, "v2_address_lie_deg", r.address.lie_deg, 2);
    kvr(o, "v2_address_face_deg", r.address.face_deg, 2);
    kvr(o, "v2_face_deg", r.face_deg, 2);
    kvr(o, "v2_dyn_loft_deg", r.dyn_loft_deg, 2);
    kvr(o, "v2_dyn_lie_deg", r.dyn_lie_deg, 2);
    kvr(o, "v2_shaft_lean_deg", r.shaft_lean_deg, 2);
    kvr(o, "v2_face_rate_dps", r.face_rate_dps, 0);
    kvr(o, "v2_path_deg_experimental", r.path_deg, 1);
    kvr(o, "v2_attack_deg_experimental", r.attack_deg, 1);
    kvr(o, "v2_speed_a_mps", r.speed_a_impact, 2);
    kvr(o, "v2_speed_b_mps", r.speed_b_impact, 2);
    kvr(o, "v2_backswing_roll_deg", p.back_roll_deg, 1);
  }
  if (r.ok) {
    const Phases &p = r.ph;
    kvr(o, "v2_speed_c_mps", r.speed_c_impact, 2);
    kvr(o, "v2_speed_c_peak_mps", r.speed_c_peak, 2);
    kvr(o, "v2_speed_c_peak_ms", r.speed_c_peak_ms, 1);
    kvr(o, "v2_backswing_turn_deg", p.back_total_deg, 1);
  }
  // health: always (also when no tempo was found)
  kvr(o, "v2_hg_peak_g", r.hg_peak_g, 1);
  kvu(o, "v2_hg_clip_samples", r.hg_clip);
  kvu(o, "v2_sample_gaps", r.sample_gaps);
  if (info.ts_us_per_tick > 0) kvr(o, "v2_clock_us_per_tick", info.ts_us_per_tick, 4);
  if (info.clock_checked) kvr(o, "v2_clock_check_ppm", info.clock_check_ppm, 0);
  if (info.analysis_ms >= 0) kvu(o, "v2_analysis_ms", (unsigned long)info.analysis_ms);
  kv(o, "v2_capture", info.cut_short ? "cut short: the sensor stopped mid-swing"
                     : info.pre_short ? "short: less than 1 s before the takeaway" : "ok");
  kvu(o, "v2_sensor_resets", info.sensor_resets);
  if (info.temp_c > -100) kvr(o, "v2_temp_c", info.temp_c, 1);
  if (info.battery_v > 0) kvr(o, "v2_battery_v", info.battery_v, 2);
  // time of profile bin 0 on the raw block's clock (tempo_*_ms above are on the profile's clock)
  kvu(o, "v2_profile_t0_ms", r.profile_t0_ms);
  // ---- profile
  o.write("t_ms,rate_dps\n");
  for (uint16_t i = 0; i < r.profile_n; i++) {
    snprintf(line, sizeof line, "%u,%u\n", (unsigned)(i * BIN_MS), (unsigned)r.profile[i]);
    o.write(line);
  }
  o.write("SWING_END\n");
}

void writeRawBlock(Out &o, const RowReader &rows, const V2Scales &sc, uint32_t swing_no, int16_t temp_raw) {
  const uint32_t n = rows.size();
  char line[160], a[16], b[16], c[16], d[16];
  snprintf(line, sizeof line, "RAW_BEGIN swing=%lu rows=%lu format=1\n", (unsigned long)swing_no, (unsigned long)n);
  o.write(line);
  snprintf(line, sizeof line, "# odr_hz=%s gyro_mdps_per_lsb=%s xl_mg_per_lsb=%s hg_mg_per_lsb=%s temp_lsb_per_c=256 temp_offset_c=25\n",
           fnum(a, sc.odr_hz, 2), fnum(b, sc.gyro_dps_per_lsb * 1000, 3), fnum(c, sc.xl_g_per_lsb * 1000, 4),
           fnum(d, sc.hg_g_per_lsb * 1000, 4));
  o.write(line);
  o.write("t_us,gx,gy,gz,ax,ay,az,hx,hy,hz,temp\n");
  uint32_t t0 = n ? rows.row(0).t_us : 0;
  for (uint32_t i = 0; i < n; i++) {
    const V2Row r = rows.row(i);
    snprintf(line, sizeof line, "%lu,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n", (unsigned long)(r.t_us - t0), r.g[0], r.g[1],
             r.g[2], r.a[0], r.a[1], r.a[2], r.h[0], r.h[1], r.h[2], temp_raw);
    o.write(line);
  }
  o.write("RAW_END\n");
}

}  // namespace sc
