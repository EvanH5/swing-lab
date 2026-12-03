// Live video: records one clip per swing from a camera on the Mac or a paired phone and syncs it to the swing.
import { api } from "../core/api.js";
import { $, h, s } from "../core/dom.js";
import { clock, f2, fileName, isNum, sg0, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { S, swingFull, swingHref } from "../core/state.js";
import { fold } from "../ui/card.js";
import { analyseButton, mediaUrl, progressBox, runAuto, stageText, uploadVideo } from "../ui/video.js";

/* Swing Lab: live video (this Mac's camera or a paired phone) and the 240 fps clip import.
 * Loaded after app.js and uses its helpers (h, api, S, route, runAuto, uploadVideo, …) and camera.js.
 *
 * Live: the camera stays open across pages in a small dock (bottom right). Every Record event goes
 * to SwingCam.Clipper: a clip from the button press ('# Hold still...') to 1.5 s after the swing
 * report; a cancelled or failed arming throws its clip away. The clip and its frame log are saved
 * under data/video/<session>/ and analysed with vsync.js (clocks give the rough place, then the
 * usual sync at impact); the picks go to auto_video.csv with method "live". Clips from a paired
 * phone arrive as "clip" events and are analysed the same way here.
 */

const LIVE = {
  cam: null, clipper: null, dock: null, video: null, polling: false, since: null,
  recordOn: true, state: "idle", msg: "", queue: [], busy: false, clips: [], listeners: new Set(),
};
const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* private window */ } };
const liveNotify = () => LIVE.listeners.forEach((f) => { try { f(); } catch (_) { /* page gone */ } });
const enc = encodeURIComponent;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function ensureDock() {
  if (LIVE.dock) return;
  LIVE.video = h("video", { muted: true, playsinline: true, autoplay: true });
  LIVE.badge = h("span", { class: "cam-badge" }, "camera");
  LIVE.fpsEl = h("span", { class: "cam-fps" });
  LIVE.dock = h("div", { class: "cam-dock", title: "Swing Lab camera: records a clip of every swing" },
    LIVE.video, LIVE.badge, LIVE.fpsEl,
    h("div", { class: "cam-dock-bar" }, h("a", { href: "#/lab/record" }, "Record page"),
      h("button", { class: "small", onclick: () => liveClose() }, "Stop camera")));
  document.body.append(LIVE.dock);
  LIVE.fpsTimer = setInterval(() => {
    const f = LIVE.cam && LIVE.cam.liveFps();
    LIVE.fpsEl.textContent = f ? `${f.toFixed(0)} fps` : "";
  }, 1000);
}

function paintDock() {
  if (!LIVE.badge) return;
  const st = LIVE.state;
  LIVE.badge.className = "cam-badge" + (st === "recording" ? " rec" : st === "finishing" ? " fin" : "");
  LIVE.badge.textContent = st === "recording" ? "● REC" : st === "finishing" ? "finishing…" : LIVE.recordOn ? "ready" : "not recording clips";
}

async function liveOpen(deviceId) {
  ensureDock();
  if (!LIVE.cam) LIVE.cam = new SwingCam.Camera(LIVE.video);
  const got = await LIVE.cam.open(deviceId || null);
  if (got.settings && got.settings.deviceId) lsSet("swinglab_cam", got.settings.deviceId);
  if (!LIVE.clipper) {
    LIVE.clipper = new SwingCam.Clipper(LIVE.cam, {
      onClip: liveOnClip,
      onState: (s, m) => { LIVE.state = s; LIVE.msg = m || ""; paintDock(); liveNotify(); },
    });
  }
  livePoll();
  paintDock();
  liveNotify();
  return got;
}

function liveClose() {
  if (LIVE.cam && LIVE.cam.recording()) LIVE.cam.stopRecording(false);
  if (LIVE.cam) LIVE.cam.close();
  clearInterval(LIVE.fpsTimer);
  if (LIVE.dock) LIVE.dock.remove();
  LIVE.dock = null; LIVE.badge = null; LIVE.state = "idle";
  liveNotify();
}

/** Follows the Record events for the camera (and for clips sent by phones). Runs once per page load. */
async function livePoll() {
  if (LIVE.polling) return;
  LIVE.polling = true;
  try { LIVE.since = (await api("/api/record/status")).next_event; } catch (_) { LIVE.since = 0; }
  for (;;) {
    let r;
    try { r = await api(`/api/record/events?since=${LIVE.since}`); } catch (_) { await sleep(1500); continue; }
    for (const ev of r.events) {
      LIVE.since = ev.i + 1;
      if (LIVE.clipper && LIVE.cam && LIVE.cam.stream) {
        LIVE.clipper.enabled = LIVE.recordOn;
        await LIVE.clipper.event(ev);
      }
      if (ev.kind === "clip" && ev.video) {
        liveEnqueue({ video: ev.video, session: ev.session, swing: ev.swing, fps: ev.fps, camera: ev.camera, from: ev.phone || "phone" });
      }
    }
  }
}

