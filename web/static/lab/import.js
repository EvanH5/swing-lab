// Lab > Import video: lists new 240 fps clips in the video inbox, proposes the swing each belongs to, and imports them.
import { api } from "../core/api.js";
import { $, h, s } from "../core/dom.js";
import { clock, fileName, fmtWhen, isNum, shortDay } from "../core/fmt.js";
import { info, refreshSessions, swingHref } from "../core/state.js";
import { enc } from "../live/camera-live.js";
import { progressBox, runAuto, stageText } from "../ui/video.js";

// ------------------------------------------------------------------ Import video (240 fps clips from the inbox)
async function pageImport(main) {
  const head = h("div", { class: "page-head" }, h("div", null, h("h1", null, "Import 240 fps clips"),
    h("p", { class: "lede" },
      "Face-on iPhone slow-motion clips (AirDropped to the video inbox). Each clip's filming time is read from the file and matched to the first swing logged after it. Check the matches, then import: the clip is copied to data/video/<session>/swing_NN.mov (never over a file), synced to the sensor, and the original is left where it is.")));
  main.append(head);
  const host = h("div");
  main.append(host);
  const scan = async () => {
    host.replaceChildren(h("div", { class: "card empty" }, "Reading the clips in the video inbox…"));
    const r = await api("/api/import/scan");
    renderImport(host, r, scan);
  };
  await scan();
}

function renderImport(host, r, rescan) {
  const inboxIn = h("input", { type: "text", value: r.setting || r.inbox, style: "width:360px", "aria-label": "Video inbox folder" });
  const setMsg = h("span", { class: "small" });
  const settings = h("div", { class: "card", style: "margin-bottom:16px" },
    h("div", { class: "row" }, h("label", { class: "small muted" }, "Video inbox"), inboxIn,
      h("button", { onclick: async () => {
        const s = await api("/api/import/settings", { video_inbox: inboxIn.value.trim() });
        if (!s.ok) setMsg.replaceChildren(h("span", { class: "bad" }, s.error)); else rescan();
      } }, "Save"), h("button", { onclick: rescan }, "↻ Scan again"), setMsg));
  const parts = [settings];
  if (r.error) { host.replaceChildren(settings, h("div", { class: "note bad" }, r.error)); return; }
  const clips = r.clips.filter((c) => !c.error);
  const bad = r.clips.filter((c) => c.error);
  if (!clips.length) {
    parts.push(h("div", { class: "card empty" }, `No new clips in ${r.inbox}. (Clips already imported aren't shown again.)`));
    if (bad.length) parts.push(h("div", { class: "note warn" }, `${bad.length} file(s) couldn't be read: ${bad.map((b) => b.name).join(", ")}`));
    host.replaceChildren(...parts);
    return;
  }
  const label = (sess, n) => { const x = info(sess, n); return x ? `${shortDay(x.day)} · Swing ${x.day_n} (${clock(x.time, true)})` : `${sess} #${n}`; };
  const rows = clips.map((c) => {
    const opts = [c.proposal, ...(c.alternatives || [])].filter(Boolean);
    const sel = h("select", null,
      opts.map((o, i) => h("option", { value: `${o[0]}|${o[1]}`, selected: i === 0 }, `${label(o[0], o[1])} · +${Math.round(o[2])} s`)),
      h("option", { value: "" }, "don't import"));
    if (!opts.length) sel.value = "";
    const chk = h("input", { type: "checkbox" });
    chk.checked = opts.length > 0 && c.capture_source === "creationdate" && c.looks_slowmo && !(c.shared_with || []).length;
    const warn = [];
    if (c.capture_source !== "creationdate") warn.push(c.capture_source === "mvhd" ? "no filming time in the file (used the movie header)" : "no filming time in the file (used the file date)");
    if (!c.looks_slowmo) warn.push(`plays at ${c.container_fps ? c.container_fps.toFixed(0) : "?"} fps: not a slow-motion clip?`);
    if ((c.shared_with || []).length) warn.push(`${c.shared_with.join(", ")} matches the same swing`);
    if (!opts.length) warn.push("no swing logged within 2 minutes after it was filmed");
    const thumb = h("video", { class: "thumb", src: `/api/import/media?name=${enc(c.name)}#t=0.3`, preload: "metadata", muted: true, playsinline: true });
    return { c, sel, chk, el: h("tr", null, h("td", null, chk), h("td", null, thumb),
      h("td", null, h("b", null, c.name), h("div", { class: "small muted" }, `filmed ${fmtWhen(c.capture_start)} · ${(c.size / 1e6).toFixed(0)} MB${isNum(c.real_duration_s) ? ` · ${c.real_duration_s.toFixed(1)} s at 240 fps` : ""}`)),
      h("td", null, sel), h("td", null, warn.map((w) => h("div", { class: "small warn" }, w)))) };
  });
  const pb = progressBox();
  const out = h("div");
  const go = h("button", { class: "primary" }, "Import the ticked clips");
  go.addEventListener("click", async () => {
    const items = rows.filter((x) => x.chk.checked && x.sel.value).map((x) => {
      const [session, swing] = x.sel.value.split("|");
      return { name: x.c.name, session, swing: +swing };
    });
    if (!items.length) return;
    go.disabled = true;
    pb.set(`Copying ${items.length} clip(s)…`, 0);
    const res = await api("/api/import/confirm", { items });
    const done = res.imported || [];
    const lines = [];
    let k = 0;
    for (const it of done) {
      k++;
      if (it.error) { lines.push(h("div", { class: "bad small" }, `${it.name}: ${it.error}`)); continue; }
      try {
        await runAuto({ session: it.session, swing: it.swing }, it.video, it.fps || 240,
          (s, f) => pb.set(`${k}/${done.length} ${it.name}: ${stageText(s, f)}`, f), { source: "import" });
        lines.push(h("div", { class: "small" }, "✓ ", h("a", { href: swingHref(it.session, it.swing) }, label(it.session, it.swing)), ` ← ${it.name} (${fileName(it.video)})`));
      } catch (e) {
        lines.push(h("div", { class: "small" }, "✓ copied, ", h("span", { class: "warn" }, `not synced (${e.message})`), " ", h("a", { href: swingHref(it.session, it.swing) }, label(it.session, it.swing))));
      }
      out.replaceChildren(...lines);
    }
    pb.set("Done", 1);
    await refreshSessions();
    go.disabled = false;
    out.append(h("button", { style: "margin-top:8px", onclick: rescan }, "Scan again"));
  });
  parts.push(h("div", { class: "card" },
    h("div", { class: "card-head" }, h("h2", null, `${clips.length} new clip${clips.length > 1 ? "s" : ""} in ${r.inbox}`), go),
    h("table", { class: "import" }, h("tr", null, h("th"), h("th"), h("th", null, "Clip"), h("th", null, "Swing"), h("th")), rows.map((x) => x.el)),
    pb.el, out,
    h("p", { class: "small muted", style: "margin:8px 0 0" }, "Ticked by default: clips with a filming time and slow-motion frame rate that match one swing. iPhone clips are usually trimmed exports: filming starts some 20–50 s before the swing, so the proposed swing is the first one logged after the filming time, before the next clip.")));
  if (bad.length) parts.push(h("div", { class: "note warn", style: "margin-top:12px" }, `${bad.length} file(s) couldn't be read: ${bad.map((b) => `${b.name} (${b.error})`).join(", ")}`));
  host.replaceChildren(...parts);
}

export { pageImport, renderImport };
