"""SQLite-Datenbank: Sensor-Messwerte und DWD-Tageswerte."""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import config

_local = threading.local()
_path: Path | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    sensor_id TEXT NOT NULL,
    kind TEXT NOT NULL,          -- 't' Temperatur, 'h' Luftfeuchte
    ts INTEGER NOT NULL,         -- Unix-Zeit (Sekunden)
    value REAL NOT NULL,
    PRIMARY KEY (sensor_id, kind, ts)
);
CREATE TABLE IF NOT EXISTS daily (
    station TEXT NOT NULL,
    date TEXT NOT NULL,          -- YYYY-MM-DD
    tmk REAL,                    -- Tagesmittel Temperatur °C
    txk REAL,                    -- Tagesmaximum °C
    tnk REAL,                    -- Tagesminimum °C
    rsk REAL,                    -- Niederschlag mm
    sdk REAL,                    -- Sonnenscheindauer h
    shk REAL,                    -- Schneehöhe cm
    fx REAL,                     -- Max. Windspitze m/s
    PRIMARY KEY (station, date)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def init(path: Path | None = None) -> None:
    global _path
    _path = path or (config.DATA_DIR / "wetter.sqlite3")
    _path.parent.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        c.executescript(SCHEMA)


def _connect() -> sqlite3.Connection:
    if _path is None:
        init()
    c = sqlite3.connect(str(_path), timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


@contextmanager
def conn():
    c = getattr(_local, "c", None)
    if c is None or getattr(_local, "path", None) != _path:
        c = _connect()
        _local.c = c
        _local.path = _path
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise


def get_meta(key: str, default: str | None = None) -> str | None:
    with conn() as c:
        r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_meta(key: str, value: str) -> None:
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))


def add_reading(sensor_id: str, kind: str, ts: int, value: float) -> None:
    with conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO readings(sensor_id, kind, ts, value) VALUES (?,?,?,?)",
            (sensor_id, kind, int(ts), float(value)),
        )


def readings(sensor_id: str, kind: str, since: int, until: int | None = None) -> list[tuple[int, float]]:
    until = until or int(time.time()) + 1
    with conn() as c:
        rows = c.execute(
            "SELECT ts, value FROM readings WHERE sensor_id=? AND kind=? AND ts>=? AND ts<=? ORDER BY ts",
            (sensor_id, kind, since, until),
        ).fetchall()
    return [(r["ts"], r["value"]) for r in rows]


def prune_readings(older_than_days: int = 400) -> None:
    cutoff = int(time.time()) - older_than_days * 86400
    with conn() as c:
        c.execute("DELETE FROM readings WHERE ts < ?", (cutoff,))


def upsert_daily(station: str, rows: list[dict]) -> int:
    with conn() as c:
        c.executemany(
            "INSERT OR REPLACE INTO daily(station, date, tmk, txk, tnk, rsk, sdk, shk, fx) "
            "VALUES (:station, :date, :tmk, :txk, :tnk, :rsk, :sdk, :shk, :fx)",
            [dict(r, station=station) for r in rows],
        )
    return len(rows)


def daily_range(station: str, start: str, end: str) -> dict[str, sqlite3.Row]:
    with conn() as c:
        rows = c.execute(
            "SELECT * FROM daily WHERE station=? AND date>=? AND date<=? ORDER BY date",
            (station, start, end),
        ).fetchall()
    return {r["date"]: r for r in rows}


def daily_same_day(station: str, mmdd: str) -> list[sqlite3.Row]:
    """Alle Jahre für einen Kalendertag (mmdd = 'MM-DD')."""
    with conn() as c:
        return c.execute(
            "SELECT * FROM daily WHERE station=? AND substr(date, 6, 5)=? ORDER BY date",
            (station, mmdd),
        ).fetchall()


def daily_count(station: str) -> int:
    with conn() as c:
        return c.execute("SELECT COUNT(*) AS n FROM daily WHERE station=?", (station,)).fetchone()["n"]


def daily_bounds(station: str) -> tuple[str | None, str | None]:
    with conn() as c:
        r = c.execute("SELECT MIN(date) AS a, MAX(date) AS b FROM daily WHERE station=?", (station,)).fetchone()
    return r["a"], r["b"]


def clear_all() -> None:
    """Löscht Messwerte, DWD-Tageswerte und Metadaten (z. B. nach dem Demo-Modus)."""
    with conn() as c:
        c.execute("DELETE FROM readings")
        c.execute("DELETE FROM daily")
        c.execute("DELETE FROM meta")
