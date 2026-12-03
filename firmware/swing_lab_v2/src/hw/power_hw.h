// Battery, charger and RGB LED pins on the XIAO nRF52840 (D17). The numbers go to
// swingcore/power.h (BatteryMonitor, ledOutput), which the host tests cover.
//
// SAFETY: P0.14 (VBAT_ENABLE) must stay LOW. The Seeed core's initVariant() drives it HIGH
// at every boot; the battery-pin notes say never to drive it HIGH (P0.31 would see more
// than it's rated for), so powerPinsInit() is the first thing setup() does. LOW keeps the
// 1 MOhm / 510 kOhm divider connected (~2.8 uA from the battery, always).
#pragma once
#include <Arduino.h>
#include "../swingcore/power.h"
#include "board.h"

const uint8_t PIN_CHG_STATUS = 23;   // P0.17, BQ25101 ~CHG (open drain, LOW = charging)

inline void powerPinsInit() {
  pinMode(VBAT_ENABLE, OUTPUT);
  digitalWrite(VBAT_ENABLE, LOW);
  pinMode(PIN_CHG_STATUS, INPUT_PULLUP);
  // PIN_CHARGING_CURRENT (P0.13) stays an input: 50 mA = 0.33 C for the 150 mAh cell.
  // (LOW would mean 100 mA = 0.67 C: fine for most LiPos, but not needed.)
  pinMode(LED_RED, OUTPUT);
  pinMode(LED_GREEN, OUTPUT);
  pinMode(LED_BLUE, OUTPUT);
  if (EXT_LED_FITTED) {
    // high drive on the side that carries the LED current (nRF52840: ~10 mA instead of ~2 mA)
    uint8_t mode = EXT_LED_COMMON_ANODE ? OUTPUT_H0S1 : OUTPUT_S0H1;
    pinMode(PIN_LED_EXT_R, mode);
    pinMode(PIN_LED_EXT_G, mode);
    pinMode(PIN_LED_EXT_B, mode);
  }
  analogReference(AR_DEFAULT);   // 0.6 V reference, gain 1/6: 3.6 V full scale
  analogReadResolution(12);
}

// One battery reading in mV. The divider is high-impedance (1 MOhm), so the ADC samples
// for 40 us instead of the default 3 us (which reads low); the default is restored after.
inline uint16_t readBatteryMv() {
  analogSampleTime(40);
  uint32_t sum = 0;
  for (int i = 0; i < 4; i++) sum += analogRead(PIN_VBAT);
  analogSampleTime(3);
  return sc::batteryMvFromAdc((uint16_t)(sum / 4));
}

inline bool chargingNow() { return digitalRead(PIN_CHG_STATUS) == LOW; }

// USB power (VBUS) present: on the bench, the charger or a Mac. Through the SoftDevice once
// Bluetooth runs (it owns the POWER registers then).
inline bool usbPowered() {
  uint8_t sd = 0;
  sd_softdevice_is_enabled(&sd);
  uint32_t st = 0;
  if (sd) sd_power_usbregstatus_get(&st);
  else st = NRF_POWER->USBREGSTATUS;
  return (st & POWER_USBREGSTATUS_VBUSDETECT_Msk) != 0;
}

// Shows an LED code colour (bits: 1 red, 2 green, 4 blue). With the external LED fitted the
// XIAO's own LED stays off (it's hidden in the head; saves its current). The XIAO's LED is
// active LOW (the core turns it off by writing HIGH).
inline void ledWrite(uint8_t rgb) {
  uint8_t own = EXT_LED_FITTED ? 0 : rgb;
  digitalWrite(LED_RED, (own & sc::LED_R) ? LOW : HIGH);
  digitalWrite(LED_GREEN, (own & sc::LED_G) ? LOW : HIGH);
  digitalWrite(LED_BLUE, (own & sc::LED_B) ? LOW : HIGH);
  if (EXT_LED_FITTED) {
    const uint8_t on = EXT_LED_COMMON_ANODE ? LOW : HIGH, off = EXT_LED_COMMON_ANODE ? HIGH : LOW;
    digitalWrite(PIN_LED_EXT_R, (rgb & sc::LED_R) ? on : off);
    digitalWrite(PIN_LED_EXT_G, (rgb & sc::LED_G) ? on : off);
    digitalWrite(PIN_LED_EXT_B, (rgb & sc::LED_B) ? on : off);
  }
}
