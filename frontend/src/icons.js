// Einfache SVG-Piktogramme (aus dem Design-Entwurf).

const CLOUD_LOW = '<path d="M7 14.5h9.5a3.5 3.5 0 0 0 0-7 5 5 0 0 0-9.6 1.2A3 3 0 0 0 7 14.5z" fill="#FFFFFF"/>';
const CLOUD = '<path d="M7 18h9.5a3.5 3.5 0 0 0 0-7 5 5 0 0 0-9.6 1.2A3 3 0 0 0 7 18z" fill="#FFFFFF"/>';
const CLOUD_FRONT = '<path d="M7 19.5h9.5a3.5 3.5 0 0 0 0-7 5 5 0 0 0-9.6 1.2A3 3 0 0 0 7 19.5z" fill="#FFFFFF" stroke="#000" stroke-width="1.2"/>';

const WEATHER = {
  "clear-day":
    '<circle cx="12" cy="12" r="4.6" fill="#FFD60A"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8" stroke="#FFD60A" stroke-width="2" stroke-linecap="round"/>',
  "clear-night": '<path d="M19 14.5A7.5 7.5 0 1 1 9.5 5a6 6 0 0 0 9.5 9.5z" fill="#FFFFFF"/>',
  "partly-cloudy-day": '<circle cx="9" cy="8.5" r="4" fill="#FFD60A"/>' + CLOUD_FRONT,
  "partly-cloudy-night": '<path d="M11 9.5A4 4 0 0 1 6.5 4 4.5 4.5 0 1 0 11 9.5z" fill="#FFFFFF"/>' + CLOUD_FRONT,
  cloudy: CLOUD,
  fog: CLOUD_LOW + '<path d="M5 17.5h14M7 20.5h10" stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round" opacity=".7"/>',
  wind: '<path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"/>',
  rain: CLOUD_LOW + '<path d="M9 17l-1 3.5M13 17l-1 3.5M17 17l-1 3.5" stroke="#64D2FF" stroke-width="1.8" stroke-linecap="round"/>',
  sleet: CLOUD_LOW + '<path d="M9 17l-1 3.5M17 17l-1 3.5" stroke="#64D2FF" stroke-width="1.8" stroke-linecap="round"/><circle cx="13" cy="19" r="1.3" fill="#FFFFFF"/>',
  snow: CLOUD_LOW + '<circle cx="9" cy="18" r="1.3" fill="#FFFFFF"/><circle cx="13" cy="19.5" r="1.3" fill="#FFFFFF"/><circle cx="17" cy="18" r="1.3" fill="#FFFFFF"/>',
  hail: CLOUD_LOW + '<circle cx="9" cy="18.5" r="1.5" fill="#64D2FF"/><circle cx="13" cy="20" r="1.5" fill="#64D2FF"/><circle cx="17" cy="18.5" r="1.5" fill="#64D2FF"/>',
  thunderstorm: CLOUD_LOW + '<path d="M13 15l-3 4.5h3l-2 4" fill="none" stroke="#FFD60A" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
};

export function weather(name, size) {
  const body = WEATHER[name] || WEATHER.cloudy;
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">${body}</svg>`;
}

export function drop(color, size) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5s6.5 7.4 6.5 11.8a6.5 6.5 0 0 1-13 0C5.5 9.9 12 2.5 12 2.5z" fill="${color}"/></svg>`;
}

export function triangle(color, size) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.2l10.2 18.3H1.8z" fill="${color}"/><path d="M12 9v5.5M12 17.4v.1" stroke="#000" stroke-width="2.2" stroke-linecap="round"/></svg>`;
}

const TREND_ROT = { up: -45, down: 45, flat: 0 };
const TREND_LABEL = { up: "steigt", down: "fällt", flat: "gleichbleibend" };

export function trend(dir, size, what) {
  if (!dir) return "";
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="${what} ${TREND_LABEL[dir]}" style="-webkit-transform:rotate(${TREND_ROT[dir]}deg);transform:rotate(${TREND_ROT[dir]}deg)"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;
}

export const sunrise =
  '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-width="2" role="img" aria-label="Sonnenaufgang"><path d="M7 17a5 5 0 0 1 10 0" stroke="#FFD60A"/><path d="M3 20h18" stroke="#FFFFFF"/><path d="M12 3v6M9 6l3-3 3 3" stroke="#FFFFFF"/></svg>';
export const sunset =
  '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-width="2" role="img" aria-label="Sonnenuntergang"><path d="M7 17a5 5 0 0 1 10 0" stroke="#FF9F0A"/><path d="M3 20h18" stroke="#FFFFFF"/><path d="M12 3v6M9 6l3 3 3-3" stroke="#FFFFFF"/></svg>';
export const moon =
  '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>';
export const staleClock =
  '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#FF9F0A" stroke-width="2" stroke-linecap="round" role="img" aria-label="Daten veraltet"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
export const chevron =
  '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="rgba(235,235,245,.45)" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>';
export const thermo =
  '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#FF453A" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M10 13.5V4a2 2 0 0 1 4 0v9.5a4 4 0 1 1-4 0z"/></svg>';
export const sunIcon =
  '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#FFD60A" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4" fill="#FFD60A"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></svg>';
export const play = '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg>';
export const pause =
  '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/></svg>';
