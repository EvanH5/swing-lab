// Swing player: plays the rate curve (and the video, if there is one) in sync, with scrubbing and slow motion.
import { api } from "../core/api.js";
import { videosData } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { clock, cssVar, f0, isNum, median, sg0 } from "../core/fmt.js";
import { S } from "../core/state.js";
import { legend } from "./card.js";
import { PHASES, makeChart, peakOf, phaseAt, rateAt } from "./chart.js";
import { autoAsPick } from "./video.js";

// ------------------------------------------------------------------ swing chart + player
function swingChartCfg(sw, pts, extra = {}) {
  const peak = peakOf(sw, pts);
  const rel = (t) => t - peak;
  const ymax = Math.max(400, ...pts.map((p) => p[1])) * 1.08;
  const end = pts.length ? pts[pts.length - 1][0] : 2500;
  let x0 = rel(0), x1 = rel(end);
  if (extra.xRange) { x0 = Math.min(x0, extra.xRange[0]); x1 = Math.max(x1, extra.xRange[1]); }
  const bands = [], markers = [];
  if (isNum(sw.tempo_start_ms)) {
    const b = [x0, rel(sw.tempo_start_ms), rel(sw.tempo_top_ms), rel(sw.tempo_peak_ms), x1];
    PHASES.forEach((p, i) => bands.push({ x0: b[i], x1: b[i + 1], fill: p.fill }));
    markers.push({ x: rel(sw.tempo_start_ms), label: "takeaway", color: cssVar("--back-ink") });
    markers.push({ x: rel(sw.tempo_top_ms), label: "top", color: cssVar("--ink") });
    markers.push({ x: 0, label: extra.peakLabel || "peak", color: cssVar("--down-ink") });
  } else {
    markers.push({ x: 0, label: extra.peakLabel || "peak", color: cssVar("--down-ink") });
  }
  for (const m of extra.extraMarkers || []) if (isNum(m.t)) markers.push({ x: rel(m.t), label: m.label, color: m.color || cssVar("--muted"), dash: true, row: m.row });
  if (extra.videoMarks) {
    const vm = extra.videoMarks;
    markers.push({ x: rel(vm.takeaway), label: "video takeaway", color: cssVar("--video-ink"), dash: true, row: 1 });
    markers.push({ x: rel(vm.top), label: "video top", color: cssVar("--video-ink"), dash: true, row: 2 });
  }
  return {
    height: extra.height || 300,
    x: [x0, x1], y: [0, Math.ceil(ymax / 100) * 100],
    series: [{ pts: pts.map(([t, v]) => [rel(t), v]), color: cssVar("--curve"), width: 2 }],
    bands, markers,
    xLabel: extra.xLabel || "ms from peak (impact proxy)", yLabel: "rotation rate °/s",
    xFmt: (v) => (v > 0 ? "+" : "") + f0(v),
  };
}

