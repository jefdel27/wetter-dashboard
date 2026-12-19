import { de, esc } from "../format.js";
import { compareLines } from "../charts.js";
import { chartHost } from "./days30.js";

export const compareTemp = {
  id: "compare_temp",
  name: "Temperatur",
  init(el, app) {
    this.el = el;
    el.innerHTML =
      '<header class="hdr"><span class="js-range"></span></header><h1>Temperatur</h1>' +
      '<div class="kpi" style="margin:-8px 0 18px"><span class="v js-kpi" style="color:#FF453A"></span><span class="u js-kpit"></span></div>' +
      '<div style="margin-bottom:20px"><div class="chart-title">Letzte 5 Jahre</div><div class="chart" data-chart="c0"></div></div>' +
      '<div style="margin-bottom:20px"><div class="chart-title">Vor 10, 25, 50 und 100 Jahren</div><div class="chart" data-chart="c1"></div></div>';
    chartHost(this, app);
  },
  update(ctx) {
    const a = ctx.analysis;
    if (!a) return;
    const t = a.compare.temp;
    this.el.querySelector(".js-range").textContent = a.compare.label;
    const k = t.kpi;
    this.el.querySelector(".js-kpi").textContent = k ? (k.value >= 0 ? "+" : "−") + de(Math.abs(k.value)) + "°" : "";
    this.el.querySelector(".js-kpit").textContent = k ? k.word + " als im Schnitt der letzten 5 Jahre" : "";
    const main = { label: t.current.label, values: t.current.values, color: "#FF453A", has_data: true };
    const days = a.compare.days;
    this.chartDefs = {};
    t.charts.forEach((c, i) => {
      this.chartDefs["c" + i] = (sel) =>
        compareLines({ main, lines: c.lines, days, sel, aria: "Temperatur " + main.label + " im Vergleich: " + c.title });
    });
    this.renderAll(false);
  },
  show() {
    this.sel = {};
    if (this.chartDefs) this.renderAll(true);
  },
};

function bars(id, name, key, color, unit, unitLong) {
  return {
    id,
    name,
    init(el) {
      this.el = el;
      el.innerHTML =
        `<header class="hdr"><span class="js-range"></span></header><h1 style="margin-bottom:10px">${name}</h1>` +
        `<div class="kpi" style="margin-top:2px"><span class="v js-kpi" style="color:${color}"></span><span class="u js-kpit"></span></div>` +
        '<div class="cmp js-cmp"></div>';
    },
    update(ctx) {
      const a = ctx.analysis;
      if (!a) return;
      const d = a.compare[key];
      this.el.querySelector(".js-range").textContent = a.compare.label;
      const k = d.kpi;
      this.el.querySelector(".js-kpi").textContent = k ? (k.value >= 0 ? "+" : "−") + Math.abs(k.value) + " %" : "";
      this.el.querySelector(".js-kpit").textContent = k ? k.word + " als im Schnitt der letzten 5 Jahre" : "";
      let mx = d.norm || 0;
      d.groups.forEach((g) => g.rows.forEach((r) => { if (r.value !== null && r.value > mx) mx = r.value; }));
      mx = mx || 1;
      // Balkenbereich: Zeile = 54 (Jahr) + 18 + Balken + 18 + 110 (Wert) bei 688 Breite.
      const BAR_X = 72, BAR_W = 688 - 72 - 128;
      let html = "";
      if (d.norm !== null) {
        const nx = Math.round(BAR_X + (d.norm / mx) * BAR_W);
        html +=
          `<div class="cmp-norm" style="left:${nx}px"></div>` +
          `<div class="cmp-norm-l" style="left:${Math.max(0, Math.min(528, nx - 80))}px">Ø 1991–2020: ${de(d.norm, 0)} ${unit}</div>`;
      }
      d.groups.forEach((g) => {
        html += `<div class="cmp-group">${g.title ? `<div class="cmp-group-t">${esc(g.title)}</div>` : ""}`;
        g.rows.forEach((r) => {
          const cur = !!r.current;
          const has = r.value !== null;
          html +=
            `<div class="cmp-row"><span class="y" style="font-weight:${cur ? 700 : 400};color:${cur ? color : "#FFFFFF"}">${r.year}</span>` +
            `<div class="b"><div data-w="${has ? Math.round((r.value / mx) * 100) : 0}" style="background:${cur ? color : "#3A3A3C"}"></div></div>` +
            (has
              ? `<span class="v" style="font-weight:${cur ? 700 : 400}">${de(r.value, 0)} ${unit}</span>`
              : '<span class="v none">keine Daten</span>') +
            `</div>`;
        });
        html += "</div>";
      });
      const box = this.el.querySelector(".js-cmp");
      box.innerHTML = html;
      this.grow(!this.visible);
    },
    grow(instant) {
      const bars = this.el.querySelectorAll("[data-w]");
      for (let i = 0; i < bars.length; i++) {
        if (instant) bars[i].style.webkitTransition = bars[i].style.transition = "none";
        bars[i].style.width = bars[i].getAttribute("data-w") + "%";
      }
    },
    show() {
      this.visible = true;
      const bars = this.el.querySelectorAll("[data-w]");
      for (let i = 0; i < bars.length; i++) {
        bars[i].style.webkitTransition = bars[i].style.transition = "none";
        bars[i].style.width = "0";
      }
      this.el.getBoundingClientRect();
      for (let i = 0; i < bars.length; i++) {
        // Zeilen nacheinander, je 120 ms versetzt
        const d = "width 1.8s cubic-bezier(0.45, 0, 0.2, 1) " + i * 0.12 + "s";
        bars[i].style.webkitTransition = bars[i].style.transition = d;
        bars[i].style.width = bars[i].getAttribute("data-w") + "%";
      }
    },
    hide() {
      this.visible = false;
    },
    unitLong,
  };
}

export const comparePrecip = bars("compare_precip", "Niederschlag", "precip", "#64D2FF", "mm", "Millimeter");
export const compareSun = bars("compare_sun", "Sonne", "sun", "#FFD60A", "h", "Stunden");
