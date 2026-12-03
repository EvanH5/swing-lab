#include "power.h"

namespace sc {

// Generic 1-cell LiPo, resting voltage at light load (estimate until the G1 discharge log).
static const uint16_t CURVE[][2] = {
    {3400, 0},  {3610, 5},  {3690, 10}, {3710, 15}, {3730, 20}, {3750, 25}, {3770, 30},
    {3790, 35}, {3800, 40}, {3820, 45}, {3840, 50}, {3850, 55}, {3870, 60}, {3910, 65},
    {3950, 70}, {3980, 75}, {4020, 80}, {4080, 85}, {4110, 90}, {4150, 95}, {4200, 100}};
static const int NCURVE = sizeof(CURVE) / sizeof(CURVE[0]);

uint8_t batteryPctFromMv(uint16_t mv) {
  if (mv <= CURVE[0][0]) return 0;
  if (mv >= CURVE[NCURVE - 1][0]) return 100;
  for (int i = 1; i < NCURVE; i++) {
    if (mv <= CURVE[i][0]) {
      float f = (float)(mv - CURVE[i - 1][0]) / (float)(CURVE[i][0] - CURVE[i - 1][0]);
      return (uint8_t)(CURVE[i - 1][1] + f * (CURVE[i][1] - CURVE[i - 1][1]) + 0.5f);
    }
  }
  return 100;
}

void BatteryMonitor::update(uint16_t mv, bool charging) {
  for (int i = 4; i > 0; i--) last_[i] = last_[i - 1];
  last_[0] = mv;
  if (n_ < 5) n_++;
  // median of what we have
  uint16_t s[5];
  for (int i = 0; i < n_; i++) s[i] = last_[i];
  for (int i = 1; i < n_; i++)
    for (int j = i; j > 0 && s[j - 1] > s[j]; j--) { uint16_t t = s[j]; s[j] = s[j - 1]; s[j - 1] = t; }
  float med = s[n_ / 2];
  if (charging != charging_) avg_ = med;   // the voltage jumps when the charger comes or goes
  avg_ = n_ == 1 ? med : avg_ + 0.2f * (med - avg_);
  charging_ = charging;
  mv_ = (uint16_t)(avg_ + 0.5f);
  if (charging) {
    low_ = false;
    return;
  }
  if (n_ < 3) return;      // not enough readings yet: % stays unknown
  pct_ = batteryPctFromMv(mv_);
  if (!low_ && pct_ < BATT_LOW_ON_PCT) low_ = true;
  else if (low_ && pct_ > BATT_LOW_OFF_PCT) low_ = false;
}

// blinks: n flashes of on_ms, gap_ms apart, repeated every period_ms
static uint8_t blink(uint8_t rgb, uint32_t t, uint32_t period, uint8_t n, uint32_t on, uint32_t gap) {
  uint32_t ph = t % period;
  for (uint8_t i = 0; i < n; i++) {
    uint32_t s = i * (on + gap);
    if (ph >= s && ph < s + on) return rgb;
  }
  return 0;
}

uint8_t ledOutput(LedCode c, bool low, uint32_t t) {
  uint8_t out = 0;
  switch (c) {
    case LED_OFF: case LED_SWINGING: case LED_CODES: return 0;
    case LED_BOOT: return LED_R | LED_G | LED_B;
    case LED_ADVERTISING: out = blink(LED_B, t, 3000, 1, 40, 0); break;
    case LED_CONNECTED: out = blink(LED_G, t, 3000, 1, 40, 0); break;
    case LED_ARMED: return LED_G;
    case LED_SAVING: return LED_R | LED_G;
    case LED_SENDING: return blink(LED_B, t, 200, 1, 100, 0);
    case LED_CHARGING: return LED_R;
    case LED_CHARGED: return LED_G;
    case LED_ERROR: return blink(LED_R, t, 250, 1, 125, 0);
    case LED_HOLD_STILL: return blink(LED_G, t, 200, 1, 100, 0);
    case LED_SLEEP: return blink(LED_B, t, 500, 1, 250, 0);
    case LED_BATTERY_EMPTY: return blink(LED_R, t, 500, 1, 250, 0);
  }
  // low battery: a red double blink half a period after the normal blink
  if (low && !out) {
    out = blink(LED_R, t + 1500, 3000, 2, 40, 120);
  }
  return out;
}

const char *ledName(LedCode c) {
  static const char *n[] = {"off", "boot", "advertising", "connected", "armed", "swinging",
                            "saving", "sending", "charging", "charged", "error", "hold still", "going to sleep",
                            "battery empty"};
  return c < LED_CODES ? n[c] : "?";
}

}  // namespace sc
