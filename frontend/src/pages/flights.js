// Flugbewegungen in der Nähe: Karte mit farbigen Flugzeugen und Tabelle (nach Entfernung).
import { de, esc, hm } from "../format.js";

const PALETTE = ["#FF9F0A", "#30D158", "#FF375F", "#64D2FF", "#BF5AF2", "#FFD60A", "#A2845E", "#5E5CE6", "#FF6482", "#66D4CF"];
const PLANE = "M12 1.5c.9 0 1.4.8 1.4 1.8V9l8.1 4.9v2.2l-8.1-2.5v4.6l2.4 1.8v1.7L12 20.6l-3.8 1.1V20l2.4-1.8v-4.6l-8.1 2.5v-2.2L10.6 9V3.3c0-1 .5-1.8 1.4-1.8z";
const POLL_MS = 10 * 1000;
const MAX_ROWS = 6;
const FONT = 'font-family="-apple-system, Helvetica Neue, sans-serif"';

function thou(v) {
  return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

export default {
  id: "flights",
  name: "Flüge",
  init(el, app) {
    this.el = el;
    this.app = app;
    this.colors = {};
    this.sel = null;
    el.innerHTML =
      '<header class="hdr"><span class="js-st"></span><span class="js-time" style="margin-left:12px"></span></header>' +
      '<div class="fl-title"><h1>Flüge</h1><span class="muted js-count"></span></div>' +
      '<div class="fl-map"><img class="js-map" alt="" style="display:none"><div class="js-svg"></div>' +
      '<div class="radar-attr js-attr"></div><div class="radar-msg js-msg">Flugdaten werden geladen …</div></div>' +
      '<div class="fl-row fl-head"><span></span><span>Flug</span><span>Typ</span><span>Strecke</span><span>Höhe</span><span class="r">Entf.</span></div>' +
      '<div class="js-rows"></div>';
    this.$ = (c) => el.querySelector(c);
    el.addEventListener("click", (e) => {
      if (app.justDragged()) return;
      let t = e.target;
      while (t && t !== el && !(t.getAttribute && t.getAttribute("data-hex"))) t = t.parentNode;
      if (!t || t === el) return;
      app.touch();
      const hx = t.getAttribute("data-hex");
      this.sel = this.sel === hx ? null : hx;
      this.renderMap();
      this.renderRows();
    });
  },
  tick(now, fresh) {
    this.$(".js-time").textContent = hm(now);
    const ok = this.data && !this.data.stale && Date.now() - this.received < 60 * 1000;
    this.$(".js-st").innerHTML = ok ? '<span class="dot" role="img" aria-label="Live-Daten aktuell"></span>' : "";
  },
  color(hex) {
    if (!this.colors[hex]) {
      const used = {};
      Object.keys(this.colors).forEach((k) => { used[this.colors[k]] = true; });
      const free = PALETTE.filter((c) => !used[c]);
      this.colors[hex] = free.length ? free[0] : PALETTE[Object.keys(this.colors).length % PALETTE.length];
    }
    return this.colors[hex];
  },
  setData(d) {
    this.data = d;
    this.received = Date.now();
    // Farben von Flugzeugen freigeben, die nicht mehr da sind.
    const present = {};
    d.planes.forEach((p) => { present[p.hex] = true; });
    Object.keys(this.colors).forEach((k) => { if (!present[k]) delete this.colors[k]; });
    if (this.sel && !present[this.sel]) this.sel = null;
    const map = this.$(".js-map");
    if (map.getAttribute("src") !== d.map) {
      map.onload = () => { map.style.display = "block"; };
      map.src = d.map;
    }
    this.$(".js-msg").textContent = "";
    this.tick(new Date());
    this.$(".js-attr").textContent = d.attribution;
    const n = d.planes.length;
    this.$(".js-count").textContent = (n === 1 ? "1 Flugzeug" : n + " Flugzeuge") + " · " + de(d.radius_km, 0) + " km";
    this.renderMap();
    this.renderRows();
  },
  renderMap() {
    const d = this.data;
    if (!d) return;
    const W = d.size[0], H = d.size[1], CX = W / 2, CY = H / 2, R = d.ring_px;
    const dt = Math.min(30, (Date.now() - this.received) / 1000); // Sekunden seit Abruf, für flüssige Bewegung
    let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Karte mit ${d.planes.length} Flugzeugen im Umkreis von ${de(d.radius_km, 0)} Kilometern" style="position:absolute;left:0;top:0">`;
    s += `<circle cx="${CX}" cy="${CY}" r="${R}" fill="rgba(255,255,255,.03)" stroke="rgba(255,255,255,.3)" stroke-dasharray="3 6"/>`;
    s += `<text x="${CX + 6}" y="${CY - R - 6 > 12 ? CY - R - 6 : 15}" fill="rgba(235,235,245,.7)" font-size="12" ${FONT}>${de(d.radius_km, 0)} km</text>`;
    if (d.radius_km > 12) {
      const r10 = 10 * d.km_px;
      s += `<circle cx="${CX}" cy="${CY}" r="${r10}" fill="none" stroke="rgba(255,255,255,.14)" stroke-dasharray="3 6"/>`;
      s += `<text x="${CX + 6}" y="${Math.round(CY - r10 - 6)}" fill="rgba(235,235,245,.6)" font-size="12" ${FONT}>10 km</text>`;
    }
    const hits = [];
    d.planes.forEach((p) => {
      const rad = (p.track * Math.PI) / 180;
      const km = (p.gs_kmh / 3600) * dt;
      const x = p.x + Math.sin(rad) * km * d.km_px;
      const y = p.y - Math.cos(rad) * km * d.km_px;
      if (x < -20 || x > W + 20 || y < -20 || y > H + 20) return;
      const c = this.color(p.hex);
      const on = this.sel === p.hex;
      const tail = 2.6 * d.km_px * (p.small ? 0.6 : 1);
      const sc = (p.small ? 0.8 : 1.15) * (on ? 1.25 : 1);
      s += `<line x1="${(x - Math.sin(rad) * tail).toFixed(1)}" y1="${(y + Math.cos(rad) * tail).toFixed(1)}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${c}" stroke-opacity=".45" stroke-width="2" stroke-dasharray="2 4" stroke-linecap="round"/>`;
      if (on) s += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="22" fill="none" stroke="${c}" stroke-width="2"/>`;
      s += `<g transform="translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${p.track}) scale(${sc}) translate(-12 -12)"><path d="${PLANE}" fill="${c}" stroke="#000" stroke-width="1"/></g>`;
      hits.push(`<circle data-hex="${esc(p.hex)}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="24" fill="transparent" style="cursor:pointer"/>`);
    });
    s += `<circle cx="${CX}" cy="${CY}" r="9" fill="#0A84FF" stroke="#FFFFFF" stroke-width="3"/>`;
    s += hits.join("") + "</svg>";
    this.$(".js-svg").innerHTML = s;
  },
  renderRows() {
    const d = this.data;
    if (!d) return;
    if (!d.planes.length) {
      this.$(".js-rows").innerHTML = `<div class="empty" style="padding:20px 0">Gerade fliegt kein Flugzeug im Umkreis von ${de(d.radius_km, 0)} km.</div>`;
      return;
    }
    const rows = d.planes.slice(0, MAX_ROWS).map((p) => {
      const on = this.sel === p.hex;
      const rot = p.vs > 0 ? -45 : p.vs < 0 ? 45 : 0;
      const vsl = p.vs > 0 ? "steigt" : p.vs < 0 ? "sinkt" : "hält die Höhe";
      return (
        `<button class="fl-row wd-row${on ? " on" : ""}" data-hex="${esc(p.hex)}" aria-pressed="${on}">` +
        `<span class="fl-dot" style="background:${this.color(p.hex)}"></span>` +
        `<span class="fl-c"><b>${esc(p.flight)}</b><i>${esc(p.airline)}</i></span>` +
        `<span class="fl-c"><span>${esc(p.type)}</span><i>${esc(p.maker)}</i></span>` +
        `<span class="fl-c"><span>${esc(p.codes)}</span><i>${esc(p.cities)}</i></span>` +
        `<span class="fl-alt">${p.alt_m === null ? "–" : thou(p.alt_m) + " m"}` +
        `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="rgba(235,235,245,.6)" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="${vsl}" style="-webkit-transform:rotate(${rot}deg);transform:rotate(${rot}deg)"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>` +
        `<span class="r">${p.dist_km < 10 ? de(p.dist_km) : de(p.dist_km, 0)} km</span></button>`
      );
    });
    const more = d.planes.length - MAX_ROWS;
    this.$(".js-rows").innerHTML = rows.join("") + (more > 0 ? `<div class="fl-more">und ${more} weitere</div>` : "");
  },
  load() {
    this.app
      .get("/api/flights")
      .then((d) => this.setData(d))
      .catch(() => {
        if (!this.data) this.$(".js-msg").textContent = "Flugdaten gerade nicht verfügbar";
      });
  },
  show() {
    this.visible = true;
    this.load();
    clearInterval(this.poll);
    clearInterval(this.anim);
    this.poll = setInterval(() => this.load(), POLL_MS);
    this.anim = setInterval(() => this.renderMap(), 1000);
  },
  hide() {
    this.visible = false;
    clearInterval(this.poll);
    clearInterval(this.anim);
  },
  update() {},
};
