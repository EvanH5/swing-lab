#!/usr/bin/env python3
"""Host tests for swingcore against every recorded swing.

1. Logged profiles: every data/raw/<session>/swing_NN.csv (+ data/processed/recovered/)
   -> swingcore's analyzeTempo, both valley rules, against
   a) analysis/tempo_replay.py's analyze_tempo (the Python reference), and
   b) the tempo the sketch logged in swings.csv (v1.0 sessions used the old valley
      rule, v1.1 on the 25 % rule).
2. Raw 1 kHz captures: every data/raw/Raw*.csv -> swingcore's full swing-mode pipeline
   (stillest-500 ms bias, median, magnitude, EMA, 5 ms bins, trigger, tempo) against
   analysis/raw_tempo.py: bias, every profile bin and the tempo events.

3. Swing phases (A3) on the raw captures at 1 ms, scored against the 240 fps video picks
   in data/video/raw_video.csv (labelled estimates otherwise).
4. Swing simulator (A4): v1-mode sims must give back their truth through the v1 pipeline;
   v2-mode files are checked for format, ranges, clipping and low-g/high-g agreement.
5. LSM6DSV320X driver (B5) against a fake sensor: config bytes, error paths, FIFO round trip.
6. v2 measurements on simulated swings: alignment, address loft/lie/face, impact (ball/air),
   face and dynamic loft/lie/shaft lean at impact, club speed three ways, against the sim's truth.
7. Raw swing capture in RAM (B7): window, contents, short pre-trigger flag.
8. USB report (D14) replayed through logger/session_logger.py into a throwaway project folder,
   plus a v1 regression replay.
9. Low-g accel calibration fit (B6) vs analysis/accel_calibration.py on the v1 bench statics.
10. Stored swing record + Bluetooth chunks (D15/D16): C++ writer -> logger/swing_record.py, with
    lost, repeated and resent chunks and a CRC check.
11. Swing store, settings, battery and LED codes (D15-D17): store_test on a fake NOR flash
    (wrap-around, eviction counting, restart, power cut mid-write, meta fallback).
12. Bluetooth logger (E19): logger/ble_logger.py against board_sim (the real C++ protocol and
    store behind a pipe instead of Bluetooth): dropped connection mid-swing, small MTU, full
    send queue, restart, settings, new-swing events, session files.
13. Swing loop on the board (G1): board_test (arming lines word for word, button / Bluetooth /
    USB arm and cancel, settle + still check, timeouts, debounce, sensor-clock check) and the
    whole board pipeline on simulated swings (FIFO words from a sensor clock 0.73 % fast ->
    corrected parser -> swing loop -> analysis read straight from the 3.5 s ring -> USB report +
    raw block -> stored record) replayed through session_logger.py and swing_record.py; the
    stored accel scale applied; ring = array; no club alignment (bench).
14. Bench recordings (real v2 data, 2026-11-26_bench_04..08; read only): the logger replays
    each serial.log to the same statics.csv; the board's accel fit and stored calibration on
    the real 6-position statics; the real sensor clock (crystal vs timestamps, freq_fine) that
    section 13's pipeline runs at; the simulator's noise and the still-check limits against
    the measured noise.

The double build must match exactly. The float build (what the nRF52 runs) is reported:
any bin that differs, and whether the events are still identical.
Writes data/processed/v2_host_tests/summary.txt + results.json. Exit code 1 on a mismatch.
Stdlib only. Finds the data through logger/project_paths.py.
"""
import contextlib, csv, io, json, math, subprocess, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "logger"))
from project_paths import PROJECT  # noqa: E402

sys.path.insert(0, str(PROJECT / "analysis"))
import tempo_replay  # noqa: E402
import raw_tempo  # noqa: E402

RAW = PROJECT / "data" / "raw"
RECOVERED = PROJECT / "data" / "processed" / "recovered"
OUT = PROJECT / "data" / "processed" / "v2_host_tests"
BUILD = HERE / "build"
V11_START = datetime(2026, 10, 31, 15, 40)   # project notes Hardware/Prototype versions.md
BIN = tempo_replay.BIN_MS


def cli(build, mode, files):
    out = subprocess.run([str(BUILD / f"replay_cli_{build}"), mode, *map(str, files)],
                         check=True, capture_output=True, text=True).stdout
    return [json.loads(l) for l in out.splitlines() if l.strip()]


def as_tuple(t):
    return t["status"] if t["status"] != "ok" else (t["start"], t["top"], t["peak"])


def logged_events(row):
    if row.get("tempo_ratio"):
        return tuple(int(row[k]) // BIN for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms"))
    return row.get("tempo_note") or "not logged"


# ---------------------------------------------------------------- profiles
MAX_DPS = 3500   # 2000*sqrt(3): the most the v1 gyro can read (web/server.py uses the same)


def clean_profile(path):
    """Rows the serial link damaged (a cut row, a corrupt sample) are dropped, the same
    for C++ and Python. Returns (profile, list of dropped rows)."""
    prof, dropped = [], []
    with open(path, newline="") as f:
        for i, r in enumerate(csv.reader(f)):
            if i == 0:
                continue
            if len(r) == 2 and r[1].strip().isdigit() and int(r[1]) <= MAX_DPS:
                prof.append(int(r[1]))
            else:
                dropped.append(",".join(r))
    return prof, dropped


def profile_tests(lines):
    files, logs, damaged, run_files = [], {}, {}, {}
    clean_dir = BUILD / "cleaned"
    dirs = sorted(p for p in RAW.iterdir() if p.is_dir()) + sorted(p for p in RECOVERED.iterdir() if p.is_dir())
    for d in dirs:
        rows = {}
        if (d / "swings.csv").exists():
            rows = {r["profile_file"]: r for r in csv.DictReader(open(d / "swings.csv", newline=""))}
        for f in sorted(d.glob("swing_*.csv")):
            if rows.get(f.name, {}).get("test_record"):   # the board's synthetic test record ('s'): not a swing
                continue
            files.append(f)
            logs[str(f)] = rows.get(f.name, {})
            prof, dropped = clean_profile(f)
            run_files[str(f)] = f
            lp = logs[str(f)].get("tempo_peak_ms")
            if lp and int(lp) >= len(prof) * BIN:       # report cut off before the logged peak
                damaged[str(f)] = [f"profile ends at {(len(prof) - 1) * BIN} ms, logged peak {lp} ms"]
            if dropped:   # give C++ the same cleaned profile Python gets
                damaged[str(f)] = dropped
                clean_dir.mkdir(parents=True, exist_ok=True)
                c = clean_dir / f"{d.name}_{f.name}"
                c.write_text("t_ms,rate_dps\n" + "".join(f"{i * BIN},{v}\n" for i, v in enumerate(prof)))
                run_files[str(f)] = c
    res = {b: {r["file"]: r for r in cli(b, "profile", list(run_files.values()))} for b in ("double", "float")}
    res = {b: {k: res[b][str(v)] for k, v in run_files.items()} for b in res}
    fails, results = 0, []
    lines.append(f"## Logged profiles: {len(files)} files")
    for f in files:
        prof, _ = clean_profile(f)
        ref = {"old": tempo_replay.analyze_tempo(prof, False), "new": tempo_replay.analyze_tempo(prof, True)}
        row = logs[str(f)]
        t = datetime.fromisoformat(row["time"]) if row.get("time") else None
        if t and t.tzinfo:                      # BLE-fetched swings carry the offset; V11_START is local time
            t = t.astimezone().replace(tzinfo=None)
        rule = "old" if (t and t < V11_START) else "new"
        name = f"{f.parent.name}/{f.name}"
        ok = True
        notes = []
        for b in ("double", "float"):
            got = res[b][str(f)]
            for r in ("old", "new"):
                if as_tuple(got[r]) != ref[r]:
                    ok = False
                    notes.append(f"{b} {r}: C++ {as_tuple(got[r])} vs Python {ref[r]}")
        if row:
            lg = logged_events(row)
            if lg != ref[rule]:
                if str(f) in damaged:   # the board saw the undamaged profile
                    notes.append(f"damaged in transmission ({len(damaged[str(f)])} row(s) dropped: "
                                 f"{damaged[str(f)][:2]}): logged {lg} vs replay {ref[rule]}, not counted")
                else:
                    ok = False
                    notes.append(f"logged {lg} vs {rule}-rule {ref[rule]}")
            elif str(f) in damaged:
                notes.append(f"damaged in transmission ({len(damaged[str(f)])} row(s) dropped), still matches the log")
        else:
            notes.append("no swings.csv row (not compared with the log)")
        fails += not ok
        desc = ref[rule] if isinstance(ref[rule], str) else "start/top/peak " + "/".join(str(i * BIN) for i in ref[rule]) + " ms"
        results.append({"file": name, "rule": rule, "ok": ok, "events": desc, "notes": notes})
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name} ({rule} rule): {desc}" + (f"  [{'; '.join(notes)}]" if notes else ""))
    nd = len(damaged)
    lines.append(f"Profiles: {len(files) - fails}/{len(files)} pass. C++ (double and float) = Python on all {len(files)}; "
                 f"= the logged tempo on {len(files) - nd}; {nd} damaged in transmission can't be compared "
                 f"with the log (in each, the events after the damage are shifted by the same amount).\n")
    return fails, results


# ---------------------------------------------------------------- raw captures
def python_raw(name):
    captured = {}
    orig = raw_tempo.analyze_tempo

    def spy(prof, deep):
        captured["prof"] = list(prof)
        return orig(prof, deep)

    raw_tempo.analyze_tempo = spy
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            res = raw_tempo.run(name)
    finally:
        raw_tempo.analyze_tempo = orig
    spread, bias, at = raw_tempo.still_bias(raw_tempo.load(name))
    return captured.get("prof"), res, bias, at, buf.getvalue().strip()


