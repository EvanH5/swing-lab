#!/usr/bin/env python3
"""
Session logger for swing_lab.ino (v1) and swing_lab_v2 (swing mode + static tests).

Live:    python3 session_logger.py /dev/cu.usbmodem24101 --club 7iron --notes "chip face-up, garage"
Replay:  python3 session_logger.py --replay copied_output.txt --club 7iron

While running, type (then Enter):
  :note <text>   note on the last swing        :club <name>  change club for the next swings
  n              static test (20 s, keep still) h            sketch help
  N              v2: static test, 5 min         x            v2: sensor self-test
  q              finish (Ctrl+C also works)

Each session creates:
  data/raw/YYYY-MM-DD_<club>_NN/   session.json, serial.log, swings.csv, swing_NN.csv,
                                   statics.csv, static_NN.csv, and raw_NN.csv (v2: the full raw
                                   swing from the board's RAW_BEGIN..RAW_END block)
  a new section at the top of the project notes' "Session log" note (one note for all sessions)
  an updated "Swing tests" table in the project notes (all swings, all sessions)
  a row in docs/test-log.md

Options: --notes, --no-test-log, --vault PATH, --no-vault
Requires: pip3 install pyserial   (live mode only). Close the Arduino Serial Monitor first.
"""
import argparse
import csv
import datetime as dt
import json
import queue
import re
import statistics
import sys
import threading
import time
from pathlib import Path

BAUD = 250000                       # must match Serial.begin() in swing_lab.ino
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from project_paths import PROJECT, VAULT as DEFAULT_VAULT  # noqa: E402  (data + project notes may be outside the repo)
RAW_DIR = PROJECT / "data" / "raw"
TEST_LOG = PROJECT / "docs" / "test-log.md"
LOG_NOTE = "Session log.md"          # in the project notes' Sessions/ folder
LOG_MARKER = "<!-- session_logger.py adds new sessions below this line -->"

# Canonical column order (see the project notes "Data dictionary").
SWING_COLS = [
    "swing", "time", "club", "notes", "profile_file", "raw_file", "fw",
    "cfg_dlpf", "cfg_trigger_dps", "cfg_start_dps", "cfg_bin_ms",
    "gyro_bias_dps_x", "gyro_bias_dps_y", "gyro_bias_dps_z",
    "address_accel_g_x", "address_accel_g_y", "address_accel_g_z",
    "peak_rate_dps",
    "max_abs_gyro_dps_x", "max_abs_gyro_dps_y", "max_abs_gyro_dps_z",
    "gyro_clip_samples", "accel_peak_g", "accel_clip_samples",
    "accel_first_clip_ms_before_peak", "i2c_read_failures", "timing_overruns",
    "tempo_start_ms", "tempo_top_ms", "tempo_peak_ms",
    "backswing_ms", "downswing_ms", "tempo_ratio", "tempo_note",
]
STATIC_COLS = [
    "test", "time", "windows_file", "samples",
    "gyro_mean_dps_x", "gyro_mean_dps_y", "gyro_mean_dps_z",
    "gyro_noise_std_dps_x", "gyro_noise_std_dps_y", "gyro_noise_std_dps_z",
    "accel_mean_g_x", "accel_mean_g_y", "accel_mean_g_z",
    "accel_noise_std_mg_x", "accel_noise_std_mg_y", "accel_noise_std_mg_z",
]

# Prefixes stripped in replay: our own serial.log timestamps, and the Arduino
# Serial Monitor's "12:34:56.789 -> " timestamps.
KNOWN_WHO_AM_I = {"0x68", "0x73"}    # v1 MPU-6050, v2 LSM6DSV320X
TS_PREFIX = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+\S*\s+|\d\d:\d\d:\d\d\.\d+\s*->\s?)")


def now_iso():
    return dt.datetime.now().isoformat(timespec="milliseconds")


