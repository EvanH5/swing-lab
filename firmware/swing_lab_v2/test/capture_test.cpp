// Raw swing capture (B7) on a v2 raw file: stream every row through SwingCapture
// with a ring of the given length, then check the trimmed capture.
//   capture_test <swing.csv> <ring_seconds>
// Prints JSON: rows kept, first/last time, takeaway/peak, pre_short, and whether
// every kept row equals the source row at the same time.
#include <cstdio>
#include <cstdlib>
#include <map>
#include <vector>

#include "../src/swingcore/capture.h"

using namespace sc;

int main(int argc, char **argv) {
  if (argc < 3) { fprintf(stderr, "usage: capture_test swing.csv seconds\n"); return 2; }
  FILE *f = fopen(argv[1], "r");
  if (!f) return 2;
  std::vector<V2Row> rows;
  char line[512];
  double odr = 1920;
  while (fgets(line, sizeof line, f)) {
    if (line[0] == '#') { double v; const char *p = strstr(line, "odr_hz="); if (p && sscanf(p, "odr_hz=%lf", &v) == 1) odr = v; continue; }
    long v[11];
    if (sscanf(line, "%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6],
               &v[7], &v[8], &v[9], &v[10]) != 11) continue;
    V2Row r;
    r.t_us = (uint32_t)v[0] + 5000000u;   // board clocks don't start at 0
    for (int i = 0; i < 3; i++) { r.g[i] = (int16_t)v[1 + i]; r.a[i] = (int16_t)v[4 + i]; r.h[i] = (int16_t)v[7 + i]; }
    rows.push_back(r);
  }
  fclose(f);
  // arming bias: mean gyro over the first 0.5 s (the club is still at address)
  real bias[3] = {0, 0, 0};
  uint32_t nb = (uint32_t)(odr / 2);
  for (uint32_t k = 0; k < nb; k++) for (int i = 0; i < 3; i++) bias[i] += rows[k].g[i];
  for (int i = 0; i < 3; i++) bias[i] /= nb;

  uint32_t cap = (uint32_t)(atof(argv[2]) * odr);
  std::vector<PackedRow> buf(cap);
  SwingCapture c;
  CaptureConfig cfg;
  cfg.odr_hz = (real)odr;
  c.begin(buf.data(), cap, cfg, bias);
  size_t k = 0;
  for (; k < rows.size(); k++)
    if (c.push(rows[k]) == CAP_DONE) break;
  std::map<uint32_t, size_t> at;
  for (size_t i = 0; i < rows.size(); i++) at[rows[i].t_us] = i;
  uint32_t bad = 0;
  for (uint32_t i = 0; i < c.size(); i++) {
    V2Row r = c.row(i);
    auto it = at.find(r.t_us);
    if (it == at.end()) { bad++; continue; }
    const V2Row &s = rows[it->second];
    for (int a = 0; a < 3; a++)
      if (r.g[a] != s.g[a] || r.a[a] != s.a[a] || r.h[a] != s.h[a]) { bad++; break; }
  }
  printf("{\"done\":%s,\"ring_rows\":%u,\"ring_kb\":%.1f,\"kept\":%u,\"first_ms\":%.2f,\"last_ms\":%.2f,"
         "\"takeaway_ms\":%.2f,\"peak_ms\":%.2f,\"pre_short\":%s,\"overwritten\":%u,\"bad_rows\":%u,\"tempo\":\"%s\"}\n",
         c.state() == CAP_DONE ? "true" : "false", cap, cap * sizeof(PackedRow) / 1024.0, c.size(),
         c.size() ? (c.row(0).t_us - 5000000u) / 1000.0 : -1.0,
         c.size() ? (c.row(c.size() - 1).t_us - 5000000u) / 1000.0 : -1.0, (c.takeawayUs() - 5000000u) / 1000.0,
         (c.peakUs() - 5000000u) / 1000.0, c.preShort() ? "true" : "false", c.overwritten(), bad,
         c.tempo().status == TEMPO_OK ? "ok" : tempoReason(c.tempo().status));
  return 0;
}
