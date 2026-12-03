// XIAO nRF52840 pin assignment for prototype v2.0 (project notes: Wiring and sensor settings,
// "v2.0: LSM6DSV320X on the XIAO nRF52840 (SPI)"). SPI itself: D8 SCK, D9 MISO, D10 MOSI.
#pragma once
#include <Arduino.h>

const uint8_t PIN_BUTTON  = D0;   // to GND, internal pull-up; also wakes from sleep
const uint8_t PIN_IMU_CS  = D1;
const uint8_t PIN_IMU_INT1 = D2;  // FIFO watermark
const uint8_t PIN_IMU_INT2 = D3;  // high-g shock / wake-up

// External 3 mm RGB LED, poking through a hole in the head so the golfer sees it at
// address (the XIAO's own LED is hidden inside the head). Each colour through its own
// resistor (start: red 220 Ohm, green and blue 47 Ohm, ~4-6 mA each; tune on the bench).
// The bought LED is common cathode (found at bring-up, 2026-11-25): cathode to GND, the pins
// source (HIGH = on). Set EXT_LED_COMMON_ANODE = true for a common-anode LED (anode to 3V3,
// the pins sink, LOW = on). EXT_LED_FITTED = false falls back to the XIAO's own LED.
const bool    EXT_LED_FITTED = true;
const bool    EXT_LED_COMMON_ANODE = false;
const uint8_t PIN_LED_EXT_R = D4;
const uint8_t PIN_LED_EXT_G = D5;
const uint8_t PIN_LED_EXT_B = D6;
// Battery: read P0.31 (PIN_VBAT) only with P0.14 (VBAT_ENABLE) LOW; never drive P0.14 HIGH.
// Charge status P0.17 (LOW = charging); charge current P0.13 (input = 50 mA, LOW = 100 mA).
