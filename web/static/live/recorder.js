// Recording machinery shared by Lab · Record and the Today live view (moved out of recordLive,
// same behaviour): starting a session, the two-click finish (no browser pop-up), and following the
// Record events by long-poll until the page changes (route() clears S.rec.token).
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { S, refreshSessions } from "../core/state.js";

/** POST /api/record/start, then refresh the lists and the status. Returns the server's answer. */
async function startSession({ port, club, notes = "", vault = true, test_log = true }) {
  const r = await api("/api/record/start", { port, club, notes, vault, test_log });
  if (r.ok) {
    await refreshSessions();
    S.rec.status = await api("/api/record/status");
  }
  return r;
}

/**
 * The Finish button: the first click arms it for 5 s ("Click again to finish"), the second stops.
 * opts: getCurrent() -> session name; onFinished(name, msgEl); onError(text).
 * Returns { btn, msg, markFinished(name) } (markFinished also runs when a "stop" event arrives).
 */
function finishButton(opts) {
  const finish = h("button", { class: "danger" }, "■ Finish session");
  const finishMsg = h("span", { class: "muted small" });
  let armedUntil = 0, armTimer = 0, finished = false;
  const resetFinish = () => { armedUntil = 0; clearTimeout(armTimer); finish.textContent = "■ Finish session"; finish.classList.remove("primary"); };
  const markFinished = (name) => {
    if (finished) return;
    finished = true;
    resetFinish();
    finish.disabled = true;
    opts.onFinished(name, finishMsg);
    refreshSessions();
  };
  finish.addEventListener("click", async () => {
    if (finished) return;
    if (Date.now() > armedUntil) {
      armedUntil = Date.now() + 5000;
      finish.textContent = "Click again to finish";
      finish.classList.add("primary");
      finishMsg.textContent = "writes the Session log and test-log row";
      clearTimeout(armTimer);
      armTimer = setTimeout(() => { resetFinish(); if (!finished) finishMsg.textContent = ""; }, 5000);
      return;
    }
    resetFinish();
    finish.disabled = true;
    finishMsg.textContent = "Finishing… saving files and writing the Session log";
    let r;
    try { r = await api("/api/record/stop", {}); } catch (e) { r = { ok: false, error: "Lost contact with Swing Lab: " + e.message }; }
    if (r.ok) return markFinished(r.session);
    const st = await api("/api/record/status").catch(() => null);
    if (st && !st.active) return markFinished(opts.getCurrent() || "");   // it had already finished
    finish.disabled = false;
    finishMsg.textContent = "";
    opts.onError(r.error || "Could not finish the session.");
  });
  return { btn: finish, msg: finishMsg, markFinished };
}

/**
 * Follow the Record events of the current session: replays this session's events from the start, then
 * long-polls. onEvent(ev) per event, onStatus(status) after each batch. Stops when the page changes.
 */
function followEvents({ onEvent, onStatus }) {
  const myToken = {};
  S.rec.token = myToken;          // route() clears it, which stops the poll loop
  // replay only this session's events (older sessions' "stop" events used to disable Finish)
  let since = (S.rec.status && S.rec.status.first_event) || 0;
  (async function poll() {
    while (S.rec.token === myToken) {
      let r;
      try { r = await api(`/api/record/events?since=${since}`); } catch (e) { await new Promise((ok) => setTimeout(ok, 1500)); continue; }
      if (S.rec.token !== myToken) return;
      for (const ev of r.events) {
        since = ev.i + 1;
        onEvent(ev);
      }
      onStatus(r.status);
    }
  })();
}

/** Keep the screen awake while recording (Wake Lock API where supported). Returns release(). */
function keepAwake() {
  let lock = null, on = true;
  const get = async () => { try { if (on && navigator.wakeLock && document.visibilityState === "visible") lock = await navigator.wakeLock.request("screen"); } catch (_) { /* not allowed */ } };
  const vis = () => { if (document.visibilityState === "visible") get(); };
  document.addEventListener("visibilitychange", vis);
  get();
  return () => { on = false; document.removeEventListener("visibilitychange", vis); try { lock && lock.release(); } catch (_) { /* gone */ } };
}

export { finishButton, followEvents, keepAwake, startSession };
