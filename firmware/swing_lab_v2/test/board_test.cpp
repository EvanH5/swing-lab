// The swing loop on the board (G1), host side:
//  1. SwingLoop: v1's arming lines word for word, button / Bluetooth / USB arm and cancel,
//     the 1.5 s settle + 0.5 s still check, the 60 s timeout, a silent sensor.
//  2. Button debounce, sensor-clock check, sleep policy (idle timeout, battery, USB power).
//  3. The whole board pipeline on a simulated swing: rows -> FIFO words timed by a sensor
//     clock 0.73 % fast -> FIFO parser corrected with freq_fine -> SwingLoop (arming, 3.5 s
//     ring) -> analysis read straight from the ring (only the rate array as scratch) with
//     the stored accel calibration -> USB report + raw block -> stored record. Writes what
//     the board would send over USB (<prefix>_serial.txt) and the record (<prefix>.rec) for
//     run_tests.py to replay through logger/session_logger.py and logger/swing_record.py.
//   board_test <sim.csv> <prefix> [--xl-offset x,y,z] [--real-tick-ps N]
// --real-tick-ps: the sensor's real timestamp count (ps); run_tests.py takes it from the bench
// still tests (bench_04-08: 1934.1 Hz by the crystal, 1920.1 Hz by the nominal 21.7 us count).
// Prints PASS/FAIL lines, an "E2E {json}" line, and RESULT: PASS|FAIL (exit code 1 on FAIL).
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "../src/sensor/fifo.h"
#include "../src/swingcore/accelcal.h"
#include "../src/swingcore/clockcheck.h"
#include "../src/swingcore/record.h"
#include "../src/swingcore/power.h"
#include "../src/swingcore/report.h"
#include "../src/swingcore/sleep.h"
#include "../src/swingcore/swingloop.h"
#include "../src/swingcore/synthswing.h"
#include "../src/swingcore/v2swing.h"

using namespace sc;

static int fails = 0;
static void check(bool ok, const std::string &m) {
  printf("%s %s\n", ok ? "PASS" : "FAIL", m.c_str());
  if (!ok) fails++;
}
struct StrOut : Out {
  std::string s;
  void write(const char *t) override { s += t; }
};

static const double ODR = 1934.0;               // the bench board's real rate (crystal)

static LoopConfig loopCfg() {
  LoopConfig c;
  c.cap.odr_hz = (real)(1920.0 * (1 + 0.0013 * 5));
  return c;
}

// still rows (gyro g counts per axis, plus an optional square-wave wobble on one axis)
static V2Row stillRow(uint32_t k, int wob_axis = -1, int wob = 0) {
  V2Row r = {};
  r.t_us = (uint32_t)std::lround(k * 1e6 / ODR);
  r.g[0] = 2; r.g[1] = -1; r.g[2] = 0;
  if (wob_axis >= 0) r.g[wob_axis] += (k & 1) ? wob : -wob;
  r.a[2] = (int16_t)(1000.0 / 0.488);
  return r;
}

// Feeds rows from k0 for `ms` of sensor time; returns the events seen (bit per event).
static unsigned feed(SwingLoop &L, uint32_t &k, uint32_t t0_ms, double ms, int wob_axis = -1, int wob = 0) {
  unsigned ev = 0;
  uint32_t n = (uint32_t)(ms * ODR / 1000);
  for (uint32_t i = 0; i < n; i++, k++) {
    V2Row r = stillRow(k, wob_axis, wob);
    uint32_t now = t0_ms + r.t_us / 1000;
    L.row(r, now);
    ev |= 1u << L.poll(now);
  }
  return ev;
}

