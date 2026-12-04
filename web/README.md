# Swing Lab (website)

A local website for recording, replaying and checking swings from the club. Python 3 standard
library server (`server.py`, bound to 127.0.0.1) plus a plain JavaScript front end (`static/`,
no frameworks; three.js is bundled for the 3D replay). Works offline.

**Status:**
- **v1:** used to record the v1 sessions on the club (physical tests) and replays every recorded session.
- **v2.0 bench board over USB:** recorded the board and showed its swings (bench test).
- **v2.0 over Bluetooth from the website:** not tested yet with the real board. (Bluetooth transfer from the
  board to the Mac has been bench-tested with `logger/ble_logger.py` on its own.)
- **Live video and phone pages:** not tried with a real iPhone yet.
- **v2 measurements** are shown as estimates; they have only been tested on simulated swings and are not checked
  against a radar or launch monitor.
- **Automatic video picks:** compared with hand picks on 18 v1 clips (video comparison).

```sh
pip3 install -r ../logger/requirements.txt   # pyserial (USB), bleak (Bluetooth)
python3 web/server.py                        # opens http://127.0.0.1:8765
```

## Two modes
**Player** (for practice)
- **Today:** start a session, live view while recording, each swing appears as soon as the club reports it.
- **Swings:** practice days, swings numbered through the day, each with tempo ratio, backswing and
  downswing times and a camera icon when it has video.
- **Swing page:** the video or a 3D replay (the real CAD club head, driven by the gyro), a thin
  rotation-rate curve synced to it, a verdict against the goals and one measurement-based tip.
- **Progress** and **Compare** (overlay up to 8 swings, lined up at the peak, top or takeaway).

**Lab** (for testing the sensor)
- **Record** over USB or Bluetooth, raw 1 kHz captures, still tests and the sensor self-test.
- **Video vs sensor:** each filmed swing scored against the project's measurable goals
  (tempo ratio ±4% average / ±8% every swing; backswing and downswing ±10 / ±25 ms).
  Note: this page currently checks the average goal against the *signed* average error, while the
  engineering notebook judges it by the mean absolute error, which is stricter.
- **Import video:** 240 fps iPhone clips matched to their swing by filming time.
- **Sensor health:** gyro and accel headroom against full scale, clipping, bus failures, FIFO overruns,
  sensor restarts, battery.

## Video sync (`static/vsync.js`)
Runs in the browser. A coarse pass gives an image-motion curve; the sensor's rate curve is slid along
it to find where the swing is; then dense passes find **impact** (the clubhead sweeping through its
address spot), **takeaway** (the clubhead end leaving its address position) and **top** (the slowest
stretch above the hands) from the video alone. Real time comes from each frame's timestamp, so clips
that drop frames stay in time. Compared with 18 hand-picked v1 clips: impact within 4 ms (median),
tempo ratio within 4.1% (median), 8.6% at worst.

## Live video and the phone
- One clip per swing from any camera on the Mac, started by the club's "hold still" line and
  stopped 1.5 s after the report, with a frame-time log for syncing.
- **Phone access:** a paired phone gets the whole site over HTTPS on the local network
  (`certs.py` makes a local certificate authority; `phonelink.py` handles 6-digit pairing).

## Files
| File | What |
|---|---|
| `server.py` | HTTP server and JSON API: sessions, swings, raw captures, video, recording |
| `blerec.py` | Records a session over Bluetooth through `logger/ble_logger.py` |
| `orient.py` | Integrates the v2 gyro into quaternions for the 3D replay |
| `headmodel.py` | Loads the club head CAD model for the replay |
| `mediatimes.py`, `movmeta.py` | Frame times and filming time from MP4 / WebM / MOV files, no ffmpeg |
| `importer.py` | Video inbox for 240 fps clips |
| `certs.py`, `phonelink.py` | Local HTTPS and phone pairing |
| `static/` | The page: `index.html`, `main.js`, pages, UI parts, replay, video sync |