def parse_summary_line(line, out):
    """'# key: value' -> out[key] (xyz triples become key_x/_y/_z)."""
    body = line[1:].strip()
    if body.startswith("cfg:"):
        for part in body[4:].split():
            if "=" in part:
                k, v = part.split("=", 1)
                out["cfg_" + k] = v
        return
    if body.startswith("tempo: not computed"):
        out["tempo_note"] = body.split("-", 1)[1].strip() if "-" in body else body
        return
    if ":" not in body:
        return
    key, val = body.split(":", 1)
    key = re.sub(r"\(.*?\)", "", key).strip()
    val = re.sub(r"\s*\(.*?\)\s*$", "", val.strip())   # '5  (timestamp count 21.561 us)' -> '5'
    parts = [p.strip() for p in val.split(",")]
    if len(parts) == 3:
        if key.endswith("_xyz"):
            key = key[:-4]
        for axis, p in zip("xyz", parts):
            out[f"{key}_{axis}"] = p
    else:
        out[key] = val


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def fmt(v, dec=0):
    return "" if v is None else f"{v:.{dec}f}"


def static_window_line(header, row):
    """One live line per 2 s window of a static test (v1: gyro + temp; v2: also accel and high-g)."""
    d = dict(zip(header, row))
    def trio(keys, dec):
        vals = [num(d.get(k)) for k in keys]
        return " ".join(f"{v:+.{dec}f}" if v is not None else "?" for v in vals)
    s = f"   window {d.get('window', '?'):>3}  gyro {trio(('gx_dps', 'gy_dps', 'gz_dps'), 3)} dps"
    if "ax_g" in d:
        s += f"  accel {trio(('ax_g', 'ay_g', 'az_g'), 4)} g"
    if "hx_g" in d:
        s += f"  high-g {trio(('hx_g', 'hy_g', 'hz_g'), 2)} g"
    if "temp_c" in d:
        s += f"  {d['temp_c']} C"
    return s


def static_summary_lines(rec):
    """Readable summary of a static test from its saved fields (only the ones present)."""
    def trio(key):
        vals = [rec.get(f"{key}_{a}") for a in "xyz"]
        return ", ".join(v for v in vals if v is not None) if any(vals) else None
    out = []
    for label, key, unit in (("gyro mean (bias)", "gyro_mean_dps", "dps"), ("gyro noise", "gyro_noise_std_dps", "dps"),
                             ("gyro drift", "gyro_drift_dps", "dps (last window - first)"),
                             ("accel mean", "accel_mean_g", "g"), ("accel noise", "accel_noise_std_mg", "mg"),
                             ("high-g mean", "hg_mean_g", "g"), ("high-g noise", "hg_noise_std_mg", "mg")):
        v = trio(key)
        if v:
            out.append(f"{label:<17} {v} {unit}")
    a = [num(rec.get(f"accel_mean_g_{x}")) for x in "xyz"]
    if all(v is not None for v in a):
        out.append(f"{'accel magnitude':<17} {sum(v * v for v in a) ** 0.5:.4f} g (1 g when still)")
    if rec.get("temp_start_c"):
        out.append(f"{'temperature':<17} {rec['temp_start_c']} -> {rec.get('temp_end_c', '?')} C")
    if rec.get("rate_hz"):
        out.append(f"{'sample rate':<17} {rec['rate_hz']} Hz by the board clock, {rec.get('rate_sensor_clock_hz', '?')} by the "
                   f"sensor's (freq_fine {rec.get('freq_fine', '?')})")
    timing = [f"{k.replace('_', ' ')} {rec[k]}" for k in ("fifo_overruns", "timestamp_gaps", "bus_errors") if k in rec]
    if timing:
        bad = any((num(rec[k]) or 0) > 0 for k in ("fifo_overruns", "timestamp_gaps", "bus_errors") if k in rec)
        out.append(f"{'timing':<17} {', '.join(timing)}" + ("  <-- not all 0: check" if bad else "  (all 0: good)"))
    return out


