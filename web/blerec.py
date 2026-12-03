"""
Swing Lab: recording over Bluetooth (the v2 board, XIAO nRF52840), the wireless twin of the
serial Recorder in server.py. Same session files: it feeds the same session_logger.Session,
through logger/ble_logger.py's protocol client (BoardClient, swing fetch + CRC + ack), unchanged.

One BleLink per session, in its own thread with an asyncio loop:
  connect (and reconnect after a drop) -> set the board's clock -> send the club's settings ->
  fetch every swing the Mac doesn't have yet -> wait for new swings / status changes / commands
  -> at the end tell the board to sleep (SLEEP 0x0C, user 2026-11-26: the program shutting
  off puts the club to sleep; the button wakes it; it stays on if it's on USB power).

Events for the Record page, Today's live view and the live cameras (same kinds as USB):
  "arming"     the board's Status went idle -> armed (button, ARM, or `a`)
  "armed"      2 s later, still armed (settle 1.5 s + still check 0.5 s)
  "arm_abort"  armed -> idle with no new swing within 1.5 s (cancel, timeout, not still)
  "swing"      a swing fetched and saved, with impact_wall_ms: the swing's impact on this Mac's
               clock, from the record's board uptime (taken when the capture ends, ~300 ms after
               impact) and a Status read pairing uptime with this Mac's clock (~ tens of ms)
  "board_id", "ble" (connection news), "error"

Club settings: grip_to_face_m (the hands to the face, used by speed (a)) = the club's length
minus how far down the grip the hands are, from Swing Lab's Settings > Clubs (typical values
until the user measures the assembled club), plus the club name.

The real radio goes through bleak (macOS asks once for Bluetooth permission for the app that
runs server.py). Tests pass connect= to use board_sim instead (web/test/test_ble_record.py).
"""
import asyncio
import threading
import time

import ble_logger as bl

ARMED_AFTER_S = 2.0          # settle 1.5 s + still check 0.5 s (swingloop)
ABORT_GRACE_S = 1.5          # armed -> idle: a swing announcement may still be on its way
RETRY_S = 3.0


