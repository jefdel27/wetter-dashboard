// Einstellungsseite (Handy/PC): lädt /api/settings, speichert per PUT.
let S = null; // aktuelle Einstellungen
let META = null; // fact_types, pages
let ENTITIES = []; // aus Home Assistant geladene Sensoren
let STATUS = null;

const app = document.getElementById("app");
const toastEl = document.getElementById("toast");

function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function toast(msg, err) {
  toastEl.textContent = msg;
  toastEl.className = "show" + (err ? " err" : "");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { toastEl.className = ""; }, 3500);
}

async function api(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const js = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(js.error || js.detail || "Fehler " + r.status);
  return js;
}

function row(label, control, hint) {
  return `<div class="row"><label>${label}${hint ? `<span class="hint">${hint}</span>` : ""}</label>${control}</div>`;
}

function num(path, val, step, min, max) {
  return `<input type="number" data-path="${path}" value="${esc(val)}" step="${step || 1}" min="${min}" max="${max}">`;
}

function text(path, val, cls, type) {
  return `<input type="${type || "text"}" class="${cls || "wide"}" data-path="${path}" value="${esc(val)}" autocomplete="off" autocapitalize="off" spellcheck="false">`;
}

function check(path, val) {
  return `<input type="checkbox" data-path="${path}" ${val ? "checked" : ""}>`;
}

function entityInput(i, key, kind, val) {
  const opts = ENTITIES.filter((e) => e.device_class === kind);
  if (!opts.length) return text(`sensors.${i}.${key}`, val);
  const has = opts.some((e) => e.entity_id === val);
  return (
    `<select data-path="sensors.${i}.${key}"><option value="">– keiner –</option>` +
    (val && !has ? `<option value="${esc(val)}" selected>${esc(val)}</option>` : "") +
    opts.map((e) => `<option value="${esc(e.entity_id)}" ${e.entity_id === val ? "selected" : ""}>${esc(e.name)} (${esc(e.state)})</option>`).join("") +
    "</select>"
  );
}

function statusLine(name, st) {
  if (!st || st.ok === null || st.ok === undefined) return `<div>${name}: <span class="muted">noch nicht geprüft</span></div>`;
  return `<div>${name}: ${st.ok ? '<span class="ok">verbunden</span>' : `<span class="bad">${esc(st.error || "Fehler")}</span>`}</div>`;
}

