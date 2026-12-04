#!/usr/bin/env python3
"""Scores prototype v2.0 measurements against their references and the notebook goals
(vault Notebook/Measurable performance goals.md, read from the note each run).

    python3 analysis/score_v2.py speed   data/reference/speed_<date>.csv     radar / launch monitor
    python3 analysis/score_v2.py address data/reference/address_<date>.csv   angle gauge on the club
    python3 analysis/score_v2.py impact  data/reference/impact_<date>.csv    launch monitor
    python3 analysis/score_v2.py tempo   [session ...]                       240 fps hand picks
    python3 analysis/score_v2.py selftest <tmp project>                      references from simulator truth

Reference files (CSV, typed in after a session; one row per swing; the columns the
data dictionary lists, extra columns ignored):
  speed    session,swing,ref_speed,unit(mph|mps),device,notes
  address  session,swing,gauge_loft_deg,gauge_lie_deg,gauge_face_deg(optional),notes
  impact   session,swing,face_deg,path_deg,device,notes   (sign: + = closed / in-to-out for a
           right-hander; TrackMan and Rapsodo give face + = open: use --flip-face)
  tempo    data/video/video_tempo.csv (hand picks, the reference already used for v1)

For each measurement: error per swing, mean error and largest error against the goal
(average / every swing), and which Swing Lab keys could be marked "checked"
(web/static/app.js V2_CHECKED): a goal met on both counts by at least --min-swings swings.
Writes data/processed/v2_scores/<kind>_<name>.csv and prints a summary. Stdlib only.
Speed models (a) and (b) also get a fitted scale factor: the calibration the radar gives them.
"""
import argparse
import csv
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ["GPP_PROJECT"]).expanduser() if os.environ.get("GPP_PROJECT") else HERE.parent
VAULT = (Path(os.environ["GPP_VAULT"]).expanduser() if os.environ.get("GPP_VAULT")
         else ROOT.parent / "Golf Passion Project Obsidian")
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "v2_scores"
GOALS_NOTE = VAULT / "Notebook" / "Measurable performance goals.md"

# Fallback if the note can't be read (values as of 2026-11-23): (average, every swing), unit
GOALS = {"speed": (2, 5, "%"), "tempo": (4, 8, "%"), "phase": (10, 25, "ms"), "face": (1, 2, "°"),
         "path": (1, 2, "°"), "launch": (1, 2, "°"), "address": (1, 1.5, "°")}
ROWS = {"Club head speed": "speed", "Tempo ratio": "tempo", "Backswing / downswing time": "phase",
        "Face angle at impact": "face", "Swing path": "path", "Launch angle": "launch", "Loft / lie at address": "address"}


def load_goals():
    try:
        text = GOALS_NOTE.read_text(encoding="utf-8")
    except OSError:
        return dict(GOALS), "built-in values (goals note not found)"
    g = dict(GOALS)
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[0] in ROWS:
            nums = [re.findall(r"[\d.]+", c) for c in cells[2:4]]
            if nums[0] and nums[1]:
                unit = "%" if "%" in cells[2] else ("ms" if "ms" in cells[2] else "°")
                g[ROWS[cells[0]]] = (float(nums[0][0]), float(nums[1][0]), unit)
    return g, str(GOALS_NOTE.name)


def num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


_SWINGS = {}


def swing(session, n):
    if session not in _SWINGS:
        p = RAW / session / "swings.csv"
        _SWINGS[session] = {int(num(r["swing"])): r for r in read_csv(p)} if p.exists() else {}
    return _SWINGS[session].get(int(n))


def is_v2(r):
    return r is not None and (str(r.get("fw") or "").startswith("swing_lab_v2") or bool(r.get("raw_file")))


def score(label, errs, goal, unit, key=None):
    """errs: [(swing label, error)] -> summary dict (signed mean, mean absolute error, largest |error|).
    The average goal is judged on the mean absolute error, so errors of opposite sign can't cancel."""
    e = [x for _, x in errs if x is not None]
    if not e:
        return {"measurement": label, "n": 0, "key": key}
    mean = statistics.mean(e)
    worst = max(abs(x) for x in e)
    mae = statistics.mean(abs(x) for x in e)
    return {"measurement": label, "n": len(e), "mean": mean, "mae": mae, "worst": worst, "goal_mean": goal[0], "goal_all": goal[1],
            "unit": unit, "mean_ok": mae <= goal[0], "all_ok": worst <= goal[1], "key": key,
            "within_all": sum(1 for x in e if abs(x) <= goal[1])}


