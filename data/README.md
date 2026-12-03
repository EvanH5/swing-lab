# Data

Every session logged so far, exactly as it was recorded, plus the video frame picks and the processed results
used in the engineering notebook. Nothing in `raw/` is ever edited; label fixes are in `session_corrections.csv`.

| Folder / file | What it holds |
|---|---|
| `raw/<date>_<club>_<NN>/` | One recording session (v1 swings on the approach wedge, and the v2.0 bench sessions named `bench`) |
| `raw/Raw *.csv` | Prototype v1 raw captures (step 8): every axis at 1,000 samples per second |
| `session_corrections.csv` | Fixes to session labels (for example a club name typed wrong), applied by the scripts instead of editing the raw files |
| `video/video_tempo.csv` | Takeaway, top and impact picked by hand from the 240 fps videos (frame numbers and real times) |
| `video/raw_video.csv` | The same for the three filmed raw captures |
| `video/auto_video.csv` | The Swing Lab website's automatic video picks |
| `processed/` | Results of the analysis scripts: calibration values, combined swing sets, the video comparison, and the step 8 and step 9 results |

**Inside a session folder**

| File | What it holds |
|---|---|
| `session.json` | Club, notes, start and end time, and counts |
| `swings.csv` | One row per swing: tempo (takeaway, top and peak times, ratio), peak rotation rate, gyro offset, gravity at address, clipping and health counters; v2 swings also have the `v2_` columns (1 ms events, impact, sensor restarts, clock check) |
| `swing_NN.csv` | The swing's rotation-rate profile, 200 samples per second (`t_ms, rate_dps`) |
| `raw_NN.csv` | v2 only: every sample of the swing at 1,920 per second (time, gyro, low-g and high-g accelerometer, in sensor counts; the header gives the scales) |
| `statics.csv`, `static_NN.csv` | Static tests: gyro offset, noise and drift, accelerometer means, temperature, and the 2 second windows |
| `serial.log` | Everything the board sent during the session |

Units: degrees per second for the gyro, g for the accelerometer, ms for times.
