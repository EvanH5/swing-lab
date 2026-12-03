// Adding a video to a swing: drop or upload a clip, run the automatic sync and show video vs sensor.
import { api } from "../core/api.js";
import { resetVideos } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { clock, f0, f2, isNum, sg0, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { Player } from "./player.js";

// ------------------------------------------------------------------ dropped videos (automatic sync)
// A face-on slow-motion clip dropped on a swing or raw capture is saved under data/video/ (never over
// an existing file), analysed in the browser by vsync.js (takeaway, top and impact from the video
// alone, roughly placed by the sensor curve) and its picks saved to data/video/auto_video.csv.
const mediaUrl = (video) => "/media/" + video.replace(/^data\/video\//, "").split("/").map(encodeURIComponent).join("/");
let _vsync = null;
function loadVSync() {
  if (window.VSync) return Promise.resolve();
  if (!_vsync) _vsync = new Promise((res, rej) => { const el = h("script", { src: "/vsync.js" }); el.onload = res; el.onerror = () => rej(new Error("could not load vsync.js")); document.head.append(el); });
  return _vsync;
}
const targetQs = (t) => (t.raw ? `raw=${encodeURIComponent(t.raw)}` : `session=${encodeURIComponent(t.session)}`) + `&swing=${t.swing}`;

function uploadVideo(file, target, onProgress) {
  return new Promise((res, rej) => {
    const x = new XMLHttpRequest();
    x.open("POST", `/api/video/upload?${targetQs(target)}&filename=${encodeURIComponent(file.name)}`);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (e) { /* not json */ } if (x.status !== 200 || !j.video) rej(new Error(j.error || x.statusText || "upload failed")); else res(j); };
    x.onerror = () => rej(new Error("upload failed (is Swing Lab still running?)"));
    x.send(file);
  });
}

/** Analyse a video already under data/video/ for a swing and save the picks. */
async function runAuto(target, video, fps, onProgress, extra = {}) {
  await loadVSync();
  const sensor = await api(`/api/video/sensor?${targetQs(target)}`);
  if (sensor.error) throw new Error(sensor.error);
  const ft = (await api(`/api/video_frames?path=${encodeURIComponent(video)}`)).frame_times;
  if (!ft || ft.length < 30) throw new Error("no frame times found in the video file");
  const aopts = { url: mediaUrl(video), frameTimes: ft, fps, sensor };
  if (extra.slow) aopts.slow = extra.slow;           // live clips play in real time
  if (extra.prior) aopts.prior = extra.prior;        // live clips: where the clocks put the impact
  const res = await VSync.analyze(aopts, onProgress);
  const saved = await api("/api/video/auto", {
    video, session: target.session, raw: target.raw, swing: target.swing, fps,
    takeaway_ms: res.takeaway_ms, top_ms: res.top_ms, impact_ms: res.impact_ms, back_ms: res.back, down_ms: res.down, ratio: res.ratio,
    sync_r: res.sync.r, shape_lag_ms: res.sync.shape_lag_ms, warnings: res.warnings, method: extra.method || res.version,
    source: extra.source, camera: extra.camera, clock_offset_ms: extra.clock_offset_ms, rough_lag_ms: extra.rough_lag_ms,
  });
  if (saved.error) throw new Error(saved.error);
  resetVideos();
  return res;
}

const FPS_CHOICES = [[240, "240 fps (iPhone slow-mo)"], [120, "120 fps slow-mo"], [60, "60 fps"], [30, "30 fps (normal video)"]];
function fpsSelect(val = 240) {
  return h("select", { title: "Frame rate the clip was filmed at. Exported slow-mo files don't record it." },
    FPS_CHOICES.map(([v, l]) => h("option", { value: v, selected: v === val }, l)));
}

/** Progress line for upload + analysis. */
function progressBox() {
  const label = h("div", { class: "small muted" }), bar = h("span"), box = h("div", { hidden: true }, label, h("div", { class: "prog" }, bar));
  return { el: box, set(text, f) { box.hidden = false; label.textContent = text; bar.style.width = `${Math.round(Math.max(0, Math.min(1, f || 0)) * 100)}%`; } };
}
function stageText(stage, f) { return `${stage}… ${Math.round((f || 0) * 100)} %`; }

function videoDropCard(target, opts = {}) {
  const fileIn = h("input", { type: "file", accept: "video/*,.mov,.mp4,.m4v", hidden: true });
  const fps = fpsSelect();
  const pb = progressBox();
  const err = h("div", { class: "note bad", hidden: true, style: "margin-top:10px" });
  const zone = h("div", { class: "drop" },
    h("div", { class: "big" }, "Drop a face-on slow-motion video of this swing here"),
    h("div", { class: "muted small" }, "Swing Lab saves it next to the other videos, syncs it to the sensor and times takeaway, top and impact from the video itself."),
    h("div", { class: "row" }, h("label", { class: "small muted" }, "Filmed at "), fps,
      h("button", { onclick: () => fileIn.click() }, "Choose a file…")),
    pb.el, err, fileIn);
  let busy = false;
  const go = async (file) => {
    if (busy || !file) return;
    if (!/\.(mov|mp4|m4v|webm)$/i.test(file.name)) { err.hidden = false; err.textContent = "Only .mov, .mp4, .m4v or .webm videos."; return; }
    busy = true; err.hidden = true;
    try {
      pb.set(`Saving ${file.name}… 0 %`, 0);
      const up = await uploadVideo(file, target, (f) => pb.set(`Saving ${file.name}… ${Math.round(f * 100)} %`, f));
      await runAuto(target, up.video, +fps.value, (stage, f) => pb.set(stageText(stage, f), f));
      pb.set("Done", 1);
      opts.onDone ? opts.onDone() : route();
    } catch (e) {
      err.hidden = false; err.textContent = e.message;
    } finally { busy = false; }
  };
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); go(e.dataTransfer.files[0]); });
  fileIn.addEventListener("change", () => go(fileIn.files[0]));
  return h("div", { class: "card", style: opts.style || "margin-top:16px" },
    h("div", { class: "card-head" }, h("h2", null, opts.title || "Add a video"), opts.note ? h("span", { class: "muted small" }, opts.note) : null), zone);
}