static void loopTests() {
  std::vector<PackedRow> ring(6800);
  // 1. press -> hold still -> armed -> press = cancel
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    check(L.state() == LOOP_IDLE && L.led() == LED_OFF && !L.sensorOn(), "starts idle, LED left to the board's idle code");
    uint32_t k = 0;
    check(L.press(1000) && L.poll(1000) == EV_START_SENSOR && L.led() == LED_HOLD_STILL,
          "button press: '# Hold still...', start the sensor, LED hold-still flicker");
    unsigned ev = feed(L, k, 1000, 1400);
    check(L.state() == LOOP_SETTLE && ev == 1u, "still settling after 1.4 s (rows not used yet)");
    feed(L, k, 1000, 700);
    check(L.state() == LOOP_ARMED && L.led() == LED_ARMED, "armed 2 s after the press (1.5 s settle + 0.5 s still check)");
    real b[3] = {L.armingBias()[0], L.armingBias()[1], L.armingBias()[2]};
    check(std::fabs(b[0] - 2) < 1e-3 && std::fabs(b[1] + 1) < 1e-3 && std::fabs(b[2]) < 1e-3,
          "arming bias = the still rows' gyro mean (2, -1, 0 counts)");
    uint32_t now = 1000 + stillRow(k).t_us / 1000;
    check(L.press(now) && L.poll(now) == EV_STOP_SENSOR && L.stopReason() == STOP_CANCELLED && L.state() == LOOP_IDLE,
          "button while armed: cancelled, sensor off");
    check(o.s == "# Hold still...\n# ARMED - swing when ready.\n# Cancelled.\n",
          "lines word for word: '# Hold still...', '# ARMED - swing when ready.', '# Cancelled.'");
  }
  // 2. not still: a 12 dps square wobble on axis 1
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    uint32_t k = 0;
    L.press(0);
    L.poll(0);
    unsigned ev = feed(L, k, 0, 2100, 1, 43);   // +/-43 counts = 86 counts peak to peak = 12.04 dps
    check(L.state() == LOOP_IDLE && (ev & (1u << EV_STOP_SENSOR)) && L.stopReason() == STOP_NOT_STILL &&
              o.s == "# Hold still...\n# Not still enough (axis 1, wobble 12.0 dps). Press the button to retry.\n",
          "wobble 12 dps on axis 1: '# Not still enough (axis 1, wobble 12.0 dps). Press the button to retry.' (v1's format)");
    // the wobble during the settle doesn't count (the press shakes the club)
    StrOut o2;
    SwingLoop L2;
    L2.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o2);
    k = 0;
    L2.press(0);
    L2.poll(0);
    feed(L2, k, 0, 1400, 0, 200);
    feed(L2, k, 0, 700);
    check(L2.state() == LOOP_ARMED, "a shake during the 1.5 s settle doesn't stop the arming");
  }
  // 3. Bluetooth: arm only when idle, cancel only while arming/armed; timeout after 60 s
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    check(!L.cancel(0) && o.s.empty(), "Bluetooth CANCEL while idle: refused (status 1), nothing printed");
    uint32_t k = 0;
    check(L.arm(0) && L.poll(0) == EV_START_SENSOR, "Bluetooth ARM while idle: arms like the button");
    check(!L.arm(10), "Bluetooth ARM while arming: refused");
    feed(L, k, 0, 2100);
    check(L.state() == LOOP_ARMED, "armed");
    unsigned ev = feed(L, k, 0, 59000);
    check(L.state() == LOOP_ARMED && !(ev & (1u << EV_STOP_SENSOR)), "still armed 59 s later");
    ev = feed(L, k, 0, 1500);
    check(L.state() == LOOP_IDLE && (ev & (1u << EV_STOP_SENSOR)) && L.stopReason() == STOP_TIMEOUT &&
              o.s == "# Hold still...\n# ARMED - swing when ready.\n# Timed out - no swing detected. Press the button to arm again.\n",
          "60 s armed without a swing: '# Timed out - no swing detected. Press the button to arm again.'");
    L.arm(100000);
    L.poll(100000);
    check(L.cancel(100100) && L.poll(100100) == EV_STOP_SENSOR, "Bluetooth CANCEL while arming: cancelled, sensor off");
  }
  // 4. a cancel before the board started the sensor: no stop event for a sensor that never ran
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    L.press(0);
    L.press(5);
    check(L.poll(5) == EV_NONE && L.state() == LOOP_IDLE && o.s == "# Hold still...\n# Cancelled.\n",
          "press + press before the next loop pass: cancelled, no sensor start or stop");
  }
  // 5. a silent sensor while arming, and while armed
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    L.press(0);
    L.poll(0);
    bool stopped = false;
    for (uint32_t t = 0; t <= 3000 && !stopped; t += 10) stopped = L.poll(t) == EV_STOP_SENSOR;
    check(stopped && L.stopReason() == STOP_NO_DATA &&
              o.s == "# Hold still...\n# Calibration failed: sensor read errors (check wiring)\n",
          "no rows at all: '# Calibration failed: sensor read errors (check wiring)' within 1 s (v1's line)");
    StrOut o2;
    SwingLoop L2;
    L2.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o2);
    uint32_t k = 0;
    L2.press(0);
    L2.poll(0);
    feed(L2, k, 0, 2500);
    uint32_t last = stillRow(k).t_us / 1000;
    stopped = false;
    for (uint32_t t = last; t <= last + 2000 && !stopped; t += 10) stopped = L2.poll(t) == EV_STOP_SENSOR;
    check(stopped && L2.stopReason() == STOP_NO_DATA &&
              o2.s.find("# Timed out - no data from the sensor (check wiring). Press the button to arm again.\n") != std::string::npos,
          "rows stop while armed: '# Timed out - no data from the sensor ...' (starts with '# Timed out', so the Swing Lab drops the clip)");
  }
  // 6. too few rows in the still check (sensor read errors)
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    L.press(0);
    L.poll(0);
    uint32_t k = 0;
    feed(L, k, 0, 1600);
    for (int i = 0; i < 1100; i++, k += 3) {       // only every 3rd row arrives
      V2Row r = stillRow(k);
      L.row(r, r.t_us / 1000);
      L.poll(r.t_us / 1000);
    }
    check(L.state() == LOOP_IDLE && o.s.find("# Calibration failed: sensor read errors (check wiring)") != std::string::npos,
          "a third of the rows in the still check: '# Calibration failed: sensor read errors (check wiring)'");
  }
  // 7. button debounce
  {
    Button b(30);
    int presses = 0;
    uint32_t t = 0;
    auto run = [&](bool level, uint32_t ms) { for (uint32_t i = 0; i < ms; i++, t++) presses += b.update(level, t); };
    run(false, 100);
    for (int i = 0; i < 5; i++) { run(true, 3); run(false, 2); }   // contact bounce
    run(true, 300);
    for (int i = 0; i < 5; i++) { run(false, 3); run(true, 2); }   // release bounce
    run(false, 300);
    run(true, 10);                                                 // a 10 ms glitch
    run(false, 100);
    check(presses == 1, "button: a bouncing press and release count once, a 10 ms glitch not at all (" +
                            std::to_string(presses) + " press)");
  }
  // 8. clock check
  {
    ClockCheck c;
    const double real_tick_us = 1e6 / (46080.0 * 1.0073);   // bench_04: the sensor runs 0.73 % fast
    c.start(1000, 50000);
    c.sample(1000 + (uint32_t)(3.0e6 / real_tick_us), 50000 + 3000000);
    float ppm_ff = c.ppm(lsm::tickPsFromFreqFine(5)), ppm_nom = c.ppm(lsm::TICK_PS_NOMINAL);
    double want_ff = (lsm::tickPsFromFreqFine(5) / 1e6 / real_tick_us - 1) * 1e6;
    double want_nom = (lsm::TICK_PS_NOMINAL / 1e6 / real_tick_us - 1) * 1e6;
    char m[260];
    snprintf(m, sizeof m, "clock check over 3 s with the sensor 0.73 %% fast: the freq_fine count reads %+.0f ppm (expected %+.0f), "
             "the nominal 21.7 us %+.0f ppm (expected %+.0f); the crystal's count %.4f us", ppm_ff, want_ff, ppm_nom, want_nom,
             c.measuredTickPs() / 1e6);
    check(std::fabs(ppm_ff - want_ff) < 5 && std::fabs(ppm_nom - want_nom) < 5 &&
              std::fabs(c.measuredTickPs() / 1e6 - real_tick_us) < 0.0005, m);
  }
}

