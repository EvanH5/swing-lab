"""
Club orientation through a v2 swing, for the Swing Lab replay (standard library only).

The v2 board doesn't store an orientation track, so this integrates the raw swing's gyro
(raw_NN.csv, ~1.92 kHz) into quaternions the same way as firmware/swing_lab_v2/src/swingcore/orient.h:
body-frame integration, q <- normalize(q * fromRotVec(w * dt)), with the rate at the middle of
each step (trapezoid, as v2swing.cpp) and the gyro bias at arming removed (as /api/v2raw).

Frames. q maps sensor (body) vectors to a world frame fixed at address:
  world +Z = up (the mean low-g accel over the still address window, which ends 150 ms before the
  takeaway and is at most 0.5 s long, as v2swing.cpp), world +X = the face normal's level part
  (roughly toward the target), world +Y = Z x X.
The club's axes in the sensor frame aren't in swings.csv, so they are rebuilt for the nominal
mount (+X heel, +Z out of the face): shaft = shaftFromAddress(up, lie, +X) (phases.cpp), face =
+Z made square to the shaft. Club length and lie are ASSUMED (analysis/speed_estimate.py) until
the club is measured; the replay says so.

Quality: if the capture has a still stretch after the finish, the integrated "up" is compared with
the accelerometer there. A large angle means the integration drifted (or the club moved).
"""
import math

DEG = 57.29577951308232
CLUB_LENGTH_M = 0.63     # ASSUMED: grip to clubhead (analysis/speed_estimate.py L_LED_HEAD)
CLUB_LIE_DEG = 64.0      # ASSUMED: lie (analysis/speed_estimate.py LIE)


# ---------------------------------------------------------------- vectors and quaternions (orient.h)
def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(a):
    n = math.sqrt(dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 0 else a


def angle_deg(a, b):
    c = max(-1.0, min(1.0, dot(unit(a), unit(b))))
    return math.acos(c) * DEG


def qmul(a, b):
    return (a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
            a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
            a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
            a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0])


def qconj(q):
    return (q[0], -q[1], -q[2], -q[3])


def qnormalize(q):
    n = math.sqrt(sum(x * x for x in q))
    return tuple(x / n for x in q)


def qfrom_rotvec(r):
    th = math.sqrt(dot(r, r))
    if th < 1e-12:
        return qnormalize((1.0, r[0] / 2, r[1] / 2, r[2] / 2))
    s = math.sin(th / 2) / th
    return (math.cos(th / 2), r[0] * s, r[1] * s, r[2] * s)


def qrotate(q, v):
    r = qmul(qmul(q, (0.0, v[0], v[1], v[2])), qconj(q))
    return (r[1], r[2], r[3])


def qintegrate(q, w_dps, dt):
    """One body-frame gyro step: w in dps, dt in seconds."""
    k = dt / DEG
    return qnormalize(qmul(q, qfrom_rotvec((w_dps[0] * k, w_dps[1] * k, w_dps[2] * k))))


