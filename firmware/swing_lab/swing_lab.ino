// swing_lab.ino - data-collection / prototyping sketch
// Arduino Uno R3 + GY-521 (MPU6050) + one push button
//
// Wiring (see notes): GY-521 VCC->5V, GND->GND, SDA->A4, SCL->A5
//                     Button between D2 and GND (internal pull-up used)
//
// Serial: 250000 baud. Commands (type one letter + Enter in Serial Monitor):
//   h = help         n = static noise/drift test (20 s, keep sensor still)
//   r = raw stream   (binary, use stream_logger.py on the PC; x = stop)
// Default mode = SWING: press the button to arm, then swing.
//
// SWING mode flow:
//   press button -> 1.5 s settle (LED blinks) -> 0.5 s gyro bias calibration
//   (must be still) -> LED solid = ARMED -> swing -> results are printed.
// While armed the sketch keeps the last 2.5 s of rotation rate (200 Hz) and
// full-rate (1 kHz) statistics about clipping, so we can see whether the
// MPU6050 ranges are big enough for a real swing.

#include <Wire.h>

// ---------------- Pins ----------------
const uint8_t BTN_PIN = 2;
const uint8_t LED_PIN = LED_BUILTIN;

// ---------------- Sensor config ----------------
const uint8_t  MPU_ADDR     = 0x68;   // AD0 low / floating
const uint8_t  DLPF_CFG     = 1;      // 0:256Hz 1:188Hz 2:98Hz 3:42Hz (gyro bandwidth)
const float    LSB_PER_DPS  = 16.4f;  // +/-2000 dps
const float    LSB_PER_G    = 2048.0f;// +/-16 g
const float    DPS_PER_LSB  = 1.0f / 16.4f;   // reciprocals: multiplying is much
const float    G_PER_LSB    = 1.0f / 2048.0f; // cheaper than dividing on an AVR
const int16_t  CLIP_RAW     = 32700;  // |raw| above this counts as clipped

// ---------------- Tunables ----------------
const uint32_t SAMPLE_US      = 1000;     // 1 kHz while armed
const uint8_t  BIN_SAMPLES    = 5;        // 5 ms bins -> 200 Hz profile
const uint16_t RING_LEN       = 500;      // 500 bins = 2.5 s of history
const float    TRIGGER_DPS    = 600.0f;   // downswing detected above this
const uint16_t POST_PEAK_MS   = 250;      // stop this long after the peak
const uint32_t ARM_TIMEOUT_MS = 60000UL;  // disarm if no swing
const uint16_t SETTLE_MS      = 1500;     // time to let hands settle after press
const float    STILL_DPS      = 10.0f;    // max gyro wobble allowed during calibration
const float    EMA_ALPHA      = 0.5f;     // light smoothing of the rate magnitude
const float    START_DPS      = 20.0f;    // takeaway counts as started above this
const uint32_t STREAM_PERIOD_US = 1000;   // raw stream rate (1 kHz)
const uint32_t WIRE_TIMEOUT_US  = 3000;   // I2C transfer timeout (a good 14-byte read is ~0.4 ms)

const uint32_t NONE_TICK = 0xFFFFFFFFUL;

// ---------------- State ----------------
enum State : uint8_t { ST_IDLE, ST_SETTLE, ST_ARMED };
State    state = ST_IDLE;
uint32_t stateStartMs = 0;

uint16_t ring[RING_LEN];       // 1000 bytes of the Uno's 2 KB RAM
uint16_t ringHead = 0;         // next write position
uint16_t ringFilled = 0;
uint8_t  binCount = 0;
float    binMax = 0;

int32_t  gyroBias[3] = {0, 0, 0};
float    addrAccelG[3] = {0, 0, 0};
int32_t  hist[3][3];
float    ema = 0;
uint32_t tick = 0;             // ms since armed
uint32_t nextTick = 0;

bool     swinging = false;
float    peakVal = 0;
uint32_t peakTick = 0;

uint16_t maxAbsG[3];
float    accelPeakSq;          // peak of (ax^2+ay^2+az^2) in raw counts^2
uint16_t gyroClipSamples, accelClipSamples, i2cFails, overruns;
uint32_t firstAccelClipTick;