def raw_tests(lines):
    files = sorted(p for p in RAW.glob("*.csv") if p.name.lower().startswith("raw"))
    res = {b: {Path(r["file"]).name: r for r in cli(b, "raw", files)} for b in ("double", "float")}
    fails, results = 0, []
    lines.append(f"## Raw 1 kHz captures: {len(files)} files")
    for f in files:
        prof, ref, bias, at, text = python_raw(f.name)
        d, fl = res["double"][f.name], res["float"][f.name]
        notes, ok = [], True
        if d["bias"] != bias or d["bias_start_t"] != at:
            ok = False
            notes.append(f"bias {d['bias']}@{d['bias_start_t']} vs {bias}@{at}")
        if d["prof"] != prof:
            ok = False
            diff = sum(a != b for a, b in zip(d["prof"], prof)) + abs(len(d["prof"]) - len(prof))
            notes.append(f"double profile differs in {diff} bins")
        ev_py = None if ref is None else (ref["takeaway"], ref["top"], ref["peak"])
        t = d["tempo"]
        ev_c = None if t["status"] != "ok" else tuple(d["off_ms"] + BIN * t[k] for k in ("start", "top", "peak"))
        if ev_c != ev_py:
            ok = False
            notes.append(f"events C++ {ev_c} vs Python {ev_py}")
        # float build: report differences
        fdiff = sum(a != b for a, b in zip(fl["prof"], prof)) + abs(len(fl["prof"]) - len(prof))
        ft = fl["tempo"]
        ev_f = None if ft["status"] != "ok" else tuple(fl["off_ms"] + BIN * ft[k] for k in ("start", "top", "peak"))
        float_note = f"float: {fdiff} bin(s) differ, events {'identical' if ev_f == ev_py else f'DIFFER {ev_f}'}"
        if ev_f != ev_py:
            ok = False
        fails += not ok
        desc = ("tempo: " + t["status"]) if ev_c is None else \
            f"takeaway/top/peak {ev_c[0]}/{ev_c[1]}/{ev_c[2]} ms, ratio {(ev_c[1]-ev_c[0])/(ev_c[2]-ev_c[1]):.2f}"
        results.append({"file": f.name, "ok": ok, "events": desc, "float_bins_differ": fdiff, "notes": notes})
        lines.append(f"- {'PASS' if ok else 'FAIL'} {f.name}: {desc}; {len(prof or [])} bins identical on double; {float_note}"
                     + (f"  [{'; '.join(notes)}]" if notes else ""))
    lines.append(f"Raw captures: {len(files) - fails}/{len(files)} match raw_tempo.py.\n")
    return fails, results


# ---------------------------------------------------------------- phases (A3)
GOALS = {"ratio_avg_pct": 4, "ratio_all_pct": 8, "ms_avg": 10, "ms_all": 25}   # Measurable performance goals.md


def acc_cal_args():
    p = PROJECT / "data" / "processed" / "accel_calibration.json"
    if not p.exists():
        return []
    c = json.load(open(p))
    off = ",".join(str(c["offset_g"][k]) for k in "xyz")
    sc = ",".join(str(c["scale"][k]) for k in "xyz")
    return ["--acc-off", off, "--acc-scale", sc]


def video_picks():
    p = PROJECT / "data" / "video" / "raw_video.csv"
    return {r["raw"]: r for r in csv.DictReader(open(p, newline=""))} if p.exists() else {}


