// SVG-Diagramme als Zeichenketten; Antippen zeigt Werte (Auswahl wird von außen verwaltet).
import { de, dayLong, parseDay, clamp, reducedMotion } from "./format.js";

const FONT = 'font-family="-apple-system, Helvetica Neue, sans-serif"';
const GRID = "rgba(84,84,88,.5)";
const LABEL2 = "rgba(235,235,245,.6)";

function finite(v) {
  return v !== null && v !== undefined && !isNaN(v);
}

export function niceTicks(lo, hi) {
  const range = Math.max(1, hi - lo);
  const step = range <= 6 ? 2 : range <= 16 ? 5 : 10;
  const a = Math.floor(lo / step) * step;
  const b = Math.ceil(hi / step) * step;
  const out = [];
  for (let v = a; v <= b + 1e-9; v += step) out.push(v);
  if (out.length < 2) out.push(a + step);
  return out;
}

function dayTicks(days, xf, y) {
  return days
    .map((iso, i) => {
      const d = parseDay(iso);
      const strong = i === 0 || d.getDate() === 1;
      return `<text x="${Math.round(Math.max(7, xf(i)))}" y="${y}" text-anchor="middle" fill="${strong ? "#FFFFFF" : LABEL2}" font-weight="${strong ? 700 : 400}" font-size="11" ${FONT}>${d.getDate()}</text>`;
    })
    .join("");
}

function pathD(values, xf, yf) {
  let d = "";
  let pen = false;
  values.forEach((v, i) => {
    if (!finite(v)) {
      pen = false;
      return;
    }
    d += (pen ? "L" : "M") + Math.round(xf(i) * 10) / 10 + "," + Math.round(yf(v) * 10) / 10;
    pen = true;
  });
  return d;
}

function bubble(x, y, value, date, maxX) {
  const bx = clamp(x - 62, 0, maxX - 124);
  const by = y - 66 >= 0 ? y - 66 : y + 14;
  return (
    `<rect x="${bx}" y="${by}" width="124" height="52" rx="12" fill="#2C2C2E"/>` +
    `<text x="${bx + 62}" y="${by + 24}" text-anchor="middle" fill="#FFFFFF" font-size="19" font-weight="600" ${FONT}>${value}</text>` +
    `<text x="${bx + 62}" y="${by + 42}" text-anchor="middle" fill="${LABEL2}" font-size="13" ${FONT}>${date}</text>`
  );
}

/** Einfache Linie (30 Tage Temperatur). */
export function tempLine(o) {
  const W = 688, H = 230, X0 = 0, X1 = 652, Y0 = 200, Y1 = 34;
  const vals = o.values.filter(finite);
  if (!vals.length) return { svg: '<div class="nodata">keine Daten</div>', slot: null };
  const ticks = niceTicks(Math.min.apply(null, vals) - 0.5, Math.max.apply(null, vals) + 0.5);
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const n = o.values.length;
  const xf = (i) => X0 + (i * (X1 - X0)) / (n - 1);
  const yf = (v) => Y0 - ((v - lo) / (hi - lo)) * (Y0 - Y1);
  let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${o.aria}">`;
  ticks.forEach((t) => {
    const y = Math.round(yf(t));
    s += `<line x1="0" x2="${X1}" y1="${y}" y2="${y}" stroke="${GRID}"/><text x="${W}" y="${y + 4}" text-anchor="end" fill="${LABEL2}" font-size="13" ${FONT}>${t}°</text>`;
  });
  s += `<path class="draw" d="${pathD(o.values, xf, yf)}" fill="none" stroke="${o.color}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>`;
  let iMax = -1;
  o.values.forEach((v, i) => {
    if (finite(v) && (iMax < 0 || v > o.values[iMax])) iMax = i;
  });
  const sel = o.sel;
  if (sel !== null && sel !== undefined && finite(o.values[sel])) {
    const x = Math.round(xf(sel)), y = Math.round(yf(o.values[sel]));
    s += `<line x1="${x}" x2="${x}" y1="0" y2="210" stroke="rgba(255,255,255,.35)"/><circle cx="${x}" cy="${y}" r="6" fill="#FFFFFF" stroke="#000" stroke-width="2"/>`;
    s += bubble(x, y, de(o.values[sel]) + " °C", dayLong(o.days[sel]), X1);
  } else if (iMax >= 0) {
    const x = Math.round(clamp(xf(iMax), 24, 628)), y = Math.round(yf(o.values[iMax]));
    s += `<circle cx="${Math.round(xf(iMax))}" cy="${y}" r="6" fill="#FFFFFF" stroke="#000" stroke-width="2"/><text x="${x}" y="${y - 16}" text-anchor="middle" fill="#FFFFFF" font-size="17" font-weight="600" ${FONT}>${de(o.values[iMax])}°</text>`;
  }
  s += dayTicks(o.days, xf, 226) + "</svg>";
  return { svg: s, index: (px) => clamp(Math.round(((px - X0) / (X1 - X0)) * (n - 1)), 0, n - 1) };
}

