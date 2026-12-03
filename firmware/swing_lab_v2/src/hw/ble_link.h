// Bluetooth for swing_lab_v2 (D15) with the Seeed core's Bluefruit library: the custom
// GATT service of swingcore/link.h plus Device Information, Battery and OTA DFU. The
// protocol itself (requests, transfers, status) is sc::Link, tested on the Mac against
// logger/ble_logger.py; this file only connects it to the radio.
//
// Bluefruit runs its callbacks in its own task, so they only fill a mailbox; loop()
// hands it to the Link (one request at a time: the Mac waits for each answer).
// UUIDs: same as logger/ble_logger.py (base 6a4e000x-8f3b-4c2a-9d7e-5b1c2f3a4d50).
#pragma once
#include <Arduino.h>
#include <bluefruit.h>
#include "../swingcore/link.h"

// 6a4e00xx-8f3b-4c2a-9d7e-5b1c2f3a4d50, little-endian as Bluefruit wants it
#define GPP_UUID(x) {0x50, 0x4d, 0x3a, 0x2f, 0x1c, 0x5b, 0x7e, 0x9d, 0x2a, 0x4c, 0x3b, 0x8f, x, 0x00, 0x4e, 0x6a}
static const uint8_t UUID_SERVICE[16] = GPP_UUID(0x01);
static const uint8_t UUID_INFO[16] = GPP_UUID(0x02);
static const uint8_t UUID_STATUS[16] = GPP_UUID(0x03);
static const uint8_t UUID_CONTROL[16] = GPP_UUID(0x04);
static const uint8_t UUID_DATA[16] = GPP_UUID(0x05);

class BleLink;
static BleLink *g_ble = nullptr;

class BleLink {
 public:
  BleLink()
      : svc_(UUID_SERVICE), info_(UUID_INFO), status_(UUID_STATUS), ctrl_(UUID_CONTROL), data_(UUID_DATA) {}

  // name: advertised name; info: the Info characteristic text.
  void begin(sc::Link *link, const char *name, const char *info, const char *fw) {
    g_ble = this;
    link_ = link;
    Bluefruit.configPrphBandwidth(BANDWIDTH_MAX);   // ATT MTU up to 247, long connection events
    Bluefruit.begin();
    Bluefruit.autoConnLed(false);                   // the LED codes are ours
    Bluefruit.setTxPower(4);
    Bluefruit.setName(name);
    Bluefruit.Periph.setConnectCallback(onConnect);
    Bluefruit.Periph.setDisconnectCallback(onDisconnect);
    dfu_.begin();                                    // OTA update (D18), first as Adafruit advises
    dis_.setManufacturer("Golf Passion Project");
    dis_.setModel("swing_lab_v2 (XIAO nRF52840 + LSM6DSV320X)");
    dis_.setFirmwareRev(fw);
    dis_.begin();
    bas_.begin();
    svc_.begin();
    info_.setProperties(CHR_PROPS_READ);
    info_.setPermission(SECMODE_OPEN, SECMODE_NO_ACCESS);
    info_.setMaxLen(160);
    info_.begin();
    info_.write(info);
    status_.setProperties(CHR_PROPS_READ | CHR_PROPS_NOTIFY);
    status_.setPermission(SECMODE_OPEN, SECMODE_NO_ACCESS);
    status_.setFixedLen(sc::STATUS_BYTES);
    status_.begin();
    ctrl_.setProperties(CHR_PROPS_WRITE | CHR_PROPS_NOTIFY);
    ctrl_.setPermission(SECMODE_OPEN, SECMODE_OPEN);
    ctrl_.setMaxLen(sc::LINK_MAX_NOTIFY);
    ctrl_.setWriteCallback(onControl);
    ctrl_.begin();
    data_.setProperties(CHR_PROPS_NOTIFY);
    data_.setPermission(SECMODE_OPEN, SECMODE_NO_ACCESS);
    data_.setMaxLen(sc::LINK_MAX_NOTIFY);
    data_.begin();
    Bluefruit.Advertising.addFlags(BLE_GAP_ADV_FLAGS_LE_ONLY_GENERAL_DISC_MODE);
    Bluefruit.Advertising.addTxPower();
    Bluefruit.Advertising.addService(svc_);
    Bluefruit.ScanResponse.addName();
    Bluefruit.Advertising.restartOnDisconnect(true);
    Bluefruit.Advertising.setInterval(160, 1600);    // 100 ms for 30 s, then 1 s (0.625 ms units)
    Bluefruit.Advertising.setFastTimeout(30);
    Bluefruit.Advertising.start(0);
  }

  // From loop(): connection changes and the mailbox go to the Link.
  void service() {
    if (conn_changed_) {
      conn_changed_ = false;
      if (connected_) link_->connected();
      else link_->disconnected();
    }
    if (mail_ready_) {
      link_->controlWrite(mail_, mail_len_);
      mail_ready_ = false;
    }
  }

  bool notify(sc::LinkChannel ch, const uint8_t *p, uint16_t n) {
    if (!connected_) return false;
    BLECharacteristic &c = ch == sc::CH_STATUS ? status_ : ch == sc::CH_CONTROL ? ctrl_ : data_;
    if (ch == sc::CH_STATUS) status_.write(p, n);       // the readable value too
    if (!c.notifyEnabled(conn_)) return true;           // not subscribed: nothing to send
    return c.notify(conn_, p, n);                        // false = no free buffer for 100 ms
  }
  void setStatusValue(const uint8_t *p, uint16_t n) { status_.write(p, n); }
  void setBattery(uint8_t pct) { if (pct <= 100) bas_.write(pct); }

  bool connected() const { return connected_; }
  // Before sleeping: a clean disconnect, so the Mac knows at once (not after a timeout).
  void disconnect() { if (connected_) Bluefruit.disconnect(Bluefruit.connHandle()); }
  uint16_t maxNotify() const { return mtu_ > 3 ? (uint16_t)(mtu_ - 3) : 20; }
  uint16_t mtu() const { return mtu_; }

 private:
  static void onConnect(uint16_t h) {
    BLEConnection *c = Bluefruit.Connection(h);
    c->requestPHY();                  // 2M PHY if the Mac agrees
    c->requestDataLengthUpdate();
    c->requestMtuExchange(247);
    g_ble->conn_ = h;
    g_ble->mtu_ = c->getMtu();
    g_ble->connected_ = true;
    g_ble->conn_changed_ = true;
  }
  static void onDisconnect(uint16_t, uint8_t) {
    g_ble->connected_ = false;
    g_ble->conn_changed_ = true;
  }
  static void onControl(uint16_t h, BLECharacteristic *, uint8_t *d, uint16_t n) {
    // the MTU exchange has happened by the time the Mac writes
    g_ble->mtu_ = Bluefruit.Connection(h)->getMtu();
    if (g_ble->mail_ready_) return;   // the Mac sends one request at a time
    if (n > sizeof(g_ble->mail_)) n = sizeof(g_ble->mail_);
    memcpy(g_ble->mail_, d, n);
    g_ble->mail_len_ = n;
    g_ble->mail_ready_ = true;
  }

  sc::Link *link_ = nullptr;
  BLEDfu dfu_;
  BLEDis dis_;
  BLEBas bas_;
  BLEService svc_;
  BLECharacteristic info_, status_, ctrl_, data_;
  volatile bool connected_ = false, conn_changed_ = false, mail_ready_ = false;
  volatile uint16_t conn_ = 0, mtu_ = 23;
  uint8_t mail_[sc::LINK_MAX_NOTIFY];
  volatile uint16_t mail_len_ = 0;
};
