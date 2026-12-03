// Prototype v2.0 swing views: speed, 1 ms tempo, impact, raw sensor and sensor health against each channel's range.
import { getV2Raw } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { clock, cssVar, f0, f1, f2, isNum, sg0, sg1 } from "../core/fmt.js";
import { AXES } from "../lab/raw.js";
import { legend, tile } from "./card.js";
import { makeChart } from "./chart.js";
import { swingPlayerCard } from "./player.js";
import { toeView } from "./views.js";

// ------------------------------------------------------------------ prototype v2.0 swings
// Every v2 measurement is an estimate until a reference session has checked it against the
// notebook's Measurable performance goals (analysis/score_*.py). When one passes, add its
// key here with the session that checked it; the page then tags it "checked".
const V2_CHECKED = {
  // "v2_speed_c_mps": "2026-12-xx radar session",
};
const isV2 = (x) => x && x.board === "v2";
const boardBadge = (x) => isV2(x) ? h("span", { class: "tag v2", title: "prototype v2.0: XIAO nRF52840 + LSM6DSV320X" }, "v2.0") : null;
const v2Tag = (key) => /_experimental$/.test(key) && !V2_CHECKED[key]
  ? h("span", { class: "tag", title: "experimental: sign and scale unchecked until a launch monitor session" }, "experimental")
  : V2_CHECKED[key]
  ? h("span", { class: "tag good", title: "checked against a reference: " + V2_CHECKED[key] }, "checked")
  : h("span", { class: "tag warn", title: "not yet checked against a reference (radar, angle gauge, video, launch monitor)" }, "estimate");
// Setup columns per board: v1 loft/roll from calibrated address gravity, v2 loft/face from the board.
const setupLoft = (x) => (x.address ? x.address.loft_deg : isV2(x) ? x.v2_address_loft_deg : null);
const setupSide = (x) => (x.address ? x.address.roll_deg : isV2(x) ? x.v2_address_face_deg : null);

function v2Tiles(sw) {
  const speeds = [sw.v2_speed_a_mps, sw.v2_speed_b_mps, sw.v2_speed_c_mps].filter(isNum);
  const spread = speeds.length > 1 ? Math.max(...speeds) - Math.min(...speeds) : null;
  return h("div", { class: "grid g4", style: "margin-bottom:16px" },
    tile("Club speed", f1(sw.v2_speed_c_mps), "m/s", isNum(sw.v2_speed_c_mps) ? `${f0(sw.v2_speed_c_mps * 2.23694)} mph · 3 methods within ${f1(spread)} m/s` : "estimate"),
    tile("Tempo at 1 ms", isNum(sw.v2_ratio_1ms) ? f2(sw.v2_ratio_1ms) : "–", isNum(sw.v2_ratio_1ms) ? ": 1" : null,
      `${f0(sw.v2_backswing_1ms)} / ${f0(sw.v2_downswing_1ms)} ms · pause ${f0(sw.v2_pause_ms)} ms`),
    tile("Face at impact", sg1(sw.v2_face_deg), "°", `+ closed · shaft lean ${sg1(sw.v2_shaft_lean_deg)}°`),
    tile("Strike", sw.v2_ball === "yes" ? "ball" : sw.v2_ball === "no" ? "air" : "–", null,
      isNum(sw.v2_impact_shock_g) ? `shock ${f0(sw.v2_impact_shock_g)} g · high-g peak ${f0(sw.v2_hg_peak_g)} g` : "high-g shock"));
}

async function v2PlayerCard(sw) {
  const d = await getV2Raw(sw.session, sw.swing);
  if (!d.available) return null;
  const ev = d.events;
  // the player works on one clock: here the raw block's (ms from its first sample), 1 ms steps
  const pseudo = Object.assign({}, sw, { tempo_start_ms: ev.takeaway, tempo_top_ms: ev.top, tempo_peak_ms: ev.impact });
  const pts = d.points.map((r) => [r[0], r[4]]);
  return swingPlayerCard(pseudo, pts, {
    height: 330, stepMs: 1, title: "Setup to contact · 1 ms", peakLabel: "impact", xLabel: "ms from impact (high-g)",
    eventsLabel: "1 ms takeaway / top (rotation reversal) / impact",
    extraMarkers: [{ t: ev.top_valley, label: "valley top", row: 1 }, { t: ev.finish, label: "finish", row: 1 }],
  });
}

