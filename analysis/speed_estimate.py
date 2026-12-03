#!/usr/bin/env python3
"""Step 9: first clubhead-speed estimate from the gyro.

Model (rigid club, moving hands):  v_head = v_LED + w_perp x L
  w_perp = club rotation rate at the impact proxy (peak), with the spin about the shaft
           removed (spinning the club about its own shaft barely moves the head)
  L      = distance from the Uno's LED (bottom of the grip) to the clubhead
  v_LED  = speed of the bottom of the grip, from the face-on video (video_hand_speed.py)
With the LED speed written as k x L (k in rad/s, scale-free: k = PROJ * LED px/ms / LED->head px),
  v_head = L x (w_perp + k)
so only L has to be known in metres. The shaft direction in the sensor frame comes from the
address gravity of each swing and the club's lie (LIE). Unfilmed raw swings use the mean k.

For swing-mode sessions (only the filtered rate magnitude is stored) the same result is written
as one effective radius: v = R_EFF x peak_rate (R_EFF = mean v / filtered peak over the raw swings).
The flowchart's first idea (R = club + arm = R_NAIVE) is printed for comparison.

    python3 analysis/speed_estimate.py        -> data/processed/step9/*.csv, summary.txt, figures
Needs numpy (+ matplotlib for the figure). Run analysis/video_hand_speed.py first.
"""
import csv, glob, json, math, os, re, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "step9"
sys.path.insert(0, str(ROOT / "tools"))

L_LED_HEAD = 0.63      # m, ASSUMED (approach wedge ~35.25 in, LED ~0.25 m below the butt). MEASURE IT.
L_RANGE = (0.60, 0.70)
LIE = 64.0             # deg, standard approach-wedge lie (not measured)
PROJ = 0.90            # share of the LED->head length seen face-on (shaft leans away at the lie)
R_NAIVE = 1.40         # m, club + lead arm (flowchart's first idea)
ACC_OFF = np.array([0.010, 0.011, 0.157]); ACC_SC = np.array([0.999, 1.002, 1.006])
MPH = 2.236936
LSB_G, LSB_A = 16.4, 2048.0


def load_raw(path):
    a = np.array([[int(x) for x in r] for r in csv.reader(open(path)) if len(r) == 9 and r[0] != "n"], float)
    t = a[:, 0] - a[0, 0]
    return t, (a[:, 2:5] / LSB_A - ACC_OFF) / ACC_SC, a[:, 2:5], a[:, 6:9] / LSB_G


def shaft_axis(up, lie=LIE):
    x = np.array([1.0, 0, 0]); h = x - (x @ up) * up; h /= np.linalg.norm(h)     # heel, level
    s = math.cos(math.radians(lie)) * h + math.sin(math.radians(lie)) * up
    return s / np.linalg.norm(s)


