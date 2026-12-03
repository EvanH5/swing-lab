// LSM6DSV320X FIFO word parser -> one row per sample time (the v2 raw format:
// t_us, gyro, low-g, high-g in counts).
//
// A FIFO word = 1 tag byte (sensor tag [7:3], slot counter tag_cnt [2:1]) + 6
// data bytes (x, y, z little-endian int16). Words of one batch time share a
// tag_cnt; a new tag_cnt closes the row. A timestamp word (TAG_TS, data bytes 0..3
// = 32-bit counter, 21.7 us per count typ., datasheet; tsUsPerTick() corrects it) gives the row's time; a row
// without one gets the previous time + the nominal period. A channel missing from
// a row keeps its previous value and its "fresh" bit is clear.
#pragma once
#include <stdint.h>
#include "lsm6dsv320x_regs.h"

namespace lsm {

struct Row {
  uint32_t t_us;
  int16_t g[3], a[3], h[3];
  uint8_t fresh;          // bit 0 gyro, bit 1 low-g, bit 2 high-g, bit 3 timestamp
};

struct FifoStats {
  uint32_t words = 0, rows = 0, unknown_tags = 0, missing_ts = 0, hg_peaks = 0;
  uint32_t incomplete_rows = 0;   // rows where a channel wasn't fresh
};

// Timestamp count in picoseconds for an INTERNAL_FREQ_FINE reading: the chip's clock runs
// (1 + 0.0013 * f) fast, so a count is 1 / (46080 * (1 + 0.0013 f)) s (datasheet 0x4F).
// The bench board reads f = 5: 21.56 us, not the nominal 21.7 (bench_04: +0.73 % by the
// board's crystal).
uint32_t tickPsFromFreqFine(int8_t freq_fine);
const uint32_t TICK_PS_NOMINAL = 21700000;   // 21.7 us (the datasheet's rounded figure)

class FifoParser {
 public:
  explicit FifoParser(float period_us = 1e6f / 1920.0f) : period_us_(period_us) { reset(); }
  void reset();
  // Timestamp count length (ps). Also sets the period used for a row without a timestamp
  // (24 counts = one sample at 1.92 kHz). Default: TICK_PS_NOMINAL.
  void setTick(uint32_t tick_ps) { tick_ps_ = tick_ps; period_us_ = 24.0f * (float)tick_ps / 1e6f; }
  uint32_t tickPs() const { return tick_ps_; }
  // The sensor restarted (a power dip resets it; its timestamp counter starts again at 0): the
  // row in progress is dropped and the next timestamp is taken to be at at_us, so the rows' times
  // carry on across the restart, gap included (bench test 9, 2026-11-26).
  void rebase(uint32_t at_us) { ts0_set_ = false; base_us_ = at_us; cnt_ = -1; cur_.fresh = 0; have_ts_ = false; }
  // Feed one 7-byte word. Returns true when a row was completed (read it with row()).
  bool feed(const uint8_t *w);
  // Close the row in progress (end of a FIFO read). Returns true if there was one.
  bool flush();
  const Row &row() const { return out_; }
  const FifoStats &stats() const { return st_; }
  // Last high-g peak word (TAG_HG_PEAK), counts, and the row time it came with.
  const int16_t *hgPeak() const { return hg_peak_; }
  uint32_t hgPeakT() const { return hg_peak_t_; }

 private:
  bool close();
  float period_us_;
  uint32_t tick_ps_ = TICK_PS_NOMINAL;
  uint32_t base_us_ = 0;   // time of the first timestamp (0, or set by rebase())
  Row cur_, out_;
  int8_t cnt_;            // tag_cnt of the row in progress, -1 = none
  bool have_ts_;
  uint64_t ts0_;          // first timestamp (counts), so t_us starts at 0
  bool ts0_set_;
  uint32_t last_t_;
  bool any_row_;
  int16_t hg_peak_[3];
  uint32_t hg_peak_t_;
  FifoStats st_;
};

// Host tests: build FIFO words from rows (the inverse of the parser).
// Writes 1 timestamp word (if with_ts) + 3 data words per row; returns bytes written.
// tick_ps: the sensor's real count length (a fast or slow sensor clock).
uint32_t encodeRow(const Row &r, uint8_t slot, bool with_ts, uint8_t *out, uint32_t tick_ps = TICK_PS_NOMINAL);

}  // namespace lsm