def report(kind, name, rows, summaries, min_swings, notes=()):
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{kind}_{name}.csv"
    if rows:
        cols = list(dict.fromkeys(k for r in rows for k in r))
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    print(f"\n{kind}: {name}  ({len(rows)} swing(s); per swing: {out if rows else '-'})")
    print(f"{'measurement':38s} {'n':>3s} {'mean |err|':>10s} {'signed':>9s} {'largest':>9s}   goal (avg / all)   result")
    checked = []
    for s in summaries:
        if not s["n"]:
            print(f"{s['measurement']:38s} {0:3d}   no reference values")
            continue
        u = s["unit"]
        ok = s["mean_ok"] and s["all_ok"]
        res = "met" if ok else ("average met, not every swing" if s["mean_ok"] else "not met")
        print(f"{s['measurement']:38s} {s['n']:3d} {s['mae']:9.2f}{u:1s} {s['mean']:+8.2f}{u:1s} {s['worst']:8.2f}{u:1s}   "
              f"±{s['goal_mean']:g} / ±{s['goal_all']:g} {u:2s}      {res} ({s['within_all']}/{s['n']} within ±{s['goal_all']:g})")
        if ok and s.get("key") and s["n"] >= min_swings:
            checked.append(s["key"])
        elif ok and s.get("key"):
            notes = list(notes) + [f"{s['measurement']}: goal met on {s['n']} swing(s); needs {min_swings} to count as checked"]
    for n in notes:
        print("  note: " + n)
    if checked:
        print("  Swing Lab: these keys can be marked checked in web/static/app.js V2_CHECKED:")
        for k in checked:
            print(f'    "{k}": "{name}",')
    return summaries, checked


def cmd_speed(a, goals):
    g = goals["speed"]
    rows, ea, eb, ec, ratios_a, ratios_b = [], [], [], [], [], []
    for r in read_csv(a.ref):
        sw = swing(r["session"], r["swing"])
        ref = num(r.get("ref_speed"))
        if not is_v2(sw) or ref is None:
            continue
        ref_mps = ref * 0.44704 if (r.get("unit") or "mph").strip().lower() == "mph" else ref
        row = {"session": r["session"], "swing": r["swing"], "ref_mps": round(ref_mps, 3)}
        for m, lst, rat in (("a", ea, ratios_a), ("b", eb, ratios_b), ("c", ec, None)):
            v = num(sw.get(f"v2_speed_{m}_mps"))
            err = None if v is None else (v / ref_mps - 1) * 100
            row[f"speed_{m}_mps"], row[f"err_{m}_pct"] = v, None if err is None else round(err, 2)
            lst.append((f"{r['session']}#{r['swing']}", err))
            if rat is not None and v:
                rat.append(ref_mps / v)
        rows.append(row)
    sums = [score("speed (c) integrated, % of reference", ec, g, "%", "v2_speed_c_mps"),
            score("speed (a) rotation x length, %", ea, g, "%", "v2_speed_a_mps"),
            score("speed (b) centripetal / rate, %", eb, g, "%", "v2_speed_b_mps")]
    notes = []
    for m, rat in (("a", ratios_a), ("b", ratios_b)):
        if len(rat) >= 3:
            k = statistics.median(rat)
            spread = statistics.pstdev([x / k for x in rat]) * 100
            notes.append(f"model ({m}) x {k:.3f} would fit the reference (scatter after scaling {spread:.1f} %): "
                         f"a calibration for the board's settings, then re-score on another session")
    return report("speed", Path(a.ref).stem, rows, sums, a.min_swings, notes)