def raw_swings():
    """Every swing in every raw capture: sketch-filtered peak, w at the peak, address gravity."""
    out = []
    for f in sorted(glob.glob(str(RAW / "*.csv")), key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", Path(p).stem.lower())]):
        name = Path(f).stem
        t, acc, acc_raw, g = load_raw(f)
        sd = [g[s:s + 500].std(0).max() for s in range(0, len(g) - 500, 100)]
        s0 = int(np.argmin(sd)) * 100
        gc = g - g[s0:s0 + 500].mean(0)
        gm = np.median(np.stack([np.roll(gc, 1, 0), gc, np.roll(gc, -1, 0)]), 0)
        mag = np.linalg.norm(gm, axis=1)
        ema = np.zeros_like(mag); e = 0.0
        for i, m in enumerate(mag):
            e += 0.5 * (m - e); ema[i] = e
        peaks = []
        for k in np.argsort(-ema):
            if ema[k] < 900:
                break
            if all(abs(k - j) > 2000 for j in peaks):
                peaks.append(int(k))
        for k in sorted(peaks):
            if k + 5 >= len(t):
                continue
            lo = max(0, k - 3000)
            st = min(range(lo, k - 300, 25), key=lambda s: np.linalg.norm(gm[s:s + 300], axis=1).max())
            up = acc[st:st + 300].mean(0); up /= np.linalg.norm(up)
            kk = k - 5 + int(np.argmax(mag[k - 5:k + 6]))
            clip = np.where(np.any(np.abs(acc_raw[lo:k]) >= 32767, axis=1))[0]
            out.append(dict(file=name, t_peak_s=round(t[k] / 1000, 3), peak_f=float(ema[k]), w=gm[kk], up=up,
                            first_clip_ms=(int(t[k] - t[lo + clip[0]]) if len(clip) else None),
                            gm=gm, acc=acc, k=k))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    hs = {r["raw"]: r for r in csv.DictReader(open(OUT / "hand_speed.csv"))}
    sw = raw_swings()
    for s in sw:
        sax = shaft_axis(s["up"])
        w = s["w"]
        s["w_perp"] = float(np.linalg.norm(w - (w @ sax) * sax))
        s["w_spin"] = float(w @ sax)
        s["w_perp_range"] = [float(np.linalg.norm(w - (w @ shaft_axis(s["up"], l)) * shaft_axis(s["up"], l))) for l in (58, 70)]
        h = hs.get(s["file"])
        s["k"] = PROJ * float(h["hand_px_per_ms"]) * 1000 / float(h["led_to_head_px"]) if h else None
    k_mean = float(np.mean([s["k"] for s in sw if s["k"] is not None]))
    rows = []
    for i, s in enumerate(sw, 1):
        k = s["k"] if s["k"] is not None else k_mean
        wp = math.radians(s["w_perp"])
        v = L_LED_HEAD * (wp + k)
        lo = L_RANGE[0] * (math.radians(min(s["w_perp_range"])) + k * 0.85 / PROJ)
        hi = L_RANGE[1] * (math.radians(max(s["w_perp_range"])) + k * 1.0 / PROJ)
        acc_pred = v * wp / 9.81                      # centripetal accel of the head at the peak
        rows.append(dict(n=i, capture=s["file"], peak_time_s=s["t_peak_s"], filtered_peak_dps=round(s["peak_f"]),
                         w_perp_dps=round(s["w_perp"]), spin_about_shaft_dps=round(s["w_spin"]),
                         hand_term_rad_s=round(k, 2), hand_from_video="yes" if s["k"] is not None else "mean of filmed",
                         led_speed_mps=round(k * L_LED_HEAD, 1),
                         head_speed_mps=round(v, 1), head_speed_mph=round(v * MPH, 1),
                         range_mph=f"{lo * MPH:.0f}-{hi * MPH:.0f}",
                         r_eff_m=round(v / math.radians(s["peak_f"]), 3),
                         naive_mph=round(math.radians(s["peak_f"]) * R_NAIVE * MPH, 1),
                         head_accel_at_peak_g=round(acc_pred), accel_first_clip_ms_before_peak=s["first_clip_ms"]))
    with open(OUT / "raw_speeds.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
    r_eff = float(np.mean([r["r_eff_m"] for r in rows]))

    # swing-mode sessions
    try:
        from session_corrections import load as corr_load, apply as corr_apply
        corr = corr_load()
    except Exception:
        corr = {}; corr_apply = None
    sm = []
    files = sorted(glob.glob(str(RAW / "*" / "swings.csv")))
    rec = ROOT / "data" / "processed" / "recovered"
    files += sorted(glob.glob(str(rec / "*" / "swings.csv")))
    for f in files:
        ses = Path(f).parent.name
        for r in csv.DictReader(open(f)):
            if not r.get("peak_rate_dps"):
                continue
            pk = float(r["peak_rate_dps"])
            if corr_apply:
                corr_apply(corr, ses, r, int(r["swing"]))
            sm.append(dict(session=ses, swing=int(r["swing"]), time=r["time"][:19], club=r.get("club", ""),
                           peak_rate_dps=round(pk), max_axis_dps=max(float(r[c]) for c in ("max_abs_gyro_dps_x", "max_abs_gyro_dps_y", "max_abs_gyro_dps_z")),
                           tempo_ratio=r.get("tempo_ratio", ""), downswing_ms=r.get("downswing_ms", ""),
                           speed_mph=round(math.radians(pk) * r_eff * MPH, 1),
                           naive_mph=round(math.radians(pk) * R_NAIVE * MPH, 1)))
    with open(OUT / "swing_mode_speeds.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(sm[0])); wr.writeheader(); wr.writerows(sm)

    full = [x for x in sm if not x["session"].startswith("2026-10-28")]
    film = [r for r in rows if r["hand_from_video"] == "yes"]
    lines = [
        "Step 9 first speed estimate (analysis/speed_estimate.py)",
        f"Assumed: LED->clubhead L = {L_LED_HEAD} m (range {L_RANGE[0]}-{L_RANGE[1]}), lie {LIE} deg, face-on projection {PROJ}",
        f"Raw captures: {len(rows)} swings; hand term from video on {len(film)} (k = {', '.join(str(r['hand_term_rad_s']) for r in film)} rad/s, mean {k_mean:.2f})",
        f"  head speed {min(r['head_speed_mph'] for r in rows)}-{max(r['head_speed_mph'] for r in rows)} mph, "
        f"median {np.median([r['head_speed_mph'] for r in rows]):.1f} mph; LED (grip) {min(r['led_speed_mps'] for r in rows)}-{max(r['led_speed_mps'] for r in rows)} m/s",
        f"  filmed: " + "; ".join(f"{r['capture']} {r['head_speed_mph']} mph ({r['range_mph']})" for r in film),
        f"  spin about the shaft at the peak: {min(r['spin_about_shaft_dps'] for r in rows)}-{max(r['spin_about_shaft_dps'] for r in rows)} dps; w_perp/|w| "
        f"{min(r['w_perp_dps'] / r['filtered_peak_dps'] for r in rows):.2f}-{max(r['w_perp_dps'] / r['filtered_peak_dps'] for r in rows):.2f}",
        f"  effective radius for the filtered peak: R_eff = {r_eff:.3f} m (sd {np.std([r['r_eff_m'] for r in rows]):.3f}); flowchart R = {R_NAIVE} m would give "
        f"{np.median([r['naive_mph'] for r in rows]):.0f} mph median",
        f"  predicted head accel at the peak {min(r['head_accel_at_peak_g'] for r in rows)}-{max(r['head_accel_at_peak_g'] for r in rows)} g (accel range 16 g)",
        f"Swing-mode swings: {len(sm)} ({len(full)} near-full, from 2026-11-01): speed = {r_eff:.3f} m x peak rate",
    ]
    by = {}
    for x in sm:
        day = x["session"][:10]
        by.setdefault(day, []).append(x["speed_mph"])
    for d, v in sorted(by.items()):
        lines.append(f"  {d}: {len(v)} swings, {min(v)}-{max(v)} mph, median {np.median(v):.1f}")
    lines.append(f"  all near-full: median {np.median([x['speed_mph'] for x in full]):.1f} mph, sd {np.std([x['speed_mph'] for x in full]):.1f}")
    open(OUT / "summary.txt", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    json.dump(dict(r_eff_m=r_eff, k_mean=k_mean, L=L_LED_HEAD, lie=LIE, proj=PROJ), open(OUT / "model.json", "w"), indent=1)

    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except ImportError:
        return
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    # left: speed vs filtered peak
    ax[0].scatter([r["filtered_peak_dps"] for r in rows], [r["head_speed_mph"] for r in rows], color="#2a6fdb", label="raw captures (model)", zorder=3)
    xs = np.linspace(900, 2100, 10)
    ax[0].plot(xs, np.radians(xs) * r_eff * MPH, color="#2a6fdb", lw=1, label=f"v = {r_eff:.2f} m x peak rate")
    ax[0].plot(xs, np.radians(xs) * R_NAIVE * MPH, color="#999", lw=1, ls="--", label=f"v = {R_NAIVE} m x peak rate (club + arm)")
    ax[0].set_xlabel("filtered peak rate (dps)"); ax[0].set_ylabel("clubhead speed (mph)"); ax[0].legend(fontsize=8); ax[0].grid(alpha=.3)
    ax[0].set_title("Speed model")
    days = sorted(by)
    ax[1].boxplot([by[d] for d in days], tick_labels=[d[5:] for d in days])
    ax[1].set_ylabel("estimated clubhead speed (mph)"); ax[1].set_title("Swing-mode swings by day (approach wedge)"); ax[1].grid(alpha=.3)
    fig.tight_layout(); fig.savefig(OUT / "step9_speed.png", dpi=150)


if __name__ == "__main__":
    main()
