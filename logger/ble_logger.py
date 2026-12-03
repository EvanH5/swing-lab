#!/usr/bin/env python3
"""
Bluetooth logger for swing_lab_v2 (prototype v2.0, XIAO nRF52840): the wireless
counterpart of session_logger.py. Same session folders and files.

Live:   python3 ble_logger.py --club 7iron --notes "garage, printed head"
        python3 ble_logger.py --club 7iron --grip-to-face 0.84 --sensor-to-face 0.031,0,-0.012
        python3 ble_logger.py --scan            (lists boards in range)

When you quit (q) the board is told to go to sleep (its button wakes it); --keep-awake
leaves it on. If the connection just drops, the board sleeps by itself after 2 minutes.

The board stores every swing in its flash first. This logger connects, sets the clock,
fetches every swing the Mac doesn't have yet (oldest first), checks it (CRC), saves it,
and only then acknowledges it, so the board may reuse the space. If the connection drops
mid-swing, it reconnects and asks again only for the chunks it's missing.

While running, type (then Enter):
  :note <text>   note on the last swing        :club <name>  club for the next swings
  a              arm (same as the club button)  x            cancel arming
  s              board status                   q            finish (Ctrl+C also works)

Each session creates data/raw/YYYY-MM-DD_<club>_NN/ with the same files as
session_logger.py (session.json, serial.log, swings.csv, swing_NN.csv, raw_NN.csv), plus
the project notes' Session log section, the Swing tests rebuild and the docs/test-log.md row.
Swings come in with the time the board recorded them (column time; time_source says how
it's known: "board clock" once the Mac has set it, "board uptime" for a swing recorded
before that but since the board's last restart, "received" otherwise) and the board's
swing id (column board_swing_id).

Requires: pip3 install bleak   (live mode only; the protocol part is stdlib).
Protocol: firmware/swing_lab_v2/src/swingcore/link.h (protocol 1).
"""
import argparse
import asyncio
import datetime as dt
import struct
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import swing_record as sr  # noqa: E402

# GATT UUIDs (same as firmware/swing_lab_v2/src/hw/ble_link.h)
SERVICE_UUID = "6a4e0001-8f3b-4c2a-9d7e-5b1c2f3a4d50"
INFO_UUID = "6a4e0002-8f3b-4c2a-9d7e-5b1c2f3a4d50"
STATUS_UUID = "6a4e0003-8f3b-4c2a-9d7e-5b1c2f3a4d50"
CONTROL_UUID = "6a4e0004-8f3b-4c2a-9d7e-5b1c2f3a4d50"
DATA_UUID = "6a4e0005-8f3b-4c2a-9d7e-5b1c2f3a4d50"
DEVICE_NAME = "GPP Club"

PROTO = 1
CHUNK_HEADER = 10
PAYLOAD_MAX, PAYLOAD_MIN = 234, 54
STATES = ["idle", "armed", "swinging", "saving", "error"]
ERRORS = {1: "unknown request", 2: "bad length", 3: "unknown swing", 4: "flash error",
          5: "chunk size doesn't fit the connection"}
SETTINGS_ERRORS = ["ok", "too short", "unknown version", "grip_to_face_m outside 0.3-1.3",
                   "grip_speed_mps outside 0-15", "sensor_to_face_m outside +/-0.2",
                   "trigger_dps outside 200-1500", "club name longer than 15 bytes", "arm_timeout_s outside 10-600"]


class BoardError(RuntimeError):
    pass


class Disconnected(RuntimeError):
    pass


# ---------------------------------------------------------------- wire formats
def parse_status(b):
    ver, state, pct, flags, mv, stored, unsent, newest, dropped, temp = struct.unpack("<BBBBHHHIIh", b[:20])
    uptime, boot = struct.unpack("<II", b[20:28]) if len(b) >= 28 else (None, None)
    return {"proto": ver, "state": STATES[state] if state < len(STATES) else str(state),
            "battery_pct": None if pct == 255 else pct, "battery_mv": mv or None,
            "charging": bool(flags & 1), "low_battery": bool(flags & 2), "clock_synced": bool(flags & 4),
            "sensor_error": bool(flags & 8), "flash_error": bool(flags & 16), "store_full": bool(flags & 32),
            "stored": stored, "unsent": unsent, "newest_id": newest, "dropped": dropped,
            "temp_c": None if temp == 0x7FFF else temp / 10, "uptime_ms": uptime, "boot_id": boot,
            "read_at": time.time()}


