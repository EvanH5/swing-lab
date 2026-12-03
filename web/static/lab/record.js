// Lab > Record: starts a session over USB or Bluetooth, sends board commands, and shows each swing as it arrives.
import { finishButton, followEvents } from "../live/recorder.js";
import { api } from "../core/api.js";
import { getProfile } from "../core/data.js";
import { $, h, s } from "../core/dom.js";
import { f0, f1, f2, fmtWhen, isNum, rollWord } from "../core/fmt.js";
import { route } from "../core/router.js";
import { S, refreshSessions } from "../core/state.js";
import { rawHref } from "./raw.js";
import { camerasCard } from "../live/camera-live.js";
import { tile } from "../ui/card.js";
import { clubPicker } from "../ui/clubpicker.js";
import { swingPlayerCard } from "../ui/player.js";
import { setRecDot } from "../ui/shell.js";
import { swingsTable } from "../ui/tables.js";
import { faceView, toeView } from "../ui/views.js";

// ---------- raw capture (swing_lab 'r' mode: every axis at 1 kHz into data/raw/<name>.csv)
function rawCard(opts) {
  // opts: getPort() for a capture without a session, session (name) when a session is running, onChange()
  const card = h("div", { class: "card" });
  let timer = 0, alive = true, saved = null;      // saved = note shown after a capture ends
  S.cleanup.push(() => { alive = false; clearInterval(timer); });
  const today = new Date().toISOString().slice(0, 10);
  async function defaultName() {
    const files = (await api("/api/raw/files")).files || [];
    const prefix = (opts.session || today) + "_raw";
    let n = 1;
    while (files.some((f) => f.name.toLowerCase() === `${prefix}${String(n).padStart(2, "0")}.csv`.toLowerCase())) n++;
    return { name: `${prefix}${String(n).padStart(2, "0")}`, files };
  }
  function trace(pts) {
    const W = 520, H = 90;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, style: `width:100%;max-width:${W}px;height:auto;display:block;background:var(--panel-2);border-radius:6px` });
    if (pts.length > 1) {
      const n0 = pts[0][0], n1 = pts[pts.length - 1][0], top = Math.max(500, ...pts.map((p) => p[1]));
      const d = pts.map(([n, v], i) => (i ? "L" : "M") + (((n - n0) / Math.max(1, n1 - n0)) * (W - 8) + 4).toFixed(1) + " " + (H - 6 - (v / top) * (H - 16)).toFixed(1)).join("");
      svg.append(s("path", { d, fill: "none", style: "stroke:var(--accent);stroke-width:1.6" }));
      svg.append(s("text", { x: 6, y: 12, style: "fill:var(--muted);font-size:10px" }, `gyro magnitude, last 2 s (top ${f0(top)} °/s)`));
    } else svg.append(s("text", { x: W / 2, y: H / 2 + 4, "text-anchor": "middle", style: "fill:var(--muted);font-size:11px" }, "waiting for data…"));
    return svg;
  }
  async function render(st) {
    if (!alive) return;
    const raw = (st && st.raw) || { active: false };
    clearInterval(timer);
    const msg = h("div");
    if (raw.active) {
      const stop = h("button", { class: "danger", disabled: raw.stopping }, raw.stopping ? "Stopping…" : "■ Stop raw capture");
      stop.addEventListener("click", async () => {
        stop.disabled = true; stop.textContent = "Stopping…";
        const r = await api("/api/raw/stop", {});
        saved = r.ok ? h("div", { class: "note", style: "margin-top:8px" }, h("span", { class: "tag good" }, "saved"), ` ${r.rows.toLocaleString()} samples to ${r.file}`)
                     : h("div", { class: "note bad", style: "margin-top:8px" }, r.error);
        opts.onChange && opts.onChange();
        setTimeout(async () => render(await api("/api/record/status")), 300);
      });
      card.replaceChildren(
        h("div", { class: "card-head" }, h("h2", null, "Raw capture"), h("span", { class: "tag bad" }, "● streaming 1 kHz")),
        h("div", { class: "readout" },
          h("span", { class: "kv" }, "file", h("b", { class: "mono", style: "font-size:13px" }, raw.file)),
          h("span", { class: "kv" }, "samples", h("b", null, raw.rows.toLocaleString())),
          h("span", { class: "kv" }, "time", h("b", null, f1(raw.seconds) + " s")),
          h("span", { class: "kv" }, "rate", h("b", null, raw.rate_hz ? raw.rate_hz + " Hz" : "–")),
          h("span", { class: "kv" }, "missed", h("b", null, f0(raw.gaps))),
          h("span", { class: "tag " + (raw.btn ? "good" : "") }, raw.btn ? "button pressed" : "button up")),
        trace(raw.trace || []),
        h("div", { class: "row", style: "margin-top:10px" }, stop, h("span", { class: "muted small" }, "Press the club button at address to mark it in the btn column.")), msg);
      timer = setInterval(async () => { const st2 = await api("/api/record/status").catch(() => null); if (st2) render(st2); }, 500);
      return;
    }
    const { name, files } = await defaultName();
    if (!alive) return;
    const nameIn = h("input", { type: "text", value: name, style: "width:260px" });
    const go = h("button", { class: "primary" }, "● Start raw capture");
    go.addEventListener("click", async () => {
      go.disabled = true;
      msg.replaceChildren(h("div", { class: "note", style: "margin-top:8px" }, opts.session ? "Starting…" : "Opening the port (the Uno resets, about 2 s)…"));
      const r = await api("/api/raw/start", { name: nameIn.value.trim(), port: opts.getPort ? opts.getPort() : null });
      if (!r.ok) { go.disabled = false; msg.replaceChildren(h("div", { class: "note bad", style: "margin-top:8px" }, r.error)); return; }
      opts.onChange && opts.onChange();
      render(await api("/api/record/status"));
    });
    card.replaceChildren(
      h("div", { class: "card-head" }, h("h2", null, "Raw capture"), h("span", { class: "muted small" }, "every axis at 1 kHz, like the Raw stream capture launcher")),
      h("p", { class: "muted small", style: "margin:0 0 10px" },
        `Saves n, btn, ax, ay, az, temp, gx, gy, gz to data/raw/<name>.csv (raw counts: accel/2048 g, gyro/16.4 °/s). `,
        opts.session ? "Swing reports pause while it streams; the session carries on afterwards. " : "",
        "The board must not be armed (LED solid) when you start."),
      h("div", { class: "row" }, h("label", { class: "field" }, "File name", nameIn), h("span", { class: "spacer" }), go), msg, saved || "",
      files.length ? h("div", { style: "margin-top:12px" }, h("h3", { style: "margin-bottom:4px" }, "Recent raw captures"),
        h("div", { class: "small muted" }, files.slice(0, 5).map((f) => h("div", null, h("a", { class: "mono", href: rawHref(f.name.replace(/\.csv$/i, "")) }, f.name), ` · ${f.kb.toLocaleString()} kB · ${fmtWhen(f.modified)}`)))) : "");
  }
  api("/api/record/status").then(render);
  return card;
}

