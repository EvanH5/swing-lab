// Accel calibration (swingcore/accelcal) on still-position means read from stdin, one
// "x,y,z" line (g) per position. Built with SC_REAL=float (the board).
//   accelcal_cli                       fit offset + scale; prints JSON
//   accelcal_cli --apply ox,oy,oz sx,sy,sz
//                                      the board's correction (StoredCal -> applyCal -> lowG, on
//                                      the means as raw counts): prints JSON with |g| per position
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>
#include "../src/swingcore/accelcal.h"
#include "../src/swingcore/v2swing.h"
using namespace sc;
int main(int argc, char **argv) {
  std::vector<std::array<real, 3>> m;
  bool apply = argc >= 4 && !strcmp(argv[1], "--apply");
  StoredCal cal;
  if (apply) {
    double o[3], s[3];
    if (sscanf(argv[2], "%lf,%lf,%lf", o, o + 1, o + 2) != 3 || sscanf(argv[3], "%lf,%lf,%lf", s, s + 1, s + 2) != 3) return 2;
    for (int i = 0; i < 3; i++) { cal.xl_offset_g[i] = (float)o[i]; cal.xl_scale[i] = (float)s[i]; }
  }
  double x, y, z;
  while (scanf("%lf,%lf,%lf", &x, &y, &z) == 3) m.push_back({(real)x, (real)y, (real)z});
  if (apply) {
    V2Scales sc_;
    applyCal(cal, sc_);
    V2Scales raw;
    printf("{\"n\":%zu,\"g\":[", m.size());
    for (size_t k = 0; k < m.size(); k++) {
      V2Row r = {};
      for (int i = 0; i < 3; i++) r.a[i] = (int16_t)lround(m[k][i] / sc_.xl_g_per_lsb);
      printf("%s[%.5f,%.5f]", k ? "," : "", (double)norm(lowG(r, sc_)), (double)norm(lowG(r, raw)));
    }
    printf("]}\n");
    return 0;
  }
  AccelCal c = fitAccelCal(reinterpret_cast<const real (*)[3]>(m.data()), (uint16_t)m.size());
  printf("{\"ok\":%s,\"n\":%zu,\"offset\":[%.5f,%.5f,%.5f],\"scale\":[%.5f,%.5f,%.5f],\"rms_g\":%.5f,\"max_g\":%.5f,\"iterations\":%u}\n",
         c.ok ? "true" : "false", m.size(), (double)c.offset[0], (double)c.offset[1], (double)c.offset[2],
         (double)c.scale[0], (double)c.scale[1], (double)c.scale[2], (double)c.rms_g, (double)c.max_g, c.iterations);
  return c.ok ? 0 : 1;
}