def encode_settings(s):
    club = s.get("club", "").encode("utf-8")[:15].ljust(16, b"\0")
    off = s.get("sensor_to_face_m", (0.0, 0.0, 0.0))
    return struct.pack("<HHffffff16sHH", 1, 48, s.get("grip_to_face_m", 0.89), s.get("grip_speed_mps", 6.2),
                       *off, s.get("trigger_dps", 600.0), club, int(s.get("arm_timeout_s", 60)), 0)


def decode_settings(b):
    ver, ln, g2f, gs, ox, oy, oz, trig, club, arm_s, _ = struct.unpack("<HHffffff16sHH", b[:48])
    return {"version": ver, "grip_to_face_m": round(g2f, 4), "grip_speed_mps": round(gs, 3),
            "sensor_to_face_m": (round(ox, 4), round(oy, 4), round(oz, 4)), "trigger_dps": round(trig, 1),
            "club": club.split(b"\0")[0].decode("utf-8", "replace"),
            "arm_timeout_s": arm_s or 60}      # 0 from a board before sketch 0.5.6 = its fixed 60 s


def chunk_payload(mtu):
    """Record bytes per chunk for a connection's ATT MTU (notification = MTU - 3)."""
    return max(PAYLOAD_MIN, min(PAYLOAD_MAX, mtu - 3 - CHUNK_HEADER))


