#!/usr/bin/env python3
"""Step 9: hand (grip) speed through impact from the face-on raw-capture videos.

Tracks the Uno's bright green LED at the bottom of the grip, frame by frame (HSV colour
mask, 900-1500 px rows), on the real time of each frame (RawStreamN_ts.txt / 4, because
the clips are 240 fps slow-mo exported 4x and drop ~30 % of frames).
Speed = straight-line fit of x and y over impact -25 ... +15 ms, in pixels per ms.

The scale is not needed here: speed_estimate.py turns pixels into metres with the club
itself (LED -> clubhead distance at address, ADDR below, picked by eye on the address
frame, full-resolution pixels of the rotated 1080x1920 frame).

    python3 analysis/video_hand_speed.py          -> data/processed/step9/hand_speed.csv
Needs opencv-python + numpy.
"""
import csv
from pathlib import Path
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
VID = ROOT / "data" / "video" / "2026-11-12_raw"
OUT = ROOT / "data" / "processed" / "step9"
# raw capture, clip, video impact (real ms, data/video/raw_video.csv), LED + clubhead at address (px)
CLIPS = [
    ("Raw 8", "RawStream1", 9366, (544, 1111), (485, 1550)),
    ("Raw 10", "RawStream2", 3875, (756, 1081), (700, 1520)),
    ("Raw 12", "RawStream3", 2547, (688, 1194), (635, 1640)),
]
SPEEDUP = 4.0
WIN = (-25, 15)


def track(clip, imp):
    ms = [float(x) / SPEEDUP * 1000 for x in open(VID / f"{clip}_ts.txt")]
    cap = cv2.VideoCapture(str(VID / f"{clip}.mov"))
    pts, prev, j = [], None, 0
    while j < len(ms) and ms[j] <= imp + 80:
        ok, f = cap.read()
        if not ok:
            break
        if ms[j] >= imp - 120:
            m = cv2.inRange(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), (35, 120, 170), (85, 255, 255))
            m[:900] = 0; m[1500:] = 0
            ys, xs = np.nonzero(m)
            if prev is not None and len(xs):
                keep = np.hypot(xs - prev[0], ys - prev[1]) < 120
                xs, ys = xs[keep], ys[keep]
            if len(xs) > 5:
                prev = (float(np.median(xs)), float(np.median(ys)))
                pts.append((ms[j],) + prev)
        j += 1
    return np.array(pts)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for raw, clip, imp, led, head in CLIPS:
        p = track(clip, imp)
        w = p[(p[:, 0] >= imp + WIN[0]) & (p[:, 0] <= imp + WIN[1])]
        vx = np.polyfit(w[:, 0], w[:, 1], 1)[0]
        vy = np.polyfit(w[:, 0], w[:, 2], 1)[0]
        lpx = float(np.hypot(head[0] - led[0], head[1] - led[1]))
        rows.append(dict(raw=raw, clip=clip, impact_ms=imp, frames=len(w), hand_px_per_ms=round(float(np.hypot(vx, vy)), 3),
                         vx=round(float(vx), 3), vy=round(float(vy), 3), led_to_head_px=round(lpx, 1)))
        print(f"{raw:7s} {clip}: LED {np.hypot(vx, vy):.2f} px/ms over {len(w)} frames, LED->head at address {lpx:.0f} px")
    with open(OUT / "hand_speed.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)


if __name__ == "__main__":
    main()