/** Tagesbalken (Niederschlag / Sonne), nur das Maximum hervorgehoben. */
export function dayBars(o) {
  const W = 688, H = 200, X0 = 0, X1 = 652, BASE = 176;
  const n = o.values.length;
  const vals = o.values.filter(finite);
  const maxV = Math.max(o.minMax || 1, vals.length ? Math.max.apply(null, vals) : 0);
  const slot = (X1 - X0) / n;
  let iMax = -1;
  o.values.forEach((v, i) => {
    if (finite(v) && v > 0 && (iMax < 0 || v > o.values[iMax])) iMax = i;
  });
  let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${o.aria}"><line x1="0" x2="${X1}" y1="${BASE}" y2="${BASE}" stroke="rgba(84,84,88,.65)"/>`;
  o.values.forEach((v, i) => {
    if (!finite(v)) return;
    const h = Math.max(3, (v / maxV) * 140);
    const x = Math.round(X0 + i * slot + 3);
    s += `<rect data-y="${Math.round(BASE - h)}" data-h="${Math.round(h)}" x="${x}" y="${Math.round(BASE - h)}" width="${Math.round(slot - 6)}" height="${Math.round(h)}" rx="4" fill="${i === iMax ? o.color : o.dim}"/>`;
  });
  const sel = o.sel;
  if (sel !== null && sel !== undefined) {
    const x = Math.round(X0 + (sel + 0.5) * slot);
    const v = o.values[sel];
    const top = finite(v) ? Math.max(58, BASE - Math.max(3, (v / maxV) * 140)) : 120;
    s += `<line x1="${x}" x2="${x}" y1="0" y2="180" stroke="rgba(255,255,255,.35)"/>`;
    s += bubble(x, top, finite(v) ? de(v) + " " + o.unit : "keine Daten", dayLong(o.days[sel]), X1);
  } else if (iMax >= 0) {
    const x = Math.round(clamp(X0 + (iMax + 0.5) * slot, 30, 622));
    const y = Math.round(BASE - Math.max(3, (o.values[iMax] / maxV) * 140) - 10);
    s += `<text x="${x}" y="${y}" text-anchor="middle" fill="#FFFFFF" font-size="17" font-weight="600" ${FONT}>${de(o.values[iMax])}</text>`;
  }
  s += dayTicks(o.days, (i) => X0 + (i + 0.5) * slot, 196) + "</svg>";
  return { svg: s, index: (px) => clamp(Math.floor((px - X0) / slot), 0, n - 1) };
}

