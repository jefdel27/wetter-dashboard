export const WD = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
export const MON = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];

// Deutsche Zahl mit Komma und echtem Minuszeichen.
export function de(v, d) {
  if (v === null || v === undefined || isNaN(v)) return "–";
  let s = Number(v).toFixed(d === undefined ? 1 : d);
  if (/^-0(\.0+)?$/.test(s)) s = s.slice(1); // kein "−0"
  return s.replace(".", ",").replace("-", "−");
}

export function pad(n) {
  return (n < 10 ? "0" : "") + n;
}

export function hm(d) {
  return pad(d.getHours()) + ":" + pad(d.getMinutes());
}

export function parseDay(iso) {
  const p = iso.split("-");
  return new Date(+p[0], +p[1] - 1, +p[2]);
}

export function dayLong(iso) {
  const d = parseDay(iso);
  return d.getDate() + ". " + MON[d.getMonth()];
}

export function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function clamp(v, a, b) {
  return Math.max(a, Math.min(b, v));
}

export function reducedMotion() {
  return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}
