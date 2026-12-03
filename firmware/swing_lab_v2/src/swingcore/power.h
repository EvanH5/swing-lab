// Battery level and LED codes (D17). Hardware-independent: the board reads the pins
// (src/hw/power_hw.h) and passes the numbers in.
//
// Battery: the XIAO measures the LiPo through a 1 MOhm / 510 kOhm divider on P0.31,
// which is only connected while P0.14 is LOW (Seeed wiki). 12-bit ADC with the nRF52's
// internal 0.6 V reference and gain 1/6 = 3.6 V full scale (the Adafruit core's
// default). Both the divider ratio and the % curve are estimates until the G1 check:
// battery voltage against a multimeter, then a full discharge logged at 1 reading a
// minute replaces the curve below (a generic 1-cell LiPo at light load).
#pragma once
#include <stdint.h>

namespace sc {

const float VBAT_DIVIDER = 1510.0f / 510.0f;   // VERIFY at G1 (multimeter)
const float ADC_FULL_MV = 3600.0f;
const uint16_t BATT_LOW_ON_PCT = 15, BATT_LOW_OFF_PCT = 20;   // hysteresis
const uint16_t BATT_CRITICAL_MV = 3450;        // stop recording, sleep (estimate)

inline uint16_t batteryMvFromAdc(uint16_t raw12) {
  return (uint16_t)(raw12 * (ADC_FULL_MV / 4095.0f) * VBAT_DIVIDER + 0.5f);
}

// Resting-voltage % for a 1-cell LiPo (estimate, see above).
uint8_t batteryPctFromMv(uint16_t mv);

// Smooths readings (median of the last 5, then a slow average) and keeps the
// low-battery flag with hysteresis. While charging the voltage reads high, so % is held
// at the last value seen off the charger (or 255 = unknown).
class BatteryMonitor {
 public:
  void update(uint16_t mv, bool charging);
  uint16_t mv() const { return mv_; }
  uint8_t pct() const { return pct_; }          // 255 = unknown
  bool low() const { return low_; }
  bool critical() const { return n_ >= 5 && !charging_ && mv_ < BATT_CRITICAL_MV; }
  bool charging() const { return charging_; }

 private:
  uint16_t last_[5] = {0};
  uint8_t n_ = 0;
  float avg_ = 0;
  uint16_t mv_ = 0;
  uint8_t pct_ = 255;
  bool low_ = false, charging_ = false;
};

// LED codes, shown on an external RGB LED that pokes through a hole in the head (the
// XIAO's own LED is hidden inside it; src/hw/board.h). Bits: 1 red, 2 green, 4 blue.
enum LedCode : uint8_t {
  LED_OFF = 0,
  LED_BOOT,          // white, solid (setup)
  LED_ADVERTISING,   // blue blink every 3 s: on, waiting for the Mac
  LED_CONNECTED,     // green blink every 3 s: Mac connected, idle
  LED_ARMED,         // green, solid: swing away (solid, not blinking, so it doesn't distract
                     // at address; user 2026-11-26). Same as "charged", which only shows on USB
                     // when the swing loop is idle. No low-battery blink on it.
  LED_SWINGING,      // off (nobody can see it mid-swing; saves power)
  LED_SAVING,        // yellow, solid: writing the swing to flash
  LED_SENDING,       // blue, 5 Hz: sending to the Mac
  LED_CHARGING,      // red, solid (on USB)
  LED_CHARGED,       // green, solid (on USB, full)
  LED_ERROR,         // red, 4 Hz: sensor or flash error
  LED_HOLD_STILL,    // green, 5 Hz flicker: button pressed, hold still (2 s), then armed
  LED_SLEEP,         // blue, 3 slow blinks (1.5 s): going to sleep, the button wakes it
  LED_BATTERY_EMPTY, // red, 3 slow blinks (1.5 s): battery empty, going to sleep
  LED_CODES
};
const uint8_t LED_R = 1, LED_G = 2, LED_B = 4;

// What the LED shows at time t_ms. low_battery adds a red blink to the idle codes.
uint8_t ledOutput(LedCode code, bool low_battery, uint32_t t_ms);
const char *ledName(LedCode code);

}  // namespace sc