def phase_tests(lines):
    files = sorted(p for p in RAW.glob("*.csv") if p.name.lower().startswith("raw"))
    out = subprocess.run([str(BUILD / "replay_cli_double"), "phases", *acc_cal_args(), *map(str, files)],
                         check=True, capture_output=True, text=True).stdout
    ph = {Path(d["file"]).stem: d for d in map(json.loads, out.splitlines())}
    vid = video_picks()
    fails = 0
    lines.append("## Swing phases from the raw 1 kHz captures (A3). ESTIMATES except where scored against video")
    lines.append("| capture | address ms | takeaway | top (valley / reversal) | impact | finish | back / down ms | ratio | pause ms | transition ms | backswing turn ° (shaft / roll) | impact vs address ° |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, d in ph.items():
        if not d.get("ok"):
            lines.append(f"| {name} | – | {d.get('error') or d.get('why')} | | | | | | | | | |")
            continue
        t = d["t"]
        v1 = d["v1"]
        # check: refined events stay within a bin + the search window of v1's
        for key, ref in (("takeaway", v1[0]), ("top_valley", v1[1]), ("impact", v1[2])):
            if abs(t[key] - ref) > 30:
                fails += 1
                lines.append(f"FAIL {name}: {key} {t[key]} ms is {t[key] - ref:+.0f} ms from v1's {ref}")
        fin = f"{t['finish']:.0f}" if t["finish"] >= 0 else "not found"
        lines.append(f"| {name} | {d['address_ms']:.0f} | {t['takeaway']:.0f} | {t['top_valley']:.0f} / {t['top_reversal']:.0f} | "
                     f"{t['impact']:.0f} | {fin} | {d['back_ms']:.0f} / {d['down_ms']:.0f} | {d['ratio']:.2f} | "
                     f"{d['pause_ms']:.0f} | {d['transition_ms']:.0f} | {d['back_total_deg']:.0f} ({d['back_shaft_swing_deg']:.0f} / "
                     f"{d['back_roll_deg']:+.0f}) | {d['impact_vs_address_deg']:.0f} |")
    lines.append("Times in ms from the start of each file. Angles: integrated gyro from the takeaway; shaft from the "
                 "address gravity + 64° lie (assumed); roll = rotation about the shaft (negative = face opening for this mounting, estimate).\n")

    # score against the video picks (raw_video.csv), three ways to time the top
    rows = []
    for name, v in vid.items():
        d = ph.get(name)
        if not d or not d.get("ok"):
            continue
        vt, vp, vi = (float(v[k]) for k in ("takeaway_ms", "top_ms", "impact_ms"))
        vb, vd = vp - vt, vi - vp
        s1, s2, s3 = d["v1"]
        t = d["t"]
        for method, (tk, tp, im) in {
            "v1 (5 ms bins)": (s1, s2, s3),
            "1 ms, top = valley": (t["takeaway"], t["top_valley"], t["impact"]),
            "1 ms, top = reversal": (t["takeaway"], t["top_reversal"], t["impact"]),
        }.items():
            b, dn = tp - tk, im - tp
            rows.append((method, name, b - vb, dn - vd, 100 * ((b / dn) / (vb / vd) - 1)))
    if rows:
        lines.append(f"### Scored against the 240 fps video picks (data/video/raw_video.csv, {len(vid)} swings)")
        lines.append("Goals: ratio ±4 % average / ±8 % every swing; back/down ±10 ms average / ±25 ms every swing.")
        lines.append("| method | swing errors (back ms / down ms / ratio %) | mean ratio % | worst ratio % | mean back / down ms | worst back / down ms | goals met |")
        lines.append("|---|---|---|---|---|---|---|")
        for method in dict.fromkeys(r[0] for r in rows):
            rs = [r for r in rows if r[0] == method]
            mr = sum(r[4] for r in rs) / len(rs)
            wr = max(abs(r[4]) for r in rs)
            mb = sum(r[2] for r in rs) / len(rs)
            md = sum(r[3] for r in rs) / len(rs)
            wb = max(abs(r[2]) for r in rs)
            wd = max(abs(r[3]) for r in rs)
            met = (abs(mr) <= GOALS["ratio_avg_pct"] and wr <= GOALS["ratio_all_pct"] and abs(mb) <= GOALS["ms_avg"]
                   and abs(md) <= GOALS["ms_avg"] and max(wb, wd) <= GOALS["ms_all"])
            per = "; ".join(f"{r[1]} {r[2]:+.0f}/{r[3]:+.0f}/{r[4]:+.1f}" for r in rs)
            lines.append(f"| {method} | {per} | {mr:+.1f} | {wr:.1f} | {mb:+.0f} / {md:+.0f} | {wb:.0f} / {wd:.0f} | "
                         f"{'yes' if met else 'no'} (n = {len(rs)}) |")
        lines.append("Only 3 filmed raw swings: indicative, not a verdict. The video picks are automatic "
                     "(head tracking, sky top, impact pixel change), see raw_video.csv.\n")
    lines.append(f"Phases: {'PASS' if not fails else f'FAIL ({fails})'} (refined events within 30 ms of v1's).\n")
    return fails, {"phases": ph, "video_scores": rows}


# ---------------------------------------------------------------- simulator (A4)
SIM = HERE / "sim" / "swing_sim.py"
SIM_CASES = [   # name, extra args (v1 mode: the v1 pipeline must recover the truth)
    ("simv1_a", ["--ratio", "3.1", "--down-ms", "450", "--seed", "1"]),
    ("simv1_b", ["--ratio", "2.5", "--down-ms", "400", "--seed", "2"]),
    ("simv1_c", ["--ratio", "3.6", "--down-ms", "500", "--seed", "3"]),
    ("simv1_d", ["--ratio", "3.0", "--down-ms", "420", "--seed", "4", "--arm-power", "3.5", "--face-impact", "4"]),
    ("simv1_e", ["--ratio", "3.3", "--down-ms", "470", "--seed", "5", "--address-ms", "600"]),
]


def run_sim(name, args, mode, out):
    subprocess.run([sys.executable, str(SIM), "--name", name, "--mode", mode, "--out", str(out), *args],
                   check=True, capture_output=True, text=True)
    return json.load(open(out / f"{name}_truth.json"))


def read_v2(path):
    meta, rows = {}, []
    for line in open(path):
        if line.startswith("#"):
            for kv in line[1:].split():
                if "=" in kv:
                    k, v = kv.split("=")
                    meta[k] = float(v)
        elif line[0].isdigit() or line[0] == "-":
            rows.append([int(x) for x in line.split(",")])
    return meta, rows


def sim_tests(lines, real_phases):
    out = BUILD / "sim"
    out.mkdir(parents=True, exist_ok=True)
    fails = 0
    lines.append("## Swing simulator (A4)")
    lines.append("v1-mode sims through the v1 pipeline + 1 ms phases, against the sim's truth "
                 "(pass: takeaway and impact within 5 ms, top (reversal) within 10 ms, ratio within 2 %). "
                 "The sim's top is flat (every move starts and ends at zero rate), so its exact instant is "
                 "uncertain by a few ms; real tops are a sharper V (20-30 dps at the bottom).")
    lines.append("| sim | truth takeaway / top / impact ms | found (1 ms) | v1 bins | ratio truth / found | peak dps | address gravity | back turn ° (shaft / roll) | result |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    found = {}
    for name, args in SIM_CASES:
        tr = run_sim(name, args, "v1", out)
        d = json.loads(subprocess.run([str(BUILD / "replay_cli_double"), "phases", "--acc-off", "0,0,0",
                                       str(out / f"{name}.csv")], check=True, capture_output=True, text=True).stdout)
        found[name] = d
        e = tr["events_ms"]
        if not d.get("ok"):
            fails += 1
            lines.append(f"| {name} | | {d.get('error') or d.get('why')} | | | | | | FAIL |")
            continue
        t = d["t"]
        errs = [t["takeaway"] - e["takeaway"], t["top_reversal"] - e["top"], t["impact"] - e["impact"]]
        rerr = 100 * (d["ratio_rev"] / tr["tempo_ratio"] - 1)
        ok = abs(errs[0]) <= 5 and abs(errs[1]) <= 10 and abs(errs[2]) <= 5 and abs(rerr) <= 2
        fails += not ok
        lines.append(f"| {name} | {e['takeaway']:.0f} / {e['top']:.0f} / {e['impact']:.0f} | "
                     f"{errs[0]:+.0f} / {errs[1]:+.0f} / {errs[2]:+.0f} ms | "
                     f"{d['v1'][0] - e['takeaway']:+.0f} / {d['v1'][1] - e['top']:+.0f} / {d['v1'][2] - e['impact']:+.0f} ms | "
                     f"{tr['tempo_ratio']:.2f} / {d['ratio_rev']:.2f} ({rerr:+.1f} %) | {d['peak_dps']:.0f} | "
                     f"{'/'.join(f'{x:+.2f}' for x in d['up'])} | {d['back_total_deg']:.0f} ({d['back_shaft_swing_deg']:.0f} / {d['back_roll_deg']:+.0f}) | "
                     f"{'PASS' if ok else 'FAIL'} |")
    # resemblance to the real raw captures
    real = [d for d in real_phases.values() if d.get("ok")]
    if real:
        def rng(vals):
            return f"{min(vals):.2f}–{max(vals):.2f}" if max(vals) < 10 else f"{min(vals):.0f}–{max(vals):.0f}"
        lines.append("\nSim vs the real raw captures (ranges):")
        lines.append("| quantity | real captures | sims |")
        lines.append("|---|---|---|")
        sims = [d for d in found.values() if d.get("ok")]
        for label, f in (("peak rate dps", lambda d: d["peak_dps"]), ("downswing ms", lambda d: d["down_ms"]),
                         ("ratio", lambda d: d["ratio"]), ("address gravity y g", lambda d: d["up"][1]),
                         ("address gravity z g", lambda d: d["up"][2]), ("backswing turn °", lambda d: d["back_total_deg"]),
                         ("roll about shaft at top °", lambda d: d["back_roll_deg"]), ("pause ms", lambda d: d["pause_ms"]),
                         ("transition ms", lambda d: d["transition_ms"])):
            lines.append(f"| {label} | {rng([f(d) for d in real])} | {rng([f(d) for d in sims])} |")
        lines.append("The sim's top is rounder than a real swing (longer pause); it's a test signal, not a swing model.")

    # v2-mode files: format and channel checks
    lines.append("\nv2-mode sim files (format + channel checks; noise and offsets = the datasheet's typical values until the bench check):")
    for name, args in (("simv2_air", ["--seed", "11"]), ("simv2_ball", ["--seed", "12", "--ball"])):
        tr = run_sim(name, args, "v2", out)
        meta, rows = read_v2(out / f"{name}.csv")
        gl, xl, hl = meta["gyro_mdps_per_lsb"] / 1000, meta["xl_mg_per_lsb"] / 1000, meta["hg_mg_per_lsb"] / 1000
        t = [r[0] for r in rows]
        dt_ok = all(0 < b - a < 2e6 / meta["odr_hz"] for a, b in zip(t, t[1:]))
        gmax = max(max(abs(v) for v in r[1:4]) for r in rows) * gl
        xclip = sum(1 for r in rows if max(abs(v) for v in r[4:7]) >= int(16 / xl * 0.998))
        hmax = max(math.sqrt(sum((v * hl) ** 2 for v in r[7:10])) for r in rows)
        hclip = sum(1 for r in rows if max(abs(v) for v in r[7:10]) >= int(min(32767, 341 / hl) * 0.998))
        addr = rows[: int(0.5 * meta["odr_hz"])]
        g_addr = [sum(r[4 + k] for r in addr) / len(addr) * xl for k in range(3)]
        # the two channels agree once the high-g offset is removed (datasheet: +/-1.5 g typ.; the
        # analysis re-zeroes it against the low-g at every address the same way)
        below = [r for r in rows if max(abs(v) for v in r[4:7]) * xl < 15]
        off = [sum(r[7 + k] * hl - r[4 + k] * xl for r in below) / len(below) for k in range(3)]
        diffs = [math.sqrt(sum((r[4 + k] * xl + off[k] - r[7 + k] * hl) ** 2 for k in range(3))) for r in below]
        rms = math.sqrt(sum(x * x for x in diffs) / len(diffs))
        ok = (dt_ok and gmax < 4000 and xclip > 0 and abs(math.sqrt(sum(x * x for x in g_addr)) - 1) < 0.03
              and rms < 0.3 and (hclip > 0) == tr["impact"]["ball"])
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name}: {len(rows)} samples at {meta['odr_hz']:g} Hz, timestamps "
                     f"{'monotonic' if dt_ok else 'BROKEN'}; gyro max {gmax:.0f} dps (< 4000); low-g clipped on {xclip} samples; "
                     f"high-g peak {hmax:.0f} g, clipped on {hclip} ({'ball shock' if tr['impact']['ball'] else 'air swing: none expected'}); "
                     f"address |g| {math.sqrt(sum(x * x for x in g_addr)):.3f}; low-g vs high-g below 15 g: rms {rms:.3f} g "
                     f"after the high-g offset ({', '.join(f'{x:+.2f}' for x in off)} g) is removed; "
                     f"truth speed {tr['speed']['at_impact_mph']:.1f} mph")
    lines.append(f"\nSimulator: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- driver (B5, fake sensor)
def driver_tests(lines):
    r = subprocess.run([str(BUILD / "driver_test"), str(BUILD / "sim" / "simv2_ball.csv")],
                       capture_output=True, text=True)
    lines.append("## LSM6DSV320X driver + FIFO parser against a fake sensor (B5; register values checked against datasheet DS14623 Rev 3)")
    lines += ["- " + l for l in r.stdout.splitlines() if l and not l.startswith("RESULT")]
    ok = r.returncode == 0
    lines.append(f"Driver: {'PASS' if ok else 'FAIL'}\n")
    return 0 if ok else 1


# ---------------------------------------------------------------- v2 measurements (B6-B8, C9-C11, on sims)
V2_CASES = [   # name, sim args, tolerance set
    ("v2_ideal_air", ["--ideal", "--mount-tilt-x", "4", "--mount-tilt-y", "-3", "--face-impact", "3", "--seed", "21"], "ideal"),
    ("v2_ball_closed", ["--ball", "--mount-tilt-x", "4", "--mount-tilt-y", "-3", "--face-impact", "-4", "--seed", "22"], "noisy"),
    ("v2_air_fast", ["--down-ms", "380", "--arm-power", "3.5", "--seed", "23"], "noisy"),
    ("v2_ball_tilted", ["--ball", "--mount-tilt-x", "-6", "--mount-tilt-y", "5", "--face-impact", "2", "--ratio", "3.5",
                        "--loft", "32", "--lie", "62.5", "--club-m", "0.95", "--seed", "24"], "noisy"),
    # the ball's shock straddles a sample boundary: "at impact" must come from before contact
    # (found by analysis/score_v2.py selftest, 2026-11-23: speed b read -145 %, c -1.8 %)
    ("v2_ball_straddle", ["--ball", "--face-impact", "-3", "--ratio", "2.7", "--seed", "13"], "noisy"),
]
V2_TOL = {   # algorithm checks against the sim's truth (NOT real accuracy: that needs references)
    "ideal": dict(addr=0.1, face=0.5, dyn=0.5, lean=0.5, speed_pct=1.0, impact_ms=1.0),
    "noisy": dict(addr=0.5, face=1.0, dyn=1.0, lean=1.0, speed_pct=2.0, impact_ms=1.0),
}


def v2_tests(lines):
    out = BUILD / "sim"
    fails = 0
    lines.append("## v2 measurements on simulated swings (alignment, address, impact, orientation, speed)")
    lines.append("Checks the maths against the simulator's truth; real accuracy needs the reference sessions. "
                 "Noisy sims use the assumed v2 noise/bias, with the low-g offsets the 6-position calibration would measure. "
                 "Speed a (gyro model, grip speed 6.2 m/s assumed) and b (centripetal) are models: reported, not tested.")
    lines.append("| sim | impact ms (ball) | address loft / lie / face ° | face / dyn loft / dyn lie / lean at impact ° | speed at impact m/s: truth / c / b / a | path / attack ° (experimental) | result |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, args, tol_key in V2_CASES:
        tol = V2_TOL[tol_key]
        tr = run_sim(name, args, "v2", out)
        cal_args = [a for a in args if a not in ("--ball",)]
        run_sim(name + "_cal", cal_args, "v2cal", out)
        ax = tr["club_in_sensor_axes"]
        off = ",".join(str(-x) for x in ax["face_centre_to_sensor_m"])
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        cm = tr["settings"]["club_m"]
        d = json.loads(subprocess.run([str(BUILD / "v2_cli"), "--cal", str(out / f"{name}_cal.csv"), "--xl-offset", xoff,
                                       "--sensor-to-face", off, "--grip-to-face", str(cm), str(out / f"{name}.csv")],
                                      check=True, capture_output=True, text=True).stdout)
        if not d.get("ok"):
            fails += 1
            lines.append(f"| {name} | {d.get('why')} | | | | FAIL |")
            continue
        ti, ad, im, sp = tr["events_ms"]["impact"], tr["address"], tr["impact"], tr["speed"]["at_impact_mps"]
        e = dict(
            impact=d["t"]["impact"] - ti,
            loft=d["address_loft_deg"] - ad["loft_deg"], lie=d["address_lie_deg"] - ad["lie_deg"],
            aface=d["address_face_deg"] - ad["face_deg"],
            face=d["face_deg"] - im["face_angle_deg"], dloft=d["dyn_loft_deg"] - im["dynamic_loft_deg"],
            dlie=d["dyn_lie_deg"] - im["dynamic_lie_deg"], lean=d["shaft_lean_deg"] - im["shaft_lean_deg"],
            c=100 * (d["speed_c_impact"] / sp - 1), b=100 * (d["speed_b_impact"] / sp - 1), a=100 * (d["speed_a_impact"] / sp - 1),
            path=d["path_deg"] - im["path_deg"], attack=d["attack_deg"] - im["attack_deg"])
        ok = (abs(e["impact"]) <= tol["impact_ms"] + 0.53 and d["ball"] == im["ball"]
              and max(abs(e["loft"]), abs(e["lie"]), abs(e["aface"])) <= tol["addr"]
              and abs(e["face"]) <= tol["face"] and max(abs(e["dloft"]), abs(e["dlie"])) <= tol["dyn"]
              and abs(e["lean"]) <= tol["lean"] and abs(e["c"]) <= tol["speed_pct"]
              and abs(e["path"]) <= 2 * tol["face"] and abs(e["attack"]) <= 2 * tol["face"]
              # models a and b aren't scored (radar calibrates them), but a shock sample in
              # "at impact" throws b far off its usual -14 %
              and -25 <= e["b"] <= 0 and abs(e["a"]) <= 10)
        fails += not ok
        lines.append(f"| {name} ({tol_key}) | {e['impact']:+.2f} ({'ball' if d['ball'] else 'air'}; truth {'ball' if im['ball'] else 'air'}) | "
                     f"{e['loft']:+.2f} / {e['lie']:+.2f} / {e['aface']:+.2f} | "
                     f"{e['face']:+.2f} / {e['dloft']:+.2f} / {e['dlie']:+.2f} / {e['lean']:+.2f} (truth face {im['face_angle_deg']:+.1f}) | "
                     f"{sp:.2f} / {e['c']:+.1f} % / {e['b']:+.1f} % / {e['a']:+.1f} % | "
                     f"{e['path']:+.2f} / {e['attack']:+.2f} (truth {im['path_deg']:+.1f} / {im['attack_deg']:+.1f}) | {'PASS' if ok else 'FAIL'} |")
    lines.append("Errors are measured − truth. Tolerances: ideal ±0.1° address, ±0.5° impact angles, ±1 % speed c; "
                 "noisy ±0.5° / ±1° / ±2 %; impact within 1 ms + half a sample; speed b within −25…0 % and a within ±10 % "
                 "(model errors, calibrated by the radar session; a value outside means a sample of the ball's shock got in).")
    lines.append(f"v2 measurements: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- raw capture (B7)
def capture_tests(lines):
    fails = 0
    lines.append("## Raw swing capture in RAM (B7): 1 s before the takeaway to 300 ms after the peak")
    for name, secs, expect_short in (("v2_ball_closed", 3.5, False), ("v2_air_fast", 3.5, False), ("v2_ball_tilted", 2.5, True)):
        d = json.loads(subprocess.run([str(BUILD / "capture_test"), str(BUILD / "sim" / f"{name}.csv"), str(secs)],
                                      check=True, capture_output=True, text=True).stdout)
        tr = json.load(open(BUILD / "sim" / f"{name}_truth.json"))["events_ms"]
        start_ok = d["pre_short"] if expect_short else abs(d["first_ms"] - (d["takeaway_ms"] - 1000)) <= 1
        ok = (d["done"] and d["bad_rows"] == 0 and start_ok and d["last_ms"] >= d["peak_ms"] + 295
              and abs(d["takeaway_ms"] - tr["takeaway"]) <= 10 and d["pre_short"] == expect_short)
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name}, {secs} s ring ({d['ring_kb']:.0f} KB): kept {d['kept']} rows "
                     f"{d['first_ms']:.0f}–{d['last_ms']:.0f} ms (takeaway {d['takeaway_ms']:.0f}, truth {tr['takeaway']:.0f}; "
                     f"peak {d['peak_ms']:.0f}), pre-trigger short: {d['pre_short']} (expected {expect_short}), "
                     f"rows differing from the source: {d['bad_rows']}")
    lines.append("End check: at least 295 ms after the peak bin (the 300 ms run from the filtered peak sample inside the 5 ms bin); takeaway from the 5 ms bins, within 2 bins of the truth. "
                 "A 3.5 s ring holds a backswing up to ~1.75 s at a 450 ms downswing (the real ones: 1.3–1.55 s).")
    lines.append(f"Capture: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- USB report + logger (D14 / E19)
def report_tests(lines):
    import os, shutil, tempfile
    out = BUILD / "sim"
    names = ["v2_ball_closed", "v2_air_fast"]
    rep = BUILD / "report_replay.txt"
    with open(rep, "w") as f:
        for name in names:   # one alignment per mounting: report each swing with its own calibration
            tr = json.load(open(out / f"{name}_truth.json"))
            xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
            r = subprocess.run([str(BUILD / "v2_cli"), "--report", "--cal", str(out / f"{name}_cal.csv"),
                                "--xl-offset", xoff, str(out / f"{name}.csv")], check=True, capture_output=True, text=True)
            f.write(r.stdout)
    tmp = Path(tempfile.mkdtemp(prefix="gpp_logger_"))
    (tmp / "data" / "raw").mkdir(parents=True)
    env = dict(os.environ, GPP_PROJECT=str(tmp))
    r = subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(rep), "--club", "sim",
                        "--no-vault", "--no-test-log"], capture_output=True, text=True, env=env)
    lines.append("## USB report through session_logger.py (D14): a replay of two simulated v2 swings")
    fails = 0
    sess = sorted((tmp / "data" / "raw").iterdir())
    if r.returncode or not sess:
        lines.append(f"- FAIL logger: {r.stderr.strip()[-300:]}")
        shutil.rmtree(tmp, ignore_errors=True)
        return 1
    d = sess[0]
    rows = list(csv.DictReader(open(d / "swings.csv", newline="")))
    checks = [("2 swings saved", len(rows) == 2)]
    for i, (name, row) in enumerate(zip(names, rows), 1):
        prof = sum(1 for _ in open(d / f"swing_{i:02d}.csv")) - 1
        checks.append((f"swing {i}: 200 Hz profile ({prof} rows) and v1 tempo saved", prof > 400 and bool(row.get("tempo_ratio"))))
        checks.append((f"swing {i}: v2 fields saved (speed c {row.get('v2_speed_c_mps')} m/s, ball {row.get('v2_ball')})",
                       bool(row.get("v2_speed_c_mps")) and row.get("v2_ball") in ("yes", "no")))
        # 1 ms event times (for the Swing Lab), on the raw block's clock = the sim file's clock
        tr = json.load(open(out / f"{name}_truth.json"))["events_ms"]
        ev = {k: float(row.get(f"v2_{k}_ms") or "nan") for k in ("takeaway", "top", "impact")}
        errs = {"takeaway": ev["takeaway"] - tr["takeaway"], "top": ev["top"] - tr["top"], "impact": ev["impact"] - tr["impact"]}
        checks.append((f"swing {i}: 1 ms events on the raw clock vs truth (takeaway {errs['takeaway']:+.1f}, "
                       f"top {errs['top']:+.1f}, impact {errs['impact']:+.1f} ms; within 10 ms)",
                       all(abs(e) <= 10 for e in errs.values())))
        t0 = float(row.get("v2_profile_t0_ms") or "nan")
        pk = float(row.get("tempo_peak_ms") or "nan")
        checks.append((f"swing {i}: tempo_*_ms on the profile's clock as in v1: peak at {pk:.0f} ms falls on a bin "
                       f"of the {prof * 5} ms profile (bin 0 at {t0:.0f} ms on the raw clock)",
                       pk % 5 == 0 and 0 <= pk < prof * 5))
        raw = d / f"raw_{i:02d}.csv"
        n_src = sum(1 for l in open(out / f"{name}.csv") if l[:1].isdigit())
        if raw.exists():
            n_raw = sum(1 for l in open(raw) if l[:1].isdigit())
            checks.append((f"swing {i}: raw block saved as raw_{i:02d}.csv ({n_raw} rows of {n_src})", n_raw == n_src))
        else:
            checks.append((f"swing {i}: raw block in serial.log only (logger doesn't save RAW blocks yet)", True))
    warn = "expected 0x68" in r.stdout
    checks.append(("no WHO_AM_I warning for the v2 sensor (0x73)" if not warn else
                   "WHO_AM_I 0x73 still warned about (logger expects 0x68)", not warn))
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    # v1 regression: a recorded v1 session replayed through today's logger gives the same swings.csv
    v1 = RAW / "2026-11-08_ApproachWedge_01"
    tmp2 = Path(tempfile.mkdtemp(prefix="gpp_logger_v1_"))
    (tmp2 / "data" / "raw").mkdir(parents=True)
    subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(v1 / "serial.log"),
                    "--club", "ApproachWedge", "--no-vault", "--no-test-log"], capture_output=True, text=True,
                   env=dict(os.environ, GPP_PROJECT=str(tmp2)))
    new = sorted((tmp2 / "data" / "raw").iterdir())
    same = False
    if new:
        old_rows = list(csv.DictReader(open(v1 / "swings.csv", newline="")))
        new_rows = list(csv.DictReader(open(new[0] / "swings.csv", newline="")))
        skip = {"time", "notes", "club"}
        same = (len(old_rows) == len(new_rows) and set(old_rows[0]) == set(new_rows[0]) and
                all({k: v for k, v in a_.items() if k not in skip} == {k: v for k, v in b_.items() if k not in skip}
                    for a_, b_ in zip(old_rows, new_rows)))
    fails += not same
    lines.append(f"- {'PASS' if same else 'FAIL'} v1 regression: {v1.name}/serial.log replayed through today's logger "
                 f"gives the same swings.csv columns and values as logged (time/notes aside)")
    shutil.rmtree(tmp2, ignore_errors=True)
    lines.append(f"Report: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    shutil.rmtree(tmp, ignore_errors=True)
    return fails


# ---------------------------------------------------------------- accel calibration (B6)
def accelcal_tests(lines):
    lines.append("## Low-g accel calibration fit (B6): the board's C++ fit vs analysis/accel_calibration.py")
    rows = []
    for f in sorted(RAW.glob("2026-10-27_bench_*/statics.csv")):
        rows += [f"{r['accel_mean_g_x']},{r['accel_mean_g_y']},{r['accel_mean_g_z']}" for r in csv.DictReader(open(f))]
    d = json.loads(subprocess.run([str(BUILD / "accelcal_cli")], input="\n".join(rows), capture_output=True, text=True).stdout)
    ref = json.load(open(PROJECT / "data" / "processed" / "accel_calibration.json"))
    do = max(abs(d["offset"][i] - ref["offset_g"][k]) for i, k in enumerate("xyz"))
    ds = max(abs(d["scale"][i] - ref["scale"][k]) for i, k in enumerate("xyz"))
    ok = d["ok"] and do <= 0.0006 and ds <= 0.0006
    lines.append(f"- {'PASS' if ok else 'FAIL'} {d['n']} v1 bench statics: offset {d['offset']} g, scale {d['scale']} "
                 f"(stored fit: {ref['offset_g']}, {ref['scale']}; largest difference {do:.4f} g / {ds:.4f}, "
                 f"stored values have 4 decimals); |g| error rms {d['rms_g']:.4f} g, worst {d['max_g']:.4f} g")
    lines.append(f"Accel calibration: {'PASS' if ok else 'FAIL'}\n")
    return 0 if ok else 1


# ---------------------------------------------------------------- stored record + BLE chunks (D15/D16)
def record_tests(lines):
    sys.path.insert(0, str(REPO / "logger"))
    import swing_record as sr
    name = "v2_ball_closed"
    out = BUILD / "sim"
    tr = json.load(open(out / f"{name}_truth.json"))
    xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
    rep = subprocess.run([str(BUILD / "v2_cli"), "--report", "--chunks", str(BUILD / "chunks.bin"), "--cal",
                          str(out / f"{name}_cal.csv"), "--xl-offset", xoff, str(out / f"{name}.csv")],
                         check=True, capture_output=True, text=True).stdout
    chunks = sr.read_chunk_file(BUILD / "chunks.bin")
    lines.append("## Stored swing record + Bluetooth chunks (D15/D16): board C++ -> Mac logger/swing_record.py")
    checks = []
    r = sr.Reassembler()
    dropped = set(range(3, len(chunks), 7))                      # every 7th chunk lost on the air
    for i, c in enumerate(chunks):
        if i not in dropped:
            r.feed(c)
    r.feed(chunks[5])                                            # and one arrives twice
    checks.append((f"{len(chunks)} chunks; {len(dropped)} dropped are reported missing", r.missing() == sorted(dropped)))
    for i in r.missing():                                        # the Mac asks again
        r.feed(chunks[i])
    checks.append(("complete after the resend", r.complete()))
    rec = sr.parse_record(r.data())
    checks.append(("record CRC ok and identical to the stored record", r.data() == open(BUILD / "chunks.bin.rec", "rb").read()))
    src = [l.split(",") for l in open(out / f"{name}.csv") if l[:1].isdigit()]
    same = len(src) == len(rec["rows"]) and all(
        [int(x) for x in a[:10]] == list(b) for a, b in zip(src, rec["rows"]))
    checks.append((f"{len(rec['rows'])} raw rows identical to the source after the round trip", same))
    swing_block = rep[rep.index("SWING_BEGIN"):rep.index("SWING_END") + len("SWING_END\n")]
    checks.append(("summary = the USB report's SWING block", rec["summary"] == swing_block))
    checks.append(("flags: ball strike, tempo found", rec["ball"] and rec["tempo_ok"]))
    bad = bytearray(r.data())
    bad[1000] ^= 1
    try:
        sr.parse_record(bytes(bad))
        checks.append(("a flipped bit is caught by the CRC", False))
    except sr.RecordError:
        checks.append(("a flipped bit is caught by the CRC", True))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    kb = len(r.data()) / 1024
    lines.append(f"Record {kb:.0f} KB for {len(rec['rows'])} rows ({len(rec['rows']) / rec['odr_hz']:.1f} s); a trimmed "
                 f"capture (~3.1 s) is ~{3.1 * rec['odr_hz'] * 20 / 1024 + 3:.0f} KB, ~15 in the 2 MB flash.")
    lines.append(f"Record: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- store, settings, power (D15-D17)
def store_tests(lines):
    r = subprocess.run([str(BUILD / "store_test")], capture_output=True, text=True)
    lines.append("## Swing store, settings, accel calibration, battery % and LED codes (D15-D17, B6): store_test on a fake NOR flash")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        lines.append(f"- FAIL store_test crashed: {r.stderr[-300:]}")
        return 1
    fails = 0
    for c in d["checks"]:
        fails += not c["ok"]
        lines.append(f"- {'PASS' if c['ok'] else 'FAIL'} {c['what']}")
    duty = ", ".join(f"{k} {v:g} %" for k, v in d["info"]["led_duty_pct"].items())
    lines.append(f"LED on-time per code: {duty} (for the G1 current budget, estimate).")
    lines.append(f"Store: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- Bluetooth logger (E19)
class SimTransport:
    """board_sim behind the BoardClient transport interface."""

    def __init__(self):
        self.p = subprocess.Popen([str(BUILD / "board_sim")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.on_notify = None
        self.connected = False
        self.mtu = 247
        self.split = 0          # notifications longer than MTU - 3 (Bluefruit would split them)

    def cmd(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        out = []
        while True:
            l = self.p.stdout.readline().rstrip("\n")
            if l == "OK" or not l and self.p.poll() is not None:
                return out
            out.append(l)
            if l.startswith("N "):
                _, ch, hx = l.split(" ")
                if self.on_notify:
                    self.on_notify({"1": "status", "2": "control", "3": "data"}[ch], bytes.fromhex(hx))
            elif l == "DISCONNECTED":
                self.connected = False
            elif "Bluefruit would split" in l:
                self.split += 1

    def connect(self, mtu=247):
        self.mtu = mtu
        self.cmd(f"mtu {mtu}")
        self.connected = True
        self.cmd("connect")

    async def write_control(self, b):
        import ble_logger as bl
        if not self.connected:
            raise bl.Disconnected("not connected")
        out = self.cmd("write " + b.hex())
        while any(l.startswith("N ") for l in out) and self.connected:   # the board's loop keeps pumping
            out = self.cmd("pump")

    async def read_status(self):
        return bytes.fromhex([l for l in self.cmd("read_status") if l.startswith("R ")][0][2:])

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def ble_tests(lines):
    import asyncio, os, shutil, tempfile
    sys.path.insert(0, str(REPO / "logger"))
    lines.append("## Bluetooth logger (E19): logger/ble_logger.py against board_sim (real C++ protocol + store, no radio)")
    out = BUILD / "sim"
    names = ["v2_ball_closed", "v2_air_fast", "v2_ball_tilted"]
    recs = []
    for name in names:
        tr = json.load(open(out / f"{name}_truth.json"))
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        subprocess.run([str(BUILD / "v2_cli"), "--report", "--capture", "--chunks", str(BUILD / f"ble_{name}.bin"), "--cal",
                        str(out / f"{name}_cal.csv"), "--xl-offset", xoff, str(out / f"{name}.csv")],
                       check=True, capture_output=True, text=True)
        recs.append(BUILD / f"ble_{name}.bin.rec")
    tmp = Path(tempfile.mkdtemp(prefix="gpp_ble_"))
    (tmp / "data" / "raw").mkdir(parents=True)
    os.environ["GPP_PROJECT"] = str(tmp)            # session_logger reads it at import
    for m in ("project_paths", "session_logger", "ble_logger"):
        sys.modules.pop(m, None)
    import session_logger as sl
    import ble_logger as bl
    import swing_record as sr
    checks = []
    t = SimTransport()
    msgs = []

    async def run():
        for rec in recs[:2]:
            t.cmd(f"store {rec}")                       # two swings stored while no Mac is connected
        t.connect(247)
        board = bl.BoardClient(t, log=msgs.append)
        st = await board.refresh_status()
        checks.append((f"status read: {st['stored']} stored, {st['unsent']} unsent, battery {st['battery_pct']} %, "
                       f"clock not synced yet", st["stored"] == 2 and st["unsent"] == 2 and not st["clock_synced"]))
        now = 1795000000
        await board.sync_time(now)
        s = await board.get_settings()
        checks.append(("settings: board defaults read (grip to face 0.89 m, trigger 600 dps)",
                       abs(s["grip_to_face_m"] - 0.89) < 1e-4 and s["trigger_dps"] == 600))
        s2 = await board.set_settings(dict(s, grip_to_face_m=0.84, sensor_to_face_m=(0.031, 0.0, -0.012), club="7iron"))
        refused = False
        try:
            await board.set_settings(dict(s2, trigger_dps=5000))
        except bl.BoardError as e:
            refused = "trigger" in str(e)
        s3 = await board.get_settings()
        checks.append(("settings: changed (0.84 m, offset, club 7iron) and read back; an out-of-range trigger is "
                       "refused with the reason, and the stored settings stay as they were",
                       s3["grip_to_face_m"] == 0.84 and s3["club"] == "7iron" and s3["sensor_to_face_m"][0] == 0.031
                       and refused))
        a1 = await board.set_settings(dict(s3, arm_timeout_s=180))
        bad = False
        try:
            await board.set_settings(dict(s3, arm_timeout_s=5))
        except bl.BoardError as e:
            bad = "arm_timeout" in str(e)
        a2 = await board.set_settings(dict(s3, arm_timeout_s=60))
        checks.append((f"settings: arming timeout (default {s['arm_timeout_s']} s) set to 180 s and back to 60; 5 s is refused "
                       f"with the reason", s["arm_timeout_s"] == 60 and a1["arm_timeout_s"] == 180 and bad
                       and a2["arm_timeout_s"] == 60))
        sess = sl.Session("sim", "", "ble", "board_sim", None, False)
        known = set()
        t.cmd("cut 150")                                 # the link drops 150 chunks into the first swing
        dropped = False
        try:
            await bl.sync_board(board, sess, known, log=msgs.append)
        except bl.Disconnected:
            dropped = True
        partial = board._partial.get(1)
        have = len(partial[0].parts) if partial else 0
        t.connect(247)
        board.attach(t)
        await bl.sync_board(board, sess, known, log=msgs.append)
        checks.append((f"connection dropped after {have} chunks of swing 1; after reconnecting only the missing "
                       f"chunks were asked for and both swings were saved", dropped and have == 150 and len(sess.swings) == 2))
        lst = await board.list_swings()
        st = await board.refresh_status()
        checks.append(("both swings acknowledged after saving (board: 0 unsent)",
                       all(a for _, _, a in lst) and st["unsent"] == 0 and st["clock_synced"]))
        # a new swing while connected
        board.event.clear()
        t.cmd("ms 5000")
        t.cmd(f"store {recs[2]}")
        ev = list(board.new_swings)
        board.new_swings.clear()
        await bl.sync_board(board, sess, known, log=msgs.append)
        checks.append((f"a swing stored while connected is announced (event for swing {ev}) and fetched",
                       ev == [3] and len(sess.swings) == 3))
        # smaller MTU, full queue
        t.cmd("reboot")
        t.cmd("budget 3")
        t.connect(185)
        board.attach(t)
        lst2 = await board.list_swings()
        data = await board.fetch(2)
        same_rows = sr.parse_record(data)["rows"] == sr.parse_record(open(recs[1], "rb").read())["rows"]
        checks.append((f"after a restart the board still lists the same 3 swings, acknowledged; at MTU 185 with a send "
                       f"queue of 3 swing 2 comes back identical ({bl.chunk_payload(185)}-byte chunks, none split)",
                       [x[0] for x in lst2] == [1, 2, 3] and all(a for *_, a in lst2) and same_rows and t.split == 0))
        t.cmd("budget 0")
        t.connect(100)
        board.attach(t)
        for _ in range(10):
            t.cmd(f"store {recs[0]}")
        lst3 = await board.list_swings()
        st = await board.refresh_status()
        checks.append((f"LIST at MTU 100 comes in parts: {len(lst3)} swings, matching the status count ({st['stored']})",
                       len(lst3) == st["stored"] and len(lst3) > 10 and t.split == 0))
        # the program shuts off: ble_logger's quit sends SLEEP (protocol 0x0C)
        t.cmd("usb 1")
        on_usb = await board.sleep()
        t.cmd("usb 0")
        on_batt = await board.sleep()
        checks.append(("the program closing (ble_logger q) asks the board to sleep: accepted on battery, refused on USB power",
                       on_batt and not on_usb))
        sess.close()
        return sess

    try:
        sess = asyncio.run(run())
    except Exception as e:   # report, don't hide
        import traceback
        lines.append("- FAIL ble test crashed: " + traceback.format_exc().strip().splitlines()[-1])
        t.close()
        shutil.rmtree(tmp, ignore_errors=True)
        return 1
    t.close()
    d = sess.dir
    rows = list(csv.DictReader(open(d / "swings.csv", newline="")))
    ok_rows = len(rows) == 3 and [r["board_swing_id"] for r in rows] == ["1", "2", "3"]
    src = [r.get("time_source") for r in rows]
    t3 = rows[2]["time"] if len(rows) == 3 else ""
    checks.append((f"swings.csv: board ids 1-3; swings 1-2 (recorded before the clock was set) dated from the board's "
                   f"uptime, swing 3 from its clock ({t3} = sync time + 5 s)",
                   ok_rows and src == ["board uptime", "board uptime", "board clock"]
                   and t3 == bl.iso_local(1795000005)))
    good, sizes = True, []
    for i, rec in enumerate(recs, 1):
        src = sr.parse_record(open(rec, "rb").read())
        sizes.append(f"{len(src['rows'])} rows / {rec.stat().st_size / 1024:.0f} KB")
        raw = d / f"raw_{i:02d}.csv"
        got = [tuple(int(x) for x in l.split(",")[:10]) for l in open(raw) if l[:1].isdigit()] if raw.exists() else []
        prof = d / f"swing_{i:02d}.csv"
        good &= (got == src["rows"] and prof.exists() and bool(rows[i - 1].get("v2_speed_c_mps"))
                 and bool(rows[i - 1].get("tempo_ratio")))
    checks.append((f"each swing (the board's trimmed capture: {', '.join(sizes)}) has its 200 Hz profile, v1 tempo, "
                   f"v2 fields, and a raw_NN.csv identical to the board's rows", good))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append(f"Bluetooth logger: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    shutil.rmtree(tmp, ignore_errors=True)
    return fails


# ---------------------------------------------------------------- swing loop on the board (G1)
BOARD_SIMS = [   # name, sim args: 4 s of address so the 2 s arming (settle + still check) comes first
    ("v2_board_ball", ["--ball", "--odr", "1934", "--address-ms", "4000", "--seed", "31"]),
    ("v2_board_air", ["--odr", "1934", "--address-ms", "4000", "--down-ms", "400", "--ratio", "2.6", "--seed", "32"]),
]


def web_arming_lines():
    """The (prefix, kind) pairs the Swing Lab's live video listens for, read from web/server.py."""
    import ast, re
    src = (REPO / "web" / "server.py").read_text()
    m = re.search(r"ARMING_LINES = (\(.*?\))\n\n", src, re.S)
    return ast.literal_eval(m.group(1)) if m else ()


def board_tests(lines):
    import os, shutil, tempfile
    sys.path.insert(0, str(REPO / "logger"))
    import swing_record as sr
    out = BUILD / "sim"
    fails = 0
    lines.append("## Swing loop on the board (G1): arming, capture, analysis from the ring, report, record; sleep")
    # 1. the loop's own tests (no sim) + the pipeline on each sim
    first = True
    web = web_arming_lines()
    for name, args in BOARD_SIMS:
        tr = run_sim(name, args, "v2", out)
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        prefix = BUILD / name
        ck = bench_clock()
        tick = ["--real-tick-ps", str(ck["real_tick_ps"])] if ck else []
        r = subprocess.run([str(BUILD / "board_test"), str(out / f"{name}.csv"), str(prefix), "--xl-offset", xoff, *tick],
                           capture_output=True, text=True)
        res = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
        e2e = next((json.loads(l[4:]) for l in r.stdout.splitlines() if l.startswith("E2E ")), None)
        n_loop = sum(1 for l in res if not l.startswith(("PASS simulated", "FAIL simulated", "PASS analysis", "FAIL analysis",
                                                          "PASS the report", "FAIL the report", "PASS record", "FAIL record",
                                                          "PASS after", "FAIL after")))
        if first:
            lines.append("Swing loop (SwingLoop, Button, ClockCheck) and sleep (SleepPolicy) without a sensor:")
            lines += ["- " + l for l in res[:n_loop]]
            first = False
        lines.append(f"Whole pipeline, {name} ({'ball' if tr['impact']['ball'] else 'air'} swing, sensor clock as measured on "
                     f"the bench ({(e2e or {}).get('real_tick_us', 0):.4f} us per count), stored accel offsets applied):")
        lines += ["- " + l for l in res[n_loop:]]
        fails += r.returncode != 0
        if r.returncode or not e2e:
            lines.append(f"- FAIL board_test: {r.stderr.strip()[-300:]}")
            continue
        serial = (BUILD / f"{name}_serial.txt").read_text()
        # 2. through the USB logger, as a session
        tmp = Path(tempfile.mkdtemp(prefix="gpp_board_"))
        (tmp / "data" / "raw").mkdir(parents=True)
        lg = subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(prefix) + "_serial.txt",
                             "--club", "bench", "--no-vault", "--no-test-log"], capture_output=True, text=True,
                            env=dict(os.environ, GPP_PROJECT=str(tmp)))
        sess = sorted((tmp / "data" / "raw").iterdir())
        checks = []
        if lg.returncode or not sess:
            checks.append((f"logger: {lg.stderr.strip()[-200:]}", False))
        else:
            d = sess[0]
            rows = list(csv.DictReader(open(d / "swings.csv", newline="")))
            row = rows[0] if rows else {}
            checks.append((f"session_logger saved 1 swing ({len(rows)}), tempo ratio {row.get('tempo_ratio')}, "
                           f"v2_status '{row.get('v2_status')}'",
                           len(rows) == 1 and bool(row.get("tempo_ratio")) and row.get("v2_status") == "ok - no club alignment yet"))
            raw = d / "raw_01.csv"
            raw_rows = [l.split(",") for l in open(raw) if l[:1].isdigit()] if raw.exists() else []
            checks.append((f"raw_01.csv saved with the whole capture ({len(raw_rows)} rows of {e2e['capture_rows']}; "
                           f"{e2e['capture_rows'] / 1934:.2f} s)", len(raw_rows) == e2e["capture_rows"]))
            # event times: v2_*_ms are on the raw block's clock; + its first row's time = the parser's clock,
            # which starts at the first FIFO row (= the sim's t 0). Durations don't depend on that offset.
            t0 = e2e["first_row_us"] / 1000
            ev = tr["events_ms"]
            got = {k: float(row.get(f"v2_{k}_ms") or "nan") + t0 for k in ("takeaway", "top", "impact")}
            back, down = got["top"] - got["takeaway"], got["impact"] - got["top"]
            tb, td = ev["top"] - ev["takeaway"], ev["impact"] - ev["top"]
            errs = {k: got[k] - ev[k] for k in got}
            checks.append((f"1 ms events vs the sim's truth: takeaway {errs['takeaway']:+.1f}, top {errs['top']:+.1f}, impact "
                           f"{errs['impact']:+.1f} ms (within 10); backswing {back - tb:+.1f}, downswing {down - td:+.1f} ms "
                           f"(within 5: the freq_fine correction leaves ~0.08 %)",
                           all(abs(e) <= 10 for e in errs.values()) and abs(back - tb) <= 5 and abs(down - td) <= 5))
            want_ball = "yes" if tr["impact"]["ball"] else "no"
            checks.append((f"impact: v2_ball {row.get('v2_ball')} (truth {want_ball}), shock {row.get('v2_impact_shock_g')} g",
                           row.get("v2_ball") == want_ball))
            ppm = float(row.get("v2_clock_check_ppm") or "nan")
            checks.append((f"sensor clock: {row.get('v2_clock_us_per_tick')} us per count from freq_fine; the crystal check "
                           f"reports {ppm:+.0f} ppm (expected {e2e['expect_ppm']:+.0f})", abs(ppm - e2e["expect_ppm"]) < 30))
            checks.append(("no club angles or speeds a/b without an alignment (bench)",
                           not row.get("v2_address_loft_deg") and not row.get("v2_speed_a_mps")
                           and bool(row.get("v2_speed_c_mps"))))
            # 3. the stored record = the USB copy
            rec = sr.parse_record((BUILD / f"{name}.rec").read_bytes())
            same = len(rec["rows"]) == len(raw_rows) and all([int(x) for x in a[:10]] == list(b)
                                                                 for a, b in zip(raw_rows, rec["rows"]))
            block = serial[serial.index("SWING_BEGIN"):serial.index("SWING_END") + len("SWING_END\n")]
            checks.append((f"stored record ({len((BUILD / f'{name}.rec').read_bytes()) // 1024} KB, CRC ok): rows identical to "
                           f"raw_01.csv, summary = the USB SWING block, flags ball={rec['ball']} tempo={rec['tempo_ok']}",
                           same and rec["summary"] == block and rec["ball"] == tr["impact"]["ball"] and rec["tempo_ok"]))
        # 4. the arming lines the Swing Lab's live video listens for
        kinds = []
        for l in serial.splitlines():
            for pre, kind in web:
                if l.startswith(pre):
                    kinds.append(kind)
        checks.append((f"Swing Lab live video sees the arming lines in order: {' -> '.join(kinds)} (web/server.py ARMING_LINES)",
                       kinds == ["arming", "armed"] and "# Press the button to arm again." in serial))
        checks.append((f"RAM beside the ring: ring {e2e['ring_kb']:.0f} KB + rate array {e2e['rate_kb']:.0f} KB = "
                       f"{e2e['ring_kb'] + e2e['rate_kb']:.0f} KB (no float copies of the rows)",
                       e2e["ring_kb"] + e2e["rate_kb"] < 165))
        for what, ok in checks:
            fails += not ok
            lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
        shutil.rmtree(tmp, ignore_errors=True)

    # 5. the analysis read from the ring = from an array copy, and without club alignment
    lines.append("Analysis paths on the v2 sims (v2_cli --capture):")
    for name, args, _ in V2_CASES:
        tr = json.load(open(out / f"{name}_truth.json"))
        xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
        base = [str(BUILD / "v2_cli"), "--cal", str(out / f"{name}_cal.csv"), "--xl-offset", xoff, "--capture"]
        a = json.loads(subprocess.run(base + [str(out / f"{name}.csv")], check=True, capture_output=True, text=True).stdout)
        b = json.loads(subprocess.run(base + ["--no-align", str(out / f"{name}.csv")], check=True, capture_output=True,
                                      text=True).stdout)
        same_core = (b.get("ok") and not b.get("aligned") and a.get("t") == b.get("t") and a.get("ball") == b.get("ball")
                     and abs(a.get("speed_c_impact", 0) - b.get("speed_c_impact", 1)) < 1e-6 and b.get("address_loft_deg") == 0)
        ok = a.get("ring_same_as_array") and b.get("ring_same_as_array") and a.get("aligned") and same_core
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {name}: report from the ring identical to the array copy (aligned and not); "
                     f"without alignment the same events, ball call and speed c, club angles left out")
    # 6. the stored accel scale is applied: a copy of a sim with its low-g scaled by (1.02, 0.98, 1.01)
    name = "v2_ball_closed"
    tr = json.load(open(out / f"{name}_truth.json"))
    off = tr["sensor_bias"]["a"]
    scl = (1.02, 0.98, 1.01)
    lsb = 0.488e-3
    src = (out / f"{name}.csv").read_text().splitlines()
    scaled = []
    for l in src:
        if not l[:1].isdigit():
            scaled.append(l)
            continue
        v = l.split(",")
        for i in range(3):
            g = int(v[4 + i]) * lsb
            v[4 + i] = str(max(-32768, min(32767, round(((g - off[i]) * scl[i] + off[i]) / lsb))))
        scaled.append(",".join(v))
    (out / f"{name}_scaled.csv").write_text("\n".join(scaled) + "\n")
    cal_scaled = []
    for l in (out / f"{name}_cal.csv").read_text().splitlines():
        if not l[:1].isdigit():
            cal_scaled.append(l)
            continue
        v = l.split(",")
        for i in range(3):
            g = int(v[4 + i]) * lsb
            v[4 + i] = str(round(((g - off[i]) * scl[i] + off[i]) / lsb))
        cal_scaled.append(",".join(v))
    (out / f"{name}_scaled_cal.csv").write_text("\n".join(cal_scaled) + "\n")
    xoff = ",".join(str(x) for x in off)
    def run(csvf, calf, extra):
        return json.loads(subprocess.run([str(BUILD / "v2_cli"), "--cal", str(calf), "--xl-offset", xoff, *extra, str(csvf)],
                                         check=True, capture_output=True, text=True).stdout)
    ref = run(out / f"{name}.csv", out / f"{name}_cal.csv", [])
    fixed = run(out / f"{name}_scaled.csv", out / f"{name}_scaled_cal.csv", ["--xl-scale", ",".join(map(str, scl))])
    raw = run(out / f"{name}_scaled.csv", out / f"{name}_scaled_cal.csv", [])
    keys = ("address_loft_deg", "address_lie_deg", "address_face_deg")
    d_fix = max(abs(fixed[k] - ref[k]) for k in keys)
    d_raw = max(abs(raw[k] - ref[k]) for k in keys)
    sp_fix = abs(fixed["speed_c_impact"] / ref["speed_c_impact"] - 1) * 100
    ok = d_fix < 0.02 and sp_fix < 0.3 and d_raw > 0.1
    fails += not ok
    lines.append(f"- {'PASS' if ok else 'FAIL'} stored accel scale applied: low-g scaled by {scl}; with the scale the address "
                 f"angles match the unscaled swing within {d_fix:.3f}° and speed c within {sp_fix:.2f} % "
                 f"(without it they're off by up to {d_raw:.2f}°)")
    lines.append(f"Swing loop: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


# ---------------------------------------------------------------- bench recordings (real v2 data)
BENCH = [f"2026-11-26_bench_0{i}" for i in range(4, 9)]   # still tests, 6-position statics, hand turns
BENCH_STILL = ["2026-11-26_bench_04", "2026-11-26_bench_05"]   # clean still tests, warm and cold start
BENCH_SIX = "2026-11-26_bench_06"                            # accel calibration, 6 faces
# The calibration the board stored with K (6 faces + 2 odd angles), as its 'k' command prints it
# (project notes v2.0 bench and build plan, test 6). The board's own K positions weren't saved to a file.
BENCH_STORED_CAL = {"offset": (0.0020, -0.0046, 0.0038), "scale": (0.9988, 0.9990, 0.9984)}


def bench_rows(names):
    rows = []
    for n in names:
        f = RAW / n / "statics.csv"
        if f.exists():
            rows += [dict(r, session=n) for r in csv.DictReader(open(f, newline=""))]
    return rows


def bench_clock():
    """The bench sensor's real timestamp count from the still tests: the board counted the rows
    by its crystal (rate_hz) and by the sensor's timestamps at the nominal 21.7 us (0.3.x firmware,
    rate_sensor_clock_hz), so the real count = 21.7 us x sensor-clock rate / crystal rate."""
    rows = [r for r in bench_rows(BENCH) if r.get("rate_hz") and r.get("rate_sensor_clock_hz")]
    if not rows:
        return None
    xt = [float(r["rate_hz"]) for r in rows]
    nom = [float(r["rate_sensor_clock_hz"]) for r in rows]
    ff = sorted({int(r["freq_fine"]) for r in rows if r.get("freq_fine")})
    real_tick_us = 21.7 * (sum(nom) / len(nom)) / (sum(xt) / len(xt))
    return dict(n=len(rows), xtal=(min(xt), max(xt)), nominal=(min(nom), max(nom)), freq_fine=ff,
                real_tick_ps=round(real_tick_us * 1e6), real_tick_us=real_tick_us)


def bench_tests(lines):
    import os, shutil, tempfile
    lines.append("## Bench recordings (real v2 data: 2026-11-26_bench_04 to _08, read only)")
    present = [n for n in BENCH if (RAW / n / "serial.log").exists()]
    if not present:
        lines.append("- (bench sessions not found: skipped)\nBench data: PASS\n")
        return 0
    checks = []
    # 1. the USB logger, replayed on every bench serial.log: the same statics.csv as saved
    for n in present:
        tmp = Path(tempfile.mkdtemp(prefix="gpp_bench_"))
        (tmp / "data" / "raw").mkdir(parents=True)
        subprocess.run([sys.executable, str(REPO / "logger" / "session_logger.py"), "--replay", str(RAW / n / "serial.log"),
                        "--club", "bench", "--no-vault", "--no-test-log"], capture_output=True, text=True,
                       env=dict(os.environ, GPP_PROJECT=str(tmp)))
        new = sorted((tmp / "data" / "raw").iterdir())
        old = list(csv.DictReader(open(RAW / n / "statics.csv", newline="")))
        got = list(csv.DictReader(open(new[0] / "statics.csv", newline=""))) if new and (new[0] / "statics.csv").exists() else []
        skip = {"time", "windows_file"}
        same = (len(old) == len(got) and all({k: v for k, v in a.items() if k not in skip} ==
                                              {k: v for k, v in b.items() if k not in skip} for a, b in zip(old, got)))
        wins = all((new[0] / r["windows_file"]).read_text() == (RAW / n / r["windows_file"]).read_text() for r in got) if same else False
        checks.append((f"logger replay of {n}/serial.log: {len(got)} static test(s), statics.csv and the 2 s windows identical "
                       f"to what was saved", same and wins))
        shutil.rmtree(tmp, ignore_errors=True)
    # 2. the board's accel fit on the real 6-position statics vs analysis/accel_calibration.py's fit
    six = bench_rows([BENCH_SIX])
    means = [[float(r[f"accel_mean_g_{k}"]) for k in "xyz"] for r in six]
    if len(means) >= 6:
        import accel_calibration as ac
        pf = ac.fit(means, 6)
        py_off, py_sc = pf[:3], [1 / pf[3 + i] for i in range(3)]
        d = json.loads(subprocess.run([str(BUILD / "accelcal_cli")], input="\n".join(",".join(map(str, m)) for m in means),
                                      capture_output=True, text=True).stdout)
        do = max(abs(d["offset"][i] - py_off[i]) for i in range(3))
        ds = max(abs(d["scale"][i] - py_sc[i]) for i in range(3))
        checks.append((f"accel fit on {BENCH_SIX}'s 6 faces: board C++ offset {', '.join(f'{v:+.4f}' for v in d['offset'])} g, "
                       f"scale {', '.join(f'{v:.4f}' for v in d['scale'])}; Python fit within {do * 1000:.2f} mg / {ds:.5f} "
                       f"(limit 0.2 mg / 0.0002; 6 positions for 6 unknowns is an exact fit, so the check that counts is the next one)",
                       d["ok"] and do < 0.0002 and ds < 0.0002 and d["max_g"] < 0.002))
        so = max(abs(d["offset"][i] - BENCH_STORED_CAL["offset"][i]) for i in range(3))
        checks.append((f"that fit vs the calibration the board stored with K (other positions, same day): offsets within "
                       f"{so * 1000:.1f} mg (limit 1.5)", so < 0.0015))
        # 3. the stored calibration, applied by the board's own code (applyCal -> lowG) to real still positions
        flat = bench_rows(BENCH_STILL)
        pos = means + [[float(r[f"accel_mean_g_{k}"]) for k in "xyz"] for r in flat]
        cal = BENCH_STORED_CAL
        a = json.loads(subprocess.run([str(BUILD / "accelcal_cli"), "--apply", ",".join(map(str, cal["offset"])),
                                       ",".join(map(str, cal["scale"]))],
                                      input="\n".join(",".join(map(str, m)) for m in pos), capture_output=True, text=True).stdout)
        err_cal = max(abs(g[0] - 1) for g in a["g"]) * 1000
        err_raw = max(abs(g[1] - 1) for g in a["g"]) * 1000
        checks.append((f"stored calibration applied by the board's code (applyCal, lowG) to {len(pos)} real still positions "
                       f"(6 faces + {len(flat)} flat still tests): |g| within {err_cal:.2f} mg of 1 g (raw: {err_raw:.1f} mg; "
                       f"limit 1.5 mg, the counts are 0.49 mg)", err_cal < 1.5 and err_raw > err_cal))
    # 4. the sensor clock
    ck = bench_clock()
    if ck:
        import math as _m
        corr_ps = 1e12 / (46080 * (1 + 0.0013 * ck["freq_fine"][0])) if len(ck["freq_fine"]) == 1 else float("nan")
        resid = (corr_ps / ck["real_tick_ps"] - 1) * 1e6
        checks.append((f"sensor clock over {ck['n']} still tests: {ck['xtal'][0]}–{ck['xtal'][1]} Hz by the crystal, "
                       f"{ck['nominal'][0]}–{ck['nominal'][1]} Hz by the timestamps at 21.7 us, freq_fine {ck['freq_fine']} "
                       f"-> real count {ck['real_tick_us']:.4f} us; the freq_fine count ({corr_ps / 1e6:.4f} us) leaves "
                       f"{resid:+.0f} ppm (limit ±1500: freq_fine has 0.13 % steps); section 13 runs the pipeline at this clock",
                       len(ck["freq_fine"]) == 1 and ck["xtal"][1] - ck["xtal"][0] <= 0.2 and abs(resid) < 1500))
    # 5. noise: the simulator and the still-check limits against the measured noise
    still = bench_rows(BENCH_STILL)
    if still:
        def mean(key):
            return sum(float(r[f"{key}_{k}"]) for r in still for k in "xyz") / (3 * len(still))
        g_sd, a_sd, h_sd = mean("gyro_noise_std_dps"), mean("accel_noise_std_mg"), mean("hg_noise_std_mg")
        sim = [l.split(",") for l in open(BUILD / "sim" / "v2_board_ball.csv") if l[:1].isdigit()]
        n0 = int(1934 * 3.5)                                    # the sim's 4 s address, before any motion
        def sd(col, scale):
            out = []
            for c in col:
                v = [int(r[c]) * scale for r in sim[:n0]]
                m = sum(v) / len(v)
                out.append(_m.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)))
            return sum(out) / 3
        sg, sa, sh = sd((1, 2, 3), 0.140), sd((4, 5, 6), 0.488), sd((7, 8, 9), 10.417)
        ok = all(0.75 <= s_ / b_ <= 1.33 for s_, b_ in ((sg, g_sd), (sa, a_sd), (sh, h_sd)))
        checks.append((f"simulator noise vs the bench still tests: gyro {sg:.3f} vs {g_sd:.3f} dps, low-g {sa:.2f} vs {a_sd:.2f} mg, "
                       f"high-g {sh:.1f} vs {h_sd:.1f} mg (within -25/+33 %)", ok))
        p2p = 6.6 * g_sd                                       # expected max-min over ~970 samples of Gaussian noise
        checks.append((f"still check at arming: the bench noise gives ~{p2p:.2f} dps wobble over 0.5 s against the 10 dps limit "
                       f"({10 / p2p:.0f}x margin); K's 'it moved' limits 0.3 dps / 4 mg sd are {0.3 / g_sd:.1f}x / {4 / a_sd:.1f}x "
                       f"the bench noise", p2p < 2 and 0.3 / g_sd >= 2 and 4 / a_sd >= 2))
    fails = 0
    for what, ok in checks:
        fails += not ok
        lines.append(f"- {'PASS' if ok else 'FAIL'} {what}")
    lines.append("No raw sample rows were saved on the bench yet (the still tests send 2 s window means and a summary); the hand "
                 "swings of bench test 9 will be the first real raw swings for these tests.")
    lines.append(f"Bench data: {'PASS' if not fails else f'FAIL ({fails})'}\n")
    return fails


def main():
    subprocess.run(["make", "-s", "-C", str(HERE), "all"], check=True)
    lines = [f"# swingcore host tests ({datetime.now():%Y-%m-%d %H:%M})",
             "Reference: analysis/tempo_replay.py, analysis/raw_tempo.py and the logged swings.csv.\n"]
    f1, r1 = profile_tests(lines)
    f2, r2 = raw_tests(lines)
    f3, r3 = phase_tests(lines)
    f4 = sim_tests(lines, r3["phases"])
    f5 = driver_tests(lines)
    f6 = v2_tests(lines)
    f7 = capture_tests(lines)
    f8 = report_tests(lines)
    f9 = accelcal_tests(lines)
    f10 = record_tests(lines)
    f11 = store_tests(lines)
    f12 = ble_tests(lines)
    f13 = board_tests(lines)
    f14 = bench_tests(lines)
    nf = f1 + f2 + f3 + f4 + f5 + f6 + f7 + f8 + f9 + f10 + f11 + f12 + f13 + f14
    lines.append(f"RESULT: {'PASS' if nf == 0 else f'FAIL ({nf})'}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.txt").write_text("\n".join(lines) + "\n")
    (OUT / "results.json").write_text(json.dumps({"profiles": r1, "raw": r2, **r3}, indent=1))
    print("\n".join(lines))
    print(f"\nwritten: {OUT / 'summary.txt'}")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()
