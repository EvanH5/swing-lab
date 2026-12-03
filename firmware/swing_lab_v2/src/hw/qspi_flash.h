// The XIAO nRF52840's on-board 2 MB QSPI flash (Puya P25Q16H) as an sc::Flash for the
// swing store. Adafruit_SPIFlash ships with the Seeed core but doesn't list the P25Q16H,
// so its description is given here (values as Seeed's examples use them).
// VERIFY at G1: getJEDECID() must read 0x856015 (manufacturer 0x85, type 0x60, 2 MB).
#pragma once
#include <Arduino.h>
#include <Adafruit_SPIFlash.h>
#include "../swingcore/store.h"

static const SPIFlash_Device_t P25Q16H_DEVICE = {
    /*total_size*/ (1UL << 21),
    /*start_up_time_us*/ 10000,
    /*manufacturer_id*/ 0x85,
    /*memory_type*/ 0x60,
    /*capacity*/ 0x15,
    /*max_clock_speed_mhz*/ 55,
    /*quad_enable_bit_mask*/ 0x02,
    /*has_sector_protection*/ false,
    /*supports_fast_read*/ true,
    /*supports_qspi*/ true,
    /*supports_qspi_writes*/ true,
    /*write_status_register_split*/ false,
    /*single_status_byte*/ false,
    /*is_fram*/ false,
};

class QspiFlash : public sc::Flash {
 public:
  QspiFlash() : flash_(&transport_) {}
  // A flash in deep power-down (put there before the board slept) ignores every command but
  // "release" (0xAB), so that goes first; on an awake flash it's harmless.
  bool begin() {
    if (!began_) {
      transport_.begin();
      transport_.runCommand(0xAB);
      delayMicroseconds(50);
      transport_.end();
    }
    began_ = true;
    return ok_ = flash_.begin(&P25Q16H_DEVICE, 1);
  }
  bool ok() const { return ok_; }
  uint32_t jedec() { return flash_.getJEDECID(); }

  uint32_t size() override { return ok_ ? flash_.size() : 0; }
  bool read(uint32_t a, uint8_t *p, uint32_t n) override { return flash_.readBuffer(a, p, n) == n; }
  bool program(uint32_t a, const uint8_t *p, uint32_t n) override { return flash_.writeBuffer(a, p, n) == n; }
  bool eraseSector(uint32_t a) override { return flash_.eraseSector(a / sc::SECTOR); }

  // Deep power-down before the board sleeps (~1 uA instead of ~15 uA standby, datasheet: VERIFY).
  void sleep() { if (began_) transport_.runCommand(0xB9); }
  void wake() {
    transport_.runCommand(0xAB);
    delayMicroseconds(50);
  }

 private:
  Adafruit_FlashTransport_QSPI transport_;   // pins from the XIAO variant (PIN_QSPI_*)
  Adafruit_SPIFlash flash_;
  bool ok_ = false, began_ = false;
};
