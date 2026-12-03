"""Top of swing from a face-on DAYLIGHT video: the shaft and clubhead show as dark pixels
against bright sky. Pixels at least 60 levels darker than the address frame, where that frame
was bright sky (gray > 185), in the top 40 % of the frame, are the club; their principal axis gives the shaft angle, and the top is the
turning point of that angle (quadratic fit within +-100 ms of the extreme).

    python3 analysis/sky_top.py VIDEO TS_FILE SPEED FROM_MS TO_MS [-v]
"""
import sys
import cv2, numpy as np


def main(video, tsfile, speed, t0, t1):
    ms = [float(x) / speed * 1000 for x in open(tsfile)]
    cap = cv2.VideoCapture(video)
    ok, f0 = cap.read()
    g0 = cv2.cvtColor(f0, cv2.COLOR_BGR2GRAY)
    H = int(g0.shape[0] * 0.40)                       # upper part of the frame (sky)
    sky = cv2.erode((g0[:H] > 185).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    out = []
    j = 1
    while j < len(ms) and ms[j] <= t1:
        ok, f = cap.read()
        if not ok:
            break
        if ms[j] >= t0:
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[:H]
            m = sky & (g.astype(int) < g0[:H].astype(int) - 60)
            m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0
            ys, xs = np.nonzero(m)
            if len(xs) >= 40:
                c = np.cov(np.vstack([xs, ys]))
                w, v = np.linalg.eigh(c)
                ax = v[:, 1]
                ang = np.degrees(np.arctan2(-ax[1], ax[0])) % 180     # 0 = horizontal, 90 = vertical
                # clubhead = far end of the club pixels along the axis
                proj = (xs - xs.mean()) * ax[0] + (ys - ys.mean()) * ax[1]
                k = np.argmax(np.abs(proj))
                out.append((ms[j], ang, len(xs), xs[k], ys[k]))
        j += 1
    # clubhead furthest back = right-most club pixel against the sky (camera face-on, right-handed
    # golfer: the club goes back to the image right). Top = turning point of that x (2026-11-12).
    hx = []
    cap = cv2.VideoCapture(video); cap.read(); j = 1
    while j < len(ms) and ms[j] <= t1:
        ok, f = cap.read()
        if not ok:
            break
        if ms[j] >= t0:
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[:H]
            m = sky & (g.astype(int) < g0[:H].astype(int) - 60)
            m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
            ys, xs = np.nonzero(m)
            if len(xs) >= 10:
                k = np.argsort(xs)[-5:]                  # right-most few pixels
                hx.append((ms[j], float(np.median(xs[k])), float(np.median(ys[k]))))
        j += 1
    T = np.array([h[0] for h in hx]); X = np.array([h[1] for h in hx])
    sx = np.convolve(X, np.ones(3) / 3, mode="same")
    jm = 1 + int(np.argmax(sx[1:-1]))
    sel = np.abs(T - T[jm]) <= 60
    cx = np.polyfit(T[sel] - T[jm], X[sel], 2)
    top_head = T[jm] - cx[1] / (2 * cx[0]) if cx[0] < 0 else T[jm]
    print(f"top (clubhead furthest back) {top_head:.0f} ms; max x {np.polyval(cx, top_head - T[jm]):.0f} px at y {hx[jm][2]:.0f}; frames {sel.sum()}")
    if "-hv" in sys.argv:
        print(" ".join(f"{t:.0f}:{x:.0f}" for t, x, y in hx))
    if "-v" in sys.argv:
        for t, a, n, hx, hy in out:
            print(f"{t:.0f} angle {a:.1f} px {n} head ({hx},{hy})")
    t = np.array([o[0] for o in out]); a = np.array([o[1] for o in out])
    sm = np.convolve(a, np.ones(5) / 5, mode="same")
    inner = slice(2, len(sm) - 2)
    lo, hi = 2 + int(np.argmin(sm[inner])), 2 + int(np.argmax(sm[inner]))
    # the top is the extreme that sits inside the window (not at its edges)
    j = lo if 5 < lo < len(sm) - 5 else hi
    sel = np.abs(t - t[j]) <= 100
    cf = np.polyfit(t[sel] - t[j], a[sel], 2)
    top = t[j] - cf[1] / (2 * cf[0]) if cf[0] else t[j]
    print(f"top {top:.0f} ms (angle {np.polyval(cf, top - t[j]):.1f} deg, curvature {cf[0]*1e4:.2f}, extreme at {t[j]:.0f} ms, frames {sel.sum()} of {len(out)})")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    main(a[0], a[1], float(a[2]), float(a[3]), float(a[4]))
