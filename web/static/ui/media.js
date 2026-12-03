// The swing page's media panel: the synced video or the replay (Video · 3D switch, remembered per
// device), a gold overline, swipe for previous / next, and the thin swing curve under it (phases
// shaded, red playhead, tap or drag to scrub). One Player (ui/player.js) drives all of it; the large
// curve in Swing details shares the same Player.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { cssVar, f0, isNum } from "../core/fmt.js";
import { lsGet, lsSet } from "../core/prefs.js";
import { S, swingFull } from "../core/state.js";
import { peakOf } from "./chart.js";
import { Player, loadSwingVideo } from "./player.js";

const MODE_KEY = "swinglab_media";      // "video" | "3d"

function seg(items, cur, onPick, label) {
  const el = h("div", { class: "seg seg-on-media", role: "radiogroup", "aria-label": label });
  const paint = (v) => [...el.children].forEach((b) => { const on = b.dataset.v === v; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
  for (const [v, l, disabled] of items) el.append(h("button", { "data-v": v, role: "radio", disabled: !!disabled, onclick: (e) => { e.stopPropagation(); onPick(v); paint(v); } }, l));
  paint(cur);
  return el;
}

/** Thin swing curve: canvas, ~26 px. ev: {takeaway, top, impact} on the curve's clock. */
function thinCurve(pts, ev, player) {
  const cv = h("canvas", { class: "thin-curve", height: 26, "aria-label": "Swing curve: drag to scrub", role: "slider",
    tabindex: 0, "aria-valuemin": 0, "aria-valuemax": 100 });
  const t0 = pts.length ? pts[0][0] : 0, t1 = pts.length ? pts[pts.length - 1][0] : 1;
  const top = Math.max(1, ...pts.map((p) => p[1]));
  let W = 0, cur = player.t;
  const X = (t) => ((t - t0) / (t1 - t0)) * W;
  function draw() {
    const dpr = window.devicePixelRatio || 1;
    W = cv.clientWidth || 300;
    const H = 26;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    const c = cv.getContext("2d");
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, W, H);
    if (isNum(ev.takeaway) && isNum(ev.top)) { c.fillStyle = cssVar("--phase-back"); c.fillRect(X(ev.takeaway), 0, X(ev.top) - X(ev.takeaway), H); }
    if (isNum(ev.top) && isNum(ev.impact)) { c.fillStyle = cssVar("--phase-down"); c.fillRect(X(ev.top), 0, X(ev.impact) - X(ev.top), H); }
    c.beginPath();
    pts.forEach(([t, v], i) => { const x = X(t), y = H - 2 - (v / top) * (H - 5); i ? c.lineTo(x, y) : c.moveTo(x, y); });
    c.strokeStyle = cssVar("--ink-strong"); c.lineWidth = 1.3; c.globalAlpha = 0.8; c.stroke(); c.globalAlpha = 1;
    const x = Math.max(1, Math.min(W - 1, X(cur)));
    c.fillStyle = cssVar("--playhead"); c.fillRect(x - 1, 0, 2, H);
    cv.setAttribute("aria-valuenow", Math.round(((cur - t0) / (t1 - t0)) * 100));
  }
  const at = (e) => { const r = cv.getBoundingClientRect(); return t0 + ((e.clientX - r.left) / r.width) * (t1 - t0); };
  let down = false;
  cv.addEventListener("pointerdown", (e) => { down = true; try { cv.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ } player.pause(); player.seek(at(e)); e.stopPropagation(); });
  cv.addEventListener("pointermove", (e) => { if (down) player.seek(at(e)); });
  cv.addEventListener("pointerup", () => { down = false; });
  cv.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); player.step(e.key === "ArrowLeft" ? -1 : 1); }
  });
  const ro = new ResizeObserver(draw);
  ro.observe(cv);
  S.cleanup.push(() => ro.disconnect());
  S.cleanup.push(player.on((t) => { cur = t; draw(); }));
  requestAnimationFrame(draw);
  return cv;
}

