// The frame around every page: top bar (wordmark, Player or Lab navigation, recording pill, Lab switch)
// and the bottom tab bar on phones. The markup is in index.html; this keeps it in step with the route.

const LAST = { player: "swinglab_last_player", lab: "swinglab_last_lab" };
const ssGet = (k) => { try { return sessionStorage.getItem(k); } catch (_) { return null; } };
const ssSet = (k, v) => { try { sessionStorage.setItem(k, v); } catch (_) { /* ignore */ } };

/** Called by the router on every page: mode ("player" | "lab"), the nav key to highlight, the hash. */
function setShell(mode, navKey, hash) {
  document.body.dataset.mode = mode;
  if (navKey !== "settings") ssSet(LAST[mode], hash);
  document.querySelectorAll("[data-nav]").forEach((a) => {
    const on = a.dataset.nav === navKey || (a.dataset.nav === "lab" && mode === "lab");
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  const sw = document.querySelector("[data-switch]");
  if (sw) {
    const toLab = mode !== "lab";
    sw.textContent = toLab ? "Lab" : "Player";
    sw.href = toLab ? ssGet(LAST.lab) || "#/lab/record" : ssGet(LAST.player) || "#/";
    sw.title = toLab ? "Lab: recording, video sync, raw data and every engineering detail" : "Back to the golfer's view";
    sw.classList.toggle("in-lab", !toLab);
  }
  const tabLab = document.querySelector('.tabbar [data-nav="lab"]');
  if (tabLab) tabLab.href = mode === "lab" ? hash : ssGet(LAST.lab) || "#/lab/record";
  const cur = document.querySelector(`.nav-lab [data-nav="${navKey}"]`);
  if (cur && cur.scrollIntoView && mode === "lab") cur.scrollIntoView({ block: "nearest", inline: "nearest" });
}

/** Recording indicator in the top bar (and on the Today tab). */
function setRecDot(on) {
  document.querySelectorAll(".rec-dot").forEach((el) => { el.hidden = !on; });
}

export { setRecDot, setShell };