// ======================================================================
// Low-level sensor access
// ======================================================================
void writeReg(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

uint8_t readReg(uint8_t reg) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.endTransmission(false);
  Wire.requestFrom(MPU_ADDR, (uint8_t)1);
  return Wire.available() ? Wire.read() : 0xFF;
}

// Reads ax,ay,az,temp,gx,gy,gz as 14 big-endian bytes.
bool readBurstOnce(uint8_t *b) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, (uint8_t)14) != 14) {
    while (Wire.available()) Wire.read();   // drop a partial read
    return false;
  }
  for (uint8_t i = 0; i < 14; i++) b[i] = Wire.read();
  return true;
}

// One retry: a glitch on the long shaft wires costs ~0.4 ms instead of a sample.
bool readBurst(uint8_t *b) {
  if (readBurstOnce(b)) return true;
  Wire.clearWireTimeoutFlag();
  return readBurstOnce(b);
}

inline int16_t be16(const uint8_t *p) {
  return (int16_t)(((uint16_t)p[0] << 8) | p[1]);
}

uint16_t absRaw(int16_t v) {
  if (v < 0) {
    if (v == -32768) return 32767;
    return (uint16_t)(-v);
  }
  return (uint16_t)v;
}

inline bool isClip(int16_t v) { return v >= CLIP_RAW || v <= -CLIP_RAW; }

int32_t median3(int32_t a, int32_t b, int32_t c) {
  int32_t lo = a < b ? a : b;
  int32_t hi = a < b ? b : a;
  int32_t m = hi < c ? hi : c;
  return lo > m ? lo : m;
}

bool buttonEdge() {                 // true once per press (debounced)
  static bool last = false;
  static uint32_t t = 0;
  bool now = (digitalRead(BTN_PIN) == LOW);
  if (now != last && millis() - t > 30) {
    t = millis();
    last = now;
    return now;
  }
  return false;
}

// ======================================================================
// Profile access + tempo analysis (runs after the swing)
// ======================================================================
uint16_t prof(uint16_t i) {         // i = 0 is the oldest stored bin
  uint16_t base = (ringFilled >= RING_LEN) ? ringHead : 0;
  return ring[(uint16_t)((base + i) % RING_LEN)];
}

int32_t sm(int16_t i, uint16_t n) { // 3-point mean
  int32_t s = 0;
  uint8_t c = 0;
  for (int8_t k = -1; k <= 1; k++) {
    int16_t j = i + k;
    if (j >= 0 && j < (int16_t)n) { s += prof((uint16_t)j); c++; }
  }
  return s / c;
}

// Works backward from the peak: peak -> top of swing (valley) -> backswing
// maximum -> takeaway start. Indices are in 5 ms bins.
bool analyzeTempo(uint16_t n, int16_t &startIdx, int16_t &topIdx,
                  int16_t &peakIdx, const __FlashStringHelper *&why) {
  if (n < 40) { why = F("buffer too short"); return false; }

  int32_t pv = -1;
  int16_t pk = 0;
  for (uint16_t i = 0; i < n; i++) {
    int32_t v = sm((int16_t)i, n);
    if (v > pv) { pv = v; pk = (int16_t)i; }
  }
  peakIdx = pk;

  int32_t hyst = pv / 20;
  if (hyst < 30) hyst = 30;

  // top of swing = first deep valley going backward from the peak. A rise only
  // ends the search once the valley is below 25% of the peak, so a shallow notch
  // just before impact isn't taken for the top (analysis/tempo_replay.py).
  int32_t minVal = pv;
  int16_t minIdx = pk;
  for (int16_t i = pk - 1; i >= 0; i--) {
    int32_t v = sm(i, n);
    if (v < minVal) { minVal = v; minIdx = i; }
    else if (v > minVal + hyst && minVal < pv / 4) break;
  }
  topIdx = minIdx;
  if (pk - topIdx < 20 || pk - topIdx > 160) {
    why = F("top of swing not found");
    return false;
  }

  // backswing maximum = first significant peak going backward from the top
  int32_t maxVal = sm(topIdx, n);
  int16_t maxIdx = topIdx;
  for (int16_t i = topIdx - 1; i >= 0; i--) {
    int32_t v = sm(i, n);
    if (v > maxVal) { maxVal = v; maxIdx = i; }
    else if (v < maxVal - hyst) break;
  }
  if (maxVal < 2 * (int32_t)START_DPS) {
    why = F("no backswing found");
    return false;
  }

  // takeaway start = last time below START_DPS before the backswing maximum
  int16_t i = maxIdx;
  while (i > 0 && sm(i, n) > (int32_t)START_DPS) i--;
  startIdx = i;
  if (i == 0 && sm(0, n) > (int32_t)START_DPS) {
    why = F("takeaway start is before the buffer");
    return false;
  }
  return true;
}

