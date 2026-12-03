"""
240 fps clip import for the Swing Lab (standard library only).

Looks in the video inbox (a folder set per Mac, default ~/Downloads: AirDrop puts iPhone
clips there) for .mov/.mp4 clips, reads each clip's capture time (movmeta), proposes the
swing it belongs to (movmeta.match_clips: the first swing logged after filming started),
and, once the user confirms, COPIES it to data/video/<session>/swing_NN.mov (never over an
existing file). The original stays where it is. data/video/imports.csv remembers what was
imported (name, size, capture time), so a clip is never offered twice.

Settings: ~/Library/Application Support/Swing Lab/settings.json {"video_inbox": "..."}.
"""
import csv
import datetime as dt
import json
import os
import shutil
import threading
import time
from pathlib import Path

import movmeta

# per Mac; SWINGLAB_APP_DIR moves it (tests)
APP_DIR = Path(os.environ.get("SWINGLAB_APP_DIR") or Path.home() / "Library" / "Application Support" / "Swing Lab")
SETTINGS = APP_DIR / "settings.json"
DEFAULT_INBOX = "~/Downloads"
CLIP_EXT = (".mov", ".mp4", ".m4v")
IMPORT_COLS = ["source_name", "size", "capture_time", "capture_source", "video", "session", "swing", "imported"]
MAX_FILES = 400
_LOCK = threading.Lock()


def load_settings():
    try:
        s = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        s = {}
    s.setdefault("video_inbox", DEFAULT_INBOX)
    return s


def save_settings(**kw):
    s = load_settings()
    s.update(kw)
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(s, indent=1))
    return s


def inbox_path(settings=None):
    return Path((settings or load_settings())["video_inbox"]).expanduser()


def read_imports(video_dir):
    p = Path(video_dir) / "imports.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append_import(video_dir, row):
    p = Path(video_dir) / "imports.csv"
    new = not p.exists()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=IMPORT_COLS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def list_clips(inbox):
    """Clips directly in the inbox (not in sub-folders), newest first."""
    inbox = Path(inbox)
    out = []
    for p in inbox.iterdir():
        if p.is_file() and p.suffix.lower() in CLIP_EXT and not p.name.startswith("."):
            out.append(p)
    out.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return out[:MAX_FILES]


def scan(inbox, swings, video_dir, frame_times=None, capture_fps=240):
    """Proposals for every new clip in the inbox.
    swings: [(time aware, session, swing)]. Returns {"inbox", "clips": [...], "error"}."""
    inbox = Path(inbox)
    res = {"inbox": str(inbox), "clips": [], "error": None}
    try:
        files = list_clips(inbox)
    except PermissionError:
        res["error"] = (f"macOS didn't let Swing Lab read {inbox}. Allow it: System Settings > Privacy & Security > "
                        "Files and Folders > Terminal > Downloads Folder (or Full Disk Access), then scan again.")
        return res
    except FileNotFoundError:
        res["error"] = f"The video inbox {inbox} doesn't exist. Pick another folder."
        return res
    done = {(r.get("source_name"), str(r.get("size"))) for r in read_imports(video_dir)}
    infos = []
    for p in files:
        st = p.stat()
        if (p.name, str(st.st_size)) in done:
            continue
        try:
            info = movmeta.clip_info(p, frame_times)
        except Exception as e:                       # not a readable clip
            res["clips"].append({"name": p.name, "size": st.st_size, "error": f"can't read it ({e})"})
            continue
        infos.append((p, info))
    found = movmeta.match_clips([(p.name, i["capture_start"]) for p, i in infos], swings)
    for p, info in infos:
        m = found.get(p.name, {})
        rec = movmeta.public(info, capture_fps)
        rec.update(proposal=m.get("proposal"), alternatives=m.get("alternatives", []), shared_with=m.get("shared_with", []))
        # an iPhone slow-mo export plays 4-8x slow (container 30-60 fps); a clip at its real rate isn't 240 fps
        cf = info.get("container_fps") or 0
        rec["looks_slowmo"] = bool(cf and cf < capture_fps / 1.5) or bool(cf and abs(cf - capture_fps) < 10)
        res["clips"].append(rec)
    res["clips"].sort(key=lambda c: c.get("capture_start") or "", reverse=True)
    return res


def copy_in(src, target, meta):
    """Copies src to target (a new path from server.upload_target) via a .part file; checks the size.
    Records the import. Returns the target."""
    src, target = Path(src), Path(target)
    if target.exists():
        raise FileExistsError(f"{target.name} already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        shutil.copyfile(src, part)
        if part.stat().st_size != src.stat().st_size:
            raise OSError("the copy is not the same size as the original")
        part.replace(target)
    finally:
        if part.exists():
            part.unlink()
    return target


def record_import(video_dir, src, video_rel, session, swing, info):
    with _LOCK:
        _append_import(video_dir, {
            "source_name": Path(src).name, "size": Path(src).stat().st_size,
            "capture_time": info["capture_start"].isoformat() if info.get("capture_start") else "",
            "capture_source": info.get("capture_source") or "", "video": video_rel, "session": session,
            "swing": swing, "imported": time.strftime("%Y-%m-%d %H:%M")})


def swing_times(raw_dirs, read_csv):
    """[(aware time, session, swing)] of every logged swing in the given data/raw-like folders."""
    out = []
    for base in raw_dirs:
        if not Path(base).is_dir():
            continue
        for d in Path(base).iterdir():
            if not d.is_dir():
                continue
            for r in read_csv(d / "swings.csv"):
                try:
                    t = dt.datetime.fromisoformat(r.get("time") or "")
                except ValueError:
                    continue
                out.append((t.astimezone(), d.name, int(float(r.get("swing") or 0))))
    return sorted(set(out))