class Session:
    def __init__(self, club, notes, source, port, vault, test_log):
        self.club = club
        self.clubs = [club]
        self.notes = notes
        self.source = source
        self.port = port
        self.vault = vault
        self.test_log = test_log
        self.start = now_iso()
        self.who_am_i = None
        self.swings = []
        self.statics = []
        self.block = None          # ("swing"|"static", summary dict, rows list, in_rows flag)
        self.raw = None            # lines of a v2 RAW block being received
        self.name = self._next_name()
        self.dir = RAW_DIR / self.name
        self.dir.mkdir(parents=True, exist_ok=False)
        self.log = open(self.dir / "serial.log", "a", encoding="utf-8")
        self.write_json()

    # ---------- naming ----------
    def _next_name(self):
        date = dt.date.today().isoformat()
        safe = re.sub(r"[^A-Za-z0-9-]+", "", self.club) or "club"
        prefix = f"{date}_{safe}_"
        used = set()
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        for p in RAW_DIR.iterdir():
            used.add(p.stem.lower())   # macOS folders are case-insensitive
        if self.vault:
            log = self.vault / "Sessions" / LOG_NOTE
            if log.exists():
                used.update(x.lower() for x in re.findall(r"^## (\S+)", log.read_text(encoding="utf-8"), re.M))
        n = 1
        while f"{prefix}{n:02d}".lower() in used:
            n += 1
        return f"{prefix}{n:02d}"

    # ---------- input ----------
    def log_line(self, text, ts=None):
        self.log.write(f"{ts or now_iso()} {text}\n")
        self.log.flush()

    def command(self, cmd):
        """Typed command (':note', ':club'). Returns True if handled locally."""
        self.log_line(">> " + cmd)
        low = cmd.lower()
        if low.startswith(("note", "club")):       # forgive a missing ':' (e.g. "note: filmed")
            cmd = ":" + cmd
            low = ":" + low
        if low.startswith(":note"):
            text = cmd[5:].strip().lstrip(":").strip()
            if not self.swings:
                print("   (no swing yet - note added to the session notes)")
                self.notes = (self.notes + " | " + text).strip(" |")
                self.write_json()
            else:
                s = self.swings[-1]
                s["notes"] = (s.get("notes", "") + " | " + text).strip(" |") if s.get("notes") else text
                self.write_swings()
                print(f"   note added to swing {s['swing']}")
            return True
        if low.startswith(":club"):
            club = cmd[5:].strip().lstrip(":").strip()
            if club:
                self.club = club
                if club not in self.clubs:
                    self.clubs.append(club)
                print(f"   club is now {club}")
                self.write_json()
            return True
        return False

    def feed(self, line, ts=None):
        line = line.rstrip("\r\n")
        if not line:
            return
        self.log_line(line, ts)
        m = re.search(r"WHO_AM_I=0x([0-9A-Fa-f]+)", line)
        if m:
            self.who_am_i = "0x" + m.group(1).upper()
            if self.who_am_i not in KNOWN_WHO_AM_I:
                print(f"   ! WHO_AM_I is {self.who_am_i}, expected 0x68 (v1 MPU-6050) or 0x73 (v2 LSM6DSV320X)"
                      " - check wiring")
        # v2 raw swing block (comes after SWING_END): RAW_BEGIN swing=N rows=M format=1 .. RAW_END
        if line.startswith("RAW_BEGIN"):
            self.raw = []
            return
        if self.raw is not None:
            if line == "RAW_END":
                self.finish_raw(self.raw)
                self.raw = None
            else:
                self.raw.append(line)
            return
        if line == "SWING_BEGIN":
            self.block = ["swing", {}, [], False]
            return
        if line == "STATIC_BEGIN":
            self.block = ["static", {}, [], False]
            print(">> static test started - keep the board completely still (nobody typing or walking near the desk)")
            return
        if self.block:
            kind, summ, rows, in_rows = self.block
            if (kind == "swing" and line == "SWING_END") or (kind == "static" and line == "STATIC_END"):
                self.block = None
                (self.finish_swing if kind == "swing" else self.finish_static)(summ, rows)
                return
            if line.startswith("#"):
                if kind == "static" and (not in_rows or ":" not in line):
                    print("   board" + line[1:])       # 'Keep still for 300 s', errors, 'stopped early'
                parse_summary_line(line, summ)
            elif line.startswith("t_ms,") or line.startswith("window,"):
                self.block[2] = [line.split(",")]
                self.block[3] = True
            elif in_rows:
                rows.append(line.split(","))
                if kind == "static":
                    print(static_window_line(rows[0], rows[-1]))
            return
        if line.startswith("#"):
            print("   board" + line[1:])

    # ---------- results ----------
    def finish_raw(self, lines):
        """Saves a v2 RAW block next to the last swing as raw_NN.csv (header lines kept)."""
        if not self.swings:
            print("   ! raw block without a swing - ignored (still in serial.log)")
            return
        rec = self.swings[-1]
        fname = f"raw_{rec['swing']:02d}.csv"
        with open(self.dir / fname, "w", newline="") as f:
            f.write("\n".join(lines) + "\n")
        rec["raw_file"] = fname
        self.write_swings()
        n = sum(1 for l in lines if l[:1].isdigit())
        print(f"   raw swing saved: {fname} ({n} samples)")

    def finish_swing(self, summ, rows):
        n = len(self.swings) + 1
        fname = f"swing_{n:02d}.csv"
        with open(self.dir / fname, "w", newline="") as f:
            csv.writer(f).writerows(rows)
        rec = {"swing": n, "time": now_iso(), "club": self.club, "notes": "", "profile_file": fname}
        rec.update(summ)
        self.swings.append(rec)
        self.write_swings()
        self.write_json()
        peak = num(rec.get("peak_rate_dps"))
        msg = f">> swing {n} saved: peak {fmt(peak)} dps, "
        if rec.get("tempo_ratio"):
            msg += f"tempo {rec['tempo_ratio']} ({fmt(num(rec.get('backswing_ms')))}/{fmt(num(rec.get('downswing_ms')))} ms)"
        else:
            msg += f"tempo not found ({rec.get('tempo_note', 'unknown reason')})"
        warn = []
        if (num(rec.get("gyro_clip_samples")) or 0) > 0:
            warn.append(f"gyro clipped {rec['gyro_clip_samples']} ms")
        if (num(rec.get("accel_clip_samples")) or 0) > 0:
            warn.append(f"accel clipped {rec['accel_clip_samples']} ms")
        if (num(rec.get("i2c_read_failures")) or 0) > 0:
            warn.append(f"{rec['i2c_read_failures']} I2C failures - check wiring")
        if warn:
            msg += "  [" + ", ".join(warn) + "]"
        print(msg)

    def finish_static(self, summ, rows):
        n = len(self.statics) + 1
        fname = f"static_{n:02d}.csv"
        with open(self.dir / fname, "w", newline="") as f:
            csv.writer(f).writerows(rows)
        rec = {"test": n, "time": now_iso(), "windows_file": fname}
        rec.update(summ)
        self.statics.append(rec)
        self.write_csv("statics.csv", STATIC_COLS, self.statics)
        self.write_json()
        noise = [rec.get(f"gyro_noise_std_dps_{a}", "?") for a in "xyz"]
        print(f">> static test {n} saved: gyro noise {', '.join(noise)} dps (x, y, z)")
        for line in static_summary_lines(rec):
            print("   " + line)

    def write_csv(self, name, order, recs):
        present = {k for r in recs for k in r}
        cols = [c for c in order if c in present] + sorted(present - set(order))
        with open(self.dir / name, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(recs)

    def write_swings(self):
        self.write_csv("swings.csv", SWING_COLS, self.swings)

    def tempo_found(self):
        return sum(1 for s in self.swings if s.get("tempo_ratio"))

    def write_json(self, end=None):
        data = {
            "name": self.name, "club": self.clubs[0], "clubs": self.clubs, "notes": self.notes,
            "source": self.source, "port": self.port, "start": self.start, "end": end,
            "who_am_i": self.who_am_i,
            "counts": {"swings": len(self.swings), "static_tests": len(self.statics),
                       "tempo_found": self.tempo_found()},
        }
        (self.dir / "session.json").write_text(json.dumps(data, indent=2))

    # ---------- finishing ----------
    def stats(self):
        ratios = [num(s.get("tempo_ratio")) for s in self.swings if num(s.get("tempo_ratio"))]
        peaks = [num(s.get("peak_rate_dps")) for s in self.swings if num(s.get("peak_rate_dps"))]
        return {
            "ratios": ratios, "peaks": peaks,
            "gclip": sum(1 for s in self.swings if (num(s.get("gyro_clip_samples")) or 0) > 0),
            "aclip": sum(1 for s in self.swings if (num(s.get("accel_clip_samples")) or 0) > 0),
        }

    def close(self):
        if self.block:
            print("   ! board output ended in the middle of a report - that report was not saved")
        end = now_iso()
        self.write_json(end)
        self.log.close()
        st = self.stats()
        print(f"\nSaved {len(self.swings)} swing(s) and {len(self.statics)} static test(s) to data/raw/{self.name}/")
        if not self.swings and not self.statics:
            print("Nothing recorded, so no notes entry or test-log row was written.")
            return
        if self.vault:
            try:
                self.write_vault_note(st)
                print(f"Added to the project notes' Session log: {self.name}")
            except OSError as e:
                print(f"! Could not write the vault note ({e}). Use --vault PATH or --no-vault.")
            try:
                sys.path.insert(0, str(PROJECT / "tools"))   # notes tools live outside the repo
                import vault_tables
                vault_tables.rebuild(PROJECT, self.vault)
                print("Updated the project notes' Swing tests table")
            except Exception as e:                       # never lose a session over the summary table
                print(f"! Could not update Swing tests ({e}). Run: python3 tools/vault_tables.py")
        if self.test_log:
            try:
                self.append_test_log(st)
                print("Row added to docs/test-log.md")
            except OSError as e:
                print(f"! Could not update docs/test-log.md ({e})")

    def write_vault_note(self, st):
        """Add this session as a section at the top of the project notes' Session log note."""
        sess_dir = self.vault / "Sessions"
        sess_dir.mkdir(parents=True, exist_ok=True)
        med = lambda xs, d: fmt(statistics.median(xs), d) if xs else ""
        rng = lambda xs, d: f"{fmt(min(xs), d)}–{fmt(max(xs), d)}" if xs else "n/a"
        n = len(self.swings)
        body = [
            f"## {self.name}",
            f"**{', '.join(self.clubs)}** · {n} swings · {len(self.statics)} static test(s) · "
            f"data `data/raw/{self.name}/` · {self.source}",
            f"**Setup:** {self.notes or '(mounting, location, balls or no balls)'}", "",
        ]
        if n:
            body += [f"- Tempo: found on {self.tempo_found()}/{n}, ratio median {med(st['ratios'], 2) or 'n/a'}, "
                     f"range {rng(st['ratios'], 2)}",
                     f"- Peak rate: median {med(st['peaks'], 0) or 'n/a'} dps, range {rng(st['peaks'], 0)} dps",
                     f"- Clipping: gyro on {st['gclip']}/{n} swings, accel on {st['aclip']}/{n} swings", ""]
            # collapsed callout so long sessions don't swamp the log
            body += [f"> [!example]- Swings ({n})",
                     "> | # | Club | Peak dps | Backswing ms | Downswing ms | Ratio | Gyro clip | Accel clip | Notes |",
                     "> |---|---|---|---|---|---|---|---|---|"]
            for s in self.swings:
                ratio = s.get("tempo_ratio") or f"– ({s.get('tempo_note', '')})"
                cells = [s["swing"], s.get("club", ""), fmt(num(s.get("peak_rate_dps"))),
                         fmt(num(s.get("backswing_ms"))), fmt(num(s.get("downswing_ms"))), ratio,
                         s.get("gyro_clip_samples", ""), s.get("accel_clip_samples", ""),
                         str(s.get("notes", "")).replace("|", "/")]
                body.append("> | " + " | ".join(str(c) for c in cells) + " |")
            body.append("")
        if self.statics:
            body += [f"> [!example]- Static tests ({len(self.statics)})",
                     "> | # | Gyro mean dps (x, y, z) | Gyro noise dps (x, y, z) | Accel mean g (x, y, z) |",
                     "> |---|---|---|---|"]
            for t in self.statics:
                g = lambda k: ", ".join(t.get(f"{k}_{a}", "") for a in "xyz")
                body.append(f"> | {t['test']} | {g('gyro_mean_dps')} | {g('gyro_noise_std_dps')} | {g('accel_mean_g')} |")
            body.append("")
        body += ["**What happened:** ", "", "**Next step:** ", "", "---", ""]
        section = "\n".join(body)

        log = sess_dir / LOG_NOTE
        if log.exists():
            text = log.read_text(encoding="utf-8")
        else:
            text = ("---\ntype: index\ntags: [sessions]\n---\n# Session log\n\n"
                    "Every recorded session, newest first. Back to [[Home]] · every swing in one table: "
                    "[[Swing tests]]\n\n" + LOG_MARKER + "\n")
        if LOG_MARKER in text:
            text = text.replace(LOG_MARKER + "\n", LOG_MARKER + "\n" + section, 1)
        else:
            text = text.rstrip("\n") + "\n\n" + section
        log.write_text(text, encoding="utf-8")

    def append_test_log(self, st):
        n = len(self.swings)
        med = f"{statistics.median(st['ratios']):.2f}" if st["ratios"] else "n/a"
        what = (f"{n} swings, tempo found {self.tempo_found()}/{n}, median ratio {med}, "
                f"gyro clipped {st['gclip']}, accel clipped {st['aclip']}; {len(self.statics)} static test(s)")
        setup = (", ".join(self.clubs) + ("; " + self.notes if self.notes else "")).replace("|", "/")
        row = f"| {self.start[:10]} | swing_lab | {setup} | data/raw/{self.name}/ | {what} | |\n"
        TEST_LOG.parent.mkdir(parents=True, exist_ok=True)
        if not TEST_LOG.exists():
            TEST_LOG.write_text("# Test log\n\n| Date | Sketch / version | Setup | Raw file | What happened | Next step |\n"
                                "|---|---|---|---|---|---|\n")
        text = TEST_LOG.read_text(encoding="utf-8")
        text = text.replace("| | | | | | |\n", "")     # drop the empty starter row
        TEST_LOG.write_text(text.rstrip("\n") + "\n" + row, encoding="utf-8")


def stdin_reader(q):
    for line in sys.stdin:
        q.put(line.strip())
    q.put("q")


def port_users(port):
    """Programs that already have the port open (macOS/Linux lsof), e.g. ['Python (pid 123)']."""
    import subprocess
    try:
        out = subprocess.run(["lsof", "-F", "pc", port], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    users, pid = [], None
    for line in out.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("c") and pid:
            users.append(f"{line[1:]} (pid {pid})")
    return users


def open_port(port):
    try:
        import serial
    except ImportError:
        print("pyserial isn't installed. Run:  pip3 install pyserial")
        return None
    # Real USB boards only: a test's pretend board keeps its own end of a pseudo-terminal open.
    usb = any(k in port for k in ("usbmodem", "usbserial", "ttyACM", "ttyUSB"))
    users = port_users(port) if usb else []
    if users:
        # Two programs reading one port each get part of the data (and the logger crashes).
        print(f"{port} is already in use by: {', '.join(users)}.\n"
              "Close that first: another logger (q), a serial monitor (Ctrl-C), or another program using the port.")
        return None
    try:
        ser = serial.Serial(port, BAUD, timeout=0.1, exclusive=True)
    except serial.SerialException as e:
        print(f"Can't open {port}: {e}\nIs the Serial Monitor still open, or is the port name wrong?")
        return None
    time.sleep(2.0)                                   # the Uno resets when the port opens
    return ser


def serial_errors():
    import serial
    return (serial.SerialException, OSError)


# Single-letter commands passed to the board. v1 (Uno) knows n and h (the rest it ignores);
# v2: n/N still test 20 s / 5 min, x sensor self-test, a = arm or cancel (like the button),
# i sensor check, b battery, k stored accel calibration, l stored swings, S dry run (a synthetic
# swing through the board's whole pipeline; saved like a swing, its fw line says "dry run").
BOARD_COMMANDS = ("n", "N", "h", "x", "a", "i", "b", "k", "l", "S")


def run_live(sess, ser):
    print(f"Session {sess.name} - logging. Press the club button to arm (v2 board: or type a). Type q to finish.")
    q = queue.Queue()
    threading.Thread(target=stdin_reader, args=(q,), daemon=True).start()
    buf = b""
    try:
        while True:
            while not q.empty():
                cmd = q.get()
                if not cmd:
                    continue
                if cmd == "q":
                    return
                if sess.command(cmd):
                    continue
                if cmd == "r":
                    print("   raw stream mode isn't for this logger - use stream_logger.py")
                    continue
                if cmd not in BOARD_COMMANDS:
                    # The sketch reads every character as a command, so "note ..." would start
                    # a static test (n) and then the raw stream (r). Only single commands go through.
                    print("   not a command - use :note <text>, :club <name>, " + ", ".join(BOARD_COMMANDS) + " or q")
                    continue
                ser.write(cmd.encode() + b"\n")
            try:
                buf += ser.read(512)
            except serial_errors() as e:
                print(f"\n! Lost the board: {e}\n  (unplugged, or another program opened the port). "
                      "Saving what was recorded.")
                return
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                sess.feed(raw.decode("ascii", "replace"))
    except KeyboardInterrupt:
        pass
    finally:
        ser.close()


def run_replay(sess, path):
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = TS_PREFIX.match(raw)
        line = raw[m.end():] if m else raw
        if line.startswith(">> "):                     # commands recorded in a serial.log
            if line[3:].startswith(":"):
                sess.command(line[3:])
            continue
        sess.feed(line)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port", nargs="?", help="serial port, e.g. /dev/cu.usbmodem24101")
    ap.add_argument("--replay", metavar="FILE", help="parse saved Serial Monitor output instead of a live port")
    ap.add_argument("--club", default="club", help="club in use, e.g. 7iron (used in the session name)")
    ap.add_argument("--notes", default="", help="setup notes: mounting, location, balls...")
    ap.add_argument("--vault", type=Path, default=DEFAULT_VAULT, help="project notes folder (optional)")
    ap.add_argument("--no-vault", action="store_true", help="don't write to the project notes")
    ap.add_argument("--no-test-log", action="store_true", help="don't add a row to docs/test-log.md")
    a = ap.parse_args()
    if not a.port and not a.replay:
        ap.print_help()
        sys.exit(1)

    vault = None if a.no_vault else a.vault
    if vault and not vault.is_dir():
        print(f"! Vault not found at {vault} - no notes entry will be written (use --vault PATH).")
        vault = None
    ser = None
    if not a.replay:
        ser = open_port(a.port)
        if ser is None:
            sys.exit(1)
    sess = Session(a.club, a.notes, "replay" if a.replay else "live",
                   a.replay or a.port, vault, not a.no_test_log)
    try:
        if a.replay:
            run_replay(sess, a.replay)
        else:
            run_live(sess, ser)
    finally:
        sess.close()


if __name__ == "__main__":
    main()
