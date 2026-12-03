# Swing Lab

A golf club that measures its own swing. A motion sensor and a small microcontroller sit inside a
3D-printed club head; a push button up the shaft arms a swing. The club measures **tempo**
(backswing : downswing), **club head speed**, **face angle at impact** and **loft / lie at address**,
and sends each swing to a Mac website and a phone app, where it can be replayed and compared
against measurable accuracy goals.

This repository holds the main programs of the project, the analysis scripts behind the engineering
notebook's results and the logged swing data they use. The engineering notebook and the slow-motion videos are
kept separately (every frame pick taken from the videos is in `data/video/`).

**Status:** prototype v1 (proof of concept) is finished. Prototype v2.0 is a bench prototype: the board,
sensor, button and LED run on a breadboard on USB power; the battery, custom circuit board and club head are
not built yet, and its measurements have not been checked on real swings. The firmware here is
`swing_lab_v2` 0.5.9, the version running on the bench board.

| Folder | Program | Runs on |
|---|---|---|
| [`firmware/swing_lab/`](firmware/swing_lab/) | **v1 firmware**: proof-of-concept sketch | Arduino Uno R3 + GY-521 (MPU-6050), tethered over USB |
| [`firmware/swing_lab_v2/`](firmware/swing_lab_v2/) | **v2 firmware**: the club's own firmware | Seeed XIAO nRF52840 + ST LSM6DSV320X, battery, Bluetooth |
| [`web/`](web/) | **Swing Lab website**: records, replays and scores swings | Mac (Python 3 server + browser), also opens on a paired phone |
| [`app/swing_lab_app/`](app/swing_lab_app/) | **Swing Lab app**: talks to the club over Bluetooth | iPhone and Android (Flutter) |
| [`logger/`](logger/) | Support code: the USB and Bluetooth recorders the website uses to talk to the club | Mac |
| [`firmware/swing_lab_v2/test/`](firmware/swing_lab_v2/test/) | Tests that run the v2 firmware's swing logic, sensor driver and storage on a Mac: replayed v1 swings, a swing simulator, fault injection | Mac (`make -C firmware/swing_lab_v2/test test`) |
| [`analysis/`](analysis/) | Python scripts behind the notebook's results: calibration, tempo replay, video comparison, speed model | Mac (Python 3) |
| [`data/`](data/) (see its README) | `raw/`: every logged session, as recorded; `video/`: hand and automatic frame picks from the 240 fps videos; `processed/`: results | — |

## Repository guide: where to find each part of the notebook
| Notebook part | Code | Data |
|---|---|---|
| Steps 1 to 9 (prototype v1) | `firmware/swing_lab/swing_lab.ino` | `data/raw/2026-10-*`, `data/raw/2026-11-01_*` to `2026-11-12_*` |
| Step 3 accelerometer calibration | `analysis/accel_calibration.py` | `data/processed/accel_calibration.json` |
| Step 4 tempo fix (v1.1) | `analysis/tempo_replay.py` | `data/raw/2026-10-28_*` |
| Step 7 tempo against video | `analysis/video_tempo_compare.py`, `analysis/threshold_sweep.py` | `data/video/video_tempo.csv`, `data/processed/video_tempo_compare.csv` |
| Step 8 raw data capture | `analysis/raw_tempo.py`, `logger/stream_logger.py` | `data/raw/Raw *.csv`, `data/processed/step8_video/` |
| Step 9 speed estimate | `analysis/speed_estimate.py`, `analysis/video_hand_speed.py` | `data/processed/step9/` |
| Step 11 Swing Lab website | `web/`, `logger/` | `data/video/auto_video.csv` |
| Steps 12 to 16 (prototype v2.0) | `firmware/swing_lab_v2/` (`src/swingcore/` swing logic, `src/sensor/` driver and FIFO, `src/hw/` SPI, flash, Bluetooth, power), its `test/` folder, `app/` | `data/raw/2026-11-26_bench_*`, `data/raw/2026-11-27_bench_01` |

The development history (one commit per change, a Git tag per prototype version) is kept in a private
repository; this repository is a snapshot of it. Firmware 0.6.0 (power-cut-safe storage and the restart gap
table, entry 16 of the notebook) is still on a development branch until it has been uploaded and tested on the board.

## How the pieces fit

```
 club (sensor + microcontroller)
   │  USB serial (v1, v2)  or  Bluetooth LE (v2)
   ▼
 logger/  ──►  data/raw/<session>/   (swings.csv, swing_NN.csv, raw_NN.csv)
   ▲                 │
   │                 ▼
 web/ Swing Lab  (record · replay · compare · video vs sensor · goals)
   ▲
   │  HTTPS phone link (paired)
 app/ Swing Lab app  (club over Bluetooth, swings kept on the phone, sync to the Mac)
```

## Prototype versions
| Version | Hardware | Firmware |
|---|---|---|
| v1.0 | Arduino Uno R3 + GY-521 (MPU-6050, ±2000 °/s, ±16 g) on an approach wedge, USB to a laptop | `swing_lab` first build: 1 kHz sampling, tempo from rotation rate |
| v1.1 | same | `swing_lab`: 25 % valley rule for the top of the swing, I²C timeout + retry, health counters |
| v1.2 | sensor re-seated, printed USB plug adapters | same as v1.1 |
| v2.0 (bench) | XIAO nRF52840 + LSM6DSV320X (±4000 °/s, ±16 g low-g, ±320 g high-g) over SPI on a breadboard, USB power (150 mAh LiPo not wired yet) | `swing_lab_v2` 0.5.9: swing loop on the board, flash swing store, Bluetooth, deep sleep |

## Quick start
```sh
# v1 firmware: open firmware/swing_lab/swing_lab.ino in the Arduino IDE (board: Arduino Uno)
# v2 firmware (Seeed nRF52 core):
arduino-cli compile --fqbn Seeeduino:nrf52:xiaonRF52840 firmware/swing_lab_v2
# website (Python 3; pyserial for USB, bleak for Bluetooth):
pip3 install -r logger/requirements.txt
python3 web/server.py            # opens http://127.0.0.1:8765
# app (Flutter):
cd app/swing_lab_app && flutter create --platforms=ios,android . && flutter run
```

Author: Evan Hall
