// Compare page: overlays up to 8 swings, lined up at the peak, top or takeaway, with a side-by-side table.
import { api } from "../core/api.js";
import { getProfile } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { clock, f0, f1, f2, fileName, fmtDay, isNum, sg1 } from "../core/fmt.js";
import { S, swingFull } from "../core/state.js";
import { camIcon, legend, slimTable } from "../ui/card.js";
import { PALETTE, makeChart, peakOf } from "../ui/chart.js";
import { boardBadge, isV2, setupLoft, setupSide } from "../ui/v2.js";
import { speedOf } from "../ui/goalrows.js";

// ---------- compare
async function pageCompare(main, query) {
  const all = (await api("/api/swings")).swings.filter((x) => !x.dry_run);   // dry runs aren't swings
  let sel = (query.get("k") || "").split(",").filter(Boolean);
  let align = query.get("align") || "peak";
  let norm = query.get("norm") === "1";
  const head = h("div", { class: "page-head" }, h("div", null, h("h1", null, "Compare swings"),
    h("p", { class: "lede" }, "Overlay up to 8 swings from any day, lined up at impact, the top or the takeaway. Tempo here uses the same (v1) method for every board, so swings compare.")));
  const picker = h("div", { class: "card" });
  const chartCard = h("div", { class: "card" });
  const tableCard = h("div", { class: "card", style: "margin-top:16px" });
  main.append(head, h("div", { class: "grid compare-grid" }, picker, h("div", null, chartCard, tableCard)));

  const setHash = () => {
    const q = new URLSearchParams();
    if (sel.length) q.set("k", sel.join(","));
    if (align !== "peak") q.set("align", align);
    if (norm) q.set("norm", "1");
    history.replaceState(null, "", "#/compare" + (q.toString() ? "?" + q.toString().replace(/%3A/g, ":").replace(/%2C/g, ",") : ""));
  };
  const keyOf = (x) => x.session + ":" + x.swing;
  const color = (k) => PALETTE[sel.indexOf(k) % PALETTE.length];

  function drawPicker() {
    const box = h("div", { class: "picker" });
    let grp = null;
    for (const x of [...all].reverse()) {
      const xd = x.day || x.session.slice(0, 10);
      if (xd !== grp) { grp = xd; box.append(h("div", { class: "grp" }, fmtDay(xd + "T12:00"))); }
      const k = keyOf(x);
      const cb = h("input", { type: "checkbox" });
      cb.checked = sel.includes(k);
      cb.disabled = !cb.checked && sel.length >= 8;
      cb.addEventListener("change", () => {
        if (cb.checked) sel.push(k); else sel = sel.filter((z) => z !== k);
        setHash(); drawPicker(); drawChart();
      });
      box.append(h("label", null, cb, sel.includes(k) ? h("span", { class: "swatch", style: `background:${color(k)}` }) : h("span", { class: "swatch" }),
        `Swing ${x.day_n || x.swing}`, isV2(x) ? boardBadge(x) : null, h("span", { class: "muted small" }, clock(x.time)), h("span", { class: "spacer" }),
        h("span", { class: "muted small" }, isNum(x.tempo_ratio) ? f2(x.tempo_ratio) : "–"), x.video ? camIcon(fileName(x.video)) : null));
    }
    picker.replaceChildren(h("div", { class: "card-head" }, h("h2", null, "Swings"),
      h("button", { onclick: () => { sel = []; setHash(); drawPicker(); drawChart(); } }, "Clear")), box);
  }
  async function drawChart() {
    S.cleanup.forEach((f) => f()); S.cleanup = [];
    const rows = sel.map((k) => all.find((x) => keyOf(x) === k)).filter(Boolean);
    const segA = h("div", { class: "seg" }, [["peak", "Peak"], ["top", "Top"], ["takeaway", "Takeaway"]].map(([v, l]) =>
      h("button", { class: align === v ? "on" : "", onclick: () => { align = v; setHash(); drawChart(); } }, l)));
    const normBtn = h("button", { class: norm ? "on" : "", onclick: () => { norm = !norm; setHash(); drawChart(); } }, "Scale to own peak");
    chartCard.replaceChildren(h("div", { class: "card-head" }, h("h2", null, "Rotation rate"),
      h("div", { class: "row" }, h("span", { class: "muted small" }, "line up at"), segA, h("div", { class: "seg" }, normBtn))));
    if (!rows.length) { chartCard.append(h("div", { class: "empty" }, "Tick swings on the left to overlay them.")); tableCard.replaceChildren(); return; }
    const series = [];
    let xmin = 0, xmax = 0, ymax = 0;
    for (const x of rows) {
      const pts = await getProfile(x.session, x.swing);
      const pk = peakOf(x, pts);
      const ref = align === "top" && isNum(x.tempo_top_ms) ? x.tempo_top_ms : align === "takeaway" && isNum(x.tempo_start_ms) ? x.tempo_start_ms : pk;
      const top = Math.max(...pts.map((p) => p[1]));
      const p2 = pts.map(([t, v]) => [t - ref, norm ? (v / top) * 100 : v]);
      xmin = Math.min(xmin, p2[0]?.[0] ?? 0); xmax = Math.max(xmax, p2[p2.length - 1]?.[0] ?? 0);
      ymax = Math.max(ymax, ...p2.map((p) => p[1]));
      series.push({ pts: p2, color: color(keyOf(x)), width: 1.9 });
    }
    const markers = [];
    if (align === "peak") {
      rows.forEach((x) => {
        if (isNum(x.tempo_top_ms)) markers.push({ x: x.tempo_top_ms - x.tempo_peak_ms, color: color(keyOf(x)), dash: true });
        if (isNum(x.tempo_start_ms)) markers.push({ x: x.tempo_start_ms - x.tempo_peak_ms, color: color(keyOf(x)), dash: true });
      });
    }
    if (align === "peak") xmin = Math.max(xmin, -2000);
    makeChart(chartCard, { height: 340, x: [xmin, xmax], y: [0, norm ? 110 : Math.ceil((ymax * 1.08) / 100) * 100], series, markers,
      xLabel: `ms from ${align}`, yLabel: norm ? "% of own peak" : "°/s", xFmt: (v) => (v > 0 ? "+" : "") + f0(v) });
    chartCard.append(legend(rows.map((x) => ({ label: `${swingFull(x.session, x.swing)} · ${isV2(x) ? "v2" : "v1"}`, color: color(keyOf(x)) }))),
      align === "peak" ? h("p", { class: "muted small", style: "margin:6px 0 0" }, "Dashed lines: each swing's takeaway and top.") : null);
    // table
    const anyV2 = rows.some(isV2);
    const t = h("table", null, h("thead", null, h("tr", null, h("th", null, ""), h("th", null, "Swing"),
      h("th", { class: "r" }, "Ratio"), anyV2 ? h("th", { class: "r" }, "Speed mph") : null, h("th", { class: "r" }, "Back ms"), h("th", { class: "r" }, "Down ms"), h("th", { class: "r" }, "Peak °/s"),
      h("th", { class: "r x" }, "Max axis °/s"), h("th", { class: "r x" }, "Loft °"), h("th", { class: "r x" }, "Roll / face °"))));
    const tb = h("tbody");
    for (const x of rows) tb.append(h("tr", { class: "click", onclick: () => { location.hash = `#/s/${x.session}/${x.swing}`; } },
      h("td", null, h("span", { class: "swatch", style: `background:${color(keyOf(x))}` })), h("td", null, h("b", null, swingFull(x.session, x.swing)), " ", boardBadge(x), " ", h("span", { class: "muted small" }, clock(x.time))),
      h("td", { class: "r" }, f2(x.tempo_ratio)), anyV2 ? h("td", { class: "r" }, isNum(speedOf(x)) ? f1(speedOf(x)) : "–") : null, h("td", { class: "r" }, f0(x.backswing_ms)), h("td", { class: "r" }, f0(x.downswing_ms)),
      h("td", { class: "r" }, f0(x.peak_rate_dps)), h("td", { class: "r x" }, f0(x.max_axis_dps)),
      h("td", { class: "r x" }, f1(setupLoft(x))), h("td", { class: "r x" }, sg1(setupSide(x)))));
    if (rows.length > 1) {
      const sp = (k) => { const v = rows.map((x) => x[k]).filter(isNum); return v.length > 1 ? Math.max(...v) - Math.min(...v) : null; };
      tb.append(h("tr", null, h("td"), h("td", { class: "muted" }, "spread (max − min)"),
        h("td", { class: "r muted" }, f2(sp("tempo_ratio"))),
        anyV2 ? h("td", { class: "r muted" }, (() => { const v = rows.map(speedOf).filter(isNum); return v.length > 1 ? f1(Math.max(...v) - Math.min(...v)) : "–"; })()) : null,
        h("td", { class: "r muted" }, f0(sp("backswing_ms"))), h("td", { class: "r muted" }, f0(sp("downswing_ms"))),
        h("td", { class: "r muted" }, f0(sp("peak_rate_dps"))), h("td", { class: "r muted x" }, f0(sp("max_axis_dps"))), h("td", { class: "x" }), h("td", { class: "x" })));
    }
    t.append(tb);
    tableCard.replaceChildren(h("h2", null, "Side by side"), slimTable(t));
  }
  drawPicker();
  await drawChart();
}

export { pageCompare };
