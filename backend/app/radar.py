"""Regenradar: Hintergrundkarte (CARTO/OpenStreetMap, lokal zwischengespeichert)
und eingefärbte Radarbilder als PNG."""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
import time
from datetime import datetime

import httpx
from PIL import Image

from . import brightsky, config

log = logging.getLogger(__name__)

TILE_URL = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png"
ATTRIBUTION = "© OpenStreetMap-Mitwirkende © CARTO · Radar: DWD"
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
    key = hashlib.sha1(f"{lat:.4f},{lon:.4f},{ZOOM},{VIEW_W}x{VIEW_H}".encode()).hexdigest()[:12]
    return config.DATA_DIR / "tiles" / f"basemap_{key}.png"


async def _tile(client: httpx.AsyncClient, z: int, x: int, y: int) -> Image.Image:
    path = config.DATA_DIR / "tiles" / str(z) / str(x) / f"{y}.png"
    if not path.exists():
        url = TILE_URL.format(s="abcd"[(x + y) % 4], z=z, x=x, y=y)
        r = await client.get(url)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return Image.open(path).convert("RGB")


async def basemap(lat: float, lon: float) -> bytes:
    path = _basemap_path(lat, lon)
    if path.exists():
        return path.read_bytes()
    cx, cy = world_px(lon, lat, ZOOM)
    x0, y0 = cx - VIEW_W / 2, cy - VIEW_H / 2
    img = Image.new("RGB", (VIEW_W * SCALE, VIEW_H * SCALE), (12, 18, 20))
    async with httpx.AsyncClient(headers=brightsky.HEADERS, timeout=30) as client:
        for tx in range(int(x0 // 256), int((x0 + VIEW_W) // 256) + 1):
            for ty in range(int(y0 // 256), int((y0 + VIEW_H) // 256) + 1):
                tile = await _tile(client, ZOOM, tx, ty)
                if tile.size != (512, 512):
                    tile = tile.resize((512, 512))
                img.paste(tile, (round((tx * 256 - x0) * SCALE), round((ty * 256 - y0) * SCALE)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    path.parent.mkdir(parents=True, exist_ok=True)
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
