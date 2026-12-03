// Player swing page: video (or replay) first, then one verdict, the goal rows and one tip.
// Detail levels add the Address · Impact · Tempo cards (Standard) and the speed detail, path and
// attack and this club's recent swings (Full). Every engineering detail is in Lab (#/lab/s/…).
import { api } from "../core/api.js";
import { getProfile, getV2Raw } from "../core/data.js";
import { h } from "../core/dom.js";
import { clock, f0, f1, f2, isNum, rollWord, sg1 } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, dayOfSession, info, swingHref } from "../core/state.js";
import { verdict } from "../tips.js";
import { fold } from "../ui/card.js";
import { atLeast, detailSwitch, getDetail } from "../ui/detail.js";
import { evalMetric, goalRow, rowsFor, speedOf, statusIcon, tempoOf } from "../ui/goalrows.js";
import { makeMedia } from "../ui/media.js";
import { swingPlayerCard } from "../ui/player.js";
import { customiseRows } from "../ui/rowsheet.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";
import { faceView, toeView } from "../ui/views.js";
import { labSwingHref } from "../lab/swing.js";

const MPH = 2.23694;
const upper = (s) => String(s || "").toUpperCase();
const dayWord = (d) => { const x = new Date(d + "T12:00"); return isNaN(x) ? d : x.toLocaleDateString(undefined, { month: "short", day: "numeric" }); };

/** A small number block: label, value (serif), unit, optional tag. */
function block(label, text, unit, tag) {
  return h("div", { class: "blk" }, h("div", { class: "blk-k" }, label),
    h("div", { class: "blk-v" }, h("span", { class: "serif" }, text), unit ? h("small", null, unit) : null,
      tag ? h("span", { class: "est" + (tag === "experimental" ? " exp" : "") }, tag) : null));
}
const mblock = (k, sw, ctx, label) => { const e = evalMetric(k, sw, ctx); return block(label || e.m.name, e.text + (e.suffix || ""), e.has ? (e.unit === ": 1" ? ": 1" : e.unit) : "", e.tag); };

function standardCards(sw, ctx) {
  const cards = [];
  if (isV2(sw)) {
    cards.push(h("div", { class: "card mini" }, h("h3", null, "Address"),
      h("div", { class: "blks" }, mblock("loft", sw, ctx, "Loft"), mblock("lie", sw, ctx, "Lie"),
        block("Face", isNum(sw.v2_address_face_deg) ? sg1(sw.v2_address_face_deg) : "–", "°", isNum(sw.v2_address_face_deg) && !V2_CHECKED.v2_address_face_deg ? "est" : null))));
    cards.push(h("div", { class: "card mini" }, h("h3", null, "Impact"),
      h("div", { class: "blks" }, mblock("dyn_loft", sw, ctx, "Dyn. loft"), mblock("shaft_lean", sw, ctx, "Shaft lean"), mblock("dyn_lie", sw, ctx, "Dyn. lie"))));
  } else if (sw.address) {
    cards.push(h("div", { class: "card mini" }, h("h3", null, "Address"),
      h("div", { class: "blks" }, block("Loft", f1(sw.address.loft_deg), "°"), block("Roll", f1(Math.abs(sw.address.roll_deg)), "° " + rollWord(sw.address.roll_deg)))));
  }
  const b = evalMetric("backswing", sw, ctx), d = evalMetric("downswing", sw, ctx);
  cards.push(h("div", { class: "card mini" }, h("h3", null, "Tempo"),
    h("div", { class: "blks" }, block("Back", b.text, "ms", b.tag), block("Down", d.text, "ms", d.tag),
      block("Total", isNum(b.v) && isNum(d.v) ? f0(b.v + d.v) : "–", "ms", b.tag))));
  return h("div", { class: "grid g3 mini-row" }, cards);
}

