// Lab view of one swing: raw sensor data, health, video vs sensor and every clip of the swing.
import { api } from "../core/api.js";
import { getProfile, getV2Raw, videosData } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { clock, f0, f1, f2, fileName, fmtDay, isNum, rollWord, sg1 } from "../core/fmt.js";
import { S, dayHref, dayOfSession, info, swingHref, swingName } from "../core/state.js";
import { clipsCard } from "../live/camera-live.js";
import { camIcon, cardBody, fold, tile } from "../ui/card.js";
import { swingPlayerCard } from "../ui/player.js";
import { issueTags } from "../ui/tables.js";
import { boardBadge, isV2, v2Card, v2HealthCard, v2PlayerCard, v2RawCard, v2Tiles } from "../ui/v2.js";
import { analyseButton, autoCompareCard, videoDropCard } from "../ui/video.js";
import { healthCard, setupCard, tempoCard } from "../ui/views.js";

// Lab · swing: every engineering detail of one swing (the Player page shows the clean view).
const labSwingHref = (session, swing) => `#/lab/s/${session}/${swing}`;

async function pageLabSwing(main, name, n) {
  const d = await api(`/api/session/${encodeURIComponent(name)}`);
  const sw = d.swings && d.swings.find((x) => x.swing === n);
  if (!sw) { main.append(h("p", { class: "empty" }, "Swing not found.")); return; }
  const pts = await getProfile(name, n);
  const me = info(name, n);
  const day = me ? me.day : dayOfSession(d.session);
  // previous / next run through the whole day, not just this session file
  const list = me ? S.all.filter((x) => x.day === day) : d.swings;
  const i = list.findIndex((x) => x.session === name && x.swing === n);
  const prev = list[i - 1], next = list[i + 1];
  const go = (x) => x && (location.hash = labSwingHref(x.session, x.swing));
  main.append(h("div", { class: "page-head" },
    h("div", null, h("div", { class: "crumbs" }, h("a", { href: "#/lab/sessions" }, "Lab"), " / ", h("a", { href: `#/s/${name}` }, name), " / ", swingName(name, n)),
      h("h1", null, swingName(name, n), h("span", { class: "h1-sub" }, ` of ${list.length} · ${fmtDay(day + "T12:00")}`)),
      h("div", { class: "idline" },
        h("span", null, clock(sw.time, true)),
        h("span", null, sw.club || d.session.club || ""),
        boardBadge(sw),
        sw.video ? h("span", { class: "tag vid", title: sw.video }, camIcon(), " ", fileName(sw.video)) : h("span", { class: "tag" }, "no video"),
        h("span", { class: "mono muted", title: "where the data lives: data/raw/<session>/swing_NN.csv" }, `${name} #${n}`),
        sw.notes ? h("span", { class: "muted" }, sw.notes) : null)),
    h("div", { class: "row" },
      h("button", { disabled: !prev, title: prev ? swingName(prev.session, prev.swing) : "", onclick: () => go(prev) }, "← Previous"),
      h("button", { disabled: !next, title: next ? swingName(next.session, next.swing) : "", onclick: () => go(next) }, "Next →"),
      h("a", { class: "btn", href: `#/compare?k=${name}:${n}` }, "Compare…"),
      h("a", { class: "btn", href: swingHref(name, n) }, "Player view"))));
  main.append(h("div", { class: "grid g4", style: "margin-bottom:16px" },
    tile("Tempo ratio", isNum(sw.tempo_ratio) ? f2(sw.tempo_ratio) : "–", isNum(sw.tempo_ratio) ? ": 1" : null, isNum(sw.tempo_ratio) ? "backswing ÷ downswing" : "not found"),
    tile("Backswing", f0(sw.backswing_ms), "ms", "takeaway → top"),
    tile("Downswing", f0(sw.downswing_ms), "ms", "top → impact"),
    tile("Peak rate", f0(sw.peak_rate_dps), "°/s", "fastest rotation")));
  if (isV2(sw)) main.append(v2Tiles(sw));
  if (!isNum(sw.tempo_ratio)) main.append(h("div", { class: "note warn", style: "margin-bottom:16px" }, "Tempo not found: ", sw.tempo_note || "no reason given by the sketch"));
  const v2player = isV2(sw) ? await v2PlayerCard(sw) : null;
  main.append(v2player || await swingPlayerCard(sw, pts, { height: 330 }));
  main.append(await swingVideoSection(sw, name, n));
  if (isV2(sw)) {
    main.append(fold("v2 measurements", `${f1(sw.v2_speed_c_mps)} m/s · face ${sg1(sw.v2_face_deg)}° · loft ${f1(sw.v2_address_loft_deg)}° at address · estimates`,
      () => cardBody(v2Card(sw)), { open: true }));
    if (v2player) main.append(fold("v1 method (200 Hz profile)", `tempo ${f2(sw.tempo_ratio)} · the sketch's 5 ms curve, comparable with v1`,
      () => swingPlayerCard(sw, pts, { height: 260, noKeys: true, noVideo: true, title: "Setup to contact · 5 ms profile" })));
    main.append(fold("Raw sensor, 1.92 kHz", "each gyro axis, low-g and high-g", () => v2RawCard(sw)));
    if (isNum(sw.tempo_ratio)) main.append(fold("Tempo breakdown", `${f0(sw.backswing_ms)} ms back · ${f0(sw.downswing_ms)} ms down (v1 method)`, () => cardBody(tempoCard(sw))));
    const iss = issueTags(sw);
    main.append(fold("Sensor health", iss.length ? "needs a look" : "all OK", async () => cardBody(v2HealthCard(sw, await getV2Raw(name, n)))));
    if (iss.length) main.lastChild.querySelector("summary").append(...iss);
    return;
  }
  const a = sw.address;
  main.append(fold("Head at setup", a ? `loft ${f1(a.loft_deg)}° · ${f1(Math.abs(a.roll_deg))}° ${rollWord(a.roll_deg)}` : "no address data",
    () => cardBody(setupCard(sw, d.swings, d.move_g))));
  if (isNum(sw.tempo_ratio)) main.append(fold("Tempo breakdown", `${f0(sw.backswing_ms)} ms back · ${f0(sw.downswing_ms)} ms down`, () => cardBody(tempoCard(sw))));
  const issues = issueTags(sw);
  main.append(fold("Sensor health", issues.length ? "needs a look" : "all OK", () => cardBody(healthCard(sw))));
  if (issues.length) main.lastChild.querySelector("summary").append(...issues);
}

