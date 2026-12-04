# swing_lab

The v1 data-collection sketch for the Uno R3 + GY-521 (the v2.0 firmware is in [`../swing_lab_v2/`](../swing_lab_v2/)).

**Status: completed proof of concept.** Used on the club, tethered to a laptop over USB, for data collection, calibration, swing tests, tempo analysis and comparison against video (prototype versions v1.0 to v1.2). It is not a complete swing measurement product: no battery, no wireless link, no enclosure. Needs the v1 hardware to run.

 Talks to the MPU-6050 registers directly (no libraries). Open `swing_lab.ino` in the Arduino IDE; it must stay in a folder named `swing_lab`.

**Modes:** swing mode (default), static test (`n`), raw 1 kHz stream (`r`).

**Swing mode:** button → 1.5 s settle (LED blinks) → 0.5 s still calibration (gyro bias + address gravity; fails if it wobbles > 10 °/s) → LED solid = armed → 1 kHz sampling.
Detection: bias removal → 3-point median → rate magnitude → EMA (α 0.5) → max per 5 ms into a 200 Hz profile. A swing triggers above 600 °/s and ends 250 ms after the peak. Tempo is found backwards from the peak (impact proxy) → top of swing (valley) → backswing → takeaway (< 20 °/s).
Reports go between `SWING_BEGIN`/`SWING_END` and `STATIC_BEGIN`/`STATIC_END`.

The Uno has 2 KB of RAM; the 2.5 s rate history (500 × uint16) uses 1 KB. Keep strings in `F()`.
