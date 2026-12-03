"""Step 7: sketch tempo vs 240 fps video, and which takeaway threshold fits the video.

Reads the frame picks in data/video/video_tempo.csv (takeaway, top, impact frames),
lines each video up with its swing's 200 Hz profile at impact (video impact = sensor
peak), and for several takeaway thresholds re-times the sketch's takeaway (top and peak
as the sketch found them). Scores every threshold against the notebook's goals
(Measurable performance goals: ratio mean error <= 4 % and every swing within 8 %;
backswing/downswing mean <= 10 ms and every swing within 25 ms).

Also prints the sensor rate at the moment the video shows the takeaway, and checks that
every pick lies in the clip's constant 240 fps part (iPhone slow-mo exports have a ramp
at the start/end where frames are not 1/240 s apart).

    python3 analysis/video_tempo_compare.py              # every video in video_tempo.csv
    python3 analysis/video_tempo_compare.py SESSION ...  # only those sessions

Writes data/processed/video_tempo_compare.csv.
"""
import csv, json, statistics as st, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from tempo_consistency import profile, start_at  # noqa: E402

THRESH = [20, 40, 60, 80, 100, 150, 200]
GOAL = dict(ratio=(4, 8), back=(10, 25), down=(10, 25))   # (mean, every swing); ratio in % of the video ratio


def slow_section(video):
    """Frame range where frame spacing is constant (the real 1/fps part). None if ffprobe fails."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "packet=pts", "-of", "csv=p=0", str(video)],
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    pts = []
    for l in out.split():
        try:
            pts.append(int(l.split(",")[0]))
        except ValueError:
            pass
    pts = sorted(t for t in pts if t >= 0)   # negative pts = hidden by the edit list, never shown
    d = [b - a for a, b in zip(pts, pts[1:])]
    if not d:
        return None
    common = st.mode(d)
    # longest run of evenly spaced frames
    best, start = (0, 0), 0
    for i in range(len(d) + 1):
        if i == len(d) or abs(d[i] - common) > 0.25 * common:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = i + 1
    return (best[0], best[1], len(pts))


def rate_at(prof, t):
    return min(prof, key=lambda p: abs(p[0] - t))[1]


def main(sessions):
    with open(ROOT / "data/video/video_tempo.csv") as f:
        picks = [r for r in csv.DictReader(f) if not sessions or r["session"] in sessions]
    rows = []
    for v in picks:
        d = ROOT / "data/raw" / v["session"]
        if not (d / "swings.csv").exists():          # report cut off by a USB drop: recovered copy
            d = ROOT / "data/processed/recovered" / v["session"]
        with open(d / "swings.csv") as f:
            sw = next((r for r in csv.DictReader(f) if r["swing"] == v["swing"]), None)
        if not sw or not sw["tempo_ratio"]:
            print(f"{v['session']} #{v['swing']}: no sketch tempo, skipped")
            continue
        fps = float(v["fps"])
        if v.get("impact_ms"):
            # real times from the frames' own timestamps (clips that drop frames)
            tk_ms, tp_ms, im_ms = (float(v[k]) for k in ("takeaway_ms", "top_ms", "impact_ms"))
        else:
            tk_ms, tp_ms, im_ms = (float(v[k]) / fps * 1000 for k in ("takeaway_frame", "top_frame", "impact_frame"))
        tk, tp, im = tk_ms * fps / 1000, tp_ms * fps / 1000, im_ms * fps / 1000
        vb, vd = tp_ms - tk_ms, im_ms - tp_ms
        prof = profile(d / sw["profile_file"])
        s20, top, peak = (int(sw[k]) for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms"))
        t_take = peak - (im - tk) / fps * 1000          # video takeaway on the sensor clock
        t_top = peak - (im - tp) / fps * 1000
        sec = None if v.get("impact_ms") else slow_section(ROOT / v["video"])
        flag = ""
        if sec:
            lo, hi, n = sec
            out = [k for k, fr in (("takeaway", tk), ("top", tp), ("impact", im)) if not lo <= fr <= hi]
            s_fr = im - (peak - s20) / 1000 * fps
            if s_fr < lo:
                out.append("sketch takeaway")
            flag = ("outside 240 fps part: " + ", ".join(out)) if out else ""
            flag += f" [constant frames {lo}-{hi} of {n}]"
        r = dict(session=v["session"], swing=v["swing"], video_back=vb, video_down=vd,
                 takeaway_diff_ms=(peak - (im_ms - tk_ms)) - s20,
                 video_ratio=vb / vd, rate_at_video_takeaway=rate_at(prof, t_take),
                 top_diff_ms=top - t_top, check=flag.strip())
        for thr in THRESH:
            s = s20 if thr == 20 else start_at(prof, thr, top)
            r[f"back@{thr}"] = top - s if s is not None else None
        r["down"] = peak - top
        rows.append(r)
    if not rows:
        print("no videos with picks")
        return

    print("per swing (video aligned to the sensor at impact)")
    for r in rows:
        print(f"  {r['session']} #{r['swing']}: video {r['video_back']:.0f}/{r['video_down']:.0f} ms ratio "
              f"{r['video_ratio']:.2f} | sketch down {r['down']} ms, top {r['top_diff_ms']:+.0f} ms vs video | "
              f"rate at video takeaway {r['rate_at_video_takeaway']} dps, video takeaway {r['takeaway_diff_ms']:+.0f} ms vs sketch  {r['check']}")
    ok_down = [r["down"] - r["video_down"] for r in rows]
    print(f"\ndownswing error (sketch - video): mean {st.mean(ok_down):+.0f} ms, max |{max(map(abs, ok_down)):.0f}| ms"
          f"  (goal mean <= {GOAL['down'][0]}, every swing <= {GOAL['down'][1]})")
    rv = [r["rate_at_video_takeaway"] for r in rows]
    print(f"sensor rate when the video shows takeaway: {min(rv)}-{max(rv)} dps (median {st.median(rv)})\n")

    print("thr  ratio err mean %  sd %  max|e| %  back err mean  max|e|  goals met")
    best = None
    for thr in THRESH:
        e_r, e_b = [], []
        for r in rows:
            b = r[f"back@{thr}"]
            if b is None:
                continue
            e_b.append(b - r["video_back"])
            e_r.append((b / r["down"] / r["video_ratio"] - 1) * 100)   # % of the video ratio
        if not e_r:
            continue
        sd = st.stdev(e_r) if len(e_r) > 1 else 0.0
        met = (abs(st.mean(e_r)) <= GOAL["ratio"][0] and max(map(abs, e_r)) <= GOAL["ratio"][1],
               abs(st.mean(e_b)) <= GOAL["back"][0] and max(map(abs, e_b)) <= GOAL["back"][1])
        print(f"{thr:>3}  {st.mean(e_r):+15.1f}  {sd:4.1f}  {max(map(abs, e_r)):8.1f}  {st.mean(e_b):+13.0f}  "
              f"{max(map(abs, e_b)):6.0f}  ratio {'yes' if met[0] else 'no '} back {'yes' if met[1] else 'no'}")
        if best is None or abs(st.mean(e_r)) < abs(best[1]):
            best = (thr, st.mean(e_r), sd)
    print(f"\nclosest mean: {best[0]} dps (ratio error {best[1]:+.1f} %, sd {best[2]:.1f} %). "
          "A steady error (small sd) can be fixed by the threshold; a large sd can't.")
    if len(rows) < 8:
        print(f"only {len(rows)} filmed swings: treat the threshold as a hint, not a decision.")

    out = ROOT / "data/processed/video_tempo_compare.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
