// Number, date and time formatting used across the site (decimals, signs, day names, mean and median).
const isNum = (v) => typeof v === "number" && isFinite(v);
const f0 = (v) => (isNum(v) ? Math.round(v).toLocaleString() : "–");
const f1 = (v) => (isNum(v) ? v.toFixed(1) : "–");
const f2 = (v) => (isNum(v) ? v.toFixed(2) : "–");
const sg0 = (v) => (isNum(v) ? (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(Math.round(v)) : "–");
const sg1 = (v) => (isNum(v) ? (Math.abs(v) < 0.05 ? "" : v > 0 ? "+" : "−") + Math.abs(v).toFixed(1) : "–");
const sg2 = (v) => (isNum(v) ? (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2) : "–");
const median = (xs) => {
  const a = xs.filter(isNum).sort((p, q) => p - q);
  if (!a.length) return null;
  const m = a.length >> 1;
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
};
const mean = (xs) => { const a = xs.filter(isNum); return a.length ? a.reduce((p, q) => p + q, 0) / a.length : null; };
function fmtWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}
function fmtDay(iso) {
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
function cssVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function rollWord(r) { return !isNum(r) ? "" : r > 0.05 ? "heel up" : r < -0.05 ? "toe up" : "level"; }

function shortDay(d) {
  const x = new Date(d + "T12:00");
  return isNaN(x) ? d : x.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
function clock(iso, sec) {
  const d = new Date(iso);
  if (!iso || isNaN(d)) return "";
  return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: sec ? "2-digit" : undefined });
}

const fileName = (p) => (p ? String(p).split("/").pop() : "");

export { clock, cssVar, f0, f1, f2, fileName, fmtDay, fmtWhen, isNum, mean, median, rollWord, sg0, sg1, sg2, shortDay };
