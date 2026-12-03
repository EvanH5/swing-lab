#!/usr/bin/env python3
"""Swing simulator: synthetic sensor streams with a known truth, for testing the v2
algorithms (tempo, phases, speed x3, address loft/lie, face angle, impact) before real
v2 data exists.

Model (kinematic, right-handed golfer, single swing plane):
  world: +x toward the target, +z up, +y = z x x toward the golfer (a right-hander
  faces -y, so the target is on the golfer's left).
  The swing plane holds the target line and the address shaft (tilted at the lie).
  Arm link (swing centre -> hands, ARM m) turns by alpha(t) in the plane; the club
  (hands -> head, CLUB m) adds the wrist hinge beta(t); the face rolls about the shaft
  by gamma(t) (negative = opening). Backswing and follow-through are cubic Hermite
  moves, the downswing accelerates into impact (arm u^p, release 1-(1-u)... late).
  The sensor sits in the head at OFFSET from the face centre (club axes), mounted like
  v1 / the v2 CAD: +Z out of the face, +X to the heel along the face, +Y = Z x X.
  Sensor output = rotation rate (body frame) and specific force (a - g) at the sensor,
  then bias, noise, quantisation and clipping per channel.
  Ball strike (--ball): a ~0.5 ms half-sine shock along -face normal at impact and a
  speed loss; without it, an air swing.

Outputs (in --out, default <project>/data/processed/v2_sim/):
  <name>.csv        v2 raw format (data dictionary: "v2 raw swing"), or the v1 raw
                    stream format (n,btn,ax,ay,az,temp,gx,gy,gz) with --mode v1
  <name>_truth.json event times, club speed (peak, at impact, where), address
                    loft/lie, face angle/dynamic loft/lie at impact, sensor settings
Noise and bias figures for v2 come from the datasheet's typical values (DS14623 Table 3,
2026-11-23): noise density x bandwidth, zero-rate / zero-g offsets. The bench check (G1)
replaces them with measured ones.

Usage: python3 swing_sim.py --name sim_01 [--mode v2|v1] [--ratio 3.1] [--down-ms 450]
       [--loft 50] [--lie 64] [--face-impact 0] [--ball] [--seed 1] ...
Stdlib only.
"""
import argparse, json, math, random, sys
from pathlib import Path

G = 9.80665
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "logger"))


# ------------------------------------------------------------------ math helpers
def add(a, b): return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
def sub(a, b): return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
def mul(a, k): return [a[0] * k, a[1] * k, a[2] * k]
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
def norm(a): return math.sqrt(dot(a, a))
def unit(a): n = norm(a); return mul(a, 1 / n)


def qaxis(axis, ang):
    s = math.sin(ang / 2)
    ax = unit(axis)
    return [math.cos(ang / 2), ax[0] * s, ax[1] * s, ax[2] * s]


def qmul(a, b):
    w, x, y, z = a
    W, X, Y, Z = b
    return [w * W - x * X - y * Y - z * Z, w * X + x * W + y * Z - z * Y,
            w * Y - x * Z + y * W + z * X, w * Z + x * Y - y * X + z * W]


def qconj(q): return [q[0], -q[1], -q[2], -q[3]]


def qrot(q, v):
    r = qmul(qmul(q, [0, *v]), qconj(q))
    return r[1:]


