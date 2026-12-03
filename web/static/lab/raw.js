// Lab > Raw captures: every raw 1 kHz capture, each gyro axis, the sketch's events replayed on it, and a synced video.
import { api } from "../core/api.js";
import { $, h, s } from "../core/dom.js";
import { cssVar, f0, f1, f2, fileName, fmtWhen, isNum, sg0, sg1 } from "../core/fmt.js";
import { S } from "../core/state.js";
import { camIcon, cardBody, fold, legend, slimTable, tile } from "../ui/card.js";
import { PHASES, makeChart, phaseAt } from "../ui/chart.js";
import { Player } from "../ui/player.js";
import { analyseButton, videoDropCard } from "../ui/video.js";

// ------------------------------------------------------------------ raw 1 kHz captures (step 8)
const AXES = [
  { i: 1, label: "gx · heel axis", color: "var(--axis-x)" },
  { i: 2, label: "gy · up axis", color: "var(--axis-y)" },
  { i: 3, label: "gz · face axis", color: "var(--axis-z)" },
];
const rawHref = (name, n) => `#/lab/raw/${encodeURIComponent(name)}` + (n ? `/${n}` : "");

async function pageRawList(main) {
  const d = await api("/api/raw/captures");
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Raw captures"),
    h("p", { class: "lede" },
      "Every axis at 1 kHz (the sketch's raw mode, files in data/raw/*.csv). Each swing is timed with the sketch's own swing-mode method replayed on the raw data. ",
      "Captures with a video in data/video/raw_video.csv play in sync and are compared with the video."))));
  if (!d.captures.length) { main.append(h("div", { class: "card empty" }, "No raw captures yet. Record one on the Record page.")); return; }
  const tb = h("tbody");
  for (const c of d.captures) {
    const sw = c.swings || [];
    const swText = sw.length ? sw.map((x) => isNum(x.ratio) ? f2(x.ratio) : h("span", { class: "tag warn", title: x.error || "" }, "cut off")) : h("span", { class: "muted" }, "none");
    tb.append(h("tr", { class: "click", onclick: () => { location.hash = rawHref(c.name); } },
      h("td", null, h("b", null, c.name)),
      h("td", null, fmtWhen(c.modified)),
      h("td", { class: "r x" }, isNum(c.duration_ms) ? f1(c.duration_ms / 1000) + " s" : "–"),
      h("td", { class: "r x" }, c.recording ? h("span", { class: "tag warn" }, "recording") : isNum(c.lost) ? h("span", { class: "tag " + (c.lost ? "warn" : "good") }, f0(c.lost)) : "–"),
      h("td", null, h("span", { class: "row", style: "gap:6px;flex-wrap:wrap" }, sw.length ? `${sw.length} ·` : "", swText.flat ? swText.flat().map((x, i) => [i ? " " : "", x]) : swText)),
      h("td", null, c.video ? camIcon() : ""),
      h("td", { class: "r x" }, f0(c.peak_dps)),
      h("td", { class: "r x" }, f0(c.max_axis_dps)),
      h("td", { class: "r x" }, f0(c.accel_clip_samples)),
      h("td", { class: "x" }, c.btn ? h("span", { class: "tag good" }, `${c.btn}×`) : h("span", { class: "muted small" }, "not pressed"))));
  }
  main.append(h("div", { class: "card" }, slimTable(h("table", null,
    h("thead", null, h("tr", null, h("th", null, "Capture"), h("th", null, "Saved"), h("th", { class: "r x" }, "Length"),
      h("th", { class: "r x" }, "Samples lost"), h("th", null, "Swings · tempo ratio"), h("th", null, "Video"), h("th", { class: "r x" }, "Peak rate °/s"),
      h("th", { class: "r x" }, "Largest axis °/s"), h("th", { class: "r x" }, "Accel clip samples"), h("th", { class: "x" }, "Button"))),
    tb))));
}

