// 3D replay (three.js, bundled in vendor/three, loaded only when a replay opens): the club with the
// real printed head from the CAD folder (o.head, web/headmodel.py; a box if there's none), over a cream
// ground with a subtle grid and the target line. The clubhead trail is coloured by speed; a faint copy
// of the club stays at address, the face's direction is an arrow, and the impact position is marked.
// Optional: another swing as a grey ghost (lined up at impact), and an illustrative hand arc.
// Drag / pinch to orbit and zoom; preset cameras face-on, down the line and top. Driven by
// /api/v2orient and the swing page's playhead. The club pivots about the middle of the hands: the
// sensor measures the club's rotation, not where the hands go.
import { axesAt, faceCentre, headPath, loftedNormal, qAt, readouts, toWorld } from "./clubgeo.js";

const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || "#888";

function webglOk() {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch (_) { return false; }
}

// light copies of the CAD heads, kept for the page's life (they don't change while it's open)
const MESHES = new Map();
async function loadHead(url) {
  if (!MESHES.has(url)) {
    MESHES.set(url, fetch(url).then((r) => {
      if (!r.ok) throw new Error(`head model: HTTP ${r.status}`);
      return r.arrayBuffer();
    }).then((buf) => {
      const magic = new TextDecoder().decode(new Uint8Array(buf, 0, 4));
      if (magic !== "GPH1") throw new Error("head model: unknown format");
      const dv = new DataView(buf), nv = dv.getUint32(4, true), nt = dv.getUint32(8, true);
      return { pos: new Float32Array(buf, 12, nv * 3), idx: new Uint32Array(buf, 12 + nv * 12, nt * 3) };
    }).catch((e) => { MESHES.delete(url); throw e; }));
  }
  return MESHES.get(url);
}

