// Lab > Video vs sensor: every filmed swing scored against the tempo goals, plus the check of the automatic video picks.
import { api } from "../core/api.js";
import { resetVideos, videosData } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { f0, f1, f2, fileName, isNum, mean, median, sg0, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { info, swingFull, swingHref } from "../core/state.js";
import { rawHref } from "./raw.js";
import { cardBody, fold, legend, slimTable } from "../ui/card.js";
import { niceTicks } from "../ui/chart.js";
import { progressBox, runAuto, stageText } from "../ui/video.js";

function eventTimeline(v) {
  const W = 640, H = 92, M = { l: 110, r: 16 };
  const pk = v.sketch.tempo_peak_ms;
  const sk = { takeaway: v.sketch.tempo_start_ms - pk, top: v.sketch.tempo_top_ms - pk, impact: 0 };
  const vi = { takeaway: v.video_on_sensor.takeaway - pk, top: v.video_on_sensor.top - pk, impact: 0 };
  const lo = Math.floor(Math.min(sk.takeaway, vi.takeaway) / 250) * 250 - 100, hi = 60;
  const X = (t) => M.l + ((t - lo) / (hi - lo)) * (W - M.l - M.r);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, style: `width:100%;max-width:${W}px;height:auto;display:block` });
  const row = (y, label, ev, color) => {
    svg.append(s("text", { x: M.l - 10, y: y + 4, "text-anchor": "end", style: "fill:var(--muted);font-size:11px" }, label));
    svg.append(s("line", { x1: X(ev.takeaway), x2: X(ev.top), y1: y, y2: y, style: `stroke:var(--back-ink);stroke-width:7;opacity:.35;stroke-linecap:round` }));
    svg.append(s("line", { x1: X(ev.top), x2: X(ev.impact), y1: y, y2: y, style: `stroke:var(--down-ink);stroke-width:7;opacity:.4;stroke-linecap:round` }));
    for (const k of ["takeaway", "top", "impact"]) svg.append(s("circle", { cx: X(ev[k]), cy: y, r: 5, style: `fill:${color};stroke:var(--panel);stroke-width:2` }));
  };
  row(22, "sensor (sketch)", sk, "var(--ink)");
  row(50, "video (frames)", vi, "var(--video-ink)");
  const gap = sk.takeaway - vi.takeaway;
  svg.append(s("line", { x1: X(sk.takeaway), x2: X(vi.takeaway), y1: 36, y2: 36, style: "stroke:var(--bad);stroke-width:1.5" }));
  svg.append(s("text", { x: (X(sk.takeaway) + X(vi.takeaway)) / 2, y: 40 + 0, "text-anchor": "middle", style: "fill:var(--bad);font-size:10px;font-weight:600", dy: -6 }, `takeaway ${sg0(gap)} ms`));
  for (const t of niceTicks(lo, hi, 6)) svg.append(s("text", { x: X(t), y: H - 8, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, (t > 0 ? "+" : "") + f0(t)));
  svg.append(s("text", { x: M.l - 10, y: H - 8, "text-anchor": "end", style: "fill:var(--muted);font-size:10px" }, "ms from impact"));
  return svg;
}


