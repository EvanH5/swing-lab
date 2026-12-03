# swing_lab_v2 (prototype v2.0 firmware)

Firmware for the club's own electronics: a **Seeed XIAO nRF52840** with an **ST LSM6DSV320X**
(STEVAL-MKI251A adapter) on **SPI at 8 MHz**, a 150 mAh LiPo, a button up the shaft (D0) and a
3 mm RGB status LED on the head (D4/D5/D6). Version **0.5.9**.

**Status: bench testing.** This firmware runs on a breadboard version of the board, powered over USB. The
battery is not wired yet, the board is not in a club head yet, and the club-angle and speed measurements have
only been tested on simulated swings and hand swings of the breadboard, not real golf swings. Bench tests done
so far: bring-up, sensor self-test, static tests, calibration, gyro check, button and LED, hand swings and
Bluetooth. Still to do: power cut during a save, battery, sleep current, then the build into a club.

## What the board does
1. **Arm.** Button press (or Bluetooth ARM, or `a` over USB) → "hold still" for 1.5 s + a 0.5 s
   still check (gyro bias and address gravity are measured here) → LED solid green = armed.
   The sensor is powered only while arming or armed.
2. **Sample.** Gyro (±4000 °/s), low-g accel (±16 g) and high-g accel (±320 g) all at 1.92 kHz,
   batched with timestamps in the sensor's 1.5 KB FIFO. A watermark interrupt (64 words, about every
   8 ms) has the board drain the FIFO into a **3.5 s capture ring** (135 KB).
3. **Detect.** The v1 detector runs on the stream: bias removal → 3-point median → rotation-rate
   magnitude → smoothing → the largest value every 5 ms. A swing triggers above 600 °/s and ends after
   the peak.
4. **Analyse** straight from the ring (no copies): takeaway (< 20 °/s working back from the top),
   top of the swing (valley in the rate and rotation reversal at 1 ms), impact (the one-sample jump in
   the high-g magnitude, > 40 g = ball, otherwise air), tempo, speed and health counters. Timestamps
   are corrected with the sensor's `INTERNAL_FREQ_FINE` and checked against the board's crystal for
   every swing (`v2_clock_check_ppm`). The stored accelerometer calibration is applied.
5. **Store and send.** The trimmed swing (1 s before takeaway to 300 ms after the peak, every channel)
   is written to the 2 MB QSPI flash as a record in a circular log (about 15 swings, power-cut safe,
   kept until the Mac or phone acknowledges it), printed over USB, and sent over Bluetooth in chunks
   sized to the connection's MTU (about 28 KB/s).
6. **Sleep.** No power switch: the board goes into nRF52840 System OFF after 10 min idle on battery,
   when the Mac/phone program closes, 2 min after its connection is lost, or on an empty battery;
   never on USB power or mid-swing. The button wakes it.

**Sensor reset recovery (0.5.8–0.5.9).** On the breadboard a jolt could reset the sensor (settings
gone, WHO_AM_I still answering). If no FIFO row arrives for 15 ms the board checks the sensor,
restarts it (~35 ms), carries the swing's timeline across the gap and keeps the swing
(`v2_sensor_resets`). The first 25 ms after a restart are dropped, because the gyro rings on start-up.

## Layout
| Path | What |
|---|---|
| `swing_lab_v2.ino` | Board app: swing loop, USB commands, Bluetooth, sleep, LED |
| `src/swingcore/` | Hardware-independent swing logic in plain C++ (no Arduino headers): `detector`, `tempo`, `phases`, `orient` (quaternions), `v2swing` (impact, speeds, club angles), `capture` (ring), `report`, `record`, `store` (flash log), `link` (Bluetooth protocol), `settings`, `power`, `swingloop` (arming state machine), `sleep`, `accelcal` |
| `src/sensor/` | LSM6DSV320X driver over an abstract register bus + FIFO parser (registers checked against datasheet DS14623 Rev 3) |
| `src/hw/` | Board glue: SPI bus, pin map, QSPI flash, Bluefruit Bluetooth service, battery and LED |

## USB commands
`a` arm/cancel · `n` / `N` still test 20 s / 5 min · `x` sensor self-test · `K` / `k` accel calibration
run / show · `S` dry run with a synthetic swing · `l` list stored swings · `b` battery · `c` LED test ·
`z` sleep now · `h` help

## Bluetooth
Service `6a4e0001-8f3b-4c2a-9d7e-5b1c2f3a4d50` (advertises as *GPP Club*): Info, Status, Control
and Data characteristics. Commands: list, get, resend, ack, set time, settings, arm, cancel,
erase, sleep. Clients: `logger/ble_logger.py` (Mac) and the Swing Lab app.

## Build
```sh
arduino-cli compile --fqbn Seeeduino:nrf52:xiaonRF52840 firmware/swing_lab_v2
```
About 207 KB flash and 188 KB RAM (of which 135 KB is the capture ring).
