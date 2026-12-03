// Swing tables and overlay charts, with tags for any health problems (clipping, failed reads, overruns).
import { getProfile } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { clock, f0, f1, f2, fileName, isNum, mean, rollWord, sg1 } from "../core/fmt.js";
import { info, swingFull, swingHref, swingName } from "../core/state.js";
import { camIcon, legend, slimTable } from "./card.js";
import { PALETTE, makeChart, peakOf } from "./chart.js";
import { boardBadge, isV2, setupLoft, setupSide } from "./v2.js";
import { addressScatter, faceView, toeView } from "./views.js";

function issueTags(x) {
  const tags = [];
  if (x.dry_run) tags.push(h("span", { class: "tag", title: "a synthetic swing sent through the board's pipeline ('S'), not the sensor: left out of the Player pages" }, "dry run"));
  if (x.gyro_clip_samples > 0) tags.push(h("span", { class: "tag bad" }, "gyro clip"));
  if (x.i2c_read_failures > 0) tags.push(h("span", { class: "tag bad" }, `${isV2(x) ? "bus" : "I²C"} ×${x.i2c_read_failures}`));
  if (x.bus_read_failures > 0) tags.push(h("span", { class: "tag bad" }, `SPI ×${x.bus_read_failures}`));
  if (x.timing_overruns > 0) tags.push(h("span", { class: "tag warn" }, "overrun"));
  if (x.v2_hg_clip_samples > 0) tags.push(h("span", { class: "tag bad" }, "high-g clip"));
  if (x.v2_sensor_resets > 0) tags.push(h("span", { class: "tag bad", title: "the sensor reset and was restarted while armed: check its power connection" }, `sensor restart ×${x.v2_sensor_resets}`));
  if (x.v2_sample_gaps > 0) tags.push(h("span", { class: "tag warn" }, "sample gaps"));
  if (x.v2_capture && !String(x.v2_capture).startsWith("ok")) tags.push(h("span", { class: "tag warn" }, "short capture"));
  return tags;
}

/** Swings table: name, time, tempo and video up front; peak, loft, roll, recording file and notes under "Show all columns". */
function swingsTable(rows, opts = {}) {
  const t = h("table", null, h("thead", null, h("tr", null,
    h("th", null, "Swing"), h("th", null, "Time"),
    h("th", { class: "r" }, "Tempo"), h("th", { class: "r" }, "Back / down ms"), h("th", null, "Video"),
    h("th", { class: "r x" }, "Peak °/s"), h("th", { class: "r x" }, "1 ms ratio"), h("th", { class: "r x" }, "Loft °"),
    h("th", { class: "r x", title: "v1: roll heel/toe up · v2: face closed (+) / open vs square to the shaft" }, "Roll / face °"),
    h("th", { class: "x" }, "Recorded as"), h("th", { class: "x" }, "Notes"), h("th", null, ""))));
  const tb = h("tbody");
  for (const x of rows) {
    const vid = x.video || (info(x.session, x.swing) || {}).video;
    tb.append(h("tr", { class: "click" + (opts.active === x.swing ? " on" : ""), onclick: () => { location.hash = swingHref(x.session, x.swing); } },
      h("td", null, h("b", null, opts.showDay ? swingFull(x.session, x.swing) : swingName(x.session, x.swing)), isV2(x) ? [" ", boardBadge(x)] : null),
      h("td", { class: "muted" }, clock(x.time)),
      h("td", { class: "r" }, isNum(x.tempo_ratio) ? h("b", null, f2(x.tempo_ratio)) : h("span", { class: "muted", title: x.tempo_note || "" }, "not found")),
      h("td", { class: "r muted" }, isNum(x.backswing_ms) ? `${f0(x.backswing_ms)} / ${f0(x.downswing_ms)}` : "–"),
      h("td", null, vid ? h("span", { class: "vidcell" }, camIcon(), fileName(vid)) : h("span", { class: "muted small" }, "–")),
      h("td", { class: "r x" }, f0(x.peak_rate_dps)), h("td", { class: "r x" }, isNum(x.v2_ratio_1ms) ? f2(x.v2_ratio_1ms) : "–"),
      h("td", { class: "r x" }, f1(setupLoft(x))), h("td", { class: "r x" }, sg1(setupSide(x))),
      h("td", { class: "x mono small muted" }, `${x.session} #${x.swing}`),
      h("td", { class: "x muted small" }, x.notes || ""),
      h("td", null, issueTags(x))));
  }
  t.append(tb);
  return slimTable(t);
}

/** All of one day's swings lined up at peak (built when its section is opened). */
async function overlayChart(rows) {
  const host = h("div");
  const series = [];
  for (let i = 0; i < rows.length; i++) {
    const pts = await getProfile(rows[i].session, rows[i].swing);
    const pk = peakOf(rows[i], pts);
    series.push({ pts: pts.map(([t, v]) => [t - pk, v]), color: PALETTE[i % PALETTE.length], width: 1.6, opacity: 0.9 });
  }
  const ymax = Math.max(400, ...series.flatMap((x) => x.pts.map((p) => p[1]))) * 1.08;
  makeChart(host, { height: 280, x: [-1800, 250], y: [0, Math.ceil(ymax / 100) * 100], series, xLabel: "ms from peak", yLabel: "°/s", xFmt: (v) => (v > 0 ? "+" : "") + f0(v) });
  host.append(legend(rows.map((x, i) => ({ label: swingName(x.session, x.swing), color: PALETTE[i % PALETTE.length] }))));
  return host;
}

function setupAverage(rows) {
  const withA = rows.filter((x) => x.address);
  if (!withA.length) return null;
  const loft = mean(withA.map((x) => x.address.loft_deg)), roll = mean(withA.map((x) => x.address.roll_deg));
  return {
    sub: `average loft ${f1(loft)}° · ${f1(Math.abs(roll))}° ${rollWord(roll)}`,
    build: () => h("div", null,
      h("div", { class: "setup" },
        h("figure", null, toeView(loft), h("figcaption", null, h("b", null, f1(loft) + "°"), "loft")),
        h("figure", null, faceView(roll), h("figcaption", null, h("b", null, f1(Math.abs(roll)) + "° " + rollWord(roll)), "roll"))),
      withA.length > 1 ? h("div", { style: "margin-top:12px" }, h("h3", { style: "margin-bottom:6px" }, "Each arming"),
        addressScatter(withA, null, { label: (x) => (info(x.session, x.swing) || { day_n: x.swing }).day_n })) : null),
  };
}

export { issueTags, overlayChart, setupAverage, swingsTable };
