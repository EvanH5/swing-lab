#!/usr/bin/env python3
"""Step 8: tempo from a raw 1 kHz capture (data/raw/Raw N.csv), as the sketch would time it.

Runs swing_lab's swing-mode pipeline on the raw stream: gyro bias from the stillest
500 ms of the file, bias removal -> 3-point median per axis -> magnitude -> EMA 0.5 ->
max per 5 ms bin, trigger at 600 dps, stop 250 ms after the peak, then the sketch's
tempo search (tempo_replay.analyze_tempo, new valley rule) on the last 2.5 s of bins.
Times are ms from the first row of the file (the sample counter n, so lost samples
keep their place).

Usage:  python3 analysis/raw_tempo.py "Raw 8" "Raw 10" ...      No dependencies.
"""
import csv, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tempo_replay import analyze_tempo, BIN_MS

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
LSB = 16.4


def load(name):
    p = RAW / (name if name.endswith(".csv") else name + ".csv")
    rows = [r for r in csv.reader(open(p)) if len(r) == 9 and r[0] != "n"]
    n0 = int(rows[0][0])
    return [(int(r[0]) - n0, [int(r[6]), int(r[7]), int(r[8])]) for r in rows]


def still_bias(data, win=500):
    best = None
    for s in range(0, len(data) - win, 50):
        seg = data[s:s + win]
        m = [sum(g[i] for _, g in seg) / win for i in range(3)]
        spread = max(max(abs(g[i] - m[i]) for _, g in seg) for i in range(3)) / LSB
        if best is None or spread < best[0]:
            best = (spread, m, seg[0][0])
    return best


def run(name):
    data = load(name)
    spread, bias, at = still_bias(data)
    hist = [[0, 0, 0] for _ in range(3)]
    ema, bins, binmax, cnt = 0.0, [], 0.0, 0
    swinging, peak, peak_t, ema_t = False, 0.0, 0, []
    for t, g in data:
        ss = 0.0
        for i in range(3):
            h = hist[i]; h[2], h[1] = h[1], h[0]; h[0] = g[i] - bias[i]
            ss += sorted(h)[1] ** 2
        ema += 0.5 * (math.sqrt(ss) / LSB - ema)
        ema_t.append((t, ema))
        binmax = max(binmax, ema); cnt += 1
        if cnt == 5:
            bins.append(int(binmax + 0.5)); binmax, cnt = 0.0, 0
        if not swinging:
            if ema > 600: swinging, peak, peak_t = True, ema, t
        else:
            if ema > peak: peak, peak_t = ema, t
            if t - peak_t >= 250: break
    prof = bins[-500:]
    off = (len(bins) - len(prof)) * BIN_MS            # ms of the first profile bin
    res = analyze_tempo(prof, True)
    print(f"{name}: bias from {at/1000:.1f}-{(at+500)/1000:.1f} s (wobble {spread:.1f} dps), "
          f"peak {peak:.0f} dps at {peak_t/1000:.3f} s")
    if isinstance(res, str):
        print("   tempo:", res); return None
    s, tp, pk = (off + i * BIN_MS for i in res)
    back, down = tp - s, pk - tp
    print(f"   takeaway {s/1000:.3f} s  top {tp/1000:.3f} s  peak {pk/1000:.3f} s  "
          f"backswing {back} ms  downswing {down} ms  ratio {back/down:.2f}")
    return dict(file=name, takeaway=s, top=tp, peak=pk, back=back, down=down, ratio=back / down)


if __name__ == "__main__":
    for n in sys.argv[1:]:
        run(n)