def hermite(u, p0, p1, m0, m1):
    """Cubic Hermite on u in [0,1]; m0/m1 are slopes per unit u."""
    u2, u3 = u * u, u * u * u
    return ((2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * m0
            + (-2 * u3 + 3 * u2) * p1 + (u3 - u2) * m1)


# ------------------------------------------------------------------ swing model
class Swing:
    def __init__(s, a):
        s.a = a
        s.t_addr = a.address_ms / 1000
        s.td = a.down_ms / 1000
        s.tb = s.td * a.ratio
        s.t_top = s.t_addr + s.tb
        s.t_imp = s.t_top + s.td
        s.tf = a.follow_ms / 1000
        s.t_fin = s.t_imp + s.tf
        s.t_end = s.t_fin + a.finish_still_ms / 1000
        r = math.radians
        s.A_top, s.B_top, s.C_top = r(a.arm_top), r(a.hinge_top), r(a.roll_top)
        s.C_imp = r(a.face_impact)   # face roll at impact vs address (+ = closed)
        s.p, s.k = a.arm_power, a.release_power
        lie = r(a.lie)
        # plane basis: e2 = from the hands down the shaft toward the ball at address
        s.e1 = [1.0, 0.0, 0.0]
        s.e2 = [0.0, -math.cos(lie), -math.sin(lie)]   # away from the golfer (-y) and down
        s.n_plane = cross(s.e1, s.e2)       # + about this turns e2 toward -x (away from the target)
        s.centre = [0.0, 0.0, a.centre_height]
        # address club frame (club axes): toe = +y (level), shaft = toward the grip, face normal
        loft = r(a.loft)
        s.shaft0 = mul(s.e2, -1.0)
        s.face0 = [math.cos(loft), 0.0, math.sin(loft)]
        s.toe0 = [0.0, -1.0, 0.0]          # toe away from the golfer
        # sensor axes at address: +Z out of the face, +X to the heel along the face
        z = unit(s.face0)
        x = unit(sub(mul(s.toe0, -1.0), mul(z, dot(mul(s.toe0, -1.0), z))))
        y = cross(z, x)
        # mounting error: the sensor sits tilted in the head (the alignment calibration finds it)
        qm = qmul(qaxis([1, 0, 0], math.radians(a.mount_tilt_x)), qaxis([0, 1, 0], math.radians(a.mount_tilt_y)))
        R = lambda v: qrot(qmul(qaxis(x, 0), qm), v)   # tilt about the sensor's own axes
        mx = add(add(mul(x, R([1, 0, 0])[0]), mul(y, R([1, 0, 0])[1])), mul(z, R([1, 0, 0])[2]))
        my = add(add(mul(x, R([0, 1, 0])[0]), mul(y, R([0, 1, 0])[1])), mul(z, R([0, 1, 0])[2]))
        mz = add(add(mul(x, R([0, 0, 1])[0]), mul(y, R([0, 0, 1])[1])), mul(z, R([0, 0, 1])[2]))
        s.sens0 = (unit(mx), unit(my), unit(mz))
        # head position at address: on the ground in front of the golfer
        s.L = a.club_m
        s.arm = a.arm_m
        # where the face centre is relative to the hinge line, and sensor offset (club axes, m)
        s.offset = [a.offset_toe_mm / 1000, a.offset_shaft_mm / 1000, a.offset_face_mm / 1000]
        s.v_loss = a.ball_speed_loss if a.ball else 0.0

    # angles (arm alpha, hinge beta, roll gamma) at time t
    def angles(s, t):
        a = s
        if t <= s.t_addr:
            return 0.0, 0.0, 0.0
        if t <= s.t_top:                                   # backswing
            u = (t - s.t_addr) / s.tb
            return (hermite(u, 0, a.A_top, 0, 0), hermite(u, 0, a.B_top, 0, 0),
                    hermite(min(1, u * 1.05), 0, a.C_top, 0, 0))   # roll finishes slightly early
        if t <= s.t_imp:                                   # downswing
            u = (t - s.t_top) / s.td
            alpha = a.A_top * (1 - u ** s.p)
            beta = a.B_top * (1 - u ** s.k)
            gamma = a.C_top + (a.C_imp - a.C_top) * u ** s.a.roll_release   # monotone face closing
            return alpha, beta, gamma
        # follow-through: Hermite from the impact rates to a held finish
        u = min(1.0, (t - s.t_imp) / s.tf)
        da = -a.A_top * s.p * s.tf / s.td                 # slopes per unit u
        db = -a.B_top * s.k * s.tf / s.td
        dg = s.a.roll_release * (a.C_imp - a.C_top) * s.tf / s.td
        return (hermite(u, 0, -math.radians(110), da, 0), hermite(u, 0, -math.radians(60), db, 0),
                hermite(u, a.C_imp, a.C_imp + math.radians(70), dg, 0))

    def pose(s, t):
        """club rotation quaternion (address -> now) and face-centre position."""
        al, be, ga = s.angles(t)
        q_swing = qaxis(s.n_plane, al + be)
        q_roll = qaxis(s.shaft0, ga)
        q = qmul(q_swing, q_roll)
        d_arm = qrot(qaxis(s.n_plane, al), s.e2)
        d_club = qrot(q_swing, s.e2)
        hands = add(s.centre, mul(d_arm, s.arm))
        head = add(hands, mul(d_club, s.L))
        return q, head

    def sensor_pos(s, t):
        q, head = s.pose(t)
        x, y, z = s.sens0
        off = add(add(mul(s.toe0, s.offset[0]), mul(s.shaft0, s.offset[1])), mul(s.face0, s.offset[2]))
        return add(head, qrot(q, off)), q

    def sample(s, t, h=2e-4):
        """true rate (dps, sensor axes) and specific force (g, sensor axes) at t."""
        q0, _ = s.pose(t - h / 2)
        q1, _ = s.pose(t + h / 2)
        dq = qmul(qconj(q0), q1)               # body-frame increment (club frame = address axes)
        if dq[0] < 0:
            dq = [-c for c in dq]
        w_addr = mul(dq[1:], 2 / h)            # rad/s in address-club axes
        p_m, _ = s.sensor_pos(t - h)
        p_0, q = s.sensor_pos(t)
        p_p, _ = s.sensor_pos(t + h)
        acc = mul(add(sub(p_p, mul(p_0, 2)), p_m), 1 / (h * h))   # m/s^2, world
        f_world = add(acc, [0.0, 0.0, G])                         # a - g (g points down)
        f_addr = qrot(qconj(q), f_world)                          # into address-club axes
        x, y, z = s.sens0
        w = [math.degrees(dot(w_addr, e)) for e in (x, y, z)]
        f = [dot(f_addr, e) / G for e in (x, y, z)]
        return w, f

    def head_speed(s, t, h=1e-4):
        _, a = s.pose(t - h)
        _, b = s.pose(t + h)
        v = norm(sub(b, a)) / (2 * h)
        if t > s.t_imp:
            v *= 1 - s.v_loss
        return v


# ------------------------------------------------------------------ sensor models
CH_V2 = {   # full scale, units per LSB, noise rms, bias spread (sd). Noise measured in the bench
            # still tests (2026-11-26_bench_04 warm, bench_05 cold, 5 min each, same numbers): gyro
            # 0.096-0.100 dps, low-g 1.34-1.71 mg, high-g 29-32 mg (worst axis used). Bias spreads stay
            # at the datasheet limits (+/-1 dps, +/-12 mg, +/-1.5 g); one board measured 0.21 dps,
            # 0.03 g, 0.19 g, so they are pessimistic on purpose.
    "g": dict(fs=4000.0, lsb=0.140, noise=0.10, bias=2.0),
    "a": dict(fs=16.0, lsb=0.000488, noise=0.0017, bias=0.010),
    "h": dict(fs=341.0, lsb=0.010417, noise=0.032, bias=1.0),
}
CH_V1 = {   # MPU-6050 as configured in swing_lab (noise from the v1 statics)
    "g": dict(fs=2000.0, lsb=1 / 16.4, noise=0.15, bias=2.0),
    "a": dict(fs=16.0, lsb=1 / 2048, noise=0.004, bias=0.02),
}


def quant(v, ch):
    c = round(v / ch["lsb"])
    lim = min(32767, int(ch["fs"] / ch["lsb"]))
    return max(-lim, min(lim, c))


def shock(t, t_imp, amp_g, width_s=0.00045):
    if t_imp <= t < t_imp + width_s:
        return amp_g * math.sin(math.pi * (t - t_imp) / width_s)
    return 0.0


def truth(s):
    """event times, speeds and impact geometry from the noiseless model."""
    a = s.a
    ts = [i / 4000 for i in range(int(s.t_end * 4000))]
    sp = [(t, s.head_speed(t)) for t in ts if s.t_top <= t <= s.t_imp + 0.05]
    tpk, vpk = max(sp, key=lambda x: x[1])
    q_imp, _ = s.pose(s.t_imp)
    shaft = qrot(q_imp, s.shaft0)
    face = qrot(q_imp, s.face0)
    # face angle at impact: horizontal direction of the face normal vs the target (+ = closed = left for RH)
    face_ang = math.degrees(math.atan2(face[1], face[0]))   # +y = toward the golfer = left of target
    dyn_loft = math.degrees(math.asin(max(-1, min(1, face[2]))))
    dyn_lie = math.degrees(math.asin(max(-1, min(1, shaft[2]))))
    shaft_lean = math.degrees(math.atan2(shaft[0], math.hypot(shaft[1], shaft[2])))   # + = grip toward the target
    # face-centre velocity just before impact: path (+ = in-to-out, i.e. toward -y) and attack (+ = up)
    _, h0 = s.pose(s.t_imp - 2e-4)
    _, h1 = s.pose(s.t_imp - 1e-6)
    vel = sub(h1, h0)
    path = math.degrees(math.atan2(-vel[1], vel[0]))
    attack = math.degrees(math.atan2(vel[2], math.hypot(vel[0], vel[1])))
    # takeaway the way the sensor rule defines it: noiseless |w| (15 ms mean) first above 20 dps
    t20 = None
    win = []
    for i in range(int(s.t_addr * 4000), int(s.t_top * 4000)):
        t = i / 4000
        w, _ = s.sample(t)
        win.append(norm(w))
        win = win[-60:]
        if len(win) == 60 and sum(win) / 60 > 20:
            t20 = t - 0.0075
            break
    return {
        "events_ms": {"address_start": 0, "first_motion": round(s.t_addr * 1000, 2),
                      "takeaway": round(t20 * 1000, 2) if t20 else None,
                      "top": round(s.t_top * 1000, 2), "impact": round(s.t_imp * 1000, 2),
                      "finish": round(s.t_fin * 1000, 2)},
        "backswing_ms": round(s.t_top * 1000 - (t20 or s.t_addr) * 1000, 2),
        "downswing_ms": round(s.td * 1000, 2),
        "tempo_ratio": round((s.t_top - (t20 or s.t_addr)) / s.td, 4),
        "tempo_ratio_from_first_motion": round(s.tb / s.td, 4),
        "speed": {"at_impact_mps": round(s.head_speed(s.t_imp - 1e-6), 3),
                  "peak_mps": round(vpk, 3), "peak_ms": round(tpk * 1000, 2),
                  "at_impact_mph": round(s.head_speed(s.t_imp - 1e-6) / 0.44704, 2)},
        "address": {"loft_deg": a.loft, "lie_deg": a.lie, "face_deg": 0.0},
        "impact": {"face_angle_deg": round(face_ang, 3), "dynamic_loft_deg": round(dyn_loft, 3),
                   "dynamic_lie_deg": round(dyn_lie, 3), "shaft_lean_deg": round(shaft_lean, 3),
                   "path_deg": round(path, 3), "attack_deg": round(attack, 3),
                   "ball": bool(a.ball)},
        "notes": "face angle + = closed (toward the left of the target for a right-hander); "
                 "events: first_motion = club starts moving, takeaway = noiseless rate (15 ms mean) above "
                 "20 dps (the sensor rule), top = arm + hinge at rest, impact = club back at its address "
                 "position; backswing_ms/ratio use takeaway",
    }


def cal_rows(s, a, rnd, chans, bias):
    """Alignment calibration recording: 2 s with the face flat on a level table (face
    down), 1 s still, then a slow roll about the shaft (club held at its address lie,
    ~120 dps back and forth). Same v2 row format as a swing."""
    fs = a.odr
    x, y, z = s.sens0
    rows = []
    # orientation taking the face normal to straight down (club frame -> world)
    f = s.face0
    axis = cross(f, [0, 0, -1])
    ang = math.acos(max(-1, min(1, dot(f, [0, 0, -1]))))
    q_down = qaxis(axis, ang) if norm(axis) > 1e-9 else [1, 0, 0, 0]
    T1, T2, T3 = 2.0, 1.0, 4.0
    n = int((T1 + T2 + T3) * fs)
    for i in range(n):
        t = i / fs
        if t < T1:
            q, w_addr = q_down, [0.0, 0.0, 0.0]
        elif t < T1 + T2:
            q, w_addr = [1, 0, 0, 0], [0.0, 0.0, 0.0]
        else:
            u = (t - T1 - T2) / T3
            th = math.radians(120) * math.sin(2 * math.pi * u)            # roll angle
            dth = math.radians(120) * 2 * math.pi / T3 * math.cos(2 * math.pi * u)
            q = qaxis(s.shaft0, th)
            w_addr = mul(s.shaft0, dth)                                    # body = address axes
        g_body = qrot(qconj(q), [0.0, 0.0, 1.0])                           # specific force at rest = up
        w = [math.degrees(dot(w_addr, e)) for e in (x, y, z)]
        fsens = [dot(g_body, e) for e in (x, y, z)]
        g = [quant(w[k] + bias["g"][k] + rnd.gauss(0, chans["g"]["noise"]), chans["g"]) for k in range(3)]
        lo = [quant(fsens[k] + bias["a"][k] + rnd.gauss(0, chans["a"]["noise"]), chans["a"]) for k in range(3)]
        hi = [quant(fsens[k] + bias["h"][k] + rnd.gauss(0, chans["h"]["noise"]), chans["h"]) for k in range(3)]
        rows.append((int(round(t * 1e6)), *g, *lo, *hi, int(round((a.temp_c - 25) * 256))))
    return rows


def simulate(a):
    rnd = random.Random(a.seed)
    s = Swing(a)
    fs = a.odr
    n = int(s.t_end * fs)
    chans = CH_V2 if a.mode in ("v2", "v2cal") else CH_V1
    if a.ideal:   # no noise, no bias: isolates the algorithms' own error
        chans = {k: dict(c, noise=0.0, bias=0.0) for k, c in chans.items()}
    bias = {k: [rnd.gauss(0, c["bias"]) for _ in range(3)] for k, c in chans.items()}
    clock = 1 + a.clock_ppm * 1e-6
    rows = []
    for i in range(n):
        t = i / fs
        w, f = s.sample(t)
        # the sensor's output is low-pass filtered: average the shock over the sample
        # interval (a 0.45 ms shock can fall between two point samples at 1.92 kHz)
        sh = (sum(shock(t - (j + 0.5) / (8 * fs), s.t_imp, a.shock_g) for j in range(8)) / 8) if a.ball else 0.0
        if sh:   # shock along -face normal (club axes) -> sensor +Z is the face normal
            f = [f[0], f[1], f[2] - sh]
        g = [quant(w[k] + bias["g"][k] + rnd.gauss(0, chans["g"]["noise"]), chans["g"]) for k in range(3)]
        lo = [quant(f[k] + bias["a"][k] + rnd.gauss(0, chans["a"]["noise"]), chans["a"]) for k in range(3)]
        if a.mode == "v2":
            hi = [quant(f[k] + bias["h"][k] + rnd.gauss(0, chans["h"]["noise"]), chans["h"]) for k in range(3)]
            tus = int(round(t * 1e6 * clock))
            rows.append((tus, *g, *lo, *hi, int(round((a.temp_c - 25) * 256))))
        else:
            rows.append((i, 0, *lo, int(round((a.temp_c - 36.53) * 340)), *g))
    return s, rows, bias


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default="sim_01")
    ap.add_argument("--out", default=None)
    ap.add_argument("--mode", choices=["v2", "v1", "v2cal"], default="v2",
                    help="v2 swing, v1 swing (v1 stream format), or v2cal = alignment calibration recording")
    ap.add_argument("--mount-tilt-x", type=float, default=0, help="deg, sensor tilt in the head about its X")
    ap.add_argument("--mount-tilt-y", type=float, default=0, help="deg, sensor tilt in the head about its Y")
    ap.add_argument("--odr", type=float, default=None, help="Hz (v2 default 1920, v1 1000)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--address-ms", type=float, default=1200)
    ap.add_argument("--ratio", type=float, default=3.1)
    ap.add_argument("--down-ms", type=float, default=450)
    ap.add_argument("--follow-ms", type=float, default=500)
    ap.add_argument("--finish-still-ms", type=float, default=600)
    ap.add_argument("--arm-top", type=float, default=80, help="deg, arm turn in the plane at the top")
    ap.add_argument("--hinge-top", type=float, default=60, help="deg, wrist hinge at the top")
    ap.add_argument("--roll-top", type=float, default=-64, help="deg, face roll about the shaft at the top")
    ap.add_argument("--face-impact", type=float, default=0, help="deg, face roll at impact vs address (+ closed)")
    ap.add_argument("--arm-power", type=float, default=3.0)
    ap.add_argument("--release-power", type=float, default=5.0)
    ap.add_argument("--roll-release", type=float, default=5.0, help="face-closing rate at impact, x the mean")
    ap.add_argument("--loft", type=float, default=50)
    ap.add_argument("--lie", type=float, default=64)
    ap.add_argument("--club-m", type=float, default=0.89, help="hands to face centre, m")
    ap.add_argument("--arm-m", type=float, default=0.60)
    ap.add_argument("--centre-height", type=float, default=1.40)
    ap.add_argument("--offset-toe-mm", type=float, default=-15)
    ap.add_argument("--offset-shaft-mm", type=float, default=-5)
    ap.add_argument("--offset-face-mm", type=float, default=-12, help="sensor behind the face (negative)")
    ap.add_argument("--ball", action="store_true")
    ap.add_argument("--shock-g", type=float, default=1500)
    ap.add_argument("--ball-speed-loss", type=float, default=0.2)
    ap.add_argument("--clock-ppm", type=float, default=0)
    ap.add_argument("--temp-c", type=float, default=28)
    ap.add_argument("--ideal", action="store_true", help="no sensor noise or bias")
    a = ap.parse_args()
    if a.odr is None:
        a.odr = 1000.0 if a.mode == "v1" else 1920.0
    # the centre must put the head on the ground at address
    lie = math.radians(a.lie)
    a.centre_height = (a.arm_m + a.club_m) * math.sin(lie)
    if a.out:
        out = Path(a.out)
    else:
        from project_paths import PROJECT
        out = PROJECT / "data" / "processed" / "v2_sim"
    out.mkdir(parents=True, exist_ok=True)

    s, rows, bias = simulate(a)
    if a.mode == "v2cal":
        rnd = random.Random(a.seed + 1000)
        ch = {k: dict(c, noise=0.0, bias=0.0) for k, c in CH_V2.items()} if a.ideal else CH_V2
        rows = cal_rows(s, a, rnd, ch, bias)
    tr = truth(s)
    tr["settings"] = {k: v for k, v in vars(a).items() if k not in ("out",)}
    tr["sensor_bias"] = bias
    xs, ys, zs = s.sens0
    tr["club_in_sensor_axes"] = {   # unit vectors (sensor axes) of the club's directions
        "shaft": [round(dot(s.shaft0, e), 6) for e in (xs, ys, zs)],
        "face": [round(dot(unit(s.face0), e), 6) for e in (xs, ys, zs)],
        "up_at_address": [round(dot([0, 0, 1], e), 6) for e in (xs, ys, zs)],
        "face_centre_to_sensor_m": [round(dot(add(add(mul(s.toe0, s.offset[0]), mul(s.shaft0, s.offset[1])),
                                                  mul(s.face0, s.offset[2])), e), 6) for e in (xs, ys, zs)],
    }
    path = out / f"{a.name}.csv"
    with open(path, "w") as f:
        if a.mode in ("v2", "v2cal"):
            ch = CH_V2
            f.write("# swing_lab_v2 raw swing, format 1 (simulated by swing_sim.py)\n")
            f.write(f"# odr_hz={a.odr:g} gyro_mdps_per_lsb={ch['g']['lsb'] * 1000:g} xl_mg_per_lsb={ch['a']['lsb'] * 1000:g} "
                    f"hg_mg_per_lsb={ch['h']['lsb'] * 1000:g} temp_lsb_per_c=256 temp_offset_c=25\n")
            f.write("t_us,gx,gy,gz,ax,ay,az,hx,hy,hz,temp\n")
        else:
            f.write("n,btn,ax,ay,az,temp,gx,gy,gz\n")
        for r in rows:
            f.write(",".join(map(str, r)) + "\n")
    (out / f"{a.name}_truth.json").write_text(json.dumps(tr, indent=1))
    sp = tr["speed"]
    print(f"{path}: {len(rows)} samples at {a.odr:g} Hz; ratio {tr['tempo_ratio']:.2f}, "
          f"speed at impact {sp['at_impact_mps']:.1f} m/s ({sp['at_impact_mph']:.1f} mph), "
          f"face at impact {tr['impact']['face_angle_deg']:+.1f} deg")


if __name__ == "__main__":
    main()
