"""Einstellungen: Standardwerte, Laden/Speichern als JSON im Datenverzeichnis.

Geheimnisse (Home-Assistant-Token) kommen bevorzugt aus der Umgebung,
damit sie nicht in der Einstellungsdatei landen müssen.
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
SETTINGS_FILE = DATA_DIR / "settings.json"
TZ = os.environ.get("TZ_NAME", "Europe/Berlin")

# Fakt-Typen, die der Wetterfakt-Generator kennt (Schlüssel -> Anzeigename).
FACT_TYPES = {
    "record_warm": "Wärmerekord des Tages",
    "record_cold": "Kälterekord des Tages",
    "record_wet": "Nassester Tag",
    "record_sunny": "Sonnigster Tag",
    "record_snow": "Höchste Schneedecke",
    "record_gust": "Stärkste Böe",
    "years_ago": "Heute vor 10/25/50/100 Jahren",
    "ranking": "Einordnung von gestern/heute",
    "yesterday": "Gestern im Vergleich zu den letzten Wochen",
}

# Seiten in der Reihenfolge der Wischnavigation (Schlüssel -> Anzeigename).
PAGES = {
    "flights": "Flüge",
    "start": "Start",
    "radar": "Regenradar",
    "days30": "30 Tage",
    "compare_temp": "Temperatur im Vergleich",
    "compare_precip": "Niederschlag im Vergleich",
    "compare_sun": "Sonne im Vergleich",
}

DEFAULTS: dict[str, Any] = {
    "location": {"name": "Delmenhorst", "lat": 53.0506, "lon": 8.6317},
    "dwd_station_id": "00691",  # Bremen
    "homeassistant": {"url": "http://homeassistant.local:8123", "token": ""},
    "sensors": [
        {
            "id": "aussen",
            "name": "Außen",
            "role": "outdoor",
            "temperature_entity": "sensor.aussen_temperatur",
            "humidity_entity": "sensor.aussen_luftfeuchtigkeit",
        },
        {
            "id": "innen",
            "name": "Innen",
            "role": "indoor",
            "temperature_entity": "sensor.wohnzimmer_temperatur",
            "humidity_entity": "sensor.wohnzimmer_luftfeuchtigkeit",
        },
    ],
    "warnings": {
        "humidity_max": 60,
        "humidity_min": 35,
        "frost_enabled": True,
        "frost_temp": 0.5,
        "dwd_alerts": True,
        "dwd_min_level": 1,
    },
    "stale_minutes": 30,
    "night": {"mode": "sun", "from": "22:00", "to": "06:30", "dim": 0.75},
    "display": {"auto_return_minutes": 2, "fact_rotate_minutes": 30},
    "facts": {k: True for k in FACT_TYPES},
    "flights": {"radius_km": 25},
    "pages": list(PAGES.keys()),
}

_lock = threading.Lock()
_cache: dict[str, Any] | None = None


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict[str, Any]:
    global _cache
    with _lock:
        if _cache is None:
            stored = {}
            if SETTINGS_FILE.exists():
                try:
                    stored = json.loads(SETTINGS_FILE.read_text("utf-8"))
                except (OSError, ValueError):
                    stored = {}
            if stored and "flights" not in stored and "flights" not in stored.get("pages", []):
                # Ältere Einstellungen: neue Flugseite links von Start ergänzen.
                stored["pages"] = ["flights"] + list(stored.get("pages", []))
            _cache = _merge(DEFAULTS, stored)
        return copy.deepcopy(_cache)


def save(new: dict[str, Any]) -> dict[str, Any]:
    global _cache
    merged = _merge(DEFAULTS, validate(new))
    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(SETTINGS_FILE)
        _cache = merged
    return copy.deepcopy(merged)


def ha_token(settings: dict[str, Any]) -> str:
    return os.environ.get("HA_TOKEN") or settings["homeassistant"].get("token", "")


def public(settings: dict[str, Any]) -> dict[str, Any]:
    """Einstellungen ohne Geheimnisse, für Browser."""
    s = copy.deepcopy(settings)
    tok = s["homeassistant"].get("token")
    s["homeassistant"]["token"] = ""
    s["homeassistant"]["token_set"] = bool(tok or os.environ.get("HA_TOKEN"))
    s["homeassistant"]["token_from_env"] = bool(os.environ.get("HA_TOKEN"))
    return s


class SettingsError(ValueError):
    pass


def _num(v, lo, hi, name):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise SettingsError(f"{name}: keine Zahl")
    if not lo <= f <= hi:
        raise SettingsError(f"{name}: muss zwischen {lo} und {hi} liegen")
    return f


def _hhmm(v, name):
    try:
        h, m = str(v).split(":")
        h, m = int(h), int(m)
        assert 0 <= h < 24 and 0 <= m < 60
    except Exception:
        raise SettingsError(f"{name}: Uhrzeit im Format HH:MM angeben")
    return f"{h:02d}:{m:02d}"


def validate(s: dict[str, Any]) -> dict[str, Any]:
    s = copy.deepcopy(s)
    cur = load()
    loc = s.get("location", {})
    loc["lat"] = _num(loc.get("lat"), -90, 90, "Breitengrad")
    loc["lon"] = _num(loc.get("lon"), -180, 180, "Längengrad")
    loc["name"] = str(loc.get("name", "")).strip()[:40] or "Zuhause"
    s["location"] = loc
    st = str(s.get("dwd_station_id", "00691")).strip()
    if not st.isdigit() or len(st) > 5:
        raise SettingsError("DWD-Station: bis zu 5 Ziffern")
    s["dwd_station_id"] = st.zfill(5)

    ha = s.get("homeassistant", {})
    ha["url"] = str(ha.get("url", "")).strip().rstrip("/")
    # Leeres Token-Feld bedeutet: bisheriges Token behalten.
    if not ha.get("token"):
        ha["token"] = cur["homeassistant"].get("token", "")
    ha.pop("token_set", None)
    ha.pop("token_from_env", None)
    s["homeassistant"] = ha

    sensors = []
    seen = set()
    for i, sn in enumerate(s.get("sensors", [])):
        sid = str(sn.get("id") or f"sensor{i + 1}").strip()
        if sid in seen:
            raise SettingsError(f"Sensor-ID doppelt: {sid}")
        seen.add(sid)
        role = sn.get("role", "indoor")
        if role not in ("indoor", "outdoor"):
            raise SettingsError("Sensor-Rolle muss indoor oder outdoor sein")
        sensors.append({
            "id": sid,
            "name": str(sn.get("name", sid)).strip()[:24] or sid,
            "role": role,
            "temperature_entity": str(sn.get("temperature_entity", "")).strip(),
            "humidity_entity": str(sn.get("humidity_entity", "")).strip(),
        })
    s["sensors"] = sensors

    w = s.get("warnings", {})
    w["humidity_max"] = _num(w.get("humidity_max", 60), 30, 100, "Luftfeuchte max")
    w["humidity_min"] = _num(w.get("humidity_min", 35), 0, 70, "Luftfeuchte min")
    w["frost_temp"] = _num(w.get("frost_temp", 0.5), -10, 5, "Frostgrenze")
    w["frost_enabled"] = bool(w.get("frost_enabled", True))
    w["dwd_alerts"] = bool(w.get("dwd_alerts", True))
    w["dwd_min_level"] = int(_num(w.get("dwd_min_level", 1), 1, 4, "DWD-Mindeststufe"))
    s["warnings"] = w

    s["stale_minutes"] = int(_num(s.get("stale_minutes", 30), 5, 1440, "Veraltet nach"))

    n = s.get("night", {})
    if n.get("mode") not in ("sun", "fixed", "off"):
        raise SettingsError("Nachtmodus: sun, fixed oder off")
    n["from"] = _hhmm(n.get("from", "22:00"), "Nacht ab")
    n["to"] = _hhmm(n.get("to", "06:30"), "Nacht bis")
    n["dim"] = _num(n.get("dim", 0.75), 0, 0.95, "Abdunkelung")
    s["night"] = n

    d = s.get("display", {})
    d["auto_return_minutes"] = _num(d.get("auto_return_minutes", 2), 0, 120, "Rückkehr zur Startseite")
    d["fact_rotate_minutes"] = _num(d.get("fact_rotate_minutes", 30), 1, 1440, "Wetterfakt wechseln")
    s["display"] = d

    fl = s.get("flights", {})
    s["flights"] = {"radius_km": int(_num(fl.get("radius_km", 25), 5, 200, "Umkreis Flüge"))}

    f = s.get("facts", {})
    s["facts"] = {k: bool(f.get(k, True)) for k in FACT_TYPES}

    pages = [p for p in s.get("pages", []) if p in PAGES]
    if "start" not in pages:
        pages.insert(0, "start")
    s["pages"] = pages
    return s
