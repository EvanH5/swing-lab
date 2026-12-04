#!/usr/bin/env python3
"""
Swing Lab: a local website for browsing, comparing and recording swing_lab sessions.

    python3 web/server.py            # then open http://127.0.0.1:8765
    python3 web/server.py --port 9000 --no-browser

Reads data/raw/ (never writes to existing sessions), data/video/ and
data/session_corrections.csv. Recording goes through logger/session_logger.py's
Session class unchanged, so a session recorded here gets exactly the same files,
Session log section, Swing tests rebuild and test-log row as the launcher.

Standard library only, plus pyserial for recording. Works offline.
"""
import argparse
import csv
import json
import math
import mimetypes
import re
import statistics as st
import struct
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
CODE = HERE.parent                                  # this Git repository
sys.path.insert(0, str(CODE / "logger"))
from project_paths import PROJECT as ROOT, VAULT  # noqa: E402  (data + project notes may be outside the repo)
RAW = ROOT / "data" / "raw"
VIDEO = ROOT / "data" / "video"
CAD = ROOT / "hardware" / "cad"                     # clubhead models for the 3D replay (headmodel.py)
STATIC = HERE / "static"

for sub in ("tools", "analysis"):                   # local-only scripts next to the data
    sys.path.append(str(ROOT / sub))

import session_logger  # noqa: E402
from board_link import SerialLink, BoardDetector  # noqa: E402
from stream_logger import extract_packets  # noqa: E402  (same packet parser as the raw launcher)
sys.path.insert(0, str(HERE))
import mediatimes  # noqa: E402  (browser-recorded mp4/webm frame times)
import movmeta  # noqa: E402  (iPhone capture time)
import importer  # noqa: E402  (240 fps clip inbox)
import phonelink  # noqa: E402  (phone camera pairing)
import orient  # noqa: E402  (v2 replay: gyro -> quaternions)
import headmodel  # noqa: E402  (v2 replay: the CAD clubhead)
import blerec  # noqa: E402  (recording over Bluetooth, v2 board)
from collections import deque  # noqa: E402
from session_corrections import load as load_corr, apply as apply_corr  # noqa: E402

try:
    from prototype_versions import load_versions, version_of  # noqa: E402
except ImportError:  # project notes tools are local-only
    load_versions = lambda vault: []          # noqa: E731
    version_of = lambda start, versions: None  # noqa: E731

# Same calibration and address maths as analysis/swing_set.py (kept in one place there).
try:
    from swing_set import address as _address  # noqa: E402
except Exception:
    _OFF, _SC = (0.010, 0.011, 0.157), (0.999, 1.002, 1.006)

    def _address(r):
        a = [float(r[f"address_accel_g_{c}"]) for c in "xyz"]
        x, y = (a[0] - _OFF[0]) / _SC[0], (a[1] - _OFF[1]) / _SC[1]
        z = math.sqrt(max(0.0, 1 - x * x - y * y))
        return dict(x_g=x, y_g=y, z_g=z, roll_deg=math.degrees(math.asin(x)),
                    loft_deg=math.degrees(math.atan2(z, math.hypot(x, y))), z_offset_g=a[2] - z * _SC[2])

try:
    from tempo_consistency import start_at  # noqa: E402
except ImportError:
    start_at = None

THRESH = [20, 40, 60, 80, 100, 150, 200]          # as in analysis/video_tempo_compare.py
GOAL = dict(ratio=(4, 8), back=(10, 25), down=(10, 25))   # ratio in % of the video ratio (2026-11-11)
GYRO_RANGE = 2000
MOVE_G = 0.02                                       # X/Y change between armings that means the board moved


# ---------------------------------------------------------------- data helpers
def num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))


# The gyro reads at most ±2000 °/s per axis, so the rate magnitude can't pass 2000·√3 ≈ 3464 °/s.
# Anything above that is a garbled serial line (e.g. 2026-11-12_ApproachWedge_01 swing 3: 141 730 °/s
# at 1710 ms); it's hidden from the charts and the video sync. The file on disk is left as it is.
# v2 (LSM6DSV320X at +/-4000 dps per axis) can really reach 4000*sqrt(3) ~ 6930 dps, so its
# limit is that plus a margin; v1 keeps 3500.
MAX_RATE_DPS = 3500
MAX_RATE_DPS_V2 = 7700
BIN_MS_PROFILE = 5                                  # the swing report's profile: one row per 5 ms


def read_profile(path, max_dps=MAX_RATE_DPS):
    out = []
    for r in read_csv(path):           # rows cut by a serial drop-out are skipped
        t, v = num(r.get("t_ms")), num(r.get("rate_dps"))
        if t is not None and v is not None and 0 <= v <= max_dps:
            out.append((int(t), v))
    return out


def safe_session(name):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
        return None
    d = RAW / name
    return d if d.is_dir() else None