/** Button that (re-)runs the automatic picks on a video that is already saved. */
function analyseButton(target, video, fps, label = "Analyse automatically") {
  const pb = progressBox(), err = h("div", { class: "note bad", hidden: true, style: "margin-top:8px" });
  const btn = h("button", {
    onclick: async () => {
      btn.disabled = true; err.hidden = true;
      try { await runAuto(target, video, fps, (stage, f) => pb.set(stageText(stage, f), f)); route(); }
      catch (e) { err.hidden = false; err.textContent = e.message; btn.disabled = false; }
    },
  }, label);
  return h("div", null, btn, pb.el, err);
}

/** A saved automatic pick as a Player pick (video clock real ms; synced at impact = sensor peak). */
function autoAsPick(a, peak) {
  return Object.assign({}, a, {
    video_on_sensor: { takeaway: peak - (a.impact_ms - a.takeaway_ms), top: peak - (a.impact_ms - a.top_ms), impact: peak },
  });
}

/** Sensor vs automatic video picks (and vs the hand picks, when the clip has them). */
function autoCompareCard(a, sensor, goals, hand, target) {
  const vb = a.top_ms - a.takeaway_ms, vd = a.impact_ms - a.top_ms, vr = vb / vd;
  const sb = sensor.back, sd = sensor.down, sr = sb / sd;
  const g = goals;
  const tag = (val, lim, fmt, unit) => (isNum(val) ? h("span", { class: "tag " + (Math.abs(val) <= lim ? "good" : "bad"), title: `goal: every swing within ±${lim}${unit}` }, fmt(val) + unit) : "–");
  const hb = hand ? hand.top_ms - hand.takeaway_ms : null, hd = hand ? hand.impact_ms - hand.top_ms : null;
  const row = (label, v, sv, err, lim, fmt, unit, hv) => h("tr", null, h("td", null, label), h("td", { class: "r" }, v), h("td", { class: "r" }, sv),
    h("td", { class: "r" }, tag(err, lim, fmt, unit)), h("td", { class: "r muted" }, `±${lim}${unit}`), hand ? h("td", { class: "r" }, hv) : null);
  const ev = (label, vT, sT, hT) => h("tr", null, h("td", null, label), h("td", { class: "r" }, sg0(vT) + " ms"), h("td", { class: "r" }, sg0(sT) + " ms"),
    h("td", { class: "r" }, sg0(sT - vT) + " ms"), hand ? h("td", { class: "r" }, sg0(hT) + " ms") : null, hand ? h("td", { class: "r" }, sg0(vT - hT) + " ms") : null);
  const warn = a.warnings && a.warnings.length ? h("ul", { class: "warnlist" }, a.warnings.map((w) => h("li", null, w))) : null;
  const shapeOff = isNum(a.shape_lag_ms) ? (sensor.peak + a.shape_lag_ms) - a.impact_ms : null;
  return h("div", { class: "card", style: "margin-top:16px" },
    h("div", { class: "card-head" }, h("h2", null, "Video vs sensor (automatic sync)"),
      h("span", { class: "muted small" }, "goals from Notebook / Measurable performance goals (every swing)")),
    h("div", { class: "tbl-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Phase"), h("th", { class: "r" }, "Video (automatic)"), h("th", { class: "r" }, "Sensor (sketch)"),
        h("th", { class: "r" }, "Error"), h("th", { class: "r" }, "Goal"), hand ? h("th", { class: "r" }, "Video (hand picks)") : null)),
      h("tbody", null,
        row("Backswing", f0(vb) + " ms", f0(sb) + " ms", sb - vb, g.back[1], sg0, " ms", f0(hb) + " ms"),
        row("Downswing", f0(vd) + " ms", f0(sd) + " ms", sd - vd, (g.down || g.back)[1], sg0, " ms", f0(hd) + " ms"),
        row("Tempo ratio", f2(vr), f2(sr), (sr / vr - 1) * 100, g.ratio[1], sg1, " %", hand ? f2(hb / hd) : "–"),
        h("tr", null, h("td", null, "Takeaway → impact"), h("td", { class: "r" }, f0(vb + vd) + " ms"), h("td", { class: "r" }, f0(sb + sd) + " ms"),
          h("td", { class: "r" }, sg0(sb + sd - vb - vd) + " ms"), h("td", null), hand ? h("td", { class: "r" }, f0(hb + hd) + " ms") : null)))),
    h("div", { class: "tbl-wrap", style: "margin-top:12px" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "Event, ms before impact"), h("th", { class: "r" }, "Video (automatic)"), h("th", { class: "r" }, "Sensor"),
        h("th", { class: "r" }, "Sensor − video"), hand ? h("th", { class: "r" }, "Hand picks") : null, hand ? h("th", { class: "r" }, "Automatic − hand") : null)),
      h("tbody", null,
        ev("Takeaway", a.takeaway_ms - a.impact_ms, sensor.takeaway - sensor.peak, hand && hand.takeaway_ms - hand.impact_ms),
        ev("Top", a.top_ms - a.impact_ms, sensor.top - sensor.peak, hand && hand.top_ms - hand.impact_ms)))),
    h("p", { class: "muted small", style: "margin:8px 0 0" },
      "Error = sensor − video. The video is synced at impact (the clubhead sweeping through its address spot = the sensor's peak). ",
      isNum(a.sync_r) ? `The video's motion matches the sensor curve with r = ${f2(a.sync_r)}` : "",
      isNum(shapeOff) ? `; matching the curve shape alone would put the sync ${sg0(shapeOff)} ms off. ` : ". ",
      `Picks: ${a.method || "automatic"}${a.analysed ? ", " + a.analysed : ""}.`),
    warn,
    target ? h("div", { style: "margin-top:10px" }, analyseButton(target, a.video, a.fps || 240, "Analyse again")) : null);
}

export { FPS_CHOICES, _vsync, analyseButton, autoAsPick, autoCompareCard, fpsSelect, loadVSync, mediaUrl, progressBox, runAuto, stageText, targetQs, uploadVideo, videoDropCard };
