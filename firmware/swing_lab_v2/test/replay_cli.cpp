// Host replay tool for swingcore. Prints one JSON object per input file.
//
//   replay_cli profile <swing_NN.csv>   tempo search on a logged 200 Hz profile
//                                        (both valley rules)
//   replay_cli raw <Raw N.csv>          v1 swing-mode pipeline on a raw 1 kHz
//                                        capture (bias from the stillest 500 ms,
//                                        as analysis/raw_tempo.py)
//   replay_cli phases [--acc-off x,y,z --acc-scale x,y,z --lie deg] <Raw N.csv>
//                                        swing phases + angles at 1 ms
//
// Built twice by the Makefile: SC_REAL=double and SC_REAL=float.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "../src/swingcore/detector.h"
#include "../src/swingcore/phases.h"
#include "../src/swingcore/still.h"
#include "../src/swingcore/tempo.h"

using namespace sc;

static std::vector<std::vector<std::string>> readCsv(const char *path) {
  std::vector<std::vector<std::string>> rows;
  FILE *f = fopen(path, "r");
  if (!f) { fprintf(stderr, "cannot open %s\n", path); exit(2); }
  char line[4096];
  while (fgets(line, sizeof line, f)) {
    std::vector<std::string> r;
    std::string cur;
    for (char *p = line; *p; p++) {
      if (*p == ',') { r.push_back(cur); cur.clear(); }
      else if (*p != '\n' && *p != '\r') cur += *p;
    }
    r.push_back(cur);
    rows.push_back(r);
  }
  fclose(f);
  return rows;
}

static void printTempo(const char *key, const Tempo &t) {
  printf("\"%s\":{\"status\":\"%s\",\"start\":%d,\"top\":%d,\"peak\":%d}", key,
         t.status == TEMPO_OK ? "ok" : tempoReason(t.status), t.start, t.top, t.peak);
}

static void jsonStr(const char *s) {
  putchar('"');
  for (; *s; s++) { if (*s == '"' || *s == '\\') putchar('\\'); putchar(*s); }
  putchar('"');
}

static int doProfile(const char *path) {
  auto rows = readCsv(path);
  std::vector<uint16_t> prof;
  for (size_t i = 1; i < rows.size(); i++)
    if (rows[i].size() == 2 && !rows[i][1].empty()) prof.push_back((uint16_t)atoi(rows[i][1].c_str()));
  Tempo oldr = analyzeTempo(prof.data(), (uint16_t)prof.size(), false);
  Tempo newr = analyzeTempo(prof.data(), (uint16_t)prof.size(), true);
  printf("{\"file\":"); jsonStr(path);
  printf(",\"n\":%zu,", prof.size());
  printTempo("old", oldr); putchar(',');
  printTempo("new", newr);
  printf("}\n");
  return 0;
}

struct RawRun {
  std::vector<int32_t> t;                       // ms from the first row
  std::vector<std::array<int32_t, 3>> g, a;     // counts
  StillWindow sw;
  bool swinging = false;
  double peak = 0;
  uint32_t peak_t = 0;
  std::vector<uint16_t> prof;
  Tempo tempo;
  long off_ms = 0;
  bool ok = false;
};

