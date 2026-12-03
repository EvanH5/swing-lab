"""
Frame times of browser-recorded clips, standard library only (no ffmpeg).

MediaRecorder writes two kinds of file that web/server.py's frame_times() (classic
QuickTime/MP4 sample tables in moov) can't read:
  * fragmented MP4 (Safari; Chrome >= 126 with video/mp4): moov holds no samples; every
    moof/traf has tfdt (decode time of its first sample) + trun (per-sample durations and
    composition offsets), with defaults in tfhd or moov/mvex/trex.
  * WebM (Chrome, Firefox): EBML; Cluster Timecode + each SimpleBlock/Block's 16-bit
    relative timecode, in TimecodeScale ns. MediaRecorder writes Segment and Cluster with
    "unknown size", so the reader walks the elements without trusting the master sizes.

frame_times(path) -> presentation times (s) of the video frames in display order, or None.
Same contract as server.frame_times for the edit list: times before the first edit's
media time are dropped, and the rest are shifted by it.
"""
import struct
from pathlib import Path


# ---------------------------------------------------------------- MP4 / fragmented MP4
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
        yield typ.decode("latin-1"), i + hdr, min(i + size, end)
        i += size


def _child(buf, s, e, typ):
    for t, a, b in _boxes(buf, s, e):
        if t == typ:
            return a, b
    return None


def _top_boxes(f, size_total):
    """(type, header start, payload start, end) of every top-level box, without reading payloads."""
    pos = 0
    while pos + 8 <= size_total:
        f.seek(pos)
        hdr = f.read(16)
        if len(hdr) < 8:
            return
        size, typ = struct.unpack(">I4s", hdr[:8])
        h = 8
        if size == 1:
            if len(hdr) < 16:
                return
            size, h = struct.unpack(">Q", hdr[8:16])[0], 16
        elif size == 0:
            size = size_total - pos
        if size < h:
            return
        yield typ.decode("latin-1"), pos, pos + h, pos + size
        pos += size


def _video_track(moov):
    """(track_id, timescale, media_time from the edit list, trex default duration, trex default cts) or None."""
    trex = {}
    mvex = _child(moov, 8, len(moov), "mvex")
    if mvex:
        for t, a, b in _boxes(moov, *mvex):
            if t == "trex":
                tid, _sdi, dur, _size, _flags = struct.unpack(">IIIII", moov[a + 4:a + 24])
                trex[tid] = dur
    for t, a, b in _boxes(moov, 8, len(moov)):
        if t != "trak":
            continue
        mdia = _child(moov, a, b, "mdia")
        if not mdia:
            continue
        hdlr = _child(moov, *mdia, "hdlr")
        if not hdlr or moov[hdlr[0] + 8:hdlr[0] + 12] != b"vide":
            continue
        tkhd = _child(moov, a, b, "tkhd")
        ver = moov[tkhd[0]]
        tid = struct.unpack(">I", moov[tkhd[0] + (20 if ver == 1 else 12):][:4])[0]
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
                for _ in range(n):
                    if ev == 1:
                        _, mt = struct.unpack(">Qq", moov[p:p + 16])
                        p += 20
                    else:
                        _, mt = struct.unpack(">Ii", moov[p:p + 8])
                        p += 12
                    if mt != -1:
                        media_time = mt
                        break
        return tid, timescale, media_time, trex.get(tid, 0)
    return None


def _traf_times(buf, a, b, track, default_dur):
    """(dts, cts offset) per sample of one traf, if it belongs to the track. buf = the moof bytes."""
    tfhd = _child(buf, a, b, "tfhd")
    if not tfhd:
        return [], None
    flags = int.from_bytes(buf[tfhd[0] + 1:tfhd[0] + 4], "big")
    tid = struct.unpack(">I", buf[tfhd[0] + 4:tfhd[0] + 8])[0]
    if tid != track:
        return [], None
    p = tfhd[0] + 8
    if flags & 0x1:
        p += 8
    if flags & 0x2:
        p += 4
    dur = default_dur
    if flags & 0x8:
        dur = struct.unpack(">I", buf[p:p + 4])[0]
    base = None
    tfdt = _child(buf, a, b, "tfdt")
    if tfdt:
        v = buf[tfdt[0]]
        base = struct.unpack(">Q" if v == 1 else ">I", buf[tfdt[0] + 4:tfdt[0] + (12 if v == 1 else 8)])[0]
    out, t = [], base or 0
    for typ, s, e in _boxes(buf, a, b):
        if typ != "trun":
            continue
        v = buf[s]
        tf = int.from_bytes(buf[s + 1:s + 4], "big")
        n = struct.unpack(">I", buf[s + 4:s + 8])[0]
        q = s + 8
        if tf & 0x1:
            q += 4
        if tf & 0x4:
            q += 4
        for _ in range(n):
            d, c = dur, 0
            if tf & 0x100:
                d = struct.unpack(">I", buf[q:q + 4])[0]
                q += 4
            if tf & 0x200:
                q += 4
            if tf & 0x400:
                q += 4
            if tf & 0x800:
                c = struct.unpack(">i" if v == 1 else ">I", buf[q:q + 4])[0]
                if v == 0 and c >= 1 << 31:          # signed in practice, as in server.frame_times
                    c -= 1 << 32
                q += 4
            out.append((t, c))
            t += d
    return out, t