# ---------------------------------------------------------------- protocol client
class BoardClient:
    """Talks protocol 1 over any transport with:
         async write_control(bytes), async read_status() -> bytes, mtu (int), connected (bool)
       and that calls client.on_notify(channel, bytes) with channel 'status', 'control' or 'data'."""

    def __init__(self, transport, log=print):
        self.t = transport
        self.t.on_notify = self.on_notify
        self.log = log
        self.status = None
        self.new_swings = []          # ids announced by the board (event A0)
        self._resp = asyncio.Queue()
        self._partial = {}            # swing id -> (Reassembler, payload) kept across reconnects
        self._current = None
        self.event = asyncio.Event()  # set on a new swing or status change

    def attach(self, transport):
        """A new connection after a drop: keep the half-received swings."""
        self.t = transport
        self.t.on_notify = self.on_notify
        self._resp = asyncio.Queue()

    def on_notify(self, ch, data):
        data = bytes(data)
        if ch == "status":
            self.status = parse_status(data)
            self.event.set()
        elif ch == "data":
            if self._current and len(data) >= CHUNK_HEADER:
                try:
                    self._current.feed(data)
                except sr.RecordError:
                    pass               # a chunk of another swing (stale): ignore
        elif ch == "control" and data:
            if data[0] == 0xA0:
                self.new_swings.append(struct.unpack_from("<I", data, 1)[0])
                self.event.set()
            else:
                self._resp.put_nowait(data)

    async def request(self, payload, op, timeout=5.0):
        while not self._resp.empty():
            self._resp.get_nowait()
        await self.t.write_control(bytes(payload))
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0 or not self.t.connected:
                raise Disconnected(f"no answer to request {payload[0]:02x}")
            try:
                r = await asyncio.wait_for(self._resp.get(), timeout=min(left, 0.5))
            except asyncio.TimeoutError:
                continue
            if r[0] == 0xFF and r[1] == payload[0]:
                raise BoardError(f"request {payload[0]:02x}: {ERRORS.get(r[2], r[2])}")
            if r[0] == op:
                return r

    async def sync_time(self, unix=None):
        await self.request(struct.pack("<BI", 0x05, int(unix if unix is not None else time.time())), 0x85)

    async def list_swings(self):
        """[(id, bytes, acked)] oldest first."""
        await self.t.write_control(b"\x01")
        out, end = [], time.monotonic() + 5
        while True:
            if time.monotonic() > end or not self.t.connected:
                raise Disconnected("no answer to LIST")
            try:
                r = await asyncio.wait_for(self._resp.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if r[0] != 0x81:
                continue
            part, parts, k = r[1], r[2], r[3]
            for j in range(k):
                i, b, f = struct.unpack_from("<IIB", r, 4 + 9 * j)
                out.append((i, b, bool(f & 1)))
            if part + 1 >= parts:
                return out

    async def fetch(self, swing_id, rounds=6):
        """The swing's record bytes, CRC-checked. Resumes a swing interrupted by a disconnect."""
        if swing_id not in self._partial:
            self._partial[swing_id] = (sr.Reassembler(), chunk_payload(self.t.mtu))
        r, payload = self._partial[swing_id]
        if payload + 3 + CHUNK_HEADER > self.t.mtu:    # reconnected with a smaller MTU: start over
            r, payload = sr.Reassembler(), chunk_payload(self.t.mtu)
            self._partial[swing_id] = (r, payload)
        self._current = r
        try:
            for _ in range(rounds):
                if r.total is None:
                    req = struct.pack("<BIHH", 0x02, swing_id, payload, 0)
                    done = await self.request(req, 0x82, timeout=10 + 0.05 * 700)
                    total = struct.unpack_from("<H", done, 5)[0]
                    if r.total is None and total:          # nothing arrived at all: ask again
                        continue
                missing = r.missing()
                if not missing:
                    break
                for i in range(0, len(missing), 100):
                    part = missing[i:i + 100]
                    req = struct.pack(f"<BIHB{len(part)}H", 0x03, swing_id, payload, len(part), *part)
                    await self.request(req, 0x83, timeout=10 + 0.05 * len(part))
            if not r.complete():
                raise Disconnected(f"swing {swing_id}: {len(r.missing())} chunk(s) still missing")
            data = r.data()
            sr.parse_record(data)                          # raises RecordError on a bad CRC
            del self._partial[swing_id]
            return data
        except sr.RecordError:
            del self._partial[swing_id]                    # damaged: fetch it from scratch next time
            raise
        finally:
            self._current = None

    async def ack(self, swing_id):
        r = await self.request(struct.pack("<BI", 0x04, swing_id), 0x84)
        if r[5]:
            raise BoardError(f"ack of swing {swing_id}: {ERRORS.get(r[5], r[5])}")

    async def get_settings(self):
        return decode_settings((await self.request(b"\x07", 0x87))[1:])

    async def set_settings(self, s):
        r = await self.request(b"\x06" + encode_settings(s), 0x86)
        if r[1]:
            why = SETTINGS_ERRORS[r[1]] if r[1] < len(SETTINGS_ERRORS) else f"flash error {r[1]}"
            raise BoardError(f"settings refused: {why}")
        return decode_settings(r[2:])

    async def arm(self):
        return (await self.request(b"\x08", 0x88))[1] == 0

    async def cancel(self):
        return (await self.request(b"\x09", 0x89))[1] == 0

    async def sleep(self):
        """The program is closing: the board goes to sleep (True), or stays on because it's on USB
        power (False). The club's button wakes it."""
        return (await self.request(b"\x0c", 0x8C))[1] == 0

    async def erase_all(self):
        return (await self.request(b"\x0aERAS", 0x8A))[1] == 0

    async def refresh_status(self):
        self.status = parse_status(await self.t.read_status())
        return self.status


# ---------------------------------------------------------------- saving
def iso_local(unix):
    return dt.datetime.fromtimestamp(unix).astimezone().isoformat(timespec="seconds") if unix else None


def swing_time(rec, status):
    """(unix time, source) of a swing: the board's synced clock, else worked out from its
    uptime when the board hasn't restarted since the swing, else unknown (None)."""
    if rec["unix_time"]:
        return rec["unix_time"], "board clock"
    if status and status.get("boot_id") == rec["boot_id"] and status.get("uptime_ms") is not None \
            and status["uptime_ms"] >= rec["uptime_ms"]:
        return status["read_at"] - (status["uptime_ms"] - rec["uptime_ms"]) / 1000, "board uptime"
    return None, "received"


def save_swing(sess, data, status=None):
    """One fetched record into the session: summary through the same parser as USB,
    the raw rows as raw_NN.csv. Returns the session's swing number."""
    rec = sr.parse_record(data)
    for line in rec["summary"].splitlines():
        sess.feed(line)
    if not sess.swings or sess.swings[-1].get("board_swing_id") is not None:
        raise sr.RecordError("record summary had no complete SWING block")
    s = sess.swings[-1]
    s["board_swing_id"] = rec["swing_id"]
    unix, src = swing_time(rec, status)
    if unix:
        s["time"] = iso_local(unix)
    s["time_source"] = src
    sess.finish_raw(sr.raw_csv(rec).splitlines())     # also rewrites swings.csv
    return s["swing"]


async def sync_board(board, sess, known, log=print):
    """Fetches, saves and acknowledges every swing the board has that the Mac doesn't."""
    got = 0
    status = await board.refresh_status()            # uptime + boot count date unsynced swings
    for sid, nbytes, acked in await board.list_swings():
        if acked or sid in known:
            if sid in known and not acked:
                await board.ack(sid)                       # saved last time, the ack was lost
            continue
        log(f"   fetching board swing {sid} ({nbytes / 1024:.0f} KB)...")
        data = await board.fetch(sid)
        n = save_swing(sess, data, status)
        known.add(sid)
        await board.ack(sid)
        got += 1
        log(f"   board swing {sid} saved as swing {n}")
    return got


# ---------------------------------------------------------------- live (bleak)
class BleakTransport:
    def __init__(self, client):
        self.c = client
        self.on_notify = None
        self.connected = True
        self.mtu = getattr(client, "mtu_size", 23) or 23

    async def start(self):
        for uuid, ch in ((STATUS_UUID, "status"), (CONTROL_UUID, "control"), (DATA_UUID, "data")):
            await self.c.start_notify(uuid, lambda _h, d, ch=ch: self.on_notify and self.on_notify(ch, d))

    async def write_control(self, b):
        await self.c.write_gatt_char(CONTROL_UUID, b, response=True)

    async def read_status(self):
        return bytes(await self.c.read_gatt_char(STATUS_UUID))

    async def read_info(self):
        return bytes(await self.c.read_gatt_char(INFO_UUID)).decode("utf-8", "replace")


def stdin_reader(loop, q):
    for line in sys.stdin:
        loop.call_soon_threadsafe(q.put_nowait, line.strip())
    loop.call_soon_threadsafe(q.put_nowait, "q")


def fmt_status(s):
    if not s:
        return "no status yet"
    batt = f"{s['battery_pct']} %" if s["battery_pct"] is not None else "?"
    if s["battery_mv"]:
        batt += f" ({s['battery_mv'] / 1000:.2f} V{', charging' if s['charging'] else ''})"
    extra = [w for w, k in (("LOW BATTERY", "low_battery"), ("SENSOR ERROR", "sensor_error"),
                            ("FLASH ERROR", "flash_error"), ("flash full: unsent swings at risk", "store_full"))
             if s[k]]
    if s["dropped"]:
        extra.append(f"{s['dropped']} unsent swing(s) were overwritten on the board")
    return (f"{s['state']}, battery {batt}, {s['stored']} swing(s) on the board ({s['unsent']} unsent)"
            + (f", {s['temp_c']:.1f} C" if s["temp_c"] is not None else "") + ("  [" + "; ".join(extra) + "]" if extra else ""))


async def find_board(name, timeout=10.0):
    from bleak import BleakScanner
    return await BleakScanner.find_device_by_filter(
        lambda d, ad: SERVICE_UUID in [u.lower() for u in (ad.service_uuids or [])] or (d.name or "").startswith(name),
        timeout=timeout)


async def scan():
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=6.0, return_adv=True)
    rows = [(d, ad) for d, ad in found.values()
            if SERVICE_UUID in [u.lower() for u in (ad.service_uuids or [])] or (d.name or "").startswith(DEVICE_NAME)]
    if not rows:
        print("No swing_lab_v2 board found. Is it switched on (blue blink every 3 s) and within a few metres?")
    for d, ad in rows:
        print(f"{d.name or '?':20s} {d.address}  RSSI {ad.rssi} dBm")


