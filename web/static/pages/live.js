// Today while a session records: the live view. A big number for the last swing (readable from a few
// feet), the board's state (press the button / hold still / armed / swing), the last swing's verdict
// and rows, Cancel arming and the two-click Finish. Same events and finish as Lab · Record
// (live/recorder.js); the screen is kept awake while it's open.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { clock, f1, f2, isNum } from "../core/fmt.js";
import { route } from "../core/router.js";
import { getSettings } from "../core/settings.js";
import { S, refreshSessions, swingHref } from "../core/state.js";
import { finishButton, followEvents, keepAwake, startSession } from "../live/recorder.js";
import { verdict } from "../tips.js";
import { setRecDot } from "../ui/shell.js";
import { camIcon } from "../ui/card.js";
import { clubPicker } from "../ui/clubpicker.js";
import { goalRow, onGoal, speedOf, statusIcon, tempoOf } from "../ui/goalrows.js";
import { openSheet } from "../ui/sheet.js";
import { V2_CHECKED, isV2 } from "../ui/v2.js";

const STATE = {
  start: ["ready", "Press the club button at address."],
  arming: ["arming", "Hold still…"],
  armed: ["armed", "Armed: swing when ready."],
  swing_begin: ["swing", "Swing!"],
  arm_abort: ["ready", "Arming ended: press the button again."],
  error: ["error", null],
  ble: ["ready", null],
};

async function pageLive(main, st) {
  const settings = await getSettings();
  const g = settings.goals;
  let current = st.session, last = null, swings = [];
  const release = keepAwake();
  setRecDot(true);
  S.cleanup.push(release);

  const stateEl = h("div", { class: "live-state", role: "status", "aria-live": "polite" });
  const heroNum = h("div", { class: "hero-num serif" }, "–");
  const heroUnit = h("span", { class: "hero-unit" });
  const heroLabel = h("div", { class: "overline" }, "WAITING FOR THE FIRST SWING");
  const heroBody = h("div");
  const listHost = h("div");
  const err = h("div");
  const chips = h("div", { class: "row live-chips" });

  const fin = finishButton({
    getCurrent: () => current,
    onFinished: (name, msg) => {
      msg.replaceChildren(h("span", { class: "tag good" }, "saved"));
      main.prepend(h("div", { class: "note", style: "margin-bottom:12px" }, `Session ${name} saved. `,
        h("a", { href: "#/", onclick: () => setTimeout(route, 0) }, "Back to Today")));
    },
    onError: (text) => err.replaceChildren(h("div", { class: "note bad", style: "margin-top:8px" }, text)),
  });
  const cancel = h("button", { title: "Cancel the current arming", onclick: async () => {
    // v1 cancels with x; on v2 x is the sensor self-test and a = arm / cancel (like the button), so
    // a v2 only gets it while it's arming or armed (a would arm an idle board)
    const v1 = S.rec.status && S.rec.status.board === "v1";
    if (!v1 && !/st-(arming|armed)/.test(stateEl.className)) { err.replaceChildren(h("div", { class: "note", style: "margin-top:8px" }, "Not arming: nothing to cancel.")); return; }
    const r = await api("/api/record/cmd", { cmd: v1 ? "x" : "a" });
    err.replaceChildren(r.ok ? "" : h("div", { class: "note bad", style: "margin-top:8px" }, r.error));
  } }, "Cancel arming");

  main.append(
    h("div", { class: "page-head live-head" },
      h("div", null, h("div", { class: "overline" }, h("span", { class: "live-dot", "aria-hidden": "true" }), "RECORDING"),
        h("h1", null, st.club || "Live session"), chips),
      h("div", { class: "row" }, fin.msg, fin.btn)),
    h("div", { class: "grid live-grid" },
      h("div", { class: "card live-card" }, stateEl, heroLabel, h("div", { class: "hero" }, heroNum, heroUnit), heroBody,
        h("div", { class: "row", style: "margin-top:16px" }, cancel, h("a", { class: "btn", href: "#/lab/record" }, "All controls (Lab)")), err),
      listHost));

  const setState = (kind, text) => {
    const s = STATE[kind] || ["ready", text];
    stateEl.className = "live-state st-" + s[0];
    stateEl.textContent = (kind === "error" ? text : s[1]) || text || "";
  };
  setState("start");

  const paintChips = (status) => {
    const last2 = swings.length ? swings[swings.length - 1] : null;
    chips.replaceChildren(...[
      h("span", { class: "tag" }, `${status.swings ?? swings.length} swing${(status.swings ?? swings.length) === 1 ? "" : "s"}`),
      status.board ? h("span", { class: "tag " + (status.board === "v2" ? "v2" : "") }, status.board === "v1" ? "v1 board" : status.board === "v2" ? "v2.0 board" : "board not identified yet") : null,
      last2 && isNum(last2.v2_battery_v) ? h("span", { class: "tag" }, `battery ${f2(last2.v2_battery_v)} V`) : null,
      h("span", { class: "tag" }, "USB")].filter(Boolean));
  };

  const paintLast = () => {
    if (!last) return;
    const ctx = { goals: g, day: swings };
    const v2 = isV2(last);
    const sp = speedOf(last), tp = tempoOf(last);
    heroLabel.textContent = `SWING ${last.swing} · ${clock(last.time)}`;
    heroNum.textContent = v2 && isNum(sp) ? f1(sp) : isNum(tp) ? f2(tp) : "–";
    heroUnit.textContent = v2 && isNum(sp) ? "mph" : isNum(tp) ? ": 1 tempo" : "";
    const tip = verdict(last, { goals: g, day: swings, checked: (k) => !!V2_CHECKED[k] });
    heroBody.replaceChildren(
      h("p", { class: "verdict" }, tip.verdict, tip.estimate ? h("span", { class: "est" }, "estimate") : null),
      h("div", { class: "grows" }, (v2 ? ["tempo", "face"] : ["backswing", "downswing"]).map((k) => goalRow(k, last, ctx, { context: true }))),
      h("div", { class: "tipbox" }, tip.tip),
      h("a", { class: "more small", href: swingHref(last.session, last.swing) }, "Open the swing →"));
  };
  const paintList = () => {
    if (!swings.length) { listHost.replaceChildren(); return; }
    const ctx = { goals: g, day: swings };
    listHost.replaceChildren(h("div", { class: "card slist-card" }, h("div", { class: "card-head" }, h("h2", null, "This session")),
      h("div", { class: "slist", style: "--cols:24px minmax(0,1fr) auto 60px 22px" },
        [...swings].reverse().map((x) => h("a", { class: "slist-row", href: swingHref(x.session, x.swing) },
          statusIcon(isNum(tempoOf(x)) ? (onGoal(x, ctx) ? "good" : "warn") : null), h("span", { class: "nm" }, `Swing ${x.swing}`),
          h("span", { class: "tm" }, clock(x.time)), h("span", { class: "r num" }, isV2(x) && isNum(speedOf(x)) ? f1(speedOf(x)) : isNum(tempoOf(x)) ? f2(tempoOf(x)) : "–"),
          h("span", { class: "vd" }, x.video ? camIcon() : ""))))));
  };
  const loadSwings = async (session, newest) => {
    const d = await api(`/api/session/${encodeURIComponent(session)}`);
    if (!d.swings) return;
    swings = d.swings;
    last = (newest && swings.find((x) => x.swing === newest)) || swings[swings.length - 1] || null;
    paintLast(); paintList(); paintChips(S.rec.status || {});
  };
  if (current) loadSwings(current);
  S.rec.status = st;
  paintChips(st);
  followEvents({
    onEvent: (ev) => {
      if (ev.kind === "start" && !current) current = ev.session;
      if (STATE[ev.kind]) setState(ev.kind, ev.text);
      // Bluetooth: say when the club is being looked for, connects or drops (not every message)
      if (ev.kind === "ble" && /^(Looking|Reconnecting|Connected|Connection lost)/.test(ev.text)) setState("ble", ev.text);
      if (ev.kind === "swing" && ev.session === current) {
        setState("start");
        stateEl.textContent = `Swing ${ev.swing} saved. Press the button for the next one.`;
        loadSwings(ev.session, ev.swing); refreshSessions();
      }
      if (ev.kind === "stop" && ev.session === current) fin.markFinished(ev.session);
    },
    onStatus: (status) => { S.rec.status = status; paintChips(status); setRecDot(status.active); },
  });
}