// ---------- record
async function pageRecord(main) {
  const ports = await api("/api/ports");
  const st = await api("/api/record/status");
  S.rec.status = st;
  const host = h("div");
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Record a session"),
    h("p", { class: "lede" }, "Uses logger/session_logger.py, so the session gets the same files in data/raw/, a section in the project notes' Session log, the Swing tests rebuild and a test-log row, exactly like the Start swing session launcher."))));
  main.append(camerasCard());
  main.append(host);
  if (st.active) return recordLive(host);
  recordForm(host, ports);
}

function recordForm(host, ports) {
  const ble = ports.ble && ports.ble.available ? ports.ble : null;
  const portSel = h("select", null, (ports.ports.length ? ports.ports : ble ? [] : [""]).map((p) => h("option", { value: p }, p || "(no Arduino found)")),
    ble ? h("option", { value: ble.port }, `Bluetooth (${ble.name}, v2 club)`) : null);
  portSel.value = ports.default || (ble && !ports.ports.length ? ble.port : "");
  const portIn = h("input", { type: "text", value: ports.default || "/dev/cu.usbmodem24101", style: "width:240px" });
  portSel.addEventListener("change", () => { portIn.value = portSel.value; });
  if (ble && !ports.ports.length) portIn.value = ble.port;
  const club = clubPicker();
  const notes = h("input", { type: "text", placeholder: "mounting, location, balls or no balls…", style: "width:100%" });
  const vault = h("input", { type: "checkbox" }); vault.checked = ports.vault;
  const tlog = h("input", { type: "checkbox" }); tlog.checked = true;
  const msg = h("div");
  const go = h("button", { class: "primary" }, "● Start session");
  go.addEventListener("click", async () => {
    go.disabled = true;
    msg.replaceChildren(h("div", { class: "note" }, portIn.value.trim() === "ble" ? "Starting: Swing Lab looks for the club over Bluetooth (press its button if it's asleep)…" : "Opening the port (the Uno resets, about 2 s)…"));
    const r = await api("/api/record/start", { port: portIn.value.trim(), club: club.get(), notes: notes.value.trim(), vault: vault.checked, test_log: tlog.checked });
    if (!r.ok) { go.disabled = false; msg.replaceChildren(h("div", { class: "note bad" }, r.error || "Could not start.")); return; }
    await refreshSessions();
    S.rec.status = await api("/api/record/status");
    host.replaceChildren(); recordLive(host);
  });
  const formCard = h("div", { class: "card" },
    !ports.pyserial ? h("div", { class: "note bad", style: "margin-bottom:12px" }, "pyserial isn't installed for this Python. Run: pip3 install pyserial, then restart Swing Lab.") : null,
    !ports.ports.length ? h("div", { class: "note warn", style: "margin-bottom:12px" }, ble ? "No board on USB: Bluetooth is selected (v2 club). For USB, plug in the cable and reload this page." : "No Arduino found. Plug in the USB cable, then reload this page.") : null,
    h("div", { class: "grid form-grid" },
      h("label", { class: "field" }, "Board port", h("div", { class: "row" }, portSel, h("button", { onclick: () => route() }, "↻"))),
      h("label", { class: "field" }, "Port (edit if needed)", portIn),
      h("div", { class: "field" }, "Club", club.el),
      h("label", { class: "field", style: "grid-column:1/-1" }, "Setup notes", notes)),
    h("div", { class: "row", style: "margin-top:12px" },
      h("label", { class: "row small" }, vault, "Add to the project notes' Session log + rebuild Swing tests"),
      h("label", { class: "row small" }, tlog, "Add a row to docs/test-log.md")),
    h("div", { class: "note", style: "margin-top:12px" }, "Close the Arduino Serial Monitor first (it blocks the port). Don't log on both Macs at once."),
    h("div", { class: "row", style: "margin-top:12px" }, go), msg);
  host.append(h("div", { class: "grid g2e" }, formCard, rawCard({ getPort: () => portIn.value.trim() })));
}

