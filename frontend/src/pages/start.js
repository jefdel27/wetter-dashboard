import * as I from "../icons.js";
import { de, esc, WD, MON, hm } from "../format.js";

function sensorBig(s, warnIds) {
  const humAlert = warnIds["hum_high_" + s.id] || warnIds["hum_low_" + s.id];
  const humColor = humAlert ? "#FF9F0A" : "#64D2FF";
  return (
    `<div class="sensor${s.stale ? " stale" : ""}">` +
    `<div class="sensor-name">${esc(s.name)}</div>` +
    `<div class="sensor-temp"><div class="big">${s.temp === null ? "–" : de(s.temp) + "°"}</div><span class="arrow">${I.trend(s.temp_trend, 30, "Temperatur")}</span></div>` +
    (s.hum === null || s.hum === undefined
      ? ""
      : `<div class="sensor-hum${humAlert ? " alert" : ""}">${I.drop(humColor, 18)}<span>${de(s.hum, 0)} %</span>${I.trend(s.hum_trend, 18, "Luftfeuchte")}</div>`) +
    `</div>`
  );
}

function sensorSmall(s) {
  return (
    `<div class="sensor-small${s.stale ? " stale" : ""}" style="opacity:${s.stale ? 0.4 : 1}"><span class="n">${esc(s.name)}</span>` +
    `<span>${s.temp === null ? "–" : de(s.temp) + "°"}</span>` +
    (s.hum === null || s.hum === undefined ? "" : `<span class="muted" style="margin-left:12px">${de(s.hum, 0)} %</span>`) +
    `</div>`
  );
}

function sortedSensors(list) {
  // Außen zuerst, dann Innen – in der Reihenfolge der Einstellungen.
  return list.filter((s) => s.role === "outdoor").concat(list.filter((s) => s.role !== "outdoor"));
}

export default {
  id: "start",
  name: "Start",
  init(el, app) {
    this.el = el;
    this.app = app;
    el.innerHTML =
      '<header class="hdr split"><span class="js-date"></span><div class="hdr-right"><span class="js-status"></span>' +
      `<button class="icon-btn js-dim" aria-label="Nachtmodus">${I.moon}</button></div></header>` +
      '<div class="js-sensors"></div><div class="sep" style="margin:56px 0 44px"></div>' +
      '<div class="hours js-hours"></div><div class="sep" style="margin:36px 0 48px"></div>' +
      '<p class="fact js-fact"></p><div class="suntimes js-sun"></div>' +
      '<div class="sep" style="margin:48px 0 32px"></div><div class="js-warn"></div>';
    this.$ = (c) => el.querySelector(c);
    this.$(".js-dim").addEventListener("click", () => app.toggleDim());
    this.$(".js-warn").addEventListener("click", (e) => {
      let t = e.target;
      while (t && t !== el && !t.getAttribute("data-w")) t = t.parentNode;
      if (!t || t === el || app.justDragged()) return;
      const w = (this.warnings || [])[+t.getAttribute("data-w")];
      if (w) app.openWarning(w);
    });
  },
  tick(now, fresh, demo) {
    this.$(".js-date").textContent = WD[now.getDay()] + " " + now.getDate() + ". " + MON[now.getMonth()] + "  " + hm(now) + (demo ? "  ·  DEMO" : "");
    this.$(".js-status").innerHTML = fresh ? '<span class="dot" role="img" aria-label="Daten aktuell"></span>' : I.staleClock;
  },
  update(ctx) {
    const st = ctx.state;
    if (!st) return;
    const warnIds = {};
    st.warnings.forEach((w) => { warnIds[w.id] = true; });

    const sens = sortedSensors(st.sensors);
    const big = sens.slice(0, 2), small = sens.slice(2);
    this.$(".js-sensors").innerHTML =
      `<div class="sensors">${big.map((s) => sensorBig(s, warnIds)).join("")}</div>` +
      (small.length ? `<div class="sensors-small">${small.map(sensorSmall).join("")}</div>` : "");

    this.$(".js-hours").innerHTML = st.hours.length
      ? st.hours
          .map(
            (h, i) =>
              `<div class="hour"><div class="h" style="font-weight:${i === 0 ? 600 : 400}">${h.label}</div>` +
              `<div class="ic">${I.weather(h.icon, 44)}${h.pop ? `<div class="p">${h.pop} %</div>` : ""}</div>` +
              `<div class="t">${de(h.temp, 0)}°</div></div>`
          )
          .join("")
      : '<div class="empty">Vorhersage gerade nicht verfügbar</div>';

    const f = st.fact;
    this.$(".js-fact").innerHTML = f
      ? `${esc(f.before)}<b style="color:${f.color}">${esc(f.value)}</b>${esc(f.after)}`
      : '<span class="empty">Wetterfakten erscheinen, sobald die DWD-Daten geladen sind.</span>';

    this.$(".js-sun").innerHTML =
      (st.sun.rise ? `<span>${I.sunrise}${st.sun.rise}</span>` : "") + (st.sun.set ? `<span>${I.sunset}${st.sun.set}</span>` : "");

    this.warnings = st.warnings;
    this.$(".js-warn").innerHTML = st.warnings.length
      ? st.warnings
          .map(
            (w, i) =>
              `<button class="warn-row" data-w="${i}" aria-haspopup="dialog">${w.icon === "drop" ? I.drop(w.color, 28) : I.triangle(w.color, 28)}` +
              `<span class="t">${esc(w.title)}</span><span class="m">${esc(w.meta)}</span>${I.chevron}</button>`
          )
          .join("")
      : "";
  },
};