function fullCards(sw, ctx, list) {
  const out = [];
  if (isV2(sw)) {
    const sp = [sw.v2_speed_a_mps, sw.v2_speed_b_mps, sw.v2_speed_c_mps].filter(isNum).map((v) => v * MPH);
    const est = (k) => (V2_CHECKED[k] ? null : "est");
    const pk = isNum(sw.v2_speed_c_peak_ms) && isNum(sw.v2_impact_ms) ? sw.v2_speed_c_peak_ms - sw.v2_impact_ms : null;
    out.push(h("div", { class: "card mini" }, h("h3", null, "Speed detail"),
      h("div", { class: "blks" },
        block("Integrated", isNum(sw.v2_speed_c_mps) ? f1(sw.v2_speed_c_mps * MPH) : "–", "mph", est("v2_speed_c_mps")),
        block("Rotation × length", isNum(sw.v2_speed_a_mps) ? f1(sw.v2_speed_a_mps * MPH) : "–", "mph", est("v2_speed_a_mps")),
        block("Centripetal", isNum(sw.v2_speed_b_mps) ? f1(sw.v2_speed_b_mps * MPH) : "–", "mph", est("v2_speed_b_mps")),
        block("Spread", sp.length > 1 ? f1(Math.max(...sp) - Math.min(...sp)) : "–", "mph"),
        block("Peak speed", isNum(sw.v2_speed_c_peak_mps) ? f1(sw.v2_speed_c_peak_mps * MPH) : "–", isNum(pk) ? `mph at ${pk > 0 ? "+" : ""}${f0(pk)} ms` : "mph", est("v2_speed_c_peak_mps")),
        block("Face closing", f0(sw.v2_face_rate_dps), "°/s", est("v2_face_rate_dps")))));
    out.push(h("div", { class: "card mini" }, h("h3", null, "Path and attack"),
      h("div", { class: "blks" }, mblock("path", sw, ctx), mblock("attack", sw, ctx)),
      h("p", { class: "muted small", style: "margin:10px 0 0" }, "Experimental: sign and scale aren't checked until a launch monitor session.")));
  }
  // this club's recent swings (newest first), with this one marked
  const club = (sw.club || "").toLowerCase();
  let same = S.all.filter((x) => (x.club || "").toLowerCase() === club).slice(-10);
  if (!same.some((x) => x.session === sw.session && x.swing === sw.swing)) { const me = S.all.find((x) => x.session === sw.session && x.swing === sw.swing); if (me) same = [...same.slice(1), me]; }
  same = same.sort((p, q) => String(q.time).localeCompare(String(p.time)));
  if (same.length > 1) {
    const v2 = isV2(sw);
    const tb = h("tbody");
    for (const x of same) {
      const on = x.session === sw.session && x.swing === sw.swing;
      tb.append(h("tr", { class: "click" + (on ? " on" : ""), onclick: () => { location.hash = swingHref(x.session, x.swing); } },
        h("td", null, statusIcon(evalMetric("tempo", x, ctx).st)), h("td", null, h("b", null, `${dayWord(x.day)} · ${x.day_n}`)),
        v2 ? h("td", { class: "r" }, isNum(speedOf(x)) ? f1(speedOf(x)) : "–") : null,
        h("td", { class: "r" }, isNum(tempoOf(x)) ? f2(tempoOf(x)) : "–"),
        v2 ? h("td", { class: "r" }, isNum(x.v2_face_deg) ? sg1(x.v2_face_deg) + "°" : "–") : null));
    }
    out.push(h("div", { class: "card mini span-all" }, h("h3", null, `Recent swings with this club`),
      h("div", { class: "tbl-wrap" }, h("table", { class: "compact" }, h("thead", null, h("tr", null, h("th"), h("th", null, "Swing"),
        v2 ? h("th", { class: "r" }, "Speed mph") : null, h("th", { class: "r" }, "Tempo"), v2 ? h("th", { class: "r" }, "Face") : null)), tb))));
  }
  return out.length ? h("div", { class: "grid g3 mini-row" }, out) : null;
}