// ======================================================================
// Reporting
// ======================================================================
void print3(const __FlashStringHelper *label, float a, float b, float c, uint8_t dec) {
  Serial.print(F("# "));
  Serial.print(label);
  Serial.print(F(": "));
  Serial.print(a, dec); Serial.print(',');
  Serial.print(b, dec); Serial.print(',');
  Serial.println(c, dec);
}

void reportSwing() {
  uint16_t n = ringFilled;
  int16_t s = 0, t = 0, p = 0;
  const __FlashStringHelper *why = F("");
  bool ok = analyzeTempo(n, s, t, p, why);

  Serial.println(F("SWING_BEGIN"));
  Serial.print(F("# cfg: dlpf=")); Serial.print(DLPF_CFG);
  Serial.print(F(" trigger_dps=")); Serial.print((int)TRIGGER_DPS);
  Serial.print(F(" start_dps=")); Serial.print((int)START_DPS);
  Serial.print(F(" bin_ms=")); Serial.println((int)BIN_SAMPLES);
  print3(F("gyro_bias_dps"), gyroBias[0] / LSB_PER_DPS, gyroBias[1] / LSB_PER_DPS,
         gyroBias[2] / LSB_PER_DPS, 3);
  print3(F("address_accel_g"), addrAccelG[0], addrAccelG[1], addrAccelG[2], 3);
  Serial.print(F("# peak_rate_dps(filtered): ")); Serial.println(peakVal, 0);
  print3(F("max_abs_gyro_dps_xyz"), maxAbsG[0] / LSB_PER_DPS, maxAbsG[1] / LSB_PER_DPS,
         maxAbsG[2] / LSB_PER_DPS, 0);
  Serial.print(F("# gyro_clip_samples: ")); Serial.println(gyroClipSamples);
  Serial.print(F("# accel_peak_g: ")); Serial.println(sqrt(accelPeakSq) * G_PER_LSB, 1);
  Serial.print(F("# accel_clip_samples: ")); Serial.println(accelClipSamples);
  Serial.print(F("# accel_first_clip_ms_before_peak: "));
  if (firstAccelClipTick == NONE_TICK) Serial.println(F("none"));
  else Serial.println((int32_t)(peakTick - firstAccelClipTick));
  Serial.print(F("# i2c_read_failures: ")); Serial.println(i2cFails);
  Serial.print(F("# timing_overruns: ")); Serial.println(overruns);   // should be ~0

  if (ok) {
    float back = (t - s) * (float)BIN_SAMPLES;
    float down = (p - t) * (float)BIN_SAMPLES;
    Serial.print(F("# tempo_start_ms: ")); Serial.println(s * BIN_SAMPLES);
    Serial.print(F("# tempo_top_ms: ")); Serial.println(t * BIN_SAMPLES);
    Serial.print(F("# tempo_peak_ms(impact proxy): ")); Serial.println(p * BIN_SAMPLES);
    Serial.print(F("# backswing_ms: ")); Serial.println(back, 0);
    Serial.print(F("# downswing_ms: ")); Serial.println(down, 0);
    Serial.print(F("# tempo_ratio: ")); Serial.println(back / down, 2);
  } else {
    Serial.print(F("# tempo: not computed - ")); Serial.println(why);
  }

  Serial.println(F("t_ms,rate_dps"));
  for (uint16_t i = 0; i < n; i++) {
    Serial.print((uint32_t)i * BIN_SAMPLES); Serial.print(',');
    Serial.println(prof(i));
  }
  Serial.println(F("SWING_END"));
}

