"""Aufbereitung der Bright-Sky-Stundenwerte für Stundenleiste und Tagesliste."""
from __future__ import annotations

from datetime import datetime, timedelta

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

PRECIP_ICONS = ("thunderstorm", "hail", "snow", "sleet", "rain")


def _ts(r: dict, tz) -> datetime:
    return datetime.fromisoformat(r["timestamp"]).astimezone(tz)


def hourly_strip(rows: list[dict], now: datetime, tz, slots: int = 8, step: int = 3) -> list[dict]:
    """'Jetzt' und danach alle `step` Stunden (auf volle Stunden ausgerichtet)."""
    by_hour = {}
    for r in rows:
        t = _ts(r, tz)
        by_hour[t.replace(minute=0, second=0, microsecond=0)] = r
    cur = now.replace(minute=0, second=0, microsecond=0)
    targets = [cur]
    nxt = cur + timedelta(hours=1)
    while nxt.hour % step:
        nxt += timedelta(hours=1)
    while len(targets) < slots:
        targets.append(nxt)
        nxt += timedelta(hours=step)
    out = []
    for i, t in enumerate(targets):
        r = by_hour.get(t)
        if not r:
            continue
        pop = r.get("precipitation_probability")
        out.append({
            "label": "Jetzt" if i == 0 else f"{t.hour:02d}",
            "temp": r.get("temperature"),
            "icon": r.get("icon") or "cloudy",
            "pop": pop if pop is not None and pop >= 20 else None,
        })
    return out


def _day_icon(hours: list[dict]) -> str:
    day = [h for h in hours if 8 <= h["_t"].hour <= 20] or hours
    icons = [h.get("icon") or "" for h in day]
    precip = sum(h.get("precipitation") or 0 for h in day)
    if "thunderstorm" in icons:
        return "thunderstorm"
    if precip >= 1.0:
        for k in ("snow", "sleet", "hail", "rain"):
            if icons.count(k) >= 2:
                return k
        return "rain"
    clouds = [h["cloud_cover"] for h in day if h.get("cloud_cover") is not None]
    if "fog" in icons and icons.count("fog") >= len(icons) / 2:
        return "fog"
    if not clouds:
        return "cloudy"
    cc = sum(clouds) / len(clouds)
    if cc < 30:
        return "clear-day"
    if cc < 75:
        return "partly-cloudy-day"
    return "cloudy"


def days(rows: list[dict], now: datetime, tz, n: int = 3) -> list[dict]:
    groups: dict = {}
    for r in rows:
        t = _ts(r, tz)
        groups.setdefault(t.date(), []).append(dict(r, _t=t))
    out = []
    for i in range(n):
        d = (now + timedelta(days=i)).date()
        hs = groups.get(d) or []
        temps = [h["temperature"] for h in hs if h.get("temperature") is not None]
        if len(temps) < 6:
            continue
        pops = [h["precipitation_probability"] for h in hs if h.get("precipitation_probability") is not None]
        pop = max(pops) if pops else None
        out.append({
            "name": "Heute" if i == 0 else WEEKDAYS[d.weekday()],
            "date": d.isoformat(),
            "min": min(temps),
            "max": max(temps),
            "icon": _day_icon(hs),
            "pop": pop if pop is not None and pop >= 20 else None,
        })
    return out


def today_max(rows: list[dict], now: datetime, tz) -> float | None:
    temps = [r["temperature"] for r in rows if r.get("temperature") is not None and _ts(r, tz).date() == now.date()]
    return max(temps) if temps else None


def today_min(rows: list[dict], now: datetime, tz) -> float | None:
    temps = [r["temperature"] for r in rows if r.get("temperature") is not None and _ts(r, tz).date() == now.date()]
    return min(temps) if temps else None