// ---------------------------------------------------------------- sleep (bench test 13)
static void sleepTests() {
  const uint32_t MIN = 60000;
  SleepPolicy P;
  P.begin(SleepConfig(), 0);
  // idle: 10 min after the last thing that happened
  check(P.update(10 * MIN - 1, false, false, false) == SLEEP_NONE && P.update(10 * MIN, false, false, false) == SLEEP_IDLE,
        "idle timeout: awake at 9:59.999, sleeps at 10:00 with nothing happening");
  P.begin(SleepConfig(), 0);
  P.activity(7 * MIN);
  check(P.update(16 * MIN, false, false, false) == SLEEP_NONE && P.update(17 * MIN, false, false, false) == SLEEP_IDLE,
        "a button press / swing / USB command / Bluetooth request at 7 min starts the 10 min again");
  P.begin(SleepConfig(), 0);
  bool awake = true;
  for (uint32_t t = 0; t <= 30 * MIN; t += 1000) awake &= P.update(t, true, false, false) == SLEEP_NONE;
  check(awake && P.update(30 * MIN + 9 * MIN, false, false, false) == SLEEP_NONE,
        "never while arming, armed, saving or sending; the 10 min count from when that ends");
  P.begin(SleepConfig(), 0);
  awake = true;
  for (uint32_t t = 0; t <= 120 * MIN; t += 1000) awake &= P.update(t, false, true, t > 5 * MIN) == SLEEP_NONE;
  check(awake && P.update(120 * MIN + 9 * MIN, false, false, false) == SLEEP_NONE &&
            P.update(130 * MIN, false, false, false) == SLEEP_IDLE,
        "on USB power never (bench, charger, a logger listening; even with a low reading); unplugged: 10 min from the unplug");
  // battery
  P.begin(SleepConfig(), 0);
  SleepReason r = SLEEP_NONE;
  for (uint32_t t = 0; t < 20000; t += 100) r = P.update(t, false, false, true);     // 20 s critical
  for (uint32_t t = 20000; t < 40000; t += 100) r = P.update(t, false, false, false); // recovers
  for (uint32_t t = 40000; t < 65000 && r == SLEEP_NONE; t += 100) r = P.update(t, false, false, true);
  check(r == SLEEP_NONE, "battery critical for 20 s, then not, then 25 s: no sleep (a dip under load isn't empty)");
  uint32_t at = 0;
  for (uint32_t t = 65000; t < 200000 && r == SLEEP_NONE; t += 100) { r = P.update(t, false, false, true); at = t; }
  check(r == SLEEP_BATTERY && at - 40000 >= 30000 && at - 40000 < 30200,
        "battery critical 30 s in a row: sleeps ('battery empty')");
  P.begin(SleepConfig(), 0);
  r = SLEEP_NONE;
  for (uint32_t t = 0; t < 120000; t += 100) r = r != SLEEP_NONE ? r : P.update(t, true, false, true);
  check(r == SLEEP_NONE, "battery critical mid-swing: the swing is saved first (no sleep while busy)");
  check(tooLowToRun(3400, false, BATT_CRITICAL_MV) && !tooLowToRun(3400, true, BATT_CRITICAL_MV) &&
            !tooLowToRun(3700, false, BATT_CRITICAL_MV) && !tooLowToRun(0, false, BATT_CRITICAL_MV),
        "at boot: 3.40 V on battery = straight back to sleep; on USB, 3.70 V or no reading = run");
  // the program shut off (user, 2026-11-26): its SLEEP request, or the connection ending
  P.begin(SleepConfig(), 0);
  P.linkConnected(1000);
  P.programClosed(60000);
  check(P.update(60500, false, false, false) == SLEEP_NONE && P.update(61000, false, false, false) == SLEEP_PROGRAM_CLOSED,
        "the program closes (Bluetooth SLEEP request): sleeps 1 s later, after its reply has gone out");
  P.begin(SleepConfig(), 0);
  P.linkConnected(1000);
  P.programClosed(60000);
  P.linkDisconnected(60100);
  r = SLEEP_NONE;
  for (uint32_t t = 60100; t < 70000 && r == SLEEP_NONE; t += 100) r = P.update(t, t < 65000, false, false);
  check(r == SLEEP_PROGRAM_CLOSED, "a SLEEP request mid-swing: the swing is saved first, then it sleeps");
  P.begin(SleepConfig(), 0);
  P.linkConnected(1000);
  P.linkDisconnected(5 * MIN);
  check(P.update(7 * MIN - 1, false, false, false) == SLEEP_NONE && P.update(7 * MIN, false, false, false) == SLEEP_LINK_LOST,
        "the connection ends without the request (out of range, Mac asleep, crash): sleeps after 2 min with no reconnect");
  P.begin(SleepConfig(), 0);
  P.linkConnected(1000);
  P.linkDisconnected(5 * MIN);
  P.linkConnected(6 * MIN);
  check(P.update(8 * MIN, false, false, false) == SLEEP_NONE, "a reconnect within the 2 min keeps it awake");
  P.begin(SleepConfig(), 0);
  P.linkConnected(1000);
  P.linkDisconnected(5 * MIN);
  P.buttonPressed(6 * MIN);
  P.programClosed(6 * MIN + 100);
  P.buttonPressed(6 * MIN + 500);
  check(P.update(8 * MIN, false, false, false) == SLEEP_NONE && P.update(16 * MIN + 500, false, false, false) == SLEEP_IDLE,
        "a button press cancels a pending 'connection lost' / 'program closed' sleep; then the 10 min idle rule");
  P.begin(SleepConfig(), 0);
  check(P.update(3 * MIN, false, false, false) == SLEEP_NONE, "never connected: only the idle rule (no 'connection lost')");
  P.begin(SleepConfig(), 0);
  P.linkConnected(1000);
  P.programClosed(2000);
  P.linkDisconnected(2100);
  awake = true;
  for (uint32_t t = 2000; t < 60 * MIN; t += 1000) awake &= P.update(t, false, true, false) == SLEEP_NONE;
  check(awake, "on USB power neither the program closing nor a lost connection puts it to sleep (bench, charger)");
  // the press that wakes the board
  Button b(30);
  b.begin(true, 0);
  int presses = 0;
  for (uint32_t t = 0; t < 400; t++) presses += b.update(t < 200, t);   // still held after the restart, then released
  for (uint32_t t = 400; t < 600; t++) presses += b.update(t >= 450 && t < 550, t);
  check(presses == 1, "the button press that wakes the board doesn't arm it; the next press does (" + std::to_string(presses) +
                          " press)");
  // LED codes for sleep
  bool ok = true;
  int blinksB = 0, blinksR = 0;
  uint8_t pb = 0, pr = 0;
  for (uint32_t t = 0; t < 1500; t++) {
    uint8_t b2 = ledOutput(LED_SLEEP, false, t), r2 = ledOutput(LED_BATTERY_EMPTY, false, t);
    ok &= (b2 == 0 || b2 == LED_B) && (r2 == 0 || r2 == LED_R);
    blinksB += b2 && !pb; blinksR += r2 && !pr;
    pb = b2; pr = r2;
  }
  check(ok && blinksB == 3 && blinksR == 3, "going to sleep: 3 slow blue blinks in 1.5 s; battery empty: 3 slow red ones");
}

