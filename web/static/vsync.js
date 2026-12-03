/* Swing Lab: automatic video events (takeaway, top, impact) from a face-on slow-motion clip,
 * and the clip's sync to the sensor.
 *
 * Runs in the browser: the <video> element decodes the clip (iPhone HEVC plays in Safari and in
 * Chrome on a Mac), frames are drawn small onto a canvas and analysed here. No libraries.
 * Each analysed frame is timed by the browser's own timestamp of that frame; the server's frame table
 * (/api/video_frames) says which frames exist and the clip's frame rate. Clips that drop frames
 * stay on real time. Exposed as window.VSync.
 *
 * Method (tuned on the 18 hand-picked face-on clips of 2026-11-11/12; see web/README.md):
 *  1. Coarse pass (whole clip, 96 px wide, about every 4th frame): image motion per 25 ms.
 *  2. Rough sync: slide the sensor's rotation-rate curve (square-rooted; 1.9 s and 2.4 s before the
 *     peak, scores averaged) along the video motion curve and keep the best correlation. This only picks *where* in the clip the swing is
 *     (±80 ms on the test clips); every event below is then measured from the video alone.
 *  3. Dense passes (every frame, 160 px) around takeaway, top and impact.
 *     Address frame = median of the still frames before takeaway. Club region = lower-half pixels
 *     that differ from address both at the top and early in the backswing (club + hands left).
 *     - Impact: the clubhead's sweep through the bottom 30 % of the club region: centre of the
 *       sharpest spike in frame-to-frame change (running median removed), within ±130 ms of the
 *       rough sync.
 *     - Takeaway: the bottom 20 % of the club region (clubhead end) starts to differ from address
 *       for good: last rise above baseline + max(5 noise sd, 1.5 % of the pixels).
 *     - Top: the slowest stretch of everything above the hands' address height (25 ms motion,
 *       smoothed 50 ms): weighted middle of the dip below min + 20 % of the range.
 */
