/* Swing Lab coaching tips: a small, documented rules module (kept simple on purpose).
 *
 * verdict(swing, ctx) -> { verdict, tip, estimate, rule }
 *   swing: one swing (a /api/session or /api/swings row; v1 or v2)
 *   ctx:   { goals (from /api/settings), day: [swings of the same day], checked(key) -> bool }
 *
 * Rules are tried in order; the first that applies gives the tip. Text states what was MEASURED
 * against the player's goal, never technique advice: the measurements aren't checked against
 * references yet (decided 2026-11-23). When any input of the chosen rule is unchecked (every v2
 * number until a reference session), the verdict stays neutral and `estimate` is true.
 * A real coaching engine can replace this file later; pages only call verdict().
 */
const isNum = (v) => typeof v === "number" && isFinite(v);
const isV2 = (x) => x && x.board === "v2";
const r1 = (v) => (Math.round(v * 10) / 10).toFixed(1);
const mph = (mps) => mps * 2.23694;

/** The inputs the rules use, per board. */
function inputs(sw) {
  return isV2(sw)
    ? { tempo: sw.v2_ratio_1ms ?? sw.tempo_ratio, tempoKey: "v2_ratio_1ms", face: sw.v2_face_deg, speed: isNum(sw.v2_speed_c_mps) ? mph(sw.v2_speed_c_mps) : null }
    : { tempo: sw.tempo_ratio, tempoKey: null, face: null, speed: null };
}
function healthProblem(sw) {
  if (sw.gyro_clip_samples > 0) return "the gyro clipped";
  if (sw.i2c_read_failures > 0 || sw.bus_read_failures > 0) return "sensor read failures";
  if (sw.v2_sensor_resets > 0) return "a sensor restart (check its power connection)";
  if (sw.v2_sample_gaps > 0) return "gaps in the samples";
  if (sw.v2_capture && !String(sw.v2_capture).startsWith("ok")) return "a short capture";
  return null;
}
const tempoOff = (t, g) => isNum(t) && Math.abs(t / g.tempo_ratio - 1) * 100 > g.tempo_tol_pct;
const faceOff = (f, g) => isNum(f) && Math.abs(f) > g.face_tol_deg;
const faceWord = (f) => (f > 0 ? "closed" : "open");

/**
 * RULES: id, inputs (for the estimate check), test(sw, in, ctx) -> bool, text(sw, in, ctx) -> {verdict, tip}.
 * Keep to about five; add new ones only once their inputs are checked against references.
 */
const RULES = [
  { id: "health", keys: [],
    test: (sw) => !!healthProblem(sw),
    text: (sw) => ({ verdict: "Check the club before the next swing.", tip: `The sensor reported ${healthProblem(sw)} on this swing (Lab · Sensor health).` }) },
  { id: "no-tempo", keys: [],
    test: (sw, x) => !isNum(x.tempo),
    text: () => ({ verdict: "Tempo wasn't found on this swing.", tip: "The swing's timing couldn't be read; try the next one." }) },
  { id: "tempo", keys: ["tempo"],
    test: (sw, x, c) => tempoOff(x.tempo, c.goals),
    text: (sw, x, c) => ({ verdict: "Tempo off your goal.",
      tip: `Next: tempo was ${x.tempo.toFixed(2)} : 1, ${x.tempo > c.goals.tempo_ratio ? "a longer backswing" : "a quicker backswing"} than your ${c.goals.tempo_ratio} : 1 goal (±${c.goals.tempo_tol_pct} %).` }) },
  { id: "face", keys: ["face"],
    test: (sw, x, c) => faceOff(x.face, c.goals),
    text: (sw, x, c) => ({ verdict: "Face off your goal at impact.",
      tip: `Next: face was ${r1(Math.abs(x.face))}° ${faceWord(x.face)} at impact, outside your ±${c.goals.face_tol_deg}° goal.` }) },
  { id: "speed-drop", keys: ["speed"],
    test: (sw, x, c) => isNum(x.speed) && isNum(c.daySpeed) && c.dayN >= 3 && x.speed < c.daySpeed * 0.95,
    text: (sw, x, c) => ({ verdict: "Speed down on today.",
      tip: `Next: club speed was ${r1(x.speed)} mph, ${Math.round((1 - x.speed / c.daySpeed) * 100)} % under today's average of ${r1(c.daySpeed)}.` }) },
  { id: "on-goal", keys: ["tempo", "face"],
    test: () => true,
    text: (sw, x) => ({ verdict: isNum(x.face) ? "Good swing. Tempo and face on target." : "Good swing. Tempo on target.",
      tip: "Next: same again." }) },
];

function verdict(sw, ctx) {
  const x = inputs(sw);
  const g = ctx.goals;
  const day = (ctx.day || []).filter((d) => isV2(d) && isNum(d.v2_speed_c_mps));
  const c = { goals: g, daySpeed: day.length ? day.reduce((a, d) => a + mph(d.v2_speed_c_mps), 0) / day.length : null, dayN: day.length };
  const rule = RULES.find((r) => r.test(sw, x, c));
  const out = rule.text(sw, x, c);
  const keyOf = { tempo: x.tempoKey, face: isV2(sw) ? "v2_face_deg" : null, speed: isV2(sw) ? "v2_speed_c_mps" : null };
  const estimate = rule.keys.some((k) => keyOf[k] && !(ctx.checked && ctx.checked(keyOf[k])));
  if (estimate && rule.id === "on-goal")      // unchecked inputs: no praise, just what was measured
    out.verdict = isNum(x.face) ? "Tempo and face inside your goals." : "Tempo inside your goal.";
  return { verdict: out.verdict, tip: out.tip, estimate, rule: rule.id };
}

export { RULES, verdict };