// ======================================================================
// SWING mode
// ======================================================================
void clearCaptureState() {
  for (uint8_t i = 0; i < 3; i++) {
    for (uint8_t j = 0; j < 3; j++) hist[i][j] = 0;
    maxAbsG[i] = 0;
  }
  for (uint16_t i = 0; i < RING_LEN; i++) ring[i] = 0;
  ringHead = 0; ringFilled = 0; binCount = 0; binMax = 0;
  ema = 0; tick = 0;
  swinging = false; peakVal = 0; peakTick = 0;
  accelPeakSq = 0; gyroClipSamples = 0; accelClipSamples = 0; i2cFails = 0; overruns = 0;
  firstAccelClipTick = NONE_TICK;
}

// Averages 0.5 s of data; fails if the club isn't still.
bool doCalibration() {
  const uint16_t N = 500;
  int32_t sumG[3] = {0, 0, 0}, sumA[3] = {0, 0, 0};
  int16_t gmin[3] = {32767, 32767, 32767};
  int16_t gmax[3] = {-32768, -32768, -32768};
  uint16_t got = 0;
  uint8_t b[14];
  uint32_t t = micros();

  for (uint16_t k = 0; k < N; k++) {
    while ((int32_t)(micros() - t) < 0) {}
    t += SAMPLE_US;
    if (!readBurst(b)) continue;
    int16_t a[3] = { be16(b), be16(b + 2), be16(b + 4) };
    int16_t g[3] = { be16(b + 8), be16(b + 10), be16(b + 12) };
    for (uint8_t i = 0; i < 3; i++) {
      sumA[i] += a[i]; sumG[i] += g[i];
      if (g[i] < gmin[i]) gmin[i] = g[i];
      if (g[i] > gmax[i]) gmax[i] = g[i];
    }
    got++;
  }
  if (got < N * 9 / 10) {
    Serial.println(F("# Calibration failed: sensor read errors (check wiring)"));
    return false;
  }
  int32_t limit = (int32_t)(STILL_DPS * LSB_PER_DPS);
  for (uint8_t i = 0; i < 3; i++) {
    if ((int32_t)gmax[i] - gmin[i] > limit) {
      Serial.print(F("# Not still enough (axis ")); Serial.print(i);
      Serial.print(F(", wobble ")); Serial.print((gmax[i] - gmin[i]) / LSB_PER_DPS, 1);
      Serial.println(F(" dps). Press the button to retry."));
      return false;
    }
  }
  for (uint8_t i = 0; i < 3; i++) {
    gyroBias[i] = sumG[i] / got;
    addrAccelG[i] = (float)sumA[i] / got / LSB_PER_G;
  }
  return true;
}

// One 1 kHz sample while armed. Returns true when the swing is complete.
bool armedStep() {
  uint8_t b[14];
  bool done = false;

  if (readBurst(b)) {
    int16_t ax = be16(b), ay = be16(b + 2), az = be16(b + 4);
    int16_t gx = be16(b + 8), gy = be16(b + 10), gz = be16(b + 12);
    int16_t g[3] = { gx, gy, gz };

    // full-rate range/clipping statistics (unfiltered)
    if (isClip(gx) || isClip(gy) || isClip(gz)) gyroClipSamples++;
    if (isClip(ax) || isClip(ay) || isClip(az)) {
      accelClipSamples++;
      if (firstAccelClipTick == NONE_TICK) firstAccelClipTick = tick;
    }
    float a2 = (float)ax * ax + (float)ay * ay + (float)az * az;
    if (a2 > accelPeakSq) accelPeakSq = a2;

    // filter: bias removal -> 3-point median per axis -> magnitude -> EMA
    float sumSq = 0;
    for (uint8_t i = 0; i < 3; i++) {
      uint16_t ar = absRaw(g[i]);
      if (ar > maxAbsG[i]) maxAbsG[i] = ar;
      hist[i][2] = hist[i][1];
      hist[i][1] = hist[i][0];
      hist[i][0] = (int32_t)g[i] - gyroBias[i];
      float c = (float)median3(hist[i][0], hist[i][1], hist[i][2]);   // counts
      sumSq += c * c;
    }
    float mag = sqrt(sumSq) * DPS_PER_LSB;
    ema += EMA_ALPHA * (mag - ema);
    if (ema > binMax) binMax = ema;

    // swing detection: downswing crosses TRIGGER_DPS, finish after the peak
    if (!swinging) {
      if (ema > TRIGGER_DPS) { swinging = true; peakVal = ema; peakTick = tick; }
    } else {
      if (ema > peakVal) { peakVal = ema; peakTick = tick; }
      if (tick - peakTick >= POST_PEAK_MS) done = true;
    }
  } else {
    i2cFails++;
  }

  if (++binCount >= BIN_SAMPLES) {
    ring[ringHead] = (uint16_t)(binMax + 0.5f);
    ringHead = (uint16_t)((ringHead + 1) % RING_LEN);
    if (ringFilled < RING_LEN) ringFilled++;
    binCount = 0;
    binMax = 0;
  }
  tick++;
  return done;
}

