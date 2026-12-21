"""Wetter-Dashboard Backend (FastAPI)."""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from . import analysis, astro, brightsky, config, db, dwd, facts, flights, forecast, homeassistant, radar, sensors
from . import warnings_engine

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("wetter")

STATIC = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))
VERSION = os.environ.get("APP_VERSION", "dev")
DEMO = os.environ.get("DEMO", "").strip().lower() in ("1", "true", "ja", "yes", "on")
dwd_status = {"ok": None, "error": None, "running": False}


def tz() -> ZoneInfo:
    return ZoneInfo(config.TZ)


# ------------------------------------------------------------------ Hintergrundaufgaben

async def ha_loop():
    s = config.load()
    await homeassistant.backfill(s)
    while True:
        try:
            await homeassistant.poll(config.load())
        except Exception as e:
            log.exception("HA-Abfrage fehlgeschlagen: %s", e)
            homeassistant.status.update(ok=False, error=str(e))
        await asyncio.sleep(60)


async def run_dwd(full: bool | None = None):
    if dwd_status["running"]:
        return
    station = config.load()["dwd_station_id"]
    dwd_status["running"] = True
    try:
        await dwd.update(station, full=dwd.needs_full_import(station) if full is None else full)
        dwd_status.update(ok=True, error=None)
    except Exception as e:
        log.exception("DWD-Import fehlgeschlagen")
        dwd_status.update(ok=False, error=f"{e.__class__.__name__}: {e}")
    finally:
        dwd_status["running"] = False


