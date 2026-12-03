# swing_lab_v2 tests

Tests that run the v2 firmware's own code on a Mac, with no board attached. The swing logic in
`src/swingcore/` has no Arduino code in it, so the same code that runs on the club can be fed recorded
swings, simulated swings and fake hardware here.

```sh
make -C firmware/swing_lab_v2/test test     # builds everything and runs run_tests.py
```

| File | What it tests |
|---|---|
| `run_tests.py` | Runs every section below and prints a summary |
| `replay_cli.cpp` | Replays every logged v1 swing and raw capture through the ported detector and tempo search; the results must match what the Arduino logged and the Python analysis |
| `v2_cli.cpp` | Runs simulated v2 swings through the full v2 analysis (phases, impact, speed, loft, lie, face) and compares the answers to the simulator's known values |
| `driver_test.cpp` | The LSM6DSV320X driver and FIFO reader against a fake sensor: settings written, error handling, and a FIFO round trip with nothing lost |
| `capture_test.cpp` | The 3.5 s capture ring: which part of the swing is kept, and a ring that is too short is flagged |
| `accelcal_cli.cpp` | The on-board accelerometer calibration fit against the Python fit |
| `store_test.cpp` | The swing store on a fake 2 MB flash: filling it, losing the oldest swing, restarts, power cuts in the middle of a save, settings and battery level |
| `board_test.cpp` | The whole board process: arming, the still check, timeouts, sleep rules, sensor reset recovery, and simulated swings from the sensor's FIFO all the way to the saved record and the USB report |
| `board_sim.cpp` | A fake club (the real Bluetooth protocol and swing store behind a pipe) used to test the Mac's Bluetooth logger and the phone app |
| `sim/swing_sim.py` | Swing simulator: builds a swing (arm turn, wrist hinge, face rotation, optional ball strike) with known tempo, speed and angles, in the v1 or v2 raw format |

The first prototype's logged swings in `data/raw/` are the reference data for these tests.
