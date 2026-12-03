"""Helper for picking takeaway / top / impact frames in a slow-mo swing video by eye.
(Whole-frame motion detection was tried on the 2026-11-01 videos and dropped: leaves and
camera shake swamp the club.)

    python3 analysis/video_frames.py sheet VIDEO FIRST LAST [STEP]
        Contact sheet of frames FIRST..LAST (every STEP-th, default 2), numbered,
        -> data/processed/<session>_swing_NN_f<FIRST>-<LAST>.jpg

Frame numbers are the displayed frames (what video_tempo.csv uses), counted from 0.
"""
import csv, sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed"


def tag(video):
    v = Path(video)
    return f"{v.parent.name}_{v.stem}"


def sheet(video, first, last, step=2, cols=6):
    want = set(range(first, last + 1, step))
    cap, imgs, i = cv2.VideoCapture(str(video)), [], 0
    while True:
        ok, f = cap.read()
        if not ok or i > last:
            break
        if i in want:
            f = cv2.resize(f, None, fx=320 / f.shape[1], fy=320 / f.shape[1])
            cv2.putText(f, str(i), (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
            imgs.append(f)
        i += 1
    if not imgs:
        print("no frames in that range")
        return
    h, w = imgs[0].shape[:2]
    blank = np.zeros_like(imgs[0])
    rows = [np.hstack(imgs[r:r + cols] + [blank] * (cols - len(imgs[r:r + cols]))) for r in range(0, len(imgs), cols)]
    OUT.mkdir(exist_ok=True)
    p = OUT / f"{tag(video)}_f{first}-{last}.jpg"
    cv2.imwrite(str(p), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(f"wrote {p.relative_to(ROOT)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 4 and a[0] == "sheet":
        sheet(a[1], int(a[2]), int(a[3]), int(a[4]) if len(a) > 4 else 2)
    else:
        print(__doc__)