async function pageRaw(main, name, n) {
  const d = await api(`/api/raw/capture/${encodeURIComponent(name)}`);
  main.append(h("div", { class: "crumbs" }, h("a", { href: "#/lab/raw" }, "Raw captures"), " / ", name));
  if (d.error) { main.append(h("div", { class: "note bad" }, d.error)); return; }
  const swings = d.swings || [];
  const sw = swings.find((x) => x.n === n) || swings[0] || null;
  const vid0 = sw ? (d.videos || []).find((v) => v.swing === sw.n) : null;
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, d.name),
    h("div", { class: "idline" }, h("span", null, `${f1(d.duration_ms / 1000)} s at 1 kHz`),
      vid0 ? h("span", { class: "tag vid", title: vid0.video }, camIcon(), " ", fileName(vid0.video)) : h("span", { class: "tag" }, "no video"),
      h("span", { class: "mono muted" }, d.file))),
    swings.length > 1 ? h("div", { class: "seg" }, swings.map((x) => h("button", { class: x === sw ? "on" : "", onclick: () => { location.hash = rawHref(d.name, x.n); } }, `Swing ${x.n}`))) : null));
  const pct = d.max_axis_dps / 2000;
  main.append(h("div", { class: "grid g4", style: "margin-bottom:16px" },
    tile("Tempo ratio", sw && isNum(sw.ratio) ? f2(sw.ratio) : "–", sw && isNum(sw.ratio) ? ": 1" : null, sw && isNum(sw.ratio) ? "sketch method on raw data" : "not found"),
    tile("Backswing", sw ? f0(sw.back) : "–", "ms"),
    tile("Downswing", sw ? f0(sw.down) : "–", "ms"),
    tile("Peak rate", f0(sw ? sw.peak_dps : d.peak_dps), "°/s", "filtered as in the sketch")));
  if (!d.btn_presses.length) main.append(h("div", { class: "note", style: "margin-bottom:16px" }, "The club button wasn't pressed in this capture, so address isn't marked."));
  const ov = d.overview;
  main.append(fold("Whole capture", `${swings.length} swing${swings.length === 1 ? "" : "s"} found · ${d.lost ? f0(d.lost) + " samples lost over USB" : "no samples lost"}`, () => {
    const host = h("div");
    host.append(h("div", { class: "grid g6", style: "margin-bottom:12px" },
      tile("Length", f1(d.duration_ms / 1000), "s"),
      tile("Samples lost", f0(d.lost), null, d.lost ? `${d.gaps} gap${d.gaps > 1 ? "s" : ""} (USB)` : "none", d.lost ? "warn" : ""),
      tile("Swings", swings.length, null, swings.filter((x) => isNum(x.ratio)).length + " timed"),
      tile("Peak rate", f0(d.peak_dps), "°/s", "whole capture"),
      tile("Largest gyro axis", f0(d.max_axis_dps), "°/s", `${f0((1 - pct) * 100)} % headroom to ±2000`),
      tile("Accel clip samples", f0(d.accel_clip_samples), null, "±16 g range")));
    const ch = h("div");
    host.append(ch);
    makeChart(ch, {
      height: 170, x: [0, d.duration_ms], y: [0, Math.ceil(Math.max(400, ...ov.map((p) => p[1])) / 500) * 500],
      series: [{ pts: ov.map((p) => [p[0], p[1]]), color: cssVar("--curve"), width: 1.4, gap: 60 }],
      bands: sw && isNum(sw.takeaway_ms) ? [{ x0: sw.takeaway_ms, x1: sw.impact_ms, fill: "--back" }] : [],
      markers: [...swings.map((x) => ({ x: x.peak_ms, label: `swing ${x.n}`, color: cssVar(x === sw ? "--down-ink" : "--muted") })),
        ...d.btn_presses.map((t) => ({ x: t, label: "button", color: cssVar("--accent"), row: 1 }))],
      xLabel: "s from the start of the capture", yLabel: "rotation rate °/s (max per 20 ms)", xFmt: (v) => f1(v / 1000),
    });
    host.append(h("p", { class: "muted small", style: "margin:8px 0 0" }, `${f0(d.rows)} samples · gyro bias ${d.bias_dps.map(f2).join(" / ")} °/s from the stillest 0.5 s (at ${f1(d.bias_at_ms / 1000)} s, wobble ${f1(d.bias_wobble_dps)} °/s).`));
    return host;
  }, { style: "margin-bottom:16px" }));
  if (!sw) { main.append(h("div", { class: "card empty" }, "No swing in this capture (nothing above 600 °/s).")); return; }
  const vid = (d.videos || []).find((v) => v.swing === sw.n) || null;
  main.append(await rawSwingCard(d, sw, vid));
  if (vid && isNum(vid.video_ratio)) {
    const ok = Math.abs(vid.err_ratio_pct) <= d.goals.ratio[1];
    main.append(fold("Video vs sensor", [`tempo ${sg1(vid.err_ratio_pct)} % off the video `, h("span", { class: "tag " + (ok ? "good" : "bad") }, ok ? `within ±${d.goals.ratio[1]} %` : `outside ±${d.goals.ratio[1]} %`)],
      () => cardBody(rawVideoCompare(sw, vid, d.goals))));
  }
  if (!vid && isNum(sw.ratio)) main.append(videoDropCard({ raw: d.name, swing: sw.n }, { title: "Add a video of this swing" }));
  if (vid && vid.auto) main.append(h("div", { style: "margin-top:10px" }, analyseButton({ raw: d.name, swing: sw.n }, vid.video, vid.fps || 240, "Analyse the video again")));
}

