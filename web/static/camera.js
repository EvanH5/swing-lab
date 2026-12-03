/* Swing Lab live camera: one clip per swing, from any camera the browser can open
 * (Mac built-in, USB webcam, iPhone as Continuity Camera, or a phone opening /phone).
 * Used by the Record page (app.js) and the phone page (phone.js). No libraries.
 *
 *   const cam = new SwingCam.Camera(previewVideoEl);
 *   await cam.open(deviceId)            // asks for the highest frame rate the camera offers
 *   const clipper = new SwingCam.Clipper(cam, { onClip, onState });
 *   clipper.event(ev)                   // feed the Record events: arming / armed / arm_abort / swing
 *
 * A clip starts at "arming" (the board's '# Hold still...'), is thrown away on "arm_abort"
 * ('# Cancelled.', '# Timed out', '# Not still enough', '# Calibration failed'), and ends
 * TAIL_MS after "swing" (the report has arrived). onClip gets the blob, its extension, the
 * frame log and the measured frame rate.
 *
 * Frame log: the container's frame rate can't be trusted (MediaRecorder stamps frames as
 * they arrive; webcams drop frames in low light), so every frame shown in the preview is
 * logged with requestVideoFrameCallback: presented count, media time, the camera's capture
 * time when the browser gives it, and the wall clock (ms since 1970, this device's clock).
 */
