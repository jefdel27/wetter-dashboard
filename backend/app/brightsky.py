"""Bright Sky (https://brightsky.dev): DWD-Vorhersage (MOSMIX), Beobachtungen,
amtliche Warnungen und Regenradar (RADOLAN RV)."""
from __future__ import annotations

import base64
import logging
import time
import zlib
from array import array
from datetime import date, datetime, timedelta

import httpx

log = logging.getLogger(__name__)

API = "https://api.brightsky.dev"
HEADERS = {"User-Agent": "wetter-dashboard (privates Heim-Dashboard)"}

status = {"ok": None, "error": None, "checked": None}
_cache: dict[str, tuple[float, object]] = {}


async def _get(path: str, params: dict, max_age: float) -> dict:
    key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]  # type: ignore[return-value]
    try:
        async with httpx.AsyncClient(base_url=API, headers=HEADERS, timeout=30) as c:
            r = await c.get(path, params=params)
            r.raise_for_status()
            js = r.json()
    except (httpx.HTTPError, ValueError) as e:
        status.update(ok=False, error=f"{path}: {e.__class__.__name__}", checked=int(time.time()))
        if hit:  # lieber alte Daten zeigen als gar keine
            return hit[1]  # type: ignore[return-value]
        raise
    status.update(ok=True, error=None, checked=int(time.time()))
    _cache[key] = (time.time(), js)
    if len(_cache) > 200:
        for k in sorted(_cache, key=lambda k: _cache[k][0])[:100]:
            _cache.pop(k, None)
    return js


async def hourly(lat: float, lon: float, start: date, end: date, tz: str, max_age: float = 900) -> list[dict]:
    """Stündliche Werte; Vergangenheit = Messung, Zukunft = MOSMIX-Vorhersage."""
    js = await _get("/weather", {
        "lat": lat, "lon": lon, "date": start.isoformat(),
        "last_date": end.isoformat(), "tz": tz,
    }, max_age)
    return js.get("weather", [])


async def alerts(lat: float, lon: float, tz: str) -> list[dict]:
    js = await _get("/alerts", {"lat": lat, "lon": lon, "tz": tz}, 300)
    return js.get("alerts", []) or []


async def daily_observations(lat: float, lon: float, days: list[date], tz: str,
                             until: datetime | None = None) -> dict[str, dict]:
    """Tageswerte aus stündlichen Bright-Sky-Daten, um Lücken in den DWD-Tageswerten
    (die erst mit 1–2 Tagen Verzug erscheinen) zu füllen."""
    if not days:
        return {}
    rows = await hourly(lat, lon, min(days), max(days) + timedelta(days=1), tz, max_age=1800)
    agg: dict[str, dict] = {}
    for r in rows:
        if until is not None and datetime.fromisoformat(r["timestamp"]) > until:
            continue  # nur gemessene Stunden, keine Vorhersage
        ts = r.get("timestamp", "")[:10]
        a = agg.setdefault(ts, {"t": [], "p": 0.0, "pn": 0, "s": 0.0, "sn": 0})
        if r.get("temperature") is not None:
            a["t"].append(r["temperature"])
        if r.get("precipitation") is not None:
            a["p"] += r["precipitation"]
            a["pn"] += 1
        if r.get("sunshine") is not None:
            a["s"] += r["sunshine"]
            a["sn"] += 1
    out = {}
    for d in days:
        a = agg.get(d.isoformat())
        if not a:
            continue
        full = len(a["t"]) >= 20
        # Heute zählt auch ein angebrochener Tag (Summe bis jetzt).
        need = 1 if until is not None and d == until.date() else 12
        out[d.isoformat()] = {
            "tmk": sum(a["t"]) / len(a["t"]) if len(a["t"]) >= 12 else None,
            "txk": max(a["t"]) if full else None,
            "tnk": min(a["t"]) if full else None,
            "rsk": a["p"] if a["pn"] >= need else None,
            "sdk": a["s"] / 60.0 if a["sn"] >= need else None,  # Minuten -> Stunden
            "hours": len(a["t"]),
        }
    return out


# ---------------------------------------------------------------- Radar

RADAR_CLASSES = [  # (ab mm/h, RGBA)
    (0.1, (100, 210, 255, 110)),
    (0.5, (100, 210, 255, 190)),
    (2.0, (48, 209, 88, 210)),
    (5.0, (255, 214, 10, 225)),
    (10.0, (255, 159, 10, 235)),
    (25.0, (255, 69, 58, 245)),
]


def decode_frame(b64: str, fmt: str = "compressed") -> array:
    raw = base64.b64decode(b64)
    if fmt == "compressed":
        raw = zlib.decompress(raw)
    a = array("H")
    a.frombytes(raw)
    if a.itemsize == 2 and array("H", [1]).tobytes() != b"\x01\x00":
        a.byteswap()  # Daten sind little-endian
    return a


def colorize(values: array) -> bytes:
    """Werte (0,01 mm / 5 min) -> RGBA-Bytes."""
    lut: dict[int, bytes] = {}
    out = bytearray()
    transparent = b"\x00\x00\x00\x00"
    for v in values:
        px = lut.get(v)
        if px is None:
            rate = v * 0.12  # mm/h
            px = transparent
            for lo, rgba in RADAR_CLASSES:
                if rate >= lo:
                    px = bytes(rgba)
            lut[v] = px
        out += px
    return bytes(out)


async def radar(lat: float, lon: float, distance_m: int, tz: str, now: datetime) -> dict:
    """Radar von −30 Minuten bis +2 Stunden."""
    start = now - timedelta(minutes=30)
    end = now + timedelta(hours=2)
    return await _get("/radar", {
        "lat": lat, "lon": lon, "distance": distance_m,
        "date": start.replace(microsecond=0).isoformat(),
        "last_date": end.replace(microsecond=0).isoformat(),
        "format": "compressed", "tz": tz,
    }, 300)


def frame_shape(js: dict, n_values: int) -> tuple[int, int]:
    bbox = js.get("bbox")
    if bbox and len(bbox) == 4:
        top, left, bottom, right = bbox
        h, w = bottom - top + 1, right - left + 1
        if h * w == n_values:
            return w, h
    side = int(round(n_values ** 0.5))
    if side * side != n_values:
        raise ValueError("Radar-Raster hat unerwartete Größe")
    return side, side


def corners(js: dict) -> dict[str, tuple[float, float]]:
    """Ecken des Rasters als (lon, lat): tl, tr, bl, br."""
    coords = js["geometry"]["coordinates"]
    if coords and isinstance(coords[0][0], (list, tuple)):  # GeoJSON-Polygon: [[...]]
        coords = coords[0]
    pts = [(float(p[0]), float(p[1])) for p in coords]
    if len(pts) == 5 and pts[0] == pts[-1]:
        pts = pts[:4]
    by_lat = sorted(pts, key=lambda p: -p[1])
    top = sorted(by_lat[:2], key=lambda p: p[0])
    bottom = sorted(by_lat[2:], key=lambda p: p[0])
    return {"tl": top[0], "tr": top[1], "bl": bottom[0], "br": bottom[1]}