/** makeReplay3D(o, opts) -> Promise<{el, draw(t), preset(name), setHands(on), setAddress(on), setGhost(o2|null), dispose()}>. */
async function makeReplay3D(o, opts = {}) {
  if (!webglOk()) throw new Error("WebGL isn't available in this browser");
  const THREE = await import("../vendor/three/three.module.js");
  const { OrbitControls } = await import("../vendor/three/OrbitControls.js");
  // world (orient.py): +X target, +Y the golfer's side, +Z up  ->  three.js: x, y up, z toward the viewer
  const W = (p) => new THREE.Vector3(p[0], p[2], -p[1]);
  const L = o.club.length_m;
  const total = (o.club.length_in || 0) * 0.0254 || L + 0.1;
  const ev = opts.events || o.events || {};

  const el = document.createElement("div");
  el.className = "replay3d";
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  el.append(renderer.domElement);
  const read = document.createElement("div");
  read.className = "replay-read";
  read.setAttribute("aria-live", "off");
  el.append(read);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(cssVar("--panel-2"));
  const camera = new THREE.PerspectiveCamera(35, 16 / 9, 0.01, 50);

  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8470, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(1.5, 3, 2);
  scene.add(sun);

  // ground at the address head's height (where the shaft axis meets the ground), grid, target line
  const ax0 = axesAt(o, o.q[0]);
  const groundY = -ax0.s[2] * L - 0.002;
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(6, 6), new THREE.MeshLambertMaterial({ color: new THREE.Color(cssVar("--bg")) }));
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = groundY;
  scene.add(ground);
  const grid = new THREE.GridHelper(6, 24, new THREE.Color(cssVar("--line")), new THREE.Color(cssVar("--line")));
  grid.position.y = groundY + 0.001;
  grid.material.transparent = true; grid.material.opacity = 0.6;
  scene.add(grid);
  const head0 = W(ax0.s.map((v) => -v * L));
  const tl = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(head0.x - 0.4, groundY + 0.002, head0.z), new THREE.Vector3(head0.x + 2.6, groundY + 0.002, head0.z)]),
    new THREE.LineDashedMaterial({ color: new THREE.Color(cssVar("--gold")), dashSize: 0.06, gapSize: 0.04 }));
  tl.computeLineDistances();
  scene.add(tl);

  // ---- the club: local +Y along the shaft from the ground point, +Z the face (square), +X = Y × Z
  const headMat = new THREE.MeshStandardMaterial({ color: 0x9aa1a6, metalness: 0.55, roughness: 0.42, side: THREE.DoubleSide });
  let headGeo = null, headNote = "";
  if (o.head && o.head.mesh) {
    try {
      const m = await loadHead(o.head.mesh);
      headGeo = new THREE.BufferGeometry();
      headGeo.setAttribute("position", new THREE.BufferAttribute(m.pos, 3));
      headGeo.setIndex(new THREE.BufferAttribute(m.idx, 1));
      headGeo.computeVertexNormals();
    } catch (e) { headNote = e.message; headGeo = null; }
  }
  const fc = faceCentre(o), nl = loftedNormal(o);
  function makeClub(mats) {
    const g = new THREE.Group();
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.0055, 0.0045, total - 0.32, 16), mats.steel);
    shaft.position.y = 0.05 + (total - 0.32) / 2;
    const grip = new THREE.Mesh(new THREE.CylinderGeometry(0.0125, 0.0095, 0.27, 16), mats.grip);
    grip.position.y = total - 0.135;
    g.add(shaft, grip);
    if (headGeo && !mats.simple) g.add(new THREE.Mesh(headGeo, mats.head));
    else {
      const box = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.045, 0.018), mats.head);
      box.position.set(fc[0], fc[1] + 0.008, fc[2] - 0.009);
      g.add(box);
    }
    return g;
  }
  const steel = new THREE.MeshStandardMaterial({ color: 0xb9bec2, metalness: 0.7, roughness: 0.35 });
  const club = makeClub({ steel, grip: new THREE.MeshStandardMaterial({ color: new THREE.Color(cssVar("--brand")), roughness: 0.8 }), head: headMat });
  // the face's direction (with the club's loft), from the middle of the face
  const arrow = new THREE.ArrowHelper(new THREE.Vector3(nl[0], nl[1], nl[2]), new THREE.Vector3(...fc), 0.11,
    new THREE.Color(cssVar("--gold")).getHex(), 0.025, 0.014);
  club.add(arrow);
  scene.add(club);

  const faint = (color, opacity) => new THREE.MeshBasicMaterial({ color: new THREE.Color(color), transparent: true, opacity, depthWrite: false });
  // a faint copy at address
  const addr = makeClub({ steel: faint(cssVar("--muted"), 0.22), grip: faint(cssVar("--muted"), 0.22), head: faint(cssVar("--muted"), 0.22), simple: !headGeo });
  if (headGeo) addr.add(new THREE.Mesh(headGeo, faint(cssVar("--muted"), 0.18)));
  scene.add(addr);

  const m4 = new THREE.Matrix4();
  function place(grp, oo, q, Lc) {
    const a = axesAt(oo, q);
    m4.makeBasis(W(a.x), W(a.s), W(a.f));
    grp.quaternion.setFromRotationMatrix(m4);
    grp.position.copy(W(a.s.map((v) => -v * Lc)));
  }
  place(addr, o, o.q[0], L);

  // ---- clubhead trail (middle of the face), coloured slow (gold) -> fast (red), drawn up to the playhead
  const t0 = ev.takeaway != null ? ev.takeaway - 50 : o.t_ms[0];
  const path = headPath(o, t0);
  const vmax = Math.max(1, ...path.V);
  const cSlow = new THREE.Color(cssVar("--gold")), cFast = new THREE.Color("#e0452b");
  const pos = new Float32Array(Math.max(1, path.P.length) * 3), col = new Float32Array(pos.length);
  path.P.forEach((p, i) => {
    const v = W(p); pos.set([v.x, v.y, v.z], i * 3);
    const c = cSlow.clone().lerp(cFast, Math.min(1, path.V[i] / vmax) ** 1.5);
    col.set([c.r, c.g, c.b], i * 3);
  });
  const trailGeo = new THREE.BufferGeometry();
  trailGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  trailGeo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const trail = new THREE.Line(trailGeo, new THREE.LineBasicMaterial({ vertexColors: true }));
  scene.add(trail);

  // impact: a ring where the face centre was at impact (shown once the playhead passes it)
  let impactMark = null;
  if (ev.impact != null && path.T.length) {
    let k = 0; while (k < path.T.length - 1 && path.T[k] < ev.impact) k++;
    impactMark = new THREE.Mesh(new THREE.SphereGeometry(0.014, 16, 12), new THREE.MeshBasicMaterial({ color: cFast }));
    impactMark.position.copy(W(path.P[k]));
    impactMark.visible = false;
    scene.add(impactMark);
  }

  // optional hand arc (illustrative only: the hands aren't measured)
  const arc = new THREE.Line(new THREE.BufferGeometry().setFromPoints(
    Array.from({ length: 65 }, (_, i) => { const a = (i / 64) * Math.PI * 2; return new THREE.Vector3(0.55 * Math.sin(a), 0.55 - 0.55 * Math.cos(a), 0); })),
    new THREE.LineDashedMaterial({ color: new THREE.Color(cssVar("--muted")), dashSize: 0.03, gapSize: 0.03 }));
  arc.computeLineDistances();
  arc.visible = false;
  scene.add(arc);
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(0.012, 16, 12), new THREE.MeshBasicMaterial({ color: new THREE.Color(cssVar("--gold")) })));   // the hands (pivot)

  // ---- another swing as a ghost, lined up at impact
  let ghost = null;
  function setGhost(o2) {
    if (ghost) { scene.remove(ghost.club, ghost.trail); ghost.trail.geometry.dispose(); ghost = null; }
    if (o2 && o2.available) {
      const g = makeClub({ steel: faint("#7d848a", 0.35), grip: faint("#7d848a", 0.35), head: faint("#7d848a", 0.3), simple: !headGeo });
      if (headGeo) g.add(new THREE.Mesh(headGeo, faint("#7d848a", 0.3)));
      const off = ev.impact != null && o2.events && o2.events.impact != null ? o2.events.impact - ev.impact : 0;
      const e2 = o2.events || {};
      const p2 = headPath(o2, e2.takeaway != null ? e2.takeaway - 50 : o2.t_ms[0]);
      const gGeo = new THREE.BufferGeometry().setFromPoints(p2.P.length ? p2.P.map(W) : [new THREE.Vector3()]);
      const gTrail = new THREE.Line(gGeo, new THREE.LineDashedMaterial({ color: 0x7d848a, dashSize: 0.02, gapSize: 0.012 }));
      gTrail.computeLineDistances();
      scene.add(g, gTrail);
      ghost = { club: g, trail: gTrail, o: o2, off, T: p2.T };
    }
    draw(cur);
  }

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.target.set(0, groundY * 0.3, 0);
  // presets: directions from the swing's centre; the distance fits a sphere of radius ~L around the hands
  const DIRS = { "face-on": [0, 0.08, 1], "down-the-line": [-1, 0.12, 0.02], top: [0.001, 1, 0.001], head: [0.55, 0.35, 1] };
  let current = "face-on";
  const headPos = new THREE.Vector3();
  const preset = (name) => {
    current = name;
    const d = new THREE.Vector3(...DIRS[name]).normalize();
    if (name === "head") {          // close on the clubhead, following it (drag still orbits around it)
      controls.target.copy(headPos);
      camera.position.copy(headPos).addScaledVector(d, 0.42);
      camera.up.set(0, 1, 0);
      controls.update(); render();
      return;
    }
    controls.target.set(0, groundY * 0.3, 0);
    const vf = (camera.fov * Math.PI) / 180, hf = 2 * Math.atan(Math.tan(vf / 2) * camera.aspect);
    const dist = (L * 1.12) / Math.sin(Math.min(vf, hf) / 2);
    camera.position.copy(controls.target).addScaledVector(d, dist);
    camera.up.set(0, 1, 0);
    controls.update(); render();
  };

  let raf = 0;
  const render = () => { renderer.render(scene, camera); };
  controls.addEventListener("change", () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(render); });
  const size = () => {
    const w = el.clientWidth || 640, h = el.clientHeight || Math.round(w * 9 / 16);
    renderer.setSize(w, h, false);
    const was = camera.aspect;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (Math.abs(was - camera.aspect) > 0.01) preset(current); else render();
  };
  const ro = new ResizeObserver(size);
  ro.observe(el);

  const sgn = (v, pos, neg) => `${Math.abs(v).toFixed(1)}° ${v >= 0 ? pos : neg}`;
  let cur = opts.t != null ? opts.t : o.t_ms[0];
  function draw(t) {
    cur = t;
    const q = qAt(o, t);
    place(club, o, q, L);
    headPos.copy(W(toWorld(o, axesAt(o, q), fc)));
    if (current === "head") {
      const off = camera.position.clone().sub(controls.target);
      controls.target.copy(headPos);
      camera.position.copy(headPos).add(off);
      controls.update();
    }
    let n = 0;
    while (n < path.T.length && path.T[n] <= t) n++;
    trailGeo.setDrawRange(0, n);
    if (impactMark) impactMark.visible = t >= ev.impact;
    if (ghost) {
      const t2 = t + ghost.off;
      place(ghost.club, ghost.o, qAt(ghost.o, t2), ghost.o.club.length_m);
      let k = 0; while (k < ghost.T.length && ghost.T[k] <= t2) k++;
      ghost.trail.geometry.setDrawRange(0, k);
    }
    const r = readouts(o, q);
    read.replaceChildren(...[
      ["Face", sgn(r.face_deg, "closed", "open")], ["Loft", r.loft_deg.toFixed(1) + "°"],
      ["Shaft lean", sgn(r.lean_deg, "fwd", "back")], ["Lie", r.lie_deg.toFixed(1) + "°"],
    ].map(([k, v]) => { const d = document.createElement("span"); d.innerHTML = `<i>${k}</i> <b>${v}</b>`; return d; }));
    render();
  }
  preset(opts.preset || "face-on");
  draw(cur);
  return {
    el, draw, preset, setGhost, headNote,
    hasHead: !!headGeo,
    setHands(on) { arc.visible = !!on; render(); },
    setAddress(on) { addr.visible = !!on; render(); },
    dispose() {
      ro.disconnect(); controls.dispose(); renderer.dispose();
      scene.traverse((x) => { if (x.geometry && x.geometry !== headGeo) x.geometry.dispose(); if (x.material && x.material.dispose) x.material.dispose(); });
      if (headGeo) headGeo.dispose();
    },
  };
}

export { makeReplay3D, webglOk };
