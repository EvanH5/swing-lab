# Analysis scripts

The Python scripts behind the results in the engineering notebook. They read the logged data in
`data/raw/` (never edited) and the video frame picks in `data/video/`, and write to `data/processed/`.
Run them from the repository root, for example `python3 analysis/threshold_sweep.py`. The slow-motion
videos are not in this repository, so the scripts that read a video only show how the frame picks in
`data/video/` were made.

**Prototype v1: calibration and tempo**

| Script | Notebook step | What it does |
|---|---|---|
| `accel_calibration.py` | Step 3 | Fits the v1 accelerometer's offset and scale per axis from the bench static tests and writes `data/processed/accel_calibration.json` |
| `tempo_replay.py` | Step 4 | Replays the sketch's tempo search (old and new top-of-swing rule) on logged swings, to check a change against old data. Example: `python3 analysis/tempo_replay.py 2026-10-28_approachwedge_02` |
| `swing_set.py` | Steps 5–7 | Combines the sessions of one outing (split by USB drops) into one numbered table: health, clipping, tempo, address loft and roll, and video vs sketch tempo |
| `tempo_consistency.py` | Step 7 | Re-times each swing's takeaway at several thresholds to see whether the spread in tempo comes from the rule or from the swings |
| `threshold_sweep.py` | Step 7 | Replays the takeaway rule at 5–40 °/s on the filmed swings and scores each threshold against the video and the goals |
| `video_tempo_compare.py` | Step 7 | Sketch vs the video frame picks: lines each video up at impact and scores the backswing, downswing and ratio against the goals (tempo ratio ±4 % average / ±8 % every swing; ±10 / ±25 ms). Needs ffprobe |
| `raw_tempo.py` | Step 8 | Runs the sketch's swing-mode method on a raw 1 kHz capture. Example: `python3 analysis/raw_tempo.py "Raw 8"` |

**Picking events from the slow-motion videos** (need the video files and opencv)

| Script | What it does |
|---|---|
| `video_frames.py`, `frame_sheet.py` | Numbered sheets of video frames with their real times, for picking takeaway, top and impact by eye |
| `head_takeaway.py` | Takeaway: the first lasting change in a box over the club head |
| `head_track_takeaway.py` | Takeaway in daylight: tracks the club head from address; takeaway is the first move over about 5 mm that keeps growing |
| `shaft_top.py` | Top of the swing from the shaft angle (found from the board's green LED) |
| `sky_top.py` | Top of the swing in daylight: the club head at its furthest point back against the sky |

**Speed and prototype v2.0**

| Script | Notebook step | What it does |
|---|---|---|
| `video_hand_speed.py` | Step 9 | Tracks the Arduino's LED at the grip through impact to get the grip speed. Writes `data/processed/step9/hand_speed.csv` |
| `speed_estimate.py` | Step 9 | Club head speed = grip speed + rotation rate across the shaft × grip-to-head length. The length (0.63 m) and lie (64°) are assumed until the club is measured. Writes `data/processed/step9/`. Needs numpy |
| `score_v2.py` | v2.0 | Scores v2 measurements against reference sessions (radar, angle gauge, launch monitor, video) once they are recorded, and reports which ones meet the goals |

Rows in a swing profile with a rate above 3500 °/s are skipped by the scripts: that is more than the v1 gyro can read, so they are serial glitches. The raw files are left as they were logged.
