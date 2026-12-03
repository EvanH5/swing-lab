// Cached data from the server: a swing's rotation-rate profile, a v2 swing's 1 ms raw data, and the video list.
import { api } from "./api.js";
import { $ } from "./dom.js";
import { S } from "./state.js";

async function getProfile(session, swing) {
  const key = session + "/" + swing;
  if (!S.profiles.has(key)) {
    const r = await api(`/api/profile/${encodeURIComponent(session)}/${swing}`);
    S.profiles.set(key, r.points || []);
  }
  return S.profiles.get(key);
}

async function getV2Raw(session, swing) {
  const key = "v2raw:" + session + "/" + swing;
  if (!S.profiles.has(key)) S.profiles.set(key, await api(`/api/v2raw/${encodeURIComponent(session)}/${swing}`));
  return S.profiles.get(key);
}

// ---------- video vs sensor
let _videos = null;
async function videosData() { if (!_videos) _videos = await api("/api/videos"); return _videos; }

function resetVideos() { _videos = null; }

export { _videos, getProfile, getV2Raw, resetVideos, videosData };
