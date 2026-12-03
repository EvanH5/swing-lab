#include "still.h"

namespace sc {

bool stillestWindow(const int32_t (*g)[3], uint32_t n, real lsb_per_dps, StillWindow &out,
                    uint32_t win, uint32_t step) {
  bool found = false;
  // range(0, n - win, step) in raw_tempo.py: start < n - win
  for (uint32_t s = 0; s + win < n; s += step) {
    real m[3];
    for (int i = 0; i < 3; i++) {
      int64_t sum = 0;                       // integer sum, exact like Python's
      for (uint32_t k = s; k < s + win; k++) sum += g[k][i];
      m[i] = (real)sum / (real)win;
    }
    real spread = 0;
    for (int i = 0; i < 3; i++) {
      real mx = 0;
      for (uint32_t k = s; k < s + win; k++) {
        real d = (real)g[k][i] - m[i];
        if (d < 0) d = -d;
        if (d > mx) mx = d;
      }
      if (mx > spread) spread = mx;
    }
    spread /= lsb_per_dps;
    if (!found || spread < out.spread_dps) {
      found = true;
      out.start = s;
      out.spread_dps = spread;
      for (int i = 0; i < 3; i++) out.bias[i] = m[i];
    }
  }
  return found;
}

}  // namespace sc