/** Vergleich: aktuelle 30 Tage fett, Vergleichsjahre dünn mit Beschriftung am Linienende. */
export function compareLines(o) {
  const W = 688, H = 330, CX0 = 40, CX1 = 590, Y0 = 298, Y1 = 12;
  const n = o.days.length;
  const all = [o.main].concat(o.lines);
  let vals = [];
  all.forEach((l) => {
    vals = vals.concat(l.values.filter(finite));
  });
  if (!vals.length) return { svg: '<div class="nodata">keine Daten</div>' };
  const ticks = niceTicks(Math.min.apply(null, vals) - 0.5, Math.max.apply(null, vals) + 0.5);
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const xf = (i) => CX0 + (i * (CX1 - CX0)) / (n - 1);
  const yf = (v) => Y0 - ((v - lo) / (hi - lo)) * (Y0 - Y1);

  // Beschriftungen am Ende: letzter vorhandener Wert, Überlappung vermeiden.
  const labels = all.map((l) => {
    let last = null;
    for (let i = n - 1; i >= 0; i--) if (finite(l.values[i])) { last = l.values[i]; break; }
    return { l, ey: last === null ? Y0 : yf(last) };
  });
  labels.sort((a, b) => a.ey - b.ey);
  let prev = -99;
  labels.forEach((x) => { x.ly = Math.max(x.ey, prev + 20); prev = x.ly; });
  const over = prev - (Y0 + 4);
  if (over > 0) labels.forEach((x) => { x.ly -= over; });

  let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${o.aria}">`;
  ticks.forEach((t) => {
    const y = Math.round(yf(t));
    s += `<line x1="${CX0}" x2="${CX1}" y1="${y}" y2="${y}" stroke="${GRID}"/><text x="0" y="${y + 4}" fill="${LABEL2}" font-size="13" ${FONT}>${t}°</text>`;
  });
  o.lines.forEach((l) => {
    if (!l.has_data) return;
    s += `<path class="${l.dash ? "fade" : "draw"}" d="${pathD(l.values, xf, yf)}" fill="none" stroke="${l.color}" stroke-dasharray="${l.dash || "none"}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
  });
  s += `<path class="draw" d="${pathD(o.main.values, xf, yf)}" fill="none" stroke="${o.main.color}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>`;
  labels.forEach((x) => {
    const main = x.l === o.main;
    const txt = x.l.has_data === false ? x.l.label + " · keine Daten" : x.l.label;
    s += `<rect x="600" y="${Math.round(x.ly - 2)}" width="14" height="4" rx="2" fill="${x.l.has_data === false ? "#3A3A3C" : x.l.color}"/>`;
    s += `<text x="620" y="${Math.round(x.ly + 5)}" fill="${main ? "#FFFFFF" : x.l.has_data === false ? "rgba(235,235,245,.35)" : "rgba(235,235,245,.85)"}" font-size="${main ? 15 : x.l.has_data === false ? 11 : 14}" font-weight="${main ? 700 : 400}" ${FONT}>${txt}</text>`;
  });

  const sel = o.sel;
  if (sel !== null && sel !== undefined) {
    const x = Math.round(xf(sel));
    const rows = all
      .filter((l) => l.has_data !== false)
      .map((l) => ({ l, v: l.values[sel] }))
      .sort((a, b) => (finite(b.v) ? b.v : -999) - (finite(a.v) ? a.v : -999));
    s += `<line x1="${x}" x2="${x}" y1="0" y2="306" stroke="rgba(255,255,255,.35)"/>`;
    rows.forEach((r) => {
      if (finite(r.v)) s += `<circle cx="${x}" cy="${Math.round(yf(r.v))}" r="5" fill="${r.l.color}" stroke="#000" stroke-width="1.5"/>`;
    });
    const bx = x > 315 ? x - 190 : x + 14;
    const bh = 44 + rows.length * 27;
    s += `<rect x="${bx}" y="4" width="176" height="${bh}" rx="14" fill="#2C2C2E"/><text x="${bx + 14}" y="30" fill="${LABEL2}" font-size="15" ${FONT}>${dayLong(o.days[sel])}</text>`;
    rows.forEach((r, j) => {
      const ty = 58 + j * 27;
      const w = r.l === o.main ? 700 : 400;
      s += `<rect x="${bx + 14}" y="${ty - 7}" width="14" height="5" rx="2.5" fill="${r.l.color}"/>`;
      s += `<text x="${bx + 36}" y="${ty}" fill="#FFFFFF" font-size="17" font-weight="${w}" ${FONT}>${r.l.label}</text>`;
      s += `<text x="${bx + 162}" y="${ty}" text-anchor="end" fill="#FFFFFF" font-size="17" font-weight="${w}" ${FONT}>${finite(r.v) ? de(r.v) + "°" : "–"}</text>`;
    });
  }
  s += dayTicks(o.days, xf, 326) + "</svg>";
  const slotW = (CX1 - CX0) / (n - 1);
  return { svg: s, index: (px) => clamp(Math.round((px - CX0) / slotW), 0, n - 1) };
}

/** Einblend-Animation: Linien zeichnen sich, Balken wachsen. */
export function animate(root) {
  if (reducedMotion()) return;
  const paths = root.querySelectorAll("path.draw");
  for (let i = 0; i < paths.length; i++) {
    const p = paths[i];
    let len = 0;
    try { len = p.getTotalLength(); } catch (e) { len = 0; }
    if (!len) continue;
    p.style.webkitTransition = p.style.transition = "none";
    p.style.strokeDasharray = len + " " + len;
    p.style.strokeDashoffset = String(len);
  }
  const fades = root.querySelectorAll("path.fade");
  for (let i = 0; i < fades.length; i++) {
    fades[i].style.webkitTransition = fades[i].style.transition = "none";
    fades[i].style.opacity = "0";
  }
  root.getBoundingClientRect(); // Reflow erzwingen
  for (let i = 0; i < paths.length; i++) {
    paths[i].style.webkitTransition = paths[i].style.transition = "";
    paths[i].style.strokeDashoffset = "0";
  }
  for (let i = 0; i < fades.length; i++) {
    fades[i].style.webkitTransition = fades[i].style.transition = "opacity 1.8s ease-in-out .6s";
    fades[i].style.opacity = "1";
  }
  const bars = root.querySelectorAll("rect[data-h]");
  if (!bars.length) return;
  const t0 = Date.now();
  const D = 1800; // Gesamtdauer; jeder Balken wächst 900 ms, leicht versetzt von links nach rechts
  const GROW = 900;
  const ease = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
  function frame() {
    const t = Date.now() - t0;
    for (let i = 0; i < bars.length; i++) {
      const b = bars[i];
      const h = +b.getAttribute("data-h");
      const y = +b.getAttribute("data-y");
      const start = (i / Math.max(1, bars.length - 1)) * (D - GROW);
      const e = ease(Math.min(1, Math.max(0, (t - start) / GROW)));
      b.setAttribute("height", String(h * e));
      b.setAttribute("y", String(y + h * (1 - e)));
    }
    if (t < D) requestAnimationFrame(frame);
  }
  frame();
}
