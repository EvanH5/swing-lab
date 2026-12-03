"""
Clubhead models for the 3D replay (standard library only).

The replay draws the real printed head from the CAD folder (hardware/cad/<version>/ in the project
project folder), not a box. To change the head, drop a new STL in there with a small JSON file next to
it (a "frame" file) that says where the shaft axis and the face are; Swing Lab then offers it in
Settings > Clubs (and uses the newest one by default). Nothing in the code needs to change.

Frame file (e.g. head_7iron_v2.0.json), everything in the STL's own coordinates and units:
  {
    "kind": "clubhead",
    "name": "v2.0 7-iron head",
    "parts": ["head_7iron_v2.0.stl", "cover_7iron_v2.0.stl"],   # merged into one mesh
    "units": "mm",                                              # or "cm", "m", "in"
    "shaft_axis_point": [x, y, z],   # a point on the shaft axis, best where it meets the ground
    "shaft_axis_dir": [x, y, z],     # along the shaft, toward the grip
    "face_normal": [x, y, z],        # out of the face (with its loft)
    "face_centre": [x, y, z],        # middle of the hitting area (the replay's clubhead trail)
    "loft_deg": 32.0, "lie_deg": 62.5
  }
Without a frame file an STL named head*.stl is still listed, with the build_head.py frame assumed
(x heel->toe, y target, z up, shaft axis through the origin at 62.5 deg, 30 deg loft) and flagged.

The STLs are big (marching cubes at 0.25 mm: 42 MB, 840 000 triangles), so the server makes a light
copy once (vertex clustering to ~40 000 triangles) and caches it per Mac under
~/Library/Application Support/Swing Lab/head_cache/. The light copy is in the club's frame, metres:
  origin = shaft_axis_point, +Y = shaft (toward the grip), +Z = the face direction made square to the
  shaft (no loft), +X = Y x Z  — the same axes as the replay's club group (replay3d.js).
Binary layout (little-endian): b"GPH1", uint32 n_vertices, uint32 n_triangles,
float32 xyz * n_vertices, uint32 abc * n_triangles.
"""
import array
import hashlib
import json
import math
import re
import struct
import sys
from pathlib import Path

UNITS = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254}
TARGET_TRIS = 40000
VERSION = 1                       # bump when the light copy's format or method changes

DEFAULT_FRAME = {                 # build_head.py's convention, used when an STL has no frame file
    "units": "mm", "shaft_axis_point": [0.0, 0.0, 0.0],
    "shaft_axis_dir": [-math.cos(math.radians(62.5)), 0.0, math.sin(math.radians(62.5))],
    "face_normal": [0.0, math.cos(math.radians(30)), math.sin(math.radians(30))],
    "face_centre": None, "loft_deg": 30.0, "lie_deg": 62.5,
}


# ---------------------------------------------------------------- vectors
def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    if n == 0:
        raise ValueError("zero-length vector in the frame file")
    return (a[0] / n, a[1] / n, a[2] / n)


def club_axes(frame):
    """(X, Y, Z) unit vectors of the club frame, in STL coordinates."""
    Y = _unit(frame["shaft_axis_dir"])
    n = _unit(frame["face_normal"])
    d = _dot(n, Y)
    Z = _unit((n[0] - Y[0] * d, n[1] - Y[1] * d, n[2] - Y[2] * d))
    X = _cross(Y, Z)
    return X, Y, Z


def to_club(frame, p):
    """An STL point -> club frame, metres."""
    X, Y, Z = club_axes(frame)
    o, k = frame["shaft_axis_point"], UNITS.get(frame.get("units", "mm"), 0.001)
    q = (p[0] - o[0], p[1] - o[1], p[2] - o[2])
    return (_dot(q, X) * k, _dot(q, Y) * k, _dot(q, Z) * k)


def dir_to_club(frame, v):
    X, Y, Z = club_axes(frame)
    v = _unit(v)
    return (_dot(v, X), _dot(v, Y), _dot(v, Z))


# ---------------------------------------------------------------- listing
def _frame_files(cad):
    return sorted(cad.glob("*/*.json")) if cad.is_dir() else []