class BleLink:
    kind = "ble"

    def __init__(self, sess, emit, lock, settings=None, connect=None, name=bl.DEVICE_NAME, anchors=None):
        self.sess, self.emit, self.lock = sess, emit, lock
        self.name = name
        self.settings = dict(settings or {})       # board settings to send (club, grip_to_face_m)
        self._pending_settings = bool(self.settings)
        self._connect = connect or self._connect_bleak
        self.loop = None
        self.thread = None
        self.board = None
        self.known = set()
        self.connected = False
        self.state = None
        self.offset_ms = None          # this Mac's ms - board uptime ms
        self.anchors = {} if anchors is None else anchors   # (session, swing) -> impact_wall_ms etc. (the Recorder's)
        self.slept = None              # after stop: True board asleep, False stays on (USB), None unknown
        self._armed_at = None
        self._abort_at = None
        self._armed_sent = False
        self._stop = None
        self._cmds = None
        self._sleep_on_stop = True

    # ------------------------------------------------------------ thread side
    def start(self):
        ready = threading.Event()

        def run():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            self._stop = asyncio.Event()
            self._cmds = asyncio.Queue()
            ready.set()
            try:
                self.loop.run_until_complete(self._main())
            except Exception as e:      # never take the server down
                self.emit("error", f"Bluetooth link stopped: {e}")
            finally:
                self.loop.close()

        self.thread = threading.Thread(target=run, daemon=True, name="ble-link")
        self.thread.start()
        ready.wait(5)

    def command(self, cmd, timeout=12.0):
        """Runs a board command in the link's loop: 'a' (arm, or cancel when armed), 'status'.
        Returns {"ok": bool, ...}."""
        if not self.loop or not self.thread.is_alive():
            return {"ok": False, "error": "The Bluetooth link isn't running."}
        fut = asyncio.run_coroutine_threadsafe(self._do(cmd), self.loop)
        try:
            return fut.result(timeout)
        except Exception as e:
            return {"ok": False, "error": f"No answer from the board ({e or 'timeout'})."}

    def set_club(self, settings):
        """New club during the session: its settings go to the board (now, or at the next connection)."""
        if self.loop:
            self.loop.call_soon_threadsafe(self._queue_settings, dict(settings))

    def close(self, sleep=True, timeout=12.0):
        """End of the session: tell the board to sleep (unless sleep=False), disconnect, stop."""
        self._sleep_on_stop = sleep
        if self.loop and self.thread and self.thread.is_alive():
            self.loop.call_soon_threadsafe(self._stop.set)
            self.thread.join(timeout)

    # ------------------------------------------------------------ the loop
    def _queue_settings(self, s):
        self.settings.update(s)
        self._pending_settings = True
        if self.board:
            self.board.event.set()

    async def _connect_bleak(self):
        """(transport, info text, async close) for the board in range, or None."""
        from bleak import BleakClient
        dev = await bl.find_board(self.name, timeout=6.0)
        if dev is None:
            return None
        holder = {}

        def lost(_c):
            t = holder.get("t")
            if t:
                t.connected = False
                if self.board:
                    self.loop.call_soon_threadsafe(self.board.event.set)

        c = BleakClient(dev, disconnected_callback=lost)
        await c.connect()
        t = bl.BleakTransport(c)
        holder["t"] = t
        await t.start()
        info = await t.read_info()

        async def close():
            try:
                await c.disconnect()
            except Exception:
                pass
        return t, f"{dev.name} {dev.address} {info}", close

    async def _main(self):
        first = True
        while not self._stop.is_set():
            self.emit("ble", f"Looking for the club ({self.name}) over Bluetooth…" if first
                      else "Reconnecting to the club over Bluetooth…")
            first = False
            try:
                conn = await self._connect()
            except Exception as e:      # adapter off, permission not granted, out of range...
                self.emit("ble", f"Bluetooth: {e}")
                conn = None
            if conn is None:
                try:
                    await asyncio.wait_for(self._stop.wait(), RETRY_S)
                except asyncio.TimeoutError:
                    pass
                continue
            t, info, close = conn
            try:
                await self._session(t, info)
            except (bl.Disconnected, OSError, asyncio.TimeoutError) as e:
                self.emit("ble", f"Connection lost ({e}); reconnecting…")
            except bl.BoardError as e:
                self.emit("error", f"Board: {e}")
            finally:
                self.connected = False
                await close()
        self.emit("ble", "Bluetooth link closed.", connected=False)

    async def _session(self, t, info):
        if self.board is None:
            self.board = bl.BoardClient(t, log=lambda m: self.emit("logger", m))
        else:
            self.board.attach(t)
        b = self.board
        self.connected = True
        with self.lock:
            self.sess.log_line(f"# BLE connected: {info} mtu={t.mtu}")
        self.emit("board_id", f"Bluetooth: {info}", board="v2")
        self.emit("ble", f"Connected to the club over Bluetooth (MTU {t.mtu}).", connected=True)
        await b.sync_time()
        await self._send_settings()
        await self._status()
        await self._sync()
        while not self._stop.is_set() and t.connected:
            b.event.clear()
            if b.new_swings:
                b.new_swings.clear()
                self._abort_at = None                   # the arming ended in a swing
                await self._sync()
                continue
            if self._pending_settings:
                await self._send_settings()
            self._track(b.status)
            if self._armed_at and not self._armed_sent and time.time() - self._armed_at >= ARMED_AFTER_S:
                self._armed_sent = True
                self.emit("armed", "", wall_ms=time.time() * 1000)
            if self._abort_at and time.time() >= self._abort_at:
                self._abort_at = None
                if b.status and b.status.get("flash_error"):
                    # a swing that couldn't be stored also ends in idle with no announcement: say so,
                    # and don't call it a cancelled arming (that would throw the camera's clip away)
                    self.emit("error", "The club's flash failed: the last swing wasn't stored (USB shows its report).")
                else:
                    self.emit("arm_abort", "", wall_ms=time.time() * 1000)
            waits = [asyncio.ensure_future(b.event.wait()), asyncio.ensure_future(self._stop.wait())]
            done, pending = await asyncio.wait(waits, timeout=0.25, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
        if self._stop.is_set() and t.connected:
            if self._sleep_on_stop:
                try:
                    self.slept = await b.sleep()
                    self.emit("ble", "The club goes to sleep (press its button to wake it)." if self.slept
                              else "The club stays on (it's on USB power).")
                except (bl.Disconnected, bl.BoardError, OSError, asyncio.TimeoutError):
                    self.emit("ble", "The club didn't answer; it sleeps by itself 2 min after the connection ends.")
            with self.lock:
                self.sess.log_line("# BLE session finished" + (" (board told to sleep)" if self.slept else ""))

    async def _status(self):
        st = await self.board.refresh_status()
        if st.get("uptime_ms") is not None:
            self.offset_ms = st["read_at"] * 1000 - st["uptime_ms"]
        self._track(st)
        return st

    def _track(self, st):
        """Status -> arming events (the board has no '# Hold still' lines over Bluetooth)."""
        if not st:
            return
        s = st["state"]
        if s == self.state:
            return
        prev, self.state = self.state, s
        now = time.time()
        if s == "armed" and prev in (None, "idle", "error"):
            self._armed_at, self._armed_sent, self._abort_at = now, False, None
            self.emit("arming", "", wall_ms=now * 1000)
        elif s == "idle" and prev in ("armed", "swinging"):
            self._armed_at = None
            self._abort_at = now + ABORT_GRACE_S              # unless a swing is announced meanwhile
        elif s in ("swinging", "saving"):
            self._armed_at, self._abort_at = None, None
            if s == "swinging":
                self.emit("swing_begin", "", wall_ms=now * 1000)

    async def _send_settings(self):
        if not self._pending_settings or not self.settings:
            self._pending_settings = False
            return
        self._pending_settings = False
        try:
            s = await self.board.get_settings()
            s.update(self.settings)
            s = await self.board.set_settings(s)
            self.emit("ble", f"Club settings on the board: {s['club'] or 'club'}, hands to face {s['grip_to_face_m']:.3f} m, "
                             f"stays armed {s.get('arm_timeout_s', 60)} s.")
        except bl.BoardError as e:
            self.emit("error", f"The board refused the club settings: {e}")

    async def _sync(self):
        """Every swing the board has that the Mac doesn't: fetch, save, acknowledge (ble_logger.sync_board,
        with the session lock and Swing Lab events)."""
        b = self.board
        status = await self._status()
        for sid, nbytes, acked in await b.list_swings():
            if acked or sid in self.known:
                if sid in self.known and not acked:
                    await b.ack(sid)
                continue
            self.emit("board", f"receiving swing {sid} over Bluetooth ({nbytes / 1024:.0f} KB)…")
            data = await b.fetch(sid)
            with self.lock:
                n = bl.save_swing(self.sess, data, status)
                name = self.sess.name
            self.known.add(sid)
            await b.ack(sid)
            anchor = self._anchor(name, n, data)
            self.emit("swing", "", session=name, swing=n, link="ble", **anchor)

    def _anchor(self, session, n, data):
        """impact_wall_ms on this Mac's clock: the record's uptime is taken when the capture ends;
        the capture ends (last raw row - impact) after impact."""
        out = {}
        try:
            rec = bl.sr.parse_record(data)
            with self.lock:
                row = self.sess.swings[n - 1]
            imp = float(row.get("v2_impact_ms"))                 # raw clock, ms (as read_raw_v2: t_us / 1000)
            last = rec["rows"][-1][0] / 1000 if rec["rows"] else None
            if self.offset_ms is not None and last is not None and imp >= 0:
                out["impact_wall_ms"] = self.offset_ms + rec["uptime_ms"] - (last - imp)
                out["sensor_peak_ms"] = imp
        except (TypeError, ValueError, KeyError, IndexError):
            pass
        if out:
            self.anchors[(session, n)] = out
        return out

    async def _do(self, cmd):
        b = self.board
        if not b or not self.connected:
            return {"ok": False, "error": "The club isn't connected yet (Bluetooth)."}
        if cmd == "a":
            st = await self._status()
            if st["state"] in ("armed", "swinging"):
                ok = await b.cancel()
                return {"ok": True, "did": "cancel" if ok else "nothing to cancel"}
            ok = await b.arm()
            return {"ok": ok, "did": "arm"} if ok else {"ok": False, "error": "The club can't arm now (busy or an error: see its status)."}
        if cmd == "status":
            return {"ok": True, "status": await self._status()}
        return {"ok": False, "error": f"Over Bluetooth the board takes a (arm / cancel) only, not {cmd!r}."}

    # ------------------------------------------------------------ for the Recorder
    def write(self, _b):
        raise OSError("over Bluetooth, commands go through BleLink.command")