/** Automatic video picks checked against the hand picks, and the sensor scored against them. */
async function autoValidationCard() {
  const d = await api("/api/video/auto");
  const g = d.goals, rows = d.auto.filter((r) => r.exists);
  const card = h("div", { class: "card", style: "margin-bottom:16px" });
  const done = new Set(rows.map((r) => r.video));
  const todo = d.filmed.filter((f) => !done.has(f.video));
  const pb = progressBox(), err = h("div", { class: "note bad", hidden: true, style: "margin-top:8px" });
  const runAll = async (list, btn) => {
    btn.disabled = true; err.hidden = true;
    let i = 0;
    for (const f of list) {
      i++;
      const target = f.raw ? { raw: f.raw, swing: f.swing } : { session: f.session, swing: f.swing };
      try { await runAuto(target, f.video, f.fps || 240, (stage, x) => pb.set(`${i} / ${list.length} · ${f.raw || swingFull(f.session, f.swing)} · ${stageText(stage, x)}`, (i - 1 + x) / list.length)); }
      catch (e) { err.hidden = false; err.textContent = `${f.video}: ${e.message}`; }
    }
    route();
  };
  const btnNew = h("button", { class: "primary", disabled: !todo.length, onclick: () => runAll(todo, btnNew) }, todo.length ? `Analyse ${todo.length} filmed clip${todo.length > 1 ? "s" : ""} not done yet` : "All filmed clips analysed");
  const btnAll = h("button", { onclick: () => runAll(d.filmed, btnAll) }, `Re-analyse all ${d.filmed.length}`);
  card.append(h("div", { class: "card-head" }, h("h2", null, "Automatic video sync, checked against the hand picks"),
    h("div", { class: "row" }, btnNew, btnAll)),
    h("p", { class: "muted small", style: "margin:0 0 8px" },
      "Drop a video on a swing's page and Swing Lab finds takeaway, top and impact in the video by itself (vsync.js) and syncs it at impact. ",
      "Here every filmed clip that also has hand picks is run through the same method, so you can see how far the automatic picks are from the hand picks."),
    pb.el, err);
  const cmp = rows.filter((r) => r.err_hand);
  if (!cmp.length) { card.append(h("div", { class: "empty" }, "No automatic picks yet.")); return card; }
  const stat = (vals) => { const a = vals.filter(isNum); return a.length ? { mean: mean(a), mae: mean(a.map(Math.abs)), med: median(a.map(Math.abs)), max: Math.max(...a.map(Math.abs)), n: a.length } : null; };
  const lim = { takeaway: g.back[1], top: g.back[1], impact: g.back[1], back: g.back[1], down: (g.down || g.back)[1], ratio_pct: g.ratio[1] };
  const sRow = (label, key, fmt, unit) => {
    const x = stat(cmp.map((r) => r.err_hand[key]));
    const within = cmp.filter((r) => isNum(r.err_hand[key]) && Math.abs(r.err_hand[key]) <= lim[key]).length;
    return h("tr", null, h("td", null, label), h("td", { class: "r" }, fmt(x.mean) + unit), h("td", { class: "r" }, fmt(x.med).replace(/^\+/, "") + unit),
      h("td", { class: "r" }, fmt(x.max).replace(/^\+/, "") + unit),
      h("td", { class: "r" }, h("span", { class: "tag " + (within === x.n ? "good" : within >= x.n * 0.8 ? "warn" : "bad") }, `${within} / ${x.n} within ±${lim[key]}${unit}`)));
  };
  card.append(h("div", { class: "tbl-wrap" }, h("table", null,
    h("thead", null, h("tr", null, h("th", null, "Automatic − hand picks"), h("th", { class: "r" }, "Average"), h("th", { class: "r" }, "Median size"), h("th", { class: "r" }, "Largest"), h("th", { class: "r" }, "Clips"))),
    h("tbody", null,
      sRow("Takeaway", "takeaway", sg0, " ms"), sRow("Top", "top", sg0, " ms"), sRow("Impact", "impact", sg0, " ms"),
      sRow("Backswing time", "back", sg0, " ms"), sRow("Downswing time", "down", sg0, " ms"), sRow("Tempo ratio", "ratio_pct", sg1, " %")))));
  // the sensor scored against the automatic picks, next to the same score against the hand picks
  const both = cmp.filter((r) => r.err_sensor && r.hand && r.sensor);
  if (both.length) {
    const vsHand = (r) => ({ back: r.sensor.back - r.hand.back, down: r.sensor.down - r.hand.down, ratio_pct: (r.sensor.ratio / r.hand.ratio - 1) * 100 });
    const goalRow = (label, key, goal, fmt, unit) => {
      const a = stat(both.map((r) => r.err_sensor[key])), b = stat(both.map((r) => vsHand(r)[key]));
      // the average goal is judged on the mean absolute error (errors of opposite sign can't cancel)
      const ok = (x) => x.mae <= goal[0] && x.max <= goal[1];
      const cell = (x) => h("td", { class: "r" }, h("span", { class: "tag " + (ok(x) ? "good" : "bad") }, `${fmt(x.mae).replace(/^\+/, "")}${unit} / ${fmt(x.max).replace(/^\+/, "")}${unit}`));
      return h("tr", null, h("td", null, label), h("td", { class: "r muted" }, `±${goal[0]}${unit} / ±${goal[1]}${unit}`), cell(a), cell(b));
    };
    card.append(h("div", { class: "tbl-wrap", style: "margin-top:12px" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, `Sensor error (${both.length} clips), mean absolute / largest`), h("th", { class: "r" }, "Goal"),
        h("th", { class: "r" }, "vs automatic picks"), h("th", { class: "r" }, "vs hand picks"))),
      h("tbody", null,
        goalRow("Tempo ratio", "ratio_pct", g.ratio, sg1, " %"),
        goalRow("Backswing time", "back", g.back, sg0, " ms"),
        goalRow("Downswing time", "down", g.down || g.back, sg0, " ms")))),
      h("p", { class: "muted small", style: "margin:6px 0 0" }, "If the automatic picks are good enough, the sensor scores about the same against them as against the hand picks."));
  }
  const t = h("table", null, h("thead", null, h("tr", null, h("th", null, "Clip"), h("th", { class: "r" }, "Takeaway"), h("th", { class: "r" }, "Top"), h("th", { class: "r" }, "Impact"),
    h("th", { class: "r" }, "Ratio auto / hand / sensor"), h("th", { class: "r" }, "Ratio auto − hand"), h("th", { class: "r" }, "Sync r"), h("th", null, "Notes"))));
  const tb = h("tbody");
  const ms = (v, l) => (isNum(v) ? h("span", { class: "tag " + (Math.abs(v) <= l ? "good" : "bad") }, sg0(v)) : "–");
  for (const r of rows) {
    const e = r.err_hand || {};
    tb.append(h("tr", { class: "click", onclick: () => { location.hash = r.raw ? rawHref(r.raw, r.swing) : `#/s/${r.session}/${r.swing}`; } },
      h("td", null, r.raw ? `${r.raw}` : swingFull(r.session, r.swing)),
      h("td", { class: "r" }, ms(e.takeaway, g.back[1])), h("td", { class: "r" }, ms(e.top, g.back[1])), h("td", { class: "r" }, ms(e.impact, g.back[1])),
      h("td", { class: "r" }, `${f2(r.video_phases && r.video_phases.ratio)} / ${f2(r.hand && r.hand.ratio)} / ${f2(r.sensor && r.sensor.ratio)}`),
      h("td", { class: "r" }, isNum(e.ratio_pct) ? h("span", { class: "tag " + (Math.abs(e.ratio_pct) <= g.ratio[1] ? "good" : "bad") }, sg1(e.ratio_pct) + " %") : "–"),
      h("td", { class: "r" }, f2(r.sync_r)),
      h("td", { class: "small muted" }, (r.warnings || []).join("; "))));
  }
  t.append(tb);
  card.append(h("div", { class: "tbl-wrap", style: "margin-top:12px" }, t),
    h("p", { class: "muted small", style: "margin:6px 0 0" }, `Event columns: automatic − hand pick in ms (green within ±${g.back[1]} ms). Click a row to watch the clip synced.`));
  return card;
}

