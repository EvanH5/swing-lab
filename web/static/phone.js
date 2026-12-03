/* Swing Lab phone camera page (served only on the HTTPS LAN listener, /phone).
 * Pair with the code from the Mac's Record page, open a camera, follow the Record events and
 * upload one clip per swing (+ its frame log and the measured clock offset to the Mac).
 *
 * Server contract (all JSON unless noted, token in the X-Phone-Token header):
 *   POST /api/phone/pair      {code, name}            -> {token, name} | {error}
 *   GET  /api/phone/ping?t0=  -> {server_ms}
 *   GET  /api/phone/events?since=N  (long poll)        -> {events, status}
 *   POST /api/phone/hello     {camera, fps, settings, offset_ms, rtt_ms}
 *   POST /api/phone/upload?session&swing&ext&...      (body = the clip) -> {video} | {error}
 *   POST /api/phone/frames?video=data/video/...        (body = frames CSV) -> {ok}
 *   POST /api/phone/cookie    -> {ok, full_app} and the sl_phone cookie (for the full app)
 */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } },
    set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (_) {} },
  };
  let token = store.get("swinglab_phone_token");
  let cam = null, clipper = null, since = null, offset = null, polling = false, wakeLock = null;
  const pending = [];        // clips that failed to upload (kept in memory, retried)

  async function call(path, { method = "GET", body, json = true, headers = {} } = {}) {
    const h = { ...headers };
    if (token) h["X-Phone-Token"] = token;
    if (json && body !== undefined && !(body instanceof Blob) && typeof body !== "string") {
      h["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    const r = await fetch(path, { method, body, headers: h, cache: "no-store" });
    if (r.status === 401) { unpair("The Mac no longer knows this phone: pair again."); throw new Error("unpaired"); }
    const out = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
    if (!r.ok && !out.error) out.error = `HTTP ${r.status}`;
    return out;
  }

  function show(id) { ["pair", "main"].forEach((x) => $(x).classList.toggle("hidden", x !== id)); }
  function say(el, text, err) { $(el).textContent = text || ""; $(el).classList.toggle("err", !!err); }
  function logLine(text) {
    const li = document.createElement("li");
    li.textContent = `${new Date().toLocaleTimeString()}  ${text}`;
    $("log").prepend(li);
  }

  function unpair(msg) {
    token = null; store.set("swinglab_phone_token", null);
    polling = false;
    if (cam) cam.close();
    show("pair");
    say("pairMsg", msg || "");
  }

  async function pair() {
    const code = $("code").value.replace(/\D/g, "");
    const name = $("pname").value.trim() || "Phone";
    store.set("swinglab_phone_name", name);
    say("pairMsg", "Pairing…");
    try {
      const r = await fetch("/api/phone/pair", { method: "POST", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify({ code, name }) }).then((x) => x.json());
      if (r.error || !r.token) return say("pairMsg", r.error || "pairing failed", true);
      token = r.token; store.set("swinglab_phone_token", token);
      await enterMain();
    } catch (e) { say("pairMsg", "Can't reach the Mac: " + e.message, true); }
  }

  async function syncClock(rounds = 20) {
    const r = await SwingCam.measureOffset(async (t0) => {
      try { return (await call(`/api/phone/ping?t0=${t0}`)).server_ms; } catch (_) { return null; }
    }, rounds);
    if (r) {
      offset = r;
      $("offset").textContent = `${r.offset_ms >= 0 ? "+" : ""}${Math.round(r.offset_ms)} ms (round trip ${r.rtt_ms} ms)`;
    }
    return r;
  }

  async function fillCameras(selected) {
    const list = await SwingCam.listCameras();
    const sel = $("cam");
    sel.innerHTML = "";
    for (const c of list) {
      const o = document.createElement("option");
      o.value = c.deviceId; o.textContent = c.label;
      if (c.deviceId === selected) o.selected = true;
      sel.appendChild(o);
    }
    // default: a back camera (the 1x wide one if the labels say so)
    if (!selected) {
      const back = list.find((c) => /back/i.test(c.label) && !/ultra|tele|dual|triple/i.test(c.label)) || list.find((c) => /back/i.test(c.label));
      if (back) sel.value = back.deviceId;
    }
  }

  async function startCamera() {
    say("state", "Opening the camera…");
    try {
      const dev = $("cam").value || store.get("swinglab_phone_cam") || null;
      const got = await cam.open(dev, dev ? {} : { facingMode: "environment" });
      await fillCameras(dev || got.settings.deviceId);
      store.set("swinglab_phone_cam", $("cam").value);
      const s = got.settings;
      $("gives").textContent = `${s.width}×${s.height} at ${s.frameRate ? Math.round(s.frameRate) : "?"} fps (asked for the most it offers)`;
      if (!cam.hasFrameLog()) say("state", "This browser can't log frame times (no requestVideoFrameCallback): clips will be timed from the file only.", true);
      else say("state", "Ready. Press the club button to arm: recording starts by itself.");
      await call("/api/phone/hello", { method: "POST", body: { camera: got.label, fps: s.frameRate, settings: s,
                                                                offset_ms: offset?.offset_ms, rtt_ms: offset?.rtt_ms } });
      try { wakeLock = await navigator.wakeLock?.request("screen"); } catch (_) { /* not available */ }
      $("startBtn").textContent = "Restart camera";
    } catch (e) {
      say("state", "Camera: " + (e.message || e.name) + (location.protocol !== "https:" ? " (needs https)" : ""), true);
    }
  }

  function badge(state, msg) {
    const b = $("badge");
    b.className = "badge" + (state === "recording" ? " rec" : state === "finishing" ? " fin" : "");
    b.textContent = state === "recording" ? "● REC" : state === "finishing" ? "Finishing…" : "Waiting";
    if (msg) say("state", msg);
  }

  async function upload(clip, target) {
    const q = new URLSearchParams({
      session: target.session || "", swing: String(target.swing || ""), ext: clip.ext,
      fps: clip.fps ? clip.fps.toFixed(3) : "", start_wall_ms: String(Math.round(clip.start_wall_ms)),
      offset_ms: offset ? String(Math.round(offset.offset_ms)) : "", rtt_ms: offset ? String(offset.rtt_ms) : "",
      camera: clip.label || "", mime: clip.mime || "",
    });
    const r = await call(`/api/phone/upload?${q}`, { method: "POST", body: clip.blob, json: false,
                                                     headers: { "Content-Type": clip.blob.type || "application/octet-stream" } });
    if (r.error || !r.video) throw new Error(r.error || "upload failed");
    const csv = SwingCam.framesCsv(clip.frames, {
      clock: "phone", offset_ms: offset ? offset.offset_ms.toFixed(1) : "", rtt_ms: offset ? offset.rtt_ms : "",
      fps_measured: clip.fps ? clip.fps.toFixed(3) : "", mime: clip.mime, camera: clip.label || "",
    });
    await call(`/api/phone/frames?video=${encodeURIComponent(r.video)}`, { method: "POST", body: csv, json: false,
                                                                         headers: { "Content-Type": "text/csv" } });
    return r.video;
  }

  async function onClip(clip, target) {
    const name = `swing ${target.swing}`;
    try {
      await syncClock(8);                                        // re-measure right after each clip
      const v = await upload(clip, target);
      logLine(`${name}: sent (${(clip.blob.size / 1e6).toFixed(1)} MB, ${clip.fps ? clip.fps.toFixed(0) : "?"} fps) → ${v.split("/").pop()}`);
    } catch (e) {
      if (e.message === "unpaired") return;
      pending.push([clip, target]);
      logLine(`${name}: upload failed (${e.message}), will retry`);
    }
  }

  async function retryPending() {
    while (pending.length) {
      const [clip, target] = pending[0];
      try { await upload(clip, target); pending.shift(); logLine(`swing ${target.swing}: sent on retry`); }
      catch (_) { return; }
    }
  }

  async function poll() {
    if (polling) return;
    polling = true;
    let fails = 0;
    while (polling && token) {
      try {
        const r = await call(`/api/phone/events?since=${since == null ? "" : since}`);
        fails = 0;
        const st = r.status || {};
        $("mac").textContent = st.mac || "connected";
        $("session").textContent = st.active ? `${st.session} (board ${st.board || "?"})` : "not recording";
        for (const ev of r.events || []) if (clipper) await clipper.event(ev);
        since = r.next ?? since ?? 0;                              // the server's cursor (events are filtered)
        if (pending.length) retryPending();
      } catch (e) {
        if (e.message === "unpaired") return;
        fails++;
        $("mac").textContent = "not reachable, retrying…";
        await new Promise((r) => setTimeout(r, Math.min(5000, 500 * fails)));
      }
    }
  }

  async function enterMain() {
    show("main");
    // the full Swing Lab on this phone (Settings → Phone access on the Mac): the pairing token also
    // goes into a Secure, HttpOnly cookie, which the app's pages and videos send by themselves
    call("/api/phone/cookie", { method: "POST", body: {} })
      .then((r) => $("appLink").classList.toggle("hidden", !(r && r.full_app))).catch(() => {});
    if (!cam) {
      cam = new SwingCam.Camera($("preview"));
      clipper = new SwingCam.Clipper(cam, { onClip, onState: badge });
      setInterval(() => { const f = cam.liveFps(); $("fps").textContent = f ? `${f.toFixed(0)} fps` : ""; }, 1000);
    }
    await syncClock();
    await fillCameras(store.get("swinglab_phone_cam"));
    poll();
  }

  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState === "visible" && wakeLock !== null) {
      try { wakeLock = await navigator.wakeLock?.request("screen"); } catch (_) {}
    }
  });

  $("pairBtn").onclick = pair;
  $("code").addEventListener("keydown", (e) => { if (e.key === "Enter") pair(); });
  $("startBtn").onclick = startCamera;
  $("cam").onchange = startCamera;
  $("unpairBtn").onclick = () => unpair("");
  $("pname").value = store.get("swinglab_phone_name") || "";
  if (token) enterMain().catch(() => {}); else show("pair");
})();