/** Player: drives the cursor (and the video, if there is one) on the sensor clock (ms, sketch time). */
class Player {
  constructor({ pts, sw, video, pick, frameTimes, onTime }) {
    this.pts = pts; this.sw = sw; this.video = video; this.pick = pick; this.ft = frameTimes; this.onTime = onTime;
    this.peak = peakOf(sw, pts);
    this.t0 = pts.length ? pts[0][0] : 0;
    this.t1 = pts.length ? pts[pts.length - 1][0] : 2500;
    this.playing = false; this.raf = 0;
    this.stepMs = 5;
    this.subs = new Set(); this.stateSubs = new Set();   // extra listeners (media panel, thin curve, large curve)
    if (video && pick && frameTimes && frameTimes.length > 2) {
      const d = [];
      for (let i = 1; i < frameTimes.length; i++) d.push(frameTimes[i] - frameTimes[i - 1]);
      this.containerFps = 1 / median(d);
      this.slow = pick.fps / this.containerFps;      // e.g. 240 fps shown at 30 fps = 8x slow motion
      this.t0 = this.sensorOfFrame(0);
      this.t1 = this.sensorOfFrame(frameTimes.length - 1);
      this.speed = 1 / this.slow;                      // the clip's own slow motion by default
      video.addEventListener("pause", () => this.stopLoop());
      video.addEventListener("ended", () => this.stopLoop());
      video.addEventListener("seeked", () => { if (!this.playing) this.emit(this.sensorOfTime(video.currentTime)); });
    } else {
      this.video = null;
      this.speed = 0.25;
    }
    this.t = isNum(sw.tempo_start_ms) ? Math.max(this.t0, sw.tempo_start_ms - 300) : this.t0;
  }
  // Real time of a frame = its own timestamp / the clip's slow-motion factor, so clips that
  // drop frames (dusk slow-mo) stay in sync; frame index / fps would drift.
  realOfFrame(f) { return this.timeOfFrame(f) * 1000 / this.slow; }
  impactReal() { return isNum(this.pick.impact_ms) ? this.pick.impact_ms : this.realOfFrame(this.pick.impact_frame); }
  sensorOfFrame(f) { return this.peak + this.realOfFrame(f) - this.impactReal(); }
  frameOfSensor(t) { return this.frameOfTime((t - this.peak + this.impactReal()) * this.slow / 1000); }
  timeOfFrame(f) {
    const ft = this.ft, i = Math.max(0, Math.min(ft.length - 2, Math.floor(f)));
    const frac = Math.max(0, Math.min(1, f - i));
    return ft[i] + (ft[i + 1] - ft[i]) * frac;
  }
  frameOfTime(ct) {
    const ft = this.ft;
    if (ct <= ft[0]) return 0;
    let lo = 0, hi = ft.length - 1;
    if (ct >= ft[hi]) return hi;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (ft[m] <= ct) lo = m; else hi = m; }
    return lo + (ct - ft[lo]) / (ft[hi] - ft[lo]);
  }
  sensorOfTime(ct) { return this.sensorOfFrame(this.frameOfTime(ct)); }
  emit(t) {
    this.t = t;
    const f = this.video ? this.frameOfSensor(t) : null;
    if (this.onTime) this.onTime(t, f);
    for (const fn of this.subs) fn(t, f);
  }
  /** Listen to the playhead (t on the sensor clock, video frame or null). Returns an unsubscribe. */
  on(fn) { this.subs.add(fn); return () => this.subs.delete(fn); }
  /** Listen to play / pause. */
  onPlayState(fn) { this.stateSubs.add(fn); return () => this.stateSubs.delete(fn); }
  _state(on) { this.onState && this.onState(on); for (const fn of this.stateSubs) fn(on); }
  seek(t) {
    t = Math.max(this.t0, Math.min(this.t1, t));
    if (this.video) {
      // land in the middle of the frame so the browser shows the right one
      const f = this.frameOfSensor(t);
      this.video.currentTime = this.timeOfFrame(Math.round(f)) + 0.25 / this.containerFps;
    }
    this.emit(t);
  }
  setSpeed(x) {
    this.speed = x;
    if (this.video) this.video.playbackRate = Math.min(16, Math.max(0.0625, x * this.slow));
  }
  play() {
    if (this.playing) return;
    if (this.t >= this.t1 - 1) this.seek(this.t0);
    this.playing = true;
    if (this.video) {
      this.video.playbackRate = Math.min(16, Math.max(0.0625, this.speed * this.slow));
      this.video.play().catch(() => this.stopLoop());
      const loop = () => {
        if (!this.playing) return;
        this.emit(this.sensorOfTime(this.video.currentTime));
        this.raf = requestAnimationFrame(loop);
      };
      this.raf = requestAnimationFrame(loop);
    } else {
      let last = performance.now();
      const loop = (now) => {
        if (!this.playing) return;
        let t = this.t + (now - last) * this.speed;
        last = now;
        if (t >= this.t1) { t = this.t1; this.emit(t); this.stopLoop(); return; }
        this.emit(t);
        this.raf = requestAnimationFrame(loop);
      };
      this.raf = requestAnimationFrame(loop);
    }
    this._state(true);
  }
  pause() { if (this.video) this.video.pause(); this.stopLoop(); }
  stopLoop() {
    cancelAnimationFrame(this.raf);
    if (this.playing) { this.playing = false; this._state(false); }
  }
  toggle() { this.playing ? this.pause() : this.play(); }
  step(dir) {
    this.pause();
    if (this.video) this.seek(this.sensorOfFrame(Math.round(this.frameOfSensor(this.t)) + dir));
    else this.seek(Math.round(this.t / this.stepMs) * this.stepMs + dir * this.stepMs);
  }
  destroy() { this.pause(); }
}