"use strict";
(function () {
  const VERSION = "auto-1 (2026-11-12)";
  const COARSE_W = 96, DENSE_W = 160;

  // ---------------------------------------------------------------- decoding
  function loadVideo(url) {
    const v = document.createElement("video");
    v.muted = true; v.playsInline = true; v.preload = "auto"; v.src = url;
    return new Promise((res, rej) => {
      v.onloadeddata = () => res(v);
      v.onerror = () => rej(new Error("this browser cannot decode the video" + (v.error && v.error.message ? ` (${v.error.message})` : "") + ". Safari plays iPhone HEVC clips."));
    });
  }

  function containerFps(ft) {
    const d = []; for (let i = 1; i < ft.length; i++) d.push(ft[i] - ft[i - 1]);
    d.sort((a, b) => a - b);
    return 1 / d[d.length >> 1];
  }

  /** Seeks and waits for the frame to be shown; returns the browser's own timestamp of that frame
   *  (s), or null if no new frame was shown. */
  function seekFrame(v, t) {
    return new Promise((res) => {
      let done = false;
      const finish = (mt) => { if (!done) { done = true; clearTimeout(guard); res(mt); } };
      const guard = setTimeout(() => finish(null), 1500);
      v.requestVideoFrameCallback((now, md) => finish(md.mediaTime));
      v.currentTime = t;
    });
  }

  /** Plays media time t0..t1 (s) and calls grab(mediaTime) for every presented frame, then seeks
   *  to the frames playback skipped (a hidden or busy page shows fewer): all of them with `all`,
   *  else one in every 4. Frames are timed by the browser's own timestamps (md.mediaTime), never by
   *  index: the browser's timeline can sit a few ms (and around dropped frames, a frame) off the
   *  file's table, and a frame labelled with its neighbour's time would put a spike in the wrong place. */
  async function sweep(v, ft, t0, t1, rate, grab, all, onProgress) {
    const have = new Set(), got = [];
    const key = (mt) => Math.round(mt * 1e5);
    const take = (mt) => {
      if (mt == null || mt < t0 - 1e-4 || mt > t1 + 1e-4 || have.has(key(mt))) return;
      have.add(key(mt)); got.push(mt); grab(mt);
    };
    take(await seekFrame(v, t0));
    if (t1 > t0) {
      v.playbackRate = rate;
      await new Promise((res) => {
        let done = false;
        const finish = () => { if (!done) { done = true; v.pause(); clearTimeout(guard); res(); } };
        const guard = setTimeout(finish, ((t1 - t0) / rate + 5) * 1000);
        const cb = (now, md) => {
          if (done) return;
          take(md.mediaTime);
          onProgress && onProgress(Math.min(1, (md.mediaTime - t0) / (t1 - t0)));
          if (md.mediaTime >= t1 || v.ended) finish(); else v.requestVideoFrameCallback(cb);
        };
        v.requestVideoFrameCallback(cb);
        v.onended = finish;
        v.play().catch(finish);
      });
    }
    // where the browser's timeline sits against the file's table
    const near = (t) => { let lo = 0, hi = ft.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (ft[m] <= t) lo = m; else hi = m; } return t - ft[lo] < ft[hi] - t ? lo : hi; };
    const off = got.length ? median(got.map((mt) => mt - ft[near(mt)])) : 0;
    const sorted = () => got.slice().sort((x, y) => x - y);
    const step = all ? 1 : 4;
    let list = sorted();
    const haveNear = (e, tol) => { let lo = 0, hi = list.length - 1; while (lo <= hi) { const m = (lo + hi) >> 1; if (list[m] < e - tol) lo = m + 1; else if (list[m] > e + tol) hi = m - 1; else return true; } return false; };
    for (let i = near(t0); i < ft.length && ft[i] <= t1 + 1e-4; i += step) {
      const dtn = (i + 1 < ft.length ? ft[i + 1] : ft[i] + 0.004) - ft[i];
      const span = all ? 0.35 * dtn : (ft[Math.min(ft.length - 1, i + step)] - ft[i]);
      if (haveNear(ft[i] + off + (all ? 0 : span / 2), all ? span : span / 2 + 1e-4)) continue;
      take(await seekFrame(v, ft[i] + off + 0.3 * dtn));
      list = sorted();
    }
  }

  function grabber(v, W) {
    const H = Math.round(W * v.videoHeight / v.videoWidth);
    const c = document.createElement("canvas"); c.width = W; c.height = H;
    const g = c.getContext("2d", { willReadFrequently: true });
    const frames = new Map();
    const grab = (t) => {
      g.drawImage(v, 0, 0, W, H);
      const d = g.getImageData(0, 0, W, H).data, out = new Uint8Array(W * H);
      for (let p = 0, j = 0; j < out.length; p += 4, j++) out[j] = (77 * d[p] + 150 * d[p + 1] + 29 * d[p + 2]) >> 8;
      frames.set(t, out);
    };
    return { W, H, frames, grab };
  }

  // ---------------------------------------------------------------- image maths
  const median = (xs) => { const a = xs.slice().sort((p, q) => p - q); return a.length ? (a.length % 2 ? a[a.length >> 1] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : null; };

  /** % of (masked) pixels that changed between frames a and b, after removing a frame-wide
   *  brightness change (dusk clips flicker) and above the frame's own noise level. */
  function changed(a, b, minThr, mask) {
    const n = a.length; let sa = 0, sb = 0;
    for (let q = 0; q < n; q++) { sa += a[q]; sb += b[q]; }
    const gain = sa > 0 ? sb / sa : 1;
    const smp = []; for (let q = 0; q < n; q += 7) smp.push(Math.abs(b[q] - a[q] * gain));
    smp.sort((x, y) => x - y);
    const thr = Math.max(minThr, smp[smp.length >> 1] * 4);
    let c = 0, tot = 0;
    for (let q = 0; q < n; q++) {
      if (mask && !mask[q]) continue;
      tot++;
      if (Math.abs(b[q] - a[q] * gain) > thr) c++;
    }
    return c / Math.max(1, tot) * 100;
  }
  function absDiff(a, b) {
    const n = a.length; let sa = 0, sb = 0;
    for (let q = 0; q < n; q++) { sa += a[q]; sb += b[q]; }
    const gain = sa > 0 ? sb / sa : 1, d = new Float32Array(n);
    for (let q = 0; q < n; q++) d[q] = Math.abs(b[q] - a[q] * gain);
    return d;
  }
  function medianFrame(Fs) {
    const n = Fs[0].length, out = new Uint8Array(n), buf = new Array(Fs.length);
    for (let q = 0; q < n; q++) { for (let i = 0; i < Fs.length; i++) buf[i] = Fs[i][q]; buf.sort((a, b) => a - b); out[q] = buf[buf.length >> 1]; }
    return out;
  }
  function smooth(T, y, win) {
    return T.map((t, k) => {
      let s = 0, n = 0;
      for (let q = k; q >= 0 && T[q] >= t - win / 2; q--) if (y[q] != null) { s += y[q]; n++; }
      for (let q = k + 1; q < T.length && T[q] <= t + win / 2; q++) if (y[q] != null) { s += y[q]; n++; }
      return n ? s / n : null;
    });
  }
  function interp(T, y, t) {
    let lo = 0, hi = T.length - 1;
    if (t < T[0] || t > T[hi]) return null;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= t) lo = m; else hi = m; }
    if (y[lo] == null || y[hi] == null) return y[lo] != null ? y[lo] : y[hi];
    return y[lo] + (y[hi] - y[lo]) * (t - T[lo]) / ((T[hi] - T[lo]) || 1);
  }
  const nearK = (T, ms) => { let lo = 0, hi = T.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T[m] <= ms) lo = m; else hi = m; } return Math.abs(T[lo] - ms) <= Math.abs(T[hi] - ms) ? lo : hi; };
  /** time where y last rises through lvl (going back from the end) */
  function lastRise(T, y, lvl) {
    let k = y.length - 1;
    while (k > 0 && y[k - 1] > lvl) k--;
    return k > 0 ? T[k - 1] + (lvl - y[k - 1]) / ((y[k] - y[k - 1]) || 1) * (T[k] - T[k - 1]) : T[0];
  }
  /** motion: % changed per `lag` ms, at the middle of each frame pair */
  function motion(T, F, lag, minThr, mask) {
    const out = [], tm = [];
    let j = 0;
    for (let k = 1; k < T.length; k++) {
      while (j + 1 < k && T[j + 1] <= T[k] - lag) j++;
      const dt = T[k] - T[j];
      if (dt < lag * 0.5) continue;
      out.push(changed(F[j], F[k], minThr, mask) * lag / dt);
      tm.push((T[k] + T[j]) / 2);
    }
    return { T: tm, y: out };
  }
  /** Rough sync: slide sqrt(sensor rate) along the video motion curve and score each lag by the
   *  Pearson r over two sensor windows, 1.9 s and 2.4 s before the peak (the longer one includes the
   *  still address, so a stretch of the clip that moves while the club was still scores badly; the
   *  shorter one keeps clips that start late). Returns the best lag (video ms − sensor ms). */
  function roughSync(mT, mY, sen, opts = {}) {
    const pres = opts.pres || [1900, 2400], post = opts.post ?? 200, minCover = opts.minCover ?? 0.6;
    const wins = pres.map((pre) => {
      const s = sen.pts.filter((p) => p[0] >= sen.peak - pre && p[0] <= sen.peak + post);
      return { s, sv: s.map((p) => Math.sqrt(Math.max(0, p[1]))) };
    });
    const corr = (w, L) => {
      let n = 0, sx = 0, sy = 0, sxx = 0, syy = 0, sxy = 0, need = 0, peakIn = false;
      for (let i = 0; i < w.s.length; i += 2) {
        need++;
        const y = interp(mT, mY, w.s[i][0] + L);
        if (y == null) continue;
        if (Math.abs(w.s[i][0] - sen.peak) < 10) peakIn = true;
        const x = w.sv[i]; n++; sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y;
      }
      if (n < need * minCover || !peakIn) return null;      // the clip must hold the impact
      return (sxy - sx * sy / n) / Math.sqrt(Math.max(1e-9, (sxx - sx * sx / n) * (syy - sy * sy / n)));
    };
    const all = sen.pts.filter((p) => p[0] >= sen.peak - Math.max(...pres) && p[0] <= sen.peak + post);
    const xc = [];
    let L0 = mT[0] - all[all.length - 1][0], L1 = mT[mT.length - 1] - all[0][0];
    // live clips (2026-11-23): the clocks already place the swing roughly; search only near there
    if (opts.prior && isFinite(opts.prior.L)) {
      L0 = Math.max(L0, opts.prior.L - (opts.prior.win || 400));
      L1 = Math.min(L1, opts.prior.L + (opts.prior.win || 400));
    }
    for (let L = L0; L <= L1; L += 5) {
      const rs = wins.map((w) => corr(w, L));
      if (rs.some((r) => r == null)) continue;
      xc.push([L, rs.reduce((a, b) => a + b, 0) / rs.length]);
    }
    if (!xc.length) return null;
    const best = xc.reduce((a, b) => (b[1] > a[1] ? b : a));
    const second = xc.filter((p) => Math.abs(p[0] - best[0]) > 300).reduce((a, b) => (b[1] > a[1] ? b : a), [null, -1]);
    return { L: best[0], r: best[1], L2: second[0], r2: second[1], xc };
  }

  /** Coarse motion curve of a whole clip (for roughSync); also used by analyze(). */
  async function scan(v, ft, slow, onProgress) {
    const cfps = containerFps(ft);
    const co = grabber(v, COARSE_W);
    await sweep(v, ft, ft[0], ft[ft.length - 1], Math.max(0.25, Math.min(4, 4 * 60 / cfps)), co.grab, false, onProgress);
    const ci = [...co.frames.keys()].sort((a, b) => a - b);
    const cT = ci.map((t) => t * 1000 / slow), cF = ci.map((t) => co.frames.get(t));
    if (cT.length < 20) throw new Error("too few frames decoded from the clip");
    const mo = motion(cT, cF, 25, 12, null);
    return { T: mo.T, y: smooth(mo.T, mo.y, 40) };
  }

  // ---------------------------------------------------------------- the analysis
  /**
   * opts: { url, frameTimes (s), fps (capture fps, 240 for iPhone slow-mo),
   *         sensor: { pts: [[ms, dps]...], takeaway, top, peak } }  (sensor clock, ms)
   * Returns events on the video's real-time clock (ms), the sync, and curves for plotting.
   */
  async function analyze(opts, onProgress) {
    const ft = opts.frameTimes, fps = opts.fps || 240, sen = opts.sensor;
    // e.g. 240 fps shown at 60 = 4x slow; live clips (opts.slow = 1) play in real time
    const cfps = containerFps(ft), slow = opts.slow || fps / cfps;
    const real = (i) => ft[i] * 1000 / slow;                     // real ms of frame i
    const media = (ms) => ms * slow / 1000;                      // media s of real ms
    const prog = (stage, f) => onProgress && onProgress(stage, f);
    const v = await loadVideo(opts.url);
    try {
      // 1. coarse pass
      prog("Scanning the clip", 0);
      const mo = await scan(v, ft, slow, (f) => prog("Scanning the clip", f));
      const moS = mo.y;

      // 2. rough sync: video motion vs sqrt(sensor rate)
      let rs = opts.prior ? roughSync(mo.T, moS, sen, { prior: opts.prior }) : roughSync(mo.T, moS, sen);
      let priorMiss = false;
      if (opts.prior && !rs) { rs = roughSync(mo.T, moS, sen); priorMiss = !!rs; }
      if (!rs) throw new Error("the clip is shorter than the swing");
      const L = rs.L, best = [rs.L, rs.r], second = [rs.L2, rs.r2];
      const ap = { take: sen.takeaway + L, top: sen.top + L, imp: sen.peak + L };

      // 3. dense passes around the three events
      const wins = { take: [ap.take - 350, ap.take + 300], top: [ap.top - 300, ap.top + 200], imp: [ap.imp - 200, ap.imp + 150] };
      const dn = {};
      const names = { take: "Takeaway frames", top: "Top frames", imp: "Impact frames" };
      for (const key of ["take", "top", "imp"]) {
        const gr = grabber(v, DENSE_W);
        const t0 = media(Math.max(real(0), wins[key][0])), t1 = media(Math.min(real(ft.length - 1), wins[key][1]));
        await sweep(v, ft, t0, t1, Math.max(0.25, Math.min(1, 50 / cfps)), gr.grab, true, (f) => prog(names[key], f));
        const ts = [...gr.frames.keys()].sort((a, b) => a - b);
        dn[key] = { T: ts.map((t) => t * 1000 / slow), F: ts.map((t) => gr.frames.get(t)), W: gr.W, H: gr.H };
      }
      prog("Finding the events", 1);
      const { W, H } = dn.take;
      const warn = [];

      // address frame
      let ak = dn.take.T.map((t, k) => k).filter((k) => dn.take.T[k] < ap.take - 120);
      if (ak.length < 5) { warn.push("the clip starts less than ~150 ms before takeaway, so the still address reference is short"); ak = ak.length ? ak : [0, 1, 2].filter((k) => k < dn.take.F.length); }
      const A = medianFrame(ak.map((k) => dn.take.F[k]));

      // club region: lower-half pixels that differ from address at the top and early in the backswing
      const dTop = absDiff(A, dn.top.F[nearK(dn.top.T, ap.top)]), dEarly = absDiff(A, dn.take.F[dn.take.F.length - 1]);
      const rows = [], cols = [];
      for (let y = Math.floor(H * 0.4); y < H; y++) for (let x = 0; x < W; x++) {
        const q = y * W + x;
        if (dTop[q] > 30 && dEarly[q] > 30) { rows.push(y); cols.push(x); }
      }
      if (rows.length < 30) throw new Error("could not find the club against the background (is the clip face-on?)");
      rows.sort((a, b) => a - b); cols.sort((a, b) => a - b);
      const yLo = rows[Math.floor(rows.length * 0.02)], yHi = rows[Math.floor(rows.length * 0.98)], xc0 = cols[cols.length >> 1];
      const band = (frac) => {
        const M = new Uint8Array(W * H), yCut = yHi - (yHi - yLo) * frac;
        for (let y = Math.floor(yCut); y < Math.min(H, yHi + 8); y++) for (let x = Math.max(0, xc0 - W * 0.25 | 0); x < Math.min(W, xc0 + W * 0.25 | 0); x++) M[y * W + x] = 1;
        return M;
      };

      // impact: the clubhead sweeping through the bottom of the club region
      const MI = band(0.3), Di = dn.imp;
      const raw = Di.F.map((Fk, k) => (k === 0 ? null : changed(Di.F[k - 1], Fk, 15, MI) / (Math.max(1000 / fps, Di.T[k] - Di.T[k - 1]) / (1000 / fps))));
      const mid = Di.T.map((t, k) => (k === 0 ? null : (t + Di.T[k - 1]) / 2));
      // the sweep is a sharp spike: subtract a running median (±25 ms) so broad motion (arms, shaft,
      // shadows passing low in the downswing) doesn't count, and look within ±130 ms of the rough sync
      const spike = raw.map((y, k) => {
        if (y == null || Math.abs(mid[k] - ap.imp) > 130) return null;
        const nb = raw.filter((z, j) => z != null && Math.abs(mid[j] - mid[k]) <= 25);
        return Math.max(0, y - median(nb));
      });
      let kb = null; spike.forEach((y, k) => { if (y != null && (kb == null || y > spike[kb])) kb = k; });
      if (kb == null) throw new Error("no frames around impact");
      let sw = 0, st = 0;
      for (let k = kb; k >= 1 && spike[k] != null && spike[k] >= spike[kb] * 0.5; k--) { sw += spike[k]; st += spike[k] * mid[k]; }
      for (let k = kb + 1; k < spike.length && spike[k] != null && spike[k] >= spike[kb] * 0.5; k++) { sw += spike[k]; st += spike[k] * mid[k]; }
      const impact = st / sw;
      const rawBase = median(raw.filter((y, k) => y != null && Math.abs(mid[k] - ap.imp) <= 130));
      if (raw[kb] < 2 * rawBase) warn.push("weak impact signal (the clubhead's sweep barely stands out)");
      if (Math.abs(mid[kb] - ap.imp) > 115) warn.push("impact is at the edge of the search window");

      // takeaway: the clubhead end starts to differ from address for good
      const MT = band(0.2), Dt = dn.take;
      const tk = Dt.F.map((Fk) => changed(A, Fk, 15, MT));
      let bm, sd;
      const bk = Dt.T.map((t, k) => k).filter((k) => Dt.T[k] < ap.take - 120);
      if (bk.length >= 5) { const b = bk.map((k) => tk[k]); bm = median(b); sd = 1.4826 * median(b.map((y) => Math.abs(y - bm))); }
      else { bm = Math.min(...tk.slice(0, 3)); sd = 0.3; }
      const takeLvl = bm + Math.max(5 * sd, 1.5);
      const takeaway = lastRise(Dt.T, tk, takeLvl);
      if (takeaway <= Dt.T[0] + 1) warn.push("takeaway is at the start of the search window");

      // top: slowest moment above the hands' address height
      const MP = new Uint8Array(W * H); for (let y = 0; y < yLo; y++) for (let x = 0; x < W; x++) MP[y * W + x] = 1;
      const tm = motion(dn.top.T, dn.top.F, 25, 20, MP);
      const tmS = smooth(tm.T, tm.y, 50);
      let kt = null;
      tmS.forEach((y, k) => { if (y != null && tm.T[k] > ap.top - 200 && tm.T[k] < ap.top + 120 && (kt == null || y < tmS[kt])) kt = k; });
      if (kt == null) throw new Error("could not find the top of the swing");
      // the club often has two slow moments around the top (arms stop, then the club sets), so take
      // the weighted middle of the whole dip: everything below min + 20 % of the window's range
      const inWin = tmS.map((y, k) => (y != null && tm.T[k] > ap.top - 200 && tm.T[k] < ap.top + 120 ? y : null)).filter((y) => y != null);
      const lvl = tmS[kt] + 0.2 * (Math.max(...inWin) - tmS[kt]);
      let a = kt, b = kt;
      while (a - 1 >= 0 && tmS[a - 1] != null && tmS[a - 1] < lvl) a--;
      while (b + 1 < tmS.length && tmS[b + 1] != null && tmS[b + 1] < lvl) b++;
      let wsum = 0, tsum = 0;
      for (let k = a; k <= b; k++) { const w = lvl - tmS[k]; wsum += w; tsum += w * tm.T[k]; }
      const top = wsum > 0 ? tsum / wsum : tm.T[kt];
      if (Math.abs(tm.T[kt] - (ap.top - 200)) < 15 || Math.abs(tm.T[kt] - (ap.top + 120)) < 15) warn.push("top is at the edge of the search window");

      if (best[1] < 0.5) warn.push(`the video's motion matches the sensor curve poorly (r ${best[1].toFixed(2)}): is this the right swing?`);
      if (second[1] > best[1] - 0.03) warn.push("another part of the clip matches the sensor almost as well: check the sync");
      if (!(takeaway < top && top < impact)) warn.push("events out of order");
      if (priorMiss) warn.push("the clocks placed the swing elsewhere in the clip than its shape does: check the clip");

      const back = top - takeaway, down = impact - top;
      return {
        version: VERSION, fps, slow, containerFps: cfps,
        takeaway_ms: takeaway, top_ms: top, impact_ms: impact,
        back, down, ratio: down > 0 ? back / down : null,
        sync: { shape_lag_ms: L, r: best[1], second_r: second[1], impact_lag_ms: impact - sen.peak },
        warnings: warn,
        debug: opts.debug ? { dn, MI, A, band } : undefined,
        curves: { motion: { T: mo.T, y: moS }, takeaway: { T: Dt.T, y: tk, lvl: takeLvl }, top: { T: tm.T, y: tmS }, impact: { T: Di.T, y: spike } },
      };
    } finally {
      v.removeAttribute("src"); v.load();
    }
  }

  window.VSync = { analyze, loadVideo, containerFps, scan, roughSync, VERSION };
})();
