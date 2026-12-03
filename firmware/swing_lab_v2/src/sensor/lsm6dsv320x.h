// LSM6DSV320X driver over an abstract register bus (SPI on the board, a fake
// register file in the host tests). No Arduino headers.
#pragma once
#include <stdint.h>
#include "lsm6dsv320x_regs.h"
#include "fifo.h"

namespace lsm {

// Register access. SPI: read = address | 0x80, auto-increment for bursts.
struct Bus {
  virtual bool read(uint8_t reg, uint8_t *buf, uint16_t n) = 0;
  virtual bool write(uint8_t reg, uint8_t val) = 0;
  virtual void delayMs(uint32_t ms) = 0;
  virtual ~Bus() {}
};

struct Config {
  Odr   odr        = ODR_1920;   // gyro + low-g accel
  HgOdr hg_odr     = HG_1920;    // high-g accel
  GyroFs gyro_fs   = G_4000;
  XlFs  xl_fs      = XL_16;
  HgFs  hg_fs      = HG_320;
  // words. The FIFO holds ~219 words (1.5 KB) = ~28 ms at 3 x 1.92 kHz + timestamps
  // (7680 words/s): 64 interrupts every ~8 ms and leaves ~20 ms to empty it.
  uint8_t fifo_wtm = 64;
  bool  timestamps = true;
  bool  hg_shock_int2 = true;    // high-g shock/wake-up on INT2 (impact)
  uint8_t hg_wake_ths = 0;       // 1.25 g per count at +/-320 g; 0 = leave at reset value
};

enum Status : uint8_t { OK = 0, NO_ANSWER, WRONG_ID, BUS_ERROR, VERIFY_FAILED };
const char *statusText(Status s);

// Built-in self-test of one sensor: |output with the self-test force - output without|
// per axis (mg for the accelerometers, dps for the gyro), averaged over 5 samples each.
struct SelfTestPart {
  float change[3] = {0, 0, 0};
  bool ran = false;        // false: no data-ready within the timeout, or a bus error
  bool pass = false;       // ran, and every axis inside [lo, hi]
  float lo = 0, hi = 0;    // pass range (datasheet)
};
struct SelfTestResult {
  SelfTestPart xl, gyro, hg;   // low-g accel, gyro, high-g accel
  bool pass() const { return xl.pass && gyro.pass && hg.pass; }
};

class Driver {
 public:
  explicit Driver(Bus &bus) : bus_(bus) {}

  // Reset, check WHO_AM_I, configure and read every written register back.
  Status begin(const Config &cfg);
  uint8_t whoAmI() const { return who_; }

  // The datasheet self-test of all three sensors (AN6119 section 11, positive sign; the
  // board must lie still). Takes ~1 s. It resets the sensor and leaves it reset with the
  // self-test off: call begin() afterwards to get the swing configuration back.
  bool selfTest(SelfTestResult *r);

  // One register, for diagnostics (e.g. after the data stopped: did the sensor reset?).
  bool readRegister(uint8_t reg, uint8_t *v) { return rd(reg, v); }

  // Software reset: every sensor back to power-down (2.9 uA) until begin() runs again.
  bool powerDown() { return softReset(); }

  // Number of unread FIFO words (9 bits), and the overrun flag.
  bool fifoLevel(uint16_t *words, bool *overrun);
  // Read up to max words (7 bytes each) into buf.
  bool readFifo(uint8_t *buf, uint16_t words);
  bool readTemperature(float *c);
  bool readTimestamp(uint32_t *ticks);
  // The chip's own clock error (0.13 % steps), for the timestamp scale: tsUsPerTick().
  bool readFreqFine(int8_t *f);

  uint32_t busErrors() const { return bus_errors_; }

 private:
  bool wr(uint8_t reg, uint8_t val);
  bool rd(uint8_t reg, uint8_t *v);
  bool softReset();
  bool waitReady(uint8_t bit);
  bool average5(uint8_t bit, uint8_t out_reg, float avg[3]);
  bool runSelfTest(const uint8_t (*init)[2], uint8_t n, uint8_t st_reg, uint8_t st_on,
                   uint8_t bit, uint8_t out_reg, float unit, SelfTestPart *p);
  Bus &bus_;
  uint8_t who_ = 0;
  uint32_t bus_errors_ = 0;
};

// Timestamp tick in us for an INTERNAL_FREQ_FINE reading (21.70 us when 0).
float tsUsPerTick(int8_t freq_fine);

// The register values begin() writes for a config, in order (also used by the
// host test to check them). Returns the number of (reg, value) pairs.
uint8_t configSequence(const Config &cfg, uint8_t regs[][2], uint8_t max);

}  // namespace lsm
