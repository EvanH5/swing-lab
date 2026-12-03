"""
Capture time and frame rate of a QuickTime/MP4 clip, standard library only.

iPhone clips (originals and slow-motion exports) keep the moment filming started in the
moov/meta keys + ilst list as com.apple.quicktime.creationdate, e.g. "2026-11-11T17:12:10-0500"
(local time with its UTC offset, whole seconds). Fallbacks, flagged as weaker:
  "mvhd"  - the movie header's creation time (UTC; for an export it can be the export time)
  "mtime" - the file's modification time (the copy/AirDrop time, not the filming time)

Only the creation date, make/model and frame table are read. Location and the other keys
are skipped and never stored.

clip_info(path) -> dict(capture_start (aware datetime), capture_source, make, model,
                        frames, container_fps, media_duration_s)
real_span(info, capture_fps) -> (start, end) aware datetimes of the filmed moment, taking
                        the slow-motion stretch (capture fps / container fps) into account.
"""
import datetime as dt
import re
import struct
from pathlib import Path

import mediatimes as mt

QT_EPOCH = dt.datetime(1904, 1, 1, tzinfo=dt.timezone.utc)
WANTED = {"com.apple.quicktime.creationdate": "creationdate", "com.apple.quicktime.make": "make",
          "com.apple.quicktime.model": "model"}


def _moov(path):
    path = Path(path)
    with open(path, "rb") as f:
        for typ, pos, _pay, end in mt._top_boxes(f, path.stat().st_size):
            if typ == "moov":
                f.seek(pos)
                return f.read(end - pos)
    return None


def _meta_items(buf, a, b):
    """Wanted string items of a QuickTime meta box (keys + ilst). a, b = the meta payload."""
    # QuickTime 'meta' has no version/flags; ISO MP4's has 4 bytes of them
    if buf[a + 4:a + 8] not in (b"hdlr", b"keys", b"ilst"):
        a += 4
    keys = []
    k = mt._child(buf, a, b, "keys")
    if k:
        n = struct.unpack(">I", buf[k[0] + 4:k[0] + 8])[0]
        p = k[0] + 8
        for _ in range(n):
            sz = struct.unpack(">I", buf[p:p + 4])[0]
            if sz < 8:
                break
            keys.append(buf[p + 8:p + sz].decode("utf-8", "replace"))
            p += sz
    out = {}
    il = mt._child(buf, a, b, "ilst")
    if il and keys:
        for t, s, e in mt._boxes(buf, *il):
            idx = struct.unpack(">I", t.encode("latin-1"))[0]
            if not 1 <= idx <= len(keys) or keys[idx - 1] not in WANTED:
                continue
            d = mt._child(buf, s, e, "data")
            if not d:
                continue
            typ = struct.unpack(">I", buf[d[0]:d[0] + 4])[0] & 0xFFFFFF
            if typ == 1:                                  # UTF-8 string
                out[WANTED[keys[idx - 1]]] = buf[d[0] + 8:d[1]].decode("utf-8", "replace").strip()
    return out


def parse_creationdate(s):
    """'2026-11-11T17:12:10-0500' (or with ':' in the offset / fractional seconds) -> aware datetime."""
    s = (s or "").strip()
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)([+-]\d\d):?(\d\d)|(.+)Z", s)
    if not m:
        return None
    try:
        if m.group(4):
            return dt.datetime.fromisoformat(m.group(4)).replace(tzinfo=dt.timezone.utc)
        return dt.datetime.fromisoformat(f"{m.group(1)}{m.group(2)}:{m.group(3)}")
    except ValueError:
        return None