def session_meta(d, corr, versions):
    try:
        js = json.loads((d / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        js = {"name": d.name}
    js.setdefault("name", d.name)
    apply_corr(corr, d.name, js)
    v = version_of(js.get("start", ""), versions) if versions else None
    js["version"] = v["version"] if v else None
    swings = read_csv(d / "swings.csv")
    statics = read_csv(d / "statics.csv")
    js["n_swings"] = len(swings)
    js["n_statics"] = len(statics)
    js["n_tempo"] = sum(1 for s in swings if num(s.get("tempo_ratio")))
    js["has_video"] = (VIDEO / d.name).is_dir()
    return js


def board_of(r, who_am_i=None):
    """'v2' for prototype v2.0 (swing_lab_v2 firmware, LSM6DSV320X), else 'v1'."""
    if str(r.get("fw") or "").startswith("swing_lab_v2") or r.get("raw_file"):
        return "v2"
    return "v2" if str(who_am_i or "").upper() == "0X73" else "v1"


def session_who(d):
    try:
        return json.loads((d / "session.json").read_text(encoding="utf-8")).get("who_am_i")
    except (OSError, ValueError):
        return None


def swing_row(name, r, corr, who_am_i=None):
    apply_corr(corr, name, r, r.get("swing"))
    out = dict(r)
    out["board"] = board_of(r, who_am_i)
    try:   # the v1 accel calibration and mounting (MPU-6050 on the Uno) only apply to v1
        out["address"] = _address(r) if out["board"] == "v1" else None
    except (KeyError, TypeError, ValueError):
        out["address"] = None
    for k, v in r.items():
        f = num(v)
        if f is not None and k not in ("swing", "time", "club", "notes", "profile_file", "raw_file", "fw"):
            out[k] = f
    out["swing"] = int(num(r.get("swing")) or 0)
    out["session"] = name
    # a synthetic swing sent through the board's pipeline (v2 'S', 0.5.2+): not a real swing, so the
    # Player pages leave it out (Lab still lists it)
    out["dry_run"] = bool(re.search(r"dry[ -]?run", f"{r.get('fw') or ''} {r.get('notes') or ''}", re.I))
    mx = [num(r.get(f"max_abs_gyro_dps_{a}")) for a in "xyz"]
    mx = [m for m in mx if m is not None]
    out["max_axis_dps"] = max(mx) if mx else None
    return out


def video_picks():
    return read_csv(VIDEO / "video_tempo.csv")


# ---------------------------------------------------------------- mp4/mov frame times
def _boxes(buf, start, end):
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", buf[i:i + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", buf[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr:
            return
        yield typ.decode("latin-1"), i + hdr, i + size
        i += size


def _child(buf, s, e, typ):
    for t, a, b in _boxes(buf, s, e):
        if t == typ:
            return a, b
    return None


def _read_moov(path):
    """Returns the bytes of the moov box (without reading the whole file)."""
    with open(path, "rb") as f:
        pos = 0
        size_total = path.stat().st_size
        while pos + 8 <= size_total:
            f.seek(pos)
            hdr = f.read(16)
            size, typ = struct.unpack(">I4s", hdr[:8])
            h = 8
            if size == 1:
                size, h = struct.unpack(">Q", hdr[8:16])[0], 16
            elif size == 0:
                size = size_total - pos
            if typ == b"moov":
                f.seek(pos)
                return f.read(size)
            if size < h:
                return None
            pos += size
    return None


def frame_times(path):
    """Presentation time (s) of every displayed video frame, in display order.

    Mirrors analysis/video_tempo_compare.py: pts = dts + ctts - edit-list start,
    frames with negative pts are hidden by the edit list and are not counted.
    """
    moov = _read_moov(path)
    if not moov:
        return None
    for t, a, b in _boxes(moov, 8, len(moov)):
        if t != "trak":
            continue
        mdia = _child(moov, a, b, "mdia")
        if not mdia:
            continue
        hdlr = _child(moov, *mdia, "hdlr")
        if not hdlr or moov[hdlr[0] + 8:hdlr[0] + 12] != b"vide":
            continue
        mdhd = _child(moov, *mdia, "mdhd")
        ver = moov[mdhd[0]]
        timescale = struct.unpack(">I", moov[mdhd[0] + (20 if ver == 1 else 12):][:4])[0]
        media_time = 0
        edts = _child(moov, a, b, "edts")
        if edts:
            elst = _child(moov, *edts, "elst")
            if elst:
                ev = moov[elst[0]]
                n = struct.unpack(">I", moov[elst[0] + 4:elst[0] + 8])[0]
                p = elst[0] + 8
                for _ in range(n):  # first non-empty edit
                    if ev == 1:
                        _, mt = struct.unpack(">Qq", moov[p:p + 16])
                        p += 20
                    else:
                        _, mt = struct.unpack(">Ii", moov[p:p + 8])
                        p += 12
                    if mt != -1:
                        media_time = mt
                        break
        minf = _child(moov, *mdia, "minf")
        stbl = _child(moov, *minf, "stbl")
        stts = _child(moov, *stbl, "stts")
        n = struct.unpack(">I", moov[stts[0] + 4:stts[0] + 8])[0]
        dts, t0, p = [], 0, stts[0] + 8
        for _ in range(n):
            cnt, delta = struct.unpack(">II", moov[p:p + 8])
            p += 8
            for _ in range(cnt):
                dts.append(t0)
                t0 += delta
        offs = [0] * len(dts)
        ctts = _child(moov, *stbl, "ctts")
        if ctts:
            n = struct.unpack(">I", moov[ctts[0] + 4:ctts[0] + 8])[0]
            p, k = ctts[0] + 8, 0
            for _ in range(n):
                cnt, off = struct.unpack(">Ii", moov[p:p + 8])   # signed in practice, even in v0
                p += 8
                for _ in range(cnt):
                    if k < len(offs):
                        offs[k] = off
                    k += 1
        pts = sorted(d + o - media_time for d, o in zip(dts, offs))
        pts = [x for x in pts if x >= 0]
        return [round(x / timescale, 6) for x in pts]
    return None


_FT_CACHE = {}


def frame_times_cached(path):
    key = (str(path), path.stat().st_mtime)
    if key not in _FT_CACHE:
        try:
            _FT_CACHE[key] = mediatimes.frame_times(path, fallback=frame_times)   # fMP4/WebM, else mov/mp4 tables
        except Exception:
            traceback.print_exc()
            _FT_CACHE[key] = None
    return _FT_CACHE[key]


# ---------------------------------------------------------------- API handlers
def api_sessions(q):
    corr, versions = load_corr(), (load_versions(VAULT) if VAULT.is_dir() else [])
    out = [session_meta(d, corr, versions) for d in sorted(RAW.iterdir()) if d.is_dir()] if RAW.is_dir() else []
    out.sort(key=lambda s: s.get("start") or s["name"], reverse=True)
    return {"sessions": out, "recording": RECORDER.status()["active"]}


def api_session(q, name):
    d = safe_session(name)
    if not d:
        return None
    corr, versions = load_corr(), (load_versions(VAULT) if VAULT.is_dir() else [])
    meta = session_meta(d, corr, versions)
    who = meta.get("who_am_i")
    swings = [swing_row(name, r, corr, who) for r in read_csv(d / "swings.csv")]
    statics = []
    for r in read_csv(d / "statics.csv"):
        statics.append({k: (num(v) if num(v) is not None and k not in ("time", "windows_file") else v)
                        for k, v in r.items()})
    vids = {int(num(v["swing"]) or 0): v for v in video_picks() if v.get("session") == name}
    groups = autos_by_swing(name)
    files = session_clip_files(name)
    for s in swings:
        al = groups.get((name, s["swing"]), [])
        a = al[0] if al else None              # 240 fps clip before a live one (auto_rank)
        hand = vids.get(s["swing"])
        s["video"] = (hand or {}).get("video") or (a or {}).get("video") or None
        s["auto"] = auto_pick(a) if a else None
        s["videos"] = clip_list(hand, al, files.get(s["swing"], []))
    # movement between armings (> ~0.02 g on X/Y means the board moved)
    prev = None
    for s in swings:
        a = s.get("address")
        if a and prev:
            s["address_change_g"] = max(abs(a["x_g"] - prev["x_g"]), abs(a["y_g"] - prev["y_g"]))
        prev = a or prev
    return {"session": meta, "swings": swings, "statics": statics, "move_g": MOVE_G}


def api_profile(q, name, swing):
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    if not row:
        return None
    fname = row.get("profile_file") or f"swing_{int(swing):02d}.csv"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", fname):
        return None
    lim = MAX_RATE_DPS_V2 if board_of(row, session_who(d)) == "v2" else MAX_RATE_DPS
    return {"points": read_profile(d / fname, lim)}


def read_raw_v2(path):
    """A v2 raw swing (raw_NN.csv: '# odr_hz=.. gyro_mdps_per_lsb=..' header, counts) in units:
    rows of t_ms, gyro dps (x, y, z), low-g g (x, y, z), high-g g (x, y, z); and the header scales."""
    scales, rows = {}, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("#"):
                for kv in line[1:].split():
                    k, _, v = kv.partition("=")
                    if num(v) is not None:
                        scales[k] = float(v)
                continue
            if not line[:1].isdigit():
                continue
            try:
                rows.append([int(x) for x in line.split(",")[:10]])
            except ValueError:
                continue
    g = scales.get("gyro_mdps_per_lsb", 140.0) / 1000      # board-written; defaults = swingcore/config.h
    a = scales.get("xl_mg_per_lsb", 0.488) / 1000
    hg = scales.get("hg_mg_per_lsb", 10.417) / 1000
    out = [[r[0] / 1000, r[1] * g, r[2] * g, r[3] * g, r[4] * a, r[5] * a, r[6] * a, r[7] * hg, r[8] * hg, r[9] * hg]
           for r in rows]
    return scales, out


_V2RAW = {}
V2_EVENTS = ("address_start", "takeaway", "top", "top_valley", "impact", "finish")


def v2raw(path, bias=(0.0, 0.0, 0.0)):
    """raw_NN.csv at 1 ms: per ms the mean of each axis and the largest magnitude, plus the
    detector's filtered rate (bias removed, 3-point median per axis, magnitude, EMA 0.5 per sample,
    as swingcore/detector does) and the sample gaps. Cached by file time."""
    key = (str(path), path.stat().st_mtime, tuple(bias))
    if key in _V2RAW:
        return _V2RAW[key]
    scales, rows = read_raw_v2(path)
    out = {"scales": scales, "rows": len(rows), "gaps": 0, "points": []}
    if not rows:
        return out
    dt = sorted(rows[i + 1][0] - rows[i][0] for i in range(len(rows) - 1)) or [1]
    nominal = dt[len(dt) // 2]
    out["gaps"] = sum(1 for i in range(len(rows) - 1) if rows[i + 1][0] - rows[i][0] > 1.5 * nominal)
    out["sample_ms"] = nominal
    ema, hist = None, []
    bins = {}
    for r in rows:
        w = [r[1] - bias[0], r[2] - bias[1], r[3] - bias[2]]
        hist = (hist + [w])[-3:]
        med = [sorted(x[k] for x in hist)[len(hist) // 2] for k in range(3)]
        m = math.sqrt(sum(v * v for v in med))
        ema = m if ema is None else ema + 0.5 * (m - ema)
        b = int(r[0] // 1)
        e = bins.setdefault(b, [0, [0.0] * 3, 0.0, 0.0, 0.0, 0.0])
        e[0] += 1
        for k in range(3):
            e[1][k] += w[k]
        e[2] = max(e[2], math.sqrt(sum(v * v for v in w)))
        e[3] = max(e[3], ema)
        e[4] = max(e[4], math.sqrt(r[4] ** 2 + r[5] ** 2 + r[6] ** 2))
        e[5] = max(e[5], math.sqrt(r[7] ** 2 + r[8] ** 2 + r[9] ** 2))
    for b in sorted(bins):
        n, sm, rate, filt, lo, hi = bins[b]
        out["points"].append([b, round(sm[0] / n, 1), round(sm[1] / n, 1), round(sm[2] / n, 1), round(rate, 1),
                              round(filt, 1), round(lo, 3), round(hi, 2)])
    if len(_V2RAW) > 64:
        _V2RAW.clear()
    _V2RAW[key] = out
    return out


def api_v2raw(q, name, swing):
    """GET /api/v2raw/<session>/<swing>: a v2 swing's raw_NN.csv at 1 ms with its events and ranges."""
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    fname = (row or {}).get("raw_file") or ""
    if not row or not re.fullmatch(r"raw_\d+\.csv", fname) or not (d / fname).exists():
        return {"available": False}
    bias = tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")
    r = v2raw(d / fname, bias)
    sc = r["scales"]
    fs = {"gyro_dps": num(row.get("cfg_gyro_fs_dps")) or 4000, "lowg_g": num(row.get("cfg_xl_fs_g")) or 16,
          "highg_g": num(row.get("cfg_hg_fs_g")) or 320}
    # the largest count each channel can give (gyro +/-4000 dps = +/-28 571 counts at 140 mdps)
    lsb = {"gyro_dps": sc.get("gyro_mdps_per_lsb", 140.0) / 1000, "lowg_g": sc.get("xl_mg_per_lsb", 0.488) / 1000,
           "highg_g": sc.get("hg_mg_per_lsb", 10.417) / 1000}
    clip = {k: min(fs[k], 32767 * lsb[k]) for k in fs}
    events = {}
    for k in V2_EVENTS:      # -1 = not found (e.g. the finish after the capture's 300 ms past the peak)
        v = num(row.get(f"v2_{k}_ms"))
        events[k] = v if v is not None and v >= 0 else None
    return {"available": True, "file": fname, "rows": r["rows"], "odr_hz": sc.get("odr_hz"),
            "sample_ms": r.get("sample_ms"), "gaps": r["gaps"], "fs": fs, "clip": clip, "lsb": lsb,
            "events": events, "profile_t0_ms": num(row.get("v2_profile_t0_ms")),
            "cols": ["t_ms", "gx", "gy", "gz", "rate", "filtered", "lowg", "highg"], "points": r["points"]}


_V2ORIENT = {}


def api_v2orient(q, name, swing):
    """GET /api/v2orient/<session>/<swing>: the club's orientation through a v2 swing (quaternions every
    ~2 ms from raw_NN.csv's gyro, bias at arming removed), for the replay. See web/orient.py."""
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    fname = (row or {}).get("raw_file") or ""
    if not row or not re.fullmatch(r"raw_\d+\.csv", fname) or not (d / fname).exists():
        return {"available": False}
    path = d / fname
    bias = tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")
    events = {}
    for k in V2_EVENTS:
        v = num(row.get(f"v2_{k}_ms"))
        events[k] = v if v is not None and v >= 0 else None
    apply_corr(load_corr(), name, row, row.get("swing"))
    settings = importer.load_settings()
    club = club_spec(row.get("club"), settings)
    key = (str(path), path.stat().st_mtime, bias, club["lie_deg"])
    if key not in _V2ORIENT:
        scales, rows = read_raw_v2(path)
        if len(_V2ORIENT) > 32:
            _V2ORIENT.clear()
        _V2ORIENT[key] = orient.orientation(rows, events, bias, lie_deg=club["lie_deg"], odr_hz=scales.get("odr_hz"))
    out = dict(_V2ORIENT[key])
    if out.get("available"):
        out["club"] = club
    out["events"] = events
    out["measured"] = {"lie_deg": num(row.get("v2_address_lie_deg")), "loft_deg": num(row.get("v2_address_loft_deg"))}
    out["head"] = head_meta(settings)
    return out


# ---- clubs (Settings > Clubs): length, loft and lie per club, typical values until the player
# enters their own. The replay pivots the club about the middle of the hands, so its length is the
# club's length minus how far down the grip the hands are.
CLUB_TYPICAL = {        # name: (length in, loft deg, lie deg): typical modern steel-shafted set, men's
    "Driver": (45.5, 10.5, 58.0), "3 Wood": (43.0, 15.0, 58.5), "5 Wood": (42.0, 18.0, 59.0),
    "3 Hybrid": (40.5, 19.0, 59.5), "4 Hybrid": (40.0, 22.0, 60.0),
    "4 Iron": (38.5, 21.0, 61.0), "5 Iron": (38.0, 24.0, 61.5), "6 Iron": (37.5, 27.0, 62.0),
    "7 Iron": (37.0, 31.0, 62.5), "8 Iron": (36.5, 35.0, 63.0), "9 Iron": (36.0, 40.0, 63.5),
    "Pitching Wedge": (35.75, 45.0, 64.0), "Approach Wedge": (35.5, 50.0, 64.0),
    "Sand Wedge": (35.25, 56.0, 64.0), "Lob Wedge": (35.0, 60.0, 64.0), "Putter": (34.0, 3.0, 70.0),
}
CLUB_FALLBACK = "Approach Wedge"       # the club every swing so far was made with
HANDS_IN_DEFAULT = 4.0                 # grip end to the middle of the hands (assumed until measured)
CLUB_LIMITS = {"length_in": (25.0, 50.0), "loft_deg": (0.0, 70.0), "lie_deg": (45.0, 80.0)}


def club_key(c):
    """'7iron', '7 Iron' and '7 iron' are the same club (clubpicker.js clubKey)."""
    return re.sub(r"[^a-z0-9]+", "", str(c or "").lower())


def club_spec(club, settings=None):
    """The club's length / loft / lie: the player's own (Settings), else typical, else assumed."""
    s = settings if settings is not None else importer.load_settings()
    mine = s.get("club_specs") or {}
    hands = num(s.get("hands_in"))
    hands = HANDS_IN_DEFAULT if hands is None else hands
    k = club_key(club)
    typ = {club_key(n): (n, v) for n, v in CLUB_TYPICAL.items()}
    base_name, source = club or CLUB_FALLBACK, "typical"
    if k in typ:
        base_name, (L, loft, lie) = typ[k][0], typ[k][1]
    else:
        L, loft, lie = CLUB_TYPICAL[CLUB_FALLBACK]
        source = "assumed"
    own = mine.get(k) if k else None
    if isinstance(own, dict):
        L = num(own.get("length_in")) or L
        loft = num(own.get("loft_deg")) if num(own.get("loft_deg")) is not None else loft
        lie = num(own.get("lie_deg")) or lie
        base_name, source = own.get("name") or base_name, "yours"
    return {"name": base_name, "club": club, "source": source, "length_in": L, "loft_deg": loft, "lie_deg": lie,
            "hands_in": hands, "hands_assumed": num(s.get("hands_in")) is None,
            "length_m": round((L - hands) * 0.0254, 4), "assumed": source != "yours"}


def head_meta(settings=None):
    """The clubhead model the replay draws (Settings > Clubs, else the newest in hardware/cad)."""
    s = settings if settings is not None else importer.load_settings()
    try:
        models = headmodel.list_models(CAD)
        if not models:
            return None
        want = s.get("head_model")
        mid = want if any(m["id"] == want for m in models) else models[0]["id"]
        return headmodel.meta(CAD, mid)
    except (OSError, ValueError, KeyError) as e:
        return {"error": str(e)}


def api_headmodels(q):
    s = importer.load_settings()
    models = headmodel.list_models(CAD)
    cur = head_meta(s)
    return {"models": [{k: m[k] for k in ("id", "name", "folder", "frame_assumed")} for m in models],
            "selected": s.get("head_model") or "", "current": cur and cur.get("id"),
            "folder": "hardware/cad"}


def head_mesh_path(q):
    mid = (q.get("id") or [""])[0]
    if not mid or ".." in mid.split("/"):
        return None
    try:
        return headmodel.mesh_file(CAD, importer.APP_DIR / "head_cache", mid)
    except (OSError, ValueError, KeyError):
        traceback.print_exc()
        return None


def api_all_swings(q):
    corr = load_corr()
    out = []
    if RAW.is_dir():
        for d in sorted(RAW.iterdir()):
            rows = read_csv(d / "swings.csv")
            who = session_who(d) if rows else None
            for r in rows:
                out.append(swing_row(d.name, r, corr, who))
    out.sort(key=lambda s: s.get("time") or "")
    vids = {(v.get("session"), int(num(v.get("swing")) or 0)): v.get("video") for v in video_picks()}
    groups = autos_by_swing()
    for key, al in groups.items():
        vids.setdefault(key, al[0].get("video"))
    day, day_n = None, 0
    for i, s in enumerate(out, 1):
        s["n"] = i
        s["video"] = vids.get((s["session"], s["swing"])) or None
        s["n_videos"] = len({x for x in [s["video"]] + [r.get("video") for r in groups.get((s["session"], s["swing"]), [])] if x})
        # Swing number within the day, across the sessions a USB unplug split it into, in time order,
        # so "Nov 11 · Swing 7" matches the 7th clip filmed that day.
        d = (s.get("time") or s["session"])[:10]
        day_n = day_n + 1 if d == day else 1
        day = d
        s["day"], s["day_n"] = d, day_n
    return {"swings": out}


def api_videos(q):
    corr = load_corr()
    rows = []
    for v in video_picks():
        d = safe_session(v.get("session", ""))
        if not d:
            continue
        sw = next((r for r in read_csv(d / "swings.csv") if r.get("swing") == v.get("swing")), None)
        if not sw:
            continue
        row = swing_row(d.name, sw, corr, session_who(d))
        fps = num(v.get("fps")) or 240
        tk, tp, im = (num(v.get(k)) for k in ("takeaway_frame", "top_frame", "impact_frame"))
        # real ms of each event: the *_ms columns when present (clips that drop frames,
        # 2026-11-11), else frame / fps (evenly spaced clips)
        ms = [num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")]
        if None in ms:
            ms = [None if x is None else x / fps * 1000 for x in (tk, tp, im)]
        tk_ms, tp_ms, im_ms = ms
        rec = {"session": d.name, "swing": row["swing"], "club": row.get("club"), "video": v.get("video"),
               "fps": fps, "takeaway_frame": tk, "top_frame": tp, "impact_frame": im,
               "takeaway_ms": tk_ms, "top_ms": tp_ms, "impact_ms": im_ms, "notes": v.get("notes"),
               # down-the-line clips miss the early takeaway (2026-11-11), so they aren't scored
               "scored": "target-line" not in (v.get("notes") or ""),
               "method": v.get("method"), "picked_by": v.get("picked_by"),
               "sketch": {k: row.get(k) for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms",
                                                  "backswing_ms", "downswing_ms", "tempo_ratio")},
               "board": row["board"],
               # v2: the 1 ms events too (top = rotation reversal), scored as a second row
               "sketch_1ms": ({"backswing_ms": row.get("v2_backswing_1ms"), "downswing_ms": row.get("v2_downswing_1ms"),
                               "tempo_ratio": row.get("v2_ratio_1ms")} if row["board"] == "v2" else None)}
        if None not in (tk_ms, tp_ms, im_ms):
            vb, vd = tp_ms - tk_ms, im_ms - tp_ms
            rec["video_back"], rec["video_down"], rec["video_ratio"] = vb, vd, vb / vd if vd else None
            peak, top = row.get("tempo_peak_ms"), row.get("tempo_top_ms")
            if peak is not None:
                prof = read_profile(d / (sw.get("profile_file") or ""))
                t_take = peak - (im_ms - tk_ms)
                rec["video_on_sensor"] = {"takeaway": t_take, "top": peak - (im_ms - tp_ms), "impact": peak}
                if prof:
                    rec["rate_at_video_takeaway"] = min(prof, key=lambda p: abs(p[0] - t_take))[1]
                if top is not None and prof:
                    th = {}
                    for thr in THRESH:
                        s = row.get("tempo_start_ms") if thr == 20 else (start_at(prof, thr, top) if start_at else None)
                        th[str(thr)] = (top - s) if s is not None else None
                    rec["back_at"] = th
                    rec["down"] = peak - top
        rows.append(rec)
    # threshold scoring (same goals as video_tempo_compare.py)
    score = []
    for thr in THRESH:
        e_r, e_b = [], []
        for r in rows:
            b = (r.get("back_at") or {}).get(str(thr))
            if b is None or not r.get("down") or r.get("video_ratio") is None or not r.get("scored", True):
                continue
            e_b.append(b - r["video_back"])
            e_r.append((b / r["down"] / r["video_ratio"] - 1) * 100)
        if not e_r:
            continue
        sd = st.stdev(e_r) if len(e_r) > 1 else 0.0
        score.append({"thr": thr, "n": len(e_r), "ratio_mean": st.mean(e_r), "ratio_sd": sd,
                      "ratio_max": max(map(abs, e_r)), "back_mean": st.mean(e_b), "back_max": max(map(abs, e_b)),
                      "ratio_mae": st.mean(map(abs, e_r)), "back_mae": st.mean(map(abs, e_b)),
                      # average goal judged on the mean absolute error, so errors of opposite sign can't cancel
                      "ratio_ok": st.mean(map(abs, e_r)) <= GOAL["ratio"][0] and max(map(abs, e_r)) <= GOAL["ratio"][1],
                      "back_ok": st.mean(map(abs, e_b)) <= GOAL["back"][0] and max(map(abs, e_b)) <= GOAL["back"][1]})
    return {"videos": rows, "thresholds": score, "goals": GOAL}


def _sensor_events(session=None, swing=None, raw=None):
    """(takeaway, top, peak) on the sensor clock (ms) for a swing or a raw-capture swing."""
    if raw:
        p = raw_file(raw)
        a = analyse_raw(p) if p else None
        sw = next((x for x in (a or {}).get("swings", []) if x["n"] == int(swing or 1)), None)
        if sw and "takeaway_ms" in sw:
            return sw["takeaway_ms"], sw["top_ms"], sw["impact_ms"]
        return None
    d = safe_session(session or "")
    if not d:
        return None
    r = next((x for x in read_csv(d / "swings.csv") if str(x.get("swing")) == str(swing)), None)
    ev = tuple(num((r or {}).get(k)) for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms"))
    return ev if None not in ev else None


def _phases(tk, tp, im):
    if None in (tk, tp, im) or im <= tp:
        return None
    return {"back": tp - tk, "down": im - tp, "ratio": (tp - tk) / (im - tp)}


def api_auto(q):
    """Automatic video picks vs the hand picks and vs the sensor (scored against the notebook goals)."""
    hand = {}
    for v in video_picks():
        ms = [num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")]
        if None in ms:
            fps = num(v.get("fps")) or 240
            ms = [None if num(v.get(k)) is None else num(v.get(k)) / fps * 1000 for k in ("takeaway_frame", "top_frame", "impact_frame")]
        hand[v.get("video")] = (ms, v.get("method"))
    for rows in raw_video_picks().values():
        for v in rows:
            hand[v.get("video")] = ([num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")], v.get("method"))
    out = []
    for r in auto_rows():
        a = auto_pick(r)
        rec = dict(a, session=r.get("session") or None, raw=r.get("raw") or None, swing=int(num(r.get("swing")) or 1))
        rec["exists"] = bool(media_path(r.get("video") or ""))
        ev = _sensor_events(rec["session"], rec["swing"], rec["raw"])
        auto_ph = _phases(a["takeaway_ms"], a["top_ms"], a["impact_ms"])
        rec["video_phases"] = auto_ph
        if ev:
            rec["sensor"] = dict(_phases(*ev) or {}, takeaway=ev[0], top=ev[1], peak=ev[2])
            if auto_ph and rec["sensor"].get("ratio"):
                sp = rec["sensor"]
                rec["err_sensor"] = {"back": sp["back"] - auto_ph["back"], "down": sp["down"] - auto_ph["down"],
                                     "ratio_pct": (sp["ratio"] / auto_ph["ratio"] - 1) * 100}
        h = hand.get(r.get("video"))
        if h and None not in h[0]:
            hm = h[0]
            rec["hand"] = {"takeaway_ms": hm[0], "top_ms": hm[1], "impact_ms": hm[2], "method": h[1], **(_phases(*hm) or {})}
            if auto_ph:
                rec["err_hand"] = {"takeaway": a["takeaway_ms"] - hm[0], "top": a["top_ms"] - hm[1], "impact": a["impact_ms"] - hm[2],
                                   "back": auto_ph["back"] - rec["hand"]["back"], "down": auto_ph["down"] - rec["hand"]["down"],
                                   "ratio_pct": (auto_ph["ratio"] / rec["hand"]["ratio"] - 1) * 100}
        out.append(rec)
    # every filmed swing/capture that could be analysed (for "analyse all")
    todo = []
    for v in video_picks():
        if "target-line" in (v.get("notes") or ""):
            continue
        if _sensor_events(v.get("session"), v.get("swing")):
            todo.append({"video": v.get("video"), "session": v.get("session"), "swing": int(num(v.get("swing")) or 1), "fps": num(v.get("fps")) or 240})
    for name, rows in raw_video_picks().items():
        for v in rows:
            p = raw_file(v.get("raw") or "")
            if p and _sensor_events(raw=p.stem, swing=int(num(v.get("swing")) or 1)):
                todo.append({"video": v.get("video"), "raw": p.stem, "swing": int(num(v.get("swing")) or 1), "fps": num(v.get("fps")) or 240})
    return {"auto": out, "filmed": todo, "goals": GOAL}


def api_sensor_curve(q):
    """The sensor curve a video is synced to: 200 Hz profile (swing) or the raw capture's filtered rate in 5 ms bins."""
    raw, sess, swing = (q.get("raw") or [""])[0], (q.get("session") or [""])[0], int(num((q.get("swing") or ["1"])[0]) or 1)
    ev = _sensor_events(sess or None, swing, raw or None)
    if not ev:
        return {"error": "the sensor did not time this swing (no takeaway/top/peak), so a video cannot be synced to it"}
    if raw:
        a = analyse_raw(raw_file(raw))
        t, ema = a["_t"], a["_ema"]
        lo, hi = ev[2] - 2600, ev[2] + 400
        bins = {}
        for j in range(len(t)):
            if lo <= t[j] <= hi:
                b = t[j] // 5 * 5
                bins[b] = max(bins.get(b, 0), ema[j])
        pts = [[b, round(v, 1)] for b, v in sorted(bins.items())]
    else:
        d = safe_session(sess)
        row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
        fname = (row or {}).get("profile_file") or f"swing_{swing:02d}.csv"
        pts = read_profile(d / fname) if re.fullmatch(r"[A-Za-z0-9_.-]+", fname) else []
    return {"pts": pts, "takeaway": ev[0], "top": ev[1], "peak": ev[2]}


def api_video_frames(q):
    rel = (q.get("path") or [""])[0]
    p = media_path(rel)
    if not p:
        return None
    ft = frame_times_cached(p)
    return {"frame_times": ft}


def media_path(rel):
    rel = unquote(rel)
    if rel.startswith("data/video/"):
        rel = rel[len("data/video/"):]
    p = (VIDEO / rel).resolve()
    try:
        p.relative_to(VIDEO.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


# ---------------------------------------------------------------- dropped videos + automatic picks
# A video dropped on a swing (or raw capture) page is saved under data/video/ (never over an
# existing file) and analysed in the browser (static/vsync.js). The automatic picks go to
# data/video/auto_video.csv, separate from the hand picks in video_tempo.csv / raw_video.csv.
AUTO_CSV = VIDEO / "auto_video.csv"
AUTO_COLS = ["video", "session", "swing", "raw", "fps", "takeaway_ms", "top_ms", "impact_ms", "back_ms", "down_ms",
             "ratio", "sync_r", "shape_lag_ms", "warnings", "method", "analysed",
             # 2026-11-23: where the clip came from (drop = dropped on a page, import = 240 fps inbox import,
             # live = recorded by Swing Lab), the phone/Mac clock offset and the clock-based placement
             "source", "clock_offset_ms", "rough_lag_ms", "camera"]
SOURCES = ("drop", "import", "live")
VIDEO_EXT = (".mov", ".mp4", ".m4v", ".webm")
MAX_UPLOAD = 4 << 30
_AUTO_LOCK = threading.Lock()


def auto_rows():
    return read_csv(AUTO_CSV)


def auto_for(session=None, swing=None, raw=None):
    for r in auto_rows():
        if raw is not None:
            if (r.get("raw") or "").lower() == raw.lower() and int(num(r.get("swing")) or 1) == int(swing or 1):
                return r
        elif r.get("session") == session and str(int(num(r.get("swing")) or 0)) == str(swing):
            return r
    return None


def auto_pick(r):
    """An auto_video.csv row in the same shape as a hand pick (real ms on the video clock)."""
    if not r:
        return None
    out = {"video": r.get("video"), "fps": num(r.get("fps")) or 240, "auto": True,
           "method": r.get("method"), "picked_by": "Swing Lab (automatic)", "analysed": r.get("analysed"),
           "warnings": [w for w in (r.get("warnings") or "").split(" | ") if w],
           "sync_r": num(r.get("sync_r")), "shape_lag_ms": num(r.get("shape_lag_ms")),
           "source": r.get("source") or "drop", "camera": r.get("camera") or None,
           "clock_offset_ms": num(r.get("clock_offset_ms")), "rough_lag_ms": num(r.get("rough_lag_ms"))}
    for k in ("takeaway_ms", "top_ms", "impact_ms"):
        out[k] = num(r.get(k))
    return out


def auto_rank(r):
    """Which automatic pick scores a swing: 240 fps clips (dropped or imported) before live clips.
    Hand picks (video_tempo.csv) always win over both; that is decided by the callers."""
    return 1 if (r.get("source") or "drop") == "live" else 0


def autos_by_swing(session=None):
    """{(session, swing): [auto_video.csv rows, best first]} for clips that still exist."""
    rows = [r for r in auto_rows() if r.get("session") and (not session or r.get("session") == session)
            and media_path(r.get("video") or "")]
    rows.sort(key=lambda r: r.get("analysed") or "", reverse=True)    # newest first within a rank
    rows.sort(key=auto_rank)
    out = {}
    for r in rows:
        out.setdefault((r["session"], int(num(r.get("swing")) or 0)), []).append(r)
    return out


def session_clip_files(session):
    """{swing: [data/video paths]} of the clip files saved for a session (swing_NN.ext, swing_NN_2.ext, ...)."""
    d = VIDEO / session
    out = {}
    if d.is_dir():
        for p in sorted(d.iterdir()):
            m = re.fullmatch(r"swing_(\d+)(?:_\d+)?(\.[A-Za-z0-9]+)", p.name)
            if m and m.group(2).lower() in VIDEO_EXT:
                out.setdefault(int(m.group(1)), []).append(f"data/video/{session}/{p.name}")
    return out


def clip_list(hand, autos, files=()):
    """Every clip of a swing for the page's clip tabs: the hand-picked clip first, then the automatic ones,
    then clips saved but not analysed yet (a live clip has a frame log next to it)."""
    out, seen = [], set()
    if hand and hand.get("video"):
        out.append({"video": hand["video"], "source": "hand", "fps": num(hand.get("fps")) or 240, "scored": True})
        seen.add(hand["video"])
    for i, r in enumerate(autos):
        a = auto_pick(r)
        if r.get("video") in seen:              # the hand-picked clip, also analysed automatically
            out[0]["auto"] = a
            continue
        out.append({"video": r.get("video"), "source": a["source"], "fps": a["fps"], "camera": a.get("camera"),
                    "auto": a, "scored": not out and i == 0})
        seen.add(r.get("video"))
    for v in files:
        if v not in seen:
            fl = read_frames_log(v)
            out.append({"video": v, "source": "live" if fl else "drop", "auto": None, "scored": False,
                        "fps": num((fl or {}).get("meta", {}).get("fps_measured")) if fl else None,
                        "camera": (fl or {}).get("meta", {}).get("camera") if fl else None})
            seen.add(v)
    return out


def save_auto(body):
    video = str(body.get("video") or "")
    if not media_path(video):
        return {"error": "video not found under data/video/"}
    row = {k: "" for k in AUTO_COLS}
    row["video"] = "data/video/" + video[len("data/video/"):] if video.startswith("data/video/") else "data/video/" + video
    sess = body.get("session")
    if sess:
        if not safe_session(sess):
            return {"error": "unknown session"}
        row["session"] = sess
    if body.get("raw"):
        if not raw_file(body["raw"]):
            return {"error": "unknown raw capture"}
        row["raw"] = body["raw"]
    row["swing"] = str(int(num(body.get("swing")) or 1))
    for k in ("fps", "takeaway_ms", "top_ms", "impact_ms", "back_ms", "down_ms", "ratio", "sync_r", "shape_lag_ms",
              "clock_offset_ms", "rough_lag_ms"):
        f = num(body.get(k))
        row[k] = "" if f is None else (f"{f:.4f}" if k in ("ratio", "sync_r") else f"{f:.1f}")
    row["warnings"] = " | ".join(str(w) for w in (body.get("warnings") or []))[:500]
    row["method"] = str(body.get("method") or "")[:120]
    row["source"] = body.get("source") if body.get("source") in SOURCES else "drop"
    row["camera"] = str(body.get("camera") or "")[:80].replace("\n", " ")
    row["analysed"] = time.strftime("%Y-%m-%d %H:%M")
    with _AUTO_LOCK:
        rows = [r for r in auto_rows() if r.get("video") != row["video"]]
        rows.append(row)
        AUTO_CSV.parent.mkdir(parents=True, exist_ok=True)
        tmp = AUTO_CSV.with_suffix(".tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=AUTO_COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        tmp.replace(AUTO_CSV)
    return {"ok": True, "row": row}


def upload_target(q):
    """Where a dropped video goes: data/video/<session>/swing_NN.ext or data/video/raw/<capture>.ext."""
    fname = unquote((q.get("filename") or [""])[0])
    ext = Path(fname).suffix.lower()
    if ext not in VIDEO_EXT:
        return None, "Only .mov, .mp4 or .m4v videos."
    sess, raw = (q.get("session") or [""])[0], (q.get("raw") or [""])[0]
    swing = int(num((q.get("swing") or ["1"])[0]) or 1)
    if sess:
        if not safe_session(sess):
            return None, "unknown session"
        base = VIDEO / sess / f"swing_{swing:02d}"
    elif raw:
        p = raw_file(raw)
        if not p:
            return None, "unknown raw capture"
        base = VIDEO / "raw" / (p.stem.replace(" ", "_") + ("" if swing == 1 else f"_swing{swing}"))
    else:
        return None, "no swing given"
    target, n = base.with_suffix(ext), 2
    while target.exists():                      # never overwrite a video that is already there
        target = base.parent / f"{base.name}_{n}{ext}"
        n += 1
    return target, None


# ---------------------------------------------------------------- raw 1 kHz captures (step 8)
# The sketch's swing-mode pipeline replayed on a raw capture (same as analysis/raw_tempo.py, kept
# here so the site needs nothing outside web/ and logger/): gyro bias from the stillest 500 ms,
# bias removal -> 3-point median per axis -> magnitude -> EMA 0.5 -> max per 5 ms bin, trigger at
# 600 dps, stop 250 ms after the peak, then analyzeTempo() (new valley rule) on the last 2.5 s.
RAW_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,80}\.csv", re.I)
RAW_LSB_G, RAW_LSB_A, RAW_CLIP = 16.4, 2048.0, 32700
_RAWC = {}


def raw_file(name):
    name = unquote(name or "")
    if not name.lower().endswith(".csv"):
        name += ".csv"
    if not RAW_FILE.fullmatch(name):
        return None
    p = RAW / name
    return p if p.is_file() else None


def _tempo_bins(prof, start_dps=20):
    """analyzeTempo() of the sketch (new valley rule). Returns (start, top, peak) bin indices or a reason."""
    n = len(prof)
    if n < 40:
        return "buffer too short"

    def sm(i):
        vals = [prof[j] for j in (i - 1, i, i + 1) if 0 <= j < n]
        return sum(vals) // len(vals)
    pv, pk = -1, 0
    for i in range(n):
        v = sm(i)
        if v > pv:
            pv, pk = v, i
    hyst = max(pv // 20, 30)
    mn, mi = pv, pk
    for i in range(pk - 1, -1, -1):
        v = sm(i)
        if v < mn:
            mn, mi = v, i
        elif v > mn + hyst and mn < pv // 4:
            break
    top = mi
    if pk - top < 20 or pk - top > 160:
        return "top of swing not found"
    mx, mxi = sm(top), top
    for i in range(top - 1, -1, -1):
        v = sm(i)
        if v > mx:
            mx, mxi = v, i
        elif v < mx - hyst:
            break
    if mx < 2 * start_dps:
        return "no backswing found"
    i = mxi
    while i > 0 and sm(i) > start_dps:
        i -= 1
    if i == 0 and sm(0) > start_dps:
        return "takeaway start is before the buffer"
    return i, top, pk


def raw_video_picks():
    out = {}
    for r in read_csv(VIDEO / "raw_video.csv"):
        name = (r.get("raw") or "").strip()
        if name:
            out.setdefault(name.lower(), []).append(r)
    return out


def analyse_raw(p):
    key = (str(p), p.stat().st_mtime)
    if key in _RAWC:
        return _RAWC[key]
    rows = []
    with open(p, newline="") as f:
        for r in csv.reader(f):
            if len(r) != 9 or r[0] == "n":
                continue
            try:
                rows.append([int(x) for x in r])
            except ValueError:
                pass
    if not rows:
        return None
    n0 = rows[0][0]
    t = [r[0] - n0 for r in rows]
    lost = sum(max(0, b - a - 1) for a, b in zip(t, t[1:]))
    gaps = sum(1 for a, b in zip(t, t[1:]) if b - a != 1)
    # gyro bias: stillest 500 samples (the sketch calibrates on 500 still samples at arming)
    best = None
    for s0 in range(0, max(1, len(rows) - 500), 50):
        seg = rows[s0:s0 + 500]
        spread = max(max(r[k] for r in seg) - min(r[k] for r in seg) for k in (6, 7, 8)) / RAW_LSB_G
        if best is None or spread < best[0]:
            best = (spread, [sum(r[k] for r in seg) / len(seg) for k in (6, 7, 8)], t[s0])
    wobble, bias, bias_at = best
    g = [[(r[6 + k] - bias[k]) / RAW_LSB_G for k in range(3)] for r in rows]
    gm = [math.sqrt(a * a + b * b + c * c) for a, b, c in g]
    am = [math.sqrt(r[2] ** 2 + r[3] ** 2 + r[4] ** 2) / RAW_LSB_A for r in rows]
    # sketch pipeline, swing by swing (after a swing it waits for 0.5 s below 100 dps, like re-arming)
    hist = [[0.0, 0.0, 0.0] for _ in range(3)]
    ema, bins, bmax, cnt = 0.0, [], 0.0, 0
    swings, armed, quiet = [], True, 0
    swinging, pk_v, pk_t = False, 0.0, 0
    emas = []
    for i, r in enumerate(rows):
        ss = 0.0
        for k in range(3):
            hh = hist[k]
            hh[2], hh[1] = hh[1], hh[0]
            hh[0] = r[6 + k] - bias[k]
            ss += sorted(hh)[1] ** 2
        ema += 0.5 * (math.sqrt(ss) / RAW_LSB_G - ema)
        emas.append(ema)
        bmax, cnt = max(bmax, ema), cnt + 1
        if cnt == 5:
            bins.append((t[i] - 4, int(bmax + 0.5)))
            bmax, cnt = 0.0, 0
        if not armed:
            quiet = quiet + 1 if ema < 100 else 0
            if quiet >= 500:
                armed, bins = True, bins[-500:]
            continue
        if not swinging:
            if ema > 600:
                swinging, pk_v, pk_t = True, ema, t[i]
        else:
            if ema > pk_v:
                pk_v, pk_t = ema, t[i]
            if t[i] - pk_t >= 250:
                prof = bins[-500:]
                res = _tempo_bins([v for _, v in prof])
                sw = {"n": len(swings) + 1, "peak_dps": round(pk_v), "peak_ms": pk_t}
                if isinstance(res, str):
                    sw["error"] = res
                else:
                    st_, tp, pk = (prof[j][0] for j in res)
                    sw.update(takeaway_ms=st_, top_ms=tp, impact_ms=pk, back=tp - st_, down=pk - tp,
                              ratio=(tp - st_) / (pk - tp) if pk > tp else None)
                lo = sw.get("takeaway_ms", pk_t - 2000) - 300
                hi = pk_t + 300
                idx = [j for j in range(len(t)) if lo <= t[j] <= hi]
                sw["max_axis_dps"] = round(max(max(abs(x) for x in g[j]) for j in idx)) if idx else None
                sw["accel_clip_samples"] = sum(1 for j in idx if any(abs(rows[j][k]) >= RAW_CLIP for k in (2, 3, 4)))
                sw["lost_samples"] = sum(max(0, t[j + 1] - t[j] - 1) for j in idx[:-1])
                swings.append(sw)
                swinging, armed, quiet = False, False, 0
    if swinging:   # file ended during a swing (USB drop at impact)
        swings.append({"n": len(swings) + 1, "peak_dps": round(pk_v), "peak_ms": pk_t,
                       "error": f"capture ends {t[-1] - pk_t} ms after the peak (cut off)"})
    btn = [t[i] for i in range(1, len(rows)) if rows[i][1] and not rows[i - 1][1]]
    res = dict(rows=len(rows), duration_ms=t[-1], lost=lost, gaps=gaps, bias_dps=[round(b / RAW_LSB_G, 2) for b in bias],
               bias_wobble_dps=round(wobble, 1), bias_at_ms=bias_at, btn_presses=btn, swings=swings,
               peak_dps=round(max(gm)), max_axis_dps=round(max(max(abs(x) for x in v) for v in g)),
               accel_clip_samples=sum(1 for r in rows if any(abs(r[k]) >= RAW_CLIP for k in (2, 3, 4))),
               _t=t, _g=g, _gm=gm, _am=am, _ema=emas, _btn=[r[1] for r in rows])
    if len(_RAWC) > 6:
        _RAWC.clear()
    _RAWC[key] = res
    return res


def _raw_public(a):
    return {k: v for k, v in a.items() if not k.startswith("_")}


def _raw_video(name, a):
    """Video picks for this capture (data/video/raw_video.csv), compared with the sketch's events."""
    out = []
    picks = list(raw_video_picks().get(name.lower(), []))
    have = {int(num(v.get("swing")) or 1) for v in picks}
    for r in auto_rows():
        if (r.get("raw") or "").lower() == name.lower() and int(num(r.get("swing")) or 1) not in have and media_path(r.get("video") or ""):
            picks.append(dict(r, method=r.get("method"), picked_by="Swing Lab (automatic)", auto="1"))
    for v in picks:
        n = int(num(v.get("swing")) or 1)
        sw = next((x for x in a["swings"] if x["n"] == n), None)
        tk, tp, im = (num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms"))
        rec = {"swing": n, "video": v.get("video"), "fps": num(v.get("fps")) or 240, "takeaway_ms": tk, "top_ms": tp,
               "impact_ms": im, "method": v.get("method"), "notes": v.get("notes"), "picked_by": v.get("picked_by"),
               "auto": bool(v.get("auto"))}
        if None not in (tk, tp, im) and sw and "ratio" in sw and sw["ratio"]:
            vb, vd = tp - tk, im - tp
            rec.update(video_back=vb, video_down=vd, video_ratio=vb / vd,
                       err_back=sw["back"] - vb, err_down=sw["down"] - vd,
                       err_ratio_pct=(sw["ratio"] / (vb / vd) - 1) * 100,
                       # video events on the sensor clock, lined up at impact = peak
                       video_on_sensor={"takeaway": sw["impact_ms"] - (im - tk), "top": sw["impact_ms"] - (im - tp),
                                        "impact": sw["impact_ms"]},
                       offset_ms=sw["impact_ms"] - im)
        out.append(rec)
    return out


def api_raw_captures(q):
    files = sorted(RAW.glob("*.csv"), key=lambda p: p.stat().st_mtime, reverse=True) if RAW.is_dir() else []
    picks = raw_video_picks()
    out = []
    for p in files:
        rec = {"name": p.stem, "file": f"data/raw/{p.name}", "kb": round(p.stat().st_size / 1024),
               "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime)),
               "video": p.stem.lower() in picks}
        if RECORDER.raw and RECORDER.raw.path == p:
            rec["recording"] = True
        else:
            try:
                a = analyse_raw(p)
                if a:
                    rec.update({k: a[k] for k in ("rows", "duration_ms", "lost", "peak_dps", "max_axis_dps", "accel_clip_samples")})
                    rec["swings"] = [{k: x.get(k) for k in ("n", "ratio", "error", "peak_dps")} for x in a["swings"]]
                    rec["btn"] = len(a["btn_presses"])
            except Exception as e:
                traceback.print_exc()
                rec["error"] = str(e)
        out.append(rec)
    return {"captures": out, "goals": GOAL}


def api_raw_capture(q, name):
    p = raw_file(name)
    if not p:
        return None
    if RECORDER.raw and RECORDER.raw.path == p:
        return {"error": "This capture is still recording."}
    a = analyse_raw(p)
    if not a:
        return {"name": p.stem, "error": "No data rows in this file."}
    t, g, gm, am, ema = a["_t"], a["_g"], a["_gm"], a["_am"], a["_ema"]
    # whole-file overview, 20 ms bins (max rate, max accel)
    ov, i = [], 0
    while i < len(t):
        j = i
        while j < len(t) and t[j] < t[i] + 20:
            j += 1
        ov.append([t[i], round(max(gm[i:j]), 1), round(max(am[i:j]), 2)])
        i = j
    swings = []
    for sw in a["swings"]:
        lo = (sw.get("takeaway_ms") if "takeaway_ms" in sw else sw["peak_ms"] - 1800) - 700
        hi = sw["peak_ms"] + 700
        pts = [[t[j], round(g[j][0], 1), round(g[j][1], 1), round(g[j][2], 1), round(gm[j], 1), round(am[j], 2), round(ema[j], 1)]
               for j in range(len(t)) if lo <= t[j] <= hi]
        swings.append(dict(sw, window=pts))
    return dict(_raw_public(a), name=p.stem, file=f"data/raw/{p.name}", overview=ov, swings=swings,
                videos=_raw_video(p.stem, a), goals=GOAL)


# ---------------------------------------------------------------- recorder
RAW_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,80}")
RAW_HEADER = "n,btn,ax,ay,az,temp,gx,gy,gz\n"   # same columns as logger/stream_logger.py


class RawCapture:
    """One raw 1 kHz capture ('r' mode of swing_lab) written to data/raw/<name>.csv."""

    def __init__(self, path, standalone):
        self.path, self.standalone = path, standalone
        self.f = open(path, "w")
        self.f.write(RAW_HEADER)
        self.rows = self.wraps = self.gaps = 0
        self.last = self.prev_n = None
        self.btn = 0
        self.t0 = time.time()
        self.buf = bytearray()
        self.stopping = False
        self.recent = deque(maxlen=400)          # (n, gyro magnitude dps), every 5th sample = last 2 s

    def write(self, pkts):
        for pk in pkts:
            c = pk[0]
            if self.last is not None and c < self.last - 30000:
                self.wraps += 1
            self.last = c
            n = c + 65536 * self.wraps
            if self.prev_n is not None and n > self.prev_n + 1:
                self.gaps += n - self.prev_n - 1       # a gap in the counter = a failed sensor read
            self.prev_n = n
            self.f.write(",".join(str(v) for v in ((n,) + pk[1:])) + "\n")
            self.rows += 1
            self.btn = pk[1]
            if n % 5 == 0:
                gx, gy, gz = pk[6], pk[7], pk[8]
                self.recent.append((n, round(math.sqrt(gx * gx + gy * gy + gz * gz) / 16.4)))

    def info(self):
        secs = time.time() - self.t0
        return {"active": True, "name": self.path.stem, "file": f"data/raw/{self.path.name}", "rows": self.rows,
                "seconds": round(secs, 1), "rate_hz": round(self.rows / secs) if secs > 0.5 else None,
                "gaps": self.gaps, "btn": self.btn, "stopping": self.stopping, "standalone": self.standalone,
                "trace": list(self.recent)}


# The board's arming lines (swing_lab.ino; swing_lab_v2 prints the same at G1). A live clip starts
# at the button press ('# Hold still...', so the still address is in it) and is thrown away when
# the arming ends without a swing.
ARMING_LINES = (("# Hold still", "arming"), ("# ARMED", "armed"), ("# Cancelled", "arm_abort"),
                ("# Timed out", "arm_abort"), ("# Not still enough", "arm_abort"), ("# Calibration failed", "arm_abort"))


def arming_kind(line):
    for prefix, kind in ARMING_LINES:
        if line.startswith(prefix):
            return kind
    return None


# Board commands the Record page may send (logger/session_logger.py passes the same letters).
V1_COMMANDS = {"n": "static test", "h": "help", "x": "cancel arming"}
V2_COMMANDS = {"n": "still test 20 s", "N": "still test 5 min", "a": "arm / cancel, like the button",
               "S": "dry run: a synthetic swing through the board", "x": "sensor self-test", "b": "battery",
               "l": "list stored swings", "h": "help"}


# Recording over Bluetooth (v2 board, web/blerec.py): the Record page's port "ble". Tests set
# SWINGLAB_BLE_SIM to a board_sim binary (web/test/blesim.py) instead of the radio.
BLE_PORT = "ble"
BLE_CONNECT = [None]
if __import__("os").environ.get("SWINGLAB_BLE_SIM"):
    sys.path.insert(0, str(HERE / "test"))
    import blesim  # noqa: E402
    BLE_CONNECT[0] = blesim.connect_from_env()


def board_settings(club):
    """The board's club settings for a club (Settings > Clubs): its name and the hands-to-face length
    (club length minus how far down the grip the hands are) that speed (a) uses as the radius."""
    c = club_spec(club)
    arm = num(importer.load_settings().get("arm_timeout_s"))
    return {"club": str(club or c["name"] or "club")[:15],
            "grip_to_face_m": round(min(1.3, max(0.3, c["length_m"])), 4),
            "arm_timeout_s": int(arm) if arm else 60}       # sketch 0.5.6+: how long it stays armed


class Recorder:
    """Runs one session_logger.Session against the serial port (or over Bluetooth), from the website."""

    def __init__(self):
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.events = []         # {"i", "t", "kind", "text", ...}
        self.sess = None
        self.ser = None
        self.thread = None
        self.stop_flag = False
        self.base = 0            # index of events[0] (events are trimmed)
        self.first_event = 0     # index of the current session's "start" event (the page replays from here)
        self.raw = None          # RawCapture while the board streams raw 1 kHz data
        self.raw_ser = None      # port opened just for a raw capture (no session running)
        self.detect = None       # BoardDetector: v1 / v2 from the lines the board sends
        self.anchors = {}        # (session, swing) -> wall-clock ms of SWING_BEGIN and the estimated impact
        self._swing_begin_ms = None

    # session_logger prints its messages; route them into the event list instead
    def _print(self, *args, **kw):
        text = " ".join(str(a) for a in args)
        for line in text.split("\n"):
            self.emit("logger", line)

    def emit(self, kind, text="", **extra):
        with self.cond:
            ev = {"i": self.base + len(self.events), "t": time.time(), "kind": kind, "text": text}
            ev.update(extra)
            self.events.append(ev)
            if len(self.events) > 5000:
                drop = len(self.events) - 4000
                self.events = self.events[drop:]
                self.base += drop
            self.cond.notify_all()

    def status(self):
        with self.lock:
            s = self.sess
            return {"active": bool(s), "session": s.name if s else None, "club": s.club if s else None,
                    "notes": s.notes if s else None, "port": s.port if s else None,
                    "swings": len(s.swings) if s else 0, "statics": len(s.statics) if s else 0,
                    "who_am_i": s.who_am_i if s else None, "next_event": self.base + len(self.events),
                    "board": self.detect.board if (s and self.detect) else None,
                    "board_how": self.detect.how if (s and self.detect) else None,
                    "link": getattr(self.ser, "kind", None) if s else None,
                    "first_event": self.first_event if s else self.base + len(self.events),
                    "raw": self.raw.info() if self.raw else {"active": False}}

    def wait_events(self, since, timeout=15):
        with self.cond:
            end = time.time() + timeout
            while self.base + len(self.events) <= since and time.time() < end:
                self.cond.wait(max(0.0, end - time.time()))
            start = max(0, since - self.base)
            return self.events[start:]

    def start(self, port, club, notes, vault=True, test_log=True):
        with self.lock:
            if self.sess:
                return {"ok": False, "error": f"Already recording {self.sess.name}."}
            if self.raw:
                return {"ok": False, "error": "A raw capture is running. Stop it first."}
        session_logger.print = self._print
        if port == BLE_PORT:
            return self._start_ble(club, notes, vault, test_log)
        mark = self.base + len(self.events)
        try:
            link = SerialLink(port)                 # = session_logger.open_port (prints its own error message)
            ser = link if link.open() else None
        except Exception as e:                      # e.g. OSError from a device that isn't a serial port
            return {"ok": False, "error": f"Can't open {port}: {e}"}
        if ser is None:
            msg = " ".join(e["text"] for e in self.events[max(0, mark - self.base):]
                           if e["kind"] == "logger" and e["text"]) or "Could not open the port." 
            return {"ok": False, "error": msg}
        v = VAULT if (vault and VAULT.is_dir()) else None
        with self.lock:
            try:
                self.sess = session_logger.Session(club or "club", notes or "", "live", port, v, test_log)
            except Exception as e:
                ser.close()
                return {"ok": False, "error": f"Could not start the session: {e}"}
            self.ser, self.stop_flag = ser, False
            self.detect = BoardDetector()
            self._seen_swings = 0
            self._seen_statics = 0
            self._asked_help = False
        with self.lock:
            self.first_event = self.base + len(self.events)
            self.emit("start", f"Session {self.sess.name} - logging. Press the club button to arm.",
                      session=self.sess.name)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return {"ok": True, "session": self.sess.name}

    def _start_ble(self, club, notes, vault, test_log):
        """A session over Bluetooth (v2 board): blerec.BleLink fetches each swing the board stores and
        feeds it to the same Session, so the files are the same as over USB."""
        try:
            import bleak  # noqa: F401
        except ImportError:
            return {"ok": False, "error": "Bluetooth needs bleak for this Python: pip3 install bleak, then restart Swing Lab."}
        v = VAULT if (vault and VAULT.is_dir()) else None
        with self.lock:
            try:
                self.sess = session_logger.Session(club or "club", notes or "", "ble", blerec.bl.DEVICE_NAME, v, test_log)
            except Exception as e:
                return {"ok": False, "error": f"Could not start the session: {e}"}
            self.detect = BoardDetector()
            self.detect.board, self.detect.how = "v2", "Bluetooth link (only swing_lab_v2 boards have one)"
            self._seen_swings = self._seen_statics = 0
            self.stop_flag = False
            self.ser = blerec.BleLink(self.sess, self.emit, self.lock, board_settings(club), connect=BLE_CONNECT[0],
                                      anchors=self.anchors)
            self.first_event = self.base + len(self.events)
            self.emit("start", f"Session {self.sess.name} - logging over Bluetooth. Press the club button to arm.",
                      session=self.sess.name, link="ble")
        self.ser.start()
        return {"ok": True, "session": self.sess.name, "link": "ble"}

    def _run(self):
        buf = b""
        err = None
        try:
            while not self.stop_flag:
                chunk = self.ser.read(512)
                if not chunk:
                    if self.detect and self.detect.tick():
                        self.emit("board_id", self.detect.how, board=self.detect.board)
                        # a quiet board is probably a v2 (the XIAO doesn't reset when the port opens):
                        # ask once for its help line, which names the firmware and identifies it
                        if self.detect.board == "v2?" and not self._asked_help:
                            self._asked_help = True
                            try:
                                self.ser.write(b"h\n")
                            except Exception:
                                pass
                    continue
                if self.raw:                       # board is streaming binary packets
                    chunk = self._raw_feed(chunk)  # returns any text after '# STREAM END'
                    if not chunk:
                        continue
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("ascii", "replace").rstrip("\r")
                    if self.detect and self.detect.feed(line):
                        self.emit("board_id", self.detect.how, board=self.detect.board)
                    with self.lock:
                        in_block = self.sess.block is not None
                        self.sess.feed(line)
                        new_sw = len(self.sess.swings) > self._seen_swings
                        new_st = len(self.sess.statics) > self._seen_statics
                        self._seen_swings, self._seen_statics = len(self.sess.swings), len(self.sess.statics)
                    # the logger already echoes '#' status lines; skip the report's data rows
                    kind = None if in_block else arming_kind(line)
                    if kind:                       # text left empty: the logger already echoes the line
                        self.emit(kind, "", line=line, wall_ms=time.time() * 1000)
                    if line == "SWING_BEGIN":
                        self._swing_begin_ms = time.time() * 1000
                        self.emit("swing_begin", "", wall_ms=self._swing_begin_ms)
                    if line in ("SWING_BEGIN", "STATIC_BEGIN"):
                        self.emit("board", "receiving " + ("swing report" if line[0] == "S" and line[1] == "W" else "static test") + "...")
                    elif line and not in_block and not line.startswith("#") and not line.endswith("_END"):
                        self.emit("board", line)
                    if new_sw:
                        anchor = self._anchor(self.sess, self._seen_swings)
                        self.emit("swing", "", session=self.sess.name, swing=self._seen_swings, **anchor)
                    if new_st:
                        self.emit("static", "", session=self.sess.name, test=self._seen_statics)
        except Exception as e:  # port unplugged etc. - keep what was saved
            err = str(e)
            self.emit("error", f"Serial port stopped: {e}. The session was closed and everything so far is saved.")
        finally:
            if err:
                self._finish()

    def _anchor(self, sess, n):
        """Wall-clock time of the swing's impact, roughly: the report starts when the board stops
        recording, which is (profile end - peak) after the peak (250 ms on v1, 300 on v2), plus the
        moment it takes to analyse. Good to ~0.1-0.3 s; vsync.js does the exact sync from the video."""
        begin = self._swing_begin_ms
        out = {"swing_begin_wall_ms": begin}
        try:
            rec = sess.swings[n - 1]
            prof = read_profile(sess.dir / rec["profile_file"], MAX_RATE_DPS_V2)
            peak = num(rec.get("tempo_peak_ms"))
            if begin and prof and peak is not None:
                out["impact_wall_ms"] = begin - (prof[-1][0] + BIN_MS_PROFILE - peak)
                out["sensor_peak_ms"] = peak
        except (IndexError, KeyError, OSError):
            pass
        if begin and "impact_wall_ms" not in out:
            out["impact_wall_ms"] = begin - 300
        self.anchors[(sess.name, n)] = out
        return out

    def command(self, cmd):
        """A board command from the Record page (the logger's own :note / :club first)."""
        cmd = (cmd or "").strip()
        with self.lock:
            if not self.sess:
                return {"ok": False, "error": "Not recording."}
            self.emit("cmd", cmd)
            ble = getattr(self.ser, "kind", None) == "ble"
            if self.sess.command(cmd):
                if ble and cmd.startswith(":club "):
                    self.ser.set_club(board_settings(cmd[6:].strip()))
                return {"ok": True}
            if ble:
                link = self.ser
        if ble:                                            # outside the lock: the link saves swings under it
            if cmd != "a":
                return {"ok": False, "error": "Over Bluetooth: a (arm / cancel, like the button), :note and :club."}
            r = link.command("a")
            if r.get("ok"):
                self.emit("board", "armed over Bluetooth" if r.get("did") == "arm" else "arming cancelled over Bluetooth")
            return r
        with self.lock:
            v1 = bool(self.detect and self.detect.board == "v1")
            allowed = V1_COMMANDS if v1 else V2_COMMANDS
            if cmd not in allowed:
                return {"ok": False, "error": "This board takes: " + ", ".join(f"{k} ({v})" for k, v in allowed.items()) + ", :note and :club."}
            try:
                self.ser.write(cmd.encode() + b"\n")
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": True}

    def stop(self):
        if not self.sess:
            return {"ok": False, "error": "Not recording."}
        if self.raw:
            self.raw_stop()
        self.stop_flag = True
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=2)
        name = self._finish()
        return {"ok": True, "session": name}

    def _finish(self):
        with self.lock:
            sess, ser = self.sess, self.ser
            self.sess, self.ser = None, None
        if not sess:
            return None
        try:
            if ser:
                ser.close()
        except Exception:
            pass
        sess.close()              # writes session.json end, project notes Session log, Swing tests, test-log row
        self.emit("stop", f"Session {sess.name} finished.", session=sess.name)
        return sess.name

    # ---------------- raw capture ----------------
    def _raw_feed(self, data):
        """Bytes from the port while streaming. Writes complete packets; returns text that follows the end marker."""
        with self.lock:
            r = self.raw
            if not r:
                return data
            r.buf += data
            rest, end = b"", (r.buf.find(b"# STREAM END") if r.stopping else -1)
            if end >= 0:
                nl = r.buf.find(b"\n", end)
                rest = bytes(r.buf[nl + 1:]) if nl >= 0 else b""
                del r.buf[end:]
            r.write(extract_packets(r.buf))
        if end >= 0:
            self._raw_close()
        return rest

    def raw_start(self, name, port=None):
        name = (name or "").strip()
        if not RAW_NAME.fullmatch(name):
            return {"ok": False, "error": "Use a file name of letters, numbers, spaces, - _ or . (no slashes)."}
        path = session_logger.RAW_DIR / (name[:-4] if name.lower().endswith(".csv") else name)
        path = path.with_name(path.name + ".csv")
        with self.lock:
            if self.raw:
                return {"ok": False, "error": "A raw capture is already running."}
            if path.exists():
                return {"ok": False, "error": f"data/raw/{path.name} already exists. Pick another name."}
            if self.sess and self.sess.block:
                return {"ok": False, "error": "The board is sending a report. Wait a moment, then try again."}
        if self.sess and getattr(self.ser, "kind", None) == "ble":
            return {"ok": False, "error": "Raw capture needs the USB cable (v1's r mode); this session runs over Bluetooth."}
        if self.sess:                                   # use the session's open port
            with self.lock:
                self.raw = RawCapture(path, standalone=False)
                self.sess.log_line(f">> r (raw capture to data/raw/{path.name})")
                self.ser.write(b"r")
        else:
            try:
                session_logger.print = self._print
                ser = SerialLink(port, timeout=0.05)     # waits 2 s: the Uno resets when the port opens
                opened = ser.open()
            except Exception as e:
                opened, err = False, e
            else:
                err = None
            if not opened:
                return {"ok": False, "error": f"Can't open {port}" + (f": {err}" if err else "") +
                        ". Is the Serial Monitor or another program using it?"}
            if "raw_stream" not in ser.caps:
                ser.close()
                return {"ok": False, "error": "This board link has no raw stream."}
            ser.reset_input()
            with self.lock:
                self.raw, self.raw_ser = RawCapture(path, standalone=True), ser
            ser.write(b"r")
            threading.Thread(target=self._run_raw_only, args=(ser,), daemon=True).start()
        self.emit("raw_start", f"Raw capture to data/raw/{path.name} (1 kHz, every axis). "
                  "Press the club button at address to mark it in the btn column.", file=path.name)
        threading.Thread(target=self._raw_watchdog, args=(self.raw,), daemon=True).start()
        return {"ok": True, "file": f"data/raw/{path.name}"}

    def _raw_watchdog(self, r):
        time.sleep(2.5)
        if self.raw is r and r.rows == 0 and not r.stopping:
            self.emit("error", "No raw data yet. If the club's LED is solid (armed), cancel the arming "
                               "(or swing once), then stop and start the raw capture again.")

    def _run_raw_only(self, ser):
        try:
            while self.raw and self.raw_ser is ser:
                chunk = ser.read(4096)
                if chunk:
                    self._raw_feed(chunk)
        except Exception as e:
            self.emit("error", f"Serial port stopped during the raw capture: {e}. Samples so far are saved.")
            self._raw_close()

    def raw_stop(self):
        r = self.raw
        if not r:
            return {"ok": False, "error": "No raw capture is running."}
        r.stopping = True
        try:
            (self.ser if not r.standalone else self.raw_ser).write(b"x")
        except Exception:
            pass
        end = time.time() + 3
        while self.raw is r and time.time() < end:     # the reader closes it at '# STREAM END'
            time.sleep(0.05)
        if self.raw is r:
            self._raw_close()
        return {"ok": True, "file": f"data/raw/{r.path.name}", "rows": r.rows}

    def _raw_close(self):
        with self.lock:
            r, ser = self.raw, self.raw_ser
            if not r:
                return
            self.raw, self.raw_ser = None, None
            r.f.close()
            if self.sess and not r.standalone:
                self.sess.log_line(f">> x (raw capture ended: {r.rows} samples)")
        if ser:
            try:
                ser.close()
            except Exception:
                pass
        secs = time.time() - r.t0
        msg = (f"Saved {r.rows} samples to data/raw/{r.path.name} ({secs:.1f} s"
               + (f", {r.gaps} missed samples" if r.gaps else "") + ").")
        self.emit("raw_stop", msg, file=r.path.name, rows=r.rows, gaps=r.gaps)
        if VAULT.is_dir():                              # same as the Raw stream capture launcher
            try:
                import vault_tables
                vault_tables.rebuild(ROOT, VAULT)
                self.emit("logger", "Updated the project notes' Swing tests table (raw captures list).")
            except Exception as e:
                self.emit("error", f"Could not update Swing tests ({e}). Run: python3 tools/vault_tables.py")


RECORDER = Recorder()


def code_version():
    """Fingerprint of the site's own files, to spot a server started before the files changed."""
    files = [Path(__file__)] + sorted(p for p in STATIC.rglob("*") if "__pycache__" not in p.parts and p.name != ".DS_Store")
    return "-".join(f"{int(p.stat().st_mtime)}" for p in files if p.is_file())


RUNNING_VERSION = code_version()


def api_version(q):
    return {"running": RUNNING_VERSION, "on_disk": code_version(), "recording": bool(RECORDER.sess or RECORDER.raw)}


def api_raw_files(q):
    raw = session_logger.RAW_DIR
    files = sorted((p for p in raw.glob("*.csv")), key=lambda p: p.stat().st_mtime, reverse=True) if raw.is_dir() else []
    return {"files": [{"name": p.name, "kb": round(p.stat().st_size / 1024), "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime))} for p in files[:20]]}


def api_ports(q):
    ports = sorted(str(p) for p in Path("/dev").glob("cu.usbmodem*"))
    try:
        from serial.tools import list_ports
        extra = [p.device for p in list_ports.comports() if "usb" in p.device.lower()]
        ports = sorted(set(ports) | set(extra))
    except Exception:
        pass
    default = "/dev/cu.usbmodem24101"
    pick = default if default in ports else (ports[0] if ports else "")
    try:
        import serial  # noqa: F401
        has_serial = True
    except ImportError:
        has_serial = False
    try:
        import bleak  # noqa: F401
        has_bleak = True
    except ImportError:
        has_bleak = False
    return {"ports": ports, "default": pick, "pyserial": has_serial, "vault": VAULT.is_dir(),
            "ble": {"port": BLE_PORT, "available": has_bleak or bool(BLE_CONNECT[0]), "name": blerec.bl.DEVICE_NAME}}


# ---------------------------------------------------------------- live clips, phone cameras, 240 fps import
# Live clips (Record page camera or a paired phone) are saved like dropped videos
# (data/video/<session>/swing_NN.<mp4|webm>, never over a file) with a frame log next to them
# (swing_NN.frames.csv: one row per camera frame with its wall-clock time, and '# key=value' lines on
# top: the clock offset to this Mac, the swing's impact time on this Mac's clock, the measured fps).
# The page then runs vsync.js with the clocks' rough placement (live_prior) and saves the picks with
# method "live". 240 fps clips from the video inbox are copied in and analysed with fps 240.
FRAMES_MAX = 20 << 20
FRAME_COLS = "presented,media_time_s,capture_time_ms,expected_display_ms,wall_ms"


def frames_path(video_rel):
    p = media_path(video_rel or "")
    if not p or p.suffix.lower() not in VIDEO_EXT:
        return None
    return p.with_name(p.stem + ".frames.csv")


def save_frames(video_rel, data, extra=None):
    """Writes the frame log of a live clip (new file only), with extra '# key=value' lines on top."""
    fp = frames_path(video_rel)
    if not fp:
        return {"error": "video not found under data/video/"}
    if fp.exists():
        return {"error": f"{fp.name} already exists"}
    lines = data.decode("utf-8", "replace").splitlines()
    if FRAME_COLS not in lines:
        return {"error": "not a frame log"}
    head = [f"# {k}={str(v).replace(chr(10), ' ').replace(' ', '_')}" for k, v in (extra or {}).items() if v not in (None, "")]
    fp.write_text("\n".join(head + lines) + "\n", encoding="utf-8")
    return {"ok": True, "frames_log": "data/video/" + fp.relative_to(VIDEO.resolve()).as_posix()}   # media_path resolves


def read_frames_log(video_rel):
    fp = frames_path(video_rel)
    if not fp or not fp.exists():
        return None
    meta, rows, cols = {}, [], None
    for line in fp.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#"):
            k, _, v = line[1:].strip().partition("=")
            meta[k.strip()] = v.strip()
        elif line == FRAME_COLS:
            cols = line.split(",")
        elif cols and line[:1].isdigit():
            rows.append(dict(zip(cols, line.split(","))))
    return {"meta": meta, "wall_ms": [num(r.get("wall_ms")) for r in rows if num(r.get("wall_ms")) is not None]}


def live_prior(video_rel, session=None, swing=None):
    """Where the clocks put the impact in a live clip, as vsync's shape lag L (video ms = sensor ms + L).
    Video ms 0 = the first recorded frame ~ the first logged frame at or after the recorder started."""
    fl = read_frames_log(video_rel)
    if not fl:
        return {"error": "no frame log for this clip"}
    m, walls = fl["meta"], fl["wall_ms"]
    off = num(m.get("offset_ms")) or 0.0                    # Mac clock - camera device clock
    start = num(m.get("start_wall_ms"))
    first = next((w for w in walls if start is None or w >= start), walls[0] if walls else None)
    imp, peak = num(m.get("impact_wall_ms")), num(m.get("sensor_peak_ms"))
    if peak is None and session and swing:
        ev = _sensor_events(session, swing)
        peak = ev[2] if ev else None
    if first is None or imp is None or peak is None:
        return {"error": "the clip's frame log has no clock anchor"}
    d = sorted(b - a for a, b in zip(walls, walls[1:]) if b > a)
    fps = 1000 / d[len(d) // 2] if d else num(m.get("fps_measured"))
    return {"L": round(imp - (first + off) - peak, 1), "win": 400, "fps": fps, "offset_ms": off, "frames": len(walls)}


def api_live_prior(q):
    return live_prior((q.get("video") or [""])[0], (q.get("session") or [""])[0] or None, (q.get("swing") or [""])[0] or None)


def anchor_meta(session, swing):
    a = RECORDER.anchors.get((session, int(num(swing) or 0)), {})
    return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in a.items()}


# ---- phone cameras: HTTPS on the LAN, only the phone page and /api/phone/* (see phonelink.py, certs.py)
PHONE_HTTP_PORT, PHONE_HTTPS_PORT = (int(x) for x in (__import__("os").environ.get("SWINGLAB_PHONE_PORTS") or "8766,8767").split(","))
PHONE_KINDS = {"start", "stop", "error", "arming", "armed", "arm_abort", "swing_begin", "swing"}
PHONE_STATIC = {"/phone": "phone.html", "/": "phone.html", "/phone.js": "phone.js", "/camera.js": "camera.js", "/logo.svg": "logo.svg"}
PHONE_COOKIE = "sl_phone"
# the phone link's own endpoints (camera page); every other path is the full app (paired + Phone access only)
PHONE_OWN = {"/api/phone/ping", "/api/phone/events", "/api/phone/hello", "/api/phone/upload", "/api/phone/frames",
             "/api/phone/pair", "/api/phone/cookie", "/api/phone/access"}
_ACCESS = [0.0, False]


def phone_access():
    """Settings: may paired phones use the full Swing Lab over the phone link? (re-read at most every 2 s)"""
    if time.time() - _ACCESS[0] > 2:
        _ACCESS[:] = [time.time(), bool(importer.load_settings().get("phone_access"))]
    return _ACCESS[1]


class QuietServer(ThreadingHTTPServer):
    """LAN listener: a phone that doesn't trust the certificate yet aborts the TLS handshake; that's not an error."""
    def handle_error(self, request, client_address):
        pass


class PhoneHub:
    def __init__(self):
        self.pairing = None
        self.servers = []
        self.info = None
        self.error = None
        self.uploads = {}         # video path -> upload details, until its frame log arrives

    def status(self):
        on = bool(self.servers)
        out = {"on": on, "error": self.error, "phones": self.pairing.listing() if self.pairing else [],
               "code": self.pairing.code_info() if (on and self.pairing) else None}
        if on and self.info:
            names = [self.info["local_name"]] + self.info["ips"]
            out.update(local_name=self.info["local_name"], ips=self.info["ips"],
                       urls=[f"https://{n}:{PHONE_HTTPS_PORT}/phone" for n in names],
                       ca_url=f"http://{self.info['local_name']}:{PHONE_HTTP_PORT}/ca.crt",
                       ca_urls=[f"http://{n}:{PHONE_HTTP_PORT}/ca.crt" for n in names])
        return out

    def start(self):
        if self.servers:
            return dict(self.status(), ok=True)
        import certs
        try:
            if self.pairing is None:
                self.pairing = phonelink.Pairing()
            self.info = certs.ensure()
            https = QuietServer(("0.0.0.0", PHONE_HTTPS_PORT), PhoneHandler)
            # handshake in the request thread, so a slow phone can't hold up the listener
            https.socket = certs.ssl_context(self.info).wrap_socket(https.socket, server_side=True,
                                                                     do_handshake_on_connect=False)
            plain = QuietServer(("0.0.0.0", PHONE_HTTP_PORT), CAHandler)
        except Exception as e:
            self.error = f"Could not start the phone camera link: {e}"
            self.stop()
            return dict(self.status(), ok=False)
        for srv in (https, plain):
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers = [https, plain]
        self.error = None
        self.pairing.new_code()
        return dict(self.status(), ok=True)

    def stop(self):
        for srv in self.servers:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        self.servers = []
        return dict(self.status(), ok=True)


PHONES = PhoneHub()


def phone_events(q):
    since = (q.get("since") or [""])[0]
    st = RECORDER.status()
    status = {"active": st["active"], "session": st["session"], "board": st.get("board"),
              "mac": PHONES.info["local_name"] if PHONES.info else None}
    if not since:                              # a phone that just connected starts from now
        return {"events": [], "next": st["next_event"], "status": status}
    since = int(num(since) or 0)
    evs = RECORDER.wait_events(since, timeout=10)
    nxt = evs[-1]["i"] + 1 if evs else since
    return {"events": [e for e in evs if e["kind"] in PHONE_KINDS], "next": nxt, "status": status}


# ---- 240 fps import from the video inbox
def _inbox_file(name):
    inbox = importer.inbox_path()
    name = Path(unquote(name or "")).name
    try:
        names = {p.name for p in importer.list_clips(inbox)}
    except OSError:
        return None
    return inbox / name if name in names else None


def api_import_scan(q):
    s = importer.load_settings()
    swings = importer.swing_times([RAW, ROOT / "data" / "processed" / "recovered"], read_csv)
    res = importer.scan(importer.inbox_path(s), swings, VIDEO, frame_times_cached)
    res["setting"] = s["video_inbox"]
    return res


def import_settings(body):
    p = Path(str(body.get("video_inbox") or "")).expanduser()
    if not p.is_absolute() or not p.is_dir():
        return {"ok": False, "error": f"{p} is not a folder on this Mac"}
    return {"ok": True, "settings": importer.save_settings(video_inbox=str(body.get("video_inbox")))}


# ---- goals and UI settings (per Mac, same settings.json as the video inbox)
# Player targets, not accuracy goals. Defaults from project notes Notebook/Measurable performance goals.md
# where it has one; the tempo target itself is not confirmed there, so it is editable and flagged.
GOAL_DEFAULTS = {
    "tempo_ratio": 3.0,          # backswing : downswing target
    "tempo_tol_pct": 8.0,        # every swing within ± this % of the target
    "tempo_confirmed": False,    # the user hasn't confirmed the tempo target yet
    "face_tol_deg": 2.0,         # face at impact within ± this many degrees of square
    "speed_target_mph": None,    # club speed target (none until the user sets one)
}
GOAL_LIMITS = {"tempo_ratio": (1.0, 6.0), "tempo_tol_pct": (1.0, 30.0), "face_tol_deg": (0.5, 15.0),
               "speed_target_mph": (10.0, 150.0)}


def api_settings(q=None):
    s = importer.load_settings()
    goals = dict(GOAL_DEFAULTS)
    goals.update({k: v for k, v in (s.get("goals") or {}).items() if k in GOAL_DEFAULTS})
    return {"goals": goals, "goal_defaults": GOAL_DEFAULTS, "ui": s.get("ui") or {},
            "phone_access": bool(s.get("phone_access")), "video_inbox": s.get("video_inbox"),
            "club_specs": s.get("club_specs") or {},
            "club_typical": [{"name": n, "key": club_key(n), "length_in": v[0], "loft_deg": v[1], "lie_deg": v[2]}
                             for n, v in CLUB_TYPICAL.items()],
            "club_limits": CLUB_LIMITS, "hands_in": num(s.get("hands_in")), "hands_default": HANDS_IN_DEFAULT,
            "head_model": s.get("head_model") or "", "arm_timeout_s": num(s.get("arm_timeout_s"))}


def _clean_club_specs(cur, upd):
    """{club name or key: {length_in, loft_deg, lie_deg} | null}: null (or all empty) removes a club's own values."""
    out = dict(cur)
    if not isinstance(upd, dict) or len(upd) > 60:
        return None, "club_specs must be a small object"
    for name, spec in upd.items():
        k = club_key(name)
        if not k:
            return None, "a club needs a name"
        if spec is None:
            out.pop(k, None)
            continue
        if not isinstance(spec, dict):
            return None, f"{name}: expected length_in, loft_deg and lie_deg"
        row = {"name": str(spec.get("name") or name)[:40]}
        for f, (lo, hi) in CLUB_LIMITS.items():
            v = spec.get(f)
            if v in (None, ""):
                continue
            x = num(v)
            if x is None or not lo <= x <= hi:
                return None, f"{name}: {f.split('_')[0]} must be between {lo:g} and {hi:g}"
            row[f] = round(x, 2)
        if len(row) == 1:
            out.pop(k, None)
        else:
            out[k] = row
    return out, None


def save_ui_settings(body):
    """Partial update: {goals: {...}, ui: {...}, phone_access: bool}. Other keys (video_inbox) untouched."""
    s = importer.load_settings()
    kw = {}
    if "goals" in body:
        g = dict(s.get("goals") or {})
        for k, v in (body.get("goals") or {}).items():
            if k not in GOAL_DEFAULTS:
                return {"ok": False, "error": f"unknown goal {k}"}
            if k == "tempo_confirmed":
                g[k] = bool(v)
                continue
            if v is None and k == "speed_target_mph":
                g[k] = None
                continue
            x = num(v)
            lo, hi = GOAL_LIMITS[k]
            if x is None or not lo <= x <= hi:
                return {"ok": False, "error": f"{k} must be between {lo:g} and {hi:g}"}
            g[k] = round(x, 3)
        kw["goals"] = g
    if "ui" in body:
        if not isinstance(body["ui"], dict) or len(json.dumps(body["ui"])) > 4000:
            return {"ok": False, "error": "ui must be a small object"}
        kw["ui"] = dict(s.get("ui") or {}, **body["ui"])
    if "phone_access" in body:
        kw["phone_access"] = bool(body["phone_access"])
    if "club_specs" in body:
        specs, err = _clean_club_specs(s.get("club_specs") or {}, body["club_specs"])
        if err:
            return {"ok": False, "error": err}
        kw["club_specs"] = specs
    if "hands_in" in body:
        v = body["hands_in"]
        x = None if v in (None, "") else num(v)
        if v not in (None, "") and (x is None or not 0 <= x <= 12):
            return {"ok": False, "error": "hands from the grip end must be between 0 and 12 in"}
        kw["hands_in"] = None if x is None else round(x, 2)
    if "arm_timeout_s" in body:
        v = body["arm_timeout_s"]
        x = None if v in (None, "") else num(v)
        if v not in (None, "") and (x is None or not 10 <= x <= 600):
            return {"ok": False, "error": "the club stays armed 10 to 600 s"}
        kw["arm_timeout_s"] = None if x is None else int(round(x))
    if "head_model" in body:
        hm = str(body["head_model"] or "")
        if hm and not any(m["id"] == hm for m in headmodel.list_models(CAD)):
            return {"ok": False, "error": "no such clubhead model in hardware/cad"}
        kw["head_model"] = hm
    if kw:
        importer.save_settings(**kw)
        _ACCESS[0] = 0.0                      # phone_access() re-reads the file on the next request
    out = dict(api_settings(), ok=True)
    if kw.get("phone_access"):
        st = PHONES.start()                   # the full app needs the phone link running
        if not st.get("ok"):
            out.update(ok=False, error=st.get("error") or "could not start the phone link")
    return out


def import_confirm(body):
    out = []
    for it in body.get("items") or []:
        name, sess, sw = it.get("name"), str(it.get("session") or ""), int(num(it.get("swing")) or 0)
        src = _inbox_file(name)
        if not src:
            out.append({"name": name, "error": "not in the video inbox any more"})
            continue
        target, err = upload_target({"session": [sess], "swing": [str(sw)], "filename": [src.name]})
        if err:
            out.append({"name": name, "error": err})
            continue
        try:
            info = movmeta.clip_info(src, frame_times_cached)
            importer.copy_in(src, target, info)
        except Exception as e:
            out.append({"name": name, "error": str(e)})
            continue
        rel = "data/video/" + target.relative_to(VIDEO).as_posix()
        importer.record_import(VIDEO, src, rel, sess, sw, info)
        out.append({"name": name, "video": rel, "session": sess, "swing": sw, "fps": 240})
    return {"ok": True, "imported": out}


# ---------------------------------------------------------------- HTTP
ROUTES = [
    (r"/api/sessions", api_sessions),
    (r"/api/session/([^/]+)", api_session),
    (r"/api/profile/([^/]+)/(\d+)", api_profile),
    (r"/api/v2raw/([^/]+)/(\d+)", api_v2raw),
    (r"/api/v2orient/([^/]+)/(\d+)", api_v2orient),
    (r"/api/swings", api_all_swings),
    (r"/api/videos", api_videos),
    (r"/api/video_frames", api_video_frames),
    (r"/api/video/auto", api_auto),
    (r"/api/video/sensor", api_sensor_curve),
    (r"/api/ports", api_ports),
    (r"/api/record/status", lambda q: RECORDER.status()),
    (r"/api/raw/files", api_raw_files),
    (r"/api/raw/captures", api_raw_captures),
    (r"/api/raw/capture/([^/]+)", api_raw_capture),
    (r"/api/version", api_version),
    (r"/api/video/live_prior", api_live_prior),
    (r"/api/phone/status", lambda q: PHONES.status()),
    (r"/api/import/scan", api_import_scan),
    (r"/api/settings", api_settings),
    (r"/api/headmodels", api_headmodels),
]


class Handler(BaseHTTPRequestHandler):
    server_version = "SwingLab/1.0"

    def log_message(self, fmt, *args):  # quiet: only errors
        if args and str(args[1])[:1] in "45":
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    scheme = "http"     # the origin POSTs must come from (PhoneHandler: https)

    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, allow_nan=False, default=str).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = unquote(u.path)
        try:
            if path == "/api/record/events":
                since = int((q.get("since") or ["0"])[0])
                return self.send_json({"events": RECORDER.wait_events(since), "status": RECORDER.status()})
            for pat, fn in ROUTES:
                m = re.fullmatch(pat, path)
                if m:
                    res = fn(q, *m.groups())
                    return self.send_json(res) if res is not None else self.send_json({"error": "not found"}, 404)
            if path == "/api/import/media":
                p = _inbox_file((q.get("name") or [""])[0])
                return self.send_file(p) if p else self.send_error(404)
            if path == "/api/headmodel/mesh":
                p = head_mesh_path(q)
                return self.send_file(p) if p else self.send_error(404)
            if path.startswith("/media/"):
                p = media_path(path[len("/media/"):])
                return self.send_file(p) if p else self.send_error(404)
            if path == "/" or not path.startswith("/api/"):
                rel = path.lstrip("/") or "index.html"
                p = (STATIC / rel).resolve()
                try:
                    p.relative_to(STATIC.resolve())
                except ValueError:
                    return self.send_error(404)
                if not p.is_file():
                    if Path(rel).suffix:      # a missing script/style/image: 404, so a lazy import fails cleanly
                        return self.send_error(404)
                    p = STATIC / "index.html"
                return self.send_file(p)
            self.send_json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": str(e)}, 500)
            except Exception:
                pass

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            u = urlparse(self.path)
            path = u.path
            if self.headers.get("Origin") not in (None, f"{self.scheme}://{self.headers.get('Host')}"):
                return self.send_json({"error": "cross-origin request refused"}, 403)
            if path == "/api/video/upload":
                return self.receive_video(parse_qs(u.query), n)
            if path == "/api/video/frames":                       # frame log of a live clip from this Mac
                if not 0 < n <= FRAMES_MAX:
                    return self.send_json({"error": "empty or too large"}, 400)
                q = parse_qs(u.query)
                sess, sw = (q.get("session") or [""])[0], (q.get("swing") or [""])[0]
                return self.send_json(save_frames((q.get("video") or [""])[0], self.rfile.read(n),
                                                  dict(clock="mac", offset_ms=0, **anchor_meta(sess, sw))))
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if path == "/api/phone/start":
                return self.send_json(PHONES.start())
            if path == "/api/phone/stop":
                return self.send_json(PHONES.stop())
            if path == "/api/phone/code":
                if not PHONES.servers:
                    return self.send_json({"ok": False, "error": "the phone link is off"})
                PHONES.pairing.new_code()
                return self.send_json(dict(PHONES.status(), ok=True))
            if path == "/api/phone/forget":
                if PHONES.pairing:
                    PHONES.pairing.forget(str(body.get("id") or ""))
                return self.send_json(dict(PHONES.status(), ok=True))
            if path == "/api/import/settings":
                return self.send_json(import_settings(body))
            if path == "/api/settings":
                return self.send_json(save_ui_settings(body))
            if path == "/api/import/confirm":
                return self.send_json(import_confirm(body))
            if path == "/api/video/auto":
                return self.send_json(save_auto(body))
            if path == "/api/record/start":
                return self.send_json(RECORDER.start(body.get("port", ""), body.get("club", ""),
                                                     body.get("notes", ""), body.get("vault", True),
                                                     body.get("test_log", True)))
            if path == "/api/record/cmd":
                return self.send_json(RECORDER.command(body.get("cmd", "")))
            if path == "/api/raw/start":
                return self.send_json(RECORDER.raw_start(body.get("name", ""), body.get("port")))
            if path == "/api/raw/stop":
                return self.send_json(RECORDER.raw_stop())
            if path == "/api/record/stop":
                return self.send_json(RECORDER.stop())
            self.send_json({"error": "not found"}, 404)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)

    def receive_video(self, q, n):
        """Streams a dropped video to disk (new file only), then answers with its data/video path."""
        target, err = upload_target(q)
        if err or not 0 < n <= MAX_UPLOAD:
            self.rfile.read(min(n, 1 << 20)) if n else None
            self.close_connection = True
            return self.send_json({"error": err or "empty or too large"}, 400)
        rel, ft = self.stream_to(target, n)
        if not ft:
            return self.send_json({"video": rel, "error": "saved, but no video track with frame times was found in the file"}, 200)
        return self.send_json({"video": rel, "frames": len(ft), "duration_s": ft[-1]})

    def stream_to(self, target, n):
        """Body of n bytes -> target (via .part). Returns (data/video path, frame times)."""
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        left = n
        try:
            with open(part, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        raise ConnectionError("upload interrupted")
                    f.write(chunk)
                    left -= len(chunk)
            part.replace(target)
        finally:
            if part.exists():
                part.unlink()
        rel = "data/video/" + target.relative_to(VIDEO).as_posix()
        return rel, frame_times_cached(target)

    def send_file(self, p):
        size = p.stat().st_size
        ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        ctype = {".mov": "video/quicktime", ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
                 ".crt": "application/x-x509-ca-cert"}.get(p.suffix.lower(), ctype)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        code = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                end = min(end, size - 1)
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if p.suffix in (".html", ".js", ".css", ".svg"):
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


class PhoneHandler(Handler):
    """The HTTPS listener on the LAN: ONLY the phone page and /api/phone/*. Everything else is refused,
    so the Swing Lab itself (data, recording, raw files) stays on 127.0.0.1."""
    server_version = "SwingLabPhone/1.0"
    timeout = 60

    def setup(self):
        super().setup()
        try:
            self.connection.do_handshake()
        except Exception:
            self.close_connection = True
            raise

    def handle(self):
        try:
            super().handle()
        except Exception:                      # TLS errors from untrusted/aborted connections
            pass

    scheme = "https"

    def phone(self):
        """(token, phone) from the camera page's X-Phone-Token header or the full app's cookie."""
        tok = self.headers.get("X-Phone-Token") or ""
        if not tok:
            from http.cookies import SimpleCookie
            try:
                c = SimpleCookie(self.headers.get("Cookie") or "")
                tok = c[PHONE_COOKIE].value if PHONE_COOKIE in c else ""
            except Exception:
                tok = ""
        p = PHONES.pairing.check(tok) if PHONES.pairing else None
        return (tok, p)

    def full_app(self):
        """A paired phone, with Phone access on in Settings: it may use the whole Swing Lab."""
        return phone_access() and bool(self.phone()[1])

    def cookie(self, token):
        return {"Set-Cookie": f"{PHONE_COOKIE}={token}; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict"}

    def refuse(self, code=403, msg="not available on the phone link"):
        return self.send_json({"error": msg}, code)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = unquote(u.path)
        try:
            if path in PHONE_STATIC and not (path == "/" and self.full_app()):
                return self.send_file(STATIC / PHONE_STATIC[path])
            if path == "/api/phone/access":                # what the camera page may offer
                tok, ph = self.phone()
                return self.send_json({"paired": bool(ph), "full_app": phone_access() and bool(ph)})
            if path not in PHONE_OWN and self.full_app():
                return super().do_GET()                    # the whole Swing Lab, same handlers as on the Mac
            if path == "/favicon.ico":
                return self.send_error(404)
            tok, ph = self.phone()
            if path in ("/api/phone/ping", "/api/phone/events"):
                if not ph:
                    return self.refuse(401, "not paired")
                if path == "/api/phone/ping":
                    return self.send_json({"server_ms": time.time() * 1000})
                return self.send_json(phone_events(q))
            return self.refuse()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": str(e)}, 500)
            except Exception:
                pass

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            u = urlparse(self.path)
            path, q = u.path, parse_qs(u.query)
            if self.headers.get("Origin") not in (None, f"https://{self.headers.get('Host')}"):
                return self.refuse(403, "cross-origin request refused")
            if path == "/api/phone/pair":
                body = json.loads(self.rfile.read(min(n, 4096)) or b"{}") if n else {}
                token, err = PHONES.pairing.pair(body.get("code"), body.get("name")) if PHONES.pairing else (None, "off")
                if err:
                    return self.send_json({"error": err}, 400)
                RECORDER.emit("logger", f"Phone camera paired: {str(body.get('name') or 'Phone')[:40]}")
                return self.send_json({"token": token, "name": body.get("name")}, headers=self.cookie(token))
            tok, ph = self.phone()
            if path == "/api/phone/cookie" and ph:          # a phone paired before the cookie existed
                return self.send_json({"ok": True, "full_app": phone_access()}, headers=self.cookie(tok))
            if ph and phone_access() and path not in PHONE_OWN:
                return super().do_POST()                   # the whole Swing Lab (same origin check, https)
            if not ph:
                if n:
                    self.rfile.read(min(n, 1 << 20))
                self.close_connection = True
                return self.refuse(401, "not paired")
            if path == "/api/phone/hello":
                body = json.loads(self.rfile.read(min(n, 1 << 16)) or b"{}") if n else {}
                st = body.get("settings") or {}
                PHONES.pairing.update(tok, camera=body.get("camera"), fps=body.get("fps"), offset_ms=body.get("offset_ms"),
                                      rtt_ms=body.get("rtt_ms"), width=st.get("width"), height=st.get("height"))
                return self.send_json({"ok": True})
            if path == "/api/phone/upload":
                ext = re.sub(r"[^a-z0-9]", "", ((q.get("ext") or ["mp4"])[0]).lower())[:5] or "mp4"
                tq = {"session": q.get("session") or [""], "swing": q.get("swing") or ["1"], "filename": [f"live.{ext}"]}
                target, err = upload_target(tq)
                if err or not 0 < n <= MAX_UPLOAD:
                    if n:
                        self.rfile.read(min(n, 1 << 20))
                    self.close_connection = True
                    return self.send_json({"error": err or "empty or too large"}, 400)
                rel, ft = self.stream_to(target, n)
                g = lambda k: (q.get(k) or [""])[0]
                PHONES.uploads[rel] = {"session": g("session"), "swing": int(num(g("swing")) or 1), "phone": ph["name"],
                                       "camera": g("camera")[:80], "fps": num(g("fps")), "offset_ms": num(g("offset_ms")),
                                       "rtt_ms": num(g("rtt_ms")), "start_wall_ms": num(g("start_wall_ms")),
                                       "frames": len(ft or [])}
                return self.send_json({"video": rel, "frames": len(ft or [])})
            if path == "/api/phone/frames":
                video = (q.get("video") or [""])[0]
                up = PHONES.uploads.pop(video, None)
                if not up or not 0 < n <= FRAMES_MAX:
                    return self.send_json({"error": "unknown clip or bad frame log"}, 400)
                extra = dict(clock="phone", phone=up["phone"], camera=up["camera"], offset_ms=up["offset_ms"],
                             rtt_ms=up["rtt_ms"], start_wall_ms=up["start_wall_ms"], fps_measured=up["fps"],
                             **anchor_meta(up["session"], up["swing"]))
                res = save_frames(video, self.rfile.read(n), extra)
                if res.get("ok"):
                    RECORDER.emit("clip", f"Clip from {up['phone']}: {video.split('/')[-1]}", video=video,
                                  session=up["session"], swing=up["swing"], fps=up["fps"], camera=up["camera"],
                                  source="live", phone=up["phone"], offset_ms=up["offset_ms"])
                return self.send_json(res)
            return self.refuse()
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": str(e)}, 500)
            except Exception:
                pass


class CAHandler(BaseHTTPRequestHandler):
    """Plain HTTP on the LAN, for one thing only: the local CA certificate (public), so the phone can trust it."""
    server_version = "SwingLabCA/1.0"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/ca.crt" and PHONES.info:
            data = Path(PHONES.info["ca"]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-x509-ca-cert")
            self.send_header("Content-Disposition", 'attachment; filename="Swing Lab CA.crt"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/" and PHONES.info:
            page = (f"<!doctype html><meta name=viewport content='width=device-width'><body style='font:18px -apple-system;padding:20px'>"
                    f"<h2>Swing Lab</h2><p>1. <a href='/ca.crt'>Download the Swing Lab certificate</a>, tap <b>Allow</b>.</p>"
                    f"<p>2. Settings &gt; <b>Profile Downloaded</b> &gt; Install.</p>"
                    f"<p>3. Settings &gt; General &gt; About &gt; <b>Certificate Trust Settings</b> &gt; turn on Swing Lab.</p>"
                    f"<p>4. Open <a href='https://{PHONES.info['local_name']}:{PHONE_HTTPS_PORT}/phone'>"
                    f"https://{PHONES.info['local_name']}:{PHONE_HTTPS_PORT}/phone</a></p></body>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        self.send_error(404)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.daemon_threads = True
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Swing Lab running at {url}  (Ctrl+C to stop)")
    if phone_access():
        st = PHONES.start()
        print("Phone access on:", ", ".join(st.get("urls", [])) if st.get("ok") else st.get("error"))
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        PHONES.stop()
        if RECORDER.sess:
            print("Finishing the open recording session...")
            RECORDER.stop()
        elif RECORDER.raw:
            print("Stopping the raw capture...")
            RECORDER.raw_stop()
        srv.server_close()


if __name__ == "__main__":
    main()