def mp4_fragment_times(path):
    """Frame times (s) of a fragmented MP4, or None if it has no fragments."""
    path = Path(path)
    size_total = path.stat().st_size
    with open(path, "rb") as f:
        moov, moofs = None, []
        for typ, pos, _pay, end in _top_boxes(f, size_total):
            if typ == "moov":
                f.seek(pos)
                moov = f.read(end - pos)
            elif typ == "moof":
                moofs.append((pos, end))
        if not moov or not moofs:
            return None
        vt = _video_track(moov)
        if not vt:
            return None
        track, timescale, media_time, default_dur = vt
        samples, t_next = [], 0
        for pos, end in moofs:
            f.seek(pos)
            buf = f.read(end - pos)
            for typ, a, b in _boxes(buf, 8, len(buf)):
                if typ != "traf":
                    continue
                tfdt = _child(buf, a, b, "tfdt")
                got, t_end = _traf_times(buf, a, b, track, default_dur)
                if got and not tfdt:                  # no tfdt: continue from the previous fragment
                    got = [(t_next + d, c) for d, c in got]
                    t_end = t_next + t_end
                samples += got
                if t_end is not None:
                    t_next = t_end
    pts = sorted(d + c - media_time for d, c in samples)
    pts = [x for x in pts if x >= 0]
    return [round(x / timescale, 6) for x in pts] if pts else None


# ---------------------------------------------------------------- WebM (EBML)
EBML_HEADER = 0x1A45DFA3
SEGMENT, INFO, TIMECODE_SCALE = 0x18538067, 0x1549A966, 0x2AD7B1
TRACKS, TRACK_ENTRY, TRACK_NUMBER, TRACK_TYPE = 0x1654AE6B, 0xAE, 0xD7, 0x83
CLUSTER, CLUSTER_TIMECODE, SIMPLE_BLOCK, BLOCK_GROUP, BLOCK = 0x1F43B675, 0xE7, 0xA3, 0xA0, 0xA1
# masters we step into (their children are read as if they were top level)
_MASTERS = {SEGMENT, INFO, TRACKS, TRACK_ENTRY, CLUSTER, BLOCK_GROUP}


def _vint(f, keep_marker):
    """EBML variable-length integer -> (value, length, all-ones = unknown size)."""
    b = f.read(1)
    if not b:
        return None, 0, False
    first = b[0]
    n, mask = 1, 0x80
    while n <= 8 and not first & mask:
        n += 1
        mask >>= 1
    if n > 8:
        raise ValueError("bad EBML length")
    rest = f.read(n - 1)
    if len(rest) < n - 1:
        return None, 0, False
    val = first if keep_marker else first & (mask - 1)
    for x in rest:
        val = (val << 8) | x
    unknown = not keep_marker and val == (1 << (7 * n)) - 1
    return val, n, unknown


def _uint(data):
    v = 0
    for x in data:
        v = (v << 8) | x
    return v


def webm_frame_times(path):
    """Frame times (s) of the video track of a WebM/Matroska file, or None."""
    path = Path(path)
    size_total = path.stat().st_size
    scale_ns = 1_000_000
    tracks, entry = {}, None
    cluster_tc = 0
    blocks = []                                # (track number, absolute timecode in scale units)
    with open(path, "rb") as f:
        head = f.read(4)
        if len(head) < 4 or struct.unpack(">I", head)[0] != EBML_HEADER:
            return None
        f.seek(0)
        while f.tell() < size_total:
            eid, _n, _u = _vint(f, True)
            if eid is None:
                break
            size, _n, unknown = _vint(f, False)
            if size is None:
                break
            start = f.tell()
            if eid in _MASTERS:
                if eid == TRACK_ENTRY:
                    entry = {}
                continue                       # step in (unknown sizes are fine)
            if unknown:
                break                          # an unknown-size non-master: can't go on
            if eid in (SIMPLE_BLOCK, BLOCK):
                track, _ln, _x = _vint(f, False)
                rel = struct.unpack(">h", f.read(2))[0]
                blocks.append((track, cluster_tc + rel))
            elif eid in (TIMECODE_SCALE, CLUSTER_TIMECODE, TRACK_NUMBER, TRACK_TYPE):
                v = _uint(f.read(size))
                if eid == TIMECODE_SCALE:
                    scale_ns = v
                elif eid == CLUSTER_TIMECODE:
                    cluster_tc = v
                elif entry is not None:
                    entry["num" if eid == TRACK_NUMBER else "type"] = v
                    if "num" in entry and "type" in entry:
                        tracks[entry["num"]] = entry["type"]
            f.seek(start + size)
    video = [n for n, t in tracks.items() if t == 1]
    if not video:
        # no Tracks seen (shouldn't happen): assume the busiest track is the video
        counts = {}
        for t, _ in blocks:
            counts[t] = counts.get(t, 0) + 1
        if not counts:
            return None
        video = [max(counts, key=counts.get)]
    ts = sorted(tc for t, tc in blocks if t == video[0])
    return [round(tc * scale_ns / 1e9, 6) for tc in ts] if ts else None


def frame_times(path, fallback=None):
    """Frame times of any clip: WebM, fragmented MP4, else fallback(path) (server.frame_times for mov/mp4)."""
    path = Path(path)
    if path.suffix.lower() in (".webm", ".mkv"):
        return webm_frame_times(path)
    ft = mp4_fragment_times(path)
    if ft:
        return ft
    return fallback(path) if fallback else None
