// Wetter-Dashboard – App-Rahmen: Skalierung, Wischen, Seitenpunkte, Datenabruf,
// Nachtmodus, automatische Rückkehr zur Startseite.
import flights from "./pages/flights.js";
import start from "./pages/start.js";
import radarPage from "./pages/radar.js";
import days30 from "./pages/days30.js";
import { compareTemp, comparePrecip, compareSun } from "./pages/compare.js";
import * as I from "./icons.js";
import { esc } from "./format.js";

// Neue Seiten hier registrieren (Schlüssel = Seiten-ID aus den Einstellungen).
const REGISTRY = {
  flights,
  start,
  radar: radarPage,
  days30,
  compare_temp: compareTemp,
  compare_precip: comparePrecip,
  compare_sun: compareSun,
};

const PAGE_W = 768;
const STATE_MS = 60 * 1000;
const ANALYSIS_MS = 30 * 60 * 1000;
const RADAR_MS = 5 * 60 * 1000;

const stage = document.getElementById("stage");
const strip = document.getElementById("strip");
const dotsEl = document.getElementById("dots");
const modal = document.getElementById("modal");
const dimEl = document.getElementById("dim");

const ctx = { state: null, analysis: null, radar: null };
let pages = [];
// Startseite muss nicht die erste sein (Flüge liegen links davon). #2 = dritte Seite (zum Testen).
let current = /^#\d+$/.test(location.hash) ? +location.hash.slice(1) : -1;
let lastTouch = Date.now();
let lastOk = 0;
let scale = 1;
let dragged = false;
let version = null;
let wakeUntil = 0;
let manualDim = null; // null = automatisch, true/false = manuell bis zum nächsten Wechsel
let lastNightActive = null;

function get(url) {
  // Zeitstempel statt cache-Option: Safari 12 kennt "no-store" nicht zuverlässig.
  return fetch(url + (url.indexOf("?") < 0 ? "?" : "&") + "_=" + Date.now()).then((r) => {
    if (!r.ok) throw new Error(url + " " + r.status);
    return r.json();
  });
}

// ---------------------------------------------------------------- Layout
function layout() {
  const vw = window.innerWidth, vh = window.innerHeight;
  // Hochformat: Breite füllen; Querformat: Höhe 1024 füllen und zentrieren.
  scale = vw / vh <= PAGE_W / 1024 ? vw / PAGE_W : vh / 1024;
  const h = vh / scale;
  stage.style.height = h + "px";
  const left = (vw - PAGE_W * scale) / 2;
  const tf = "translate(" + left + "px,0) scale(" + scale + ")";
  stage.style.webkitTransform = tf;
  stage.style.transform = tf;
}

// ---------------------------------------------------------------- Seiten
function buildPages(ids) {
  const list = ids.filter((id) => REGISTRY[id]);
  if (list.indexOf("start") < 0) list.unshift("start");
  if (pages.length && pages.map((p) => p.id).join() === list.join()) return;
  const curId = pages[current] ? pages[current].id : null;
  pages.forEach((p) => p.hide && p.hide());
  strip.innerHTML = "";
  pages = list.map((id) => {
    const p = Object.create(REGISTRY[id]);
    const el = document.createElement("section");
    el.className = "page";
    el.setAttribute("aria-label", p.name);
    strip.appendChild(el);
    p.init(el, app);
    if (ctx.state || ctx.analysis) p.update(ctx);
    return p;
  });
  strip.style.width = PAGE_W * pages.length + "px";
  dotsEl.innerHTML = pages
    .map((p, i) => `<button data-i="${i}" aria-label="${esc(p.name)}"><span></span></button>`)
    .join("");
  const keep = curId ? list.indexOf(curId) : -1;
  current = keep >= 0 ? keep : current < 0 || curId ? homeIndex() : Math.min(current, pages.length - 1);
  go(current, false);
  tick();
}

function homeIndex() {
  for (let i = 0; i < pages.length; i++) if (pages[i].id === "start") return i;
  return 0;
}

function setX(x, animated) {
  strip.className = animated ? "anim" : "";
  const tf = "translate3d(" + x + "px,0,0)";
  strip.style.webkitTransform = tf;
  strip.style.transform = tf;
}

