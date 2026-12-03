"""Step 7: how consistent is the sketch's tempo, and how much of the spread
comes from the takeaway rule?

For every swing in the given sessions, re-times the takeaway from the logged
200 Hz profile with several start thresholds (the sketch uses 20 dps), keeping
the sketch's top and peak, and reports ratio spread per threshold. Also flags
pre-takeaway motion (max rate in the 500 ms before the start).

    python3 analysis/tempo_consistency.py SESSION [SESSION ...]
"""
import csv, statistics as st, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THRESH = [20, 40, 60, 100, 150]

def profile(path):
    with open(path) as f:
        r = csv.DictReader(f)
        out = []
        for x in r:  # skip rows cut or merged by a serial glitch (extra field, impossible rate)
            try:
                v = int(x["rate_dps"])
                if x.get(None) or not 0 <= v <= 3500:
                    continue
                out.append((int(x["t_ms"]), v))
            except (TypeError, ValueError):
                pass
        return out

def start_at(prof, thr, top_ms):
    # backswing max = highest rate between first bin and top (coarse; matches the
    # sketch for clean profiles), then last bin below thr before it.
    pre = [(t, v) for t, v in prof if t <= top_ms]
    i_max = max(range(len(pre)), key=lambda i: pre[i][1] if pre[i][0] < top_ms - 100 else -1)
    for i in range(i_max, -1, -1):
        if pre[i][1] < thr:
            return pre[i][0]
    return None

def main(sessions):
    rows = []
    for s in sessions:
        d = ROOT / "data/raw" / s
        with open(d / "swings.csv") as f:
            for sw in csv.DictReader(f):
                if not sw["tempo_ratio"]:
                    continue
                prof = profile(d / sw["profile_file"])
                start, top, peak = (int(sw[k]) for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms"))
                down = peak - top
                pre = [v for t, v in prof if start - 500 <= t < start]
                r = {"session": s, "swing": sw["swing"], "down": down,
                     "pre_max": max(pre) if pre else None, "logged": float(sw["tempo_ratio"])}
                for thr in THRESH:
                    st_ms = start if thr == 20 else start_at(prof, thr, top)
                    r[thr] = (top - st_ms) / down if st_ms is not None else None
                rows.append(r)

    print("#  session                       sw  pre500max  down  " + "  ".join(f"r@{t:<4}" for t in THRESH))
    for n, r in enumerate(rows, 1):
        print(f"{n:<2} {r['session']:<29} {r['swing']:<3} {str(r['pre_max']):>9} {r['down']:>5}  " +
              "  ".join(f"{r[t]:6.2f}" if r[t] else "   -  " for t in THRESH))
    print()
    for thr in THRESH:
        v = [r[thr] for r in rows if r[thr]]
        print(f"start {thr:>3} dps: n {len(v)}  median {st.median(v):.2f}  sd {st.stdev(v):.2f}  "
              f"range {min(v):.2f}-{max(v):.2f}  CV {100*st.stdev(v)/st.mean(v):.1f}%")
    d = [r["down"] for r in rows]
    print(f"downswing ms: median {st.median(d)}  sd {st.stdev(d):.0f}  range {min(d)}-{max(d)}")


if __name__ == "__main__":
    main(sys.argv[1:])