def cmd_address(a, goals):
    g = goals["address"]
    rows, el, ei, ef = [], [], [], []
    for r in read_csv(a.ref):
        sw = swing(r["session"], r["swing"])
        if not is_v2(sw):
            continue
        row = {"session": r["session"], "swing": r["swing"]}
        for name, col, key, lst in (("loft", "gauge_loft_deg", "v2_address_loft_deg", el),
                                    ("lie", "gauge_lie_deg", "v2_address_lie_deg", ei),
                                    ("face", "gauge_face_deg", "v2_address_face_deg", ef)):
            ref, v = num(r.get(col)), num(sw.get(key))
            err = None if ref is None or v is None else v - ref
            row[f"{name}_board"], row[f"{name}_gauge"], row[f"{name}_err"] = v, ref, None if err is None else round(err, 3)
            lst.append((f"{r['session']}#{r['swing']}", err))
        rows.append(row)
    sums = [score("address loft, deg", el, g, "°", "v2_address_loft_deg"),
            score("address lie, deg", ei, g, "°", "v2_address_lie_deg"),
            score("address face (no goal yet; loft/lie's used)", ef, g, "°", None)]
    return report("address", Path(a.ref).stem, rows, sums, a.min_swings)


def cmd_impact(a, goals):
    rows, ef, ep = [], [], []
    sign = -1 if a.flip_face else 1
    for r in read_csv(a.ref):
        sw = swing(r["session"], r["swing"])
        if not is_v2(sw):
            continue
        row = {"session": r["session"], "swing": r["swing"]}
        for name, col, key, lst, sg in (("face", "face_deg", "v2_face_deg", ef, sign),
                                        ("path", "path_deg", "v2_path_deg_experimental", ep, 1)):
            ref, v = num(r.get(col)), num(sw.get(key))
            ref = None if ref is None else sg * ref
            err = None if ref is None or v is None else v - ref
            row[f"{name}_board"], row[f"{name}_ref"], row[f"{name}_err"] = v, ref, None if err is None else round(err, 3)
            lst.append((f"{r['session']}#{r['swing']}", err))
        rows.append(row)
    notes = ["face angle: the board measures it vs address (square to the shaft), a launch monitor vs the "
             "target line: align the club square to the target at address for this check",
             "launch angle isn't measured by the club (it's the ball's)"]
    sums = [score("face angle at impact, deg", ef, goals["face"], "°", "v2_face_deg"),
            score("club path (experimental), deg", ep, goals["path"], "°", "v2_path_deg_experimental")]
    return report("impact", Path(a.ref).stem, rows, sums, a.min_swings, notes)