async function rawSwingCard(d, sw, vid) {
  const card = h("div", { class: "card" });
  const W = sw.window;                         // [t, gx, gy, gz, |g|, |a|, sketch filter]
  const peak = isNum(sw.impact_ms) ? sw.impact_ms : sw.peak_ms;
  const rel = (t) => t - peak;
  const pseudo = { tempo_start_ms: sw.takeaway_ms, tempo_top_ms: sw.top_ms, tempo_peak_ms: peak };
  const pts = W.map((r) => [r[0], r[4]]);
  let pick = null, frameTimes = null, videoEl = null;
  if (vid && isNum(vid.impact_ms)) {
    frameTimes = (await api(`/api/video_frames?path=${encodeURIComponent(vid.video)}`)).frame_times;
    if (frameTimes) {
      pick = { fps: vid.fps, impact_ms: vid.impact_ms };
      videoEl = h("video", { src: "/media/" + vid.video.replace(/^data\/video\//, "").split("/").map(encodeURIComponent).join("/"), muted: true, playsinline: true, preload: "auto" });
      videoEl.muted = true;
    }
  }
  const x0 = rel(W[0][0]), x1 = rel(W[W.length - 1][0]);
  const bands = [], markers = [], amarks = [];
  if (isNum(sw.takeaway_ms)) {
    const b = [x0, rel(sw.takeaway_ms), rel(sw.top_ms), 0, x1];
    PHASES.forEach((p, i) => bands.push({ x0: b[i], x1: b[i + 1], fill: p.fill }));
    markers.push({ x: rel(sw.takeaway_ms), label: "takeaway", color: cssVar("--back-ink") }, { x: rel(sw.top_ms), label: "top", color: cssVar("--ink") }, { x: 0, label: "peak", color: cssVar("--down-ink") });
  } else markers.push({ x: 0, label: "peak", color: cssVar("--down-ink") });
  if (vid && vid.video_on_sensor) {
    const vm = vid.video_on_sensor;
    markers.push({ x: rel(vm.takeaway), label: "video takeaway", color: cssVar("--video-ink"), dash: true, row: 1 },
      { x: rel(vm.top), label: "video top", color: cssVar("--video-ink"), dash: true, row: 2 },
      { x: rel(vm.impact), label: "video impact", color: cssVar("--video-ink"), dash: true, row: 3 });
  }
  for (const m of markers) amarks.push({ x: m.x, color: m.color, dash: m.dash });
  const lo = Math.min(...W.map((r) => Math.min(r[1], r[2], r[3])));
  const hi = Math.max(...W.map((r) => r[4]));
  const shown = new Set(["mag", "x", "y", "z"]);
  const series = () => [
    ...AXES.filter((a) => shown.has("xyz"[a.i - 1])).map((a) => ({ pts: W.map((r) => [rel(r[0]), r[a.i]]), color: a.color, width: 1.3, gap: 3 })),
    ...(shown.has("ema") ? [{ pts: W.map((r) => [rel(r[0]), r[6]]), color: cssVar("--muted"), width: 1.6, dash: "5 3", gap: 3 }] : []),
    ...(shown.has("mag") ? [{ pts: W.map((r) => [rel(r[0]), r[4]]), color: cssVar("--curve"), width: 2, gap: 3 }] : []),
  ];
  const cfg = {
    height: 320, x: [x0, x1], y: [Math.floor(Math.min(0, lo) * 1.08 / 100) * 100, Math.ceil(hi * 1.08 / 100) * 100],
    series: series(), bands, markers, xLabel: "ms from peak (impact proxy)", yLabel: "gyro °/s (bias removed)",
    xFmt: (v) => (v > 0 ? "+" : "") + f0(v), cursorSeries: 0,
  };
  const acfg = {
    height: 150, x: [x0, x1], y: [0, Math.max(30, Math.ceil(Math.max(...W.map((r) => r[5])) / 5) * 5)],
    series: [{ pts: W.map((r) => [rel(r[0]), r[5]]), color: "var(--series-2)", width: 1.4, gap: 3 }],
    bands: [{ x0, x1, fill: "--addr" }], markers: [...amarks, { x: x0, color: "transparent" }],
    xLabel: "ms from peak", yLabel: "|accel| g", xFmt: (v) => (v > 0 ? "+" : "") + f0(v), cursorSeries: 0,
  };
  const chartHost = h("div"), accHost = h("div");
  const phaseEl = h("span", { class: "phase" });
  const tEl = h("b"), mEl = h("b"), xEl = h("b"), yEl = h("b"), zEl = h("b"), aEl = h("b"), fEl = h("b");
  const readout = h("div", { class: "readout" }, phaseEl, h("span", { class: "kv" }, "time", tEl), h("span", { class: "kv" }, "|gyro|", mEl),
    h("span", { class: "kv" }, "x", xEl), h("span", { class: "kv" }, "y", yEl), h("span", { class: "kv" }, "z", zEl), h("span", { class: "kv" }, "|accel|", aEl),
    videoEl ? h("span", { class: "kv" }, "video frame", fEl) : null);
  const badge = h("span", { class: "badge" });
  const playBtn = h("button", { class: "primary", title: "Play / pause (space)" }, "▶ Play");
  let player, chart, achart;
  const rowAt = (t) => {
    let lo2 = 0, hi2 = W.length - 1;
    if (t <= W[0][0] || t >= W[hi2][0]) return null;
    while (hi2 - lo2 > 1) { const m = (lo2 + hi2) >> 1; if (W[m][0] <= t) lo2 = m; else hi2 = m; }
    return W[lo2];
  };
  const onTime = (t, frame) => {
    chart && chart.setCursor(t - peak); achart && achart.setCursor(t - peak);
    const ph = phaseAt(pseudo, t);
    phaseEl.replaceChildren(ph ? h("i", { style: `background:var(${ph.ink})` }) : null, ph ? ph.name : "Swing");
    tEl.textContent = sg0(t - peak) + " ms";
    const r = rowAt(t);
    mEl.textContent = r ? f0(r[4]) + " °/s" : "–"; xEl.textContent = r ? f0(r[1]) : "–"; yEl.textContent = r ? f0(r[2]) : "–"; zEl.textContent = r ? f0(r[3]) : "–";
    aEl.textContent = r ? f1(r[5]) + " g" : "–";
    if (frame != null) { fEl.textContent = "#" + Math.round(frame); badge.textContent = sg0(t - peak) + " ms"; }
  };
  const scrub = (x) => player && (player.pause(), player.seek(x + peak));
  cfg.onScrub = scrub; acfg.onScrub = scrub;
  const drawMain = () => { chartHost.replaceChildren(); cfg.series = series(); cfg.cursorSeries = Math.max(0, cfg.series.length - 1); chart = makeChart(chartHost, cfg); if (player) chart.setCursor(player.t - peak); };
  drawMain();
  achart = makeChart(accHost, acfg);
  player = new Player({ pts, sw: pseudo, video: videoEl, pick, frameTimes, onTime });
  player.onState = (on) => { playBtn.textContent = on ? "❚❚ Pause" : "▶ Play"; };
  S.cleanup.push(() => player.destroy());
  const speeds = [[1, "1×"], [0.5, "½×"], [0.25, "¼×"], [0.125, "⅛×"], [0.0625, "1/16×"]];
  const seg = h("div", { class: "seg", title: "Playback speed, as a fraction of real time" });
  const near = (a, b) => Math.abs(a - b) / b < 0.01;
  const markSpeed = () => [...seg.children].forEach((b) => b.classList.toggle("on", near(+b.dataset.v, player.speed)));
  for (const [v, label] of speeds) seg.append(h("button", { "data-v": v, onclick: () => { player.setSpeed(v); markSpeed(); } }, label));
  markSpeed();
  const jump = (label, t, cls) => isNum(t) ? h("button", { class: cls || "", onclick: () => { player.pause(); player.seek(t); } }, label) : null;
  const vm = vid && vid.video_on_sensor;
  const toggles = h("div", { class: "row", style: "gap:12px;flex-wrap:wrap;font-size:12px" },
    [["mag", "|gyro| (raw)", cssVar("--curve")], ["x", AXES[0].label, AXES[0].color], ["y", AXES[1].label, AXES[1].color], ["z", AXES[2].label, AXES[2].color], ["ema", "sketch's filtered rate", cssVar("--muted")]].map(([k, label, color]) => {
      const box = h("input", { type: "checkbox" }); box.checked = shown.has(k);
      box.addEventListener("change", () => { box.checked ? shown.add(k) : shown.delete(k); drawMain(); });
      return h("label", { style: "display:inline-flex;gap:5px;align-items:center;cursor:pointer" }, box, h("i", { style: `display:inline-block;width:14px;height:3px;border-radius:2px;background:${color}` }), label);
    }));
  const controls = h("div", { class: "controls" }, playBtn,
    h("button", { class: "icon", title: "Step back (←)", onclick: () => player.step(-1) }, "◀"),
    h("button", { class: "icon", title: "Step forward (→)", onclick: () => player.step(1) }, "▶"),
    seg, h("span", { class: "spacer" }),
    jump("Takeaway", sw.takeaway_ms), jump("Top", sw.top_ms), jump("Peak", peak),
    vm ? jump("Video top", vm.top) : null);
  playBtn.addEventListener("click", () => player.toggle());
  const lg = legend([
    ...PHASES.map((p) => ({ label: p.name, color: `var(${p.fill === "--addr" ? "--line" : p.fill})`, box: true })),
    { label: "sketch takeaway / top / peak", color: cssVar("--back-ink") },
    vm ? { label: "video picks (dashed, lined up at impact)", color: cssVar("--video-ink") } : null,
  ].filter(Boolean));
  const right = h("div", null, readout, toggles, chartHost, accHost, lg, controls);
  card.append(
    h("div", { class: "card-head" }, h("h2", null, `Swing ${sw.n}: every axis at 1 kHz`),
      videoEl ? h("span", { class: "tag vid" }, `video ${vid.auto ? "auto-synced" : "synced"} at impact · ${f0(vid.fps)} fps`) : h("span", { class: "muted small" }, "drag on a chart to scrub")),
    sw.error ? h("div", { class: "note warn", style: "margin-bottom:10px" }, "Tempo not found: ", sw.error) : "",
    videoEl ? h("div", { class: "player" }, h("div", { class: "vidbox" }, videoEl, badge), right) : h("div", { class: "player novideo" }, right),
    h("p", { class: "muted small", style: "margin:10px 0 0" },
      `Axes as mounted: x → heel, y → up, z → out of the face toward the target. The accelerometer is limited to ±16 g per axis; this swing has ${f0(sw.accel_clip_samples)} clipped samples` +
      (sw.lost_samples ? `, and ${f0(sw.lost_samples)} samples were lost over USB in this window.` : ".")),
  );
  const key = (e) => {
    if (e.target.closest("input,textarea,select")) return;
    if (e.key === " ") { e.preventDefault(); player.toggle(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); player.step(-1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); player.step(1); }
  };
  document.addEventListener("keydown", key);
  S.cleanup.push(() => document.removeEventListener("keydown", key));
  requestAnimationFrame(() => player.seek(isNum(sw.takeaway_ms) ? sw.takeaway_ms - 300 : peak - 1500));
  return card;
}

function rawVideoCompare(sw, v, g) {
  const tag = (val, lim, fmt, unit) => h("span", { class: "tag " + (Math.abs(val) <= lim ? "good" : "bad"), title: `goal: every swing within ±${lim}${unit}` }, fmt(val) + unit);
  const row = (label, video, sensor, err, lim, fmt, unit) => h("tr", null, h("td", null, label), h("td", { class: "r" }, video), h("td", { class: "r" }, sensor),
    h("td", { class: "r" }, tag(err, lim, fmt, unit)), h("td", { class: "r muted" }, `±${lim}${unit}`));
  return h("div", { class: "card", style: "margin-top:16px" },
    h("div", { class: "card-head" }, h("h2", null, "Sensor vs video"), h("span", { class: "muted small" }, "goals from Notebook / Measurable performance goals (every swing)")),
    h("div", { class: "tbl-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, ""), h("th", { class: "r" }, "Video"), h("th", { class: "r" }, "Sensor (sketch method)"), h("th", { class: "r" }, "Error"), h("th", { class: "r" }, "Goal"))),
      h("tbody", null,
        row("Backswing", f0(v.video_back) + " ms", f0(sw.back) + " ms", v.err_back, g.back[1], sg0, " ms"),
        row("Downswing", f0(v.video_down) + " ms", f0(sw.down) + " ms", v.err_down, (g.down || g.back)[1], sg0, " ms"),
        row("Tempo ratio", f2(v.video_ratio), f2(sw.ratio), v.err_ratio_pct, g.ratio[1], sg1, " %")))),
    h("p", { class: "muted small", style: "margin:8px 0 0" },
      `Error = sensor − video. The video started ${f2(Math.abs(v.offset_ms) / 1000)} s ${v.offset_ms > 0 ? "after" : "before"} the capture (lined up at impact). `,
      v.auto ? "Video picks: automatic (vsync.js). " : v.method ? `Video picks: ${v.method}. ` : "", v.notes || ""));
}

export { AXES, pageRaw, pageRawList, rawHref, rawSwingCard, rawVideoCompare };