/**
 * makeMedia(o) -> {el, player, media}
 *   o.sw:      the swing (for the video lookup);  o.csw: the swing on the curve's clock (tempo_* = events)
 *   o.pts:     [[t, rate]] on that clock;  o.v2: true for v2 (3D side + 1 ms steps)
 *   o.overline: text;  o.onPrev / o.onNext;  o.detail: "simple" | "standard" | "full";  o.labHref
 */
async function makeMedia(o) {
  const { pick, frameTimes, videoEl } = await loadSwingVideo(o.csw, o.pts);
  const player = new Player({ pts: o.pts, sw: o.csw, video: videoEl, pick, frameTimes, onTime: null });
  if (o.v2) player.stepMs = 1;
  S.cleanup.push(() => player.destroy());
  const ev = { takeaway: o.csw.tempo_start_ms, top: o.csw.tempo_top_ms, impact: peakOf(o.csw, o.pts) };

  const box = h("div", { class: "media" });
  const vidWrap = h("div", { class: "media-pane media-video" });
  const repWrap = h("div", { class: "media-pane media-3d" });
  if (videoEl) vidWrap.append(videoEl);
  else vidWrap.append(h("div", { class: "media-empty" }, h("b", null, "No video of this swing yet"),
    h("a", { class: "btn small-btn", href: o.labHref, onclick: (e) => e.stopPropagation() }, "Add a video")));
  const playBtn = h("button", { class: "media-play", "aria-label": "Play", title: "Play / pause (space)" }, h("span", { class: "ico-play" }));
  const caption = h("div", { class: "media-caption" });
  box.append(vidWrap, repWrap, h("div", { class: "media-over" }, o.overline), playBtn);

  let mode = o.v2 ? (lsGet(MODE_KEY) === "3d" || !videoEl ? "3d" : "video") : "video";
  let replay = null, loading = null, data = null;
  const REPLAY_KEY = "swinglab_replay";       // "3d" | "simple", per device
  const phoneQuiet = matchMedia("(max-width: 760px)").matches &&
    (matchMedia("(prefers-reduced-motion: reduce)").matches || (navigator.connection && navigator.connection.saveData));
  let view = lsGet(REPLAY_KEY) || (phoneQuiet ? "simple" : "3d");
  const viewBar = h("div", { class: "replay-bar" });
  const hands = h("input", { type: "checkbox" });
  const handsLbl = h("label", { class: "hands small", hidden: true }, hands, " Hand arc (illustrative)");
  const addrBox = h("input", { type: "checkbox", checked: lsGet("swinglab_replay_addr") !== "0" });
  const addrLbl = h("label", { class: "hands small", hidden: true }, addrBox, " Address club");
  // another v2 swing with a raw capture, as a grey ghost lined up at impact (same day first)
  const ghostSel = h("select", { class: "small", "aria-label": "Compare with another swing" }, h("option", { value: "" }, "Compare with…"));
  const ghostLbl = h("label", { class: "hands small", hidden: true }, ghostSel);
  const others = S.all.filter((x) => x.board === "v2" && x.raw_file && !(x.session === o.sw.session && x.swing === o.sw.swing));
  const day = (o.sw.time || o.sw.session || "").slice(0, 10);
  others.sort((a, b) => ((b.day === day) - (a.day === day)) || String(b.time || "").localeCompare(String(a.time || "")));
  for (const x of others.slice(0, 40)) ghostSel.append(h("option", { value: `${x.session}|${x.swing}` }, swingFull(x.session, x.swing)));
  ghostLbl.hidden = true;
  const tools = h("div", { class: "replay-tools", hidden: true }, viewBar, addrLbl, ghostLbl, handsLbl);
  hands.addEventListener("change", () => replay && replay.setHands && replay.setHands(hands.checked));
  addrBox.addEventListener("change", () => { lsSet("swinglab_replay_addr", addrBox.checked ? "1" : "0"); replay && replay.setAddress && replay.setAddress(addrBox.checked); });
  ghostSel.addEventListener("change", async () => {
    if (!replay || !replay.setGhost) return;
    if (!ghostSel.value) return replay.setGhost(null);
    const [gs, gn] = ghostSel.value.split("|");
    try { replay.setGhost(await api(`/api/v2orient/${encodeURIComponent(gs)}/${gn}`)); } catch (_) { replay.setGhost(null); }
  });
  let unsub = null;
  async function mount(kind, note) {
    if (replay && replay.dispose) replay.dispose();
    if (unsub) unsub();
    replay = null;
    let fell = note || "";
    if (kind === "3d") {
      try {
        const { makeReplay3D } = await import("../replay/replay3d.js");
        replay = await makeReplay3D(data, { events: data.events, t: player.t });
      } catch (e) {
        fell = `3D view unavailable (${e.message}): showing the Simple view.`;
        kind = "simple";
      }
    }
    if (kind === "simple") {
      const { makeSimpleReplay } = await import("../replay/simple.js");
      replay = makeSimpleReplay(data, { events: data.events, t: player.t });
    }
    repWrap.replaceChildren(replay.el);
    unsub = player.on((t) => replay.draw(t));
    S.cleanup.push(() => { if (unsub) unsub(); if (replay && replay.dispose) replay.dispose(); });
    replay.draw(player.t);
    viewBar.replaceChildren(
      seg([["3d", "3D"], ["simple", "Simple"]], kind, (v) => { lsSet(REPLAY_KEY, v); view = v; mount(v); }, "Replay view"),
      kind === "3d" ? seg([["face-on", "Face-on"], ["down-the-line", "Down the line"], ["top", "Top"], ["head", "Clubhead"]], "face-on", (v) => replay.preset(v), "Camera") : null);
    handsLbl.hidden = addrLbl.hidden = kind !== "3d";
    ghostLbl.hidden = kind !== "3d" || !others.length;
    if (kind === "3d") { replay.setHands(hands.checked); replay.setAddress(addrBox.checked); ghostSel.value = ""; }
    const c = data.club || {};
    const src = c.source === "yours" ? "your settings" : c.source === "typical" ? "standard club; a different length goes in Settings › Clubs" : "assumed: no club recorded";
    caption.replaceChildren(fell ? h("b", null, fell + " ") : "",
      "Club rotation from the sensor; the hands' path isn't measured. ",
      c.name ? `${c.name}: ${c.length_in}" long, ${c.loft_deg}° loft, ${c.lie_deg}° lie (${src}). ` : "",
      kind === "3d" && data.head && replay.hasHead ? `Head: ${data.head.name}. ` : "",
      kind === "3d" && replay.headNote ? `Head model not loaded (${replay.headNote}). ` : "",
      kind === "3d" ? "Readouts are estimates; the trail runs gold (slow) to red (fast)." : "",
      data.quality && data.quality.flag === "poor" ? " Drift check: poor." : "");
  }
  async function show3d() {
    if (replay || loading) return loading;
    repWrap.replaceChildren(h("div", { class: "media-empty" }, "Loading the replay…"));
    loading = (async () => {
      try {
        data = await api(`/api/v2orient/${encodeURIComponent(o.sw.session)}/${o.sw.swing}`);
        if (!data.available) throw new Error("no raw swing saved for this swing");
        await mount(view);
      } catch (e) {
        repWrap.replaceChildren(h("div", { class: "media-empty" }, "Replay unavailable: " + e.message));
      }
    })();
    return loading;
  }
  const setMode = (m) => {
    mode = m;
    box.dataset.mode = m;
    if (o.v2) lsSet(MODE_KEY, m);
    caption.hidden = m !== "3d";
    tools.hidden = m !== "3d";
    if (m === "3d") show3d();
    if (m === "3d" && videoEl) videoEl.pause();
  };
  if (o.v2) box.append(seg([["video", "Video", !videoEl], ["3d", "3D"]], mode, setMode, "Show the video or the replay"));
  setMode(mode);

  // play / pause: the button, a tap on the picture, the space bar
  playBtn.addEventListener("click", (e) => { e.stopPropagation(); player.toggle(); });
  S.cleanup.push(player.onPlayState((on) => { playBtn.classList.toggle("on", on); playBtn.setAttribute("aria-label", on ? "Pause" : "Play"); }));
  // swipe left / right = next / previous swing (a tap plays)
  let sx = null, sy = 0;
  box.addEventListener("pointerdown", (e) => { if (e.target.closest("button,a,.seg")) return; sx = e.clientX; sy = e.clientY; });
  box.addEventListener("pointerup", (e) => {
    if (sx == null) return;
    const dx = e.clientX - sx, dy = e.clientY - sy;
    sx = null;
    if (Math.abs(dx) > 60 && Math.abs(dy) < 50) { dx < 0 ? o.onNext && o.onNext() : o.onPrev && o.onPrev(); }
    else if (Math.abs(dx) < 8 && Math.abs(dy) < 8) player.toggle();
  });
  const key = (e) => {
    if (e.target.closest("input,textarea,select,[contenteditable]")) return;
    if (e.key === " ") { e.preventDefault(); player.toggle(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); player.step(-1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); player.step(1); }
  };
  document.addEventListener("keydown", key);
  S.cleanup.push(() => document.removeEventListener("keydown", key));

  const frame = h("div", { class: "media-frame" }, box, thinCurve(o.pts, ev, player), tools, caption);
  if (o.detail !== "simple" && isNum(ev.takeaway) && isNum(ev.top)) {
    frame.append(h("div", { class: "curve-labels" },
      h("span", null, "takeaway"), h("span", null, "top · ", h("b", null, f0(ev.top - ev.takeaway)), " ms back"),
      h("span", null, "impact · ", h("b", null, f0(ev.impact - ev.top)), " ms down")));
  }
  if (o.detail === "full") frame.append(controls(player, ev));
  requestAnimationFrame(() => player.seek(player.t));
  return { el: frame, player, media: { pick, frameTimes } };
}