/** Start recording (Player): club + board, the rest as Lab · Record's defaults (vault Session log, test-log row). */
async function startRecordingSheet() {
  const ports = await api("/api/ports").catch(() => ({ ports: [], pyserial: false }));
  const club = clubPicker();
  const ble = ports.ble && ports.ble.available ? ports.ble : null;
  const port = h("select", { "aria-label": "Board" }, (ports.ports.length ? ports.ports : ble ? [] : [""]).map((p) => h("option", { value: p }, p ? "USB · " + p.replace("/dev/cu.", "") : "(no board found)")),
    ble ? h("option", { value: ble.port }, `Bluetooth · ${ble.name} (v2 club)`) : null);
  port.value = ports.default || ports.ports[0] || (ble ? ble.port : "");
  const msg = h("div");
  const problems = [];
  if (!ports.pyserial && !ble) problems.push("pyserial isn't installed for this Python: pip3 install pyserial, then restart Swing Lab.");
  if (!ports.ports.length && !ble) problems.push("No board found. Plug in the USB cable, then try again.");
  const body = h("div", { class: "start-form" },
    problems.map((p) => h("div", { class: "note warn", style: "margin-bottom:10px" }, p)),
    h("div", { class: "field" }, "Club", club.el),
    h("label", { class: "field", style: "margin-top:12px" }, "Board", port),
    h("p", { class: "muted small", style: "margin:12px 0 0" }, "Adds the session to the project notes' Session log and a test-log row, like the launcher. Notes, raw capture and the cameras are on Lab · Record."),
    msg);
  openSheet("Start recording", body, [
    { label: "More options", onclick: () => { location.hash = "#/lab/record"; } },
    { label: "● Start", primary: true, onclick: async () => {
      msg.replaceChildren(h("div", { class: "note", style: "margin-top:10px" }, port.value === "ble" ? "Looking for the club over Bluetooth (press its button if it's asleep)…" : "Opening the port (the board resets, about 2 s)…"));
      const r = await startSession({ port: port.value, club: club.get() });
      if (!r.ok) { msg.replaceChildren(h("div", { class: "note bad", style: "margin-top:10px" }, r.error || "Could not start.")); return false; }
      if (location.hash === "#/" || location.hash === "") route(); else location.hash = "#/";
    } },
  ]);
}

export { pageLive, startRecordingSheet };
