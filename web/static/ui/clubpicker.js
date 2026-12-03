// Club picker: the standard set of clubs plus any the player adds, for whichever club the sensor is in.
// Added clubs and the last club used are kept on the Mac (/api/settings ui.clubs, ui.last_club).
import { h } from "../core/dom.js";
import { getSettings, saveSettings } from "../core/settings.js";

const STANDARD_CLUBS = [
  "Driver", "3 Wood", "5 Wood", "3 Hybrid", "4 Hybrid",
  "4 Iron", "5 Iron", "6 Iron", "7 Iron", "8 Iron", "9 Iron",
  "Pitching Wedge", "Approach Wedge", "Sand Wedge", "Lob Wedge", "Putter",
];
const DEFAULT_CLUB = "Approach Wedge";
const ADD = "__add__";

/** "7iron", "7 Iron" and "7 iron" are the same club. */
const clubKey = (c) => String(c || "").toLowerCase().replace(/[^a-z0-9]+/g, "");

/**
 * A <select> of clubs with "Add a club…" at the end. Returns { el, get(), ready }.
 * opts.initial: club to select (default: the last club used, else Approach Wedge).
 * opts.onChange(club): called when the player picks or adds a club.
 */
function clubPicker(opts = {}) {
  const sel = h("select", { "aria-label": "Club" });
  const nameIn = h("input", { type: "text", placeholder: "e.g. 60° Wedge", maxlength: 40, style: "width:160px" });
  const addBtn = h("button", { type: "button" }, "Add");
  const cancelBtn = h("button", { type: "button" }, "Cancel");
  const msg = h("span", { class: "muted small" });
  const addRow = h("span", { class: "row", hidden: true }, nameIn, addBtn, cancelBtn, msg);
  const removeBtn = h("button", { type: "button", hidden: true, title: "Remove this club from the list" }, "Remove");
  const el = h("span", { class: "row" }, sel, removeBtn, addRow);
  let custom = [], current = opts.initial || "";

  const all = () => [...STANDARD_CLUBS, ...custom];
  const find = (c) => all().find((x) => clubKey(x) === clubKey(c));

  function fill() {
    // A club that isn't in the list (e.g. typed in the terminal logger) still shows, unsaved.
    const mine = current && !find(current) ? [...custom, current] : custom;
    sel.replaceChildren(
      h("optgroup", { label: "Standard clubs" }, STANDARD_CLUBS.map((c) => h("option", { value: c }, c))),
      mine.length ? h("optgroup", { label: "Your clubs" }, mine.map((c) => h("option", { value: c }, c))) : null,
      h("option", { value: ADD }, "+ Add a club…"));
    sel.value = find(current) || current || DEFAULT_CLUB;
    current = sel.value;
    showRemove();
  }
  // Only clubs the player added can be removed (sessions already recorded with it keep their name).
  function showRemove() {
    removeBtn.hidden = !custom.includes(current) || !addRow.hidden;
    removeBtn.textContent = "Remove";
    removeBtn.classList.remove("danger");
  }
  async function remove() {
    if (removeBtn.textContent === "Remove") {      // two clicks instead of a pop-up
      removeBtn.textContent = "Click again to remove";
      removeBtn.classList.add("danger");
      return;
    }
    const gone = current, before = custom;
    custom = custom.filter((c) => c !== gone);
    const r = await saveSettings({ ui: { clubs: custom } });
    if (!r || !r.ok) { custom = before; removeBtn.textContent = "Could not remove"; return; }
    current = DEFAULT_CLUB;
    fill();
    remember(current);
    if (opts.onChange) opts.onChange(current);
  }
  function showAdd(on) {
    addRow.hidden = !on;
    msg.textContent = "";
    if (on) { nameIn.value = ""; nameIn.focus(); } else sel.value = current;
    showRemove();
  }
  async function add() {
    const name = nameIn.value.trim().replace(/\s+/g, " ");
    if (!name) { msg.textContent = "Type a name first."; return; }
    if (!/[A-Za-z0-9]/.test(name)) { msg.textContent = "Use letters or numbers."; return; }
    const known = find(name);
    if (!known) {
      custom = [...custom, name];
      const r = await saveSettings({ ui: { clubs: custom } });
      if (!r || !r.ok) { custom = custom.slice(0, -1); msg.textContent = (r && r.error) || "Could not save."; return; }
    }
    current = known || name;
    fill();
    showAdd(false);
    remember(current);
    if (opts.onChange) opts.onChange(current);
  }

  sel.addEventListener("change", () => {
    if (sel.value === ADD) return showAdd(true);
    current = sel.value;
    showRemove();
    remember(current);
    if (opts.onChange) opts.onChange(current);
  });
  removeBtn.addEventListener("click", remove);
  removeBtn.addEventListener("blur", showRemove);   // clicking elsewhere cancels the first click
  addBtn.addEventListener("click", add);
  cancelBtn.addEventListener("click", () => showAdd(false));
  nameIn.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); add(); }
    if (e.key === "Escape") showAdd(false);
  });

  fill();
  const ready = getSettings().then((st) => {
    const ui = (st && st.ui) || {};
    custom = (Array.isArray(ui.clubs) ? ui.clubs : []).filter((c) => typeof c === "string" && c.trim() && !STANDARD_CLUBS.some((x) => clubKey(x) === clubKey(c)));
    if (!opts.initial && ui.last_club) current = ui.last_club;
    fill();
  });
  return { el, get: () => current, ready };
}

/** Remember the club for next time (best effort). */
function remember(club) {
  saveSettings({ ui: { last_club: club } }).catch(() => {});
}

export { clubPicker, clubKey, STANDARD_CLUBS };
