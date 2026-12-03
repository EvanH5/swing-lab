// Host test for the LSM6DSV320X driver and FIFO parser against a fake sensor.
//   driver_test <sim_v2.csv>
// 1. begin(): the configuration bytes are the intended ones (written out here
//    independently of configSequence), read back and verified.
// 2. Error paths: no answer (0xFF), wrong WHO_AM_I, a register that doesn't keep
//    its value.
// 3. FIFO round trip: a simulated v2 swing (swing_sim.py) encoded into FIFO words,
//    drained through the driver in watermark-sized bursts and parsed back: every
//    count identical, times within half a timestamp count (10.85 us); again with
//    every 3rd timestamp missing.
// Prints one line per check and "RESULT: PASS/FAIL".
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <string>
#include <vector>

#include "../src/sensor/lsm6dsv320x.h"
#include "../src/swingcore/stilltest.h"

using namespace lsm;

struct FakeSensor : Bus {
  uint8_t reg[256] = {0};
  std::deque<std::vector<uint8_t>> fifo;
  int stuck_reg = -1;          // register that ignores writes
  bool ovr = false;
  bool ovr_latched = false;
  uint32_t writes = 0;
  // self-test model: outputs = still reading + the test force while its bit is on
  bool st_model = false;
  bool st_no_drdy = false;     // data-ready never comes
  int16_t xl_still[3] = {120, -340, 8197}, xl_force[3] = {4098, 4098, 4098};   // +/-4 g counts
  int16_t g_still[3] = {-14, 5, 7},       g_force[3] = {2143, 2143, 2143};     // +/-4000 dps counts
  int16_t hg_still[3] = {12, -30, 1024},  hg_force[3] = {820, 820, 820};       // +/-32 g counts
  // what was set when each self-test force was switched on
  uint8_t at_xl_st[256], at_g_st[256], at_hg_st[256];
  bool xl_st_seen = false, g_st_seen = false, hg_st_seen = false;
  int16_t stOut(uint8_t base, int axis) const {
    if (base == OUTX_L_A) return (int16_t)(xl_still[axis] + ((reg[CTRL10] & 0x03) == 1 ? xl_force[axis] : 0));
    if (base == OUTX_L_G) return (int16_t)(g_still[axis] + ((reg[CTRL10] & 0x0C) == 4 ? g_force[axis] : 0));
    return (int16_t)(hg_still[axis] + ((reg[CTRL2_XL_HG] & 0x03) == 1 ? hg_force[axis] : 0));
  }
  // reset values from the datasheet register map (DS14623 Table 26)
  void resetRegs(bool keep_if) {
    uint8_t pin = reg[PIN_CTRL], ifc = reg[IF_CFG];
    memset(reg, 0, sizeof reg);
    reg[WHO_AM_I] = WHO_AM_I_VALUE;
    reg[CTRL3] = 0x44;
    reg[CTRL6] = 0x08;
    reg[PIN_CTRL] = keep_if ? pin : 0x23;
    reg[IF_CFG] = keep_if ? ifc : 0x00;
  }
  FakeSensor() { resetRegs(false); }
  bool read(uint8_t r, uint8_t *b, uint16_t n) override {
    if (r == FIFO_DATA_OUT_TAG && n == 7) {
      if (fifo.empty()) { memset(b, 0, 7); return true; }
      memcpy(b, fifo.front().data(), 7);
      fifo.pop_front();
      return true;
    }
    if (r == FIFO_STATUS1) {
      uint16_t c = (uint16_t)(fifo.size() > 511 ? 511 : fifo.size());
      b[0] = (uint8_t)c;
      if (n > 1) b[1] = (uint8_t)(((c >> 8) & 1) | (ovr ? 0x40 : 0) | (ovr_latched ? 0x08 : 0));
      ovr_latched = false;                       // cleared when FIFO_STATUS2 is read
      return true;
    }
    if (st_model && r == STATUS_REG) {
      b[0] = st_no_drdy ? 0 : (STATUS_XLDA | STATUS_GDA | STATUS_XLHGDA);
      return true;
    }
    if (st_model && (r == OUTX_L_A || r == OUTX_L_G || r == UI_OUTX_L_A_OIS_HG) && n == 6) {
      for (int a = 0; a < 3; a++) {
        uint16_t v = (uint16_t)stOut(r, a);
        b[2 * a] = (uint8_t)v; b[2 * a + 1] = (uint8_t)(v >> 8);
      }
      return true;
    }
    for (uint16_t i = 0; i < n; i++) b[i] = reg[(uint8_t)(r + i)];
    return true;
  }
  bool write(uint8_t r, uint8_t v) override {
    writes++;
    if (r == stuck_reg) return true;
    if (r == CTRL3 && (v & 0x01)) { resetRegs(true); return true; }   // SW reset keeps IF_CFG and PIN_CTRL
    reg[r] = v;
    if (r == CTRL10 && (v & 0x03) == 1) { memcpy(at_xl_st, reg, 256); xl_st_seen = true; }
    if (r == CTRL10 && (v & 0x0C) == 4) { memcpy(at_g_st, reg, 256); g_st_seen = true; }
    if (r == CTRL2_XL_HG && (v & 0x03) == 1) { memcpy(at_hg_st, reg, 256); hg_st_seen = true; }
    return true;
  }
  void delayMs(uint32_t) override {}
};