async function liveOnClip(clip, target) {
  if (!target.session) return;
  const e = { session: target.session, swing: target.swing, camera: clip.label, fps: clip.fps, from: "this Mac", state: "saving…" };
  LIVE.clips.unshift(e);
  liveNotify();
  try {
    const file = new File([clip.blob], `live.${clip.ext}`, { type: clip.blob.type });
    const up = await uploadVideo(file, target, (f) => { e.state = `saving… ${Math.round(f * 100)} %`; liveNotify(); });
    e.video = up.video;
    const csv = SwingCam.framesCsv(clip.frames, {
      start_wall_ms: Math.round(clip.start_wall_ms), fps_measured: clip.fps ? clip.fps.toFixed(3) : "",
      mime: clip.mime, camera: clip.label || "",
    });
    const r = await fetch(`/api/video/frames?video=${enc(up.video)}&session=${enc(target.session)}&swing=${target.swing}`,
      { method: "POST", body: csv, headers: { "Content-Type": "text/csv" } }).then((x) => x.json());
    if (r.error) throw new Error(r.error);
    liveEnqueue(e);
  } catch (err) {
    e.state = "not saved: " + err.message;
    liveNotify();
  }
}

function liveEnqueue(e) {
  if (!LIVE.clips.includes(e)) LIVE.clips.unshift(e);
  e.state = "waiting to be analysed";
  LIVE.queue.push(e);
  liveNotify();
  liveWork();
}

async function liveWork() {
  if (LIVE.busy) return;
  LIVE.busy = true;
  while (LIVE.queue.length) {
    const e = LIVE.queue.shift();
    try {
      e.result = await runLive(e, (stage, f) => { e.state = stageText(stage, f); liveNotify(); });
      e.state = "analysed";
    } catch (err) {
      e.state = "saved, not analysed: " + err.message;
    }
    liveNotify();
  }
  LIVE.busy = false;
}

/** vsync on a live clip: real-time clip (slow 1), searched near where the clocks put the impact. */
async function runLive(e, onProgress) {
  const target = { session: e.session, swing: e.swing };
  const pr = await api(`/api/video/live_prior?video=${enc(e.video)}&session=${enc(e.session)}&swing=${e.swing}`);
  const prior = pr.error ? null : { L: pr.L, win: pr.win };
  return runAuto(target, e.video, pr.fps || e.fps || 30, onProgress, {
    slow: 1, prior, source: "live", method: "live", camera: e.camera || "",
    clock_offset_ms: pr.offset_ms, rough_lag_ms: pr.L,
  });
}

