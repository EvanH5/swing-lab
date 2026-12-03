"""Takeaway rule sweep against face-on video (step 7, 2026-11-11).

Replays the sketch's takeaway search on each swing's logged 200 Hz profile (top and peak as
the sketch found them) with:
  - "thr N": last bin below N dps before the backswing maximum (the sketch's rule, N = 20 now)
  - "onset N": the thr-N point, then step back while the rate keeps falling (to where it
    started rising; stops at a rise of > 2 dps or 200 ms)
and scores each against the video picks in data/video/video_tempo.csv (rows with *_ms).
Then checks every logged swing (all sessions) for failures and big jumps vs the sketch.

    python3 analysis/threshold_sweep.py [SESSION ...]   (default: every face-on filmed swing)
"""
import csv, statistics as st, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from tempo_consistency import profile  # noqa: E402

THR = [5, 8, 10, 12, 15, 17, 20, 25, 30, 40]


def bmax_index(prof, top_ms):
    pre = [(t, v) for t, v in prof if t <= top_ms]
    return pre, max(range(len(pre)), key=lambda i: pre[i][1] if pre[i][0] < top_ms - 100 else -1)


def start_thr(prof, thr, top_ms):
    pre, i = bmax_index(prof, top_ms)
    for j in range(i, -1, -1):
        if pre[j][1] < thr:
            return pre[j][0], j, pre
    return None, None, pre


def start_onset(prof, thr, top_ms):
    t, j, pre = start_thr(prof, thr, top_ms)
    if t is None:
        return None
    k = j
    while k > 0 and pre[k - 1][1] <= pre[k][1] + 2 and pre[j][0] - pre[k - 1][0] <= 200:
        k -= 1
    return pre[k][0]


RULES = [(f"thr {n}", (lambda n: lambda p, top: start_thr(p, n, top)[0])(n)) for n in THR] + \
        [(f"onset {n}", (lambda n: lambda p, top: start_onset(p, n, top))(n)) for n in (15, 20, 30)]


def swings_with_video(sessions=None):
    out = []
    for v in csv.DictReader(open(ROOT / "data/video/video_tempo.csv")):
        if not v.get("impact_ms") or (sessions and v["session"] not in sessions):
            continue
        d = ROOT / "data/raw" / v["session"]
        if not (d / "swings.csv").exists():          # report cut off by a USB drop: recovered copy
            d = ROOT / "data/processed/recovered" / v["session"]
        sw = next(r for r in csv.DictReader(open(d / "swings.csv")) if r["swing"] == v["swing"])
        tk, tp, im = (float(v[k]) for k in ("takeaway_ms", "top_ms", "impact_ms"))
        out.append(dict(name=f"{v['session'][-5:]}#{v['swing']}", prof=profile(d / sw["profile_file"]),
                        top=int(sw["tempo_top_ms"]), peak=int(sw["tempo_peak_ms"]), s20=int(sw["tempo_start_ms"]),
                        vb=tp - tk, vd=im - tp, vtk_on_sensor=int(sw["tempo_peak_ms"]) - (im - tk)))
    return out


def main(sessions=None):
    S = swings_with_video(sessions)
    print(f"{len(S)} face-on filmed swings. Errors = sketch rule - video.\n")
    print(f"{'rule':<9} {'found':>5} {'take mean':>9} {'take sd':>7}  {'ratio mean %':>12} {'sd %':>5} {'max|e| %':>8}  ratio goals (mean<=4 %, all<=8 %)")
    res = []
    for name, f in RULES:
        et, er = [], []
        for s in S:
            st_ms = f(s["prof"], s["top"])
            if st_ms is None:
                continue
            et.append(st_ms - s["vtk_on_sensor"])
            down = s["peak"] - s["top"]
            er.append(((s["top"] - st_ms) / down / (s["vb"] / s["vd"]) - 1) * 100)
        res.append((name, len(et), st.mean(et), st.stdev(et), st.mean(er), st.stdev(er), max(map(abs, er))))
        print(f"{name:<9} {len(et):>5} {st.mean(et):>+8.0f}ms {st.stdev(et):>5.0f}ms  {st.mean(er):>+12.1f} {st.stdev(er):>5.1f} {max(map(abs, er)):>8.1f}  "
              f"{'mean ok' if abs(st.mean(er)) <= 4 else 'mean NO'}, {'all ok' if max(map(abs, er)) <= 8 else 'all NO'}")
    # same-downswing check: if the sketch's downswing were exact (video's), how good is the takeaway alone?
    print("\nTakeaway rule alone (ratio with the VIDEO downswing and top, only the start differs):")
    for name, f in RULES:
        er = []
        for s in S:
            st_ms = f(s["prof"], s["top"])
            if st_ms is None:
                continue
            vb_rule = (s["top"] - st_ms) + (s["vb"] - (s["top"] - s["vtk_on_sensor"]) - (s["top"] - (s["peak"] - (s["vd"]))) ) * 0
            # backswing with the rule's start but the video's top
            vtop_on_sensor = s["peak"] - s["vd"]
            er.append(((vtop_on_sensor - st_ms) / s["vb"] - 1) * 100)
        print(f"  {name:<9} ratio err mean {st.mean(er):+.1f} %  sd {st.stdev(er):.1f} %  max {max(map(abs, er)):.1f} %")

    # robustness on every logged swing
    print("\nAll logged swings (every session): start found? backswing change vs the logged sketch result")
    allsw = []
    for d in sorted((ROOT / "data/raw").iterdir()):
        f = d / "swings.csv"
        if not d.is_dir() or not f.exists():
            continue
        for r in csv.DictReader(open(f)):
            if not r.get("tempo_top_ms"):
                continue
            allsw.append((d.name, r["swing"], profile(d / r["profile_file"]), int(r["tempo_top_ms"]), int(r["tempo_start_ms"])))
    for name, f in RULES:
        if name not in ("thr 5", "thr 8", "thr 10", "thr 12", "thr 15", "thr 17", "thr 20", "onset 15", "onset 20"):
            continue
        miss, jumps, shifts = 0, [], []
        for sess, sw, prof, top, s20 in allsw:
            s = f(prof, top)
            if s is None or s <= prof[0][0] + 5:
                miss += 1
                continue
            shifts.append(s20 - s)
            if s20 - s > 150:
                jumps.append(f"{sess[5:]}#{sw}:{s20 - s}ms")
        print(f"  {name:<9} {len(allsw)} swings: start not in buffer {miss}; earlier than sketch by median {st.median(shifts):.0f} ms, "
              f"max {max(shifts)} ms; >150 ms earlier: {', '.join(jumps) if jumps else 'none'}")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