static int fails = 0;
static void check(bool ok, const char *what) {
  printf("%s %s\n", ok ? "PASS" : "FAIL", what);
  if (!ok) fails++;
}

static std::vector<Row> loadSim(const char *path) {
  std::vector<Row> rows;
  FILE *f = fopen(path, "r");
  if (!f) { fprintf(stderr, "cannot open %s\n", path); exit(2); }
  char line[512];
  while (fgets(line, sizeof line, f)) {
    if (line[0] == '#' || line[0] == 't') continue;
    long v[11];
    if (sscanf(line, "%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5],
               &v[6], &v[7], &v[8], &v[9], &v[10]) != 11) continue;
    Row r;
    r.t_us = (uint32_t)v[0];
    for (int i = 0; i < 3; i++) { r.g[i] = (int16_t)v[1 + i]; r.a[i] = (int16_t)v[4 + i]; r.h[i] = (int16_t)v[7 + i]; }
    r.fresh = 0x0F;
    rows.push_back(r);
  }
  fclose(f);
  return rows;
}

// Push rows into the fake FIFO and drain it like the firmware does.
// Still test statistics (bench test 4): 20 s of a still board at 1.92 kHz with known
// bias and Gaussian noise, through the FIFO encoder and parser into sc::StillStats.
static void stillStatsTest() {
  const double period = 1e6 / 1920.0;
  const double bias[3][3] = {{-14, 5, 7}, {120, -340, 2049}, {1, -3, 98}};   // counts
  const double noise[3] = {3.0, 8.0, 2.0};                                     // counts, per channel
  uint64_t seed = 12345;
  auto gauss = [&]() {        // Box-Muller from a fixed LCG: the same numbers every run
    auto u = [&]() { seed = seed * 6364136223846793005ULL + 1442695040888963407ULL; return ((seed >> 11) + 0.5) / 9007199254740992.0; };
    double a = u(), b = u();
    return std::sqrt(-2.0 * std::log(a)) * std::cos(6.283185307179586 * b);
  };
  FifoParser p;
  sc::StillStats st;
  uint8_t enc[28];
  const int N = 1920 * 20;
  for (int k = 0; k < N; k++) {
    if (k == 5000) continue;                     // one lost sample -> one timestamp gap
    Row r;
    r.t_us = (uint32_t)std::lround(k * period);
    for (int a = 0; a < 3; a++) {
      r.g[a] = (int16_t)std::lround(bias[0][a] + noise[0] * gauss());
      r.a[a] = (int16_t)std::lround(bias[1][a] + noise[1] * gauss());
      r.h[a] = (int16_t)std::lround(bias[2][a] + noise[2] * gauss());
    }
    uint32_t n = encodeRow(r, (uint8_t)(k & 3), true, enc);
    for (uint32_t o = 0; o < n; o += 7)
      if (p.feed(enc + o)) st.add(p.row().t_us, p.row().g, p.row().a, p.row().h);
  }
  if (p.flush()) st.add(p.row().t_us, p.row().g, p.row().a, p.row().h);
  double worst_mean = 0, worst_sd = 0;
  for (int c = 0; c < 3; c++)
    for (int a = 0; a < 3; a++) {
      double dm = std::fabs(st.mean((sc::StillStats::Ch)c, a) - bias[c][a]);
      double ds = std::fabs(st.sd((sc::StillStats::Ch)c, a) / noise[c] - 1.0);
      if (dm > worst_mean) worst_mean = dm;
      if (ds > worst_sd) worst_sd = ds;
    }
  char m[300];
  snprintf(m, sizeof m, "still test stats: %u samples (%d - 1 lost); means within %.3f counts of the bias, noise within %.1f %% of the truth",
           st.count(), N, worst_mean, 100 * worst_sd);
  check(st.count() == (uint32_t)(N - 1) && worst_mean < 0.1 && worst_sd < 0.03, m);
  snprintf(m, sizeof m, "still test timing: rate %.1f Hz (1920), %u timestamp gap (1), longest step %u us (~1042)",
           st.rateHz(), st.gaps(), st.maxStepUs());
  check(std::fabs(st.rateHz() - 1920.0 * (N - 2) / (N - 1)) < 1.0 && st.gaps() == 1 &&
            st.maxStepUs() > 1000 && st.maxStepUs() < 1080, m);
}

