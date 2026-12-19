"""DWD Climate Data Center: tägliche Stationsdaten (Produkt "KL").

Einmalig wird die komplette historische Reihe geladen, danach jede Nacht
die "recent"-Datei (ca. die letzten 500 Tage), die ältere Werte überschreibt.
Quelle: https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/
"""
from __future__ import annotations

import io
import logging
import re
import time
import zipfile

import httpx

from . import db

log = logging.getLogger(__name__)

BASE = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/"
MISSING = -999

COLUMNS = {"TMK": "tmk", "TXK": "txk", "TNK": "tnk", "RSK": "rsk", "SDK": "sdk", "SHK_TAG": "shk", "FX": "fx"}


def parse_product(text: str) -> list[dict]:
    """Parst eine produkt_klima_tag_*.txt-Datei in Zeilen-Dicts."""
    lines = text.splitlines()
    if not lines:
        return []
    header = [h.strip() for h in lines[0].split(";")]
    idx = {h: i for i, h in enumerate(header)}
    if "MESS_DATUM" not in idx:
        raise ValueError("Unbekanntes DWD-Format: MESS_DATUM fehlt")
    out = []
    for line in lines[1:]:
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < len(header) - 1:
            continue
        d = parts[idx["MESS_DATUM"]]
        if len(d) != 8:
            continue
        row = {"date": f"{d[0:4]}-{d[4:6]}-{d[6:8]}"}
        for src, dst in COLUMNS.items():
            v = None
            if src in idx:
                try:
                    f = float(parts[idx[src]])
                    if f != MISSING:
                        v = f
                except ValueError:
                    pass
            row[dst] = v
        out.append(row)
    return out


def parse_zip(data: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.startswith("produkt_klima_tag")]
        if not names:
            raise ValueError("Keine Produktdatei im DWD-Archiv")
        text = z.read(names[0]).decode("latin-1")
    return parse_product(text)


async def _find_historical(client: httpx.AsyncClient, station: str) -> str | None:
    r = await client.get(BASE + "historical/")
    r.raise_for_status()
    m = re.findall(rf"tageswerte_KL_{station}_\d{{8}}_\d{{8}}_hist\.zip", r.text)
    return sorted(set(m))[-1] if m else None


async def _load(client: httpx.AsyncClient, url: str) -> list[dict]:
    r = await client.get(url)
    r.raise_for_status()
    return parse_zip(r.content)


async def update(station: str, full: bool = False) -> int:
    """Lädt DWD-Tageswerte. full=True holt zusätzlich die historische Reihe."""
    n = 0
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        if full:
            name = await _find_historical(client, station)
            if name:
                rows = await _load(client, BASE + "historical/" + name)
                n += db.upsert_daily(station, rows)
                db.set_meta(f"dwd_full_{station}", str(int(time.time())))
                log.info("DWD historisch: %d Tage für Station %s", len(rows), station)
            else:
                log.warning("Keine historische DWD-Datei für Station %s gefunden", station)
        try:
            rows = await _load(client, BASE + f"recent/tageswerte_KL_{station}_akt.zip")
            n += db.upsert_daily(station, rows)
            log.info("DWD aktuell: %d Tage für Station %s", len(rows), station)
        except httpx.HTTPStatusError as e:
            log.warning("DWD recent nicht verfügbar: %s", e)
    db.set_meta(f"dwd_updated_{station}", str(int(time.time())))
    return n


def needs_full_import(station: str) -> bool:
    return db.get_meta(f"dwd_full_{station}") is None
