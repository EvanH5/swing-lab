#!/usr/bin/env python3
"""
Raw data logger for swing_lab.ino (raw stream mode).

Usage:   python stream_logger.py COM3 swing01.csv        (Windows)
         python stream_logger.py /dev/ttyACM0 swing01.csv (Linux/Mac)

Requires: pip install pyserial
Close the Arduino Serial Monitor first. Press Ctrl+C to stop.
Tip: press the arm button on the club at address - the "btn" column marks it.
"""
import struct
import sys
import time

PKT = 18          # sync, flags, counter(2), 14 bytes of MPU6050 data
SYNC = 0xA5
BAUD = 250000     # must match Serial.begin() in the sketch


def extract_packets(buf):
    """Pull complete packets out of buf (a bytearray). Returns a list of
    (counter, button, ax, ay, az, temp, gx, gy, gz) tuples; consumed bytes
    are removed from buf. A packet is only accepted when the next packet
    also starts with the sync byte, which makes it robust to 0xA5 showing
    up inside the data."""
    packets = []
    while True:
        i = buf.find(bytes([SYNC]))
        if i < 0:
            buf.clear()
            break
        if i > 0:
            del buf[:i]
        if len(buf) < PKT + 1:
            break
        if buf[PKT] != SYNC:
            del buf[0]
            continue
        p = bytes(buf[:PKT])
        del buf[:PKT]
        counter = p[2] | (p[3] << 8)
        vals = struct.unpack(">7h", p[4:18])
        packets.append((counter, p[1] & 1) + vals)
    return packets


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    import serial  # imported here so the parser can be tested without pyserial

    port, outfile = sys.argv[1], sys.argv[2]
    ser = serial.Serial(port, BAUD, timeout=0.05)
    time.sleep(2.0)            # the Uno resets when the port opens
    ser.reset_input_buffer()
    ser.write(b"r")            # start raw streaming

    buf = bytearray()
    wraps, last = 0, None
    rows = 0
    t0 = time.time()
    with open(outfile, "w") as f:
        f.write("n,btn,ax,ay,az,temp,gx,gy,gz\n")
        try:
            while True:
                buf += ser.read(4096)
                for pk in extract_packets(buf):
                    c = pk[0]
                    if last is not None and c < last - 30000:
                        wraps += 1
                    last = c
                    f.write(",".join(str(v) for v in ((c + 65536 * wraps,) + pk[1:])) + "\n")
                    rows += 1
                if rows and rows % 2000 < 50:
                    print(f"\r{rows} samples", end="", flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            ser.write(b"x")
            ser.close()
    secs = time.time() - t0
    print(f"\nSaved {rows} samples to {outfile} ({secs:.1f} s)")
    print("Units: accel = raw/2048 g, gyro = raw/16.4 dps, temp = raw/340 + 36.53 C. n = sample number at 1 kHz.")


if __name__ == "__main__":
    main()
