// Host test for the swing store (D16), settings (D15), the stored accel calibration (B6)
// and battery/LED logic (D17).
// The fake flash follows NOR rules (erase a 4 KB sector to 0xFF; programming can only
// clear bits) and counts any write that would need a 0 -> 1 change, so a store that
// forgets to erase fails here the way it would on the real chip. It can also "lose power"
// after a set number of programmed bytes.
// Prints one JSON object: {"checks": [{"what": ..., "ok": ...}], "info": {...}}.
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include "../src/swingcore/accelcal.h"
#include "../src/swingcore/link.h"
#include "../src/swingcore/power.h"
#include "../src/swingcore/record.h"
#include "../src/swingcore/settings.h"
#include "../src/swingcore/store.h"

using namespace sc;

struct FakeFlash : Flash {
  std::vector<uint8_t> m;
  long bad = 0, programmed = 0, cut_after = -1, erases = 0;
  explicit FakeFlash(uint32_t n) : m(n, 0xFF) {}
  uint32_t size() override { return (uint32_t)m.size(); }
  bool read(uint32_t a, uint8_t *p, uint32_t n) override {
    if (a + n > m.size()) return false;
    memcpy(p, &m[a], n);
    return true;
  }
  bool program(uint32_t a, const uint8_t *p, uint32_t n) override {
    if (a + n > m.size()) return false;
    for (uint32_t i = 0; i < n; i++) {
      if (cut_after >= 0 && programmed >= cut_after) return false;   // power is gone
      if ((m[a + i] & p[i]) != p[i]) bad++;
      m[a + i] &= p[i];
      programmed++;
    }
    return true;
  }
  bool eraseSector(uint32_t a) override {
    if (a % SECTOR || a + SECTOR > m.size()) return false;
    memset(&m[a], 0xFF, SECTOR);
    erases++;
    return true;
  }
};

static std::string out;
static int fails = 0;
static void check(const std::string &what, bool ok) {
  fails += !ok;
  std::string w;
  for (char c : what) w += (c == '"' ? '\'' : c);
  out += std::string(out.empty() ? "" : ",\n") + "  {\"what\": \"" + w + "\", \"ok\": " + (ok ? "true" : "false") + "}";
}

// A synthetic record of `rows` rows (a real GPS2 record, so its CRC is checked on read-back).
struct Synth { uint32_t seed; };
static V2Row synthRow(void *ctx, uint32_t i) {
  uint32_t s = ((Synth *)ctx)->seed;
  V2Row r;
  r.t_us = i * 521;
  for (int k = 0; k < 3; k++) {
    r.g[k] = (int32_t)((i * 37 + k * 1000 + s * 7) % 50000) - 25000;
    r.a[k] = (int32_t)((i * 11 + k * 300 + s) % 60000) - 30000;
    r.h[k] = (int32_t)((i * 5 + k * 77 + s * 3) % 4000) - 2000;
  }
  return r;
}
static std::vector<uint8_t> makeRecord(uint32_t rows, uint32_t seed, uint32_t id = 0) {
  const char *summ = "SWING_BEGIN\n# synthetic\nSWING_END\n";
  RecordInfo in;
  in.swing_id = id;
  Synth s{seed};
  std::vector<uint8_t> v(recordSize(rows, (uint32_t)strlen(summ)));
  writeRecord(v.data(), in, summ, (uint32_t)strlen(summ), synthRow, &s, rows);
  return v;
}

struct StoreSink { SwingStore *st; };
static bool storeSink(void *ctx, const uint8_t *p, uint32_t n) { return ((StoreSink *)ctx)->st->append(p, n); }

// Streams a record straight into the store, as the board does. Returns its id (0 = failed).
static uint32_t storeSwing(SwingStore &st, uint32_t rows, uint32_t seed) {
  const char *summ = "SWING_BEGIN\n# synthetic\nSWING_END\n";
  uint32_t bytes = recordSize(rows, (uint32_t)strlen(summ));
  uint32_t id = st.beginRecord(bytes);
  if (!id) return 0;
  RecordInfo in;
  in.swing_id = id;
  Synth s{seed};
  StoreSink sk{&st};
  if (streamRecord(storeSink, &sk, in, summ, (uint32_t)strlen(summ), synthRow, &s, rows) != bytes) {
    st.abort();
    return 0;
  }
  return st.commit() ? id : 0;
}