// ======================================================================
// Static noise / drift test ('n')
// ======================================================================
void runStaticTest() {
  const uint32_t PERIOD = 2000;   // 500 Hz
  const uint16_t WIN = 1000;      // 2 s per window
  const uint8_t  NWIN = 10;       // 20 s total
  float mean[6] = {0, 0, 0, 0, 0, 0};
  float m2[6]   = {0, 0, 0, 0, 0, 0};
  uint32_t n = 0;
  uint8_t b[14];

  Serial.println(F("STATIC_BEGIN"));
  Serial.println(F("# Keep the sensor completely still for 20 s."));
  Serial.println(F("window,gx_dps,gy_dps,gz_dps,temp_c"));
  uint32_t t = micros();

  for (uint8_t w = 0; w < NWIN; w++) {
    int32_t sg[3] = {0, 0, 0};
    int32_t st = 0;
    uint16_t got = 0;
    for (uint16_t k = 0; k < WIN; k++) {
      while ((int32_t)(micros() - t) < 0) {}
      t += PERIOD;
      if (!readBurst(b)) continue;
      int16_t temp = be16(b + 6);
      float x[6] = { (float)be16(b), (float)be16(b + 2), (float)be16(b + 4),
                     (float)be16(b + 8), (float)be16(b + 10), (float)be16(b + 12) };
      sg[0] += (int16_t)x[3]; sg[1] += (int16_t)x[4]; sg[2] += (int16_t)x[5];
      st += temp;
      got++;
      n++;
      float inv = 1.0f / n;
      for (uint8_t c = 0; c < 6; c++) {
        float d = x[c] - mean[c];
        mean[c] += d * inv;
        m2[c] += d * (x[c] - mean[c]);
      }
    }
    if (got == 0) { Serial.println(F("# no data - check wiring")); return; }
    Serial.print(w + 1); Serial.print(',');
    for (uint8_t c = 0; c < 3; c++) { Serial.print(sg[c] / (float)got / LSB_PER_DPS, 3); Serial.print(','); }
    Serial.println(st / (float)got / 340.0f + 36.53f, 2);
  }

  Serial.print(F("# samples: ")); Serial.println(n);
  print3(F("gyro_mean_dps"), mean[3] / LSB_PER_DPS, mean[4] / LSB_PER_DPS, mean[5] / LSB_PER_DPS, 3);
  print3(F("gyro_noise_std_dps"), sqrt(m2[3] / (n - 1)) / LSB_PER_DPS,
         sqrt(m2[4] / (n - 1)) / LSB_PER_DPS, sqrt(m2[5] / (n - 1)) / LSB_PER_DPS, 3);
  print3(F("accel_mean_g"), mean[0] / LSB_PER_G, mean[1] / LSB_PER_G, mean[2] / LSB_PER_G, 3);
  print3(F("accel_noise_std_mg"), sqrt(m2[0] / (n - 1)) * 1000.0f / LSB_PER_G,
         sqrt(m2[1] / (n - 1)) * 1000.0f / LSB_PER_G, sqrt(m2[2] / (n - 1)) * 1000.0f / LSB_PER_G, 2);
  Serial.println(F("STATIC_END"));
}