/** Full detail: playback speed, frame step and jumps to the events. */
function controls(player, ev) {
  const speeds = [[1, "1×"], [0.5, "½×"], [0.25, "¼×"], [0.125, "⅛×"], [0.0625, "1/16×"]];
  const near = (a, b) => Math.abs(a - b) / b < 0.01;
  if (player.video) { const m = speeds.find(([v]) => near(v, player.speed)); if (m) player.setSpeed(m[0]); }
  const sp = h("div", { class: "seg", title: "Playback speed, as a fraction of real time" });
  const mark = () => [...sp.children].forEach((b) => b.classList.toggle("on", near(+b.dataset.v, player.speed)));
  for (const [v, l] of speeds) sp.append(h("button", { "data-v": v, onclick: () => { player.setSpeed(v); mark(); } }, l));
  mark();
  const jump = (label, t) => (isNum(t) ? h("button", { onclick: () => { player.pause(); player.seek(t); } }, label) : null);
  return h("div", { class: "controls media-controls" }, sp,
    h("button", { class: "icon", "aria-label": "Step back", onclick: () => player.step(-1) }, "◀"),
    h("button", { class: "icon", "aria-label": "Step forward", onclick: () => player.step(1) }, "▶"),
    h("span", { class: "spacer" }),
    jump("Address", isNum(ev.takeaway) ? Math.max(player.t0, ev.takeaway - 200) : null), jump("Takeaway", ev.takeaway), jump("Top", ev.top), jump("Impact", ev.impact));
}

export { makeMedia };