static bool readBack(SwingStore &st, uint32_t id, uint32_t rows, uint32_t seed) {
  std::vector<uint8_t> want = makeRecord(rows, seed, id);
  int i = st.find(id);
  if (i < 0 || st.entry((uint16_t)i).bytes != want.size()) return false;
  std::vector<uint8_t> got(want.size());
  return st.read(id, 0, got.data(), (uint32_t)got.size()) && got == want;
}

int main() {
  const uint32_t FLASH = 2u << 20;   // P25Q16H: 2 MB
  const uint32_t TYPICAL = 5950;     // ~3.1 s at 1.92 kHz: ~119 KB
  FakeFlash fl(FLASH);
  SwingStore st;
  check("2 MB flash: store starts empty", st.begin(&fl) && st.count() == 0 && st.newestId() == 0);

  // 1. write, read back
  uint32_t id1 = storeSwing(st, TYPICAL, 1);
  check("a 119 KB swing streams into flash and reads back byte for byte", id1 == 1 && readBack(st, id1, TYPICAL, 1));

  // 2. fill without acks: oldest evicted, counted, newest always intact
  std::vector<uint32_t> seeds(200, 0);
  seeds[id1] = 1;
  uint16_t maxCount = 0;
  bool newestOk = true, idsUp = true;
  uint32_t prev = id1;
  for (uint32_t k = 2; k <= 40; k++) {
    uint32_t id = storeSwing(st, TYPICAL + (k % 5) * 200, k);
    seeds[id] = k;
    newestOk &= id && readBack(st, id, TYPICAL + (k % 5) * 200, k);
    idsUp &= id == prev + 1;
    prev = id;
    if (st.count() > maxCount) maxCount = st.count();
  }
  char b[200];
  snprintf(b, sizeof b, "40 swings without acks: every one written and read back exactly, ids 1..40 in order; "
           "the flash holds %u at a time", maxCount);
  check(b, newestOk && idsUp && maxCount >= 15);
  bool olderOk = true;
  for (uint16_t i = 0; i < st.count(); i++) {
    uint32_t id = st.entry(i).id;
    olderOk &= readBack(st, id, TYPICAL + (seeds[id] % 5) * 200, seeds[id]);
  }
  snprintf(b, sizeof b, "the %u kept swings are the newest (oldest kept: %u) and all read back exactly",
           st.count(), st.entry(0).id);
  check(b, olderOk && st.entry(st.count() - 1).id == 40 && st.entry(0).id == 40 - st.count() + 1);
  snprintf(b, sizeof b, "unsent swings that had to be overwritten are counted (%u = 40 - %u kept)",
           st.meta().dropped, st.count());
  check(b, st.meta().dropped == 40u - st.count());
  check("no write ever needed a 0 -> 1 bit change (erase before program, always)", fl.bad == 0);

  // 3. acked swings are overwritten without counting
  for (uint16_t i = 0; i < st.count(); i++) st.ack(st.entry(i).id);
  uint32_t d0 = st.meta().dropped;
  for (uint32_t k = 41; k <= 60; k++) {
    uint32_t id = storeSwing(st, TYPICAL, k);
    seeds[id] = k;
    st.ack(id);
  }
  check("20 more swings, each acknowledged: nothing counted as dropped", st.meta().dropped == d0 && st.unsent() == 0);

  // 4. reboot
  std::vector<StoreEntry> before(st.count());
  for (uint16_t i = 0; i < st.count(); i++) before[i] = st.entry(i);
  uint16_t head = st.headSector();
  SwingStore st2;
  st2.begin(&fl);
  bool same = st2.count() == before.size() && st2.headSector() == head && st2.meta().dropped == st.meta().dropped;
  for (uint16_t i = 0; same && i < st2.count(); i++)
    same = st2.entry(i).id == before[i].id && st2.entry(i).bytes == before[i].bytes &&
           st2.entry(i).acked == before[i].acked && st2.entry(i).sector == before[i].sector;
  check("after a restart: same swings, ack flags, write position and dropped count", same);

  // 5. idle pre-erase: the next swing only has to program
  uint32_t calls = 0;
  while (st2.maintain()) calls++;
  long e0 = fl.erases;
  uint32_t idm = storeSwing(st2, TYPICAL, 61);
  seeds[idm] = 61;
  snprintf(b, sizeof b, "erasing ahead while idle (%u steps) leaves no erase for the next swing (%ld)", calls + 1,
           fl.erases - e0);
  check(b, fl.erases == e0);

  // 6. power cut in the middle of a swing
  uint32_t lastGood = st2.newestId();
  fl.cut_after = fl.programmed + 50000;
  uint32_t idc = storeSwing(st2, TYPICAL, 62);
  fl.cut_after = -1;
  SwingStore st3;
  st3.begin(&fl);
  bool cutOk = idc == 0 && st3.newestId() == lastGood && st3.find(lastGood) >= 0 &&
               readBack(st3, lastGood, TYPICAL, seeds[lastGood]);
  check("power lost 50 KB into a swing: after restart the half-written swing is ignored, the one before is intact",
        cutOk);
  uint32_t idn = storeSwing(st3, TYPICAL, 63);
  check("the next swing writes over the half-written one and reads back exactly (no bad bits)",
        idn && readBack(st3, idn, TYPICAL, 63) && fl.bad == 0);

  // 7. meta: settings survive, a damaged copy falls back to the older one
  Settings s;
  s.grip_to_face_m = 0.84f;
  s.sensor_to_face_m[0] = 0.031f;
  strcpy(s.club, "7iron");
  encodeSettings(s, st3.meta().settings);
  st3.saveMeta();
  SwingStore st4;
  st4.begin(&fl);
  Settings r;
  bool metaOk = decodeSettings(st4.meta().settings, 64, r) == SET_OK && r.grip_to_face_m == 0.84f &&
                strcmp(r.club, "7iron") == 0 && st4.meta().dropped == st3.meta().dropped;
  check("settings saved in the meta sector survive a restart", metaOk);
  s.grip_to_face_m = 0.95f;
  encodeSettings(s, st4.meta().settings);
  st4.saveMeta();
  uint32_t metaSec = FLASH - 2 * SECTOR;
  uint32_t newest = (fl.m[metaSec + 4] > fl.m[metaSec + SECTOR + 4]) ? metaSec : metaSec + SECTOR;
  fl.m[newest + 40] ^= 0x10;   // damage the newest copy
  SwingStore st5;
  st5.begin(&fl);
  decodeSettings(st5.meta().settings, 64, r);
  check("a damaged meta copy (bad CRC) falls back to the previous one", r.grip_to_face_m == 0.84f);

  // 8. erase all: ids keep counting
  uint32_t maxId = st5.newestId();
  st5.eraseAll();
  SwingStore st6;
  st6.begin(&fl);
  uint32_t ide = storeSwing(st6, 2000, 64);
  check("erase all: no swings left after a restart, and the next id continues (" + std::to_string(ide) + " > " +
            std::to_string(maxId) + ")",
        st6.count() == 1 && ide == maxId + 1 && readBack(st6, ide, 2000, 64));

  // 9. limits
  check("a record larger than the 3.5 s ring + 16 KB summary is refused", st6.beginRecord(RECORD_MAX + 1) == 0);
  SwingStore small;
  FakeFlash tiny(256 * 1024);
  check("a flash too small for two records is refused", !small.begin(&tiny));

  // ---- settings
  Settings d, t;
  uint8_t enc[64];
  encodeSettings(d, enc);
  check("settings: defaults round-trip (48 bytes, version 1)",
        decodeSettings(enc, SETTINGS_BYTES, t) == SET_OK && t.grip_to_face_m == d.grip_to_face_m &&
            t.trigger_dps == 600 && enc[0] == 1 && enc[2] == 48);
  struct Bad { int off; float v; SettingsError e; } bads[] = {
      {4, 2.0f, SET_GRIP_TO_FACE}, {8, -1.0f, SET_GRIP_SPEED}, {12, 0.5f, SET_OFFSET},
      {24, 50.0f, SET_TRIGGER}, {4, NAN, SET_GRIP_TO_FACE}};
  bool badOk = true;
  for (auto &x : bads) {
    encodeSettings(d, enc);
    memcpy(enc + x.off, &x.v, 4);
    badOk &= decodeSettings(enc, SETTINGS_BYTES, t) == x.e;
  }
  encodeSettings(d, enc);
  memset(enc + 28, 'a', 16);
  badOk &= decodeSettings(enc, SETTINGS_BYTES, t) == SET_CLUB;
  badOk &= decodeSettings(enc, 20, t) == SET_SHORT;
  check("settings: out-of-range values (incl. NaN), an unterminated club name and a short struct are refused", badOk);
  uint8_t longer[64] = {0};
  encodeSettings(d, longer);
  longer[2] = 64;
  {
    Settings a;
    a.arm_timeout_s = 180;
    uint8_t e2[SETTINGS_BYTES];
    encodeSettings(a, e2);
    Settings b2;
    bool rt = decodeSettings(e2, SETTINGS_BYTES, b2) == SET_OK && b2.arm_timeout_s == 180;
    e2[44] = e2[45] = 0;                      // what a Mac (or a stored copy) from before the field sends
    bool old = decodeSettings(e2, SETTINGS_BYTES, b2) == SET_OK && b2.arm_timeout_s == 60;
    e2[44] = 5;                               // 5 s
    bool lo = decodeSettings(e2, SETTINGS_BYTES, b2) == SET_ARM_TIMEOUT;
    e2[44] = (uint8_t)(700 & 0xFF); e2[45] = (uint8_t)(700 >> 8);
    bool hi = decodeSettings(e2, SETTINGS_BYTES, b2) == SET_ARM_TIMEOUT;
    check("settings: arming timeout 180 s round-trips; 0 (older Mac or stored copy) means the default 60 s; 5 s and 700 s refused",
          rt && old && lo && hi && Settings().arm_timeout_s == 60);
  }
  check("settings: a longer struct from a newer Mac is accepted (extra fields ignored)",
        decodeSettings(longer, 64, t) == SET_OK);

  // ---- accel calibration: the board's 6-position routine (bench_06 means, g)
  const real pos6[6][3] = {{0.0281f, 0.0163f, 1.0019f},   {-0.0335f, -0.0233f, -0.9935f},
                           {0.9972f, -0.0083f, -0.0783f}, {-0.9943f, 0.0024f, 0.0693f},
                           {0.0034f, 0.9927f, -0.0474f},  {-0.0104f, -1.0011f, 0.0721f}};
  AccelCal ac = fitAccelCal(pos6, 6);
  // reference: analysis/accel_calibration.py fit() (diag model) on the same means
  const float refO[3] = {0.0020f, -0.0047f, 0.0041f}, refS[3] = {0.9985f, 0.9988f, 0.9984f};
  bool fitOk = ac.ok && ac.rms_g < 0.0005f;
  for (int a = 0; a < 3; a++)
    fitOk &= std::fabs(ac.offset[a] - refO[a]) < 0.0002f && std::fabs(ac.scale[a] - refS[a]) < 0.0002f;
  check("accel cal: the board's fit of the bench 6-position means matches the Python fit (0.2 mg, 0.02 %)", fitOk);
  check("accel cal: 6 faces cover every axis up and down; 5 faces (one missing) don't",
        calCoversAxes(pos6, 6) && !calCoversAxes(pos6, 5));
  StoredCal sc1, sc2;
  for (int a = 0; a < 3; a++) { sc1.xl_offset_g[a] = ac.offset[a]; sc1.xl_scale[a] = ac.scale[a]; }
  sc1.hg_offset_g[0] = 0.172f; sc1.hg_offset_g[1] = -0.094f; sc1.hg_offset_g[2] = -0.070f;
  sc1.rms_g = ac.rms_g; sc1.max_g = ac.max_g; sc1.positions = 6; sc1.boot = 7; sc1.temp_c = 21.0f;
  uint8_t blank[128] = {0};
  bool calEmpty = !decodeCal(blank, 128, sc2);
  encodeCal(sc1, st6.meta().cal);
  st6.saveMeta();
  SwingStore st7;
  st7.begin(&fl);
  bool calKept = decodeCal(st7.meta().cal, sizeof(st7.meta().cal), sc2) && sc2.positions == 6 && sc2.boot == 7 &&
                 memcmp(sc1.xl_offset_g, sc2.xl_offset_g, 12) == 0 && memcmp(sc1.xl_scale, sc2.xl_scale, 12) == 0 &&
                 sc2.hg_offset_g[0] == 0.172f;
  Settings r7;
  calKept &= decodeSettings(st7.meta().settings, 64, r7) == SET_OK;   // settings untouched by the cal
  check("accel cal: saved in the meta sector survives a restart (empty blob = no calibration)", calEmpty && calKept);
  bool calBad = true;
  struct BadCal { int off; float v; } badCals[] = {{4, 0.2f}, {16, 0.9f}, {28, 3.0f}, {20, NAN}};
  uint8_t cb[128];
  for (auto &x : badCals) {
    encodeCal(sc1, cb);
    memcpy(cb + x.off, &x.v, 4);
    calBad &= !decodeCal(cb, 128, sc2);
  }
  encodeCal(sc1, cb); cb[0] = 2; calBad &= !decodeCal(cb, 128, sc2);
  encodeCal(sc1, cb); cb[48] = 5; calBad &= !decodeCal(cb, 128, sc2);
  check("accel cal: out-of-range values (offset, scale, high-g, NaN), another version and < 6 positions are refused",
        calBad);

  // ---- battery
  bool mono = true;
  for (int mv = 3300; mv < 4300; mv++) mono &= batteryPctFromMv((uint16_t)(mv + 1)) >= batteryPctFromMv((uint16_t)mv);
  check("battery %: 0 at 3.40 V, 50 at 3.84 V, 100 at 4.20 V, never falls as the voltage rises",
        mono && batteryPctFromMv(3400) == 0 && batteryPctFromMv(3840) == 50 && batteryPctFromMv(4200) == 100);
  uint16_t raw = (uint16_t)std::lround(4200 / VBAT_DIVIDER / 3600.0 * 4095);
  check("ADC to battery mV: 4.20 V -> raw " + std::to_string(raw) + " -> " + std::to_string(batteryMvFromAdc(raw)) +
            " mV (one ADC step = " + std::to_string((int)std::lround(3600.0 / 4095 * VBAT_DIVIDER)) + " mV)",
        std::abs((int)batteryMvFromAdc(raw) - 4200) <= 3);
  BatteryMonitor bm;
  bool lowSeen = false, lowCleared = false, flicker = false, prevLow = false;
  int changes = 0;
  for (int i = 0; i < 400; i++) {                       // slow discharge 3.80 -> 3.66 V with +-15 mV noise
    int mv = 3800 - i * 140 / 400 + ((i * 7919) % 31) - 15;
    bm.update((uint16_t)mv, false);
    if (bm.low() != prevLow) changes++;
    prevLow = bm.low();
    lowSeen |= bm.low();
  }
  flicker = changes > 1;
  for (int i = 0; i < 50; i++) bm.update(4150, true);   // on the charger: % held, not low
  uint8_t heldPct = bm.pct();
  bool chargeOk = bm.charging() && !bm.low();
  for (int i = 0; i < 20; i++) bm.update(3900, false);
  lowCleared = !bm.low();
  check("battery monitor: low-battery flag turns on once on a noisy slow discharge (no flicker), "
        "% is held on the charger, the flag clears above 20 %",
        lowSeen && !flicker && chargeOk && heldPct < 20 && lowCleared);
  BatteryMonitor bc;
  for (int i = 0; i < 10; i++) bc.update(3400, false);
  check("battery monitor: 3.40 V is critical (stop recording, sleep)", bc.critical());

  // ---- LED codes
  std::string sig[LED_CODES];
  bool distinct = true;
  char info[2048];
  std::string duty;
  for (int c = 0; c < LED_CODES; c++) {
    int on = 0;
    for (uint32_t t = 0; t < 3000; t += 10) {
      uint8_t o = ledOutput((LedCode)c, false, t);
      sig[c] += (char)('0' + o);
      on += o != 0;
    }
    for (int k = 0; k < c; k++)
      if (sig[k] == sig[c] && !(c == LED_SWINGING && k == LED_OFF) && !(c == LED_CHARGED && k == LED_ARMED)) distinct = false;
    snprintf(info, sizeof info, "%s\"%s\": %.1f", duty.empty() ? "" : ", ", ledName((LedCode)c), on / 3.0);
    duty += info;
  }
  check("LED: every code looks different (off and swinging both dark, armed and charged both solid green: on purpose)", distinct);
  bool lowAdds = true;
  for (int c : {LED_ADVERTISING, LED_CONNECTED}) {
    bool red = false, keeps = true;
    for (uint32_t t = 0; t < 3000; t += 5) {
      uint8_t n = ledOutput((LedCode)c, false, t), l = ledOutput((LedCode)c, true, t);
      red |= l == LED_R && n == 0;
      keeps &= n == 0 || l == n;
    }
    lowAdds &= red && keeps;
  }
  check("LED: low battery adds a red double blink to the idle codes without hiding the normal blink", lowAdds);
  bool armedSolid = true;
  for (uint32_t t = 0; t < 3000; t += 5) armedSolid &= ledOutput(LED_ARMED, false, t) == LED_G && ledOutput(LED_ARMED, true, t) == LED_G;
  check("LED: armed is solid green, low battery or not (nothing blinking at address)", armedSolid);

  printf("{\"checks\": [\n%s\n], \"fails\": %d, \"info\": {\"capacity_typical\": %u, \"led_duty_pct\": {%s}}}\n",
         out.c_str(), fails, maxCount, duty.c_str());
  return fails ? 1 : 0;
}