async def dwd_loop():
    await run_dwd()
    while True:
        now = datetime.now(tz())
        nxt = now.replace(hour=3, minute=30, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        # Stündlich prüfen: neue Station in den Einstellungen? Sonst bis 3:30 warten.
        await asyncio.sleep(min(3600, (nxt - now).total_seconds()))
        station = config.load()["dwd_station_id"]
        if dwd.needs_full_import(station) or datetime.now(tz()) >= nxt:
            await run_dwd()
            db.prune_readings()


async def warn_loop():
    while True:
        await asyncio.sleep(300)
        try:
            s = config.load()
            await warnings_engine.notify_new(await current_warnings(s, datetime.now(tz())))
        except Exception as e:
            log.warning("Warnungsprüfung fehlgeschlagen: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    if DEMO:
        from . import demo
        demo.enable()
        log.warning("DEMO-Modus: es werden erfundene Daten angezeigt")
    elif db.get_meta("demo_data"):
        # Nach dem Demo-Modus die erfundenen Werte entfernen, damit echte Daten geladen werden.
        db.clear_all()
        log.warning("Demo-Daten entfernt, echte Daten werden jetzt geladen")
    log.info("Start: Version %s, Demo-Modus %s", VERSION, "AN" if DEMO else "aus")
    tasks = [asyncio.create_task(f()) for f in (ha_loop, dwd_loop, warn_loop)]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Wetter-Dashboard", lifespan=lifespan)
basic = HTTPBasic(auto_error=False)


def require_admin(creds: HTTPBasicCredentials | None = Depends(basic)):
    pw = os.environ.get("SETTINGS_PASSWORD")
    if not pw:
        return
    if not creds or not secrets.compare_digest(creds.password.encode(), pw.encode()):
        raise HTTPException(401, "Passwort erforderlich", headers={"WWW-Authenticate": 'Basic realm="Wetter"'})


# ------------------------------------------------------------------ Bausteine

async def current_warnings(s: dict, now: datetime, sens: list[dict] | None = None) -> list[dict]:
    sens = sens if sens is not None else sensors.state(s)
    alerts = []
    if s["warnings"].get("dwd_alerts", True):
        try:
            alerts = await brightsky.alerts(s["location"]["lat"], s["location"]["lon"], config.TZ)
        except Exception as e:
            log.warning("DWD-Warnungen nicht verfügbar: %s", e)
    return warnings_engine.build(s, sens, alerts, now, sensors.since_above)


def night_state(s: dict, now: datetime, rise, sset) -> dict:
    n = s["night"]
    active = False
    if n["mode"] == "sun" and rise and sset:
        active = now < rise or now > sset
    elif n["mode"] == "fixed":
        f = now.replace(hour=int(n["from"][:2]), minute=int(n["from"][3:]), second=0, microsecond=0)
        t = now.replace(hour=int(n["to"][:2]), minute=int(n["to"][3:]), second=0, microsecond=0)
        active = (now >= f or now < t) if f > t else (f <= now < t)
    return {"active": active, "dim": n["dim"], "mode": n["mode"]}


async def fact_for(s: dict, now: datetime, fc_rows: list[dict]) -> dict | None:
    station = s["dwd_station_id"]
    today = now.date()
    rows = db.daily_same_day(station, today.strftime("%m-%d"))
    if not rows:
        return None
    yd = today - timedelta(days=1)
    y_rows = db.daily_same_day(station, yd.strftime("%m-%d"))
    # Letzte gut 13 Monate bis gestern; die jüngsten Tage fehlen beim DWD oft noch
    # und werden mit stündlichen Bright-Sky-Messwerten ergänzt.
    recent = {k: dict(v) for k, v in db.daily_range(station, (yd - timedelta(days=400)).isoformat(), yd.isoformat()).items()}
    gaps = [yd - timedelta(days=i) for i in range(10)
            if (yd - timedelta(days=i)).isoformat() not in recent
            or recent[(yd - timedelta(days=i)).isoformat()].get("txk") is None]
    if gaps:
        try:
            obs = await brightsky.daily_observations(s["location"]["lat"], s["location"]["lon"], gaps, config.TZ, until=now)
            for k, v in obs.items():
                cur = recent.setdefault(k, {"date": k})
                for col in ("tmk", "txk", "tnk", "rsk", "sdk"):
                    if cur.get(col) is None and v.get(col) is not None:
                        cur[col] = v[col]
        except Exception:
            pass
    yesterday = recent.get(yd.isoformat())
    by_year = {int(r["date"][:4]): r for r in rows}
    cands = facts.candidates(
        rows, today,
        forecast_max=forecast.today_max(fc_rows, now, tz()) if fc_rows else None,
        forecast_min=forecast.today_min(fc_rows, now, tz()) if fc_rows else None,
        yesterday=yesterday, yesterday_rows=y_rows, rows_by_year=by_year,
    ) + facts.yesterday_candidates(yd, recent)
    return facts.pick(cands, s["facts"], now, s["display"]["fact_rotate_minutes"])


# ------------------------------------------------------------------ API

@app.get("/api/state")
async def api_state():
    s = config.load()
    zone = tz()
    now = datetime.now(zone)
    lat, lon = s["location"]["lat"], s["location"]["lon"]
    sens = sensors.state(s)

    fc_rows: list[dict] = []
    try:
        fc_rows = await brightsky.hourly(lat, lon, now.date(), now.date() + timedelta(days=3), config.TZ)
    except Exception as e:
        log.warning("Vorhersage nicht verfügbar: %s", e)

    rise, sset = astro.sun_times(now.date(), lat, lon, zone)
    try:
        fact = await fact_for(s, now, fc_rows)
    except Exception as e:
        log.warning("Wetterfakt fehlgeschlagen: %s", e)
        fact = None
    warns = await current_warnings(s, now, sens)

    return {
        "now": now.isoformat(),
        "location": s["location"],
        "sensors": sens,
        "hours": forecast.hourly_strip(fc_rows, now, zone) if fc_rows else [],
        "days": forecast.days(fc_rows, now, zone) if fc_rows else [],
        "sun": {"rise": rise.strftime("%H:%M") if rise else None, "set": sset.strftime("%H:%M") if sset else None},
        "warnings": warns,
        "fact": fact,
        "night": night_state(s, now, rise, sset),
        "display": s["display"],
        "pages": s["pages"],
        "status": {
            "homeassistant": homeassistant.status,
            "brightsky": brightsky.status,
            "dwd": dict(dwd_status, updated=db.get_meta(f"dwd_updated_{s['dwd_station_id']}")),
            "forecast_ok": bool(fc_rows),
            "flights": flights.status,
        },
        "version": VERSION,
        "demo": DEMO,
    }


_analysis_cache: dict = {"key": None, "time": 0, "data": None}


@app.get("/api/analysis")
async def api_analysis():
    s = config.load()
    zone = tz()
    now = datetime.now(zone)
    station = s["dwd_station_id"]
    key = (station, now.date().isoformat(), db.get_meta(f"dwd_updated_{station}"))
    c = _analysis_cache
    if c["key"] == key and time.time() - c["time"] < 1800:
        return c["data"]
    today = now.date()
    fill = {}
    missing = analysis.missing_days(station, today)
    if missing:
        try:
            fill = await brightsky.daily_observations(s["location"]["lat"], s["location"]["lon"], missing, config.TZ, until=now)
        except Exception as e:
            log.warning("Lücken nicht füllbar: %s", e)
    outdoor = next((x for x in s["sensors"] if x["role"] == "outdoor"), None)
    today_temp = None
    if outdoor:
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_temp = sensors.day_mean(outdoor["id"], midnight, midnight + timedelta(days=1))
    series = analysis.current_period(station, today, fill, today_temp)
    data = {"last30": analysis.last30(series), "compare": analysis.compare(station, today, series),
            "station": station, "dwd_range": db.daily_bounds(station)}
    c.update(key=key, time=time.time(), data=data)
    return data


@app.get("/api/radar")
async def api_radar():
    s = config.load()
    try:
        return await radar.meta(s, tz())
    except Exception as e:
        log.warning("Radar nicht verfügbar: %s", e)
        raise HTTPException(503, "Radar nicht verfügbar")


@app.get("/api/radar/basemap.png")
async def api_basemap():
    s = config.load()
    try:
        data = await radar.basemap(s["location"]["lat"], s["location"]["lon"])
    except Exception as e:
        log.warning("Karte nicht verfügbar: %s", e)
        raise HTTPException(503, "Karte nicht verfügbar")
    return Response(data, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/radar/frame/{key}.png")
async def api_frame(key: str):
    data = radar.frame(key)
    if data is None:
        raise HTTPException(404)
    return Response(data, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/flights")
async def api_flights():
    s = config.load()
    try:
        return await flights.state(s)
    except Exception as e:
        log.warning("Flugdaten nicht verfügbar: %s", e)
        raise HTTPException(503, "Flugdaten nicht verfügbar")


@app.get("/api/flights/basemap.png")
async def api_flights_basemap():
    s = config.load()
    try:
        data = await flights.basemap(s["location"]["lat"], s["location"]["lon"], float(s["flights"]["radius_km"]))
    except Exception as e:
        log.warning("Flugkarte nicht verfügbar: %s", e)
        raise HTTPException(503, "Karte nicht verfügbar")
    return Response(data, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/settings")
async def api_settings_get(_=Depends(require_admin)):
    return {"settings": config.public(config.load()), "fact_types": config.FACT_TYPES, "pages": config.PAGES}


@app.put("/api/settings")
async def api_settings_put(request: Request, _=Depends(require_admin)):
    body = await request.json()
    old = config.load()
    try:
        new = config.save(body)
    except config.SettingsError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _analysis_cache["key"] = None
    if (old["location"]["lat"], old["location"]["lon"]) != (new["location"]["lat"], new["location"]["lon"]):
        radar._meta = None
    if old["dwd_station_id"] != new["dwd_station_id"]:
        asyncio.create_task(run_dwd())
    if old["sensors"] != new["sensors"] or old["homeassistant"] != new["homeassistant"]:
        asyncio.create_task(homeassistant.poll(new))
    return {"settings": config.public(new)}


@app.post("/api/ha/entities")
async def api_ha_entities(request: Request, _=Depends(require_admin)):
    """Verbindung testen und passende Sensoren auflisten (für die Einstellungsseite)."""
    body = await request.json() if (await request.body()) else {}
    s = config.load()
    url = (body.get("url") or s["homeassistant"]["url"]).rstrip("/")
    token = body.get("token") or config.ha_token(s)
    if not token:
        return JSONResponse({"error": "Kein Token"}, status_code=400)
    try:
        async with httpx.AsyncClient(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=15) as c:
            r = await c.get("/api/states")
            r.raise_for_status()
            states = r.json()
    except httpx.HTTPStatusError as e:
        return JSONResponse({"error": f"Home Assistant antwortet mit {e.response.status_code}"}, status_code=502)
    except (httpx.HTTPError, ValueError) as e:
        return JSONResponse({"error": f"Keine Verbindung: {e.__class__.__name__}"}, status_code=502)
    out = []
    for st in states:
        dc = (st.get("attributes") or {}).get("device_class")
        if st.get("entity_id", "").startswith("sensor.") and dc in ("temperature", "humidity"):
            out.append({"entity_id": st["entity_id"], "device_class": dc, "state": st.get("state"),
                        "name": (st.get("attributes") or {}).get("friendly_name", st["entity_id"])})
    out.sort(key=lambda x: (x["device_class"], x["name"]))
    return {"entities": out}


@app.post("/api/dwd/reload")
async def api_dwd_reload(_=Depends(require_admin)):
    asyncio.create_task(run_dwd(full=True))
    return {"started": True}


@app.get("/api/health")
async def api_health():
    return {"ok": True, "version": VERSION}


# ------------------------------------------------------------------ Frontend

@app.get("/einstellungen")
async def settings_page(_=Depends(require_admin)):
    return FileResponse(STATIC / "settings.html", headers={"Cache-Control": "no-cache"})


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