function render() {
  const s = S;
  const ha = s.homeassistant;
  let h = `<h1>Einstellungen</h1><p class="muted">Wetter-Dashboard · Änderungen gelten nach dem Speichern sofort.</p>`;

  if (STATUS) {
    const d = STATUS.dwd || {};
    h += `<h2>Status</h2><div class="group"><div class="row status"><div>` +
      (STATUS.demo ? '<div class="bad">Demo-Modus ist AN (DEMO=1): angezeigt werden erfundene Daten.</div>' : "") +
      statusLine("Home Assistant", STATUS.homeassistant) + statusLine("Bright Sky", STATUS.brightsky) +
      statusLine("Flugdaten (adsb.lol)", STATUS.flights) +
      `<div>DWD-Tageswerte: ${d.running ? '<span class="muted">werden geladen …</span>' : d.ok === false ? `<span class="bad">${esc(d.error)}</span>` : d.updated ? `<span class="ok">aktualisiert ${new Date(+d.updated * 1000).toLocaleString("de-DE")}</span>` : '<span class="muted">noch nicht geladen</span>'}</div>` +
      `</div></div></div>`;
  }

  h += `<h2>Ort</h2><div class="group">` +
    row("Name", text("location.name", s.location.name)) +
    row("Breitengrad", num("location.lat", s.location.lat, "0.0001", -90, 90)) +
    row("Längengrad", num("location.lon", s.location.lon, "0.0001", -180, 180)) +
    row("DWD-Station", text("dwd_station_id", s.dwd_station_id, "", "text"), "Stations-ID, z. B. 00691 = Bremen") +
    `</div>`;

  h += `<h2>Home Assistant</h2><div class="group">` +
    row("Adresse", text("homeassistant.url", ha.url), "z. B. http://192.168.1.20:8123") +
    (ha.token_from_env
      ? row("Token", '<span class="muted">aus Umgebungsvariable HA_TOKEN</span>')
      : row("Token", `<input type="password" class="wide" data-path="homeassistant.token" placeholder="${ha.token_set ? "gespeichert – leer lassen zum Behalten" : "Langzeit-Zugriffstoken"}">`, "Profil › Sicherheit › Langlebige Zugangstoken")) +
    `</div><div class="actions"><button id="ha-test">Verbindung testen & Sensoren laden</button></div>`;

  h += `<h2>Sensoren</h2>`;
  s.sensors.forEach((sn, i) => {
    h += `<div class="sensor">` +
      row("Name", text(`sensors.${i}.name`, sn.name)) +
      row("Ort", `<select data-path="sensors.${i}.role"><option value="outdoor" ${sn.role === "outdoor" ? "selected" : ""}>Außen</option><option value="indoor" ${sn.role === "indoor" ? "selected" : ""}>Innen</option></select>`) +
      row("Temperatur", entityInput(i, "temperature_entity", "temperature", sn.temperature_entity)) +
      row("Luftfeuchte", entityInput(i, "humidity_entity", "humidity", sn.humidity_entity)) +
      `<div class="row"><span class="muted" style="flex:1">ID: ${esc(sn.id)}</span><button class="small danger" data-del="${i}">Entfernen</button></div>` +
      `</div>`;
  });
  h += `<div class="actions"><button id="add-sensor">Sensor hinzufügen</button></div>` +
    `<p class="muted" style="margin:8px 16px">Die ersten beiden Sensoren (Außen zuerst) erscheinen groß auf der Startseite, weitere darunter klein.</p>`;

  const w = s.warnings;
  h += `<h2>Hinweise und Warnungen</h2><div class="group">` +
    row("„Bitte lüften“ ab", num("warnings.humidity_max", w.humidity_max, 1, 30, 100) + " %", "Luftfeuchte innen") +
    row("„Luft sehr trocken“ unter", num("warnings.humidity_min", w.humidity_min, 1, 0, 70) + " %") +
    row("Frost-Hinweis", check("warnings.frost_enabled", w.frost_enabled)) +
    row("Frost ab", num("warnings.frost_temp", w.frost_temp, 0.5, -10, 5) + " °C", "Außentemperatur") +
    row("Amtliche DWD-Warnungen", check("warnings.dwd_alerts", w.dwd_alerts)) +
    row("DWD ab Stufe", `<select data-path="warnings.dwd_min_level" data-type="int">${[1, 2, 3, 4].map((l) => `<option value="${l}" ${+w.dwd_min_level === l ? "selected" : ""}>${l}</option>`).join("")}</select>`, "1 = Wetterwarnung … 4 = extremes Unwetter") +
    row("Sensor gilt als veraltet nach", num("stale_minutes", s.stale_minutes, 5, 5, 1440) + " Min") +
    `</div>`;

  const n = s.night;
  h += `<h2>Nachtmodus</h2><div class="group">` +
    row("Automatisch", `<select data-path="night.mode"><option value="sun" ${n.mode === "sun" ? "selected" : ""}>Sonnenuntergang bis -aufgang</option><option value="fixed" ${n.mode === "fixed" ? "selected" : ""}>Feste Uhrzeiten</option><option value="off" ${n.mode === "off" ? "selected" : ""}>Aus</option></select>`) +
    row("Von", `<input type="time" data-path="night.from" value="${esc(n.from)}">`, "nur bei festen Uhrzeiten") +
    row("Bis", `<input type="time" data-path="night.to" value="${esc(n.to)}">`) +
    row("Abdunkelung", num("night.dim", Math.round(n.dim * 100), 5, 0, 95) + " %", "Antippen weckt das Display für eine Minute") +
    `</div>`;

  const d = s.display;
  h += `<h2>Anzeige</h2><div class="group">` +
    row("Zurück zur Startseite nach", num("display.auto_return_minutes", d.auto_return_minutes, 1, 0, 120) + " Min", "0 = nie") +
    row("Wetterfakt wechseln alle", num("display.fact_rotate_minutes", d.fact_rotate_minutes, 5, 1, 1440) + " Min") +
    `</div>`;

  h += `<h2>Flüge</h2><div class="group">` +
    row("Umkreis", num("flights.radius_km", s.flights.radius_km, 5, 5, 200) + " km", "Standard 25 km; größerer Umkreis zeigt mehr Flugzeuge und eine weiter herausgezoomte Karte") +
    `</div>`;

  h += `<h2>Wetterfakten</h2><div class="group">` +
    Object.keys(META.fact_types).map((k) => row(esc(META.fact_types[k]), check(`facts.${k}`, s.facts[k]))).join("") +
    `</div>`;

  h += `<h2>Seiten</h2><div class="group">` +
    orderedPages().map((p, i, arr) => {
      const on = s.pages.indexOf(p) >= 0;
      return `<div class="row"><label>${esc(META.pages[p])}</label>` +
        (p === "start" ? '<span class="muted">immer</span>' :
          `<div class="order"><button class="small" data-up="${p}" ${i === 0 ? "disabled" : ""}>▲</button><button class="small" data-down="${p}" ${i === arr.length - 1 ? "disabled" : ""}>▼</button></div><input type="checkbox" data-page="${p}" ${on ? "checked" : ""}>`) +
        `</div>`;
    }).join("") + `</div>`;

  h += `<h2>Daten</h2><div class="group">${row("DWD-Tageswerte komplett neu laden", '<button class="small" id="dwd-reload">Neu laden</button>', "dauert etwa eine Minute")}</div>`;

  h += `<div class="bar"><button class="primary" id="save">Speichern</button></div>`;
  app.innerHTML = h;
}

