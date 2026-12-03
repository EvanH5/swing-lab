#include "settings.h"
#include <string.h>

namespace sc {

static void putf(uint8_t *p, float f) { memcpy(p, &f, 4); }   // both ends little-endian IEEE
static float getf(const uint8_t *p) { float f; memcpy(&f, p, 4); return f; }
static bool in(float v, float lo, float hi) { return v >= lo && v <= hi; }   // false for NaN

uint16_t encodeSettings(const Settings &s, uint8_t *o) {
  memset(o, 0, SETTINGS_BYTES);
  o[0] = (uint8_t)SETTINGS_VERSION;
  o[1] = (uint8_t)(SETTINGS_VERSION >> 8);
  o[2] = (uint8_t)SETTINGS_BYTES;
  o[3] = 0;
  putf(o + 4, s.grip_to_face_m);
  putf(o + 8, s.grip_speed_mps);
  for (int k = 0; k < 3; k++) putf(o + 12 + 4 * k, s.sensor_to_face_m[k]);
  putf(o + 24, s.trigger_dps);
  memcpy(o + 28, s.club, 16);
  o[44] = (uint8_t)s.arm_timeout_s;
  o[45] = (uint8_t)(s.arm_timeout_s >> 8);
  return SETTINGS_BYTES;
}

SettingsError decodeSettings(const uint8_t *p, uint16_t n, Settings &s) {
  if (n < 4) return SET_SHORT;
  uint16_t ver = (uint16_t)(p[0] | (p[1] << 8)), len = (uint16_t)(p[2] | (p[3] << 8));
  if (ver < 1) return SET_VERSION;
  if (len < SETTINGS_BYTES || n < SETTINGS_BYTES || n < len) return SET_SHORT;
  Settings t;
  t.grip_to_face_m = getf(p + 4);
  t.grip_speed_mps = getf(p + 8);
  for (int k = 0; k < 3; k++) t.sensor_to_face_m[k] = getf(p + 12 + 4 * k);
  t.trigger_dps = getf(p + 24);
  memcpy(t.club, p + 28, 16);
  t.arm_timeout_s = (uint16_t)(p[44] | (p[45] << 8));
  if (t.arm_timeout_s == 0) t.arm_timeout_s = ARM_TIMEOUT_DEFAULT_S;   // older Macs, older stored settings
  if (!in(t.grip_to_face_m, 0.3f, 1.3f)) return SET_GRIP_TO_FACE;
  if (!in(t.grip_speed_mps, 0.0f, 15.0f)) return SET_GRIP_SPEED;
  for (int k = 0; k < 3; k++)
    if (!in(t.sensor_to_face_m[k], -0.2f, 0.2f)) return SET_OFFSET;
  if (!in(t.trigger_dps, 200.0f, 1500.0f)) return SET_TRIGGER;
  if (t.club[15] != 0) return SET_CLUB;   // must be 0-terminated
  if (t.arm_timeout_s < ARM_TIMEOUT_MIN_S || t.arm_timeout_s > ARM_TIMEOUT_MAX_S) return SET_ARM_TIMEOUT;
  s = t;
  return SET_OK;
}

const char *settingsErrorText(SettingsError e) {
  switch (e) {
    case SET_OK: return "ok";
    case SET_SHORT: return "too short";
    case SET_VERSION: return "unknown version";
    case SET_GRIP_TO_FACE: return "grip_to_face_m outside 0.3-1.3";
    case SET_GRIP_SPEED: return "grip_speed_mps outside 0-15";
    case SET_OFFSET: return "sensor_to_face_m outside +/-0.2";
    case SET_TRIGGER: return "trigger_dps outside 200-1500";
    case SET_CLUB: return "club name longer than 15 bytes";
    case SET_ARM_TIMEOUT: return "arm_timeout_s outside 10-600";
  }
  return "?";
}

}  // namespace sc
