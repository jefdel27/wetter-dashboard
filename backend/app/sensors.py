"""Aktueller Sensorzustand mit Trend und Veraltet-Erkennung."""
from __future__ import annotations

import time
from datetime import datetime

from . import db

TREND_THRESHOLDS = {"t": 0.3, "h": 2.0}


def _latest(series: list[tuple[int, float]]):
    return series[-1] if series else None


def trend(series: list[tuple[int, float]], kind: str, now: int) -> str | None:
    """'up', 'down' oder 'flat' im Vergleich zum Wert vor etwa einer Stunde."""
    if not series:
        return None
    cur = series[-1][1]
    past = [v for ts, v in series if ts <= now - 3600]
    if not past:
        return None
    diff = cur - past[-1]
    th = TREND_THRESHOLDS[kind]
    if diff >= th:
        return "up"
    if diff <= -th:
        return "down"
    return "flat"


def state(settings: dict, now: int | None = None) -> list[dict]:
    now = now or int(time.time())
    stale_s = settings["stale_minutes"] * 60
    out = []
    for s in settings["sensors"]:
        item = {"id": s["id"], "name": s["name"], "role": s["role"]}
        newest = 0
        for kind, key in (("t", "temp"), ("h", "hum")):
            if not s.get("temperature_entity" if kind == "t" else "humidity_entity"):
                item[key] = None
                continue
            series = db.readings(s["id"], kind, now - 3 * 3600)
            last = _latest(series)
            if last is None:
                # Wert seit Stunden unverändert? Dann den letzten bekannten nehmen.
                older = db.readings(s["id"], kind, now - 14 * 86400)
                last = _latest(older)
            item[key] = round(last[1], 1) if last else None
            item[key + "_trend"] = trend(series, kind, now)
            # "Zuletzt gesehen": letzte erfolgreiche Abfrage mit Sensorbericht.
            reported = last[0] if last else 0
            newest = max(newest, reported)
        item["updated"] = newest or None
        item["stale"] = (not newest) or (now - newest > stale_s)
        out.append(item)
    return out


def day_mean(sensor_id: str, day_start: datetime, day_end: datetime) -> float | None:
    """Zeitgewichtetes Tagesmittel aus den gespeicherten Messwerten."""
    a, b = int(day_start.timestamp()), int(day_end.timestamp())
    series = db.readings(sensor_id, "t", a - 6 * 3600, b)
    if not series:
        return None
    before = [p for p in series if p[0] <= a]
    pts = ([(a, before[-1][1])] if before else []) + [p for p in series if a < p[0] <= b]
    if len(pts) < 2:
        return pts[0][1] if pts else None
    total = 0.0
    dur = 0
    for (t0, v0), (t1, _) in zip(pts, pts[1:]):
        total += v0 * (t1 - t0)
        dur += t1 - t0
    end = min(b, int(time.time()))
    if end > pts[-1][0]:
        total += pts[-1][1] * (end - pts[-1][0])
        dur += end - pts[-1][0]
    covered = dur / max(1, end - a)
    if covered < 0.25 or dur <= 0:
        return None
    return total / dur


def since_above(sensor_id: str, kind: str, threshold: float, below: bool = False, now: int | None = None) -> int | None:
    """Seit wann liegt der Wert durchgehend über (bzw. unter) der Schwelle?"""
    now = now or int(time.time())
    series = db.readings(sensor_id, kind, now - 86400 * 2)
    if not series:
        return None
    start = None
    for ts, v in reversed(series):
        ok = v < threshold if below else v > threshold
        if not ok:
            break
        start = ts
    return start
