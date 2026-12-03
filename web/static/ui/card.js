// Reusable page pieces: cards, folding sections, number tiles, legends and the camera icon.
import { $, append, h, s } from "../core/dom.js";

function camIcon(title) {
  const svg = s("svg", { viewBox: "0 0 16 12", width: 15, height: 11, class: "cam" },
    s("rect", { x: 0.5, y: 1.5, width: 10, height: 9, rx: 2 }), s("path", { d: "M11 5 L15.5 2.5 V9.5 L11 7 Z" }));
  return h("span", { class: "cam-wrap", title: title || "has a video" }, svg);
}

/** A card whose body is hidden until clicked. content: element(s), or a function (built on first open). */
function fold(title, sub, content, opts = {}) {
  const det = h("details", { class: "card fold", style: opts.style ?? "margin-top:16px" });
  const body = h("div", { class: "fold-body" });
  det.append(h("summary", null, h("h2", null, title), sub ? h("span", { class: "muted small" }, sub) : null), body);
  let built = false;
  const build = async () => {
    if (built) return;
    built = true;
    try { append(body, [typeof content === "function" ? await content() : content]); }
    catch (e) { body.append(h("div", { class: "note bad" }, "Something went wrong: " + e.message)); }
    requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  };
  det.addEventListener("toggle", () => det.open && build());
  if (opts.open) det.open = true;
  if (opts.open || typeof content !== "function") build();
  return det;
}
/** The inside of a card without its title (keeps any buttons that sat next to the title). */
function cardBody(card) {
  const kids = [...card.childNodes];
  const first = kids[0];
  if (first && first.tagName === "H2") kids.shift();
  else if (first && first.classList && first.classList.contains("card-head")) {
    const h2 = first.querySelector(":scope > h2");
    if (h2) h2.remove();
    if (!first.childNodes.length) kids.shift();
  }
  return kids;
}
/** Table that shows its main columns and hides the cells marked class "x" until "All columns" is clicked. */
function slimTable(table) {
  const wrap = h("div", { class: "tbl-wrap slim" }, table);
  if (!table.querySelector(".x")) return wrap;
  const btn = h("button", { class: "link small" }, "Show all columns");
  btn.addEventListener("click", () => { const on = wrap.classList.toggle("all"); btn.textContent = on ? "Fewer columns" : "Show all columns"; });
  return h("div", null, wrap, h("div", { class: "row end", style: "margin-top:6px" }, btn));
}

function legend(items) {
  return h("div", { class: "legend" }, items.map((it) =>
    h("span", null, h("i", { class: it.box ? "box" : "", style: `background:${it.color}` }), it.label)));
}

// ------------------------------------------------------------------ small cards
function tile(k, v, unit, sub, cls) {
  return h("div", { class: "tile " + (cls || "") }, h("div", { class: "k" }, k),
    h("div", { class: "v" }, v, unit ? h("small", null, unit) : null), sub ? h("div", { class: "s" }, sub) : null);
}

export { camIcon, cardBody, fold, legend, slimTable, tile };
