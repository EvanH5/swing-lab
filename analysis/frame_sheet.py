"""Contact sheets from frames extracted to data/processed/frames/SwingN/ (%04d.jpg + ts.txt).

    python3 analysis/frame_sheet.py N FIRST LAST STEP X0 Y0 X1 Y1 [WIDTH]

Labels: red = frame index (0-based), yellow = real ms (timestamp / speed; speed 1 for an
original 240 fps clip, 4 for a 60 fps slow-mo export, read from SPEED below).
"""
import sys
from pathlib import Path
import cv2, numpy as np

ROOT = Path(__file__).resolve().parents[1]
FR = ROOT / "data/processed/frames"
SPEED = {2: 1}          # Swing2 is the original file; the other 2026-11-11 clips are 4x exports


def real_ms(n):
    sp = SPEED.get(n, 4)
    return [float(x) / sp * 1000 for x in open(FR / f"Swing{n}/ts.txt")]


def sheet(n, first, last, step, box, width=150, cols=8, out=None):
    ms = real_ms(n)
    imgs = []
    for i in range(first, min(last, len(ms) - 1) + 1, step):
        f = cv2.imread(str(FR / f"Swing{n}/{i + 1:04d}.jpg"))
        h, w = f.shape[:2]
        c = f[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]
        c = cv2.resize(c, None, fx=width / c.shape[1], fy=width / c.shape[1])
        cv2.putText(c, str(i), (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)
        cv2.putText(c, f"{ms[i]:.0f}", (2, c.shape[0] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 255), 1)
        imgs.append(c)
    blank = np.zeros_like(imgs[0])
    rows = [np.hstack(imgs[r:r + cols] + [blank] * (cols - len(imgs[r:r + cols]))) for r in range(0, len(imgs), cols)]
    out = out or ROOT / f"data/processed/sheet_S{n}_{first}-{last}.jpg"
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 72])
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    print(sheet(int(a[0]), int(a[1]), int(a[2]), int(a[3]), tuple(map(float, a[4:8])),
                int(a[8]) if len(a) > 8 else 150).name)
