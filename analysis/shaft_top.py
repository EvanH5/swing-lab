"""Top of swing from video: shaft angle around the top, measured from the board's green LED
(grip end) as the darkest ray against the sky. Top = when the shaft angle reverses.

    python3 analysis/shaft_top.py VIDEO SPEED T_FROM_MS T_TO_MS
Prints real ms, LED position, shaft angle (deg, 0 = pointing right, 90 = straight up).
"""
import subprocess, sys
import cv2, numpy as np


def ts(video, speed):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "frame=best_effort_timestamp_time", "-of", "csv=p=0", video],
                         capture_output=True, text=True, check=True).stdout.split()
    return [float(x.strip(",")) / speed * 1000 for x in out if x.strip(",")]


def led(f):
    g = f.astype(int)
    B, G, R = g[..., 0], g[..., 1], g[..., 2]
    m = (G > 200) & (G - R > 50) & (G - B > 20)
    ys, xs = np.nonzero(m)
    return (xs.mean(), ys.mean()) if len(xs) >= 3 else None


def shaft_angle(gray, p, r0=70, r1=330, lo=15, hi=95):
    best = None
    h, w = gray.shape
    rs = np.arange(r0, r1, 3)
    for a in np.arange(lo, hi + 0.01, 0.5):
        t = np.radians(a)
        xs = (p[0] + rs * np.cos(t)).astype(int)
        ys = (p[1] - rs * np.sin(t)).astype(int)
        ok = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        if ok.sum() < len(rs) * 0.6:
            continue
        v = gray[ys[ok], xs[ok]].mean()
        # contrast with rays 4 degrees either side (a thin dark line)
        side = []
        for da in (-4, 4):
            t2 = np.radians(a + da)
            x2 = (p[0] + rs * np.cos(t2)).astype(int); y2 = (p[1] - rs * np.sin(t2)).astype(int)
            k = (x2 >= 0) & (x2 < w) & (y2 >= 0) & (y2 < h)
            if k.sum():
                side.append(gray[y2[k], x2[k]].mean())
        c = (np.mean(side) - v) if side else 0
        if best is None or c > best[1]:
            best = (a, c)
    return best


def main(video, speed, t0, t1):
    ms = ts(video, speed)
    cap = cv2.VideoCapture(video)
    i = 0
    out = []
    while True:
        ok, f = cap.read()
        if not ok or ms[i] > t1:
            break
        if ms[i] >= t0:
            p = led(f)
            if p:
                g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(float)
                prev = out[-1][3][0] if out else None
                a = shaft_angle(g, p) if prev is None else shaft_angle(g, p, lo=max(15, prev - 10), hi=min(95, prev + 10))
                out.append((i, ms[i], p, a))
        i += 1
    if "-v" in sys.argv:
        for i, t, p, a in out:
            print(f"{i} {t:.0f} led({p[0]:.0f},{p[1]:.0f}) angle {a[0]:.1f} contrast {a[1]:.0f}")
    t = np.array([o[1] for o in out]); a = np.array([o[3][0] for o in out])
    # top = turning point of the shaft angle: quadratic fit within +-120 ms of the extreme
    k = int(np.argmin(np.abs(a - np.median(a[:3]))[::-1] * 0) )   # placeholder, replaced below
    sm = np.convolve(a, np.ones(5) / 5, mode="same")
    inner = slice(2, len(sm) - 2)
    j = 2 + int(np.argmin(sm[inner])) if sm[2] > sm[inner].min() and sm[-3] > sm[inner].min() else 2 + int(np.argmax(sm[inner]))
    sel = np.abs(t - t[j]) <= 120
    c = np.polyfit(t[sel] - t[j], a[sel], 2)
    top = t[j] - c[1] / (2 * c[0]) if c[0] != 0 else t[j]
    print(f"top {top:.0f} ms (shaft angle {np.polyval(c, top - t[j]):.1f} deg, curvature {c[0]*1e4:.2f}, frames used {sel.sum()}, extreme frame {out[j][0]} at {t[j]:.0f} ms)")


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]))
