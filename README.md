# Swing Lab

Swing Lab is a project to build a golf club that measures its own swing. The goal is a motion sensor and
a small Bluetooth microcontroller inside a 3D-printed club head, armed by a push button on the shaft. The
club would measure **tempo** (backswing : downswing), **club head speed**, **face angle at impact** and
**loft / lie at address**, and send each swing to a website on a Mac and to a phone app, where it is
compared against measurable accuracy goals.

**That club is not finished.** This repository holds the project's software and data as they stand now:
a completed proof of concept (version 1) and the firmware and software for a physical bench prototype
(version 2.0). The status below says exactly what has been tested, where and how.

## Project status

### Version 1: completed proof of concept
- **Hardware:** Arduino Uno R3 with a GY-521 (MPU-6050) taped to the face of an approach wedge, wired down the
  shaft and tethered to a laptop over USB.
- **Scope:** sensor data collection, calibration, swing testing, tempo analysis, and comparison against
  measurements taken from 240 fps video.
- **Results:** tempo found on the club during physical swing tests; against hand-picked video moments, the tempo
  ratio's mean absolute error was 4.26% (10 swings) and 5.00% (6 swings), against a ±4% goal. These are
  preliminary results from a small number of practice swings.
- v1 is **not** a complete swing measurement product: it has no battery, no wireless link and no enclosure, and
  it only measured tempo against a reference (speed is an unchecked estimate).

### Version 2.0: physical bench prototype
- **Hardware:** Seeed XIAO nRF52840 and an ST LSM6DSV320X sensor (on its STEVAL-MKI251A adapter), RGB LED and
  button, wired on a breadboard.
- **Power:** USB only. The 150 mAh battery is **not connected**.
- **Physical integration:** the board is **not installed in a club head**, and there is no finished enclosure or
  custom circuit board.
- **Firmware:** version **0.5.9** is loaded on the physical board (it is the version in this repository).
  Version 0.6.0 has passed software tests on a Mac but has **not been uploaded** to the board; it is only in the
  private development repository.
- **Swing validation:** v2.0 has **not** had integrated swing testing on a club. Its swing tests so far are a
  synthetic swing fed through the board's real swing loop, hand swings of the breadboard, and replays of v1 data
  in software.

### Status of each component
| Component | Status | Verification so far |
|---|---|---|
| v1 firmware (`firmware/swing_lab/`) | Completed proof of concept | Physical hardware tests on the club, tethered over USB |
| v2 firmware (`firmware/swing_lab_v2/`) | Bench prototype (0.5.9) | Bench tests on the breadboard: sensor bring-up, self-test, still tests, calibration, gyro check, button and LED, swing loop with a synthetic swing and hand swings, sensor-reset recovery. Software and replay tests on a Mac (see the [test README](firmware/swing_lab_v2/test/)). Sleep and wake are loaded but not bench-tested; a real power cut and the battery are not tested |
| Bluetooth | Incomplete | Bench test with the real radio from the board to a Mac (`logger/ble_logger.py`): 7 stored swings downloaded, identical to the USB copies. Board-to-phone transfer has **not** been tested |
| Swing Lab website (`web/`) | Used with v1; incomplete with v2.0 | Used to record v1 sessions on the club. Recorded the v2.0 bench board over USB (bench test). Recording the v2.0 board over Bluetooth from the website is not tested yet |
| Swing Lab app (`app/swing_lab_app/`) | Early | Software tests on a Mac against a simulated club only. Not run on a phone or with the real board |
| Loggers (`logger/`) | In use | USB logging used in every v1 and v2.0 session; Bluetooth logging bench-tested with the v2.0 board |

### Test labels used in this repository
**Physical hardware test:** on the real electronic parts. **Bench test:** a physical test with the board outside
the club. **Software test:** on a computer, no hardware needed. **Replay test:** previously recorded data run
through the code, not a new swing. **Video comparison:** measurements compared with moments picked by hand from
video. **Planned:** not built or tested yet. **Incomplete:** partly built or tested, goal not reached yet.

