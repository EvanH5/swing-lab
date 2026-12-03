#include "tempo.h"

namespace sc {

const char *tempoReason(TempoStatus s) {
  switch (s) {
    case TEMPO_OK: return "";
    case TEMPO_BUFFER_SHORT: return "buffer too short";
    case TEMPO_NO_TOP: return "top of swing not found";
    case TEMPO_NO_BACKSWING: return "no backswing found";
    case TEMPO_START_BEFORE: return "takeaway start is before the buffer";
  }
  return "?";
}

// 3-point mean with integer division, like sm() in the sketch.
static int32_t sm(const uint16_t *p, int16_t i, uint16_t n) {
  int32_t s = 0;
  int32_t c = 0;
  for (int16_t k = -1; k <= 1; k++) {
    int16_t j = (int16_t)(i + k);
    if (j >= 0 && j < (int16_t)n) { s += p[j]; c++; }
  }
  return s / c;
}

Tempo analyzeTempo(const uint16_t *p, uint16_t n, bool deep_valley, int32_t start_dps) {
  Tempo r = {TEMPO_OK, 0, 0, 0};
  if (n < 40) { r.status = TEMPO_BUFFER_SHORT; return r; }

  int32_t pv = -1;
  int16_t pk = 0;
  for (uint16_t i = 0; i < n; i++) {
    int32_t v = sm(p, (int16_t)i, n);
    if (v > pv) { pv = v; pk = (int16_t)i; }
  }
  r.peak = pk;

  int32_t hyst = pv / 20;
  if (hyst < 30) hyst = 30;

  // top = first deep valley going backward from the peak
  int32_t minVal = pv;
  int16_t minIdx = pk;
  for (int16_t i = (int16_t)(pk - 1); i >= 0; i--) {
    int32_t v = sm(p, i, n);
    if (v < minVal) { minVal = v; minIdx = i; }
    else if (v > minVal + hyst && (!deep_valley || minVal < pv / 4)) break;
  }
  r.top = minIdx;
  if (pk - r.top < 20 || pk - r.top > 160) { r.status = TEMPO_NO_TOP; return r; }

  // backswing maximum = first significant peak going backward from the top
  int32_t maxVal = sm(p, r.top, n);
  int16_t maxIdx = r.top;
  for (int16_t i = (int16_t)(r.top - 1); i >= 0; i--) {
    int32_t v = sm(p, i, n);
    if (v > maxVal) { maxVal = v; maxIdx = i; }
    else if (v < maxVal - hyst) break;
  }
  if (maxVal < 2 * start_dps) { r.status = TEMPO_NO_BACKSWING; return r; }

  // takeaway start = last time below start_dps before the backswing maximum
  int16_t i = maxIdx;
  while (i > 0 && sm(p, i, n) > start_dps) i--;
  r.start = i;
  if (i == 0 && sm(p, 0, n) > start_dps) { r.status = TEMPO_START_BEFORE; return r; }
  return r;
}

}  // namespace sc