// ---------------------------------------------------------------- the board's dry run ('S')
// The synthetic swing through the swing loop and analysis, as the board's 'S' runs it (no sensor,
// no alignment, no calibration). Writes the report the board should print to <dir>/dryrun_host.txt.
static void dryRunTest(const char *dir) {
  const uint32_t ring_rows = (uint32_t)(3.5 * ODR);
  std::vector<PackedRow> ring(ring_rows);
  std::vector<real> rate(ring_rows);
  LoopConfig cfg = loopCfg();
  StrOut o;
  SwingLoop L;
  L.begin(ring.data(), ring_rows, cfg, &o);
  const uint32_t T0 = 5000;
  L.press(T0);
  bool started = L.poll(T0) == EV_START_SENSOR, swing = false;
  uint32_t n = (uint32_t)(SYNTH_SWING_MS * cfg.cap.odr_hz / 1000);
  for (uint32_t k = 0; k < n && !swing; k++) {
    V2Row r = synthSwingRow(k, cfg.cap.odr_hz);
    uint32_t now = T0 + r.t_us / 1000;
    L.row(r, now);
    swing = L.poll(now) == EV_SWING;
  }
  check(started && swing, "dry run: the synthetic swing arms (still), triggers and is captured by the swing loop");
  if (!swing) return;
  V2Scales s;
  s.odr_hz = cfg.cap.odr_hz;
  V2Result R = analyzeV2(L.capture(), s, ClubAxes(), ClubSettings(), rate.data());
  ReportInfo info;
  info.fw = "dry run";
  info.swing_no = 1;
  writeSwingReport(o, R, s, info);
  bool ratio_ok = R.ok && R.tempo.status == TEMPO_OK && R.ph.ratio_rev > 2.3 && R.ph.ratio_rev < 2.4;
  char m[200];
  snprintf(m, sizeof m, "dry run analysis: tempo found, 1 ms ratio %.3f (takeaway ~3025, top = the backswing's end at 4200, impact 4700 ms: ~2.35), "
           "no ball, %u capture rows", (double)R.ph.ratio_rev, L.capture().size());
  check(ratio_ok && !R.ball, m);
  if (!dir) return;                      // only when run_tests.py gives an output folder
  FILE *f = fopen((std::string(dir) + "/dryrun_host.txt").c_str(), "w");
  if (f) { fputs(o.s.c_str(), f); fclose(f); }
}