def qfrom_basis(ex, ey, ez):
    """Quaternion of the rotation whose matrix has rows ex, ey, ez (v_world = R v_body)."""
    m = (ex, ey, ez)
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        s = math.sqrt(tr + 1) * 2
        q = (s / 4, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1 + m[0][0] - m[1][1] - m[2][2]) * 2
        q = ((m[2][1] - m[1][2]) / s, s / 4, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s)
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1 + m[1][1] - m[0][0] - m[2][2]) * 2
        q = ((m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s, s / 4, (m[1][2] + m[2][1]) / s)
    else:
        s = math.sqrt(1 + m[2][2] - m[0][0] - m[1][1]) * 2
        q = ((m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, s / 4)
    return qnormalize(q)


def shaft_from_address(up, lie_deg, heel=(1.0, 0.0, 0.0)):
    """phases.cpp shaftFromAddress: the heel axis made level, tilted up by the lie."""
    up = unit(up)
    d = dot(heel, up)
    h = unit((heel[0] - up[0] * d, heel[1] - up[1] * d, heel[2] - up[2] * d))
    a = lie_deg / DEG
    return unit((h[0] * math.cos(a) + up[0] * math.sin(a), h[1] * math.cos(a) + up[1] * math.sin(a),
                 h[2] * math.cos(a) + up[2] * math.sin(a)))


def world_frame(up, face):
    """q0: sensor -> world with world Z = up and world X = the face normal's level part."""
    ez = unit(up)
    d = dot(face, ez)
    ex = (face[0] - ez[0] * d, face[1] - ez[1] * d, face[2] - ez[2] * d)
    if dot(ex, ex) < 1e-9:                      # face pointing straight up: any level direction
        ex = cross(ez, (0.0, 1.0, 0.0)) if abs(ez[1]) < 0.9 else cross(ez, (1.0, 0.0, 0.0))
    ex = unit(ex)
    ey = cross(ez, ex)
    return qfrom_basis(ex, ey, ez)


# ---------------------------------------------------------------- the swing
def _idx(t, ms):
    lo, hi = 0, len(t)
    while lo < hi:
        m = (lo + hi) // 2
        if t[m] < ms:
            lo = m + 1
        else:
            hi = m
    return lo


def orientation(rows, events, bias=(0.0, 0.0, 0.0), lie_deg=CLUB_LIE_DEG, step_ms=2.0, odr_hz=None):
    """rows: read_raw_v2 rows [t_ms, gx, gy, gz (dps), ax, ay, az (g), hx, hy, hz]; events: ms on the
    same clock (takeaway, finish, … or None). Returns the replay track (see module doc)."""
    n = len(rows)
    if n < 50:
        return {"available": False, "why": "too few samples"}
    t = [r[0] for r in rows]
    dts = sorted(t[i + 1] - t[i] for i in range(n - 1))
    dt0 = dts[len(dts) // 2] or 0.52
    odr = odr_hz or 1000.0 / dt0
    # address window (v2swing.cpp): ends 150 ms before the takeaway, at most 0.5 s long
    tk = events.get("takeaway")
    tk_i = _idx(t, tk) if tk is not None else min(n - 1, int(odr * 0.6))
    gap, minw = int(odr * 0.15), max(1, int(odr / 10))
    a1 = tk_i - gap
    if a1 < minw:
        a1 = tk_i - minw if tk_i > minw else tk_i
    a0 = _idx(t, events["address_start"]) if events.get("address_start") is not None else 0
    if a0 < a1 - int(odr / 2):
        a0 = a1 - int(odr / 2)
    if a1 - a0 < minw:
        a0 = a1 - minw * 2 if a1 > minw * 2 else 0
    a1 = max(a1, a0 + 1)
    sa = [sum(rows[k][4 + j] for k in range(a0, a1)) / (a1 - a0) for j in range(3)]
    up = unit(sa)
    shaft = shaft_from_address(up, lie_deg)
    z = (0.0, 0.0, 1.0)
    d = dot(z, shaft)
    face = unit((z[0] - shaft[0] * d, z[1] - shaft[1] * d, z[2] - shaft[2] * d))
    q = world_frame(up, face)
    # integrate from the end of the address window to the end of the capture
    out_t, out_q = [], []
    next_t = t[a1]
    w_prev = [rows[a1][1 + j] - bias[j] for j in range(3)]
    qs = {a1: q}
    out_t.append(round(t[a1], 2))
    out_q.append([round(x, 5) for x in q])
    next_t += step_ms
    for k in range(a1 + 1, n):
        w = [rows[k][1 + j] - bias[j] for j in range(3)]
        dt = t[k] - t[k - 1]
        if not 0 < dt <= 3 * dt0:
            dt = dt0                                   # bad gap: assume one sample
        q = qintegrate(q, ((w[0] + w_prev[0]) / 2, (w[1] + w_prev[1]) / 2, (w[2] + w_prev[2]) / 2), dt / 1000)
        w_prev = w
        if t[k] >= next_t:
            out_t.append(round(t[k], 2))
            out_q.append([round(x, 5) for x in q])
            next_t += step_ms
        qs[k] = q
    # quality: integrated "up" vs the accel over a still stretch after the finish
    quality = {"flag": "unknown", "finish_err_deg": None}
    fin = events.get("finish")
    if fin is not None:
        f0 = _idx(t, fin)
        f1 = min(n, f0 + int(odr * 0.3))
        if f1 - f0 >= int(odr * 0.1):
            ma = [sum(rows[k][4 + j] for k in range(f0, f1)) / (f1 - f0) for j in range(3)]
            g = math.sqrt(dot(ma, ma))
            spin = max(math.sqrt(sum((rows[k][1 + j] - bias[j]) ** 2 for j in range(3))) for k in range(f0, f1))
            if 0.85 < g < 1.15 and spin < 60:
                qf = qs.get((f0 + f1) // 2) or q
                pred = qrotate(qconj(qf), (0.0, 0.0, 1.0))          # world up in sensor axes
                err = angle_deg(pred, ma)
                quality = {"flag": "good" if err < 5 else "fair" if err < 15 else "poor", "finish_err_deg": round(err, 2)}
            else:
                quality = {"flag": "unknown", "finish_err_deg": None, "why": "the club wasn't still after the finish"}
    return {
        "available": True, "t_ms": out_t, "q": out_q, "step_ms": step_ms,
        "address_ms": [round(t[a0], 1), round(t[a1], 1)],
        "axes": {"up": [round(x, 5) for x in up], "shaft": [round(x, 5) for x in shaft], "face": [round(x, 5) for x in face],
                 "note": "sensor frame; shaft and face assume the nominal mount (+X heel, +Z face)"},
        "club": {"length_m": CLUB_LENGTH_M, "lie_deg": lie_deg, "assumed": True},
        "frames": "q maps sensor vectors to the world: +Z up, +X the face's level direction at address (about the target), +Y = Z x X",
        "quality": quality,
    }