async function pageVideo(main) {
  resetVideos();
  const d = await videosData();
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Video vs sensor"),
    h("p", { class: "lede" },
      "How closely the sensor's tempo matches slow-motion video of the same swing, lined up at impact. Open a swing to watch them play together."))));
  if (!d.videos.length) { main.append(h("div", { class: "card empty" }, "No frame picks yet.")); }
  // Goals from the notebook's Measurable performance goals (server: GOAL): tempo ratio error in % of the
  // video ratio (mean, every swing), backswing / downswing error in ms (mean, every swing).
  const g = d.goals;
  const errs = (v, sk = v.sketch) => {
    const sb = sk.backswing_ms, sd = sk.downswing_ms;
    const sr = isNum(sb) && isNum(sd) && sd ? sb / sd : sk.tempo_ratio;   // unrounded, as in the threshold table
    return {
      ratio: isNum(sr) && isNum(v.video_ratio) && v.video_ratio ? (sr / v.video_ratio - 1) * 100 : null,
      back: isNum(sb) && isNum(v.video_back) ? sb - v.video_back : null,
      down: isNum(sd) && isNum(v.video_down) ? sd - v.video_down : null,
    };
  };
  const errTag = (val, lim, fmt, unit) => isNum(val)
    ? h("span", { class: "tag " + (Math.abs(val) <= lim ? "good" : "bad"), title: `goal: every swing within ±${lim}${unit}` }, fmt(val) + unit)
    : "–";
  const scored = d.videos.filter((v) => v.scored !== false);
  if (d.videos.length) {
    // summary: the sketch as it is now (20 °/s takeaway) against every goal
    const sumRow = (label, key, goal, fmt, unit, one = false) => {
      const e = (one ? scored.filter((v) => v.sketch_1ms) : scored).map((v) => errs(v, one ? v.sketch_1ms : v.sketch)[key]).filter(isNum);
      if (!e.length) return h("tr", null, h("td", null, label), h("td", { class: "r", colspan: 4 }, "–"));
      // average goal judged on the mean absolute error; the signed average is shown beside it as the bias
      const m = mean(e), mae = mean(e.map(Math.abs)), mx = Math.max(...e.map(Math.abs));
      const ok = mae <= goal[0] && mx <= goal[1];
      return h("tr", null, h("td", null, label), h("td", { class: "r" }, `±${goal[0]}${unit} / ±${goal[1]}${unit}`),
        h("td", { class: "r" }, h("span", { class: "tag " + (mae <= goal[0] ? "good" : "bad") }, fmt(mae).replace(/^\+/, "") + unit), h("span", { class: "muted small" }, ` (signed ${fmt(m)}${unit})`)),
        h("td", { class: "r" }, h("span", { class: "tag " + (mx <= goal[1] ? "good" : "bad") }, fmt(mx).replace(/^\+/, "") + unit)),
        h("td", null, h("span", { class: "tag " + (ok ? "good" : "bad") }, ok ? "met" : "not met")));
    };
    main.append(h("div", { class: "card", style: "margin-bottom:16px" },
      h("div", { class: "card-head" }, h("h2", null, "Against the performance goals"),
        h("span", { class: "muted small" }, `${scored.length} face-on swing${scored.length === 1 ? "" : "s"} with frames picked by hand`)),
      h("div", { class: "tbl-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "Measurement"), h("th", { class: "r" }, "Goal (average / every swing)"),
          h("th", { class: "r" }, "Mean absolute error (signed)"), h("th", { class: "r" }, "Largest error"), h("th", null, "Result"))),
        h("tbody", null,
          sumRow("Tempo ratio", "ratio", g.ratio, sg1, " %"),
          sumRow("Backswing time", "back", g.back, sg0, " ms"),
          sumRow("Downswing time", "down", g.down || g.back, sg0, " ms"),
          ...(scored.some((v) => v.sketch_1ms) ? [
            h("tr", null, h("td", { colspan: 5, class: "muted small" }, "v2 swings, 1 ms events (top = rotation reversal):")),
            sumRow("Tempo ratio · v2 1 ms", "ratio", g.ratio, sg1, " %", true),
            sumRow("Backswing time · v2 1 ms", "back", g.back, sg0, " ms", true),
            sumRow("Downswing time · v2 1 ms", "down", g.down || g.back, sg0, " ms", true)] : [])))),
      h("p", { class: "muted small", style: "margin:8px 0 0" }, "Error = sensor − video. Tempo ratio error is a percentage of the video's ratio. Goals from Notebook / Measurable performance goals.")));

    const t = h("table", null, h("thead", null, h("tr", null, h("th", null, "Swing"), h("th", null, "Video file"),
      h("th", { class: "r" }, "Video ratio"), h("th", { class: "r" }, "Sensor ratio"),
      h("th", { class: "r" }, `Ratio error`), h("th", { class: "r" }, `Back error`), h("th", { class: "r" }, `Down error`),
      h("th", { class: "x" }, "Scored"), h("th", { class: "r x" }, "Video back / down ms"), h("th", { class: "r x" }, "Sensor back / down ms"),
      h("th", { class: "r x" }, "Rate at video takeaway"), h("th", { class: "x" }, "Recorded as"))));
    const tb = h("tbody");
    for (const v of [...d.videos].sort((p, q) => ((info(p.session, p.swing) || {}).n || 0) - ((info(q.session, q.swing) || {}).n || 0))) {
      const e = errs(v);
      const dtl = v.scored === false;
      tb.append(h("tr", { class: "click" + (dtl ? " dim" : ""), onclick: () => { location.hash = swingHref(v.session, v.swing); } },
        h("td", null, h("b", null, swingFull(v.session, v.swing)), dtl ? h("span", { class: "muted small", title: v.notes || "" }, " · down the line, not scored") : null),
        h("td", { class: "muted small" }, fileName(v.video)),
        h("td", { class: "r" }, f2(v.video_ratio)), h("td", { class: "r" }, f2(v.sketch.tempo_ratio)),
        h("td", { class: "r" }, errTag(e.ratio, g.ratio[1], sg1, " %")),
        h("td", { class: "r" }, errTag(e.back, g.back[1], sg0, " ms")),
        h("td", { class: "r" }, errTag(e.down, (g.down || g.back)[1], sg0, " ms")),
        h("td", { class: "x" }, dtl ? h("span", { class: "tag", title: v.notes || "" }, "no (down the line)") : h("span", { class: "tag good" }, "yes")),
        h("td", { class: "r x" }, `${f0(v.video_back)} / ${f0(v.video_down)}`), h("td", { class: "r x" }, `${f0(v.sketch.backswing_ms)} / ${f0(v.sketch.downswing_ms)}`),
        h("td", { class: "r x" }, f0(v.rate_at_video_takeaway) + " °/s"),
        h("td", { class: "x mono small muted" }, `${v.session} #${v.swing}`)));
      if (v.sketch_1ms) {   // v2: the same video scored against the 1 ms events
        const e1 = errs(v, v.sketch_1ms);
        tb.append(h("tr", { class: "click sub" + (dtl ? " dim" : ""), onclick: () => { location.hash = swingHref(v.session, v.swing); } },
          h("td", { class: "muted small" }, "  ↳ same swing, v2 1 ms events"), h("td"),
          h("td"), h("td", { class: "r" }, f2(v.sketch_1ms.tempo_ratio)),
          h("td", { class: "r" }, errTag(e1.ratio, g.ratio[1], sg1, " %")),
          h("td", { class: "r" }, errTag(e1.back, g.back[1], sg0, " ms")),
          h("td", { class: "r" }, errTag(e1.down, (g.down || g.back)[1], sg0, " ms")),
          h("td", { class: "x" }), h("td", { class: "x" }),
          h("td", { class: "r x" }, `${f0(v.sketch_1ms.backswing_ms)} / ${f0(v.sketch_1ms.downswing_ms)}`), h("td", { class: "x" }), h("td", { class: "x" })));
      }
    }
    t.append(tb);
    main.append(h("div", { class: "card", style: "margin-bottom:16px" }, h("div", { class: "card-head" }, h("h2", null, "Filmed swings"),
      h("span", { class: "muted small" }, `click a row to watch it synced · goals ±${g.ratio[1]} % / ±${g.back[1]} ms`)), slimTable(t)));
  }

  main.append(fold("Automatic video sync", "how the automatic picks compare with the hand picks", async () => cardBody(await autoValidationCard()), { style: "margin-bottom:16px" }));

  if (d.videos.some((v) => v.video_on_sensor)) {
    main.append(fold("Event timelines", "where sensor and video put takeaway, top and impact", () => {
      const tl = h("div", null, legend([{ label: "backswing", color: "var(--back-ink)" }, { label: "downswing", color: "var(--down-ink)" }]));
      for (const v of d.videos) if (v.video_on_sensor) tl.append(h("div", { style: "margin-top:8px" }, h("div", { class: "small", style: "font-weight:600" }, swingFull(v.session, v.swing)), eventTimeline(v)));
      return tl;
    }, { style: "margin-bottom:16px" }));
  }

  if (d.thresholds.length) main.append(fold("Takeaway threshold vs video", "which takeaway rule matches the video best", () => {
    const card = h("div", null, h("p", { class: "muted small", style: "margin:0 0 8px" }, `Goals: ratio mean absolute error ≤ ${g.ratio[0]} %, every swing ≤ ${g.ratio[1]} %; backswing mean absolute error ≤ ${g.back[0]} ms, every swing ≤ ${g.back[1]} ms.`));
    // bar chart of ratio mean error per threshold with ±sd whisker and goal band
    const W = 640, H = 200, M = { l: 48, r: 14, t: 14, b: 34 };
    const th = d.thresholds;
    const ymax = Math.max(10, ...th.map((x) => Math.abs(x.ratio_mean) + x.ratio_sd)) * 1.1;
    const X = (i) => M.l + ((i + 0.5) / th.length) * (W - M.l - M.r);
    const Y = (v) => M.t + ((ymax - v) / (2 * ymax)) * (H - M.t - M.b);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, style: `width:100%;max-width:${W}px;height:auto;display:block` });
    svg.append(s("rect", { x: M.l, y: Y(g.ratio[0]), width: W - M.l - M.r, height: Y(-g.ratio[0]) - Y(g.ratio[0]), style: "fill:var(--good-bg)" }));
    for (const v of niceTicks(-ymax, ymax, 6)) {
      svg.append(s("line", { x1: M.l, x2: W - M.r, y1: Y(v), y2: Y(v), style: `stroke:var(${v === 0 ? "--muted" : "--grid"})` }));
      svg.append(s("text", { x: M.l - 6, y: Y(v) + 3, "text-anchor": "end", style: "fill:var(--muted);font-size:10px" }, sg0(v) + "%"));
    }
    const bw = Math.min(46, ((W - M.l - M.r) / th.length) * 0.55);
    th.forEach((x, i) => {
      const y = Y(Math.max(0, x.ratio_mean)), y2 = Y(Math.min(0, x.ratio_mean));
      svg.append(s("rect", { x: X(i) - bw / 2, y, width: bw, height: Math.max(1, y2 - y), rx: 3, style: `fill:var(${x.ratio_ok ? "--good" : "--back-ink"});opacity:.8` }));
      svg.append(s("line", { x1: X(i), x2: X(i), y1: Y(x.ratio_mean - x.ratio_sd), y2: Y(x.ratio_mean + x.ratio_sd), style: "stroke:var(--ink);stroke-width:1.2" }));
      svg.append(s("text", { x: X(i), y: H - M.b + 14, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, x.thr + " °/s"));
    });
    svg.append(s("text", { x: (M.l + W - M.r) / 2, y: H - 4, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, "takeaway threshold (sensor rate)"));
    svg.append(s("text", { x: 12, y: H / 2, transform: `rotate(-90 12 ${H / 2})`, "text-anchor": "middle", style: "fill:var(--muted);font-size:10px" }, "ratio error % (sensor vs video)"));
    card.append(svg, h("p", { class: "muted small", style: "margin:6px 0 12px" }, "Bars = mean error, whiskers = ±1 sd, green band = mean goal. A steady error (small sd) can be fixed by the threshold; a large sd can't."));
    const tt = h("table", null, h("thead", null, h("tr", null, h("th", null, "Threshold"), h("th", { class: "r" }, "Swings"),
      h("th", { class: "r" }, "Ratio err mean %"), h("th", { class: "r" }, "sd %"), h("th", { class: "r" }, "max |err| %"),
      h("th", { class: "r" }, "Back err mean ms"), h("th", { class: "r" }, "max |err| ms"), h("th", null, "Goals met"))));
    const tbb = h("tbody");
    for (const x of th) tbb.append(h("tr", null, h("td", null, x.thr + " °/s" + (x.thr === 20 ? " (sketch now)" : "")), h("td", { class: "r" }, x.n),
      h("td", { class: "r" }, sg1(x.ratio_mean)), h("td", { class: "r" }, f1(x.ratio_sd)), h("td", { class: "r" }, f1(x.ratio_max)),
      h("td", { class: "r" }, sg0(x.back_mean)), h("td", { class: "r" }, f0(x.back_max)),
      h("td", null, h("span", { class: "tag " + (x.ratio_ok ? "good" : "") }, "ratio " + (x.ratio_ok ? "yes" : "no")), " ",
        h("span", { class: "tag " + (x.back_ok ? "good" : "") }, "back " + (x.back_ok ? "yes" : "no")))));
    tt.append(tbb);
    card.append(h("div", { class: "tbl-wrap" }, tt));
    if (scored.length < 8) card.append(h("div", { class: "note warn", style: "margin-top:10px" }, `Only ${scored.length} scored swings: treat the best threshold as a hint, not a decision.`));
    return card;
  }, { style: "margin-bottom:16px" }));
}

export { autoValidationCard, eventTimeline, pageVideo };
