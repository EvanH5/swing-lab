// Club settings the Mac can change over Bluetooth (D15), stored in the flash meta
// sector. Versioned little-endian wire format (48 bytes, version 1):
//   0  u16 version (1)        2  u16 length (48)
//   4  f32 grip_to_face_m     8  f32 grip_speed_mps
//   12 f32 sensor_to_face_m[3] (face centre minus sensor, sensor axes)
//   24 f32 trigger_dps        28 char club[16] (UTF-8, 0-padded)
//   44 u16 arm_timeout_s      (armed this long without a swing -> disarm; 0 = the default 60 s,
//                              which is what a Mac that predates this field sends; 10-600)
//   46 u16 reserved (0)
// A newer Mac may send a longer struct: fields it adds come after these and are ignored.
#pragma once
#include <stdint.h>

namespace sc {

const uint16_t SETTINGS_VERSION = 1;
const uint16_t SETTINGS_BYTES = 48;

struct Settings {
  float grip_to_face_m = 0.89f;
  float grip_speed_mps = 6.2f;
  float sensor_to_face_m[3] = {0, 0, 0};
  float trigger_dps = 600;
  char club[16] = {0};
  uint16_t arm_timeout_s = 60;      // v1's 60 s (user, 2026-11-26: a setting, default unchanged)
};

enum SettingsError : uint8_t {
  SET_OK = 0, SET_SHORT, SET_VERSION, SET_GRIP_TO_FACE, SET_GRIP_SPEED, SET_OFFSET, SET_TRIGGER, SET_CLUB,
  SET_ARM_TIMEOUT
};
const uint16_t ARM_TIMEOUT_DEFAULT_S = 60, ARM_TIMEOUT_MIN_S = 10, ARM_TIMEOUT_MAX_S = 600;

uint16_t encodeSettings(const Settings &s, uint8_t *out);            // writes SETTINGS_BYTES
SettingsError decodeSettings(const uint8_t *p, uint16_t n, Settings &s);   // s unchanged on error
const char *settingsErrorText(SettingsError e);

}  // namespace sc