// ---------------------------------------------------------------- sensor reset recovery (2026-11-26)
// Bench test 9: a jolt reset the sensor (power dip on the breadboard). The board restarts it and
// carries on; these check the swingcore side of that.
static void resetTests() {
  // 1. the FIFO parser carries its timeline across a restart (the sensor's counter starts at 0 again)
  {
    const uint32_t tick = lsm::tickPsFromFreqFine(5);
    lsm::FifoParser p;
    p.setTick(tick);
    uint8_t enc[28];
    uint32_t last_t = 0, k = 0;
    double worst = 0;
    auto feedRow = [&](uint32_t t_true, uint32_t t_sensor, int16_t tag) {
      lsm::Row r = {};
      r.t_us = t_sensor;
      r.g[0] = tag;
      uint32_t n = lsm::encodeRow(r, (uint8_t)(k++ & 3), true, enc, tick);
      for (uint32_t o = 0; o < n; o += 7)
        if (p.feed(enc + o)) {
          double e = std::fabs((double)p.row().t_us - (double)(p.row().g[0] * 517.5));
          if (e > worst) worst = e;
          last_t = p.row().t_us;
        }
      (void)t_true;
    };
    for (int i = 0; i < 2000; i++) feedRow(i * 517.5, (uint32_t)std::lround(i * 517.5), (int16_t)i);
    // the sensor resets: 87 samples (45 ms) are lost, its counter restarts at 0
    uint32_t last_true = (uint32_t)std::lround(1999 * 517.5);   // the last row the parser has finished is 1998
    p.rebase((uint32_t)std::lround(2087 * 517.5));                // the board: last row's time + micros() since
    for (int i = 2087; i < 4000; i++) feedRow(i * 517.5, (uint32_t)std::lround((i - 2087) * 517.5), (int16_t)i);
    char m[200];
    snprintf(m, sizeof m, "FIFO parser after a sensor restart (45 ms gap, counter back at 0): times carry on, worst error %.1f us", worst);
    check(worst <= 12.5 && last_t > last_true, m);   // half a count (10.8 us) + the test's own rounding
  }
  std::vector<PackedRow> ring(6800);
  // 2. a restart during the still check starts the 0.5 s window again instead of failing it
  {
    StrOut o;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), loopCfg(), &o);
    uint32_t k = 0;
    L.press(0);
    L.poll(0);
    feed(L, k, 0, 1700);                      // settle + 0.2 s of still check
    k += (uint32_t)(0.045 * ODR);             // 45 ms of rows lost
    L.sensorRestarted(stillRow(k).t_us / 1000);
    feed(L, k, 0, 700);
    check(L.state() == LOOP_ARMED && L.resets() == 1 && o.s == "# Hold still...\n# ARMED - swing when ready.\n",
          "a sensor restart during the still check: the check starts again and arms (no 'Calibration failed')");
  }
  // 3. the sensor stops mid-swing and can't be restarted: the swing is kept up to that moment
  {
    StrOut o;
    SwingLoop L;
    LoopConfig cfg = loopCfg();
    L.begin(ring.data(), (uint32_t)ring.size(), cfg, &o);
    L.press(0);
    L.poll(0);
    uint32_t n = (uint32_t)(SYNTH_SWING_MS * cfg.cap.odr_hz / 1000), last = 0;
    for (uint32_t k = 0; k < n; k++) {
      V2Row r = synthSwingRow(k, cfg.cap.odr_hz);
      if (r.t_us > 4650000) break;            // the sensor dies 50 ms before the synthetic impact (4700 ms)
      last = r.t_us / 1000;
      L.row(r, last);
      L.poll(last);
    }
    LoopEvent e = EV_NONE;
    for (uint32_t t = last; t < last + 2000 && e == EV_NONE; t += 10) e = L.poll(t);
    V2Scales sc_;
    sc_.odr_hz = cfg.cap.odr_hz;
    std::vector<real> rate(ring.size());
    V2Result R = e == EV_SWING ? analyzeV2(L.capture(), sc_, ClubAxes(), ClubSettings(), rate.data()) : V2Result();
    check(e == EV_SWING && L.cutShort() &&
              o.s.find("# Sensor stopped mid-swing - keeping the swing up to that moment.\n") != std::string::npos &&
              o.s.find("Timed out") == std::string::npos && L.capture().size() > 4000,
          "the sensor dies mid-swing for good: '# Sensor stopped mid-swing - keeping the swing up to that moment.', "
          "the capture so far is analysed and stored (" + std::to_string(L.capture().size()) + " rows; " +
          (R.ok ? "analysis ok" : std::string("analysis: ") + R.why) + ")");
    StrOut rep;
    ReportInfo info;
    info.cut_short = true;
    info.sensor_resets = 0;
    writeSwingReport(rep, R, sc_, info);
    check(rep.s.find("# v2_capture: cut short: the sensor stopped mid-swing\n") != std::string::npos &&
              rep.s.find("# v2_sensor_resets: 0\n") != std::string::npos,
          "the report says so: v2_capture 'cut short: the sensor stopped mid-swing', v2_sensor_resets");
  }
  // 4. the whole loop with a reset just before impact and the board's restart: same swing as without
  {
    LoopConfig cfg = loopCfg();
    // transient: what the board saw on 2026-11-27 (bench test 9, board swings 14-17): the first row after a
    // restart repeats the last one before it, then the gyro starts up ringing - 0, then up to +-2700 dps
    // swinging at ~380 Hz, decaying over ~15 ms - before it follows the motion.
    auto run = [&](bool reset, bool transient, V2Result &R, uint32_t &gaps, uint32_t &resets) {
      StrOut o;
      SwingLoop L;
      L.begin(ring.data(), (uint32_t)ring.size(), cfg, &o);
      L.press(0);
      L.poll(0);
      const uint32_t tick = lsm::tickPsFromFreqFine(5);
      lsm::FifoParser p;
      p.setTick(tick);
      uint8_t enc[28];
      uint32_t n = (uint32_t)(SYNTH_SWING_MS * cfg.cap.odr_hz / 1000), t_origin = 0;
      bool did = false, done = false;
      int32_t since = -1;                                // rows since the restart
      V2Row before = {};                                 // the last row before the reset
      for (uint32_t k = 0; k < n && !done; k++) {
        V2Row r = synthSwingRow(k, cfg.cap.odr_hz);
        if (!did) before = r;
        if (reset && !did && r.t_us >= 4650000) {     // 45 ms of rows lost, then the restart
          did = true;
          k += (uint32_t)(0.045 * cfg.cap.odr_hz);
          r = synthSwingRow(k, cfg.cap.odr_hz);
          p.rebase(r.t_us);            // the board: the last row's time + micros() since then = this row's time
          t_origin = r.t_us;
          L.sensorRestarted(r.t_us / 1000);
          since = 0;
        }
        lsm::Row sr = {};
        sr.t_us = r.t_us - t_origin;                     // the sensor's own counter restarted
        for (int i = 0; i < 3; i++) { sr.g[i] = r.g[i]; sr.a[i] = r.a[i]; sr.h[i] = r.h[i]; }
        if (transient && since >= 0 && since < 32) {
          static const double dir[3] = {0.45, 0.33, 0.83};
          for (int i = 0; i < 3; i++) {
            double ring = 21400.0 * std::exp(-(since - 2) / 8.0) * std::sin(2 * M_PI * (since - 2) / 5.0) * dir[i];
            double g = since == 0 ? before.g[i] : since < 3 ? 0 : r.g[i] * (since / 32.0) + ring;
            sr.g[i] = (int16_t)std::max(-32768.0, std::min(32767.0, g));
          }
          if (since == 0)
            for (int i = 0; i < 3; i++) { sr.a[i] = before.a[i]; sr.h[i] = before.h[i]; }
        }
        if (since >= 0) since++;
        uint32_t m = lsm::encodeRow(sr, (uint8_t)(k & 3), true, enc, tick);
        for (uint32_t o2 = 0; o2 < m && !done; o2 += 7) {
          if (!p.feed(enc + o2)) continue;
          V2Row v;
          v.t_us = p.row().t_us;
          for (int i = 0; i < 3; i++) { v.g[i] = p.row().g[i]; v.a[i] = p.row().a[i]; v.h[i] = p.row().h[i]; }
          L.row(v, v.t_us / 1000);
          done = L.poll(v.t_us / 1000) == EV_SWING;
        }
      }
      V2Scales sc_;
      sc_.odr_hz = cfg.cap.odr_hz;
      std::vector<real> rate(ring.size());
      R = done ? analyzeV2(L.capture(), sc_, ClubAxes(), ClubSettings(), rate.data()) : V2Result();
      gaps = R.sample_gaps;
      resets = L.resets();
      return done;
    };
    V2Result A, B, C;
    uint32_t ga = 0, gb = 0, gc = 0, ra = 0, rb = 0, rc = 0;
    bool okA = run(false, false, A, ga, ra), okB = run(true, false, B, gb, rb), okC = run(true, true, C, gc, rc);
    char m[300];
    snprintf(m, sizeof m, "a 45 ms sensor reset just before impact, restarted: swing captured and analysed; 1 ms ratio %.3f vs %.3f "
             "without the reset, impact %.2f vs %.2f ms; %u sample gap, %u restart",
             (double)B.ph.ratio_rev, (double)A.ph.ratio_rev, (double)B.impact_ms, (double)A.impact_ms, gb, rb);
    check(okA && okB && A.ok && B.ok && std::fabs(B.ph.ratio_rev - A.ph.ratio_rev) < 0.05 * A.ph.ratio_rev &&
              std::fabs(B.impact_ms - A.impact_ms) < 50 && gb == 1 && ga == 0 && rb == 1, m);
    real maxA = 0, maxC = 0;
    for (int i = 0; i < 3; i++) { maxA = std::max(maxA, A.max_abs_gyro_dps[i]); maxC = std::max(maxC, C.max_abs_gyro_dps[i]); }
    snprintf(m, sizeof m, "the same reset with a stale row and the gyro's start-up ringing (to %.0f dps) after the restart: "
             "all dropped - same as without them: peak %.0f vs %.0f dps (largest axis %.0f vs %.0f without a reset), 1 ms "
             "ratio %.3f vs %.3f, impact %.2f vs %.2f ms; %u sample gap", 21400 * 0.14,
             (double)C.peak_filtered_dps, (double)B.peak_filtered_dps, (double)maxC, (double)maxA, (double)C.ph.ratio_rev,
             (double)B.ph.ratio_rev, (double)C.impact_ms, (double)B.impact_ms, gc);
    check(okC && C.ok && C.peak_filtered_dps == B.peak_filtered_dps && maxC <= maxA * 1.01 &&
              C.ph.ratio_rev == B.ph.ratio_rev && C.impact_ms == B.impact_ms &&
              gc == 1 && rc == 1, m);
  }
}

