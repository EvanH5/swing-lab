/* Swing Lab front end: plain ES modules, no libraries, works offline. Served by web/server.py. */
import { api } from "./core/api.js";
import { h } from "./core/dom.js";
import { applyTheme } from "./core/prefs.js";
import { route } from "./core/router.js";
import { refreshSessions } from "./core/state.js";
import { runAuto } from "./ui/video.js";
import { LIVE } from "./live/camera-live.js";

// Globals the tests (web/test/*.py) and vsync_regression.py drive the page through.
Object.assign(window, { api, runAuto, LIVE, route });

applyTheme();
window.addEventListener("hashchange", route);

// Warn when the files on disk are newer than the running server (e.g. an old Swing Lab left running).
async function checkVersion() {
  const v = await api("/api/version").catch(() => null);
  // can't reach the Mac (phone out of Wi-Fi, Swing Lab closed): say so until it answers again
  let off = document.getElementById("offline");
  if (!v && !off) {
    off = h("div", { id: "offline", class: "stale", role: "alert" }, "Can't reach Swing Lab on the Mac. Check it's running and on the same Wi-Fi.");
    document.querySelector(".top").after(off);
  } else if (v && off) off.remove();
  const old = v && v.running !== v.on_disk;
  let bar = document.getElementById("stale");
  if (old && !bar) {
    bar = h("div", { id: "stale", class: "stale", role: "status" },
      "Swing Lab has been updated since this server started. Close its Terminal window and open Swing Lab again to use the new version",
      v.recording ? " (after you finish the current session)." : ".");
    document.querySelector(".top").after(bar);
  } else if (!old && bar) bar.remove();
}

(async () => {
  try { await refreshSessions(); } catch (e) { console.error(e); }
  await route();
  checkVersion();
  setInterval(checkVersion, 30000);
  window.addEventListener("online", checkVersion);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkVersion(); });
})();
