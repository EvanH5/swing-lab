#include "swingloop.h"
#include <stdio.h>

namespace sc {

void SwingLoop::begin(PackedRow *ring, uint32_t ring_rows, const LoopConfig &cfg, Out *out) {
  ring_ = ring;
  ring_rows_ = ring_rows;
  cfg_ = cfg;
  out_ = out;
  st_ = LOOP_IDLE;
  pending_ = EV_NONE;
  why_ = STOP_NONE;
}

void SwingLoop::start(uint32_t now) {
  say("# Hold still...\n");
  st_ = LOOP_SETTLE;
  t_state_ = t_last_row_ = now;
  still_started_ = false;
  rows_ = resets_ = drop_rows_ = 0;
  cut_short_ = false;
  why_ = STOP_NONE;
  pending_ = EV_START_SENSOR;
}

void SwingLoop::stop(StopReason why, const char *line) {
  say(line);
  st_ = LOOP_IDLE;
  why_ = why;
  // a start the board hasn't acted on yet is simply dropped (the sensor never started)
  pending_ = pending_ == EV_START_SENSOR ? EV_NONE : EV_STOP_SENSOR;
}

bool SwingLoop::press(uint32_t now) {
  if (st_ == LOOP_IDLE) { start(now); return true; }
  if (sensorOn()) { stop(STOP_CANCELLED, "# Cancelled.\n"); return true; }
  return false;   // busy with a swing
}

bool SwingLoop::arm(uint32_t now) {
  if (st_ != LOOP_IDLE) return false;
  start(now);
  return true;
}

bool SwingLoop::cancel(uint32_t) {
  if (!sensorOn()) return false;
  stop(STOP_CANCELLED, "# Cancelled.\n");
  return true;
}

void SwingLoop::stillDone(uint32_t now) {
  // v1 doCalibration(): too few samples = read errors; any axis wobbling more than
  // still_dps = not still; else the mean is the arming bias
  uint32_t expect = (uint32_t)((real)cfg_.still_ms * cfg_.cap.odr_hz / 1000);
  if (cal_.count() < expect * 9 / 10) {
    stop(STOP_NO_DATA, "# Calibration failed: sensor read errors (check wiring)\n");
    return;
  }
  real lsb_per_dps = 1 / cfg_.cap.gyro_dps_per_lsb;
  if (!cal_.still(lsb_per_dps, cfg_.still_dps)) {
    int axis = 0;
    int32_t w = cal_.wobble(&axis);
    uint32_t tenths = (uint32_t)((real)w / lsb_per_dps * 10 + (real)0.5);
    char line[100];
    snprintf(line, sizeof line, "# Not still enough (axis %d, wobble %lu.%lu dps). Press the button to retry.\n", axis,
             (unsigned long)(tenths / 10), (unsigned long)(tenths % 10));
    stop(STOP_NOT_STILL, line);
    return;
  }
  cal_.gyroMean(bias_);
  cap_.begin(ring_, ring_rows_, cfg_.cap, bias_);
  st_ = LOOP_ARMED;
  t_state_ = now;
  say("# ARMED - swing when ready.\n");
}

void SwingLoop::sensorRestarted(uint32_t now) {
  if (!sensorOn()) return;
  resets_++;
  t_last_row_ = now;
  drop_rows_ = (uint32_t)(cfg_.restart_drop_ms * cfg_.cap.odr_hz / 1000 + 0.5f);
  if (st_ == LOOP_STILL) still_started_ = false;   // a fresh 0.5 s still window
}

void SwingLoop::row(const V2Row &r, uint32_t now) {
  if (!sensorOn()) return;
  t_last_row_ = now;
  if (drop_rows_) { drop_rows_--; return; }   // just after a restart: not real data yet
  rows_++;
  if (st_ == LOOP_STILL) {
    if (!still_started_) { cal_.begin(); still_t0_us_ = r.t_us; still_started_ = true; }
    int32_t g[3] = {r.g[0], r.g[1], r.g[2]}, a[3] = {r.a[0], r.a[1], r.a[2]};
    cal_.add(g, a);
    if (r.t_us - still_t0_us_ >= cfg_.still_ms * 1000UL) stillDone(now);
    return;
  }
  if (st_ == LOOP_ARMED && cap_.push(r) == CAP_DONE) {
    st_ = LOOP_BUSY;
    pending_ = EV_SWING;
  }
}

LoopEvent SwingLoop::poll(uint32_t now) {
  if (st_ == LOOP_SETTLE && now - t_state_ >= cfg_.settle_ms) {
    st_ = LOOP_STILL;                  // rows from here on go into the still check
    t_state_ = now;
  }
  if (sensorOn() && pending_ != EV_START_SENSOR && now - t_last_row_ > cfg_.no_data_ms) {
    if (st_ == LOOP_ARMED && cap_.state() == CAP_SWINGING) {   // keep what was captured
      say("# Sensor stopped mid-swing - keeping the swing up to that moment.\n");
      cap_.forceFinish();
      cut_short_ = true;
      st_ = LOOP_BUSY;
      pending_ = EV_SWING;
    } else if (st_ == LOOP_ARMED)
      stop(STOP_NO_DATA, "# Timed out - no data from the sensor (check wiring). Press the button to arm again.\n");
    else
      stop(STOP_NO_DATA, "# Calibration failed: sensor read errors (check wiring)\n");
  } else if (st_ == LOOP_ARMED && cap_.state() == CAP_ARMED && now - t_state_ >= cfg_.armed_timeout_ms) {
    stop(STOP_TIMEOUT, "# Timed out - no swing detected. Press the button to arm again.\n");
  }
  LoopEvent e = pending_;
  pending_ = EV_NONE;
  if (e == EV_START_SENSOR) t_last_row_ = now;   // the silence timer starts once the sensor does
  return e;
}

void SwingLoop::done() {
  if (st_ != LOOP_BUSY) return;
  say("# Press the button to arm again.\n");
  st_ = LOOP_IDLE;
}

LedCode SwingLoop::led() const {
  switch (st_) {
    case LOOP_SETTLE: case LOOP_STILL: return LED_HOLD_STILL;
    case LOOP_ARMED: return cap_.state() == CAP_SWINGING ? LED_SWINGING : LED_ARMED;
    case LOOP_BUSY: return LED_SAVING;
    default: return LED_OFF;
  }
}

}  // namespace sc
