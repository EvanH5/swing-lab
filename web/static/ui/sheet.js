// A modal sheet (bottom sheet on phones, centred dialog on the Mac), built on <dialog>.
import { h } from "../core/dom.js";

/** openSheet(title, body, actions) -> close(). actions: [{label, primary, onclick}] (onclick may return false to stay open). */
function openSheet(title, body, actions = []) {
  const dlg = h("dialog", { class: "sheet", "aria-label": title });
  const close = () => { dlg.close(); dlg.remove(); };
  dlg.append(h("div", { class: "sheet-head" }, h("h2", null, title), h("button", { class: "link", "aria-label": "Close", onclick: close }, "Close")),
    h("div", { class: "sheet-body" }, body),
    actions.length ? h("div", { class: "sheet-actions" }, actions.map((a) => h("button", { class: a.primary ? "primary" : "",
      onclick: async () => { if ((await a.onclick()) !== false) close(); } }, a.label))) : null);
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) close(); });
  document.body.append(dlg);
  dlg.showModal();
  return close;
}

export { openSheet };
