#!/usr/bin/env python3
"""Accelerometer calibration for the MPU-6050 (project flow step 3).

Reads the v1 (Uno + MPU-6050) data/raw/*/statics.csv, fits the accelerometer calibration
from the v1 bench sessions and reports the corrected |g| of every v1 static test.
v2 sessions (XIAO + LSM6DSV320X, from 2026-11-24) are skipped: their statics have high-g and
freq_fine columns (and from sketch 0.5.3 a fw column), and their calibration is fitted on
the board itself (sketch command K; host test section 14 checks it against the bench data).

Three models, all of the form  corrected = M (raw - offset):
  sixpos  textbook 6-position formula: offset = (up + down) / 2, scale = (up - down) / 2
          per axis, from the six squared-up runs only
  diag    offset + scale per axis (6 params), least-squares fit of |corrected| = 1 g
          over all bench runs. Tilt-proof, because it only uses the magnitude.
  full    offset + symmetric 3x3 matrix (9 params): adds the cross-axis terms

The final values (diag, fit on all bench runs) go to data/processed/accel_calibration.json.
Pure Python, no numpy, so pyserial stays the only dependency.

Usage:  python3 analysis/accel_calibration.py
"""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"

# The six squared-up runs: (session, test) -> axis pointing up
SIX_POSITIONS = {
    ("2026-10-27_bench_01", 1): "+z",
    ("2026-10-27_bench_02", 1): "-z",
    ("2026-10-27_bench_04", 1): "+y",
    ("2026-10-27_bench_04", 2): "-y",
    ("2026-10-27_bench_04", 3): "-x",
    ("2026-10-27_bench_04", 4): "+x",
}
TRAIN_SESSIONS = {"2026-10-27_bench_01", "2026-10-27_bench_02", "2026-10-27_bench_04"}
TOLERANCE_G = 0.01  # target from the analysis plan: 1.00 g +/- 0.01


def is_v2(header, first_row):
    """A v2 board's statics.csv: the LSM6DSV320X still test adds high-g and sensor-clock columns
    that v1 never had; sketch 0.5.3 on also names the firmware."""
    cols = set(header or ())
    return bool(cols & {"hg_mean_g_x", "freq_fine", "rate_sensor_clock_hz"}) or \
        str((first_row or {}).get("fw", "")).startswith("swing_lab_v2")


def load_statics(skipped=None):
    """v1 statics only; v2 sessions go to `skipped` (a list) if given."""
    rows = []
    for path in sorted(RAW.glob("*/statics.csv")):
        with open(path, newline="") as f:
            rd = csv.DictReader(f)
            body = list(rd)
            if is_v2(rd.fieldnames, body[0] if body else None):
                if skipped is not None:
                    skipped.append(path.parent.name)
                continue
            for r in body:
                rows.append({
                    "session": path.parent.name,
                    "test": int(r["test"]),
                    "a": [float(r[f"accel_mean_g_{k}"]) for k in "xyz"],
                    "g": [float(r[f"gyro_mean_dps_{k}"]) for k in "xyz"],
                })
    return rows


# ---------- models ----------
# params: [ox, oy, oz, m_xx, m_yy, m_zz, m_xy, m_xz, m_yz]  (diag model keeps the last 3 at 0)

def apply(p, a):
    d = [a[i] - p[i] for i in range(3)]
    m = [[p[3], p[6], p[7]],
         [p[6], p[4], p[8]],
         [p[7], p[8], p[5]]]
    return [sum(m[i][j] * d[j] for j in range(3)) for i in range(3)]


def norm(v):
    return math.sqrt(sum(x * x for x in v))