// ---------------------------------------------------------------- whole pipeline
static bool loadSim(const char *path, std::vector<V2Row> &rows) {
  FILE *f = fopen(path, "r");
  if (!f) return false;
  char line[512];
  while (fgets(line, sizeof line, f)) {
    long v[11];
    if (line[0] == '#' || sscanf(line, "%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld", &v[0], &v[1], &v[2], &v[3], &v[4],
                                 &v[5], &v[6], &v[7], &v[8], &v[9], &v[10]) != 11)
      continue;
    V2Row r;
    r.t_us = (uint32_t)v[0];
    for (int i = 0; i < 3; i++) { r.g[i] = (int16_t)v[1 + i]; r.a[i] = (int16_t)v[4 + i]; r.h[i] = (int16_t)v[7 + i]; }
    rows.push_back(r);
  }
  fclose(f);
  return !rows.empty();
}

struct VecSink { std::vector<uint8_t> b; };
static bool vecSink(void *ctx, const uint8_t *p, uint32_t n) {
  static_cast<VecSink *>(ctx)->b.insert(static_cast<VecSink *>(ctx)->b.end(), p, p + n);
  return true;
}
static V2Row capRow(void *ctx, uint32_t i) { return static_cast<SwingCapture *>(ctx)->row(i); }

