// Goals and Player settings, kept on the Mac (/api/settings → settings.json), cached for the page.
import { api } from "./api.js";

let cache = null;
/** {goals, goal_defaults, ui, phone_access, video_inbox}; falls back to the defaults if the server is older. */
async function getSettings() {
  if (!cache) {
    try { cache = await api("/api/settings"); } catch (_) { cache = null; }
    if (!cache || !cache.goals) cache = { goals: { tempo_ratio: 3, tempo_tol_pct: 8, tempo_confirmed: false, face_tol_deg: 2, speed_target_mph: null }, ui: {} };
  }
  return cache;
}
async function saveSettings(body) {
  const r = await api("/api/settings", body);
  if (r && r.ok) cache = r;
  return r;
}

export { getSettings, saveSettings };