function v2Card(sw) {
  const card = h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "v2 measurements"),
    h("span", { class: "muted small" }, "prototype v2.0 · every number is an estimate until its reference session")));
  if (sw.v2_status && !String(sw.v2_status).startsWith("ok")) card.append(h("div", { class: "note warn" }, "Board: ", sw.v2_status));
  const row = (label, key, val, sub) => h("div", { class: "hrow" }, h("span", null, label, sub ? h("span", { class: "muted small" }, " · " + sub) : null),
    h("span", null, val, " ", key ? v2Tag(key) : ""));
  const group = (title, ...rows) => h("div", { style: "margin-top:12px" }, h("h3", { style: "margin-bottom:4px" }, title), ...rows);
  const ok = [sw.v2_speed_a_mps, sw.v2_speed_b_mps, sw.v2_speed_c_mps].filter(isNum);
  const pkd = isNum(sw.v2_speed_c_peak_ms) && isNum(sw.v2_impact_ms) ? Math.round(sw.v2_speed_c_peak_ms - sw.v2_impact_ms) : null;
  const pk = pkd == null ? "–" : pkd === 0 ? "0" : sg0(pkd);          // no "−0"
  card.append(
    group("Club speed at impact",
      row("(c) integrated acceleration", "v2_speed_c_mps", `${f1(sw.v2_speed_c_mps)} m/s`, "the main estimate"),
      row("(a) rotation × grip-to-face length + grip speed", "v2_speed_a_mps", `${f1(sw.v2_speed_a_mps)} m/s`, "needs club settings"),
      row("(b) centripetal ÷ rotation rate", "v2_speed_b_mps", `${f1(sw.v2_speed_b_mps)} m/s`, "no club length needed"),
      row("Spread of the three", null, ok.length > 1 ? `${f1(Math.max(...ok) - Math.min(...ok))} m/s` : "–", "large = a model is off"),
      row("Peak speed (c)", "v2_speed_c_peak_mps", `${f1(sw.v2_speed_c_peak_mps)} m/s at ${pk} ms`, "time vs impact")),
    group("Address (still, before the takeaway)",
      h("div", { class: "setup", style: "margin:4px 0 8px;max-width:300px" },
        h("figure", null, toeView(sw.v2_address_loft_deg), h("figcaption", null, h("b", null, f1(sw.v2_address_loft_deg) + "°"), "loft (face from vertical)"))),
      row("Loft", "v2_address_loft_deg", `${f1(sw.v2_address_loft_deg)}°`, "face normal from level"),
      row("Lie", "v2_address_lie_deg", `${f1(sw.v2_address_lie_deg)}°`, "shaft from level"),
      row("Face", "v2_address_face_deg", `${sg1(sw.v2_address_face_deg)}°`, "+ closed vs square to the shaft (not aim at the target)")),
    group("Impact",
      row("Face angle", "v2_face_deg", `${sg1(sw.v2_face_deg)}°`, "vs address"),
      row("Dynamic loft", "v2_dyn_loft_deg", `${f1(sw.v2_dyn_loft_deg)}°`),
      row("Dynamic lie", "v2_dyn_lie_deg", `${f1(sw.v2_dyn_lie_deg)}°`),
      row("Shaft lean", "v2_shaft_lean_deg", `${sg1(sw.v2_shaft_lean_deg)}°`, "+ forward"),
      row("Face rotation rate", "v2_face_rate_dps", `${f0(sw.v2_face_rate_dps)} °/s`, "closing rate at impact"),
      row("Strike", "v2_ball", sw.v2_ball === "yes" ? `ball · ${f0(sw.v2_impact_shock_g)} g shock` : "air swing", "from the high-g jump")),
    group("Phases at 1 ms",
      row("Backswing / downswing", "v2_backswing_1ms", `${f0(sw.v2_backswing_1ms)} / ${f0(sw.v2_downswing_1ms)} ms`, "top = rotation reversal"),
      row("Tempo ratio", "v2_ratio_1ms", f2(sw.v2_ratio_1ms) + " : 1", `v1 method (5 ms): ${f2(sw.tempo_ratio)}`),
      row("Pause at the top / transition", "v2_pause_ms", `${f0(sw.v2_pause_ms)} / ${f0(sw.v2_transition_ms)} ms`),
      row("Backswing turn / face roll", "v2_backswing_turn_deg", `${f0(sw.v2_backswing_turn_deg)}° / ${f0(sw.v2_backswing_roll_deg)}°`)),
    group("Experimental (sign and scale unchecked until a launch monitor)",
      row("Club path", "v2_path_deg_experimental", `${sg1(sw.v2_path_deg_experimental)}°`),
      row("Attack angle", "v2_attack_deg_experimental", `${sg1(sw.v2_attack_deg_experimental)}°`)));
  return card;
}

