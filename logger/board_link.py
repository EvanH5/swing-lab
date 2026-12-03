#!/usr/bin/env python3
"""
Board link for the Swing Lab recorder (web/server.py): one small interface for "a board
that sends report lines and takes one-letter commands", so the recorder doesn't care how
the board is connected.

    link = SerialLink(port)          # USB serial, as session_logger.py opens it
    if link.open(): data = link.read(512); link.write(b"x"); link.close()

kind      "usb" (later "ble": logger/ble_logger.py's BoardClient turns stored swing
          records back into report lines; not built yet)
caps      {"raw_stream", "commands"}: what the link can do (a Bluetooth link has no
          1 kHz raw stream)

BoardDetector tells v1 (Uno + MPU-6050, swing_lab.ino) from v2 (XIAO nRF52840 +
LSM6DSV320X, swing_lab_v2) from the lines the board sends anyway; nothing extra is ever
sent to the board:
  - "WHO_AM_I=0x68" -> v1, "WHO_AM_I=0x73" -> v2 (both sketches print it at boot; the Uno
    resets when the port opens, so v1 always does)
  - "# fw: swing_lab_v2..." in a report -> v2
  - nothing within 3 s of opening -> probably v2 (the XIAO's native USB doesn't reset when
    the port opens, so it may stay quiet), shown as "not identified yet"
Stdlib, plus pyserial for SerialLink.
"""
import time

import session_logger


class BoardLink:
    kind = "?"
    caps = frozenset()

    def __init__(self, name):
        self.name = name

    def open(self):
        raise NotImplementedError

    def read(self, n=512):
        raise NotImplementedError

    def write(self, data):
        raise NotImplementedError

    def reset_input(self):
        pass

    def close(self):
        pass


class SerialLink(BoardLink):
    """USB serial at session_logger.BAUD. open() is session_logger.open_port (same messages,
    the same 2 s wait for the Uno's reset); returns False if the port can't be opened."""
    kind = "usb"
    caps = frozenset({"raw_stream", "commands"})

    def __init__(self, port, timeout=0.1):
        super().__init__(port)
        self.port, self.timeout, self.ser = port, timeout, None

    def open(self):
        self.ser = session_logger.open_port(self.port)
        if self.ser is not None and self.timeout != 0.1:
            self.ser.timeout = self.timeout
        return self.ser is not None

    def read(self, n=512):
        return self.ser.read(n)

    def write(self, data):
        self.ser.write(data)

    def reset_input(self):
        self.ser.reset_input_buffer()

    def close(self):
        if self.ser is not None:
            try:
                self.ser.close()
            finally:
                self.ser = None


class BoardDetector:
    QUIET_S = 3.0

    def __init__(self):
        self.t0 = time.time()
        self.board, self.how = None, "not identified yet"

    def feed(self, line):
        """Returns True when the line changed what we know."""
        b = how = None
        if "WHO_AM_I=0x68" in line:
            b, how = "v1", "WHO_AM_I 0x68 (MPU-6050)"
        elif "WHO_AM_I=0x73" in line:
            b, how = "v2", "WHO_AM_I 0x73 (LSM6DSV320X)"
        elif line.startswith("# fw: swing_lab_v2") or line.startswith("# swing_lab_v2"):
            b, how = "v2", "firmware swing_lab_v2"
        if b and (b, how) != (self.board, self.how):
            self.board, self.how = b, how
            return True
        return False

    def tick(self):
        """Call now and then: after 3 quiet seconds the board is probably a v2 (no reset on open)."""
        if self.board is None and time.time() - self.t0 > self.QUIET_S:
            self.board, self.how = "v2?", "quiet after opening (a v1 Uno prints WHO_AM_I at reset): probably v2, not identified yet"
            return True
        return False