// ======================================================================
// Raw binary stream ('r') - for stream_logger.py
// Packet (18 bytes): 0xA5, flags(bit0=button down), counter lo, counter hi,
//                    then 14 raw MPU6050 bytes (ax ay az temp gx gy gz, int16 big-endian)
// ======================================================================
void runStream() {
  Serial.println(F("# STREAM (send 'x' to stop)"));
  Serial.flush();
  uint8_t pkt[18];
  pkt[0] = 0xA5;
  uint16_t counter = 0;
  uint32_t t = micros();
  while (true) {
    while ((int32_t)(micros() - t) < 0) {}
    t += STREAM_PERIOD_US;
    if ((int32_t)(micros() - t) > (int32_t)(5 * STREAM_PERIOD_US)) t = micros();   // resync if we fell behind
    if (Serial.available() && Serial.read() == 'x') break;
    pkt[1] = (digitalRead(BTN_PIN) == LOW) ? 1 : 0;
    pkt[2] = counter & 0xFF;
    pkt[3] = counter >> 8;
    counter++;                                  // a gap in the counter = a failed read
    if (readBurst(pkt + 4)) Serial.write(pkt, 18);
  }
  Serial.println(F("# STREAM END"));
}

// ======================================================================
// Setup / loop
// ======================================================================
void printHelp() {
  Serial.println(F("# swing_lab commands: h=help  n=static noise test  r=raw stream (x stops)"));
  Serial.println(F("# Swing mode: press the button, hold still, LED solid = armed, then swing."));
}

void setup() {
  Serial.begin(250000);
  pinMode(BTN_PIN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
  Wire.begin();
  Wire.setClock(400000);           // keep 400 kHz: at 100 kHz one burst read takes ~1.6 ms
  Wire.setWireTimeout(WIRE_TIMEOUT_US, true);   // a stuck bus resets instead of freezing the Uno

  writeReg(0x6B, 0x01);            // wake, clock from gyro PLL
  delay(100);
  writeReg(0x1A, DLPF_CFG);        // digital low-pass filter
  writeReg(0x19, 0x00);            // sample-rate divider 0
  writeReg(0x1B, 0x18);            // gyro +/-2000 dps
  writeReg(0x1C, 0x18);            // accel +/-16 g
  delay(50);

  uint8_t who = readReg(0x75);
  Serial.print(F("# WHO_AM_I=0x")); Serial.println(who, HEX);   // 0x68 expected
  if (who == 0xFF) {
    Serial.println(F("# Cannot talk to the sensor - check SDA/SCL/power."));
    while (1) { digitalWrite(LED_PIN, !digitalRead(LED_PIN)); delay(150); }
  }
  printHelp();
}

void loop() {
  if (state == ST_IDLE) {
    digitalWrite(LED_PIN, LOW);
    while (Serial.available()) {
      char c = Serial.read();
      if (c == 'n') runStaticTest();
      else if (c == 'r') runStream();
      else if (c == 'h') printHelp();
    }
    if (buttonEdge()) {
      state = ST_SETTLE;
      stateStartMs = millis();
      Serial.println(F("# Hold still..."));
    }
    return;
  }

  if (state == ST_SETTLE) {
    digitalWrite(LED_PIN, (millis() / 100) & 1);
    if (millis() - stateStartMs >= SETTLE_MS) {
      if (doCalibration()) {
        clearCaptureState();
        nextTick = micros() + SAMPLE_US;
        digitalWrite(LED_PIN, HIGH);
        state = ST_ARMED;
        Serial.println(F("# ARMED - swing when ready."));
      } else {
        state = ST_IDLE;
      }
    }
    return;
  }

  // ST_ARMED
  if ((int32_t)(micros() - nextTick) > 0) overruns++;   // loop body took longer than 1 ms
  while ((int32_t)(micros() - nextTick) < 0) {}
  nextTick += SAMPLE_US;
  bool done = armedStep();

  if (buttonEdge()) {
    Serial.println(F("# Cancelled."));
    Serial.print(F("# i2c_read_failures: ")); Serial.println(i2cFails);
    Serial.print(F("# timing_overruns: ")); Serial.println(overruns);
    state = ST_IDLE;
  } else if (done) {
    reportSwing();
    Serial.println(F("# Press the button to arm again."));
    state = ST_IDLE;
  } else if (tick > ARM_TIMEOUT_MS) {
    Serial.println(F("# Timed out - no swing detected. Press the button to arm again."));
    state = ST_IDLE;
  }
}
