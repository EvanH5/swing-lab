"""Takeaway from a face-on video by tracking the clubhead itself: normalized template
matching (robust to light changes and blowing leaves) of a patch around the address
clubhead, frame by frame. Takeaway = first frame where the clubhead has moved > MOVE_PX
from its address position and keeps moving (still > MOVE_PX and growing 100 ms later).

    python3 analysis/head_track_takeaway.py VIDEO TS_FILE SPEED HEAD_X HEAD_Y NEAR_MS [-v]
HEAD_X/Y = clubhead at address in full-resolution pixels; NEAR_MS = expected takeaway
(e.g. the sensor's on the video clock); address reference = frames 600-200 ms before it.
"""
import sys
import cv2, numpy as np

MOVE_PX = 2.0


def main(video, tsfile, speed, hx, hy, near):
    ms = [float(x) / speed * 1000 for x in open(tsfile)]
    cap = cv2.VideoCapture(video)
    R, S = 30, 45                                   # template half-size, search margin
    pos, tpl = [], None
    j = 0
    while j < len(ms) and ms[j] <= near + 700:
        ok, f = cap.read()
        if not ok:
            break
        if ms[j] >= near - 600:
            g = cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (3, 3), 0)
            if tpl is None:
                tpl = g[hy - R:hy + R, hx - R:hx + R].copy()
            win = g[hy - R - S:hy + R + S, hx - R - S:hx + R + S]
            res = cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            # sub-pixel peak (parabola in x and y)
            x, y = loc
            dx = dy = 0.0
            if 0 < x < res.shape[1] - 1:
                a, b, c = res[y, x - 1], res[y, x], res[y, x + 1]; dx = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0
            if 0 < y < res.shape[0] - 1:
                a, b, c = res[y - 1, x], res[y, x], res[y + 1, x]; dy = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0
            pos.append((ms[j], x + dx - S, y + dy - S, mx))
        j += 1
    t = np.array([p[0] for p in pos]); d = np.hypot([p[1] for p in pos], [p[2] for p in pos])
    q = np.array([p[3] for p in pos])
    ref = (t <= near - 200)
    base = np.median(d[ref]); noise = np.percentile(np.abs(d[ref] - base), 95)
    thr = base + max(MOVE_PX, 2 * noise)
    tk = None
    for k in range(int(ref.sum()), len(t)):
        later = np.searchsorted(t, t[k] + 100)
        if later < len(t) and d[k] > thr and (d[k:later + 1] > thr).all() and d[later] > d[k] + 1:
            tk = k
            break
    if tk is None:
        print("takeaway not found"); return
    # interpolate the crossing between the frame before and the first frame past the threshold
    k0 = tk - 1
    tt = t[k0] + (thr - d[k0]) / (d[tk] - d[k0]) * (t[tk] - t[k0]) if d[tk] != d[k0] else t[tk]
    print(f"takeaway {tt:.1f} ms (first frame past {thr - base:.1f} px at {t[tk]:.1f} ms; address jitter {noise:.2f} px; match {q[ref].mean():.2f})")
    if "-v" in sys.argv:
        print(" ".join(f"{a:.0f}:{b:.1f}" for a, b in zip(t, d)))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    main(a[0], a[1], float(a[2]), int(a[3]), int(a[4]), float(a[5]))
