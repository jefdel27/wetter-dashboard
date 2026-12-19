"""Home Assistant REST-API: Sensorwerte abfragen und speichern."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import httpx

from . import config, db

log = logging.getLogger(__name__)

status = {"ok": None, "error": None, "checked": None}


def _parse_ts(s: str | None) -> int:
    if not s:
        return int(time.time())
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return int(time.time())


def _entities(settings) -> list[tuple[str, str, str]]:
    out = []
    for s in settings["sensors"]:
        if s.get("temperature_entity"):
            out.append((s["id"], "t", s["temperature_entity"]))
        if s.get("humidity_entity"):
            out.append((s["id"], "h", s["humidity_entity"]))
    return out


def _client(settings) -> httpx.AsyncClient:
    token = config.ha_token(settings)
    return httpx.AsyncClient(
        base_url=settings["homeassistant"]["url"],
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
    )


async def poll(settings) -> None:
    """Liest den aktuellen Zustand aller konfigurierten Entitäten."""
    status["checked"] = int(time.time())
    if not config.ha_token(settings):
        status.update(ok=False, error="Kein Home-Assistant-Token hinterlegt")
        return
    errors = []
    async with _client(settings) as c:
        for sensor_id, kind, entity in _entities(settings):
            try:
                r = await c.get(f"/api/states/{entity}")
                r.raise_for_status()
                js = r.json()
                val = float(js["state"])
            except (httpx.HTTPError, KeyError, ValueError) as e:
                errors.append(f"{entity}: {e.__class__.__name__}")
                continue
            # last_reported (neuere HA-Versionen) bzw. last_updated = letzter Sensor-Bericht, für "veraltet".
            db.add_reading(sensor_id, kind, _parse_ts(js.get("last_reported") or js.get("last_updated")), val)
            db.set_meta(f"seen_{sensor_id}_{kind}", str(int(time.time())))
    status.update(ok=not errors, error="; ".join(errors) or None)
    if errors:
        log.warning("Home Assistant: %s", status["error"])


async def backfill(settings, hours: int = 36) -> None:
    """Holt beim Start die Verlaufsdaten der letzten Stunden (für Trend und Tagesmittel)."""
    ents = _entities(settings)
    if not ents or not config.ha_token(settings):
        return
    start = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    by_entity = {e: (sid, kind) for sid, kind, e in ents}
    try:
        async with _client(settings) as c:
            r = await c.get(
                f"/api/history/period/{start}",
                params={
                    "filter_entity_id": ",".join(by_entity),
                    "minimal_response": "",
                    "no_attributes": "",
                },
            )
            r.raise_for_status()
            series = r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Home-Assistant-Verlauf nicht geladen: %s", e)
        return
    n = 0
    for lst in series:
        if not lst:
            continue
        entity = lst[0].get("entity_id")
        if entity not in by_entity:
            continue
        sid, kind = by_entity[entity]
        for st in lst:
            try:
                v = float(st["state"])
            except (KeyError, ValueError, TypeError):
                continue
            db.add_reading(sid, kind, _parse_ts(st.get("last_changed") or st.get("last_updated")), v)
            n += 1
    log.info("Home-Assistant-Verlauf: %d Werte übernommen", n)
