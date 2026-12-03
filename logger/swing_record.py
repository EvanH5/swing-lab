#!/usr/bin/env python3
"""swing_lab_v2 stored swing records and their Bluetooth chunks (protocol version 1).

The board stores every swing as one record in flash first, then sends it over
Bluetooth in numbered chunks; the Mac reassembles them, asks again for any chunk
that's missing, checks the CRC, and only then acknowledges the swing (the board keeps
it until then). Format: firmware/swing_lab_v2/src/swingcore/record.h.

    rec = parse_record(data)          -> dict: header, summary (USB report text), rows
    raw_csv(rec)                      -> the v2 raw swing CSV text (same as raw_NN.csv)
    r = Reassembler(); r.feed(chunk)  -> r.missing(), r.complete(), r.data()

Stdlib only.
"""
import struct
import zlib

MAGIC = b"GPS2"
CHUNK_HEADER = 10


class RecordError(ValueError):
    pass


def parse_record(data):
    if len(data) < 68 or data[:4] != MAGIC:
        raise RecordError("not a swing record")
    fmt, hsize, swing_id, unix_time, rows, slen = struct.unpack_from("<HHIIII", data, 4)
    if fmt != 1:
        raise RecordError(f"record format {fmt} not supported")
    odr, gyro_mdps, xl_mg, hg_mg = struct.unpack_from("<ffff", data, 24)
    temp_raw, flags, uptime_ms, boot_id = struct.unpack_from("<hHII", data, 40)
    need = hsize + slen + 20 * rows + 4
    if len(data) != need:
        raise RecordError(f"record is {len(data)} bytes, header says {need}")
    crc = struct.unpack_from("<I", data, need - 4)[0]
    if zlib.crc32(data[:need - 4]) & 0xFFFFFFFF != crc:
        raise RecordError("CRC mismatch")
    summary = data[hsize:hsize + slen].decode("utf-8")
    out, t, p = [], 0, hsize + slen
    for i in range(rows):
        v = struct.unpack_from("<H9h", data, p)
        t = t + v[0] if i else 0
        out.append((t, *v[1:]))
        p += 20
    return {"swing_id": swing_id, "unix_time": unix_time, "odr_hz": odr, "gyro_mdps_per_lsb": gyro_mdps,
            "xl_mg_per_lsb": xl_mg, "hg_mg_per_lsb": hg_mg, "temp_raw": temp_raw,
            "uptime_ms": uptime_ms, "boot_id": boot_id, "ball": bool(flags & 1), "capture_short": bool(flags & 2), "tempo_ok": bool(flags & 4),
            "summary": summary, "rows": out}


def raw_csv(rec):
    """The v2 raw swing CSV (vault Data dictionary), as the USB RAW block gives it."""
    lines = [f"# odr_hz={rec['odr_hz']:g} gyro_mdps_per_lsb={rec['gyro_mdps_per_lsb']:.3f} "
             f"xl_mg_per_lsb={rec['xl_mg_per_lsb']:.4f} hg_mg_per_lsb={rec['hg_mg_per_lsb']:.4f} "
             "temp_lsb_per_c=256 temp_offset_c=25",
             "t_us,gx,gy,gz,ax,ay,az,hx,hy,hz,temp"]
    lines += [",".join(map(str, (*r, rec["temp_raw"]))) for r in rec["rows"]]
    return "\n".join(lines) + "\n"


class Reassembler:
    """Collects the chunks of one record; chunks may arrive out of order or twice."""

    def __init__(self):
        self.swing_id = None
        self.total = None
        self.parts = {}

    def feed(self, chunk):
        if len(chunk) < CHUNK_HEADER or chunk[0] != 1:
            raise RecordError("not a record chunk")
        proto, swing_id, seq, total = struct.unpack_from("<BIHH", chunk, 1)
        if proto != 1:
            raise RecordError(f"protocol {proto} not supported")
        if self.swing_id is None:
            self.swing_id, self.total = swing_id, total
        elif swing_id != self.swing_id:
            raise RecordError(f"chunk of swing {swing_id} while receiving {self.swing_id}")
        self.parts[seq] = bytes(chunk[CHUNK_HEADER:])

    def missing(self):
        return [] if self.total is None else [i for i in range(self.total) if i not in self.parts]

    def complete(self):
        return self.total is not None and not self.missing()

    def data(self):
        if not self.complete():
            raise RecordError(f"{len(self.missing())} chunk(s) missing")
        return b"".join(self.parts[i] for i in range(self.total))


def read_chunk_file(path):
    """Host tests: chunks stored as [u16 length][chunk] (v2_cli --chunks)."""
    data, out, p = open(path, "rb").read(), [], 0
    while p + 2 <= len(data):
        n = struct.unpack_from("<H", data, p)[0]
        out.append(data[p + 2:p + 2 + n])
        p += 2 + n
    return out
