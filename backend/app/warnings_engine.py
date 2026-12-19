"""Hinweise und Warnungen: eigene Regeln (Luftfeuchte, Frost) + amtliche DWD-Warnungen.

Jede Warnung hat eine stabile `id`. Neue Warnungen werden an registrierte
Benachrichtiger gemeldet (z. B. später Home-Assistant-Notify fürs Handy).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Awaitable, Callable

log = logging.getLogger(__name__)

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
DWD_LEVELS = {"minor": 1, "moderate": 2, "severe": 3, "extreme": 4}
DWD_COLORS = {1: "#FFD60A", 2: "#FF9F0A", 3: "#FF453A", 4: "#BF5AF2"}
ORANGE = "#FF9F0A"
BLUE = "#64D2FF"

Notifier = Callable[[dict], Awaitable[None]]
_notifiers: list[Notifier] = []
_known: set[str] = set()


def register_notifier(fn: Notifier) -> None:
    _notifiers.append(fn)


def _de(v: float, d: int = 0) -> str:
    s = f"{v:.{d}f}"
    if s.startswith("-") and float(s) == 0:
        s = s[1:]  # kein "−0"
    return s.replace(".", ",").replace("-", "−")


def _hm(ts: datetime) -> str:
    return ts.strftime("%H:%M")


def _when(ts: datetime, now: datetime) -> str:
    if ts.date() == now.date():
        return _hm(ts)
    return f"{WEEKDAYS[ts.weekday()]} {_hm(ts)}"


def _short_event(a: dict) -> str:
    ev = (a.get("event_de") or a.get("headline_de") or "Wetterwarnung").strip()
    for prefix in ("Amtliche Warnung vor ", "Amtliche Unwetterwarnung vor ", "Amtliche Extremunwetterwarnung vor "):
        if ev.startswith(prefix):
            ev = ev[len(prefix):]
    words = ev.lower()
    if "glätte" in words or "glatteis" in words:
        return "Glatteis" if "glatteis" in words else "Glätte"
    return ev[:1].upper() + ev[1:].lower() if ev.isupper() else ev


def build(settings: dict, sensors: list[dict], dwd_alerts: list[dict], now: datetime, since_fn) -> list[dict]:
    w = settings["warnings"]
    out: list[dict] = []
    tz = now.tzinfo

    for s in sensors:
        if s["role"] != "indoor" or s.get("hum") is None or s.get("stale"):
            continue
        hum = s["hum"]
        if hum > w["humidity_max"]:
            since = since_fn(s["id"], "h", w["humidity_max"], False)
            st = f" · seit {_hm(datetime.fromtimestamp(since, tz))}" if since else ""
            out.append({
                "id": f"hum_high_{s['id']}", "icon": "drop", "color": ORANGE, "level": 2,
                "title": "Bitte lüften", "meta": f"{_de(hum)} %{st}",
                "sub": f"{s['name']}{st}",
                "detail": f"Die Luftfeuchte liegt bei {_de(hum)} %, dein Grenzwert bei {_de(w['humidity_max'])} %. "
                          "Am besten 5 bis 10 Minuten stoßlüften.",
                "sensor": s["id"],
            })
        elif hum < w["humidity_min"]:
            since = since_fn(s["id"], "h", w["humidity_min"], True)
            st = f" · seit {_hm(datetime.fromtimestamp(since, tz))}" if since else ""
            out.append({
                "id": f"hum_low_{s['id']}", "icon": "drop", "color": BLUE, "level": 1,
                "title": "Luft sehr trocken", "meta": f"{_de(hum)} %{st}",
                "sub": f"{s['name']}{st}",
                "detail": f"Die Luftfeuchte liegt bei {_de(hum)} %, dein Grenzwert bei {_de(w['humidity_min'])} %.",
                "sensor": s["id"],
            })

    dwd = []
    if w.get("dwd_alerts", True):
        for a in dwd_alerts:
            lvl = DWD_LEVELS.get((a.get("severity") or "").lower(), 1)
            if lvl < w.get("dwd_min_level", 1):
                continue
            try:
                onset = datetime.fromisoformat(a.get("onset") or a["effective"]).astimezone(tz)
                expires = datetime.fromisoformat(a["expires"]).astimezone(tz) if a.get("expires") else None
            except (KeyError, ValueError, TypeError):
                continue
            if expires and expires < now:
                continue
            title = _short_event(a)
            if onset > now:
                meta = f"ab {_when(onset, now)}"
            else:
                meta = f"bis {_when(expires, now)}" if expires else "aktiv"
            span = f"{_when(onset, now)} bis {_when(expires, now)}" if expires else f"ab {_when(onset, now)}"
            detail = (a.get("description_de") or a.get("headline_de") or "").strip()
            if a.get("instruction_de"):
                detail += "\n\n" + a["instruction_de"].strip()
            dwd.append({
                "id": f"dwd_{a.get('alert_id') or a.get('id')}", "icon": "triangle",
                "color": DWD_COLORS[lvl], "level": lvl, "title": title, "meta": meta,
                "sub": f"Amtliche DWD-Warnung · Stufe {lvl} von 4 · {span}",
                "detail": detail, "dwd": True,
            })
    dwd.sort(key=lambda x: -x["level"])
    out.extend(dwd)

    has_ice = any(x["title"] in ("Glätte", "Glatteis") or "frost" in x["title"].lower() for x in dwd)
    outdoor = next((s for s in sensors if s["role"] == "outdoor" and s.get("temp") is not None and not s.get("stale")), None)
    if w.get("frost_enabled") and outdoor and not has_ice and outdoor["temp"] <= w["frost_temp"]:
        out.append({
            "id": "frost", "icon": "triangle", "color": BLUE, "level": 1,
            "title": "Frost", "meta": f"{_de(outdoor['temp'], 1)} °C",
            "sub": f"{outdoor['name']} · eigener Hinweis, keine amtliche Warnung",
            "detail": f"Draußen sind es {_de(outdoor['temp'], 1)} °C. Auf Wegen und Straßen kann es glatt sein.",
        })
    return out


async def notify_new(warnings: list[dict]) -> None:
    """Ruft Benachrichtiger nur für neu aufgetretene Warnungen auf."""
    global _known
    ids = {x["id"] for x in warnings}
    new = [x for x in warnings if x["id"] not in _known]
    _known = ids
    for wn in new:
        for fn in _notifiers:
            try:
                await fn(wn)
            except Exception as e:  # ein defekter Benachrichtiger darf nichts blockieren
                log.warning("Benachrichtigung fehlgeschlagen: %s", e)
