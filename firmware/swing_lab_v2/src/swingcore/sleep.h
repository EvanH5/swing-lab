// Sleep policy (G1, bench test 13). The board has no power switch (user, 2026-11-24), so it
// goes into deep sleep (nRF52840 System OFF, a few uA) on its own and wakes on the button
// (a wake is a restart). Hardware-free; the sketch reports what happens and acts on update().
//   - idle: nothing happened for idle_ms (button, arming, a swing, a USB command, a Bluetooth
//     request, sending) -> sleep. A connected Mac that just waits doesn't keep it awake.
//   - battery: the battery reads critical (power.h) for critical_hold_ms in a row -> sleep, so
//     the LiPo isn't run flat. Never mid-swing.
//   - the program is shut off (user, 2026-11-26: "it can go to sleep after no presses for a certain
//     amount of time or the program is shut off"; both of these count):
//       * the Mac or phone program closes: it sends the Bluetooth SLEEP request (link.h, 0x0C)
//         as it quits -> sleep 1 s later (the reply reaches it first);
//       * the Bluetooth connection ends without that (out of range, the Mac asleep, the program
//         crashed) -> sleep if no program reconnects within lost_link_ms.
//     A button press cancels both (the golfer is still using the club).
//   - on USB power (VBUS) it never sleeps by itself: it's on the bench or the charger, and a
//     logger may be listening. 'z' over USB sleeps anyway (bench test 13).
#pragma once
#include <stdint.h>

namespace sc {

struct SleepConfig {
  uint32_t idle_ms = 10UL * 60UL * 1000UL;   // 10 min (estimate: long enough between shots)
  uint32_t critical_hold_ms = 30000;         // battery critical this long, not a dip under load
  uint32_t lost_link_ms = 2UL * 60UL * 1000UL;   // a dropped connection has 2 min to come back
  uint32_t closed_grace_ms = 1000;           // after the program's SLEEP request
};

enum SleepReason : uint8_t {
  SLEEP_NONE = 0, SLEEP_IDLE, SLEEP_BATTERY, SLEEP_COMMAND, SLEEP_PROGRAM_CLOSED, SLEEP_LINK_LOST
};

inline const char *sleepReasonText(SleepReason r) {
  switch (r) {
    case SLEEP_IDLE: return "idle";
    case SLEEP_BATTERY: return "battery empty";
    case SLEEP_COMMAND: return "command";
    case SLEEP_PROGRAM_CLOSED: return "the program closed";
    case SLEEP_LINK_LOST: return "connection lost";
    default: return "";
  }
}

class SleepPolicy {
 public:
  void begin(const SleepConfig &c, uint32_t now) {
    cfg_ = c; last_ = now; crit_ = conn_ = lost_ = closed_ = false;
  }
  const SleepConfig &config() const { return cfg_; }
  // Something the golfer or the Mac did: the idle timer starts again.
  void activity(uint32_t now) { last_ = now; }
  // The club's button: also cancels a pending "program closed" or "connection lost" sleep.
  void buttonPressed(uint32_t now) { activity(now); closed_ = lost_ = false; }
  // Bluetooth connection to a Mac or phone program.
  void linkConnected(uint32_t now) { conn_ = true; lost_ = closed_ = false; activity(now); }
  void linkDisconnected(uint32_t now) {
    if (conn_ && !closed_) { lost_ = true; lost_t_ = now; }
    conn_ = false;
  }
  // The program sent the SLEEP request (it's closing). The board answers "not now" on USB
  // power, so this is only called on battery.
  void programClosed(uint32_t now) { closed_ = true; closed_t_ = now; }
  // busy: the swing loop isn't idle, or swings are being sent; usb: USB power (VBUS) present;
  // critical: the battery monitor says critical.
  SleepReason update(uint32_t now, bool busy, bool usb, bool critical) {
    if (usb) {
      last_ = now;                 // unplugging starts a fresh idle period
      crit_ = lost_ = closed_ = false;
      return SLEEP_NONE;
    }
    if (busy) {                    // a pending "closed" / "lost" sleep waits until the swing is saved
      last_ = now;
      crit_ = false;
      return SLEEP_NONE;
    }
    if (closed_ && now - closed_t_ >= cfg_.closed_grace_ms) return SLEEP_PROGRAM_CLOSED;
    if (critical) {
      if (!crit_) { crit_ = true; crit_t_ = now; }
      if (now - crit_t_ >= cfg_.critical_hold_ms) return SLEEP_BATTERY;
    } else {
      crit_ = false;
    }
    if (lost_ && !conn_ && now - lost_t_ >= cfg_.lost_link_ms) return SLEEP_LINK_LOST;
    return now - last_ >= cfg_.idle_ms ? SLEEP_IDLE : SLEEP_NONE;
  }
  uint32_t idleFor(uint32_t now) const { return now - last_; }

 private:
  SleepConfig cfg_;
  uint32_t last_ = 0, crit_t_ = 0, lost_t_ = 0, closed_t_ = 0;
  bool crit_ = false, conn_ = false, lost_ = false, closed_ = false;
};

// At boot: too little battery to run at all (no USB power, and a reading below critical).
// The board shows the "battery empty" code and goes straight back to sleep.
inline bool tooLowToRun(uint16_t battery_mv, bool usb, uint16_t critical_mv) {
  return !usb && battery_mv > 0 && battery_mv < critical_mv;
}

}  // namespace sc
