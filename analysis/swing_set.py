"""Combine several sessions into one numbered swing set (e.g. a step split by USB unplugs).

    python3 analysis/swing_set.py 2026-11-01_ApproachWedge_01 2026-11-01_ApproachWedge_02 ...

Prints one row per swing in time order (overall #, session, swing, health, clipping, tempo,
address roll/loft from the calibrated accel with the Z offset re-solved from |g| = 1),
the spread of tempo / peak rate, and - if data/video/video_tempo.csv has frame picks for a
swing - the video tempo next to the sketch tempo (videos aligned to the sensor at impact).
Writes data/processed/<first session>_set.csv.
"""
import csv, math, statistics as st, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed"
sys.path.insert(0, str(ROOT / "tools"))
from session_corrections import load as load_corr, apply as apply_corr  # noqa: E402
OFF, SC = (0.010, 0.011, 0.157), (0.999, 1.002, 1.006)   # accel calibration, 2026-10-27


def address(r):
    a = [float(r[f"address_accel_g_{c}"]) for c in "xyz"]
    x, y = (a[0] - OFF[0]) / SC[0], (a[1] - OFF[1]) / SC[1]
    z = math.sqrt(max(0.0, 1 - x * x - y * y))            # Z offset drifts per power-up, so re-solve it
    return dict(x_g=x, y_g=y, z_g=z,
                roll_deg=math.degrees(math.asin(x)),     # + = heel up (+X -> heel)
                loft_deg=math.degrees(math.atan2(z, math.hypot(x, y))),  # as in Wiring and sensor settings
                z_offset_g=a[2] - z * SC[2])


CORR = load_corr()


def main(sessions):
    rows = []
    for s in sessions:
        f = RAW / s / "swings.csv"
        if not f.exists():
            print(f"{s}: no swings.csv, skipped")
            continue
        for r in csv.DictReader(open(f, encoding="utf-8")):
            r["session"] = s
            apply_corr(CORR, s, r, r.get("swing"))
            r.update(address(r))
            rows.append(r)
    rows.sort(key=lambda r: r["time"])
    vids = {}
    vf = ROOT / "data" / "video" / "video_tempo.csv"
    if vf.exists():
        for v in csv.DictReader(open(vf, encoding="utf-8")):
            vids[(v["session"], v["swing"])] = v

    hdr = ["#", "session", "sw", "time", "peak", "maxgyro", "gclip", "aclip", "i2c", "ovr",
           "back", "down", "ratio", "roll", "loft", "zoff", "notes"]
    print("  ".join(hdr))
    out = []
    for i, r in enumerate(rows, 1):
        mx = max(float(r[f"max_abs_gyro_dps_{c}"]) for c in "xyz")
        line = [i, r["session"][-2:], r["swing"], r["time"][11:19], r["peak_rate_dps"], f"{mx:.0f}",
                r["gyro_clip_samples"], r["accel_clip_samples"], r["i2c_read_failures"], r["timing_overruns"],
                r["backswing_ms"], r["downswing_ms"], r["tempo_ratio"],
                f"{r['roll_deg']:+.1f}", f"{r['loft_deg']:.1f}", f"{r['z_offset_g']:.3f}", r["notes"]]
        print("  ".join(str(x) for x in line))
        o = {"set_swing": i, **{k: r[k] for k in ("session", "swing", "time", "notes", "peak_rate_dps",
             "gyro_clip_samples", "accel_clip_samples", "i2c_read_failures", "timing_overruns",
             "tempo_start_ms", "tempo_top_ms", "tempo_peak_ms", "backswing_ms", "downswing_ms", "tempo_ratio")},
             "max_abs_gyro_dps": round(mx), "address_roll_deg": round(r["roll_deg"], 1),
             "address_loft_deg": round(r["loft_deg"], 1), "z_offset_g": round(r["z_offset_g"], 3)}
        v = vids.get((r["session"], r["swing"]))
        if v:
            fps, t0, tt, ti = float(v["fps"]), float(v["takeaway_frame"]), float(v["top_frame"]), float(v["impact_frame"])
            back, down = (tt - t0) / fps * 1000, (ti - tt) / fps * 1000
            # sensor events mapped onto video frames, aligning the sensor peak with video impact
            pk = float(r["tempo_peak_ms"])
            f_start = ti - (pk - float(r["tempo_start_ms"])) / 1000 * fps
            f_top = ti - (pk - float(r["tempo_top_ms"])) / 1000 * fps
            o.update(video_backswing_ms=round(back), video_downswing_ms=round(down),
                     video_ratio=round(back / down, 2),
                     sensor_start_frame=round(f_start, 1), sensor_top_frame=round(f_top, 1))
        out.append(o)

    for k in ("tempo_ratio", "backswing_ms", "downswing_ms", "peak_rate_dps"):
        x = [float(r[k]) for r in rows]
        print(f"{k}: min {min(x):g}  median {st.median(x):g}  max {max(x):g}  mean {st.mean(x):.2f}  sd {st.stdev(x):.2f}")
    found = sum(1 for r in rows if r["tempo_ratio"])
    print(f"tempo found {found}/{len(rows)}; gyro clipped on {sum(int(r['gyro_clip_samples']) > 0 for r in rows)}, "
          f"accel clipped on {sum(int(r['accel_clip_samples']) > 0 for r in rows)}; "
          f"i2c failures on {sum(int(r['i2c_read_failures']) > 0 for r in rows)} swings")
    if any("video_ratio" in o for o in out):
        print("\nvideo vs sensor (240 fps, aligned at impact)")
        for o in out:
            if "video_ratio" in o:
                print(f"  #{o['set_swing']}: video back {o['video_backswing_ms']} / down {o['video_downswing_ms']} ms, "
                      f"ratio {o['video_ratio']}  |  sensor {o['backswing_ms']} / {o['downswing_ms']}, ratio {o['tempo_ratio']}"
                      f"  |  sensor takeaway at frame {o['sensor_start_frame']}, top at frame {o['sensor_top_frame']}")
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{sessions[0]}_set.csv"
    keys = list(dict.fromkeys(k for o in out for k in o))
    with open(dest, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(out)
    print(f"\nwrote {dest.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
