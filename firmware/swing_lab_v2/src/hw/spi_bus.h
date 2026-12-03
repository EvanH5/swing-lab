// SPI register bus for the LSM6DSV320X on the XIAO nRF52840 (Arduino).
// Mode 3, 8 MHz (the sensor's limit is expected to be 10 MHz: VERIFY), CS on D1.
// Read = register | 0x80; the sensor auto-increments within a burst (IF_INC).
#pragma once
#include <Arduino.h>
#include <SPI.h>
#include "../sensor/lsm6dsv320x.h"
#include "board.h"

class SpiBus : public lsm::Bus {
 public:
  void begin() {
    pinMode(PIN_IMU_CS, OUTPUT);
    digitalWrite(PIN_IMU_CS, HIGH);
    SPI.begin();
  }
  bool read(uint8_t reg, uint8_t *buf, uint16_t n) override {
    SPI.beginTransaction(settings_);
    digitalWrite(PIN_IMU_CS, LOW);
    SPI.transfer((uint8_t)(reg | 0x80));
    for (uint16_t i = 0; i < n; i++) buf[i] = SPI.transfer(0x00);
    digitalWrite(PIN_IMU_CS, HIGH);
    SPI.endTransaction();
    return true;   // SPI has no acknowledge; a dead bus shows up as WHO_AM_I 0x00/0xFF
  }
  bool write(uint8_t reg, uint8_t val) override {
    SPI.beginTransaction(settings_);
    digitalWrite(PIN_IMU_CS, LOW);
    SPI.transfer((uint8_t)(reg & 0x7F));
    SPI.transfer(val);
    digitalWrite(PIN_IMU_CS, HIGH);
    SPI.endTransaction();
    return true;
  }
  void delayMs(uint32_t ms) override { delay(ms); }

 private:
  SPISettings settings_ = SPISettings(8000000, MSBFIRST, SPI_MODE3);
};