// v1 swing-mode pipeline on a raw capture, as analysis/raw_tempo.py
static RawRun runRaw(const char *path) {
  RawRun R;
  auto rows = readCsv(path);
  long n0 = 0;
  bool first = true;
  for (auto &r : rows) {
    if (r.size() != 9 || r[0] == "n") continue;
    long n = atol(r[0].c_str());
    if (first) { n0 = n; first = false; }
    R.t.push_back((int32_t)(n - n0));
    R.a.push_back({atoi(r[2].c_str()), atoi(r[3].c_str()), atoi(r[4].c_str())});
    R.g.push_back({atoi(r[6].c_str()), atoi(r[7].c_str()), atoi(r[8].c_str())});
  }
  if (!stillestWindow(reinterpret_cast<const int32_t (*)[3]>(R.g.data()), (uint32_t)R.g.size(),
                      V1_LSB_PER_DPS, R.sw))
    return R;
  Detector d;
  DetectorConfig cfg;            // v1 defaults: 16.4 LSB/dps, 5-sample bins
  d.begin(cfg, R.sw.bias);
  for (size_t k = 0; k < R.g.size(); k++) {
    int32_t gg[3] = {R.g[k][0], R.g[k][1], R.g[k][2]};
    if (d.step(gg, (uint32_t)R.t[k] * 1000u)) break;
  }
  R.prof.resize(d.size());
  d.copyProfile(R.prof.data());
  R.tempo = analyzeTempo(R.prof.data(), (uint16_t)R.prof.size(), true);
  R.off_ms = (long)(d.binsTotal() - R.prof.size()) * BIN_MS;
  R.swinging = d.swinging();
  R.peak = (double)d.peak();
  R.peak_t = d.peakMs();
  R.ok = true;
  return R;
}

static int doRaw(const char *path) {
  RawRun R = runRaw(path);
  printf("{\"file\":"); jsonStr(path);
  if (!R.ok) { printf(",\"error\":\"too short\"}\n"); return 0; }
  printf(",\"bias\":[%.17g,%.17g,%.17g],\"bias_start_t\":%d,\"spread_dps\":%.17g",
         (double)R.sw.bias[0], (double)R.sw.bias[1], (double)R.sw.bias[2], R.t[R.sw.start],
         (double)R.sw.spread_dps);
  printf(",\"swinging\":%s,\"peak\":%.17g,\"peak_t\":%u,\"off_ms\":%ld,",
         R.swinging ? "true" : "false", R.peak, R.peak_t, R.off_ms);
  printTempo("tempo", R.tempo);
  printf(",\"prof\":[");
  for (size_t i = 0; i < R.prof.size(); i++) printf(i ? ",%u" : "%u", R.prof[i]);
  printf("]}\n");
  return 0;
}

// accel calibration (project notes Wiring and sensor settings), set from the command line
static double ACC_OFF[3] = {0, 0, 0}, ACC_SC[3] = {1, 1, 1}, LIE_DEG = 64;

