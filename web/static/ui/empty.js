import { h } from "../core/dom.js";

/** Empty state: a short title, one sentence, and a verb-first action ("Start your first session"). */
function emptyState(title, text, action, href, onclick) {
  return h("div", { class: "card empty-state" },
    h("div", { class: "empty-mark", "aria-hidden": "true" }, flagMark(28)),
    h("h2", null, title),
    text ? h("p", null, text) : null,
    action ? (href ? h("a", { class: "btn primary", href, onclick }, action) : h("button", { class: "primary", onclick }, action)) : null);
}

/** The Swing Lab mark: a gold flag on its pin. */
function flagMark(size = 22) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", size);
  svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = '<ellipse cx="9" cy="20.5" rx="6" ry="1.5" fill="currentColor" opacity=".25"/>' +
    '<path d="M9 3v17" stroke="var(--gold)" stroke-width="1.8" stroke-linecap="round"/>' +
    '<path d="M9.8 3.4 19 7 9.8 10.6Z" fill="var(--gold)"/>';
  return svg;
}

export { emptyState, flagMark };
