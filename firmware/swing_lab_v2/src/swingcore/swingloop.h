// Swing loop (G1): button / Bluetooth / USB -> "hold still" (1.5 s settle + 0.5 s still
// check) -> armed -> swing captured in the RAM ring -> the board analyses, reports and
// stores it -> idle. Hardware-free: the board feeds it sensor rows and the time and does
// what poll() returns. It prints swing_lab v1's arming lines word for word: the Swing Lab's
// live video clips start and stop on them (web/server.py ARMING_LINES, web/static/camera.js):
//   # Hold still...
//   # ARMED - swing when ready.
//   # Cancelled.
//   # Timed out - no swing detected. Press the button to arm again.
//   # Not still enough (axis N, wobble X.X dps). Press the button to retry.
//   # Calibration failed: sensor read errors (check wiring)
//   # Press the button to arm again.            (after a swing's report)
// and, when the sensor stops mid-swing and can't be restarted (sensor reset recovery, 2026-11-26):
//   # Sensor stopped mid-swing - keeping the swing up to that moment.
// (not an arm_abort line: the swing is reported and stored).
#pragma once
#include "capture.h"
#include "power.h"
#include "report.h"
#include "still.h"

namespace sc {

struct LoopConfig {
  uint32_t settle_ms = 1500;          // v1 SETTLE_MS: the hands settle after the press
  uint32_t still_ms = 500;            // v1: 0.5 s still check -> gyro bias
  uint32_t armed_timeout_ms = 60000;  // v1 ARM_TIMEOUT_MS: disarm when no swing comes
  uint32_t no_data_ms = 1000;         // no sensor rows for this long = the sensor failed
  uint32_t restart_drop_ms = 25;      // rows dropped after a sensor restart: the gyro starts up ringing
                                      // (bench test 9, 2026-11-27: 0, then +-2500 dps for ~15 ms)
  real still_dps = STILL_DPS;         // largest wobble per axis in the still check (v1: 10)
  CaptureConfig cap;                  // rate, gyro scale, trigger, 1 s before / 300 ms after
};

enum LoopState : uint8_t { LOOP_IDLE = 0, LOOP_SETTLE, LOOP_STILL, LOOP_ARMED, LOOP_BUSY };
enum LoopEvent : uint8_t {
  EV_NONE = 0,
  EV_START_SENSOR,   // start the sensor (reset + FIFO streaming); rows to row() from now on
  EV_STOP_SENSOR,    // the arming ended without a swing (stopReason()): turn the sensor off
  EV_SWING,          // a swing is captured: sensor off; analyse capture(), report, store, done()
};
enum StopReason : uint8_t { STOP_NONE = 0, STOP_CANCELLED, STOP_TIMEOUT, STOP_NOT_STILL, STOP_NO_DATA };

class SwingLoop {
 public:
  // ring: ring_rows PackedRows owned by the board (3.5 s = 131 KB at 1.92 kHz).
  void begin(PackedRow *ring, uint32_t ring_rows, const LoopConfig &cfg, Out *out);
  void setConfig(const LoopConfig &cfg) { cfg_ = cfg; }   // used from the next arming on
  const LoopConfig &config() const { return cfg_; }
  LoopState state() const { return st_; }
  bool sensorOn() const { return st_ == LOOP_SETTLE || st_ == LOOP_STILL || st_ == LOOP_ARMED; }
  bool swinging() const { return st_ == LOOP_ARMED && cap_.state() == CAP_SWINGING; }

  // Requests. false = not possible now (nothing printed).
  bool press(uint32_t now_ms);    // button or USB 'a': arm when idle, cancel while arming/armed
  bool arm(uint32_t now_ms);      // Bluetooth ARM: only when idle
  bool cancel(uint32_t now_ms);   // Bluetooth CANCEL: only while arming or armed

  // The board restarted the sensor after it reset (a power dip on a jolt): a still check in
  // progress starts again (the gap would fail it); arming and a capture carry on. The first
  // restart_drop_ms of rows after it are dropped (a stale repeat of the last row, then the gyro's
  // start-up ringing), so the swing just has a longer gap.
  void sensorRestarted(uint32_t now_ms);
  uint32_t resets() const { return resets_; }       // restarts since this arming began
  bool cutShort() const { return cut_short_; }      // the capture ended early: the sensor stopped mid-swing

  // One sensor row (FIFO parser output), while sensorOn().
  void row(const V2Row &r, uint32_t now_ms);
  // Timers (settle, timeout, sensor silence). Call every loop; do what it returns.
  LoopEvent poll(uint32_t now_ms);
  StopReason stopReason() const { return why_; }

  // After EV_SWING: the trimmed capture (the analysis reads it in place).
  SwingCapture &capture() { return cap_; }
  // Arming bias from the still check, counts (the capture's detector uses it).
  const real *armingBias() const { return bias_; }
  // The board has reported and stored the swing: prints "# Press the button to arm again."
  void done();

  LedCode led() const;            // LED_OFF while idle (the board shows its idle code)
  uint32_t rowsSeen() const { return rows_; }   // rows fed since the arming started

 private:
  void start(uint32_t now);
  void stop(StopReason why, const char *line);
  void say(const char *s) { if (out_) out_->write(s); }
  void stillDone(uint32_t now);

  LoopConfig cfg_;
  Out *out_ = nullptr;
  PackedRow *ring_ = nullptr;
  uint32_t ring_rows_ = 0;
  SwingCapture cap_;
  ArmingCal cal_;
  LoopState st_ = LOOP_IDLE;
  LoopEvent pending_ = EV_NONE;
  StopReason why_ = STOP_NONE;
  uint32_t t_state_ = 0;          // millis when the state began
  uint32_t t_last_row_ = 0;       // millis of the last row
  uint32_t still_t0_us_ = 0;      // sensor time of the first still row
  bool still_started_ = false;
  uint32_t rows_ = 0, resets_ = 0;
  uint32_t drop_rows_ = 0;        // rows still to drop after a restart
  bool cut_short_ = false;
  real bias_[3] = {0, 0, 0};
};

// Button with a debounce: press() is true once per press, after the pin has read
// "pressed" steadily for debounce_ms (the button pulls the pin LOW).
class Button {
 public:
  explicit Button(uint32_t debounce_ms = 30) : db_(debounce_ms) {}
  // Takes the pin's state at boot as settled: the press that woke the board from sleep
  // (still held) doesn't count as a press; its release doesn't either.
  void begin(bool pressed_now, uint32_t now_ms) { raw_ = stable_ = pressed_now; t_ = now_ms; }
  bool update(bool pressed_now, uint32_t now_ms) {
    if (pressed_now != raw_) { raw_ = pressed_now; t_ = now_ms; }
    if (raw_ != stable_ && now_ms - t_ >= db_) {
      stable_ = raw_;
      if (stable_) return true;
    }
    return false;
  }
  bool down() const { return stable_; }

 private:
  uint32_t db_, t_ = 0;
  bool raw_ = false, stable_ = false;
};

}  // namespace sc