async def run_live(sess, args, settings):
    from bleak import BleakClient
    loop = asyncio.get_running_loop()
    cmds = asyncio.Queue()
    threading.Thread(target=stdin_reader, args=(loop, cmds), daemon=True).start()
    known = set()
    board = None
    print(f"Session {sess.name} - looking for the board ({args.name}). Type q to finish.")
    while True:
        dev = await find_board(args.name)
        if dev is None:
            print("   board not found - is it on and in range? Trying again...")
            if not cmds.empty() and (await cmds.get()) == "q":
                return
            continue
        lost = asyncio.Event()
        try:
            async with BleakClient(dev, disconnected_callback=lambda _c: lost.set()) as c:
                t = BleakTransport(c)
                await t.start()
                if board is None:
                    board = BoardClient(t)
                else:
                    board.attach(t)
                info = await t.read_info()
                sess.log_line(f"# BLE connected: {dev.name} {dev.address} mtu={t.mtu} {info}")
                print(f"   connected to {dev.name} ({info}), MTU {t.mtu}")
                await board.sync_time()
                if settings:
                    s = await board.get_settings()
                    s.update(settings)
                    s = await board.set_settings(s)
                    print(f"   board settings: {s}")
                    settings = None                         # once per session
                print("   " + fmt_status(await board.refresh_status()))
                n = await sync_board(board, sess, known)
                if n:
                    print(f"   {n} stored swing(s) fetched")
                while not lost.is_set():
                    board.event.clear()
                    if board.new_swings:
                        board.new_swings.clear()
                        await sync_board(board, sess, known)
                        continue
                    waiter = asyncio.ensure_future(board.event.wait())
                    getter = asyncio.ensure_future(cmds.get())
                    lostw = asyncio.ensure_future(lost.wait())
                    done, pending = await asyncio.wait({waiter, getter, lostw}, return_when=asyncio.FIRST_COMPLETED)
                    for p in pending:
                        p.cancel()
                    if getter in done:
                        cmd = getter.result()
                        sess.log_line(">> " + cmd)
                        if cmd == "q":
                            if not args.keep_awake:      # the program shuts off -> the board sleeps (user, 2026-11-26)
                                try:
                                    slept = await board.sleep()
                                    print("   board goes to sleep (press the club's button to wake it)" if slept
                                          else "   board stays on (it's on USB power)")
                                except (Disconnected, OSError, asyncio.TimeoutError, BoardError):
                                    pass                 # it sleeps by itself 2 min after the connection ends
                            return
                        if sess.command(cmd):
                            continue
                        if cmd == "a":
                            print("   armed" if await board.arm() else "   can't arm now (see status)")
                        elif cmd == "x":
                            print("   cancelled" if await board.cancel() else "   wasn't armed")
                        elif cmd == "s":
                            print("   " + fmt_status(await board.refresh_status()))
                        elif cmd:
                            print("   not a command - use :note <text>, :club <name>, a, x, s or q")
                    if board.status and (board.status["low_battery"] or board.status["dropped"]):
                        pass   # shown with s; the status line is printed on request to keep the log quiet
        except (Disconnected, OSError, asyncio.TimeoutError) as e:
            print(f"   connection lost ({e}); reconnecting...")
        except BoardError as e:
            print(f"   ! board: {e}")
        print("   disconnected - reconnecting (q to finish)")


