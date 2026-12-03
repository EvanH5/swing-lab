"""Takeaway from video: the moment the clubhead first visibly leaves its address spot.

Finds the board's green LED (grip end) at address, the shaft as the brightest ray pointing
down from it, and the clubhead as the darkest spot near the shaft's far end. Then compares a
small patch around the clubhead with the address frames: takeaway = first frame where the
difference rises above the address noise and stays there (3 frames).

    python3 analysis/head_takeaway.py VIDEO SPEED [MAX_MS]   (add -v for the trace, -img for a check sheet)
"""
import subprocess, sys
import cv2, numpy as np
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from shaft_top import ts, led


def find_head(f, p):
    """Shaft = brightest thin ray pointing down from the LED (checked 120-380 px, above the
    shoes); returns its angle and a point on the lower shaft 400 px from the LED."""
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(float)
    h, w = g.shape
    best = None
    rs = np.arange(120, 380, 2)
    for a in np.arange(240, 300, 0.25):
        t = np.radians(a)
        xs = (p[0] + rs * np.cos(t)).astype(int); ys = (p[1] - rs * np.sin(t)).astype(int)
        k = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        if k.sum() < len(rs) * 0.8:
            continue
        v = g[ys[k], xs[k]].mean()
        side = []
        for da in (-1.5, 1.5):
            t2 = np.radians(a + da)
            x2 = (p[0] + rs * np.cos(t2)).astype(int); y2 = (p[1] - rs * np.sin(t2)).astype(int)
            k2 = (x2 >= 0) & (x2 < w) & (y2 >= 0) & (y2 < h)
            side.append(g[y2[k2], x2[k2]].mean())
        c = v - max(side)                # shaft = brighter than both sides
        if best is None or c > best[1]:
            best = (a, c)
    t = np.radians(best[0])
    r = 400
    return best[0], (int(p[0] + r * np.cos(t)), int(p[1] - r * np.sin(t))), r


def main(video, speed, max_ms=None, near_ms=None):
    ms = ts(video, speed)
    cap = cv2.VideoCapture(video)
    ok, f0 = cap.read()
    p = led(f0)
    i = 1
    while p is None:
        ok, f0 = cap.read(); p = led(f0); i += 1
    # box over the lower shaft and clubhead: below the hands, down to the mat
    X0, X1 = int(p[0]) - 260, int(p[0]) + 140
    Y0, Y1 = int(p[1]) + 230, min(f0.shape[0], int(p[1]) + 600)
    gray = lambda fr: cv2.GaussianBlur(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), (5, 5), 0)[Y0:Y1, X0:X1].astype(float)
    refs = []
    frames = []
    cap = cv2.VideoCapture(video)
    k = 0
    patches = {}
    while True:
        ok, f = cap.read()
        if not ok or (max_ms and ms[k] > max_ms):
            break
        pt = gray(f)
        frames.append(pt)
        patches[k] = cv2.resize(f[Y0:Y1, X0:X1], None, fx=0.25, fy=0.25)
        k += 1
    # address reference: frames 450-150 ms before the expected takeaway (near_ms, e.g. the
    # sensor's); falls back to the first frames of the clip when the clip starts later
    t = np.array(ms[:len(frames)])
    if near_ms is not None:
        rw = [j for j in range(len(frames)) if near_ms - 450 <= t[j] <= near_ms - 150]
    else:
        rw = list(range(10))
    if len(rw) < 5:
        rw = list(range(min(5, len(frames))))
    ref = np.median([frames[j] for j in rw], axis=0)
    d = np.array([100 * (np.abs(fr - ref) > 18).mean() for fr in frames])   # % of box pixels changed
    noise = d[rw]
    start = rw[-1] + 1
    thr = noise.mean() + 4 * noise.std() + 0.3
    tk = next(j for j in range(start, len(d) - 3) if (d[j:j + 3] > thr).all())
    print(f"takeaway {ms[tk]:.0f} ms (frame {tk}); box x {X0}-{X1} y {Y0}-{Y1}; "
          f"address noise {noise.mean():.2f}+-{noise.std():.2f} %, threshold {thr:.2f} %, reference {t[rw[0]]:.0f}-{t[rw[-1]]:.0f} ms ({len(rw)} frames)")
    if "-v" in sys.argv:
        print(" ".join(f"{ms[j]:.0f}:{d[j]:.1f}" for j in range(max(0, tk - 30), min(len(d), tk + 15))))
    if "-img" in sys.argv:
        sel = list(range(tk - 12, tk + 4))
        tiles = []
        for j in sel:
            c = patches[j].copy()
            cv2.putText(c, f"{ms[j]:.0f}", (2, c.shape[0] - 4), 0, 0.33, (0, 255, 255), 1)
            if j == tk:
                cv2.rectangle(c, (0, 0), (c.shape[1] - 1, c.shape[0] - 1), (0, 0, 255), 2)
            tiles.append(c)
        out = f"data/processed/{video.rsplit('/', 1)[-1][:-4]}_takeaway.jpg"
        cv2.imwrite(out, np.vstack([np.hstack(tiles[:8]), np.hstack(tiles[8:])]))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    main(a[0], float(a[1]), float(a[2]) if len(a) > 2 else None, float(a[3]) if len(a) > 3 else None)