static void roundTrip(const std::vector<Row> &in, int ts_every, const char *label) {
  FakeSensor s;
  Driver d(s);
  Config cfg;
  d.begin(cfg);
  FifoParser p;
  std::vector<Row> out;
  uint8_t enc[28];
  uint8_t buf[7 * 512];
  size_t k = 0;
  while (k < in.size() || !s.fifo.empty()) {
    // the sensor fills ~one watermark between interrupts
    for (int j = 0; j < 30 && k < in.size(); j++, k++) {
      bool ts = ts_every <= 1 || (k % ts_every) != 1;
      if (k == 0) ts = true;
      Row r = in[k];
      uint32_t n = encodeRow(r, (uint8_t)(k & 3), ts, enc);
      for (uint32_t o = 0; o < n; o += 7) s.fifo.emplace_back(enc + o, enc + o + 7);
    }
    uint16_t level = 0;
    bool ovr = false;
    d.fifoLevel(&level, &ovr);
    d.readFifo(buf, level);
    for (uint16_t w = 0; w < level; w++)
      if (p.feed(buf + 7 * w)) out.push_back(p.row());
  }
  if (p.flush()) out.push_back(p.row());

  bool same_n = out.size() == in.size();
  size_t bad_counts = 0;
  double worst_dt = 0;
  for (size_t i = 0; i < out.size() && i < in.size(); i++) {
    for (int a = 0; a < 3; a++)
      if (out[i].g[a] != in[i].g[a] || out[i].a[a] != in[i].a[a] || out[i].h[a] != in[i].h[a]) { bad_counts++; break; }
    double dt = std::fabs((double)out[i].t_us - (double)in[i].t_us);
    if (dt > worst_dt) worst_dt = dt;
  }
  double limit = ts_every <= 1 ? 11.0 : 1.0e6 / 1920.0 * 0.05 + 11.0;   // missing ts: nominal period
  char msg[300];
  snprintf(msg, sizeof msg,
           "FIFO round trip%s: %zu rows in, %zu out, %zu with wrong counts, worst time error %.1f us "
           "(limit %.1f), %u rows without a timestamp",
           label, in.size(), out.size(), bad_counts, worst_dt, limit, p.stats().missing_ts);
  check(same_n && bad_counts == 0 && worst_dt <= limit, msg);
}

// The bench board's sensor clock runs fast (freq_fine 5: +0.65 %; by the board's crystal
// +0.73 %, bench_04). Rows timed by the real (fast) count length come back on the real
// time scale when the parser is given the count length from freq_fine; at the nominal
// 21.7 us they'd read 0.65 % long (a 1.5 s backswing ~10 ms long).
static void clockTest() {
  const int8_t ff = 5;
  const uint32_t real_tick = tickPsFromFreqFine(ff);            // the sensor's real count
  const double rate = 1920.0 * (1.0 + 0.0013 * ff);             // its real sample rate
  char m[300];
  snprintf(m, sizeof m, "timestamp count for freq_fine %d: %.4f us (nominal 21.7014; driver tsUsPerTick %.4f)", ff,
           real_tick / 1e6, (double)tsUsPerTick(ff));
  check(std::fabs(real_tick / 1e6 - tsUsPerTick(ff)) < 0.001 && real_tick < 21600000 && real_tick > 21500000, m);
  FifoParser fixed, nominal;
  fixed.setTick(real_tick);
  uint8_t enc[28];
  const int N = (int)(rate * 3);                                // 3 s
  double worst = 0, nominal_end = 0, truth_end = 0;
  for (int k = 0; k < N; k++) {
    Row r = {};
    r.t_us = (uint32_t)std::lround(k * 1e6 / rate);
    r.g[0] = (int16_t)k;
    uint32_t n = encodeRow(r, (uint8_t)(k & 3), true, enc, real_tick);
    for (uint32_t o = 0; o < n; o += 7) {
      if (fixed.feed(enc + o)) {
        double e = std::fabs((double)fixed.row().t_us - std::lround((fixed.row().g[0]) * 1e6 / rate));
        if (e > worst) worst = e;
      }
      if (nominal.feed(enc + o)) { nominal_end = nominal.row().t_us; truth_end = std::lround(nominal.row().g[0] * 1e6 / rate); }
    }
  }
  snprintf(m, sizeof m, "3 s at the fast sensor clock: times within %.1f us with the corrected count (limit 11 = half a count); "
           "at the nominal 21.7 us they'd end %.1f ms late (%.2f %%)", worst, (nominal_end - truth_end) / 1000,
           100 * (nominal_end / truth_end - 1));
  check(worst <= 11 && nominal_end / truth_end - 1 > 0.006, m);
  check(std::fabs(fixed.tickPs() - real_tick) < 1 && std::fabs(24.0 * real_tick / 1e6 - 1e6 / rate) < 0.01,
        "a row without a timestamp is placed one real sample period (24 counts) after the one before");
}