async function pageSwing(main, name, n) {
  const [d, settings] = await Promise.all([api(`/api/session/${encodeURIComponent(name)}`), getSettings()]);
  const sw = d.swings && d.swings.find((x) => x.swing === n);
  if (!sw) { main.append(h("p", { class: "empty" }, "Swing not found.")); return; }
  const me = info(name, n);
  const day = me ? me.day : dayOfSession(d.session);
  const list = me ? S.all.filter((x) => x.day === day) : d.swings;
  const i = list.findIndex((x) => x.session === name && x.swing === n);
  const prev = list[i - 1], next = list[i + 1];
  const go = (x) => x && (location.hash = swingHref(x.session, x.swing));
  const level = getDetail("swing");
  const ctx = { goals: settings.goals, day: S.all.filter((x) => x.day === day) };
  const v2 = isV2(sw);

  // the curve the page plays on: v2 at 1 ms on the raw clock, v1 the 200 Hz profile
  let csw = sw, pts = null;
  if (v2) {
    const raw = await getV2Raw(name, n);
    if (raw.available) {
      csw = Object.assign({}, sw, { tempo_start_ms: raw.events.takeaway, tempo_top_ms: raw.events.top, tempo_peak_ms: raw.events.impact });
      pts = raw.points.map((r) => [r[0], r[4]]);
    }
  }
  if (!pts) pts = await getProfile(name, n);

  const club = sw.club || d.session.club || "";
  const where = `SWING ${me ? me.day_n : n} OF ${list.length}`;
  const media = await makeMedia({ sw, csw, pts, v2: v2 && !!pts && csw !== sw, overline: where, detail: level,
    labHref: labSwingHref(name, n), onPrev: () => go(prev), onNext: () => go(next) });

  const top = h("div", { class: "swing-top" },
    h("div", { class: "overline ov-wide" }, [where, upper(dayWord(day)), upper(clock(sw.time)), upper(club)].filter(Boolean).join(" · ")),
    h("div", { class: "nav-arrows" },
      h("button", { class: "icon chev", disabled: !prev, "aria-label": "Previous swing", title: "Previous swing", onclick: () => go(prev) }, "‹"),
      h("button", { class: "icon chev", disabled: !next, "aria-label": "Next swing", title: "Next swing", onclick: () => go(next) }, "›")),
    h("span", { class: "spacer" }),
    detailSwitch("swing", () => route()));

  const tip = verdict(sw, { goals: settings.goals, day: ctx.day, checked: (k) => !!V2_CHECKED[k] });
  const rows = rowsFor(sw, settings).map((k) => goalRow(k, sw, ctx, { context: atLeast(level, "standard") }));
  const verdictCard = h("div", { class: "card verdict-card" },
    h("p", { class: "verdict" }, tip.verdict, tip.estimate ? h("span", { class: "est", title: "the numbers behind this aren't checked against a reference yet" }, "estimate") : null),
    h("div", { class: "grows" }, rows),
    h("div", { class: "tipbox" }, tip.tip),
    v2 ? h("div", { class: "row end" }, h("button", { class: "link small", onclick: () => customiseRows(settings) }, "Customise rows")) : null);

  main.append(top, h("div", { class: "swing-hero" }, media.el, verdictCard));
  if (atLeast(level, "standard")) main.append(standardCards(sw, ctx));
  if (atLeast(level, "full")) { const f = fullCards(sw, ctx, list); if (f) main.append(f); }

  main.append(fold("Swing details", "the full curve, the head at address and the Lab view", async () => {
    const big = await swingPlayerCard(csw, pts, { player: media.player, media: media.media, height: 300, noKeys: true, stepMs: v2 ? 1 : 5,
      title: v2 ? "Setup to contact · 1 ms" : "Setup to contact", peakLabel: v2 ? "impact" : undefined,
      xLabel: v2 ? "ms from impact" : undefined, eventsLabel: v2 ? "takeaway / top / impact" : "takeaway / top / peak" });
    big.classList.add("flat");
    const loft = v2 ? sw.v2_address_loft_deg : sw.address && sw.address.loft_deg;
    const draw = isNum(loft) ? h("div", { class: "setup", style: "max-width:520px;margin-top:16px" },
      h("figure", null, toeView(loft), h("figcaption", null, h("b", null, f1(loft) + "°"), "loft at address")),
      !v2 && sw.address ? h("figure", null, faceView(sw.address.roll_deg), h("figcaption", null, h("b", null, f1(Math.abs(sw.address.roll_deg)) + "° " + rollWord(sw.address.roll_deg)), "roll at address")) : null) : null;
    return h("div", null, big, draw,
      h("div", { class: "row", style: "margin-top:16px" }, h("a", { class: "btn", href: labSwingHref(name, n) }, "Open in Lab →"),
        h("span", { class: "muted small" }, "raw sensor, health, video vs sensor, files")));
  }));
  main.append(h("div", { class: "prevnext" },
    h("button", { disabled: !prev, onclick: () => go(prev) }, "‹ Previous swing"),
    h("button", { disabled: !next, onclick: () => go(next) }, "Next swing ›")));
}

export { pageSwing };