async function swingVideoSection(sw, name, n) {
  const target = { session: name, swing: n };
  const main = await swingVideoMain(sw, name, n, target);
  const clips = clipsCard(sw, target);
  return clips ? h("div", null, main, clips) : main;
}

async function swingVideoMain(sw, name, n, target) {
  const timed = isNum(sw.tempo_start_ms) && isNum(sw.tempo_top_ms) && isNum(sw.tempo_peak_ms);
  const vids = await videosData();
  const hand = vids.videos.find((v) => v.session === name && v.swing === n) || null;
  if (!timed) {
    return sw.video ? h("span") : h("div", { class: "note", style: "margin-top:16px" }, "The sensor did not time this swing (no takeaway/top/peak), so a video can't be synced to it.");
  }
  const sensor = { takeaway: sw.tempo_start_ms, top: sw.tempo_top_ms, peak: sw.tempo_peak_ms, back: sw.tempo_top_ms - sw.tempo_start_ms, down: sw.tempo_peak_ms - sw.tempo_top_ms };
  const handPicks = hand && isNum(hand.takeaway_ms) && isNum(hand.top_ms) && isNum(hand.impact_ms) ? hand : null;
  if (sw.auto) {
    const a = sw.auto, g = vids.goals;
    const err = (sensor.back / sensor.down) / ((a.top_ms - a.takeaway_ms) / (a.impact_ms - a.top_ms)) * 100 - 100;
    const ok = Math.abs(err) <= g.ratio[1];
    return fold("Video vs sensor", [`tempo ${sg1(err)} % off the video `, h("span", { class: "tag " + (ok ? "good" : "bad") }, ok ? `within ±${g.ratio[1]} %` : `outside ±${g.ratio[1]} %`)],
      () => cardBody(autoCompareCard(a, sensor, g, handPicks, target)));
  }
  if (hand && hand.scored !== false) {
    return fold("Video vs sensor", "frames picked by hand · see the Video vs sensor page", h("div", null,
      h("p", { class: "muted small", style: "margin:0 0 8px" }, "Run the automatic method on this clip to compare it with the hand picks."), analyseButton(target, hand.video, hand.fps || 240)));
  }
  if (hand) return h("span");
  return videoDropCard(target, { title: "Add a video of this swing",
    note: `filmed at ${clock(sw.time, true)} · saved as ${name}/swing_${String(n).padStart(2, "0")}.mov` });
}

export { labSwingHref, pageLabSwing, swingVideoMain, swingVideoSection };