function go(i, animated) {
  i = Math.max(0, Math.min(pages.length - 1, i));
  const changed = i !== current;
  if (changed && pages[current] && pages[current].hide) pages[current].hide();
  current = i;
  setX(-i * PAGE_W, animated !== false);
  const btns = dotsEl.children;
  for (let k = 0; k < btns.length; k++) btns[k].className = k === i ? "on" : "";
  if (pages[i] && pages[i].show) setTimeout(() => current === i && pages[i].show(), animated === false ? 0 : 280);
}

// ---------------------------------------------------------------- Wischen (1:1 mit Schwung)
let sx = null, sy = null, dx = 0, hist = [], locked = null;

function onStart(x, y, target) {
  if (target && target.tagName === "INPUT") return;
  sx = x; sy = y; dx = 0; locked = null; dragged = false;
  hist = [{ x, t: Date.now() }];
}

function onMove(x, y, e) {
  if (sx === null) return;
  const ddx = (x - sx) / scale, ddy = (y - sy) / scale;
  if (locked === null) {
    if (Math.abs(ddx) < 10 && Math.abs(ddy) < 10) return;
    locked = Math.abs(ddx) > Math.abs(ddy) ? "x" : "y";
  }
  if (locked !== "x") return;
  if (e && e.cancelable) e.preventDefault();
  dragged = true;
  hist.push({ x, t: Date.now() });
  if (hist.length > 5) hist.shift();
  dx = ddx;
  if ((current === 0 && dx > 0) || (current === pages.length - 1 && dx < 0)) {
    const a = Math.abs(dx); // Gummiband am Rand
    dx = ((dx < 0 ? -1 : 1) * (a * PAGE_W * 0.55)) / (PAGE_W + 0.55 * a);
  }
  setX(-current * PAGE_W + dx, false);
}

function onEnd() {
  if (sx === null) return;
  sx = null;
  if (!dragged) return;
  touch();
  const f = hist[0], l = hist[hist.length - 1];
  const v = l.t > f.t ? (l.x - f.x) / scale / (l.t - f.t) : 0; // px/ms
  const d = 0.998;
  const proj = dx + (v * d) / (1 - d);
  go(proj < -PAGE_W / 2 ? current + 1 : proj > PAGE_W / 2 ? current - 1 : current, true);
  setTimeout(() => { dragged = false; }, 50);
}

function bindSwipe() {
  const opts = { passive: false };
  document.addEventListener("touchstart", (e) => onStart(e.touches[0].clientX, e.touches[0].clientY, e.target), opts);
  document.addEventListener("touchmove", (e) => {
    let t = e.target;
    while (t && t !== document && !(t.className === "box")) t = t.parentNode;
    if (t && t !== document) return; // Text im Warnungsfenster darf scrollen
    if (e.cancelable) e.preventDefault(); // kein Gummiband-Scrollen der ganzen Seite
    if (sx !== null) onMove(e.touches[0].clientX, e.touches[0].clientY, e);
  }, opts);
  document.addEventListener("touchend", onEnd, opts);
  document.addEventListener("touchcancel", onEnd, opts);
  let mouse = false;
  document.addEventListener("mousedown", (e) => { mouse = true; onStart(e.clientX, e.clientY, e.target); });
  document.addEventListener("mousemove", (e) => { if (mouse) onMove(e.clientX, e.clientY, null); });
  document.addEventListener("mouseup", () => { mouse = false; onEnd(); });
  document.addEventListener("click", (e) => {
    if (dragged) { e.stopPropagation(); e.preventDefault(); }
  }, true);
  dotsEl.addEventListener("click", (e) => {
    let t = e.target;
    while (t && t !== dotsEl && !t.getAttribute("data-i")) t = t.parentNode;
    if (t && t !== dotsEl) { touch(); go(+t.getAttribute("data-i"), true); }
  });
}

// ---------------------------------------------------------------- Warnungs-Fenster
function openWarning(w) {
  touch();
  modal.innerHTML =
    '<button class="scrim" aria-label="Schließen"></button>' +
    `<div class="box" role="dialog" aria-modal="true" aria-label="${esc(w.title)}">` +
    `<div class="ttl">${w.icon === "drop" ? I.drop(w.color, 34) : I.triangle(w.color, 34)}<span>${esc(w.title)}</span></div>` +
    `<div class="sub">${esc(w.sub)}</div><div class="det">${esc(w.detail)}</div>` +
    '<button class="close">Schließen</button></div>';
  modal.className = "open";
  const close = () => { modal.className = ""; touch(); };
  modal.querySelector(".scrim").addEventListener("click", close);
  modal.querySelector(".close").addEventListener("click", close);
}

