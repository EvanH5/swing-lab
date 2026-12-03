// Bluetooth protocol (D15), protocol version 1, without any Bluetooth code: the board
// (src/hw/ble_link.h, Bluefruit) and the host tests (test/board_sim.cpp) both drive it.
//
// GATT service "swing_lab_v2" (UUIDs in src/hw/ble_link.h and logger/ble_logger.py):
//   Info    read            text: fw=..;proto=1;sensor=LSM6DSV320X;...
//   Status  read + notify   20 bytes (below), sent again whenever it changes
//   Control write + notify  requests from the Mac; responses and events from the board
//   Data    notify          swing record chunks (swingcore/record.h)
//
// Requests (Control write, little-endian):
//   01 LIST                      -> 81 part parts count {u32 id, u32 bytes, u8 flags(bit0 acked)}*count
//   02 GET u32 id, u16 payload, u16 from_seq -> Data chunks from_seq..total-1, then
//                                   82 u32 id u16 total u16 sent
//   03 RESEND u32 id, u16 payload, u8 n, u16 seq*n -> those chunks, then 83 (as 82)
//      payload = record bytes per chunk, the same for every request about one swing
//      (the Mac's ATT MTU - 3 - 10, at most 234; at least 54)
//   04 ACK u32 id                -> 84 u32 id u8 status (the board may reuse the space now)
//   05 TIME u32 unix_s           -> 85 00 (records get unix times from here on)
//   06 SET_SETTINGS settings     -> 86 u8 status (SettingsError), then the stored settings
//   07 GET_SETTINGS              -> 87 settings
//   08 ARM, 09 CANCEL            -> 88 / 89 u8 status (0 ok, 1 not possible now)
//   0A ERASE_ALL u32 "ERAS"      -> 8A u8 status
//   0B STATUS                    -> a Status notification
//   0C SLEEP                     -> 8C u8 status (0 = going to sleep once any swing is saved,
//                                   1 = not now: on USB power). A Mac or phone program sends it
//                                   when it closes (user, 2026-11-26: the board sleeps when the
//                                   program is shut off). The button wakes the board.
// Errors: FF u8 opcode u8 code (1 unknown request, 2 bad length, 3 unknown swing, 4 flash error,
//   5 chunk payload doesn't fit the connection's MTU)
// Events: A0 u32 id u32 bytes   a new swing was stored (the Mac then GETs it)
//
// LIST parts hold as many entries as the MTU allows (20 at most). The Mac must have
// negotiated an ATT MTU of at least 67 (settings responses are 50 bytes; macOS does).
// Status (28 bytes): u8 version(1), u8 state, u8 battery % (255 = unknown), u8 flags
//   (bit0 charging, bit1 low battery, bit2 clock synced, bit3 sensor error, bit4 flash
//   error, bit5 next swing overwrites an unsent one), u16 battery mV, u16 stored swings,
//   u16 unsent swings, u32 newest id, u32 dropped (unsent swings ever overwritten),
//   i16 temperature 0.1 C (0x7FFF = unknown), u32 uptime ms, u32 boot count.
#pragma once
#include <stdint.h>
#include "settings.h"
#include "store.h"

namespace sc {

const uint8_t LINK_PROTO = 1;
const uint16_t LINK_MAX_NOTIFY = 244;   // ATT MTU 247 - 3
const uint16_t CHUNK_PAYLOAD_DEFAULT = 234;
const uint16_t CHUNK_PAYLOAD_MIN = 54;
const uint16_t STATUS_BYTES = 28;

enum LinkChannel : uint8_t { CH_STATUS = 1, CH_CONTROL = 2, CH_DATA = 3 };
enum DeviceState : uint8_t { DEV_IDLE = 0, DEV_ARMED, DEV_SWINGING, DEV_SAVING, DEV_ERROR };
enum StatusFlag : uint8_t {
  ST_CHARGING = 1, ST_LOW_BATTERY = 2, ST_CLOCK = 4, ST_SENSOR_ERR = 8, ST_FLASH_ERR = 16, ST_STORE_FULL = 32
};

// What the board provides.
class LinkHost {
 public:
  virtual ~LinkHost() {}
  // Send one notification. false = the Bluetooth queue is full: Link tries again on the next pump().
  virtual bool notify(LinkChannel ch, const uint8_t *p, uint16_t n) = 0;
  virtual uint32_t millis() = 0;
  virtual uint16_t maxNotify() { return LINK_MAX_NOTIFY; }   // negotiated ATT MTU - 3
  virtual DeviceState state() = 0;
  virtual uint8_t batteryPct() { return 255; }
  virtual uint16_t batteryMv() { return 0; }
  virtual uint8_t flags() { return 0; }          // charging, low battery, sensor/flash error
  virtual int16_t tempDeci() { return 0x7FFF; }
  virtual bool arm() { return false; }
  virtual bool cancel() { return false; }
  virtual bool sleepRequest() { return false; }   // the program is closing: true = will sleep
  virtual void settingsChanged(const Settings &) {}
};

class Link {
 public:
  void begin(SwingStore *store, LinkHost *host);
  void connected();
  void disconnected();
  bool isConnected() const { return conn_; }
  bool sending() const { return xfer_; }

  // A Control write from the Mac. Copied; handled on the next pump() (never inside the
  // Bluetooth callback).
  void controlWrite(const uint8_t *p, uint16_t n);
  // Sends what's waiting (responses first, then record chunks) until the queue is full.
  void pump();

  // The board stored a new swing: tells the Mac (event + Status).
  void swingStored(uint32_t id);
  // Something in Status changed (battery, state...): sends it on the next pump().
  void statusChanged() { status_dirty_ = true; }

  uint16_t status(uint8_t *out);                 // STATUS_BYTES; also the Status read value
  uint32_t requests() const { return requests_; }   // requests handled (activity for the sleep timer)
  uint32_t unixNow();                            // 0 until the Mac sent the time
  const Settings &settings() const { return settings_; }

 private:
  void handle(const uint8_t *p, uint16_t n);
  void queue(const uint8_t *p, uint16_t n);
  void error(uint8_t op, uint8_t code);
  bool sendChunk(uint16_t seq);
  void loadSettings();

  SwingStore *store_ = nullptr;
  LinkHost *host_ = nullptr;
  bool conn_ = false;
  Settings settings_;
  // pending Control write (one at a time; the Mac waits for each response)
  uint8_t req_[LINK_MAX_NOTIFY];
  uint16_t req_n_ = 0;
  bool req_ready_ = false;
  // queued Control notifications
  static const uint8_t QN = 8;
  uint8_t q_[QN][LINK_MAX_NOTIFY];
  uint16_t q_len_[QN];
  uint8_t q_head_ = 0, q_count_ = 0;
  // LIST in progress
  bool listing_ = false;
  uint8_t list_part_ = 0;
  // record transfer
  bool xfer_ = false;
  uint8_t xfer_op_ = 0;
  uint32_t xfer_id_ = 0, xfer_bytes_ = 0;
  uint16_t xfer_total_ = 0, xfer_next_ = 0, xfer_sent_ = 0, xfer_payload_ = CHUNK_PAYLOAD_DEFAULT;
  uint16_t resend_[120];
  uint8_t resend_n_ = 0, resend_i_ = 0;
  bool status_dirty_ = false;
  uint32_t requests_ = 0;
  // clock
  uint32_t unix_base_ = 0, ms_base_ = 0;
};

}  // namespace sc