// Ranges from the swing's own report (cfg_*_fs) and the raw header's LSBs, not from memory.
function v2HealthCard(sw, raw) {
  const card = h("div", { class: "card" }, h("h2", null, "Sensor health (v2)"));
  const fsG = sw.cfg_gyro_fs_dps || (raw && raw.fs.gyro_dps) || 4000;
  const fsL = sw.cfg_xl_fs_g || (raw && raw.fs.lowg_g) || 16;
  const fsH = sw.cfg_hg_fs_g || (raw && raw.fs.highg_g) || 320;
  const mx = sw.max_axis_dps, pct = isNum(mx) ? mx / fsG : null;
  const cls = sw.gyro_clip_samples > 0 || pct >= 0.95 ? "bad" : pct >= 0.8 ? "warn" : "";
  const good = (cond, yes, no, bad = "bad") => h("span", { class: "tag " + (cond ? "good" : bad) }, cond ? yes : no);
  const rowEl = (label, val, tagEl, gauge) => h("div", { class: "hrow" }, h("span", null, label), h("span", null, val, " ", tagEl || ""), gauge || null);
  const gauge = (v, fs) => isNum(v) ? h("div", { class: "gauge" }, h("span", { class: v / fs >= 0.95 ? "bad" : v / fs >= 0.8 ? "warn" : "", style: `width:${Math.min(100, (v / fs) * 100)}%` })) : null;
  card.append(...[
    rowEl(`Largest gyro axis (±${f0(fsG)} °/s)`, f0(mx) + " °/s", isNum(pct) ? h("span", { class: "tag " + (cls || "good") }, `${f0((1 - pct) * 100)}% headroom`) : null, gauge(mx, fsG)),
    rowEl("Gyro clip samples", f0(sw.gyro_clip_samples), good(!(sw.gyro_clip_samples > 0), "none", "clipped")),
    rowEl(`Low-g accel peak (±${f0(fsL)} g) / clip samples`, `${f1(sw.accel_peak_g)} g · ${f0(sw.accel_clip_samples)}`,
      sw.accel_clip_samples > 0 ? h("span", { class: "tag", title: "the low-g channel clips mid-swing by design; the high-g channel covers it" }, "clips (expected)") : h("span", { class: "tag good" }, "none")),
    rowEl(`High-g peak (±${f0(fsH)} g) / clip samples`, `${f0(sw.v2_hg_peak_g)} g · ${f0(sw.v2_hg_clip_samples)}`, good(!(sw.v2_hg_clip_samples > 0), "none", "clipped"), gauge(sw.v2_hg_peak_g, fsH)),
    rowEl("Sample gaps (FIFO)", f0(sw.v2_sample_gaps), good(!(sw.v2_sample_gaps > 0), "none", "gaps", "warn")),
    rowEl("FIFO overruns", f0(sw.timing_overruns), good(!(sw.timing_overruns > 0), "none", "samples lost", "warn")),
    rowEl("SPI read failures", f0(sw.bus_read_failures), good(!(sw.bus_read_failures > 0), "ok", "check wiring")),
    rowEl("Raw capture", sw.v2_capture || "–", good(!sw.v2_capture || String(sw.v2_capture).startsWith("ok"), "ok", String(sw.v2_capture || "").startsWith("cut short") ? "cut short" : "short", "warn")),
    isNum(sw.v2_sensor_resets) ? rowEl("Sensor restarts while armed", f0(sw.v2_sensor_resets),
      sw.v2_sensor_resets > 0 ? h("span", { class: "tag bad", title: "the sensor reset and the board restarted it; a loose power connection to the sensor. Each restart leaves a gap in the data." }, "check sensor power") : h("span", { class: "tag good" }, "none")) : null,
    rowEl("Temperature / battery", `${f1(sw.v2_temp_c)} °C · ${isNum(sw.v2_battery_v) ? f2(sw.v2_battery_v) + " V" : "–"}`),
    rowEl("Gyro bias at arming", `${f2(sw.gyro_bias_dps_x)} / ${f2(sw.gyro_bias_dps_y)} / ${f2(sw.gyro_bias_dps_z)} °/s`),
    rowEl("Firmware", sw.fw || "–"),
    sw.v2_status ? rowEl("Analysis", String(sw.v2_status), good(String(sw.v2_status).startsWith("ok"), "ok", "check", "warn")) : null,
    isNum(sw.v2_analysis_ms) ? rowEl("Analysis time on the board", `${f0(sw.v2_analysis_ms)} ms`) : null,
    isNum(sw.v2_clock_check_ppm) ? rowEl("Sensor clock vs the board's crystal", `${sw.v2_clock_check_ppm > 0 ? "+" : ""}${f0(sw.v2_clock_check_ppm)} ppm`,
      h("span", { class: "tag", title: "after the sensor's own freq_fine correction; the bench boards read about +834 ppm (freq_fine has 0.13 % steps)" }, Math.abs(sw.v2_clock_check_ppm) <= 1500 ? "within ±1500" : "large")) : null,
    raw && raw.available ? rowEl("Raw sample spacing", `${f2(raw.sample_ms)} ms (${f0(raw.odr_hz)} Hz) · ${f0(raw.gaps)} gap(s) in the file`) : null,
  ].filter(Boolean));            // rows without data are left out (DOM append would print "null")
  return card;
}