// ---------------------------------------------------------------- Nachtmodus
function applyDim() {
  const n = ctx.state && ctx.state.night;
  const auto = !!(n && n.active);
  if (lastNightActive !== null && auto !== lastNightActive) manualDim = null; // Wechsel hebt Handsteuerung auf
  lastNightActive = auto;
  let on = manualDim === null ? auto : manualDim;
  if (Date.now() < wakeUntil) on = false;
  dimEl.style.opacity = on ? String(n ? n.dim : 0.75) : "0";
  dimEl.className = on ? "on" : "";
}

function toggleDim() {
  touch();
  const n = ctx.state && ctx.state.night;
  const auto = !!(n && n.active);
  const on = manualDim === null ? auto : manualDim;
  manualDim = !on;
  wakeUntil = 0;
  applyDim();
}

dimEl.addEventListener("click", () => {
  // Antippen im Nachtmodus weckt für eine Minute.
  wakeUntil = Date.now() + 60 * 1000;
  touch();
  applyDim();
});

// ---------------------------------------------------------------- Daten
function fresh() {
  const st = ctx.state;
  if (!st || Date.now() - lastOk > 5 * 60 * 1000) return false;
  return st.status.forecast_ok && st.sensors.every((s) => !s.stale);
}

function tick() {
  const now = new Date();
  const f = fresh();
  const demo = !!(ctx.state && ctx.state.demo);
  pages.forEach((p) => p.tick && p.tick(now, f, demo));
  const ret = ctx.state ? ctx.state.display.auto_return_minutes : 2;
  if (ret > 0 && current !== homeIndex() && Date.now() - lastTouch > ret * 60 * 1000 && modal.className !== "open") go(homeIndex(), true);
  if (modal.className === "open" && Date.now() - lastTouch > 3 * 60 * 1000) modal.className = "";
  applyDim();
  // Einmal täglich um 4 Uhr neu laden (hält den alten Safari frisch).
  if (now.getHours() === 4 && now.getMinutes() === 0 && Date.now() - bootTime > 2 * 60 * 1000) location.reload();
}

function update() {
  pages.forEach((p) => p.update(ctx));
}

function loadState() {
  return get("/api/state")
    .then((st) => {
      if (version && st.version !== version) { location.reload(); return; }
      version = st.version;
      ctx.state = st;
      lastOk = Date.now();
      buildPages(st.pages);
      update();
      tick();
    })
    .catch(() => tick());
}

function loadAnalysis() {
  return get("/api/analysis")
    .then((a) => { ctx.analysis = a; update(); })
    .catch(() => setTimeout(loadAnalysis, 60 * 1000));
}

let radarLoaded = 0;
function loadRadar(force) {
  if (!force && Date.now() - radarLoaded < RADAR_MS) return;
  radarLoaded = Date.now();
  get("/api/radar")
    .then((r) => { ctx.radar = r; update(); })
    .catch(() => {
      radarLoaded = 0;
      pages.forEach((p) => { if (p.id === "radar") p.setRadar(null); });
    });
}

function touch() {
  lastTouch = Date.now();
}

const app = {
  get,
  justDragged: () => dragged,
  touch,
  openWarning,
  toggleDim,
  loadRadar,
};

const bootTime = Date.now();
window.addEventListener("resize", layout);
window.addEventListener("orientationchange", () => setTimeout(layout, 300));
layout();
bindSwipe();
buildPages(["flights", "start", "radar", "days30", "compare_temp", "compare_precip", "compare_sun"]);
loadState();
loadAnalysis();
setInterval(loadState, STATE_MS);
setInterval(loadAnalysis, ANALYSIS_MS);
setInterval(() => {
  const p = pages[current];
  if (p && p.id === "radar") loadRadar();
}, 60 * 1000);
setInterval(tick, 15 * 1000);
document.addEventListener("touchstart", touch, { passive: true });
