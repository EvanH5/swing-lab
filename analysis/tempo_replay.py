#!/usr/bin/env python3
"""Replays swing_lab's analyzeTempo() on recorded swing profiles.

Reads data/raw/<session>/swing_NN.csv (the 200 Hz rate profile the sketch prints,
t_ms,rate_dps) and runs the tempo search exactly as the sketch does, with integer
maths like the AVR. Prints the old logic (valley search stops at the first rise of
more than hyst) next to the new one (it only stops once the valley is below 25 % of
the peak), and the tempo the sketch logged in swings.csv, so a change to the search
can be checked against old data.

Usage:  python3 analysis/tempo_replay.py                   every session with swings
        python3 analysis/tempo_replay.py 2026-10-28_approachwedge_02 [...]
Pure Python, no dependencies.
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"

BIN_MS = 5          # BIN_SAMPLES in the sketch
START_DPS = 20      # START_DPS
DEEP_DIV = 4        # new logic: valley must be below peak / DEEP_DIV before the search may stop


def load_profile(path):
    with open(path, newline="") as f:
        return [int(r["rate_dps"]) for r in csv.DictReader(f)]


def analyze_tempo(prof, deep_valley):
    """Returns (start, top, peak) in bins, or a reason string. Mirrors analyzeTempo()."""
    n = len(prof)
    if n < 40:
        return "buffer too short"

    def sm(i):                                  # 3-point mean, integer division like the C code
        vals = [prof[j] for j in (i - 1, i, i + 1) if 0 <= j < n]
        return sum(vals) // len(vals)

    pv, pk = -1, 0
    for i in range(n):
        v = sm(i)
        if v > pv:
            pv, pk = v, i

    hyst = max(pv // 20, 30)

    min_val, min_idx = pv, pk
    for i in range(pk - 1, -1, -1):
        v = sm(i)
        if v < min_val:
            min_val, min_idx = v, i
        elif v > min_val + hyst and (not deep_valley or min_val < pv // DEEP_DIV):
            break
    top = min_idx
    if pk - top < 20 or pk - top > 160:
        return "top of swing not found"

    max_val, max_idx = sm(top), top
    for i in range(top - 1, -1, -1):
        v = sm(i)
        if v > max_val:
            max_val, max_idx = v, i
        elif v < max_val - hyst:
            break
    if max_val < 2 * START_DPS:
        return "no backswing found"

    i = max_idx
    while i > 0 and sm(i) > START_DPS:
        i -= 1
    if i == 0 and sm(0) > START_DPS:
        return "takeaway start is before the buffer"
    return i, top, pk


def describe(res):
    if isinstance(res, str):
        return f"– ({res})"
    s, t, p = res
    back, down = (t - s) * BIN_MS, (p - t) * BIN_MS
    return f"{s * BIN_MS:>5} {t * BIN_MS:>5} {p * BIN_MS:>5}  {back / down:.2f}"


def logged(session_dir):
    path = session_dir / "swings.csv"
    if not path.exists():
        return {}
    with open(path, newline="") as f:
        return {r["profile_file"]: r for r in csv.DictReader(f)}


def replay(session_dir):
    files = sorted(session_dir.glob("swing_*.csv"))
    if not files:
        return 0
    log = logged(session_dir)
    print(f"\n{session_dir.name}")
    print(f"  {'file':<13} {'logged':>8}   {'old: start  top  peak ratio':<30} {'new: start  top  peak ratio'}")
    changed = 0
    for path in files:
        prof = load_profile(path)
        old, new = analyze_tempo(prof, False), analyze_tempo(prof, True)
        r = log.get(path.name, {})
        was = r.get("tempo_ratio") or "–"
        mark = "" if old == new else "  <- changed"
        changed += old != new
        print(f"  {path.name:<13} {was:>8}   {describe(old):<30} {describe(new)}{mark}")
    return changed


def main():
    names = sys.argv[1:]
    dirs = [RAW / n for n in names] if names else sorted(p for p in RAW.iterdir() if p.is_dir())
    total = 0
    for d in dirs:
        if not d.is_dir():
            print(f"! no session folder {d}")
            continue
        total += replay(d)
    print(f"\n{total} swing(s) changed by the new valley rule (times in ms from the start of the buffer)")


if __name__ == "__main__":
    main()