function recordLive(host) {
  const status = h("div", { class: "row" });
  const con = h("div", { class: "console" });
  const latest = h("div");
  const listHost = h("div");
  const noteIn = h("input", { type: "text", placeholder: "note on the last swing, e.g. filmed, thin, topped" , style: "flex:1;min-width:200px" });
  const clubIn = clubPicker({ initial: S.rec.status && S.rec.status.club, onChange: (c) => send(":club " + c) });
  const err = h("div");
  const send = async (cmd) => {
    if (S.rec.status && S.rec.status.raw && S.rec.status.raw.active && !cmd.startsWith(":")) {
      err.replaceChildren(h("div", { class: "note warn", style: "margin-top:8px" }, "Stop the raw capture first: the board only listens for x while it streams."));
      return false;
    }
    const r = await api("/api/record/cmd", { cmd });
    err.replaceChildren(r.ok ? "" : h("div", { class: "note bad", style: "margin-top:8px" }, r.error));
    return r.ok;
  };
  // Two clicks instead of window.confirm(): some browsers (e.g. embedded ones) silently block pop-ups.
  const fin = finishButton({
    getCurrent: () => current,
    onFinished: (name, finishMsg) => {
      finishMsg.replaceChildren(h("span", { class: "tag good" }, "saved"), " ", h("a", { href: `#/s/${name}` }, "Open it"), " · ",
        h("a", { href: "#/lab/record", onclick: () => setTimeout(route, 0) }, "Start another session"));
      host.prepend(h("div", { class: "note", style: "margin-bottom:12px" }, `Session ${name} saved. `, h("a", { href: `#/s/${name}` }, "Open it"), " · ", h("a", { href: "#/lab/record", onclick: () => setTimeout(route, 0) }, "start another")));
    },
    onError: (text) => err.replaceChildren(h("div", { class: "note bad", style: "margin-top:8px" }, text)),
  });
  const finish = fin.btn, finishMsg = fin.msg, markFinished = fin.markFinished;
  // board commands: v1 (Uno) and v2 (XIAO) take different letters; x cancels on v1 but is the
  // sensor self-test on v2 (a = arm / cancel there, like the button)
  const cmdRow = h("div", { class: "row" });
  let cmdBoard = null;
  const paintCmds = (board, link) => {
    const kind = link === "ble" ? "ble" : board === "v1" ? "v1" : "v2";
    if (kind === cmdBoard) return;
    cmdBoard = kind;
    const b = (cmd, label, title) => h("button", { title, onclick: () => send(cmd) }, label);
    cmdRow.replaceChildren(...(kind === "ble" ? [
      b("a", "Arm / cancel", "Same as the club button: arm, or cancel while arming or armed (over Bluetooth)"),
      h("span", { class: "muted small" }, "Over Bluetooth: swings arrive a few seconds after each swing (stored on the club first). Still tests and the dry run need USB."),
    ] : kind === "v1" ? [
      b("n", "Static test (20 s)", "20 s static test: keep the club still"),
      b("x", "Cancel arming", "Cancel the current arming"),
      b("h", "Sketch help"),
    ] : [
      b("a", "Arm / cancel", "Same as the club button: arm, or cancel while arming or armed"),
      b("n", "Still test (20 s)", "20 s still test: keep the club still"),
      b("N", "Still test (5 min)", "5 min still test"),
      b("S", "Dry run", "A synthetic swing through the board's whole pipeline, saved like a swing (marked as a dry run)"),
      b("x", "Sensor self-test", "The sensor's built-in self-test of all three sensors"),
      b("h", "Board help"),
    ]), h("span", { class: "spacer" }));
  };
  paintCmds(S.rec.status && S.rec.status.board, S.rec.status && S.rec.status.link);
  host.append(
    h("div", { class: "card", style: "margin-bottom:16px" },
      h("div", { class: "card-head" }, status, h("div", { class: "row" }, finishMsg, finish)),
      h("div", { class: "steps", style: "margin-bottom:12px" }, h("span", null, "1 · press the club button"), h("span", null, "2 · hold still (LED blinks)"), h("span", null, "3 · LED solid = armed"), h("span", null, "4 · swing")),
      cmdRow,
      h("div", { class: "row", style: "margin-top:10px" }, noteIn, h("button", { onclick: async () => { if (noteIn.value.trim() && await send(":note " + noteIn.value.trim())) noteIn.value = ""; } }, "Add note"),
        h("span", { class: "muted small" }, "Club for the next swings"), clubIn.el),
      err),
    h("div", { class: "grid g2" }, h("div", { class: "stack" }, latest, listHost),
      h("div", { class: "stack" }, rawCard({ session: S.rec.status && S.rec.status.session }), h("div", { class: "card" }, h("h2", null, "Board and logger output"), con))));

  const paintStatus = (st) => {
    S.rec.status = st;
    paintCmds(st.board, st.link);
    setRecDot(st.active);
    if (!st.active) {
      status.replaceChildren(h("span", { class: "tag" }, "stopped"));
      return;
    }
    status.replaceChildren(h("span", { class: "tag bad" }, "● recording"), h("b", { class: "mono" }, st.session),
      h("span", { class: "muted" }, `${st.club} · ${st.swings} swing${st.swings === 1 ? "" : "s"} · ${st.statics} static`),
      st.who_am_i ? h("span", { class: "tag " + (["0x68", "0x73"].includes(st.who_am_i) ? "good" : "bad"), title: "0x68 = v1 MPU-6050, 0x73 = v2 LSM6DSV320X" }, "WHO_AM_I " + st.who_am_i) : "",
      st.board ? h("span", { class: "tag " + (st.board === "v2?" ? "" : "v2"), title: st.board_how || "" },
        st.board === "v1" ? "board v1 (Uno)" : st.board === "v2" ? "board v2.0 (XIAO)" : "board: not identified yet") : "",
      st.link === "ble" ? h("span", { class: "tag", title: "Recording over Bluetooth: each swing is stored on the club, then fetched" }, "Bluetooth") : "");
  };
  const line = (ev) => {
    const ts = new Date(ev.t * 1000).toLocaleTimeString(undefined, { hour12: false });
    const text = ev.kind === "cmd" ? ">> " + ev.text : ev.kind === "board_id" ? "Board: " + ev.text : ev.text;
    if (!text && ev.kind !== "board") return;
    const atBottom = con.scrollTop + con.clientHeight >= con.scrollHeight - 30;
    con.append(h("div", { class: ev.kind }, h("span", { class: "ts" }, ts), text));
    while (con.childNodes.length > 1500) con.firstChild.remove();
    if (atBottom) con.scrollTop = con.scrollHeight;
  };
  const showSwings = async (session, newest) => {
    const d = await api(`/api/session/${encodeURIComponent(session)}`);
    if (!d.swings) return;
    listHost.replaceChildren(d.swings.length ? h("div", { class: "card" }, h("h2", null, "This session"), swingsTable(d.swings)) : "");
    const sw = newest ? d.swings.find((x) => x.swing === newest) : d.swings[d.swings.length - 1];
    if (!sw) { latest.replaceChildren(h("div", { class: "card empty" }, "Waiting for the first swing…")); return; }
    latestCleanup.forEach((f) => f());
    const mark = S.cleanup.length;
    S.profiles.delete(session + "/" + sw.swing);
    const pts = await getProfile(session, sw.swing);
    const card = await swingPlayerCard(sw, pts, { title: `Latest: swing ${sw.swing}`, height: 240, noKeys: true, noVideo: true });
    const nums = h("div", { class: "grid g4", style: "margin-top:12px" },
      tile("Ratio", isNum(sw.tempo_ratio) ? f2(sw.tempo_ratio) : "–", null, isNum(sw.tempo_ratio) ? "" : sw.tempo_note || "not found"),
      tile("Back", f0(sw.backswing_ms), "ms"), tile("Down", f0(sw.downswing_ms), "ms"), tile("Peak", f0(sw.peak_rate_dps), "°/s"));
    card.append(nums);
    if (sw.address) card.append(h("div", { class: "setup", style: "margin-top:12px" },
      h("figure", null, toeView(sw.address.loft_deg), h("figcaption", null, h("b", null, f1(sw.address.loft_deg) + "°"), "loft")),
      h("figure", null, faceView(sw.address.roll_deg), h("figcaption", null, h("b", null, f1(Math.abs(sw.address.roll_deg)) + "° " + rollWord(sw.address.roll_deg)), "roll"))));
    if (isNum(sw.address_change_g) && sw.address_change_g > d.move_g)
      card.append(h("div", { class: "note warn", style: "margin-top:10px" }, `Address changed ${sw.address_change_g.toFixed(3)} g since the last arming: club held differently, or the board moved.`));
    card.append(h("div", { class: "row end", style: "margin-top:10px" }, h("a", { class: "btn", href: `#/s/${session}/${sw.swing}` }, "Open full view →")));
    latestCleanup = S.cleanup.splice(mark);
    latest.replaceChildren(card);
  };
  let latestCleanup = [];

  // replay the log so far, then follow it
  let current = S.rec.status && S.rec.status.session;
  if (current) showSwings(current);
  followEvents({
    onEvent: (ev) => {
      line(ev);
      if (ev.kind === "start" && !current) current = ev.session;
      if (ev.kind === "swing" && ev.session === current) { showSwings(ev.session, ev.swing); refreshSessions(); }
      if (ev.kind === "stop" && ev.session === current) markFinished(ev.session);
    },
    onStatus: paintStatus,
  });
  paintStatus(S.rec.status || { active: true });
}

export { pageRecord, rawCard, recordForm, recordLive };