// ------------------------------------------------------------------ Record page: cameras card
function camerasCard() {
  const camSel = h("select", { style: "min-width:220px", "aria-label": "Camera" });
  const startBtn = h("button", { class: "primary" }, "Start camera");
  const recBox = h("input", { type: "checkbox" }); recBox.checked = LIVE.recordOn;
  const macInfo = h("div", { class: "small muted" });
  const macErr = h("div");
  const phoneHost = h("div");
  const clipsHost = h("div");

  const fillCams = async () => {
    const list = await SwingCam.listCameras();
    const want = (LIVE.cam && LIVE.cam.settings && LIVE.cam.settings.deviceId) || lsGet("swinglab_cam");
    camSel.replaceChildren(...(list.length ? list : [{ deviceId: "", label: "(no camera found)" }]).map((c) =>
      h("option", { value: c.deviceId, selected: c.deviceId === want }, c.label)));
    if (list.length && list.every((c) => /^Camera \d+$/.test(c.label)))
      macInfo.textContent = "Camera names appear once you allow camera access (Start camera).";
  };
  const paintMac = () => {
    const on = !!(LIVE.cam && LIVE.cam.stream);
    startBtn.textContent = on ? "Stop camera" : "Start camera";
    startBtn.classList.toggle("primary", !on);
    if (on) {
      const s = LIVE.cam.settings || {}, f = LIVE.cam.liveFps();
      macInfo.replaceChildren(`${LIVE.cam.label || "camera"} · ${s.width}×${s.height} · asked for the highest frame rate, `,
        h("b", null, f ? `${f.toFixed(0)} fps measured` : `${s.frameRate ? Math.round(s.frameRate) : "?"} fps`),
        " · ", LIVE.msg || (LIVE.recordOn ? "waiting for the club button" : "not recording clips"));
      if (!LIVE.cam.hasFrameLog())
        macErr.replaceChildren(h("div", { class: "note warn", style: "margin-top:8px" }, "This browser doesn't give frame times (no requestVideoFrameCallback): clips are timed from the file only."));
    }
  };
  startBtn.addEventListener("click", async () => {
    macErr.replaceChildren();
    if (LIVE.cam && LIVE.cam.stream) { liveClose(); paintMac(); return; }
    startBtn.disabled = true;
    try { await liveOpen(camSel.value || null); await fillCams(); }
    catch (e) { macErr.replaceChildren(h("div", { class: "note bad", style: "margin-top:8px" }, "Camera: " + (e.message || e.name))); }
    startBtn.disabled = false;
    paintMac();
  });
  camSel.addEventListener("change", async () => { if (LIVE.cam && LIVE.cam.stream) { try { await liveOpen(camSel.value); } catch (e) { macErr.replaceChildren(h("div", { class: "note bad" }, e.message)); } paintMac(); } });
  recBox.addEventListener("change", () => { LIVE.recordOn = recBox.checked; paintDock(); paintMac(); });

  // ---- phone link
  const paintPhone = (st) => {
    if (!st) return;
    if (!st.on) {
      phoneHost.replaceChildren(
        h("p", { class: "small muted", style: "margin:0 0 8px" }, "An iPhone (or any phone or tablet) on the same Wi-Fi opens a camera page from this Mac and sends each clip here."),
        st.error ? h("div", { class: "note bad", style: "margin-bottom:8px" }, st.error) : "",
        h("button", { onclick: async () => paintPhone(await api("/api/phone/start", {})) }, "Use a phone camera"),
        st.phones.length ? h("div", { class: "small muted", style: "margin-top:6px" }, `${st.phones.length} phone${st.phones.length > 1 ? "s" : ""} paired before`) : "");
      return;
    }
    const code = st.code;
    phoneHost.replaceChildren(
      code ? h("div", { class: "pair-code", title: "Type this on the phone" }, code.code.replace(/(\d{3})(\d{3})/, "$1 $2"),
        h("span", { class: "small muted" }, ` valid ${Math.max(0, Math.round(code.left_s / 60))} min`)) :
        h("button", { onclick: async () => paintPhone(await api("/api/phone/code", {})) }, "Pair a phone (new code)"),
      h("ol", { class: "small steps-list" },
        h("li", null, "First time only, on the phone in Safari: ", h("span", { class: "mono" }, st.ca_url), " → Allow → Settings → Profile Downloaded → Install; then Settings → General → About → Certificate Trust Settings → turn on ", h("i", null, "Swing Lab local CA"), "."),
        h("li", null, "Open ", h("span", { class: "mono" }, st.urls[0]), (st.urls.length > 1 ? h("span", { class: "muted" }, ` (or ${st.urls.slice(1).join(", ")})`) : "")),
        h("li", null, "Type the code, pick the back camera, tap Start camera. Film face-on.")),
      st.phones.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "small", style: "margin-top:8px" },
        h("tr", null, h("th", null, "Phone"), h("th", null, "Camera"), h("th", null, "fps"), h("th", null, "Clock"), h("th", null, "")),
        st.phones.map((p) => h("tr", null,
          h("td", null, h("span", { class: "tag " + (p.online ? "good" : "") }, p.online ? "online" : "offline"), " ", p.name),
          h("td", null, p.camera || "–"), h("td", null, isNum(p.fps) ? Math.round(p.fps) : "–"),
          h("td", { title: "phone clock vs this Mac (round trip)" }, isNum(p.offset_ms) ? `${sg0(p.offset_ms)} ms` : "–"),
          h("td", null, h("button", { class: "small", onclick: async () => paintPhone(await api("/api/phone/forget", { id: p.id })) }, "Forget")))))) : "",
      h("div", { class: "row", style: "margin-top:8px" },
        code ? h("button", { onclick: async () => paintPhone(await api("/api/phone/code", {})) }, "New code") : "",
        h("button", { onclick: async () => paintPhone(await api("/api/phone/stop", {})) }, "Turn the phone link off")));
    livePoll();
  };

  const paintClips = () => {
    if (!LIVE.clips.length) { clipsHost.replaceChildren(); return; }
    clipsHost.replaceChildren(h("h3", { class: "small", style: "margin:14px 0 6px" }, "Clips"),
      h("table", { class: "small" }, LIVE.clips.slice(0, 12).map((e) => h("tr", null,
        h("td", null, h("a", { href: swingHref(e.session, e.swing) }, swingFull(e.session, e.swing))),
        h("td", null, e.from || ""), h("td", null, isNum(e.fps) ? `${e.fps.toFixed(0)} fps` : ""),
        h("td", null, e.result && isNum(e.result.ratio) ? `video ratio ${f2(e.result.ratio)}` : ""),
        h("td", { class: /not|failed/.test(e.state) ? "bad" : "muted" }, e.state)))));
  };

  const card = h("div", { class: "card", style: "margin-bottom:16px" },
    h("div", { class: "card-head" }, h("h2", null, "Video of every swing"),
      h("label", { class: "row small" }, recBox, "Record a clip of every swing")),
    h("div", { class: "grid g2" },
      h("div", null, h("h3", { class: "small", style: "margin:0 0 6px" }, "This Mac's camera"),
        h("p", { class: "small muted", style: "margin:0 0 8px" }, "Built-in, USB webcam or iPhone as Continuity Camera. Face-on view."),
        h("div", { class: "row" }, camSel, startBtn), macInfo, macErr),
      h("div", null, h("h3", { class: "small", style: "margin:0 0 6px" }, "Phone camera"), phoneHost)),
    clipsHost,
    h("p", { class: "small muted", style: "margin:10px 0 0" }, "A clip runs from the club-button press until 1.5 s after the swing report; a cancelled arming is thrown away. Clips are saved as data/video/<session>/swing_NN.mp4 (or .webm) next to a frame log, then synced to the sensor automatically. 240 fps slow-mo clips still win the scoring (Import video)."));

  const refresh = () => { paintMac(); paintClips(); };
  LIVE.listeners.add(refresh);
  const timer = setInterval(async () => { paintMac(); try { paintPhone(await api("/api/phone/status")); } catch (_) { /* server busy */ } }, 3000);
  S.cleanup.push(() => { LIVE.listeners.delete(refresh); clearInterval(timer); });
  fillCams().catch(() => {});
  api("/api/phone/status").then(paintPhone).catch(() => {});
  refresh();
  return card;
}