static int doPhases(const char *path) {
  RawRun R = runRaw(path);
  printf("{\"file\":"); jsonStr(path);
  if (!R.ok || R.tempo.status != TEMPO_OK) {
    printf(",\"error\":\"%s\"}\n", R.ok ? tempoReason(R.tempo.status) : "too short");
    return 0;
  }
  size_t n = R.g.size();
  std::vector<uint32_t> tus(n);
  std::vector<std::array<real, 3>> w(n);
  for (size_t k = 0; k < n; k++) {
    tus[k] = (uint32_t)R.t[k] * 1000u;
    for (int i = 0; i < 3; i++) w[k][i] = ((real)R.g[k][i] - R.sw.bias[i]) / V1_LSB_PER_DPS;
  }
  std::vector<real> rate(n);
  GyroArrays ga(tus.data(), reinterpret_cast<const real (*)[3]>(w.data()));
  PhaseInput in;
  in.n = (uint32_t)n;
  in.s = &ga;
  in.v1_start_ms = (uint32_t)(R.off_ms + BIN_MS * R.tempo.start);
  in.v1_top_ms = (uint32_t)(R.off_ms + BIN_MS * R.tempo.top);
  in.v1_peak_ms = (uint32_t)(R.off_ms + BIN_MS * R.tempo.peak);
  in.shaft = v3(0, 0, 0);
  PhaseConfig cfg;
  Phases p = findPhases(in, cfg, rate.data());
  Vec3 up = v3(0, 0, 0);
  int32_t a0 = -1, a1 = -1;
  if (p.ok) {
    // address gravity: the still stretch before the takeaway (at least 100 samples)
    a1 = p.takeaway;
    a0 = p.address_start;
    if (a1 - a0 < 100) a0 = a1 > 100 ? a1 - 100 : 0;
    double s[3] = {0, 0, 0};
    for (int32_t k = a0; k < a1; k++)
      for (int i = 0; i < 3; i++) s[i] += (R.a[k][i] / 2048.0 - ACC_OFF[i]) / ACC_SC[i];
    up = unit(v3((real)s[0], (real)s[1], (real)s[2]));
    in.shaft = shaftFromAddress(up, (real)LIE_DEG, v3(1, 0, 0));   // v1: +X = heel
    p = findPhases(in, cfg, rate.data());
  }
  auto T = [&](int32_t i) { return i < 0 ? -1.0 : tus[i] / 1000.0; };
  printf(",\"ok\":%s,\"why\":\"%s\",\"v1\":[%u,%u,%u]", p.ok ? "true" : "false", p.why,
         in.v1_start_ms, in.v1_top_ms, in.v1_peak_ms);
  printf(",\"t\":{\"address_start\":%g,\"takeaway\":%g,\"back_max\":%g,\"top_valley\":%g,"
         "\"top_reversal\":%g,\"pause_start\":%g,\"pause_end\":%g,\"trans_end\":%g,\"impact\":%g,\"finish\":%g}",
         T(p.address_start), T(p.takeaway), T(p.back_max), T(p.top_valley), T(p.top_reversal),
         T(p.pause_start), T(p.pause_end), T(p.trans_end), T(p.impact), T(p.finish));
  printf(",\"peak_dps\":%.1f,\"address_ms\":%g,\"back_ms\":%g,\"down_ms\":%g,\"ratio\":%.4f,"
         "\"back_rev_ms\":%g,\"down_rev_ms\":%g,\"ratio_rev\":%.4f,\"pause_ms\":%g,\"transition_ms\":%g,"
         "\"follow_ms\":%g",
         (double)p.peak_dps, (double)p.address_ms, (double)p.back_ms, (double)p.down_ms, (double)p.ratio,
         (double)p.back_rev_ms, (double)p.down_rev_ms, (double)p.ratio_rev, (double)p.pause_ms,
         (double)p.transition_ms, (double)p.follow_ms);
  printf(",\"up\":[%.4f,%.4f,%.4f],\"shaft\":[%.4f,%.4f,%.4f],\"back_total_deg\":%.1f,"
         "\"back_shaft_swing_deg\":%.1f,\"back_roll_deg\":%.1f,\"impact_vs_address_deg\":%.1f,"
         "\"impact_roll_deg\":%.1f}\n",
         (double)up.x, (double)up.y, (double)up.z, (double)in.shaft.x, (double)in.shaft.y,
         (double)in.shaft.z, (double)p.back_total_deg, (double)p.back_shaft_swing_deg,
         (double)p.back_roll_deg, (double)p.impact_vs_address_deg, (double)p.impact_roll_deg);
  return 0;
}

static bool parse3(const char *s, double *o) { return sscanf(s, "%lf,%lf,%lf", o, o + 1, o + 2) == 3; }

int main(int argc, char **argv) {
  if (argc < 3) {
    fprintf(stderr, "usage: replay_cli profile|raw|phases [--acc-off x,y,z --acc-scale x,y,z --lie deg] FILE...\n");
    return 2;
  }
  for (int i = 2; i < argc; i++) {
    if (!strcmp(argv[i], "--acc-off") && i + 1 < argc) { parse3(argv[++i], ACC_OFF); continue; }
    if (!strcmp(argv[i], "--acc-scale") && i + 1 < argc) { parse3(argv[++i], ACC_SC); continue; }
    if (!strcmp(argv[i], "--lie") && i + 1 < argc) { LIE_DEG = atof(argv[++i]); continue; }
    if (!strcmp(argv[1], "profile")) doProfile(argv[i]);
    else if (!strcmp(argv[1], "raw")) doRaw(argv[i]);
    else if (!strcmp(argv[1], "phases")) doPhases(argv[i]);
    else { fprintf(stderr, "unknown mode %s\n", argv[1]); return 2; }
  }
  return 0;
}