let pageOrder = null;
function orderedPages() {
  if (!pageOrder) {
    pageOrder = S.pages.slice();
    Object.keys(META.pages).forEach((p) => { if (pageOrder.indexOf(p) < 0) pageOrder.push(p); });
  }
  return pageOrder;
}

function setPath(obj, path, val) {
  const parts = path.split(".");
  let o = obj;
  for (let i = 0; i < parts.length - 1; i++) o = o[/^\d+$/.test(parts[i]) ? +parts[i] : parts[i]];
  o[parts[parts.length - 1]] = val;
}

function collect() {
  const s = JSON.parse(JSON.stringify(S));
  app.querySelectorAll("[data-path]").forEach((el) => {
    const path = el.getAttribute("data-path");
    let v;
    if (el.type === "checkbox") v = el.checked;
    else if (el.type === "number") v = el.value === "" ? null : +el.value;
    else if (el.getAttribute("data-type") === "int") v = +el.value;
    else v = el.value;
    if (path === "night.dim") v = v / 100;
    setPath(s, path, v);
  });
  const enabled = {};
  app.querySelectorAll("[data-page]").forEach((el) => { enabled[el.getAttribute("data-page")] = el.checked; });
  s.pages = orderedPages().filter((p) => p === "start" || enabled[p]);
  return s;
}

app.addEventListener("click", async (e) => {
  const t = e.target;
  if (t.id === "save") {
    try {
      const js = await api("PUT", "/api/settings", collect());
      S = js.settings;
      pageOrder = null;
      render();
      toast("Gespeichert");
    } catch (err) {
      toast(err.message, true);
    }
  } else if (t.id === "add-sensor") {
    S = collect();
    const n = S.sensors.length + 1;
    S.sensors.push({ id: "sensor" + n + "_" + Date.now().toString(36).slice(-3), name: "Sensor " + n, role: "indoor", temperature_entity: "", humidity_entity: "" });
    render();
  } else if (t.getAttribute("data-del") !== null) {
    S = collect();
    S.sensors.splice(+t.getAttribute("data-del"), 1);
    render();
  } else if (t.getAttribute("data-up") || t.getAttribute("data-down")) {
    S = collect();
    const p = t.getAttribute("data-up") || t.getAttribute("data-down");
    const arr = orderedPages();
    const i = arr.indexOf(p), j = t.getAttribute("data-up") ? i - 1 : i + 1;
    if (j >= 0 && j < arr.length) { arr[i] = arr[j]; arr[j] = p; }
    render();
  } else if (t.id === "ha-test") {
    S = collect();
    t.disabled = true;
    t.textContent = "Verbinde …";
    try {
      const js = await api("POST", "/api/ha/entities", { url: S.homeassistant.url, token: S.homeassistant.token || "" });
      ENTITIES = js.entities;
      toast(ENTITIES.length + " Temperatur- und Feuchtesensoren gefunden");
    } catch (err) {
      toast(err.message, true);
    }
    render();
  } else if (t.id === "dwd-reload") {
    await api("POST", "/api/dwd/reload").catch((err) => toast(err.message, true));
    toast("DWD-Daten werden neu geladen");
  }
});

async function boot() {
  try {
    const js = await api("GET", "/api/settings");
    S = js.settings;
    META = { fact_types: js.fact_types, pages: js.pages };
    try {
      const st = await api("GET", "/api/state");
    STATUS = st.status;
    STATUS.demo = st.demo;
    } catch (e) {
      STATUS = null;
    }
    render();
  } catch (err) {
    app.innerHTML = `<p class="bad">Einstellungen konnten nicht geladen werden: ${esc(err.message)}</p>`;
  }
}

boot();
