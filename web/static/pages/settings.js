// Settings (the gear in the corner): appearance and detail on this device; goals, goal rows and phone
// access on the Mac (/api/settings → settings.json). New settings get a section here as Swing Lab grows.
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { getTheme, setTheme } from "../core/prefs.js";
import { route } from "../core/router.js";
import { getSettings, saveSettings } from "../core/settings.js";
import { LEVELS, defaultDetail, setDefaultDetail } from "../ui/detail.js";
import { METRICS, rowsFor } from "../ui/goalrows.js";
import { customiseRows } from "../ui/rowsheet.js";
import { goalsForm } from "../ui/goalsform.js";
import { clubSpecsForm } from "../ui/clubspecs.js";

function segPick(label, items, get, set) {
  const seg = h("div", { class: "seg", role: "radiogroup", "aria-label": label });
  const paint = () => [...seg.children].forEach((b) => { const on = b.dataset.v === get(); b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
  for (const [v, l] of items) seg.append(h("button", { "data-v": v, role: "radio", onclick: () => { set(v); paint(); } }, l));
  paint();
  return seg;
}
const wide = (el) => { el.classList.add("wide"); return el; };
const section = (title, where, ...body) => h("section", { class: "card set-card" },
  h("div", { class: "card-head" }, h("h2", null, title), where ? h("span", { class: "tag" }, where) : null), ...body);

function phoneCard(s, onPhone) {
  const host = h("div");
  const paint = (st) => {
    const on = !!s.phone_access;
    const box = h("input", { type: "checkbox", role: "switch", "aria-checked": on });
    box.checked = on;
    box.addEventListener("change", async () => {
      if (!box.checked && onPhone && !confirm("Turn Phone access off? This phone will lose the full app until it's turned on again on the Mac.")) { box.checked = true; return; }
      const r = await saveSettings({ phone_access: box.checked });
      s.phone_access = r.phone_access;
      if (!r.ok) host.append(h("div", { class: "note bad", style: "margin-top:8px" }, r.error || "Could not change it."));
      paint(await api("/api/phone/status").catch(() => null));
    });
    host.replaceChildren(...[
      h("label", { class: "switch-row" }, box, h("span", null, h("b", null, "Phone access"),
        h("span", { class: "muted small" }, "Paired phones on this Wi-Fi can use the whole Swing Lab (start sessions, watch swings). Starts with Swing Lab while it's on."))),
      on && st && st.on ? h("div", { class: "small", style: "margin-top:10px" },
        "On the phone, open ", h("span", { class: "mono" }, (st.urls && st.urls[0] || "").replace(/\/phone$/, "/")), ". ",
        "A phone that hasn't paired yet: pair it on ", h("a", { href: "#/lab/record" }, "Lab · Record"), " (Use a phone camera), first time only.") : null,
      on && st && !st.on ? h("div", { class: "note warn", style: "margin-top:10px" }, st.error || "The phone link isn't running.") : null,
      st && st.phones && st.phones.length ? h("div", { class: "small muted", style: "margin-top:8px" }, `${st.phones.length} paired phone${st.phones.length > 1 ? "s" : ""}: `, st.phones.map((p) => p.name).join(", ")) : null].filter(Boolean));
  };
  api("/api/phone/status").then(paint).catch(() => paint(null));
  return host;
}

async function pageSettings(main) {
  const s = await getSettings();
  const onPhone = location.protocol === "https:";
  const ver = await api("/api/version").catch(() => null);
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Settings"),
    h("p", { class: "lede" }, "Appearance and detail are saved on this device. Goals, goal rows and phone access are saved on the Mac, for every device."))));
  const rows = rowsFor({ board: "v2" }, s).map((k) => METRICS[k].name).join(", ");
  main.append(h("div", { class: "settings" },
    section("Appearance", "this device",
      segPick("Appearance", [["device", "Match device"], ["light", "Light"], ["dark", "Dark"]], getTheme, setTheme),
      h("p", { class: "muted small", style: "margin:10px 0 0" }, "Match device follows the light or dark setting of this phone or Mac.")),
    section("Detail on Player pages", "this device",
      segPick("Detail on Player pages", LEVELS, defaultDetail, setDefaultDetail),
      h("p", { class: "muted small", style: "margin:10px 0 0" }, "How much the swing and Today pages show. Each page can also be switched on its own.")),
    section("Goals", "this Mac", h("p", { class: "muted small", style: "margin:0 0 12px" },
      "Your targets: the goal rows, the verdicts and the tips check each swing against these. The defaults follow the notebook's Measurable performance goals; the tempo target there isn't confirmed yet."), goalsForm(s)),
    section("Goal rows", "this Mac", h("p", { class: "small", style: "margin:0 0 10px" }, "v2 swings show: ", h("b", null, rows), "."),
      h("button", { onclick: () => customiseRows(s, () => route()) }, "Customise rows")),
    wide(section("Clubs", "this Mac", h("p", { class: "muted small", style: "margin:0 0 12px" },
      "Leave a club's length empty to use the standard length (shown faint); enter it only if your club differs. Loft and lie are the club's standard values."),
    clubSpecsForm(s))),
    section("Phone", "this Mac", phoneCard(s, onPhone)),
    section("Video inbox", "this Mac", h("p", { class: "small", style: "margin:0 0 10px" }, h("span", { class: "mono" }, s.video_inbox || "~/Downloads"),
      ": where AirDropped 240 fps clips are looked for."), h("a", { class: "btn", href: "#/lab/import" }, "Import video →")),
    section("About", null, h("p", { class: "small muted", style: "margin:0" },
      "Swing Lab runs on this Mac and works offline", ver && ver.recording ? " (a session is recording now)" : "", ". More settings will appear here as Swing Lab grows."))));
}

export { pageSettings };
