#include "fifo.h"

namespace lsm {

static inline int16_t le16(const uint8_t *p) { return (int16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8)); }

void FifoParser::reset() {
  for (int i = 0; i < 3; i++) { cur_.g[i] = cur_.a[i] = cur_.h[i] = 0; hg_peak_[i] = 0; }
  cur_.t_us = 0;
  cur_.fresh = 0;
  out_ = cur_;
  cnt_ = -1;
  have_ts_ = false;
  ts0_ = 0;
  ts0_set_ = false;
  last_t_ = 0;
  base_us_ = 0;
  any_row_ = false;
  hg_peak_t_ = 0;
  st_ = FifoStats();
}

bool FifoParser::close() {
  if (cnt_ < 0) return false;
  if (!have_ts_) {
    cur_.t_us = any_row_ ? last_t_ + (uint32_t)(period_us_ + 0.5f) : 0;
    st_.missing_ts++;
  }
  if ((cur_.fresh & 0x07) != 0x07) st_.incomplete_rows++;
  out_ = cur_;
  last_t_ = cur_.t_us;
  any_row_ = true;
  st_.rows++;
  cur_.fresh = 0;          // values carry over, fresh bits don't
  have_ts_ = false;
  cnt_ = -1;
  return true;
}

bool FifoParser::feed(const uint8_t *w) {
  st_.words++;
  uint8_t tag = (uint8_t)(w[0] >> 3);
  int8_t cnt = (int8_t)((w[0] >> 1) & 0x03);
  if (tag == TAG_EMPTY) return false;
  bool done = false;
  if (cnt_ >= 0 && cnt != cnt_) done = close();
  if (cnt_ < 0) cnt_ = cnt;
  const uint8_t *d = w + 1;
  switch (tag) {
    case TAG_GY: for (int i = 0; i < 3; i++) cur_.g[i] = le16(d + 2 * i); cur_.fresh |= 1; break;
    case TAG_XL: for (int i = 0; i < 3; i++) cur_.a[i] = le16(d + 2 * i); cur_.fresh |= 2; break;
    case TAG_XL_HG: for (int i = 0; i < 3; i++) cur_.h[i] = le16(d + 2 * i); cur_.fresh |= 4; break;
    case TAG_TS: {
      uint32_t ticks = (uint32_t)d[0] | ((uint32_t)d[1] << 8) | ((uint32_t)d[2] << 16) | ((uint32_t)d[3] << 24);
      if (!ts0_set_) { ts0_ = ticks; ts0_set_ = true; }
      uint32_t dt = ticks - (uint32_t)ts0_;                     // wraps cleanly
      cur_.t_us = base_us_ + (uint32_t)(((uint64_t)dt * tick_ps_ + 500000u) / 1000000u);
      cur_.fresh |= 8;
      have_ts_ = true;
      break;
    }
    case TAG_HG_PEAK:
      for (int i = 0; i < 3; i++) hg_peak_[i] = le16(d + 2 * i);
      hg_peak_t_ = have_ts_ ? cur_.t_us : last_t_;
      st_.hg_peaks++;
      break;
    default: st_.unknown_tags++; break;
  }
  return done;
}

bool FifoParser::flush() { return close(); }

static void putWord(uint8_t *o, uint8_t tag, uint8_t slot, const int16_t *v) {
  o[0] = (uint8_t)((tag << 3) | ((slot & 3) << 1));
  for (int i = 0; i < 3; i++) { o[1 + 2 * i] = (uint8_t)(v[i] & 0xFF); o[2 + 2 * i] = (uint8_t)((uint16_t)v[i] >> 8); }
}

uint32_t tickPsFromFreqFine(int8_t f) {
  return (uint32_t)(1e12 / (46080.0 * (1.0 + 0.0013 * (double)f)) + 0.5);
}

uint32_t encodeRow(const Row &r, uint8_t slot, bool with_ts, uint8_t *o, uint32_t tick_ps) {
  uint32_t n = 0;
  if (with_ts) {
    uint32_t ticks = (uint32_t)(((uint64_t)r.t_us * 1000000u + tick_ps / 2) / tick_ps);   // nearest count
    o[0] = (uint8_t)((TAG_TS << 3) | ((slot & 3) << 1));
    o[1] = (uint8_t)ticks; o[2] = (uint8_t)(ticks >> 8); o[3] = (uint8_t)(ticks >> 16); o[4] = (uint8_t)(ticks >> 24);
    o[5] = o[6] = 0;
    n += 7;
  }
  putWord(o + n, TAG_GY, slot, r.g); n += 7;
  putWord(o + n, TAG_XL, slot, r.a); n += 7;
  putWord(o + n, TAG_XL_HG, slot, r.h); n += 7;
  return n;
}

}  // namespace lsm
