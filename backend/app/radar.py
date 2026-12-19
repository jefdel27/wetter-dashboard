"""Regenradar: Hintergrundkarte (OpenStreetMap, einmalig geladen, abgedunkelt und
lokal gespeichert) und eingefärbte Radarbilder als PNG."""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
import time
from datetime import datetime

import httpx
from PIL import Image, ImageOps

from . import brightsky, config

log = logging.getLogger(__name__)

# OpenStreetMap-Standardkacheln brauchen keinen Schlüssel. Die Nutzungsregeln verlangen
# einen eigenen User-Agent und sparsamen Abruf: Jede Kachel wird nur einmal geladen.
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
TILE_HEADERS = {"User-Agent": "wetter-dashboard/1.0 (privates Heim-Wetterdisplay)"}
MAP_STYLE = "osm-dark-1"
ATTRIBUTION = "© OpenStreetMap-Mitwirkende · Radar: DWD"
ZOOM = 9
VIEW_W, VIEW_H = 688, 470  # CSS-Pixel im Dashboard; Bilder in doppelter Auflösung
SCALE = 2
DISTANCE_M = 75000

_frames: dict[str, bytes] = {}
_meta: dict | None = None
_meta_time = 0.0
_lock = asyncio.Lock()


def world_px(lon: float, lat: float, z: int) -> tuple[float, float]:
    """Web-Mercator-Weltpixel (256er-Kacheln)."""
    n = 256 * 2 ** z
    x = (lon + 180.0) / 360.0 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def _basemap_path(lat: float, lon: float):
    key = hashlib.sha1(f"{MAP_STYLE},{lat:.4f},{lon:.4f},{ZOOM},{VIEW_W}x{VIEW_H}".encode()).hexdigest()[:12]
    return config.DATA_DIR / "tiles" / f"basemap_{key}.png"


async def _tile(client: httpx.AsyncClient, z: int, x: int, y: int) -> Image.Image:
    path = config.DATA_DIR / "tiles" / "osm" / str(z) / str(x) / f"{y}.png"
    if not path.exists():
        r = await client.get(TILE_URL.format(z=z, x=x, y=y))
        r.raise_for_status()
        if not r.headers.get("content-type", "").startswith("image/"):
            raise RuntimeError("Kartenserver lieferte kein Bild")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return Image.open(path).convert("RGB")


def darken(img: Image.Image) -> Image.Image:
    """Helle OSM-Karte in eine ruhige dunkle Karte verwandeln (Graustufen, invertiert, getönt)."""
    g = ImageOps.invert(img.convert("L"))
    g = g.point(lambda v: int(255 * (v / 255) ** 1.3))  # Flächen dunkler, Beschriftung bleibt lesbar
    return ImageOps.colorize(g, black=(10, 14, 16), white=(190, 205, 212))


async def basemap(lat: float, lon: float) -> bytes:
    path = _basemap_path(lat, lon)
    if path.exists():
        return path.read_bytes()
    # Kacheln eine Zoomstufe tiefer laden: ergibt die doppelte Auflösung fürs Retina-Display.
    z = ZOOM + 1
    cx, cy = world_px(lon, lat, z)
    w, h = VIEW_W * SCALE, VIEW_H * SCALE
    x0, y0 = cx - w / 2, cy - h / 2
    img = Image.new("RGB", (w, h), (12, 18, 20))
    async with httpx.AsyncClient(headers=TILE_HEADERS, timeout=30, follow_redirects=True) as client:
        for tx in range(int(x0 // 256), int((x0 + w) // 256) + 1):
            for ty in range(int(y0 // 256), int((y0 + h) // 256) + 1):
                tile = await _tile(client, z, tx, ty)
                img.paste(tile, (round(tx * 256 - x0), round(ty * 256 - y0)))
    buf = io.BytesIO()
    darken(img).save(buf, "PNG")
    path.parent.mkdir(parents=True, exist_ok=True)
    for old in path.parent.glob("basemap_*.png"):  # alte Karten (z. B. CARTO) entfernen
        old.unlink(missing_ok=True)
    path.write_bytes(buf.getvalue())
    return buf.getvalue()


def project_corners(js: dict, lat: float, lon: float) -> dict[str, list[float]]:
    """Radar-Rasterecken -> Pixelkoordinaten der Hintergrundkarte (CSS-Pixel)."""
    cx, cy = world_px(lon, lat, ZOOM)
    x0, y0 = cx - VIEW_W / 2, cy - VIEW_H / 2
    out = {}
    for k, (plon, plat) in brightsky.corners(js).items():
        px, py = world_px(plon, plat, ZOOM)
        out[k] = [round(px - x0, 2), round(py - y0, 2)]
    return out


def _png(rgba: bytes, w: int, h: int) -> bytes:
    img = Image.frombytes("RGBA", (w, h), rgba)
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


async def meta(settings: dict, tz) -> dict:
    """Radar-Metadaten; erzeugt die Bilder höchstens alle 5 Minuten neu."""
    global _meta, _meta_time
    async with _lock:
        if _meta and time.time() - _meta_time < 300:
            return _meta
        lat, lon = settings["location"]["lat"], settings["location"]["lon"]
        now = datetime.now(tz)
        js = await brightsky.radar(lat, lon, DISTANCE_M, config.TZ, now)
        frames = js.get("radar", [])
        if not frames:
            raise RuntimeError("Keine Radardaten")
        out_frames = []
        new_store: dict[str, bytes] = {}
        shape = None
        for f in frames:
            vals = brightsky.decode_frame(f["precipitation_5"])
            if shape is None:
                shape = brightsky.frame_shape(js, len(vals))
            w, h = shape
            ts = f["timestamp"]
            key = hashlib.sha1(f"{ts}|{f.get('source', '')}".encode()).hexdigest()[:16]
            new_store[key] = _png(brightsky.colorize(vals), w, h)
            t = datetime.fromisoformat(ts)
            out_frames.append({
                "time": t.astimezone(tz).strftime("%H:%M"),
                "offset_min": round((t - now).total_seconds() / 60),
                "url": f"/api/radar/frame/{key}.png",
                "max_mm_h": round(max(vals) * 0.12, 1) if len(vals) else 0,  # zur Kontrolle
            })
        _frames.clear()
        _frames.update(new_store)
        _meta = {
            "frames": out_frames,
            "corners": project_corners(js, lat, lon),
            "size": [VIEW_W, VIEW_H],
            "basemap": f"/api/radar/basemap.png?v={_basemap_path(lat, lon).stem}",
            "attribution": ATTRIBUTION,
            "generated": int(time.time()),
        }
        _meta_time = time.time()
        return _meta


def frame(key: str) -> bytes | None:
    return _frames.get(key)