def list_models(cad):
    """Every clubhead model under hardware/cad: [{id, name, folder, parts, frame_assumed, mtime}], newest first."""
    out, claimed = [], set()
    for fj in _frame_files(cad):
        try:
            fr = json.loads(fj.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(fr, dict) or fr.get("kind") != "clubhead":
            continue
        parts = [fj.parent / p for p in fr.get("parts") or []]
        if not parts or not all(p.is_file() for p in parts):
            continue
        claimed.update(p.resolve() for p in parts)
        out.append({"id": fj.relative_to(cad).as_posix(), "name": fr.get("name") or fj.stem, "folder": fj.parent.name,
                    "parts": [p.name for p in parts], "frame_assumed": False,
                    "mtime": max(p.stat().st_mtime for p in parts + [fj])})
    for stl in sorted(cad.glob("*/head*.stl")) if cad.is_dir() else []:
        if stl.resolve() in claimed:
            continue
        out.append({"id": stl.relative_to(cad).as_posix(), "name": stl.stem, "folder": stl.parent.name,
                    "parts": [stl.name], "frame_assumed": True, "mtime": stl.stat().st_mtime})
    out.sort(key=lambda m: m["mtime"], reverse=True)
    return out


def resolve(cad, model_id):
    """(frame dict, [STL paths], entry) for a model id from list_models, or None."""
    for m in list_models(cad):
        if m["id"] != model_id:
            continue
        p = cad / model_id
        if p.suffix.lower() == ".json":
            fr = dict(DEFAULT_FRAME, **json.loads(p.read_text(encoding="utf-8")))
        else:
            fr = dict(DEFAULT_FRAME)
        return fr, [p.parent / x for x in m["parts"]], m
    return None


# ---------------------------------------------------------------- STL reading
def _read_stl(path):
    """Flat array('f') of triangle corners (9 floats per triangle), binary or ASCII STL."""
    data = path.read_bytes()
    if len(data) >= 84:
        n = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * n == len(data):
            out = array.array("f")
            for rec in struct.iter_unpack("<12fH", memoryview(data)[84:84 + 50 * n]):
                out.extend(rec[3:12])
            return out
    txt = data.decode("latin-1")
    nums = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", txt)
    if not nums:
        raise ValueError(f"{path.name} isn't an STL file")
    out = array.array("f")
    for v in nums:
        out.extend(float(x) for x in v)
    return out


# ---------------------------------------------------------------- light copy
def simplify(frame, stls, target=TARGET_TRIS):
    """Vertex clustering in the club frame: (positions array('f'), indices array('I'))."""
    X, Y, Z = club_axes(frame)
    o, k = frame["shaft_axis_point"], UNITS.get(frame.get("units", "mm"), 0.001)
    pts = array.array("d")
    area = 0.0
    for stl in stls:
        raw = _read_stl(stl)
        for i in range(0, len(raw), 3):
            q = (raw[i] - o[0], raw[i + 1] - o[1], raw[i + 2] - o[2])
            pts.extend((_dot(q, X) * k, _dot(q, Y) * k, _dot(q, Z) * k))
    nt = len(pts) // 9
    for t in range(nt):
        b = t * 9
        e1 = (pts[b + 3] - pts[b], pts[b + 4] - pts[b + 1], pts[b + 5] - pts[b + 2])
        e2 = (pts[b + 6] - pts[b], pts[b + 7] - pts[b + 1], pts[b + 8] - pts[b + 2])
        c = _cross(e1, e2)
        area += 0.5 * math.sqrt(_dot(c, c))
    # a clustered surface has ~area / cell^2 vertices and twice as many triangles
    cell = math.sqrt(2 * area / max(1000, target)) if area > 0 else 0.001
    index, sums, tris, seen = {}, [], array.array("I"), set()
    for t in range(nt):
        ids = []
        for c in range(3):
            b = t * 9 + c * 3
            key = (round(pts[b] / cell), round(pts[b + 1] / cell), round(pts[b + 2] / cell))
            j = index.get(key)
            if j is None:
                j = index[key] = len(sums)
                sums.append([0.0, 0.0, 0.0, 0])
            s = sums[j]
            s[0] += pts[b]; s[1] += pts[b + 1]; s[2] += pts[b + 2]; s[3] += 1
            ids.append(j)
        if ids[0] == ids[1] or ids[1] == ids[2] or ids[0] == ids[2]:
            continue
        key = tuple(sorted(ids))
        if key in seen:
            continue
        seen.add(key)
        tris.extend(ids)
    pos = array.array("f")
    for s in sums:
        pos.extend((s[0] / s[3], s[1] / s[3], s[2] / s[3]))
    return pos, tris


def _cache_key(frame, stls):
    h = hashlib.sha1(f"v{VERSION}".encode())
    h.update(json.dumps(frame, sort_keys=True).encode())
    for p in stls:
        st = p.stat()
        h.update(f"{p.resolve()}|{st.st_size}|{st.st_mtime}".encode())
    return h.hexdigest()[:20]


def mesh_file(cad, cache_dir, model_id):
    """Path of the cached light copy (built on first use), or None for an unknown model."""
    r = resolve(cad, model_id)
    if not r:
        return None
    frame, stls, _ = r
    out = Path(cache_dir) / f"{_cache_key(frame, stls)}.bin"
    if out.exists():
        return out
    pos, tris = simplify(frame, stls)
    if sys.byteorder != "little":
        pos.byteswap()
        tris.byteswap()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    with open(tmp, "wb") as f:
        f.write(b"GPH1" + struct.pack("<II", len(pos) // 3, len(tris) // 3))
        f.write(pos.tobytes())
        f.write(tris.tobytes())
    tmp.replace(out)
    # keep the cache small: the 6 newest light copies
    olds = sorted(out.parent.glob("*.bin"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in olds[6:]:
        p.unlink(missing_ok=True)
    return out


def meta(cad, model_id):
    """What the replay needs besides the mesh, all in the club frame (metres / unit vectors)."""
    r = resolve(cad, model_id)
    if not r:
        return None
    frame, stls, entry = r
    fc = frame.get("face_centre")
    n = dir_to_club(frame, frame["face_normal"])
    return {
        "id": model_id, "name": entry["name"], "folder": entry["folder"], "frame_assumed": entry["frame_assumed"],
        "loft_deg": frame.get("loft_deg"), "lie_deg": frame.get("lie_deg"),
        "face_centre": [round(x, 5) for x in to_club(frame, fc)] if fc else None,
        "face_normal": [round(x, 5) for x in n],
        "mesh": f"/api/headmodel/mesh?id={model_id}",
    }