def clip_info(path, frame_times=None):
    """See the module docstring. frame_times: optional function(path) -> list of s (server.frame_times)."""
    path = Path(path)
    moov = _moov(path)
    info = {"name": path.name, "size": path.stat().st_size, "capture_start": None, "capture_source": None,
            "make": None, "model": None, "frames": None, "container_fps": None, "media_duration_s": None}
    if not moov:
        return info
    items = {}
    for t, a, b in mt._boxes(moov, 8, len(moov)):
        if t == "meta":
            items.update(_meta_items(moov, a, b))
        elif t == "udta":
            m = mt._child(moov, a, b, "meta")
            if m:
                for k, v in _meta_items(moov, *m).items():
                    items.setdefault(k, v)
    info["make"], info["model"] = items.get("make"), items.get("model")
    start = parse_creationdate(items.get("creationdate"))
    if start:
        info["capture_start"], info["capture_source"] = start, "creationdate"
    else:
        mv = mt._child(moov, 8, len(moov), "mvhd")
        if mv:
            v = moov[mv[0]]
            secs = struct.unpack(">Q" if v == 1 else ">I", moov[mv[0] + 4:mv[0] + (12 if v == 1 else 8)])[0]
            if secs > 0:
                info["capture_start"], info["capture_source"] = QT_EPOCH + dt.timedelta(seconds=secs), "mvhd"
    if not info["capture_start"]:
        info["capture_start"] = dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone()
        info["capture_source"] = "mtime"
    ft = (frame_times or mt.frame_times)(path)
    if ft and len(ft) > 1:
        dts = sorted(b - a for a, b in zip(ft, ft[1:]) if b > a)
        med = dts[len(dts) // 2] if dts else None
        info["frames"] = len(ft)
        info["container_fps"] = round(1 / med, 3) if med else None
        info["media_duration_s"] = round(ft[-1] - ft[0] + (med or 0), 4)
    return info


def real_span(info, capture_fps=240):
    """(start, end) of the filmed moment. A slow-motion clip plays capture_fps / container_fps
    times slower than real, so its real length is media length / that factor."""
    start = info.get("capture_start")
    if not start:
        return None
    dur = info.get("media_duration_s") or 0
    cfps = info.get("container_fps")
    slow = capture_fps / cfps if cfps and capture_fps and capture_fps > cfps * 1.5 else 1.0
    return start, start + dt.timedelta(seconds=dur / slow)


def public(info, capture_fps=240):
    """JSON-friendly copy for the web page."""
    span = real_span(info, capture_fps)
    out = dict(info)
    out["capture_start"] = info["capture_start"].isoformat() if info.get("capture_start") else None
    out["real_end"] = span[1].isoformat() if span else None
    out["real_duration_s"] = round((span[1] - span[0]).total_seconds(), 3) if span else None
    return out


# ---------------------------------------------------------------- matching clips to swings
# iPhone clips are usually trimmed exports: creationdate is when filming started, and the
# kept part (the swing) comes some 20-50 s later (step 7/8 sets). So a clip's real span
# can't be computed; the rule that files every existing clip right (19/19, 2026-11-23) is:
# the clip belongs to the FIRST swing logged after its capture start, before the next
# clip's capture start, and within MAX_AFTER_S. The other swings in that window are kept
# as alternatives for the confirmation page.
MAX_AFTER_S = 120
EARLY_S = 2          # whole-second creation dates and clock skew: a swing may sit a little "before"


def match_clips(clips, swings, max_after_s=MAX_AFTER_S, early_s=EARLY_S):
    """clips: [(key, capture_start)], swings: [(time (aware), session, swing)].
    Returns {key: {"proposal": (session, swing, seconds after start) or None,
                   "alternatives": [...], "shared_with": [keys proposing the same swing]}}."""
    order = sorted((c for c in clips if c[1]), key=lambda c: c[1])
    sw = sorted(swings)
    out = {}
    for k, (key, start) in enumerate(order):
        hi = start + dt.timedelta(seconds=max_after_s)
        if k + 1 < len(order) and order[k + 1][1] < hi:
            hi = order[k + 1][1]
        cands = [(sess, n, round((t - start).total_seconds(), 1)) for t, sess, n in sw
                 if start - dt.timedelta(seconds=early_s) <= t <= hi]
        out[key] = {"proposal": cands[0] if cands else None, "alternatives": cands[1:6], "shared_with": []}
    for key in out:
        p = out[key]["proposal"]
        if p:
            out[key]["shared_with"] = [k2 for k2, v in out.items()
                                       if k2 != key and v["proposal"] and v["proposal"][:2] == p[:2]]
    for key, start in clips:
        out.setdefault(key, {"proposal": None, "alternatives": [], "shared_with": []})
    return out