def parse_settings_args(a):
    s = {}
    if a.grip_to_face is not None:
        s["grip_to_face_m"] = a.grip_to_face
    if a.grip_speed is not None:
        s["grip_speed_mps"] = a.grip_speed
    if a.sensor_to_face:
        s["sensor_to_face_m"] = tuple(float(x) for x in a.sensor_to_face.split(","))
    if a.trigger is not None:
        s["trigger_dps"] = a.trigger
    if a.arm_timeout is not None:
        s["arm_timeout_s"] = a.arm_timeout
    if s or a.club != "club":
        s["club"] = a.club
    return s


def main():
    import session_logger as sl
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scan", action="store_true", help="list boards in range and exit")
    ap.add_argument("--name", default=DEVICE_NAME, help="board name prefix (default: GPP Club)")
    ap.add_argument("--club", default="club", help="club in use, e.g. 7iron (session name, and the board's setting)")
    ap.add_argument("--notes", default="", help="setup notes: mounting, location, balls...")
    ap.add_argument("--grip-to-face", type=float, help="board setting: hands to face centre (m)")
    ap.add_argument("--grip-speed", type=float, help="board setting: grip speed at impact (m/s)")
    ap.add_argument("--sensor-to-face", help="board setting: face centre minus sensor, sensor axes (m), x,y,z")
    ap.add_argument("--trigger", type=float, help="board setting: downswing trigger (dps)")
    ap.add_argument("--arm-timeout", type=int, help="board setting: seconds armed without a swing before it disarms "
                                                     "(10-600, default 60)")
    ap.add_argument("--keep-awake", action="store_true",
                    help="don't put the board to sleep when this logger quits (it then sleeps after 10 min idle)")
    ap.add_argument("--vault", type=Path, default=sl.DEFAULT_VAULT, help="project notes folder (optional)")
    ap.add_argument("--no-vault", action="store_true")
    ap.add_argument("--no-test-log", action="store_true")
    a = ap.parse_args()
    try:
        import bleak  # noqa: F401
    except ImportError:
        print("bleak isn't installed. Run:  pip3 install bleak")
        sys.exit(1)
    if a.scan:
        asyncio.run(scan())
        return
    vault = None if a.no_vault else a.vault
    if vault and not vault.is_dir():
        print(f"! Vault not found at {vault} - no notes entry will be written (use --vault PATH).")
        vault = None
    sess = sl.Session(a.club, a.notes, "ble", a.name, vault, not a.no_test_log)
    try:
        asyncio.run(run_live(sess, a, parse_settings_args(a)))
    except KeyboardInterrupt:
        pass
    finally:
        sess.close()


if __name__ == "__main__":
    main()
