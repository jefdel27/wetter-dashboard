import * as I from "../icons.js";
import { de } from "../format.js";
import { tempLine, dayBars, animate } from "../charts.js";

// Gemeinsame Logik für antippbare Diagramme.
export function chartHost(page, app) {
  page.sel = {};
  page.charts = {};
  page.el.addEventListener("click", (e) => {
    let t = e.target;
    while (t && t !== page.el && !(t.getAttribute && t.getAttribute("data-chart"))) t = t.parentNode;
    if (!t || t === page.el || app.justDragged()) return;
    const key = t.getAttribute("data-chart");
    const ch = page.charts[key];
    if (!ch || !ch.index) return;
    app.touch();
    const r = t.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * 688;
    const i = ch.index(px);
    page.sel[key] = page.sel[key] === i ? null : i;
    page.renderChart(key, false);
  });
  page.renderChart = function (key, anim) {
    const box = page.el.querySelector('[data-chart="' + key + '"]');
    if (!box) return;
    const res = page.chartDefs[key](page.sel[key]);
    page.charts[key] = res;
    box.innerHTML = res.svg;
    if (anim) animate(box);
  };
  page.renderAll = function (anim) {
    Object.keys(page.chartDefs || {}).forEach((k) => page.renderChart(k, anim));
  };
}

export default {
  id: "days30",
  name: "30 Tage",
  init(el, app) {
    this.el = el;
    el.innerHTML =
      '<header class="hdr"><span class="js-range"></span></header><h1>30 Tage</h1>' +
      `<div class="kpi">${I.thermo}<span class="v js-t"></span><span class="u">Ø</span></div>` +
      '<div class="chart" data-chart="t" style="margin-top:6px"></div>' +
      `<div style="margin-top:26px"><div class="kpi">${I.drop("#64D2FF", 20)}<span class="v js-p"></span><span class="u">Σ</span></div>` +
      '<div class="chart" data-chart="p" style="margin-top:6px"></div></div>' +
      `<div style="margin-top:26px"><div class="kpi">${I.sunIcon}<span class="v js-s"></span><span class="u">Σ</span></div>` +
      '<div class="chart" data-chart="s" style="margin-top:6px"></div></div>';
    chartHost(this, app);
  },
  update(ctx) {
    const a = ctx.analysis;
    if (!a) return;
    const l = a.last30;
    const days = l.days.map((d) => d.date);
    this.el.querySelector(".js-range").textContent = l.label;
    this.el.querySelector(".js-t").textContent = l.t_mean === null ? "keine Daten" : de(l.t_mean) + " Grad Celsius";
    this.el.querySelector(".js-p").textContent = l.p_sum === null ? "keine Daten" : de(l.p_sum, 0) + " Millimeter";
    this.el.querySelector(".js-s").textContent = l.s_sum === null ? "keine Daten" : de(l.s_sum, 0) + " Stunden";
    this.chartDefs = {
      t: (sel) => tempLine({ values: l.days.map((d) => d.t), days, color: "#FF453A", sel, aria: "Temperaturverlauf der letzten 30 Tage" }),
      p: (sel) => dayBars({ values: l.days.map((d) => d.p), days, color: "#64D2FF", dim: "rgba(100,210,255,.5)", unit: "mm", minMax: 5, sel, aria: "Niederschlag pro Tag" }),
      s: (sel) => dayBars({ values: l.days.map((d) => d.s), days, color: "#FFD60A", dim: "rgba(255,214,10,.5)", unit: "h", minMax: 4, sel, aria: "Sonnenstunden pro Tag" }),
    };
    this.renderAll(false);
  },
  show() {
    this.sel = {};
    if (this.chartDefs) this.renderAll(true);
  },
};