// ------------------------------------------------------------------ swing page: every clip of a swing
const SOURCE_NAME = { hand: "hand-picked", drop: "dropped clip", import: "imported 240 fps", live: "live" };

function clipsCard(sw, target) {
  const vids = sw.videos || [];
  if (vids.length < 2 && !vids.some((v) => v.source === "live")) return null;
  const sensor = isNum(sw.tempo_start_ms) && isNum(sw.tempo_top_ms) && isNum(sw.tempo_peak_ms)
    ? (sw.tempo_top_ms - sw.tempo_start_ms) / (sw.tempo_peak_ms - sw.tempo_top_ms) : null;
  const rows = vids.map((v) => {
    const a = v.auto;
    const vr = a && isNum(a.takeaway_ms) ? (a.top_ms - a.takeaway_ms) / (a.impact_ms - a.top_ms) : null;
    const err = isNum(vr) && isNum(sensor) ? (sensor / vr - 1) * 100 : null;
    const live = v.source === "live";
    return h("tr", null,
      h("td", null, v.scored ? h("span", { class: "tag good", title: "used for scoring" }, "scored") : ""),
      h("td", null, h("a", { href: mediaUrl(v.video), target: "_blank" }, fileName(v.video))),
      h("td", null, SOURCE_NAME[v.source] || v.source, v.camera ? h("span", { class: "muted" }, ` · ${v.camera}`) : ""),
      h("td", null, isNum(v.fps) ? `${Math.round(v.fps)} fps` : "–"),
      h("td", null, isNum(vr) ? f2(vr) : "–"),
      h("td", null, isNum(err) ? `${sg1(err)} %` : "–"),
      h("td", null, a ? (a.warnings && a.warnings.length ? h("span", { class: "tag warn", title: a.warnings.join("\n") }, `${a.warnings.length} warning${a.warnings.length > 1 ? "s" : ""}`) : "")
        : live ? analyseButtonLive(target, v) : analyseButton(target, v.video, v.fps || 240)));
  });
  return fold("Clips of this swing", `${vids.length} clip${vids.length > 1 ? "s" : ""}`, h("div", null,
    h("table", { class: "small" }, h("tr", null, h("th"), h("th", null, "File"), h("th", null, "Source"), h("th", null, "Filmed at"),
      h("th", null, "Video ratio"), h("th", null, "Sensor vs video"), h("th")), rows),
    h("p", { class: "small muted", style: "margin:8px 0 0" }, "Scoring uses hand picks first, then a 240 fps clip, then a live clip. Every clip is kept.")));
}

function analyseButtonLive(target, v) {
  const pb = progressBox(), err = h("div", { class: "note bad", hidden: true });
  const btn = h("button", { class: "small", onclick: async () => {
    btn.disabled = true;
    try { await runLive({ ...target, video: v.video, fps: v.fps, camera: v.camera }, (s, f) => pb.set(stageText(s, f), f)); route(); }
    catch (e) { err.hidden = false; err.textContent = e.message; btn.disabled = false; }
  } }, "Analyse");
  return h("div", null, btn, pb.el, err);
}

export { LIVE, SOURCE_NAME, analyseButtonLive, camerasCard, clipsCard, enc, ensureDock, liveClose, liveEnqueue, liveNotify, liveOnClip, liveOpen, livePoll, liveWork, lsGet, lsSet, paintDock, runLive, sleep };
