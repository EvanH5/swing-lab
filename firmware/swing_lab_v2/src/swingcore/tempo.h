// Tempo search on the 200 Hz rate profile: v1's analyzeTempo(), integer maths.
// Works backwards from the peak: peak (impact proxy) -> top (valley) ->
// backswing maximum -> takeaway start (last time below START_DPS).
#pragma once
#include "config.h"

namespace sc {

enum TempoStatus : uint8_t {
  TEMPO_OK = 0,
  TEMPO_BUFFER_SHORT,     // "buffer too short"
  TEMPO_NO_TOP,           // "top of swing not found"
  TEMPO_NO_BACKSWING,     // "no backswing found"
  TEMPO_START_BEFORE,     // "takeaway start is before the buffer"
};

const char *tempoReason(TempoStatus s);  // the v1 report text

struct Tempo {
  TempoStatus status;
  int16_t start, top, peak;   // bin indices (5 ms)
};

// deep_valley = true: the 25 % valley rule (v1.1 on, 2026-10-28). false: the
// v1.0 rule (first rise of more than hyst ends the valley search).
Tempo analyzeTempo(const uint16_t *prof, uint16_t n, bool deep_valley = true,
                   int32_t start_dps = (int32_t)START_DPS);

}  // namespace sc
