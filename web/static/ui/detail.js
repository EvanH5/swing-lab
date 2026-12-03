// Detail level for Player pages: Simple · Standard · Full. Remembered per device (localStorage);
// defaults Standard on a Mac-sized screen, Simple on a phone. A page can be switched on its own
// ("this page only") without changing the default; "Make default" saves it.
import { h } from "../core/dom.js";
import { lsGet, lsSet } from "../core/prefs.js";

const KEY = "swinglab_detail";
const LEVELS = [["simple", "Simple"], ["standard", "Standard"], ["full", "Full"]];
const RANK = { simple: 0, standard: 1, full: 2 };
const pageOnly = new Map();      // page -> level, for this visit only

function defaultDetail() {
  const v = lsGet(KEY);
  if (RANK[v] != null) return v;
  return matchMedia("(min-width: 1024px)").matches ? "standard" : "simple";
}
function setDefaultDetail(v) { lsSet(KEY, v); pageOnly.clear(); }
function getDetail(page) { return pageOnly.get(page) || defaultDetail(); }
/** True when the page's level is at least `level`. */
const atLeast = (cur, level) => RANK[cur] >= RANK[level];

/** The segmented switch. onChange(level) re-renders the page. */
function detailSwitch(page, onChange) {
  const cur = getDetail(page);
  const seg = h("div", { class: "seg detail-seg", role: "radiogroup", "aria-label": "How much detail" },
    LEVELS.map(([v, l]) => h("button", { class: v === cur ? "on" : "", role: "radio", "aria-checked": v === cur ? "true" : "false",
      onclick: () => { if (v === defaultDetail()) pageOnly.delete(page); else pageOnly.set(page, v); onChange(v); } }, l)));
  const differs = cur !== defaultDetail();
  return h("div", { class: "detail" }, seg,
    differs ? h("button", { class: "link small", title: "Use this level on every page of this device",
      onclick: () => { setDefaultDetail(cur); onChange(cur); } }, "Make default") : null);
}

export { LEVELS, atLeast, defaultDetail, detailSwitch, getDetail, setDefaultDetail };