## What's in this repository
Five software components, plus their tests, the analysis scripts behind the engineering notebook's results and
the logged data they use. The engineering notebook and the slow-motion videos are kept separately (every frame
pick taken from the videos is in `data/video/`).

| Folder | What it is | Runs on |
|---|---|---|
| [`firmware/swing_lab/`](firmware/swing_lab/) | **v1 firmware**: the proof-of-concept sketch | Arduino Uno R3 + GY-521, tethered over USB |
| [`firmware/swing_lab_v2/`](firmware/swing_lab_v2/) | **v2 firmware** (0.5.9) | Seeed XIAO nRF52840 + LSM6DSV320X (bench prototype, USB power) |
| [`web/`](web/) | **Swing Lab website**: records, replays and scores swings | Mac (Python 3 server + browser) |
| [`app/swing_lab_app/`](app/swing_lab_app/) | **Swing Lab app**: talks to the v2 club over Bluetooth | iPhone and Android (Flutter); not yet run on a phone |
| [`logger/`](logger/) | **Loggers**: the USB and Bluetooth recorders the website uses | Mac |
| [`firmware/swing_lab_v2/test/`](firmware/swing_lab_v2/test/) | Software and replay tests of the v2 firmware | Any computer with a C++ compiler and Python 3 |
| [`analysis/`](analysis/) | Python scripts behind the notebook's results | Python 3 |
| [`data/`](data/) | `raw/`: every logged session as recorded; `video/`: frame picks; `processed/`: results | — |
| [`tools/`](tools/) | `session_corrections.py`: applies the label fixes in `data/session_corrections.csv`; used by the website and analysis scripts | Python 3 |
| [`docs/images/`](docs/images/) | Photos of the prototypes and diagrams used below | — |

## Photos and diagrams
| | |
|---|---|
| ![v1 on the club](docs/images/v1_prototype_on_club.jpg) | ![v2.0 bench prototype](docs/images/v2_bench_prototype.jpg) |
| **Photo, physical prototype v1:** the Uno in a printed cradle at the grip, wires down the shaft, GY-521 on the approach wedge's face | **Photo, physical bench prototype v2.0:** the XIAO nRF52840 (right, on USB-C), the LSM6DSV320X adapter and the RGB LED on a breadboard. Not in a club; no battery |
| ![v2.0 breadboard layout](docs/images/v2_breadboard_layout.png) | ![v2.0 data pipeline](docs/images/v2_data_pipeline.png) |
| **Diagram, wiring of the v2.0 bench breadboard** as built | **Conceptual diagram, v2.0 data pipeline** as designed. On the bench prototype the steps up to the flash store and the USB and Bluetooth transfer to a Mac have been bench-tested; the phone path has only been software-tested |

There are no screenshots of the website or the app here yet. Website screenshots can be added from real
sessions; app screenshots should wait until the app has run on a phone with the real board.

## Setup, running and testing
```sh
# v1 firmware: open firmware/swing_lab/swing_lab.ino in the Arduino IDE (board: Arduino Uno).
#   Needs the v1 hardware.

# v2 firmware: Seeed nRF52 core for arduino-cli, then compile (upload needs the XIAO on USB):
arduino-cli compile --fqbn Seeeduino:nrf52:xiaonRF52840 firmware/swing_lab_v2

# v2 software and replay tests (no hardware needed; g++, make, Python 3):
make -C firmware/swing_lab_v2/test test

# Analysis scripts (no hardware needed; some need numpy, matplotlib or opencv, see analysis/README.md):
python3 analysis/threshold_sweep.py

# Website (Python 3; pyserial for USB, bleak for Bluetooth). Recording needs a board;
# replaying the sessions in data/raw/ does not:
pip3 install -r logger/requirements.txt
python3 web/server.py            # opens http://127.0.0.1:8765

# App (Flutter; needs Xcode or Android Studio and a phone; not yet run on a real phone):
cd app/swing_lab_app && flutter create --platforms=ios,android . && flutter run
```