/** The swing's synced video, if it has one: {pick, frameTimes, videoEl} (all null without a video). */
async function loadSwingVideo(sw, pts) {
  let pick = null, frameTimes = null, videoEl = null;
  if (sw.video) {
    const vids = await videosData();
    pick = vids.videos.find((v) => v.session === sw.session && v.swing === sw.swing) || null;
    if (!pick && sw.auto && pts.length) pick = autoAsPick(sw.auto, peakOf(sw, pts));
    if (pick) {
      const ft = await api(`/api/video_frames?path=${encodeURIComponent(pick.video)}`);
      frameTimes = ft.frame_times;
    }
    if (pick && frameTimes) {
      videoEl = h("video", { src: "/media/" + pick.video.replace(/^data\/video\//, "").split("/").map(encodeURIComponent).join("/"), muted: true, playsinline: true, preload: "auto" });
      videoEl.muted = true;
    }
  }
  return { pick, frameTimes, videoEl };
}

/**
 * The large playable curve. opts.player: share an existing Player (the swing page's media panel owns
 * the video and the playhead; this card then only draws and drives it). opts.media: {pick, frameTimes}
 * of that player's video, for the video marks.
 */
async function swingPlayerCard(sw, pts, opts = {}) {
  const card = h("div", { class: "card" });
  let { pick, frameTimes, videoEl } = opts.player ? Object.assign({ videoEl: null }, opts.media || {})
    : opts.noVideo ? { pick: null, frameTimes: null, videoEl: null } : await loadSwingVideo(sw, pts);
  const peak = peakOf(sw, pts);
  let vRange = null, vMarks = null;
  if (pick && frameTimes) {
    // same real-time clock as Player (frame timestamps / slow-motion factor)
    const dts = []; for (let i = 1; i < frameTimes.length; i++) dts.push(frameTimes[i] - frameTimes[i - 1]);
    const slow = pick.fps * median(dts);
    const realOf = (f) => frameTimes[Math.max(0, Math.min(frameTimes.length - 1, Math.round(f)))] * 1000 / slow;
    const impactReal = isNum(pick.impact_ms) ? pick.impact_ms : realOf(pick.impact_frame);
    const sensorOfFrame = (f) => peak + realOf(f) - impactReal;
    const pEnd = pts.length ? pts[pts.length - 1][0] - peak : 250;
    vRange = [sensorOfFrame(0) - peak, Math.min(sensorOfFrame(frameTimes.length - 1) - peak, pEnd + 300)];
    if (pick.video_on_sensor) {   // anchored at impact: re-anchor on this curve's impact (v2: 1 ms clock)
      const v = pick.video_on_sensor, off = peak - v.impact;
      vMarks = { takeaway: v.takeaway + off, top: v.top + off, impact: peak };
    }
  }
  const cfg = swingChartCfg(sw, pts, { xRange: vRange, videoMarks: vMarks, height: opts.height || 300,
    peakLabel: opts.peakLabel, extraMarkers: opts.extraMarkers, xLabel: opts.xLabel });

  const phaseEl = h("span", { class: "phase" });
  const tEl = h("b"), rEl = h("b"), fEl = h("b");
  const shared = !!opts.player;
  const hasVid = !!(videoEl || (shared && opts.player.video));
  const readout = h("div", { class: "readout" }, phaseEl,
    h("span", { class: "kv" }, "time", tEl), h("span", { class: "kv" }, "rate", rEl),
    hasVid ? h("span", { class: "kv" }, "video frame", fEl) : null);
  const badge = h("span", { class: "badge" });
  const chartHost = h("div");
  const playBtn = h("button", { class: "primary", title: "Play / pause (space)" }, "▶ Play");

  let player, chart;
  const onTime = (t, frame) => {
    chart && chart.setCursor(t - peak);
    const ph = phaseAt(sw, t);
    phaseEl.replaceChildren(ph ? h("i", { style: `background:var(${ph.ink})` }) : null, ph ? ph.name : "Swing");
    tEl.textContent = sg0(t - peak) + " ms";
    const r = rateAt(pts, t);
    rEl.textContent = r == null ? "–" : f0(r) + " °/s";
    if (frame != null) { fEl.textContent = "#" + Math.round(frame); badge.textContent = sg0(t - peak) + " ms"; }
  };
  cfg.onScrub = (x) => player && (player.pause(), player.seek(x + peak));
  cfg.cursorSeries = 0;
  chart = makeChart(chartHost, cfg);
  if (shared) {
    player = opts.player;
    S.cleanup.push(player.on(onTime));
    S.cleanup.push(player.onPlayState((on) => { playBtn.textContent = on ? "❚❚ Pause" : "▶ Play"; }));
  } else {
    player = new Player({ pts, sw, video: videoEl, pick, frameTimes, onTime });
    if (opts.stepMs) player.stepMs = opts.stepMs;
    player.onState = (on) => { playBtn.textContent = on ? "❚❚ Pause" : "▶ Play"; };
    S.cleanup.push(() => player.destroy());
  }

  const speeds = [[1, "1×"], [0.5, "½×"], [0.25, "¼×"], [0.125, "⅛×"], [0.0625, "1/16×"]];
  const seg = h("div", { class: "seg", title: "Playback speed, as a fraction of real time" });
  const near = (a, b) => Math.abs(a - b) / b < 0.01;
  if (player.video) { const m = speeds.find(([v]) => near(v, player.speed)); if (m) player.setSpeed(m[0]); }
  const markSpeed = () => [...seg.children].forEach((b) => b.classList.toggle("on", near(+b.dataset.v, player.speed)));
  for (const [v, label] of speeds) {
    seg.append(h("button", { "data-v": v, onclick: () => { player.setSpeed(v); markSpeed(); } }, label));
  }
  if (player.video && !speeds.some(([v]) => near(v, player.speed))) {
    seg.append(h("button", { "data-v": player.speed, onclick: () => { player.setSpeed(+seg.lastChild.dataset.v); markSpeed(); } }, `clip (${f0(1 / player.speed)}× slow)`));
  }
  markSpeed();
  const jump = (label, t) => isNum(t) ? h("button", { onclick: () => { player.pause(); player.seek(t); } }, label) : null;
  const controls = h("div", { class: "controls" },
    playBtn,
    h("button", { class: "icon", title: "Step back (←)", onclick: () => player.step(-1) }, "◀"),
    h("button", { class: "icon", title: "Step forward (→)", onclick: () => player.step(1) }, "▶"),
    seg, h("span", { class: "spacer" }),
    jump("Address", isNum(sw.tempo_start_ms) ? Math.max(player.t0, sw.tempo_start_ms - 200) : null),
    jump("Takeaway", sw.tempo_start_ms), jump("Top", sw.tempo_top_ms), jump(opts.peakLabel ? "Impact" : "Peak", peak),
  );
  playBtn.addEventListener("click", () => player.toggle());

  const lg = legend([
    ...PHASES.map((p) => ({ label: p.name, color: `var(${p.fill === "--addr" ? "--line" : p.fill})`, box: true })),
    { label: opts.eventsLabel || "sketch takeaway / top / peak", color: cssVar("--back-ink") },
    vMarks ? { label: pick.auto ? "automatic video picks (dashed)" : "video picks (dashed)", color: cssVar("--video-ink") } : null,
  ].filter(Boolean));

  const right = h("div", null, readout, chartHost, lg, controls);
  const body = videoEl
    ? h("div", { class: "player" }, h("div", { class: "vidbox" }, videoEl, badge), right)
    : h("div", { class: "player novideo" }, right);
  card.append(
    h("div", { class: "card-head" }, h("h2", null, opts.title || "Setup to contact"),
      videoEl ? h("span", { class: "tag vid" }, `video ${pick.auto ? "auto-synced" : "synced"} at impact · ${pick.fps} fps`) : h("span", { class: "muted small" }, "drag on the chart to scrub")),
    body,
  );
  if (!opts.noKeys) {
    const key = (e) => {
      if (e.target.closest("input,textarea,select")) return;
      if (e.key === " ") { e.preventDefault(); player.toggle(); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); player.step(-1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); player.step(1); }
    };
    document.addEventListener("keydown", key);
    S.cleanup.push(() => document.removeEventListener("keydown", key));
  }
  // first frame
  if (!shared) requestAnimationFrame(() => player.seek(player.t));
  else requestAnimationFrame(() => onTime(player.t, player.video ? player.frameOfSensor(player.t) : null));
  return card;
}

export { Player, loadSwingVideo, swingChartCfg, swingPlayerCard };