def cmd_tempo(a, goals):
    gr, gp = goals["tempo"], goals["phase"]
    picks = read_csv(ROOT / "data" / "video" / "video_tempo.csv")
    rows, err = [], {k: [] for k in ("ratio", "back", "down", "ratio1", "back1", "down1")}
    for v in picks:
        if a.sessions and v.get("session") not in a.sessions:
            continue
        if "target-line" in (v.get("notes") or ""):
            continue                                   # down-the-line clips aren't scored (2026-11-11)
        sw = swing(v.get("session", ""), num(v.get("swing")) or 0)
        if not is_v2(sw):
            continue
        fps = num(v.get("fps")) or 240
        ms = [num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")]
        if None in ms:
            ms = [None if num(v.get(k)) is None else num(v.get(k)) / fps * 1000
                  for k in ("takeaway_frame", "top_frame", "impact_frame")]
        if None in ms:
            continue
        vb, vd = ms[1] - ms[0], ms[2] - ms[1]
        row = {"session": v["session"], "swing": v["swing"], "video_back": round(vb, 1), "video_down": round(vd, 1),
               "video_ratio": round(vb / vd, 3)}
        for suf, b, d in (("", "backswing_ms", "downswing_ms"), ("1", "v2_backswing_1ms", "v2_downswing_1ms")):
            sb, sd = num(sw.get(b)), num(sw.get(d))
            if sb is None or not sd:
                continue
            e = {"ratio" + suf: (sb / sd / (vb / vd) - 1) * 100, "back" + suf: sb - vb, "down" + suf: sd - vd}
            for k, x in e.items():
                err[k].append((f"{v['session']}#{v['swing']}", x))
                row[k + "_err"] = round(x, 2)
        rows.append(row)
    sums = [score("tempo ratio, v1 method (5 ms), %", err["ratio"], gr, "%", None),
            score("backswing, v1 method, ms", err["back"], gp, "ms", None),
            score("downswing, v1 method, ms", err["down"], gp, "ms", None),
            score("tempo ratio, 1 ms (reversal top), %", err["ratio1"], gr, "%", "v2_ratio_1ms"),
            score("backswing, 1 ms, ms", err["back1"], gp, "ms", "v2_backswing_1ms"),
            score("downswing, 1 ms, ms", err["down1"], gp, "ms", "v2_downswing_1ms")]
    return report("tempo", "_".join(a.sessions) if a.sessions else "all", rows, sums, a.min_swings)


def cmd_selftest(a, goals):
    """References made from the simulator's truth for a project built by
    web/test/make_v2_sessions.py: checks this script end to end before real references exist."""
    global ROOT, RAW, OUT
    proj = Path(a.project).resolve()
    made = json.loads((proj / "v2_sessions.json").read_text())
    ROOT, RAW, OUT = proj, proj / "data" / "raw", proj / "data" / "processed" / "v2_scores"
    _SWINGS.clear()
    ref = proj / "data" / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    sp, ad, im = [], [], []
    for key, s in made["sessions"].items():
        for i, tf in enumerate(s["truth"], 1):
            t = json.load(open(tf))
            sp.append({"session": s["dir"], "swing": i, "ref_speed": t["speed"]["at_impact_mph"], "unit": "mph",
                       "device": "simulator truth"})
            ad.append({"session": s["dir"], "swing": i, "gauge_loft_deg": t["address"]["loft_deg"],
                       "gauge_lie_deg": t["address"]["lie_deg"], "gauge_face_deg": t["address"]["face_deg"]})
            im.append({"session": s["dir"], "swing": i, "face_deg": -t["impact"]["face_angle_deg"],
                       "path_deg": t["impact"]["path_deg"], "device": "simulator truth, face + = open like TrackMan"})
    for name, rows in (("speed_sim", sp), ("address_sim", ad), ("impact_sim", im)):
        with open(ref / f"{name}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    ns = argparse.Namespace(min_swings=a.min_swings, flip_face=True)
    s1, c1 = cmd_speed(argparse.Namespace(ref=ref / "speed_sim.csv", **vars(ns)), goals)
    s2, c2 = cmd_address(argparse.Namespace(ref=ref / "address_sim.csv", **vars(ns)), goals)
    s3, c3 = cmd_impact(argparse.Namespace(ref=ref / "impact_sim.csv", **vars(ns)), goals)
    n = len(sp)
    ok = (all(s["n"] == n for s in s1 + s2[:2] + s3)
          and "v2_speed_c_mps" in c1 and {"v2_address_loft_deg", "v2_address_lie_deg"} <= set(c2) and "v2_face_deg" in c3)
    print(f"\nselftest: {n} simulated swings scored on every measurement; integrated speed, address loft/lie and "
          f"face angle meet their goals against the truth: {'PASS' if ok else 'FAIL'}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("speed", "address", "impact"):
        p = sub.add_parser(name)
        p.add_argument("ref")
        if name == "impact":
            p.add_argument("--flip-face", action="store_true", help="the reference's face angle is + = open")
    p = sub.add_parser("tempo")
    p.add_argument("sessions", nargs="*")
    p = sub.add_parser("selftest")
    p.add_argument("project")
    ap.add_argument("--min-swings", type=int, default=10, help="swings needed before a key counts as checked")
    a = ap.parse_args()
    if not hasattr(a, "flip_face"):
        a.flip_face = False
    goals, src = load_goals()
    print(f"goals from {src}: " + ", ".join(f"{k} ±{v[0]:g}/±{v[1]:g} {v[2]}" for k, v in goals.items()))
    r = {"speed": cmd_speed, "address": cmd_address, "impact": cmd_impact, "tempo": cmd_tempo, "selftest": cmd_selftest}[a.cmd](a, goals)
    if a.cmd == "selftest":
        sys.exit(0 if r else 1)


if __name__ == "__main__":
    main()
