#include "lsm6dsv320x.h"

namespace lsm {

const char *statusText(Status s) {
  switch (s) {
    case OK: return "ok";
    case NO_ANSWER: return "sensor doesn't answer (WHO_AM_I 0x00/0xFF): check wiring, CS, power";
    case WRONG_ID: return "unexpected WHO_AM_I (expected 0x73)";
    case BUS_ERROR: return "bus error";
    case VERIFY_FAILED: return "a register didn't read back what was written";
  }
  return "?";
}

uint8_t configSequence(const Config &c, uint8_t r[][2], uint8_t max) {
  uint8_t n = 0;
  auto add = [&](uint8_t reg, uint8_t v) { if (n < max) { r[n][0] = reg; r[n][1] = v; n++; } };
  add(IF_CFG, 0x01);                                  // SPI only: I2C and I3C off
  add(PIN_CTRL, 0x20);                                // interrupt pads at the lowest drive (VDDIO 3.3 V)
  add(CTRL3, 0x44);                                   // BDU + IF_INC
  add(CTRL6, (uint8_t)(CTRL6_MUST_BE_1 | (uint8_t)c.gyro_fs));   // while the gyro is still powered down
  add(CTRL8, (uint8_t)c.xl_fs);
  add(CTRL1, (uint8_t)c.odr);                         // op_mode 0 = high-performance (needed for high-g)
  add(CTRL2, (uint8_t)c.odr);
  add(CTRL1_XL_HG, (uint8_t)(0x80 | ((uint8_t)c.hg_odr << 3) | (uint8_t)c.hg_fs));   // regout_en
  if (c.timestamps) add(FUNCTIONS_ENABLE, 0x40);      // timestamp_en
  add(FIFO_CTRL1, c.fifo_wtm);
  add(FIFO_CTRL3, (uint8_t)(((uint8_t)c.odr << 4) | (uint8_t)c.odr));   // bdr_gy | bdr_xl
  add(COUNTER_BDR_REG1, 0x08);                        // xl_hg_batch_en
  add(FIFO_CTRL4, (uint8_t)(((c.timestamps ? DEC_TS_1 : 0) << 6) | FIFO_MODE_CONTINUOUS));
  add(INT1_CTRL, 0x08);                               // FIFO watermark on INT1
  if (c.hg_shock_int2) {
    if (c.hg_wake_ths) add(HG_WAKE_UP_THS, c.hg_wake_ths);
    add(HG_FUNCTIONS_ENABLE, 0x80 | 0x20);            // hg_interrupts_enable + int2_hg_wu
  }
  return n;
}

bool Driver::wr(uint8_t reg, uint8_t v) {
  if (bus_.write(reg, v)) return true;
  bus_errors_++;
  return false;
}

bool Driver::rd(uint8_t reg, uint8_t *v) {
  if (bus_.read(reg, v, 1)) return true;
  bus_errors_++;
  return false;
}

Status Driver::begin(const Config &cfg) {
  if (!rd(WHO_AM_I, &who_)) return BUS_ERROR;
  if (who_ == 0x00 || who_ == 0xFF) return NO_ANSWER;
  if (who_ != WHO_AM_I_VALUE) return WRONG_ID;
  // software reset (CTRL3 bit 0; IF_CFG and PIN_CTRL keep their values), then the driver's 30 ms
  if (!wr(CTRL3, 0x01)) return BUS_ERROR;
  bus_.delayMs(30);
  uint8_t seq[24][2];
  uint8_t n = configSequence(cfg, seq, 24);
  for (uint8_t i = 0; i < n; i++)
    if (!wr(seq[i][0], seq[i][1])) return BUS_ERROR;
  for (uint8_t i = 0; i < n; i++) {
    uint8_t v;
    if (!rd(seq[i][0], &v)) return BUS_ERROR;
    if (v != seq[i][1]) return VERIFY_FAILED;
  }
  return OK;
}

bool Driver::softReset() {
  // CTRL3 bit 0; IF_CFG and PIN_CTRL keep their values, then the driver's 30 ms
  if (!wr(CTRL3, 0x01)) return false;
  bus_.delayMs(30);
  return true;
}

// Polls STATUS_REG for a data-ready bit, up to ~200 ms (the slowest test runs at 60 Hz).
bool Driver::waitReady(uint8_t bit) {
  for (int i = 0; i < 200; i++) {
    uint8_t s;
    if (!rd(STATUS_REG, &s)) return false;
    if (s & bit) return true;
    bus_.delayMs(1);
  }
  return false;
}

// Throws one sample away (reading clears the data-ready bit), then averages the next 5.
bool Driver::average5(uint8_t bit, uint8_t out_reg, float avg[3]) {
  uint8_t b[6];
  if (!waitReady(bit) || !bus_.read(out_reg, b, 6)) return false;
  int32_t sum[3] = {0, 0, 0};
  for (int k = 0; k < 5; k++) {
    if (!waitReady(bit)) return false;
    if (!bus_.read(out_reg, b, 6)) { bus_errors_++; return false; }
    for (int a = 0; a < 3; a++) sum[a] += (int16_t)(b[2 * a] | (b[2 * a + 1] << 8));
  }
  for (int a = 0; a < 3; a++) avg[a] = (float)sum[a] / 5.0f;
  return true;
}

// One AN6119 self-test: reset, the note's settings, 100 ms, 5 samples without the test
// force, the force on, 100 ms, 5 samples with it, the force off and the sensor off.
bool Driver::runSelfTest(const uint8_t (*init)[2], uint8_t n, uint8_t st_reg, uint8_t st_on,
                         uint8_t bit, uint8_t out_reg, float unit, SelfTestPart *p) {
  p->ran = p->pass = false;
  if (!softReset()) return false;
  for (uint8_t i = 0; i < n; i++)
    if (!wr(init[i][0], init[i][1])) return false;
  bus_.delayMs(100);
  float off[3], on[3];
  bool ok = average5(bit, out_reg, off);
  if (ok) ok = wr(st_reg, st_on);
  if (ok) { bus_.delayMs(100); ok = average5(bit, out_reg, on); }
  wr(st_reg, 0x00);             // self-test off and the sensor off, whatever happened
  softReset();
  if (!ok) return false;
  p->ran = p->pass = true;
  for (int a = 0; a < 3; a++) {
    float d = on[a] - off[a];
    p->change[a] = (d < 0 ? -d : d) * unit;
    if (p->change[a] < p->lo || p->change[a] > p->hi) p->pass = false;
  }
  return true;
}

bool Driver::selfTest(SelfTestResult *r) {
  *r = SelfTestResult();
  r->xl.lo = ST_XL_MIN_MG;  r->xl.hi = ST_XL_MAX_MG;
  r->gyro.lo = ST_G_MIN_DPS; r->gyro.hi = ST_G_MAX_DPS;
  r->hg.lo = ST_HG_MIN_MG;  r->hg.hi = ST_HG_MAX_MG;
  // AN6119 figures 34, 37 and 40: the register values each procedure starts from
  static const uint8_t xl[][2] = {   // low-g: 60 Hz high-performance, +/-4 g, BDU
      {CTRL1, 0x05}, {CTRL2, 0x00}, {CTRL3, 0x44}, {CTRL4, 0x00}, {CTRL5, 0x00},
      {CTRL6, 0x08}, {CTRL7, 0x00}, {CTRL8, 0x01}, {CTRL9, 0x00}, {CTRL10, 0x00}};
  static const uint8_t gy[][2] = {   // gyro: 240 Hz, +/-4000 dps, BDU
      {CTRL1, 0x00}, {CTRL2, 0x07}, {CTRL3, 0x44}, {CTRL4, 0x00}, {CTRL5, 0x00},
      {CTRL6, 0x0D}, {CTRL7, 0x00}, {CTRL8, 0x00}, {CTRL9, 0x00}, {CTRL10, 0x00}};
  static const uint8_t hg[][2] = {   // high-g: 480 Hz, +/-32 g, output registers on, BDU
      {CTRL1, 0x00}, {CTRL2, 0x00}, {CTRL3, 0x44}, {CTRL4, 0x00}, {CTRL5, 0x00},
      {CTRL6, 0x08}, {CTRL7, 0x00}, {CTRL8, 0x00}, {CTRL9, 0x00}, {CTRL10, 0x00},
      {CTRL2_XL_HG, 0x00}, {CTRL1_XL_HG, 0x98}};
  bool a = runSelfTest(xl, 10, CTRL10, 0x01, STATUS_XLDA, OUTX_L_A, XL_MG_PER_LSB_4, &r->xl);
  bool b = runSelfTest(gy, 10, CTRL10, 0x04, STATUS_GDA, OUTX_L_G, GYRO_MDPS_PER_LSB_4000 / 1000.0f, &r->gyro);
  bool c = runSelfTest(hg, 12, CTRL2_XL_HG, 0x01, STATUS_XLHGDA, UI_OUTX_L_A_OIS_HG, HG_MG_PER_LSB_32, &r->hg);
  return a && b && c;
}

bool Driver::fifoLevel(uint16_t *words, bool *overrun) {
  uint8_t s[2];
  if (!bus_.read(FIFO_STATUS1, s, 2)) { bus_errors_++; return false; }
  *words = (uint16_t)(s[0] | ((s[1] & 0x01) << 8));
  // ovr_ia = full right now; ovr_latched = it overflowed since the last read
  if (overrun) *overrun = (s[1] & 0x48) != 0;
  return true;
}

bool Driver::readFifo(uint8_t *buf, uint16_t words) {
  // One burst per word: the FIFO output address (0x78..0x7E) wraps per word.
  for (uint16_t i = 0; i < words; i++)
    if (!bus_.read(FIFO_DATA_OUT_TAG, buf + 7u * i, 7)) { bus_errors_++; return false; }
  return true;
}

bool Driver::readTemperature(float *c) {
  uint8_t b[2];
  if (!bus_.read(OUT_TEMP_L, b, 2)) { bus_errors_++; return false; }
  *c = (float)(int16_t)(b[0] | (b[1] << 8)) / 256.0f + 25.0f;
  return true;
}

bool Driver::readFreqFine(int8_t *f) {
  uint8_t v;
  if (!rd(INTERNAL_FREQ_FINE, &v)) return false;
  *f = (int8_t)v;
  return true;
}

float tsUsPerTick(int8_t freq_fine) { return 1e6f / (46080.0f * (1.0f + 0.0013f * (float)freq_fine)); }

bool Driver::readTimestamp(uint32_t *t) {
  uint8_t b[4];
  if (!bus_.read(TIMESTAMP0, b, 4)) { bus_errors_++; return false; }
  *t = (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
  return true;
}

}  // namespace lsm