(function () {
  "use strict";
  const TYPES = ["video/mp4;codecs=avc1", "video/mp4", "video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
  const TAIL_MS = 1500;
  const MAX_CLIP_MS = 120000;        // an arming that never ends (board unplugged): give up

  function pickType() {
    if (!window.MediaRecorder) return null;
    for (const t of TYPES) if (MediaRecorder.isTypeSupported(t)) return t;
    return "";                                  // let the browser choose
  }
  const extOf = (mime) => (/mp4/.test(mime) ? "mp4" : /webm/.test(mime) ? "webm" : /quicktime/.test(mime) ? "mov" : "mp4");
  const median = (xs) => { if (!xs.length) return null; const s = [...xs].sort((a, b) => a - b); return s[s.length >> 1]; };

  async function listCameras() {
    if (!navigator.mediaDevices?.enumerateDevices) return [];
    const all = await navigator.mediaDevices.enumerateDevices();
    return all.filter((d) => d.kind === "videoinput").map((d, i) => ({ deviceId: d.deviceId, label: d.label || `Camera ${i + 1}` }));
  }

  class Camera {
    constructor(video) {
      this.video = video;
      this.stream = null;
      this.settings = null;
      this.log = null;          // frame rows while recording
      this.allTimes = [];       // recent wall times of every preview frame (live fps readout)
      this._cbOn = false;
    }

    async open(deviceId, want = {}) {
      this.close();
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("this browser can't open a camera here (needs https or 127.0.0.1)");
      const fps = want.fps || 240;          // ideal: the browser gives the highest it can
      const base = { frameRate: { ideal: fps }, width: { ideal: want.width || 1920 }, height: { ideal: want.height || 1080 } };
      if (deviceId) base.deviceId = { exact: deviceId };
      else if (want.facingMode) base.facingMode = want.facingMode;
      try {
        this.stream = await navigator.mediaDevices.getUserMedia({ video: base, audio: false });
      } catch (e) {
        // some cameras refuse the size + rate together: fall back to rate only
        if (e.name !== "OverconstrainedError") throw e;
        const v = { frameRate: { ideal: fps } };
        if (deviceId) v.deviceId = { exact: deviceId };
        this.stream = await navigator.mediaDevices.getUserMedia({ video: v, audio: false });
      }
      const track = this.stream.getVideoTracks()[0];
      // ask again for the camera's own maximum, if it says what that is
      const caps = track.getCapabilities ? track.getCapabilities() : {};
      if (caps.frameRate?.max && caps.frameRate.max > (track.getSettings().frameRate || 0)) {
        try { await track.applyConstraints({ frameRate: { ideal: caps.frameRate.max } }); } catch (_) { /* keep what we got */ }
      }
      this.settings = track.getSettings();
      this.label = track.label;
      this.video.muted = true;
      this.video.playsInline = true;
      this.video.srcObject = this.stream;
      await this.video.play().catch(() => {});
      this._startCallbacks();
      return { settings: this.settings, label: this.label, capabilities: caps };
    }

    close() {
      if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
      this._cbOn = false;
      if (this.video) this.video.srcObject = null;
    }

    _startCallbacks() {
      const v = this.video;
      if (!("requestVideoFrameCallback" in HTMLVideoElement.prototype)) return;   // the page says so
      this._cbOn = true;
      const cb = (now, md) => {
        if (!this._cbOn) return;
        const cap = md.captureTime;
        const wall = performance.timeOrigin + (cap ?? md.expectedDisplayTime ?? now);
        this.allTimes.push(wall);
        if (this.allTimes.length > 240) this.allTimes.shift();
        if (this.log) this.log.push([md.presentedFrames, md.mediaTime.toFixed(6), cap == null ? "" : cap.toFixed(3),
                                     (md.expectedDisplayTime ?? now).toFixed(3), wall.toFixed(3)]);
        v.requestVideoFrameCallback(cb);
      };
      v.requestVideoFrameCallback(cb);
    }

    /** Frame rate over the last ~2 s of preview frames (what the camera really delivers). */
    liveFps() {
      const t = this.allTimes.filter((x) => x > this.allTimes[this.allTimes.length - 1] - 2000);
      if (t.length < 5) return null;
      const d = median(t.slice(1).map((x, i) => x - t[i]));
      return d ? 1000 / d : null;
    }

    hasFrameLog() { return "requestVideoFrameCallback" in HTMLVideoElement.prototype; }

    startRecording() {
      if (!this.stream) throw new Error("no camera open");
      const mime = pickType();
      if (mime === null) throw new Error("this browser can't record video (no MediaRecorder)");
      const opts = { videoBitsPerSecond: 12e6 };
      if (mime) opts.mimeType = mime;
      const rec = new MediaRecorder(this.stream, opts);
      const parts = [];
      rec.ondataavailable = (e) => { if (e.data && e.data.size) parts.push(e.data); };
      this.log = [];
      const startWall = performance.timeOrigin + performance.now();
      rec.start(1000);
      this.rec = { rec, parts, mime: rec.mimeType || mime, startWall };
    }

    /** Stops; resolves {blob, mime, ext, frames, fps, start_wall_ms, settings, label} (or null if discarded). */
    stopRecording(keep = true) {
      const r = this.rec;
      this.rec = null;
      const frames = this.log || [];
      this.log = null;
      if (!r) return Promise.resolve(null);
      return new Promise((resolve) => {
        r.rec.onstop = () => {
          if (!keep) return resolve(null);
          const mime = r.mime || (r.parts[0] && r.parts[0].type) || "video/mp4";
          const blob = new Blob(r.parts, { type: mime.split(";")[0] });
          const walls = frames.map((f) => +f[4]);
          const d = median(walls.slice(1).map((x, i) => x - walls[i]).filter((x) => x > 0));
          resolve({ blob, mime, ext: extOf(mime), frames, fps: d ? 1000 / d : (this.settings?.frameRate || null),
                    start_wall_ms: r.startWall, settings: this.settings, label: this.label });
        };
        try { r.rec.state === "inactive" ? r.rec.onstop() : r.rec.stop(); } catch (_) { resolve(null); }
      });
    }

    recording() { return !!this.rec; }
  }

  /** frame log rows -> CSV text */
  function framesCsv(frames, extra = {}) {
    const head = Object.entries(extra).map(([k, v]) => `# ${k}=${String(v).replace(/\s+/g, "_")}`).join("\n");
    return (head ? head + "\n" : "") + "presented,media_time_s,capture_time_ms,expected_display_ms,wall_ms\n" +
           frames.map((f) => f.join(",")).join("\n") + "\n";
  }

  /** Turns Record events into clips: arming -> record, arm_abort -> discard, swing -> stop TAIL_MS later. */
  class Clipper {
    constructor(cam, { onClip, onState } = {}) {
      this.cam = cam;
      this.onClip = onClip || (() => {});
      this.onState = onState || (() => {});
      this.state = "idle";       // idle | recording | finishing
      this.timer = null;
      this.guard = null;
      this.enabled = true;
    }

    _set(s, msg) { this.state = s; this.onState(s, msg); }

    async _discard(msg) {
      clearTimeout(this.timer); clearTimeout(this.guard);
      if (this.cam.recording()) await this.cam.stopRecording(false);
      this._set("idle", msg);
    }

    async event(ev) {
      if (!this.enabled || !this.cam.stream) return;
      const k = ev.kind;
      if (k === "arming") {
        if (this.state === "finishing") return;                    // the previous clip is still closing
        if (this.state === "recording") await this._discard("new arming: the unfinished clip was thrown away");
        try { this.cam.startRecording(); } catch (e) { this._set("idle", String(e.message || e)); return; }
        this.meta = { arming_wall_ms: Date.now() };
        this.guard = setTimeout(() => this._discard("no swing within 2 minutes: clip thrown away"), MAX_CLIP_MS);
        this._set("recording", "recording (arming)");
      } else if (k === "armed" && this.state === "recording") {
        this.meta.armed_wall_ms = Date.now();
        this._set("recording", "recording (armed)");
      } else if (k === "arm_abort" && this.state === "recording") {
        await this._discard(`arming ended without a swing (${ev.line || ev.text || "cancelled"}): clip thrown away`);
      } else if (k === "swing_begin" && this.state === "recording") {
        this.meta.swing_begin = ev;
      } else if (k === "swing" && this.state === "recording") {
        clearTimeout(this.guard);
        this._set("finishing", "swing reported: recording 1.5 s more");
        const target = { session: ev.session, swing: ev.swing, swing_event: ev, ...this.meta };
        this.timer = setTimeout(async () => {
          const clip = await this.cam.stopRecording(true);
          this._set("idle", clip ? "clip saved, uploading" : "no clip");
          if (clip) this.onClip(clip, target);
        }, TAIL_MS);
      } else if (k === "stop" || k === "error") {
        if (this.state === "recording") await this._discard("session ended: unfinished clip thrown away");
      }
    }
  }

  /** Clock offset to the Mac by a ping exchange: offset = server - (t0 + t1) / 2, from the fastest third. */
  async function measureOffset(pingFn, rounds = 20) {
    const res = [];
    for (let i = 0; i < rounds; i++) {
      const t0 = Date.now();
      const s = await pingFn(t0);
      const t1 = Date.now();
      if (s != null) res.push({ rtt: t1 - t0, off: s - (t0 + t1) / 2 });
    }
    if (!res.length) return null;
    res.sort((a, b) => a.rtt - b.rtt);
    const best = res.slice(0, Math.max(1, Math.floor(res.length / 3)));
    return { offset_ms: median(best.map((r) => r.off)), rtt_ms: best[0].rtt, rounds: res.length };
  }

  window.SwingCam = { Camera, Clipper, listCameras, framesCsv, measureOffset, pickType, extOf, TAIL_MS };
})();