def solve(A, b):
    """Gaussian elimination with partial pivoting."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        for r in range(c + 1, n):
            f = M[r][c] / M[c][c]
            for k in range(c, n + 1):
                M[r][k] -= f * M[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][k] * x[k] for k in range(r + 1, n))) / M[r][r]
    return x


def fit(samples, n_params):
    """Gauss-Newton on residual |M (a - o)| - 1 with a numeric Jacobian."""
    p = [0, 0, 0, 1, 1, 1, 0, 0, 0]
    free = list(range(n_params))
    for _ in range(50):
        r = [norm(apply(p, a)) - 1 for a in samples]
        J = []
        for a, r0 in zip(samples, r):
            row = []
            for k in free:
                q = p[:]
                q[k] += 1e-6
                row.append((norm(apply(q, a)) - 1 - r0) / 1e-6)
            J.append(row)
        JtJ = [[sum(J[i][u] * J[i][v] for i in range(len(J))) for v in range(len(free))]
               for u in range(len(free))]
        Jtr = [-sum(J[i][u] * r[i] for i in range(len(J))) for u in range(len(free))]
        step = solve(JtJ, Jtr)
        for k, s in zip(free, step):
            p[k] += s
        if max(abs(s) for s in step) < 1e-10:
            break
    return p


def sixpos(rows):
    up = {}
    for r in rows:
        pos = SIX_POSITIONS.get((r["session"], r["test"]))
        if pos:
            up[pos] = r["a"]
    p = [0, 0, 0, 1, 1, 1, 0, 0, 0]
    for i, k in enumerate("xyz"):
        hi, lo = up["+" + k][i], up["-" + k][i]
        p[i] = (hi + lo) / 2
        p[3 + i] = 1 / ((hi - lo) / 2)
    return p


def describe(p):
    scale = [1 / p[3 + i] for i in range(3)]
    return (f"offset {p[0]:+.4f} / {p[1]:+.4f} / {p[2]:+.4f} g, "
            f"scale {scale[0]:.4f} / {scale[1]:.4f} / {scale[2]:.4f}"
            + (f", cross xy/xz/yz {p[6]:+.4f} / {p[7]:+.4f} / {p[8]:+.4f}" if any(p[6:]) else ""))


def main():
    skipped = []
    rows = load_statics(skipped)
    if skipped:
        print(f"Skipped {len(skipped)} v2 session(s) (LSM6DSV320X; calibrated on the board with K): "
              f"{', '.join(skipped)}\n")
    bench = [r for r in rows if "_bench_" in r["session"]]
    train = [r for r in bench if r["session"] in TRAIN_SESSIONS]

    models = {
        "sixpos": sixpos(rows),
        "diag_train": fit([r["a"] for r in train], 6),
        "diag": fit([r["a"] for r in bench], 6),
        "full": fit([r["a"] for r in bench], 9),
    }

    print("Models")
    for name, p in models.items():
        print(f"  {name:10s} {describe(p)}")

    names = list(models)
    print("\n|g| per static test (raw, then each model). * = run used to fit diag_train")
    hdr = f"  {'session':22s} {'t':>2s} {'pos':>4s} {'raw':>6s} " + " ".join(f"{n:>10s}" for n in names)
    print(hdr)
    table = []
    for r in rows:
        pos = SIX_POSITIONS.get((r["session"], r["test"]), "")
        mags = {n: norm(apply(p, r["a"])) for n, p in models.items()}
        mark = "*" if r in train else " "
        print(f" {mark}{r['session']:22s} {r['test']:2d} {pos:>4s} {norm(r['a']):6.3f} "
              + " ".join(f"{mags[n]:10.3f}" for n in names))
        table.append({**r, "pos": pos, "raw": norm(r["a"]), **mags})

    def spread(sel, key):
        err = [abs(t[key] - 1) for t in sel]
        return max(err), math.sqrt(sum(e * e for e in err) / len(err))

    print("\nError | |g| - 1 |  (max / rms, g)")
    groups = {
        "bench_07 holdout (random angles)": [t for t in table if t["session"].endswith("bench_07")],
        "bench_08 holdout (after unplug)": [t for t in table if t["session"].endswith("bench_08")],
        "all bench": [t for t in table if "_bench_" in t["session"]],
        "on-club statics": [t for t in table if "_bench_" not in t["session"]],
    }
    for gname, sel in groups.items():
        cells = []
        for key in ["raw"] + names:
            mx, rms = spread(sel, key)
            cells.append(f"{key} {mx:.3f}/{rms:.3f}")
        print(f"  {gname:34s} " + "  ".join(cells))

    # Z offset per power-up, from the +Z/-Z pairs
    print("\nZ offset from +Z/-Z pairs (shows the power-up shift)")
    pairs = [("bench_01 + bench_02", ("2026-10-27_bench_01", 1), ("2026-10-27_bench_02", 1)),
             ("bench_08 t1 + t2", ("2026-10-27_bench_08", 1), ("2026-10-27_bench_08", 2))]
    by_key = {(r["session"], r["test"]): r for r in rows}
    for label, k_up, k_dn in pairs:
        up, dn = by_key[k_up]["a"][2], by_key[k_dn]["a"][2]
        print(f"  {label:20s} offset {(up + dn) / 2:+.4f} g, scale {(up - dn) / 2:.4f}")

    # Z offset that would make each static exactly 1 g, keeping the diag X/Y terms and
    # Z scale. Works from one still reading (e.g. address) as long as Z isn't near level.
    print("\nZ offset implied by |g| = 1 per static (diag X/Y + Z scale kept)")
    d = models["diag"]
    for t in table:
        cx, cy = (t["a"][0] - d[0]) * d[3], (t["a"][1] - d[1]) * d[4]
        rest = 1 - cx * cx - cy * cy
        if rest <= 0.05:  # Z within ~13 deg of level: badly conditioned
            continue
        cz = math.copysign(math.sqrt(rest), t["a"][2] - d[2])
        t["oz_implied"] = t["a"][2] - cz / d[5]
        print(f"  {t['session']:22s} t{t['test']}  {t['oz_implied']:+.4f} g")

    # Gyro bias across all statics: the sketch removes it at every arming
    print("\nGyro bias across all statics (°/s): min / max per axis")
    for i, k in enumerate("xyz"):
        vals = [r["g"][i] for r in rows]
        print(f"  {k}: {min(vals):+.3f} / {max(vals):+.3f}  (spread {max(vals) - min(vals):.2f})")

    final = models["diag"]
    OUT.mkdir(parents=True, exist_ok=True)
    out = {
        "model": "corrected_g = (raw_g - offset) / scale, per axis",
        "fit_on": sorted({r["session"] for r in bench}),
        "offset_g": {k: round(final[i], 4) for i, k in enumerate("xyz")},
        "scale": {k: round(1 / final[3 + i], 4) for i, k in enumerate("xyz")},
        "full_model_9param": {
            "note": "corrected = M (raw - offset), M symmetric",
            "offset_g": [round(x, 4) for x in models["full"][:3]],
            "M": [[round(models["full"][a], 5) for a in row]
                  for row in ([3, 6, 7], [6, 4, 8], [7, 8, 5])],
        },
        "per_static": [{"session": t["session"], "test": t["test"], "position": t["pos"],
                        "raw_mag_g": round(t["raw"], 4), "corrected_mag_g": round(t["diag"], 4),
                        "z_offset_implied_g": round(t["oz_implied"], 4) if "oz_implied" in t else None}
                       for t in table],
    }
    (OUT / "accel_calibration.json").write_text(json.dumps(out, indent=2) + "\n")
    print(f"\nFinal (diag, all bench): {describe(final)}")
    print(f"Wrote {OUT / 'accel_calibration.json'}")


if __name__ == "__main__":
    main()