## Repository guide: where to find each part of the notebook
| Notebook part | Code | Data |
|---|---|---|
| Steps 1 to 9 (prototype v1) | `firmware/swing_lab/swing_lab.ino` | `data/raw/2026-10-*`, `data/raw/2026-11-0*` to `data/raw/2026-11-12_*` |
| Step 3 accelerometer calibration | `analysis/accel_calibration.py` | `data/processed/accel_calibration.json` |
| Step 4 tempo fix (v1.1) | `analysis/tempo_replay.py` | `data/raw/2026-10-28_*` |
| Step 7 tempo against video | `analysis/video_tempo_compare.py`, `analysis/threshold_sweep.py` | `data/video/video_tempo.csv`, `data/processed/video_tempo_compare.csv` |
| Step 8 raw data capture | `analysis/raw_tempo.py`, `logger/stream_logger.py` | `data/raw/Raw *.csv`, `data/processed/step8_video/` |
| Step 9 speed estimate | `analysis/speed_estimate.py`, `analysis/video_hand_speed.py` | `data/processed/step9/` |
| Step 11 Swing Lab website | `web/`, `logger/` | `data/video/auto_video.csv` |
| Steps 12 to 16 (prototype v2.0) | `firmware/swing_lab_v2/src/swingcore/`, `firmware/swing_lab_v2/src/sensor/`, `firmware/swing_lab_v2/src/hw/`, `firmware/swing_lab_v2/test/`, `app/swing_lab_app/` | `data/raw/2026-11-26_bench_*`, `data/raw/2026-11-27_bench_01` |

**Public snapshot and private history.** This repository is an organized snapshot. The full development history
(one commit per change, a Git tag per prototype version) is in a private repository. Firmware 0.6.0 (power-cut-safe
saving, the restart gap table, Bluetooth and battery fault handling) and its 34 fault checks are only there, on a
development branch, until 0.6.0 has been uploaded to the board and tested on it.

## How the pieces fit
```
 club electronics (v1: Uno + GY-521 on the club; v2.0: XIAO + LSM6DSV320X on a breadboard)
   │  USB serial (v1, v2.0)  or  Bluetooth LE (v2.0, bench-tested to a Mac)
   ▼
 logger/  ──►  data/raw/<session>/   (swings.csv, swing_NN.csv, raw_NN.csv)
   ▲                 │
   │                 ▼
 web/ Swing Lab  (record · replay · compare · video vs sensor · goals)
   ▲
   │  HTTPS phone link (paired; software-tested only)
 app/ Swing Lab app  (club over Bluetooth; software-tested with a simulated club only)
```

## Prototype versions
| Version | Hardware | Firmware |
|---|---|---|
| v1.0 | Arduino Uno R3 + GY-521 (MPU-6050, ±2000 °/s, ±16 g) on an approach wedge, USB to a laptop | `swing_lab` first build: 1 kHz sampling, tempo from rotation rate |
| v1.1 | Same | `swing_lab`: 25% valley rule for the top of the swing, I²C timeout + retry, health counters |
| v1.2 | Sensor re-seated, printed USB plug adapters | Same as v1.1 |
| v2.0 (bench prototype) | XIAO nRF52840 + LSM6DSV320X (±4000 °/s, ±16 g low-g, ±320 g high-g) over SPI on a breadboard; USB power only, battery not connected, not in a club head | `swing_lab_v2` 0.5.9 on the board; 0.6.0 software-tested only (private repository) |

## Use of AI
Most of the code, the analysis scripts and the documentation in this repository were written with Claude
(Anthropic's AI assistant), working from my requirements and design decisions. I built and tested the hardware,
ran the physical tests and picked the video reference points. The engineering notebook's Use of AI section
describes this in detail.

Author: Evan Hall
