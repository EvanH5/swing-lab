# swing_lab_v2 tests

These tests run the v2 firmware's own code on a computer, with **no board attached**. The swing logic in
`src/swingcore/` has no Arduino code in it, so the same code that runs on the board can be fed recorded swings,
simulated swings and fake hardware here.

```sh
make -C firmware/swing_lab_v2/test test     # builds everything (g++, make) and runs run_tests.py (Python 3)
```
The run ends with `RESULT: PASS` or `RESULT: FAIL` and writes `data/processed/v2_host_tests/summary.txt`.

**What passing establishes, and what it doesn't.** Passing shows that the firmware code (version 0.5.9 in this
repository) gives the expected answers on recorded data, on simulated swings and against fake versions of the
sensor, flash and Bluetooth link. It does **not** show that the physical board does the same: that is what the
bench tests are for (listed below), and none of these tests involve a real golf swing on an integrated club.

## What each section tests
| Section (as printed by `run_tests.py`) | Type | What it checks |
|---|---|---|
| Logged profiles | Replay test | Every logged v1 swing profile in `data/raw/` run through the ported v1 detector and tempo search; must match what the Arduino logged |
| Raw 1 kHz captures, swing phases from the raw captures | Replay test; 3 swings also a video comparison | The v1 raw captures run through the full swing-mode pipeline; the 3 filmed ones scored against the hand-picked video moments |
| Swing simulator | Software test | Simulated swings with known answers through the detector and tempo search |
| LSM6DSV320X driver + FIFO parser | Software test | The driver against a fake sensor: settings written (register values checked against datasheet DS14623 Rev 3), error handling, a FIFO round trip with nothing lost |
| v2 measurements on simulated swings | Software test | Alignment, address loft and lie, impact, orientation and speed against the simulator's known values |
| Raw swing capture in RAM | Software test | Which part of the swing the 3.5 s capture ring keeps |
| USB report through `session_logger.py` | Software test | Two simulated swings through the report format and the Mac logger |
| Low-g accel calibration fit | Software test | The board's C++ calibration fit against `analysis/accel_calibration.py` |
| Stored swing record + Bluetooth chunks | Software test | The board's record format read back by `logger/swing_record.py` |
| Swing store, settings, calibration, battery %, LED codes | Software test | The store on a fake 2 MB flash, including power cuts in the middle of a save |
| Bluetooth logger | Software test | `logger/ble_logger.py` against `board_sim` (the real protocol and store behind a pipe, no radio) |
| Swing loop on the board | Software test | The board's arming state machine, still check, timeouts, sleep rules and sensor-reset recovery, with simulated swings fed through a fake sensor |
| Bench recordings | Replay test of physical bench data | Still tests and the calibration recorded on the real bench board (`data/raw/2026-11-26_bench_04` to `_08`) replayed through the logger and the calibration code |

| File | What it is |
|---|---|
| `run_tests.py` | Runs every section and prints the summary |
| `replay_cli.cpp`, `v2_cli.cpp` | Replay of logged swings, and simulated v2 swings through the full v2 analysis |
| `driver_test.cpp`, `capture_test.cpp`, `accelcal_cli.cpp`, `store_test.cpp`, `board_test.cpp` | The driver, capture ring, calibration, store and board-process tests |
| `board_sim.cpp` | A simulated club (real protocol and store, no radio) for the Mac logger and the phone app |
| `sim/swing_sim.py` | Swing simulator: builds a swing with known tempo, speed and angles, in the v1 or v2 raw format |

## Tests that need the physical board (bench tests)
These were run by hand on the breadboard prototype with firmware 0.3.x to 0.5.9 (notebook entries 13 to 15), not
by this test suite: 1 power and upload, 2 sensor ID and settings read-back, 3 sensor self-test, 4 and 5 still tests
and timing, 6 accelerometer calibration, 7 gyro two-turn check, 8 button and LED, 9 hand swings, 11 Bluetooth to a
Mac. Still to do: 10 swings kept after a real power cut, 12 battery and charging (battery not connected yet),
13 sleep current and wake, and the rest of 14 (recording from the website over Bluetooth).

## Fault checks for firmware 0.6.0 (not in this repository)
Firmware 0.6.0 and its fault-injection tests (`fault_test.cpp` and two fake-hardware headers) are in the private
development repository, on a development branch. There are **34 fault checks**, all software tests run on a Mac
against a fake sensor, a fake flash that can lose power at any byte and a fake Bluetooth link. All 34 pass. They
cover:
- **Power cuts while saving** (8 checks): at every byte of a small swing's save (1,232 cuts), at 202 points of a
  119 KB save with the flash full, during an acknowledgement and a settings save, while a long swing overwrites
  older ones, half-erased bits, reading a 0.5.x settings copy, overwriting unsent swings, and a swing overwritten
  mid-transfer. They establish that a cut swing is either whole or counted as lost, and older swings are kept.
- **Sensor faults during a swing** (12 checks): sensor resets at address, backswing, top, downswing and impact on
  simulated ball and air swings, FIFO overruns, junk SPI reads and a flipped timestamp bit, a power dip at impact,
  and gaps over 65.5 ms in the capture ring. They establish that the swing keeps every row at its true time and
  that a result next to a gap is flagged as uncertain.
- **Bluetooth faults** (11 checks): a disconnect at every chunk, chunks out of order or repeated, a lost
  acknowledgement, the MTU changing, requests while the sensor runs, and the Mac logger reading the new status and
  record format. They establish that a swing arrives byte-identical or is fetched again.
- **Battery reading faults** (3 checks): noise and load dips, stuck readings at 0 V or full scale, and the status
  bytes that report them. They establish that a bad reading never puts the board to sleep.

None of the 34 checks has been run on the physical board; 0.6.0 has not been uploaded to it yet.
