import * as I from "../icons.js";
import { de, esc, hm, reducedMotion } from "../format.js";

const STEP_MS = 650;
const HOLD_MS = 1600;

function rel(min) {
  if (min <= 0) return "";
  if (min < 60) return "+" + min + " Min";
  const h = Math.floor(min / 60), m = min % 60;
  return "+" + h + ":" + (m < 10 ? "0" : "") + m + " h";
}

export default {
  id: "radar",
  name: "Regenradar",
  init(el, app) {
    this.el = el;
    this.app = app;
    this.frame = 0;
    this.playing = true;
    this.images = [];
    el.innerHTML =
      '<header class="hdr"><span class="js-time"></span></header><h1 style="margin-bottom:20px">Regenradar</h1>' +
      '<div class="radar-box"><img class="js-map" alt="" style="display:none"><canvas class="js-canvas" width="1376" height="940"></canvas>' +
      '<div class="radar-me"></div><div class="radar-chip"><span class="tm js-ft">–</span><span class="rel js-rel"></span></div>' +
      '<div class="radar-legend" role="img" aria-label="Legende: leichter bis starker Regen"></div><div class="radar-attr js-attr"></div>' +
      '<div class="radar-msg js-msg">Radar wird geladen …</div></div>' +
      `<div class="radar-ctl"><button class="icon-btn js-play" aria-label="Anhalten">${I.pause}</button>` +
      '<input class="js-range" type="range" min="0" max="0" step="1" value="0" aria-label="Zeitpunkt"></div>' +
      '<div class="days js-days"></div>';
    this.$ = (c) => el.querySelector(c);
    this.ctx = this.$(".js-canvas").getContext("2d");
    this.$(".js-play").addEventListener("click", () => {
      app.touch();
      this.setPlaying(!this.playing);
    });
    const range = this.$(".js-range");
    const onSlide = () => {
      app.touch();
      this.setPlaying(false);
      this.go(+range.value);
    };
    range.addEventListener("input", onSlide);
    range.addEventListener("change", onSlide);
  },
  tick(now) {
    this.$(".js-time").textContent = hm(now);
  },
  setPlaying(p) {
    this.playing = p;
    const b = this.$(".js-play");
    b.innerHTML = p ? I.pause : I.play;
    b.setAttribute("aria-label", p ? "Anhalten" : "Abspielen");
    this.schedule();
  },
  schedule() {
    clearTimeout(this.timer);
    if (!this.playing || !this.visible || !this.meta || reducedMotion()) return;
    const last = this.meta.frames.length - 1;
    this.timer = setTimeout(() => {
      this.go(this.frame >= last ? 0 : this.frame + 1);
      this.schedule();
    }, this.frame >= last ? HOLD_MS : STEP_MS);
  },
  nowIndex() {
    const fr = this.meta.frames;
    let best = 0;
    fr.forEach((f, i) => { if (Math.abs(f.offset_min) < Math.abs(fr[best].offset_min)) best = i; });
    return best;
  },
  go(i) {
    if (!this.meta) return;
    this.frame = i;
    const f = this.meta.frames[i];
    this.$(".js-range").value = String(i);
    this.$(".js-ft").textContent = f.time;
    this.$(".js-rel").textContent = rel(f.offset_min);
    this.draw();
  },
  draw() {
    const ctx = this.ctx;
    const m = this.meta;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, 1376, 940);
    const img = this.images[this.frame];
    if (!img || !img.complete || !img.naturalWidth) return;
    const w = img.naturalWidth, h = img.naturalHeight, c = m.corners, S = 2;
    // Affine Abbildung des Radarrasters auf die Karte (drei Ecken genügen).
    ctx.setTransform(
      (S * (c.tr[0] - c.tl[0])) / w, (S * (c.tr[1] - c.tl[1])) / w,
      (S * (c.bl[0] - c.tl[0])) / h, (S * (c.bl[1] - c.tl[1])) / h,
      S * c.tl[0], S * c.tl[1]
    );
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(img, 0, 0);
  },
  setRadar(meta) {
    if (!meta) {
      if (!this.meta) this.$(".js-msg").textContent = "Radar gerade nicht verfügbar";
      return;
    }
    if (this.meta && this.meta.generated === meta.generated) return;
    this.meta = meta;
    this.$(".js-msg").textContent = "";
    this.$(".js-attr").textContent = meta.attribution;
    const map = this.$(".js-map");
    if (map.getAttribute("src") !== meta.basemap) {
      map.onload = () => { map.style.display = "block"; };
      map.src = meta.basemap;
    }
    this.images = meta.frames.map((f, i) => {
      const im = new Image();
      im.onload = () => { if (i === this.frame) this.draw(); };
      im.src = f.url;
      return im;
    });
    this.$(".js-range").max = String(meta.frames.length - 1);
    this.go(this.nowIndex());
    this.schedule();
  },
  update(ctx) {
    this.setRadar(ctx.radar);
    const st = ctx.state;
    if (!st) return;
    const days = st.days;
    if (!days.length) {
      this.$(".js-days").innerHTML = "";
      return;
    }
    const lo = Math.min.apply(null, days.map((d) => d.min)) - 1;
    const hi = Math.max.apply(null, days.map((d) => d.max)) + 1;
    this.$(".js-days").innerHTML = days
      .map((d) => {
        const l = Math.round(((d.min - lo) / (hi - lo)) * 100), w = Math.max(4, Math.round(((d.max - d.min) / (hi - lo)) * 100));
        return (
          `<div class="day"><span class="n">${esc(d.name)}</span><div class="ic">${I.weather(d.icon, 38)}</div>` +
          `<span class="p">${d.pop ? d.pop + " %" : ""}</span><span class="lo">${de(d.min, 0)}°</span>` +
          `<div class="bar"><div style="left:${l}%;width:${w}%"></div></div><span class="hi">${de(d.max, 0)}°</span></div>`
        );
      })
      .join("");
  },
  show() {
    this.visible = true;
    this.app.loadRadar();
    if (this.meta) this.go(this.nowIndex());
    this.schedule();
  },
  hide() {
    this.visible = false;
    clearTimeout(this.timer);
  },
};
