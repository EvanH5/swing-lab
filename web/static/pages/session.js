// Session page: the swings, setup and static tests of one recording session.
import { api } from "../core/api.js";
import { $, h, s } from "../core/dom.js";
import { f1, f2, fmtDay, fmtWhen, isNum, mean } from "../core/fmt.js";
import { dayHref, dayOfSession } from "../core/state.js";
import { fold } from "../ui/card.js";
import { overlayChart, setupAverage, swingsTable } from "../ui/tables.js";

async function pageSession(main, name) {
  const d = await api(`/api/session/${encodeURIComponent(name)}`);
  if (d.error) { main.append(h("p", { class: "empty" }, "Session not found.")); return; }
  const m = d.session, sw = d.swings;
  const day = dayOfSession(m);
  main.append(h("div", { class: "page-head" }, h("div", null,
    h("div", { class: "crumbs" }, h("a", { href: "#/lab/sessions" }, "Lab · Sessions"), " / ", h("a", { href: dayHref(day) }, fmtDay(day + "T12:00")), " / ", m.name),
    h("h1", null, "Session file ", h("span", { class: "mono", style: "font-size:18px" }, m.name)),
    h("p", { class: "lede" }, [m.club, fmtWhen(m.start), m.version ? "prototype " + m.version : "", m.who_am_i ? `WHO_AM_I ${m.who_am_i}` : "", m.notes].filter(Boolean).join(" · ")))));
  if (sw.length) {
    main.append(h("div", { class: "card" }, h("h2", null, "Swings"), swingsTable(sw)));
    main.append(fold("All swings, lined up at peak", "rotation rate overlay", () => overlayChart(sw)));
    const su = setupAverage(sw);
    if (su) main.append(fold("Head at setup", su.sub, su.build));
  } else if (!d.statics.length) {
    main.append(h("div", { class: "card empty" }, "Nothing was recorded in this session."));
  }
  if (d.statics.length) {
    const t = h("table", null, h("thead", null, h("tr", null, h("th", null, "Test"), h("th", null, "Time"),
      h("th", { class: "r" }, "Gyro mean °/s (x, y, z)"), h("th", { class: "r" }, "Gyro noise °/s"), h("th", { class: "r" }, "Accel mean g"), h("th", { class: "r" }, "Accel noise mg"))));
    const tb = h("tbody");
    for (const x of d.statics) {
      const tri = (k, fn) => ["x", "y", "z"].map((a) => fn(x[`${k}_${a}`])).join(", ");
      tb.append(h("tr", null, h("td", null, x.test), h("td", { class: "muted" }, fmtWhen(x.time)),
        h("td", { class: "r" }, tri("gyro_mean_dps", f2)), h("td", { class: "r" }, tri("gyro_noise_std_dps", f2)),
        h("td", { class: "r" }, tri("accel_mean_g", (v) => (isNum(v) ? v.toFixed(3) : "–"))), h("td", { class: "r" }, tri("accel_noise_std_mg", f1))));
    }
    t.append(tb);
    main.append(fold("Static tests", `${d.statics.length} test${d.statics.length === 1 ? "" : "s"}`, h("div", null, h("div", { class: "tbl-wrap" }, t),
      h("p", { class: "muted small", style: "margin:8px 0 0" }, "Accel values are as logged (raw, not calibrated)."))));
  }
}

export { pageSession };
