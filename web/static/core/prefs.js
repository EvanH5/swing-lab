// Per-device view preferences (this browser only): theme override, 3D / Simple replay.
// Goals and everything shared between devices live on the Mac (/api/settings).
const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const lsSet = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (_) { /* private window */ } };

const THEME_KEY = "swinglab_theme";
/** "device" (follow prefers-color-scheme), "light" or "dark". */
function getTheme() { const t = lsGet(THEME_KEY); return t === "light" || t === "dark" ? t : "device"; }
function setTheme(t) {
  lsSet(THEME_KEY, t === "light" || t === "dark" ? t : null);
  applyTheme();
}
function applyTheme() {
  const t = getTheme();
  if (t === "device") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  const dark = t === "dark" || (t === "device" && matchMedia("(prefers-color-scheme: dark)").matches);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = dark ? "#0f2a1f" : "#163a2b";
}
matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", applyTheme);

export { applyTheme, getTheme, lsGet, lsSet, setTheme };