int main(int argc, char **argv) {
  // 1. configuration
  {
    FakeSensor s;
    Driver d(s);
    Config cfg;
    Status st = d.begin(cfg);
    check(st == OK, "begin() with the default config returns ok");
    struct { uint8_t reg, val; const char *what; } want[] = {
        {CTRL3, 0x44, "CTRL3 = BDU + IF_INC"},
        {IF_CFG, 0x01, "IF_CFG I2C/I3C off (SPI only)"},
        {PIN_CTRL, 0x20, "PIN_CTRL interrupt pads at low drive for 3.3 V"},
        {CTRL6, 0x0D, "CTRL6 gyro +/-4000 dps, bit 3 kept at 1"},
        {CTRL8, 0x03, "CTRL8 low-g +/-16 g"},
        {CTRL1, 0x0A, "CTRL1 low-g 1.92 kHz high-performance"},
        {CTRL2, 0x0A, "CTRL2 gyro 1.92 kHz high-performance"},
        {CTRL1_XL_HG, 0xAC, "CTRL1_XL_HG high-g +/-320 g, 1.92 kHz, output on"},
        {FUNCTIONS_ENABLE, 0x40, "FUNCTIONS_ENABLE timestamps on"},
        {FIFO_CTRL1, 64, "FIFO_CTRL1 watermark 64 words"},
        {FIFO_CTRL3, 0xAA, "FIFO_CTRL3 batch gyro + low-g at 1.92 kHz"},
        {COUNTER_BDR_REG1, 0x08, "COUNTER_BDR_REG1 batch high-g"},
        {FIFO_CTRL4, 0x46, "FIFO_CTRL4 continuous, a timestamp every batch"},
        {INT1_CTRL, 0x08, "INT1_CTRL FIFO watermark"},
        {HG_FUNCTIONS_ENABLE, 0xA0, "HG_FUNCTIONS_ENABLE high-g interrupts on INT2"},
    };
    for (auto &w : want) {
      char m[160];
      snprintf(m, sizeof m, "%s: 0x%02X = 0x%02X (got 0x%02X)", w.what, w.reg, w.val, s.reg[w.reg]);
      check(s.reg[w.reg] == w.val, m);
    }
  }
  // 2. error paths
  {
    FakeSensor s; s.reg[WHO_AM_I] = 0xFF; Driver d(s);
    check(d.begin(Config()) == NO_ANSWER, "WHO_AM_I 0xFF -> 'sensor doesn't answer'");
  }
  {
    FakeSensor s; s.reg[WHO_AM_I] = 0x70; Driver d(s);
    check(d.begin(Config()) == WRONG_ID, "WHO_AM_I 0x70 (an LSM6DSV16X) -> wrong ID");
  }
  {
    FakeSensor s; s.stuck_reg = CTRL1_XL_HG; Driver d(s);
    check(d.begin(Config()) == VERIFY_FAILED, "a register that doesn't keep its value -> verify failed");
  }
  {
    FakeSensor s; Driver d(s); d.begin(Config());
    for (int i = 0; i < 300; i++) s.fifo.push_back(std::vector<uint8_t>(7, 0));
    s.ovr = true;
    uint16_t lv; bool ovr;
    d.fifoLevel(&lv, &ovr);
    check(lv == 300 && ovr, "FIFO level reads the 9-bit count (300) and the overrun flag");
    s.ovr = false; s.ovr_latched = true;
    d.fifoLevel(&lv, &ovr);
    bool first = ovr;
    d.fifoLevel(&lv, &ovr);
    check(first && !ovr, "an overrun between two reads is caught by the latched flag (cleared on read)");
  }
  // 3. built-in self-test (AN6119 section 11) against the fake's self-test model
  {
    FakeSensor s; s.st_model = true; Driver d(s);
    d.begin(Config());
    SelfTestResult r;
    bool ran = d.selfTest(&r);
    check(ran && r.pass(), "self-test: a healthy sensor passes all three parts");
    char m[200];
    snprintf(m, sizeof m, "self-test: changes in units: low-g %.0f mg (500), gyro %.1f dps (300.0), high-g %.0f mg (800)",
             r.xl.change[2], r.gyro.change[0], r.hg.change[1]);
    check(fabsf(r.xl.change[2] - 500) < 1 && fabsf(r.gyro.change[0] - 300) < 0.2f && fabsf(r.hg.change[1] - 800) < 1, m);
    check(s.xl_st_seen && s.at_xl_st[CTRL1] == 0x05 && s.at_xl_st[CTRL8] == 0x01 && s.at_xl_st[CTRL3] == 0x44 &&
              s.at_xl_st[CTRL2] == 0x00 && s.at_xl_st[CTRL6] == 0x08,
          "self-test low-g ran at the AN6119 settings: 60 Hz, +/-4 g, BDU, gyro off");
    check(s.g_st_seen && s.at_g_st[CTRL2] == 0x07 && s.at_g_st[CTRL6] == 0x0D && s.at_g_st[CTRL1] == 0x00,
          "self-test gyro ran at the AN6119 settings: 240 Hz, +/-4000 dps, accel off");
    check(s.hg_st_seen && s.at_hg_st[CTRL1_XL_HG] == 0x98 && s.at_hg_st[CTRL1] == 0x00 && s.at_hg_st[CTRL2] == 0x00,
          "self-test high-g ran at the AN6119 settings: 480 Hz, +/-32 g, output registers on");
    check(s.reg[CTRL10] == 0 && s.reg[CTRL2_XL_HG] == 0 && s.reg[CTRL1] == 0 && s.reg[CTRL2] == 0 && s.reg[CTRL1_XL_HG] == 0,
          "self-test leaves the test forces off and the sensor reset");
    check(d.begin(Config()) == OK && s.reg[CTRL1_XL_HG] == 0xAC, "begin() after the self-test restores the swing configuration");
  }
  {
    FakeSensor s; s.st_model = true; s.g_force[1] = 0; Driver d(s);
    SelfTestResult r; d.selfTest(&r);
    check(r.gyro.ran && !r.gyro.pass && r.xl.pass && r.hg.pass && !r.pass(), "self-test: a dead gyro axis (no change) fails the gyro only");
  }
  {
    FakeSensor s; s.st_model = true; s.xl_force[0] = (int16_t)(2000 / 0.122f); Driver d(s);
    SelfTestResult r; d.selfTest(&r);
    check(!r.xl.pass && r.gyro.pass && !r.pass(), "self-test: a low-g change above 1700 mg fails");
  }
  {
    FakeSensor s; s.st_model = true; s.hg_force[2] = -(int16_t)(100 / 0.976f); Driver d(s);
    SelfTestResult r; d.selfTest(&r);
    check(!r.hg.pass && r.xl.pass && !r.pass(), "self-test: a high-g change below 150 mg fails (negative change counted by size)");
  }
  {
    FakeSensor s; s.st_model = true; s.st_no_drdy = true; Driver d(s);
    SelfTestResult r;
    bool ran = d.selfTest(&r);
    check(!ran && !r.xl.ran && !r.gyro.ran && !r.hg.ran && !r.pass() && s.reg[CTRL10] == 0,
          "self-test: no data-ready -> reported as not run, forces left off");
  }
  // 4. still test statistics
  stillStatsTest();
  // 5. FIFO round trip with a simulated swing
  if (argc > 1) {
    std::vector<Row> rows = loadSim(argv[1]);
    roundTrip(rows, 1, "");
    roundTrip(rows, 3, " (every 3rd timestamp missing)");
    clockTest();
  } else {
    printf("SKIP FIFO round trip (no sim file given)\n");
  }
  printf("RESULT: %s\n", fails ? "FAIL" : "PASS");
  return fails ? 1 : 0;
}
