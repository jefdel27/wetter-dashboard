"""Flugbewegungen in der Nähe (online über adsb.lol, frei und ohne Schlüssel).

Positionen: https://api.adsb.lol/v2/point/{lat}/{lon}/{radius_nm}
Strecken:   POST https://api.adsb.lol/api/0/routeset, ersatzweise
            GET https://api.adsbdb.com/v0/callsign/{rufzeichen} (Start/Ziel zum Rufzeichen)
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
    if not _plausible(route):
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
        cs = (ac.get("flight") or "").strip().upper()
        flight, airline = flight_label(cs, ac.get("r"))
        if not airline and ac.get("ownOp"):
            airline = str(ac["ownOp"]).title()
        model, maker = type_label(ac.get("t"), ac.get("desc"))
        rt = routes.get(cs)
        if not route_fits(rt, ac["lat"], ac["lon"], ac.get("track")):
            rt = None
        codes, cities = route_label(rt)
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


ADSBDB = "https://api.adsbdb.com"
ROUTE_TTL = 6 * 3600       # bekannte Strecke
MISS_TTL = 30 * 60         # unbekannt: nach 30 Minuten erneut fragen


def bearing(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _ap_pos(a: dict):
    try:
        return float(a["lat"]), float(a.get("lon", a.get("lng")))
    except (KeyError, TypeError, ValueError):
        return None


def route_fits(route: dict | None, lat: float, lon: float, track: float | None) -> bool:
    """Passt die Strecke zu Position und Flugrichtung? Rufzeichen werden neu vergeben,
    deshalb liefern die Datenbanken manchmal alte Strecken (z. B. London–Dublin über Oldenburg)."""
    if not route:
        return False
    pts = [_ap_pos(a) for a in route.get("_airports") or []]
    if len(pts) < 2 or any(p is None for p in pts):
        log.warning("Strecke ohne Flughafen-Koordinaten, nicht prüfbar: %s", route.get("_airports"))
        return False  # ohne Koordinaten nicht prüfbar
    R = 6371.0
    for (la1, lo1), (la2, lo2) in zip(pts, pts[1:]):
        leg = distance_km(la1, lo1, la2, lo2)
        d13 = distance_km(la1, lo1, lat, lon)
        d_dest = distance_km(lat, lon, la2, lo2)
        if leg < 1:
            continue
        b12, b13 = math.radians(bearing(la1, lo1, la2, lo2)), math.radians(bearing(la1, lo1, lat, lon))
        xt = abs(math.asin(max(-1, min(1, math.sin(d13 / R) * math.sin(b13 - b12)))) * R)  # Abstand zur Strecke
        at = math.acos(max(-1, min(1, math.cos(d13 / R) / max(1e-9, math.cos(xt / R))))) * R
        if math.cos(b13 - b12) < 0:
            at = -at  # hinter dem Startflughafen
        if xt > max(100, 0.2 * leg) or at < -60 or at > leg + 60:
            continue
        # Richtung: muss grob zum Ziel zeigen (in Flughafennähe kurven Flugzeuge, dort nicht prüfen)
        if track is not None and d13 > 50 and d_dest > 50:
            diff = abs((bearing(lat, lon, la2, lo2) - track + 180) % 360 - 180)
            if diff > 90:
                continue
        return True
    return False


def _plausible(route: dict | None) -> bool:
    if not route or len(route.get("_airports") or []) < 2:
        return False
    p = route.get("plausible", True)
    return p not in (False, 0, "0", "false")


def _from_adsbdb(js: dict) -> dict | None:
    """adsbdb-Antwort in das routeset-Format umwandeln."""
    fr = ((js or {}).get("response") or {})
    fr = fr.get("flightroute") if isinstance(fr, dict) else None
    if not fr or not fr.get("origin") or not fr.get("destination"):
        return None

    def ap(a):
        return {"iata": a.get("iata_code"), "icao": a.get("icao_code"),
                "location": a.get("municipality") or a.get("name"), "name": a.get("name"),
                "lat": a.get("latitude"), "lon": a.get("longitude")}

    stops = [fr["origin"]] + ([fr["midpoint"]] if fr.get("midpoint") else []) + [fr["destination"]]
    return {"plausible": True, "_airports": [ap(a) for a in stops], "source": "adsbdb"}


async def _routeset(c: httpx.AsyncClient, todo: list[dict]) -> dict[str, dict]:
    body = {"planes": [{"callsign": p["callsign"], "lat": p["lat"], "lng": p["lon"]} for p in todo]}
    try:
        r = await c.post(API + "/api/0/routeset", json=body)
        r.raise_for_status()
        res = r.json() or []
    except (httpx.HTTPError, ValueError) as e:
        log.warning("adsb.lol-Strecken nicht verfügbar: %s", e)
        return {}
    if isinstance(res, dict):
        res = res.get("routes") or res.get("planes") or [res]
    return {str(x.get("callsign", "")).strip().upper(): x for x in res if isinstance(x, dict)}


async def _adsbdb(c: httpx.AsyncClient, callsign: str) -> dict | None:
    try:
        r = await c.get(f"{ADSBDB}/v0/callsign/{callsign}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return _from_adsbdb(r.json())
    except (httpx.HTTPError, ValueError) as e:
        log.info("adsbdb %s: %s", callsign, e)
        return None


async def fetch_routes(planes: list[dict]) -> None:
    """Start und Ziel zum Rufzeichen: erst adsb.lol (routeset), sonst adsbdb.com."""
    now = time.time()

    def due(cs):
        hit = _routes.get(cs)
        return hit is None or now - hit[0] > (ROUTE_TTL if hit[1] else MISS_TTL)

    todo = [p for p in planes if p["callsign"] and due(p["callsign"])][:30]
    if not todo:
        return
    async with httpx.AsyncClient(headers=HEADERS, timeout=15) as c:
        by_cs = {p["callsign"]: p for p in todo}

        def ok(cs, rt):
            p = by_cs[cs]
            return _plausible(rt) and route_fits(rt, p["lat"], p["lon"], p.get("track"))

        found = await _routeset(c, todo)
        missing = [p["callsign"] for p in todo if not ok(p["callsign"], found.get(p["callsign"]))]
        extra = await asyncio.gather(*[_adsbdb(c, cs) for cs in missing[:10]])
    for cs, rt in zip(missing[:10], extra):
        if rt and ok(cs, rt):
            found[cs] = rt
    for p in todo:
        rt = found.get(p["callsign"])
        _routes[p["callsign"]] = (now, rt if ok(p["callsign"], rt) else None)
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
        flying = [{"callsign": (a.get("flight") or "").strip().upper(), "lat": a.get("lat"), "lon": a.get("lon"),
                   "track": a.get("track")}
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
