// A fake board for testing the Mac's Bluetooth logger (logger/ble_logger.py) against the
// real protocol code (swingcore/link + store) without Bluetooth: one command per stdin
// line, notifications to stdout. Every command ends with a line "OK".
//
//   store <file>        stores a record file (v2_cli --chunks writes <chunks>.rec) as a new swing
//   connect | disconnect
//   write <hex>         a Control write from the Mac; then pumps
//   pump                sends what's waiting
//   budget <n>          the Bluetooth queue takes n notifications per pump (0 = no limit)
//   cut <n>             the connection drops after n more Data notifications
//   ms <n>              advances the clock by n ms
//   reboot              restarts the board (flash kept; the connection drops)
//   state <n>           device state for Status (0 idle, 1 armed ...)
//   mtu <n>             negotiated ATT MTU (default 247)
//   read_status         a Status read: prints "R <hex>"
//
// Output: "N <channel> <hex>" per notification (1 status, 2 control, 3 data), "DISCONNECTED"
// when a cut drops the connection, "# ..." comments.
#include <cstdio>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>
#include "../src/swingcore/link.h"
#include "../src/swingcore/record.h"
#include "../src/swingcore/store.h"

using namespace sc;

struct RamFlash : Flash {
  std::vector<uint8_t> m = std::vector<uint8_t>(2u << 20, 0xFF);
  uint32_t size() override { return (uint32_t)m.size(); }
  bool read(uint32_t a, uint8_t *p, uint32_t n) override { memcpy(p, &m[a], n); return a + n <= m.size(); }
  bool program(uint32_t a, const uint8_t *p, uint32_t n) override {
    for (uint32_t i = 0; i < n; i++) m[a + i] &= p[i];
    return true;
  }
  bool eraseSector(uint32_t a) override { memset(&m[a], 0xFF, SECTOR); return true; }
};

struct SimHost : LinkHost {
  uint32_t ms = 1000;
  int budget = 0, used = 0;
  long cut = -1;
  bool dropped = false;
  DeviceState st = DEV_IDLE;
  bool notify(LinkChannel ch, const uint8_t *p, uint16_t n) override {
    if (dropped) return false;
    if (budget && used >= budget) return false;
    if (ch == CH_DATA && cut >= 0) {
      if (cut == 0) { dropped = true; return false; }
      cut--;
    }
    used++;
    if (n > mtu - 3) { printf("# notification of %u bytes > MTU - 3: Bluefruit would split it\n", n); }
    printf("N %d ", (int)ch);
    for (uint16_t i = 0; i < n; i++) printf("%02x", p[i]);
    printf("\n");
    return true;
  }
  uint16_t mtu = 247;
  uint32_t millis() override { return ms; }
  uint16_t maxNotify() override { return (uint16_t)(mtu - 3); }
  DeviceState state() override { return st; }
  uint8_t batteryPct() override { return 87; }
  uint16_t batteryMv() override { return 4080; }
  int16_t tempDeci() override { return 231; }
  bool arm() override { st = DEV_ARMED; return true; }
  bool cancel() override { bool was = st == DEV_ARMED; st = DEV_IDLE; return was; }
  bool usb = false;
  bool sleepRequest() override {
    printf("# sleep request: %s\n", usb ? "refused (USB power)" : "going to sleep");
    return !usb;
  }
};

int main() {
  RamFlash fl;
  SwingStore store;
  SimHost host;
  Link link;
  store.begin(&fl);
  store.meta().boots++;          // the sketch counts restarts the same way
  store.saveMeta();
  link.begin(&store, &host);
  std::string line;
  auto pump = [&]() {
    host.used = 0;
    link.pump();
    if (host.dropped && link.isConnected()) {
      link.disconnected();
      printf("DISCONNECTED\n");
    }
  };
  while (std::getline(std::cin, line)) {
    std::string cmd = line.substr(0, line.find(' '));
    std::string arg = line.find(' ') == std::string::npos ? "" : line.substr(line.find(' ') + 1);
    if (cmd == "store") {
      FILE *f = fopen(arg.c_str(), "rb");
      std::vector<uint8_t> rec;
      if (f) {
        int c;
        while ((c = fgetc(f)) != EOF) rec.push_back((uint8_t)c);
        fclose(f);
      }
      // the board writes the record with its own swing id: patch it (and the CRC) like the
      // board's writer would have produced it
      uint32_t id = store.beginRecord((uint32_t)rec.size());
      if (id && rec.size() >= 68) {
        uint32_t unix = link.unixNow();   // the board stamps the swing with its synced clock
        for (int i = 0; i < 4; i++) rec[8 + i] = (uint8_t)(id >> (8 * i));
        for (int i = 0; i < 4; i++) rec[12 + i] = (uint8_t)(unix >> (8 * i));
        for (int i = 0; i < 4; i++) rec[44 + i] = (uint8_t)(host.ms >> (8 * i));
        for (int i = 0; i < 4; i++) rec[48 + i] = (uint8_t)(store.meta().boots >> (8 * i));
        uint32_t crc = crc32(rec.data(), (uint32_t)rec.size() - 4);
        for (int i = 0; i < 4; i++) rec[rec.size() - 4 + i] = (uint8_t)(crc >> (8 * i));
        store.append(rec.data(), (uint32_t)rec.size());
        store.commit();
        link.swingStored(id);
        printf("# stored swing %u (%zu bytes)\n", id, rec.size());
        pump();
      } else {
        printf("# store failed\n");
      }
    } else if (cmd == "connect") {
      host.dropped = false;
      host.cut = -1;
      link.connected();
      pump();
    } else if (cmd == "disconnect") {
      link.disconnected();
    } else if (cmd == "write") {
      std::vector<uint8_t> b;
      for (size_t i = 0; i + 1 < arg.size(); i += 2) b.push_back((uint8_t)std::stoi(arg.substr(i, 2), nullptr, 16));
      if (link.isConnected()) link.controlWrite(b.data(), (uint16_t)b.size());
      pump();
    } else if (cmd == "usb") {
      host.usb = arg == "1";
    } else if (cmd == "pump") {
      pump();
    } else if (cmd == "read_status") {
      uint8_t b[STATUS_BYTES];
      link.status(b);
      printf("R ");
      for (int i = 0; i < STATUS_BYTES; i++) printf("%02x", b[i]);
      printf("\n");
    } else if (cmd == "mtu") {
      host.mtu = (uint16_t)std::stoi(arg);
    } else if (cmd == "budget") {
      host.budget = std::stoi(arg);
    } else if (cmd == "cut") {
      host.cut = std::stol(arg);
    } else if (cmd == "ms") {
      host.ms += (uint32_t)std::stoul(arg);
    } else if (cmd == "state") {
      host.st = (DeviceState)std::stoi(arg);
      link.statusChanged();
      pump();
    } else if (cmd == "reboot") {
      link.disconnected();
      store = SwingStore();
      store.begin(&fl);
      store.meta().boots++;
      store.saveMeta();
      host.ms = 1000;            // uptime starts again
      link = Link();
      link.begin(&store, &host);
      host.dropped = false;
      host.cut = -1;
      printf("# rebooted: %u swings stored\n", store.count());
    } else if (!cmd.empty()) {
      printf("# unknown command %s\n", cmd.c_str());
    }
    printf("OK\n");
    fflush(stdout);
  }
  return 0;
}
