"""Flugbewegungen in der Nähe (online über adsb.lol, frei und ohne Schlüssel).

Positionen: https://api.adsb.lol/v2/point/{lat}/{lon}/{radius_nm}
Strecken:   POST https://api.adsb.lol/api/0/routeset (Start/Ziel zum Rufzeichen)
Die Karte ist eine abgedunkelte OpenStreetMap-Karte wie beim Radar.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
import re
import time

import httpx
from PIL import Image

from . import config, radar
from .aviation_data import AIRLINES, TYPES

log = logging.getLogger(__name__)

API = "https://api.adsb.lol"
HEADERS = {"User-Agent": "wetter-dashboard/1.0 (privates Heim-Wetterdisplay)"}
MAP_W, MAP_H = 688, 420
RING_PX = 190  # Radius des Umkreises auf der Karte (CSS-Pixel)
MAP_STYLE = "osm-dark-1"
KT_TO_KMH = 1.852
FT_TO_M = 0.3048

status = {"ok": None, "error": None, "checked": None}
_cache: dict = {"key": None, "time": 0.0, "data": None}
_routes: dict[str, tuple[float, dict | None]] = {}
_lock = asyncio.Lock()


# ------------------------------------------------------------------ Geometrie

def mpp(lat: float, radius_km: float) -> float:
    """Meter pro CSS-Pixel, damit der Umkreis RING_PX Pixel groß ist."""
    return radius_km * 1000 / RING_PX


def zoom_for(lat: float, radius_km: float) -> float:
    """Gebrochene Web-Mercator-Zoomstufe (256er-Kacheln) für diesen Maßstab."""
    return math.log2(156543.03392 * math.cos(math.radians(lat)) / mpp(lat, radius_km))


def project(lat0: float, lon0: float, zf: float, lat: float, lon: float) -> tuple[float, float]:
    cx, cy = radar.world_px(lon0, lat0, zf)
    x, y = radar.world_px(lon, lat, zf)
    return x - cx + MAP_W / 2, y - cy + MAP_H / 2


def distance_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ------------------------------------------------------------------ Karte

def _map_path(lat, lon, radius_km):
    key = hashlib.sha1(f"{MAP_STYLE},{lat:.4f},{lon:.4f},{radius_km},{MAP_W}x{MAP_H}".encode()).hexdigest()[:12]
    return config.DATA_DIR / "tiles" / f"flightmap_{key}.png"


async def basemap(lat: float, lon: float, radius_km: float) -> bytes:
    path = _map_path(lat, lon, radius_km)
    if path.exists():
        return path.read_bytes()
    zf = zoom_for(lat, radius_km) + 1  # doppelte Auflösung fürs Retina-Display
    z = min(17, max(1, math.ceil(zf)))
    f = 2 ** (z - zf)  # Kachelpixel pro Zielpixel (>= 1)
    w, h = MAP_W * 2, MAP_H * 2
    cx, cy = radar.world_px(lon, lat, z)
    bw, bh = math.ceil(w * f), math.ceil(h * f)
    x0, y0 = cx - bw / 2, cy - bh / 2
    big = Image.new("RGB", (bw, bh), (12, 18, 20))
    async with httpx.AsyncClient(headers=radar.TILE_HEADERS, timeout=30, follow_redirects=True) as client:
        for tx in range(int(x0 // 256), int((x0 + bw) // 256) + 1):
            for ty in range(int(y0 // 256), int((y0 + bh) // 256) + 1):
                tile = await radar._tile(client, z, tx, ty)
                big.paste(tile, (round(tx * 256 - x0), round(ty * 256 - y0)))
    img = radar.darken(big.resize((w, h), Image.LANCZOS))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob("flightmap_*.png"):
        old.unlink(missing_ok=True)
    path.write_bytes(buf.getvalue())
    return buf.getvalue()


# ------------------------------------------------------------------ Aufbereitung

def flight_label(callsign: str, reg: str | None) -> tuple[str, str]:
    """Rufzeichen -> (Anzeige, Airline). 'DLH359' -> ('LH 359', 'Lufthansa')."""
    cs = (callsign or "").strip().upper()
    m = re.match(r"^([A-Z]{3})(\d[A-Z0-9]*)$", cs)
    if m and m.group(1) in AIRLINES:
        iata, name = AIRLINES[m.group(1)]
        return (f"{iata} {m.group(2)}" if iata else cs), name
    if m:
        return cs, ""
    if cs or reg:
        return (reg or cs), "Privat"
    return "–", ""


def type_label(code: str | None, desc: str | None) -> tuple[str, str]:
    code = (code or "").strip().upper()
    if code in TYPES:
        return TYPES[code]
    if desc:
        parts = desc.title().split(" ", 1)
        return (parts[1] if len(parts) > 1 else parts[0]), (parts[0] if len(parts) > 1 else "")
    return code or "–", ""


def route_label(route: dict | None) -> tuple[str, str]:
    if not route or not route.get("plausible", True):
        return "–", "Strecke unbekannt"
    aps = route.get("_airports") or []
    codes = route.get("_airport_codes_iata") or ""
    if len(aps) >= 2:
        a, b = aps[0], aps[-1]
        ca = a.get("iata") or a.get("icao") or "?"
        cb = b.get("iata") or b.get("icao") or "?"
        return f"{ca} → {cb}", f"{a.get('location') or a.get('name') or ca} – {b.get('location') or b.get('name') or cb}"
    if codes and "-" in codes:
        ca, cb = codes.split("-")[0], codes.split("-")[-1]
        return f"{ca} → {cb}", ""
    return "–", "Strecke unbekannt"


def is_flying(ac: dict) -> bool:
    alt = ac.get("alt_baro")
    if alt == "ground" or alt is None:
        return False
    if ac.get("lat") is None or ac.get("lon") is None:
        return False
    if (ac.get("seen_pos") or 0) > 60:
        return False
    gs = ac.get("gs")
    return gs is None or gs >= 30  # stehende Flugzeuge mit falscher Höhenangabe ausblenden


def build(acs: list[dict], routes: dict[str, dict | None], lat0: float, lon0: float, radius_km: float) -> list[dict]:
    zf = zoom_for(lat0, radius_km)
    out = []
    for ac in acs:
        if not is_flying(ac):
            continue
        d = distance_km(lat0, lon0, ac["lat"], ac["lon"])
        if d > radius_km:
            continue
        cs = (ac.get("flight") or "").strip()
        flight, airline = flight_label(cs, ac.get("r"))
        if not airline and ac.get("ownOp"):
            airline = str(ac["ownOp"]).title()
        model, maker = type_label(ac.get("t"), ac.get("desc"))
        codes, cities = route_label(routes.get(cs))
        rate = ac.get("baro_rate", ac.get("geom_rate")) or 0
        x, y = project(lat0, lon0, zf, ac["lat"], ac["lon"])
        out.append({
            "hex": ac.get("hex"), "callsign": cs, "flight": flight, "airline": airline,
            "type": model, "maker": maker, "codes": codes, "cities": cities,
            "alt_m": round(ac["alt_baro"] * FT_TO_M / 100) * 100 if isinstance(ac["alt_baro"], (int, float)) else None,
            "vs": 1 if rate > 300 else (-1 if rate < -300 else 0),
            "dist_km": round(d, 1), "track": ac.get("track") or ac.get("true_heading") or 0,
            "gs_kmh": round((ac.get("gs") or 0) * KT_TO_KMH), "x": round(x, 1), "y": round(y, 1),
            "small": (ac.get("category") or "") in ("A1", "B1", "B4", "A7"),
        })
    out.sort(key=lambda p: p["dist_km"])
    return out


# ------------------------------------------------------------------ Abruf

async def fetch_aircraft(lat: float, lon: float, radius_km: float) -> list[dict]:
    nm = max(1, math.ceil(radius_km / 1.852 * 1.15))  # etwas Reserve, gefiltert wird exakt
    async with httpx.AsyncClient(base_url=API, headers=HEADERS, timeout=15) as c:
        r = await c.get(f"/v2/point/{lat:.4f}/{lon:.4f}/{nm}")
        r.raise_for_status()
        return r.json().get("ac") or []


async def fetch_routes(planes: list[dict]) -> None:
    """Strecken für unbekannte Rufzeichen nachladen (6 Stunden zwischengespeichert)."""
    now = time.time()
    todo = [p for p in planes if p["callsign"] and (p["callsign"] not in _routes or now - _routes[p["callsign"]][0] > 6 * 3600)]
    if not todo:
        return
    body = {"planes": [{"callsign": p["callsign"], "lat": p["lat"], "lng": p["lon"]} for p in todo[:40]]}
    try:
        async with httpx.AsyncClient(base_url=API, headers=HEADERS, timeout=15) as c:
            r = await c.post("/api/0/routeset", json=body)
            r.raise_for_status()
            res = r.json() or []
    except (httpx.HTTPError, ValueError) as e:
        log.info("Strecken nicht verfügbar: %s", e)
        return
    found = {x.get("callsign", "").strip(): x for x in res if isinstance(x, dict)}
    for p in todo[:40]:
        _routes[p["callsign"]] = (now, found.get(p["callsign"]))
    if len(_routes) > 2000:
        for k in sorted(_routes, key=lambda k: _routes[k][0])[:1000]:
            _routes.pop(k, None)


async def state(settings: dict) -> dict:
    lat, lon = settings["location"]["lat"], settings["location"]["lon"]
    radius = float(settings["flights"]["radius_km"])
    key = (lat, lon, radius)
    async with _lock:
        if _cache["key"] == key and time.time() - _cache["time"] < 8:
            return _cache["data"]
        try:
            acs = await fetch_aircraft(lat, lon, radius)
            status.update(ok=True, error=None, checked=int(time.time()))
        except (httpx.HTTPError, ValueError) as e:
            status.update(ok=False, error=f"{e.__class__.__name__}", checked=int(time.time()))
            if _cache["data"] and _cache["key"] == key:
                return dict(_cache["data"], stale=True)
            raise
        flying = [{"callsign": (a.get("flight") or "").strip(), "lat": a.get("lat"), "lon": a.get("lon")}
                  for a in acs if is_flying(a) and distance_km(lat, lon, a["lat"], a["lon"]) <= radius]
        await fetch_routes(flying)
        routes = {k: v[1] for k, v in _routes.items()}
        planes = build(acs, routes, lat, lon, radius)
        data = {
            "radius_km": radius,
            "km_px": RING_PX / radius,
            "ring_px": RING_PX,
            "size": [MAP_W, MAP_H],
            "map": f"/api/flights/basemap.png?v={_map_path(lat, lon, radius).stem}",
            "attribution": "© OpenStreetMap-Mitwirkende · Flugdaten: adsb.lol",
            "planes": planes,
            "updated": int(time.time()),
            "stale": False,
        }
        _cache.update(key=key, time=time.time(), data=data)
        return data