static void pipeline(const char *sim, const char *prefix, const double xoff[3], uint32_t real_tick) {
  std::vector<V2Row> src;
  if (!loadSim(sim, src)) { check(false, std::string("read ") + sim); return; }
  const int8_t FF = 5;
  // RAM the board sets aside: the ring for 3.5 s at the real rate, and the rate array
  const uint32_t ring_rows = (uint32_t)(3.5 * ODR);
  std::vector<PackedRow> ring(ring_rows);
  std::vector<real> rate(ring_rows);
  StrOut usb;
  usb.write("# swing_lab_v2 0.4.0 (host board_test)\n# WHO_AM_I=0x73\n# sensor: ok\n");
  SwingLoop L;
  LoopConfig cfg = loopCfg();
  L.begin(ring.data(), ring_rows, cfg, &usb);
  lsm::FifoParser parser;
  ClockCheck clk;
  const uint32_t MS0 = 7000;                       // the board's millis() at the press
  auto ticksAt = [&](uint32_t t_us) { return (uint32_t)((uint64_t)t_us * 1000000u / real_tick); };
  L.press(MS0);
  bool started = false, swing = false;
  uint8_t enc[28];
  size_t k = 0;
  if (L.poll(MS0) == EV_START_SENSOR) {
    started = true;
    parser.reset();
    parser.setTick(lsm::tickPsFromFreqFine(FF));
    clk.start(ticksAt(0), MS0 * 1000u);
  }
  for (; k < src.size() && started && !swing; k++) {
    lsm::Row sr = {};
    sr.t_us = src[k].t_us;
    for (int i = 0; i < 3; i++) { sr.g[i] = src[k].g[i]; sr.a[i] = src[k].a[i]; sr.h[i] = src[k].h[i]; }
    uint32_t n = lsm::encodeRow(sr, (uint8_t)(k & 3), true, enc, real_tick);
    for (uint32_t o = 0; o < n && !swing; o += 7) {
      if (!parser.feed(enc + o)) continue;
      const lsm::Row &pr = parser.row();
      V2Row r;
      r.t_us = pr.t_us;
      for (int i = 0; i < 3; i++) { r.g[i] = pr.g[i]; r.a[i] = pr.a[i]; r.h[i] = pr.h[i]; }
      uint32_t now = MS0 + src[k].t_us / 1000;
      L.row(r, now);
      LoopEvent e = L.poll(now);
      if (e == EV_SWING) { swing = true; clk.sample(ticksAt(src[k].t_us), MS0 * 1000u + src[k].t_us); }
      else if (e == EV_STOP_SENSOR) started = false;
    }
  }
  check(swing, "simulated swing captured by the swing loop (button, hold still, armed, trigger, 300 ms after the peak)");
  if (!swing) return;
  SwingCapture &cap = L.capture();
  // the stored calibration -> analysis scales
  StoredCal sc_;
  for (int i = 0; i < 3; i++) { sc_.xl_offset_g[i] = (float)xoff[i]; sc_.xl_scale[i] = 1; }
  V2Scales s;
  s.odr_hz = cfg.cap.odr_hz;
  applyCal(sc_, s);
  ClubAxes none;
  ClubSettings set;
  V2Result R = analyzeV2(cap, s, none, set, rate.data());
  check(R.ok && !R.aligned, std::string("analysis read straight from the ring, no club alignment (bench): ") +
                                (R.ok ? "ok" : R.why));
  ReportInfo info;
  info.fw = "swing_lab_v2 0.4.0 (host board_test)";
  info.swing_no = 1;
  info.temp_c = 24.5f;
  info.battery_v = 4.1f;
  info.pre_short = cap.preShort();
  info.ts_us_per_tick = (real)(lsm::tickPsFromFreqFine(FF) / 1e6);
  info.clock_checked = clk.ok();
  info.clock_check_ppm = clk.ppm(lsm::tickPsFromFreqFine(FF));
  info.analysis_ms = 0;
  // the summary text is built in the rate array (free once the analysis is done), as on the board
  StrOut summ;
  writeSwingReport(summ, R, s, info);
  check(summ.s.size() < rate.size() * sizeof(real), "the report text fits in the rate array (" + std::to_string(summ.s.size()) +
                                                         " of " + std::to_string(rate.size() * sizeof(real)) + " bytes)");
  usb.write(summ.s.c_str());
  writeRawBlock(usb, cap, s, 1, (int16_t)(-0.5 * 256));
  VecSink rec;
  RecordInfo ri;
  ri.swing_id = 1;
  ri.odr_hz = s.odr_hz;
  ri.uptime_ms = MS0 + 9000;
  ri.boot_id = 3;
  ri.temp_raw = (int16_t)(-0.5 * 256);
  ri.flags = (uint16_t)((R.ball ? 1 : 0) | (cap.preShort() ? 2 : 0) | (R.tempo.status == TEMPO_OK ? 4 : 0));
  uint32_t nb = streamRecord(vecSink, &rec, ri, summ.s.data(), (uint32_t)summ.s.size(), capRow, &cap, cap.size());
  check(nb == recordSize(cap.size(), (uint32_t)summ.s.size()) && nb == rec.b.size(), "record streamed from the ring (" +
                                                                                       std::to_string(nb / 1024) + " KB)");
  usb.write("# stored as swing id 1\n");
  L.done();
  const std::string tail = "# stored as swing id 1\n# Press the button to arm again.\n";
  check(L.state() == LOOP_IDLE && usb.s.size() > tail.size() && usb.s.compare(usb.s.size() - tail.size(), tail.size(), tail) == 0,
        "after the report and the store: '# Press the button to arm again.', idle");
  FILE *f = fopen((std::string(prefix) + "_serial.txt").c_str(), "w");
  fputs(usb.s.c_str(), f);
  fclose(f);
  f = fopen((std::string(prefix) + ".rec").c_str(), "wb");
  fwrite(rec.b.data(), 1, rec.b.size(), f);
  fclose(f);
  // capture's first row on the parser clock (starts at the first FIFO row = sim row 0)
  printf("E2E {\"capture_rows\":%u,\"first_row_us\":%u,\"ring_kb\":%.1f,\"rate_kb\":%.1f,\"clock_ppm\":%.1f,"
         "\"clock_ok\":%s,\"tick_us\":%.4f,\"real_tick_us\":%.4f,\"expect_ppm\":%.1f,\"ball\":%s,\"pre_short\":%s}\n",
         cap.size(), cap.row(0).t_us, ring_rows * sizeof(PackedRow) / 1024.0, rate.size() * sizeof(real) / 1024.0,
         (double)info.clock_check_ppm, clk.ok() ? "true" : "false", (double)info.ts_us_per_tick, real_tick / 1e6,
         (lsm::tickPsFromFreqFine(FF) / (double)real_tick - 1) * 1e6, R.ball ? "true" : "false",
         cap.preShort() ? "true" : "false");
}

int main(int argc, char **argv) {
  loopTests();
  sleepTests();
  resetTests();
  std::string outdir = argc >= 3 ? std::string(argv[2]).substr(0, std::string(argv[2]).rfind('/')) : "";
  dryRunTest(argc >= 3 ? outdir.c_str() : nullptr);
  if (argc >= 3) {
    double xoff[3] = {0, 0, 0};
    uint32_t real_tick = (uint32_t)std::lround(1e12 / (46080.0 * 1.0073));   // default: the bench sensor, 0.73 % fast
    for (int i = 3; i + 1 < argc; i++) {
      if (!strcmp(argv[i], "--xl-offset")) sscanf(argv[i + 1], "%lf,%lf,%lf", xoff, xoff + 1, xoff + 2);
      if (!strcmp(argv[i], "--real-tick-ps")) real_tick = (uint32_t)strtoul(argv[i + 1], nullptr, 10);
    }
    pipeline(argv[1], argv[2], xoff, real_tick);
  }
  printf("RESULT: %s\n", fails ? "FAIL" : "PASS");
  return fails ? 1 : 0;
}