async function v2RawCard(sw) {
  const d = await getV2Raw(sw.session, sw.swing);
  if (!d.available) return h("p", { class: "muted" }, "No raw swing saved for this swing (raw_NN.csv).");
  const P = d.points, imp = isNum(d.events.impact) ? d.events.impact : P[P.length - 1][0];
  const x0 = P[0][0] - imp, x1 = P[P.length - 1][0] - imp;
  const marks = [{ x: 0, label: "impact", color: cssVar("--down-ink") }];
  for (const [k, l] of [["takeaway", "takeaway"], ["top", "top"]]) if (isNum(d.events[k])) marks.push({ x: d.events[k] - imp, label: l, color: cssVar("--muted"), dash: true });
  const host = h("div");
  const common = { x: [x0, x1], xLabel: "ms from impact", xFmt: (v) => (v > 0 ? "+" : "") + f0(v) };
  const box = (title, sub) => { const el = h("div", { style: "margin-top:10px" }, h("h3", { style: "margin-bottom:2px" }, title, h("span", { class: "muted small" }, " " + sub))); host.append(el); return el; };
  const gm = Math.max(...P.map((r) => Math.max(Math.abs(r[1]), Math.abs(r[2]), Math.abs(r[3]), r[4])));
  const glim = Math.min(d.clip.gyro_dps * 1.05, gm * 1.1);
  makeChart(box("Gyro, each axis", `°/s, 1 ms means · clips at ±${f0(d.clip.gyro_dps)}`), { ...common, height: 230, y: [-glim, glim],
    series: [0, 1, 2].map((k) => ({ pts: P.map((r) => [r[0] - imp, r[1 + k]]), color: AXES[k].color, width: 1.2, gap: 30 })), markers: marks, yLabel: "°/s" });
  host.append(legend(AXES.map((a) => ({ label: a.label, color: a.color }))));
  const lm = Math.max(...P.map((r) => r[6]));
  makeChart(box("Low-g accel |a|", `g, largest per ms · ±${f0(d.fs.lowg_g)} g per axis (clips mid-swing by design)`), { ...common, height: 150,
    y: [0, Math.max(2, Math.ceil(lm * 1.1))], series: [{ pts: P.map((r) => [r[0] - imp, r[6]]), color: "var(--series-3)", width: 1.4, gap: 30 }], markers: [...marks, { x: x0, color: "transparent" }], yLabel: "g" });
  const hm = Math.max(...P.map((r) => r[7]));
  makeChart(box("High-g accel |a|", `g, largest per ms · clips at ±${f0(d.clip.highg_g)} g per axis`), { ...common, height: 150,
    y: [0, Math.max(20, Math.ceil(hm * 1.1 / 10) * 10)], series: [{ pts: P.map((r) => [r[0] - imp, r[7]]), color: "var(--series-2)", width: 1.4, gap: 30 }], markers: marks, yLabel: "g" });
  host.append(h("p", { class: "muted small", style: "margin:8px 0 0" },
    `${d.file}: ${f0(d.rows)} samples at ${f0(d.odr_hz)} Hz, shown at 1 ms. Axes: x heel, y up, z face (sensor frame), bias at arming removed.`));
  return host;
}

export { V2_CHECKED, boardBadge, isV2, setupLoft, setupSide, v2Card, v2HealthCard, v2PlayerCard, v2RawCard, v2Tag, v2Tiles };
