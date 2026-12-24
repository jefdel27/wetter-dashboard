import base64
import io
import json
import math
import zipfile
import zlib
from array import array
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

TZ = ZoneInfo("Europe/Berlin")


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "_cache", None)
    db.init(tmp_path / "test.sqlite3")
    yield tmp_path


def make_product(rows):
    head = "STATIONS_ID;MESS_DATUM;QN_3;  FX;  FM;QN_4; RSK;RSKF; SDK;SHK_TAG;  NM; VPM;  PM; TMK; UPM; TXK; TNK; TGK;eor"
    lines = [head]
    for d, tmk, txk, tnk, rsk, sdk, shk, fx in rows:
        f = lambda v: "-999" if v is None else f"{v:.1f}"
        lines.append(f"        691;{d:%Y%m%d};   10;{f(fx)};  -999;    3;{f(rsk)};   6;{f(sdk)};{f(shk)};  -999;  -999;  -999;{f(tmk)};  -999;{f(txk)};{f(tnk)};  -999;eor")
    return "\n".join(lines)


def seed_history(station="00691", first_year=1900, last=date(2026, 12, 18), skip_years=()):
    """Synthetische Tageswerte: Temperatur folgt dem Jahresgang."""
    from app import db
    rows = []
    d = date(first_year, 1, 1)
    while d <= last:
        if d.year not in skip_years:
            doy = d.timetuple().tm_yday
            base = 9 - 9 * math.cos(2 * math.pi * (doy - 20) / 365)
            wobble = ((d.year * 37 + doy * 13) % 11 - 5) * 0.6
            t = base + wobble
            rows.append({"date": d.isoformat(), "tmk": round(t, 1), "txk": round(t + 4, 1), "tnk": round(t - 4, 1),
                         "rsk": float((d.year + doy) % 7), "sdk": float((d.year * 3 + doy) % 9),
                         "shk": 0.0 if t > 1 else 5.0, "fx": 10 + (d.year + doy) % 20})
        d += timedelta(days=1)
    db.upsert_daily(station, rows)


def test_dwd_parse_zip():
    from app import dwd
    text = make_product([(date(2026, 12, 1), 3.2, 6.1, 0.4, 1.5, None, 0, 12.3)])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Metadaten_Geographie_00691.txt", "x")
        z.writestr("produkt_klima_tag_20250601_20261218_00691.txt", text.encode("latin-1"))
    rows = dwd.parse_zip(buf.getvalue())
    assert rows == [{"date": "2026-12-01", "tmk": 3.2, "txk": 6.1, "tnk": 0.4, "rsk": 1.5, "sdk": None, "shk": 0.0, "fx": 12.3}]


def test_sun_times_bremen():
    from app import astro
    rise, sset = astro.sun_times(date(2026, 12, 19), 53.05, 8.63, TZ)
    assert rise.strftime("%H:%M") in ("08:34", "08:35", "08:36")
    assert sset.strftime("%H:%M") in ("16:05", "16:06", "16:07", "16:08", "16:09")


def test_settings_validate_and_keep_token(monkeypatch):
    from app import config
    s = config.load()
    s["homeassistant"]["token"] = "geheim"
    config.save(s)
    s2 = config.public(config.load())
    assert s2["homeassistant"]["token"] == "" and s2["homeassistant"]["token_set"]
    config.save(s2)  # leeres Token -> altes bleibt
    assert config.load()["homeassistant"]["token"] == "geheim"
    bad = config.load()
    bad["night"]["from"] = "25:00"
    with pytest.raises(config.SettingsError):
        config.save(bad)


def test_forecast_strip_and_days():
    from app import forecast
    now = datetime(2026, 12, 19, 22, 24, tzinfo=TZ)
    rows = []
    t = now.replace(hour=0, minute=0)
    for i in range(100):
        ts = t + timedelta(hours=i)
        rows.append({"timestamp": ts.isoformat(), "temperature": 2 - i * 0.05, "icon": "cloudy",
                     "precipitation_probability": 40 if i == 30 else 5, "precipitation": 0, "cloud_cover": 90})
    strip = forecast.hourly_strip(rows, now, TZ)
    assert [x["label"] for x in strip] == ["Jetzt", "00", "03", "06", "09", "12", "15", "18"]
    assert strip[0]["pop"] is None and strip[3]["pop"] == 40
    ds = forecast.days(rows, now, TZ)
    assert ds[1]["name"] == "So" and ds[1]["icon"] == "cloudy"


def test_radar_decode_colorize_corners():
    from app import brightsky, radar
    vals = array("H", [0, 1, 50, 400] * 4)
    b64 = base64.b64encode(zlib.compress(vals.tobytes())).decode()
    dec = brightsky.decode_frame(b64)
    assert list(dec) == list(vals)
    rgba = brightsky.colorize(dec)
    assert len(rgba) == 16 * 4 and rgba[0:4] == b"\0\0\0\0" and rgba[12:16] == bytes((255, 69, 58, 245))
    js = {"bbox": [10, 10, 13, 13], "geometry": {"type": "Polygon", "coordinates": [
        [[8.0, 53.5], [9.2, 53.5], [9.2, 52.6], [8.0, 52.6], [8.0, 53.5]]]}}
    assert brightsky.frame_shape(js, 16) == (4, 4)
    c = radar.project_corners(js, 53.05, 8.6)
    assert c["tl"][0] < c["tr"][0] and c["tl"][1] < c["bl"][1]


def test_facts():
    from app import db, facts
    seed_history(last=date(2026, 12, 18))
    today = date(2026, 12, 19)
    rows = db.daily_same_day("00691", "12-19")
    yrows = db.daily_same_day("00691", "12-18")
    by_year = {int(r["date"][:4]): r for r in rows}
    cands = facts.candidates(rows, today, forecast_max=30, forecast_min=1, yesterday={"txk": 40, "tnk": 5},
                             yesterday_rows=yrows, rows_by_year=by_year)
    types = {c["type"] for c in cands}
    assert {"record_warm", "record_cold", "years_ago", "ranking"} <= types
    rank = [c for c in cands if c["type"] == "ranking"]
    assert any("seit 1900" in c["after"] for c in rank)
    warm = next(c for c in cands if c["type"] == "record_warm")
    assert warm["before"].startswith("Der wärmste 19. Dezember war ")
    f = facts.pick(cands, {"ranking": False}, datetime(2026, 12, 19, 10, tzinfo=TZ), 30)
    assert f["type"] != "ranking"


def test_facts_gap_no_seit():
    from app import db, facts
    seed_history(first_year=1950, skip_years=(1970,))
    today = date(2026, 12, 19)
    yrows = db.daily_same_day("00691", "12-18")
    cands = facts.candidates(db.daily_same_day("00691", "12-19"), today, yesterday={"txk": 40},
                             yesterday_rows=yrows, rows_by_year={})
    r = next(c for c in cands if c["type"] == "ranking")
    assert "seit" not in r["after"] and "Messjahren" in r["after"]


def test_analysis():
    from app import analysis
    seed_history(first_year=1920, last=date(2026, 12, 17))
    today = date(2026, 12, 19)
    missing = analysis.missing_days("00691", today)
    assert missing == [date(2026, 12, 18), date(2026, 12, 19)]
    fill = {"2026-12-18": {"tmk": 1.0, "rsk": 2.0, "sdk": 1.0}, "2026-12-19": {"rsk": 0.5, "sdk": 0.0}}
    series = analysis.current_period("00691", today, fill, today_temp=2.5)
    assert len(series) == 30 and series[-1]["t"] == 2.5 and series[-2]["p"] == 2.0
    l30 = analysis.last30(series)
    assert l30["label"] == "20. Nov – 19. Dez" and not l30["p_partial"]
    cmp = analysis.compare("00691", today, series)
    lines = cmp["temp"]["charts"][1]["lines"]
    assert [l["label"] for l in lines] == ["2016", "2001", "1976", "1926", "Ø gesamt"]
    assert cmp["temp"]["kpi"] is not None
    pr = cmp["precip"]
    assert [g["title"] for g in pr["groups"]] == ["", "Letzte 5 Jahre", "Vor 10 Jahren", "Vor 25 Jahren", "Vor 50 Jahren"]
    assert pr["norm"] is not None and pr["kpi"] is not None


def test_warnings():
    from app import config, warnings_engine
    s = config.load()
    now = datetime(2026, 12, 19, 22, 0, tzinfo=TZ)
    sens = [{"id": "innen", "name": "Wohnzimmer", "role": "indoor", "hum": 64.0, "temp": 20.8, "stale": False},
            {"id": "aussen", "name": "Außen", "role": "outdoor", "hum": 87, "temp": -0.4, "stale": False}]
    alerts = [{"id": 1, "severity": "minor", "event_de": "GLÄTTE", "onset": "2026-12-19T21:00:00+01:00",
               "expires": "2026-12-20T10:00:00+01:00", "description_de": "Es tritt leichte Glätte auf."}]
    ws = warnings_engine.build(s, sens, alerts, now, lambda *a: int(now.timestamp()) - 3600)
    titles = [w["title"] for w in ws]
    assert titles == ["Bitte lüften", "Glätte"]  # Frost-Hinweis entfällt, weil DWD Glätte meldet
    assert ws[1]["meta"] == "bis So 10:00" and "Stufe 1 von 4" in ws[1]["sub"]
    ws = warnings_engine.build(s, sens, [], now, lambda *a: None)
    assert [w["title"] for w in ws] == ["Bitte lüften", "Frost"]


def test_sensor_state_and_trend():
    import time as _t
    from app import config, db, sensors
    s = config.load()
    now = int(_t.time())
    for i, v in enumerate([20.0, 20.2, 20.6, 21.0]):
        db.add_reading("innen", "t", now - 5400 + i * 1800, v)
    db.add_reading("innen", "h", now - 60, 55)
    st = {x["id"]: x for x in sensors.state(s, now)}
    assert st["innen"]["temp"] == 21.0 and st["innen"]["temp_trend"] == "up"
    assert not st["innen"]["stale"]
    assert st["aussen"]["stale"] and st["aussen"]["temp"] is None


def test_api_state_offline(monkeypatch):
    """API antwortet auch ohne Internet mit sinnvollen Leerwerten."""
    from fastapi.testclient import TestClient
    from app import brightsky, main

    async def boom(*a, **k):
        raise RuntimeError("offline")

    monkeypatch.setattr(brightsky, "hourly", boom)
    monkeypatch.setattr(brightsky, "alerts", boom)
    seed_history(first_year=1990)
    app = main.app
    app.router.lifespan_context = None  # keine Hintergrundaufgaben im Test
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def noop(_):
        yield

    app.router.lifespan_context = noop
    with TestClient(app) as c:
        js = c.get("/api/state").json()
        assert js["hours"] == [] and js["sun"]["rise"]
        assert js["fact"] is not None and js["fact"]["value"]
        an = c.get("/api/analysis").json()
        assert len(an["last30"]["days"]) == 30
        r = c.put("/api/settings", json=dict(c.get("/api/settings").json()["settings"], stale_minutes=3))
        assert r.status_code == 400


def test_demo_data_removed_after_demo(monkeypatch):
    import asyncio
    from app import db, demo, main
    demo.seed_sensors()
    db.set_meta("demo_data", "1")
    monkeypatch.setattr(main, "DEMO", False)

    async def run():
        async def noop():
            return None
        monkeypatch.setattr(main, "ha_loop", noop)
        monkeypatch.setattr(main, "dwd_loop", noop)
        monkeypatch.setattr(main, "warn_loop", noop)
        async with main.lifespan(main.app):
            pass
    asyncio.run(run())
    assert db.get_meta("demo_data") is None
    assert db.readings("aussen", "t", 0) == []


def test_flights_build():
    import asyncio
    from app import demo, flights
    lat, lon = 53.0506, 8.6317
    acs = asyncio.run(demo.fake_aircraft(lat, lon, 25))
    asyncio.run(demo.fake_routes([]))
    routes = {k: v[1] for k, v in flights._routes.items()}
    planes = flights.build(acs, routes, lat, lon, 25)
    assert planes and all(p["dist_km"] <= 25 for p in planes)
    assert "DLH1AB" not in [p["callsign"] for p in planes]  # am Boden
    assert [p["dist_km"] for p in planes] == sorted(p["dist_km"] for p in planes)
    lh = next(p for p in planes if p["callsign"] == "DLH359")
    assert lh["flight"] == "LH 359" and lh["airline"] == "Lufthansa" and lh["type"] == "CRJ900"
    assert lh["codes"] == "BRE → FRA" and lh["cities"] == "Bremen – Frankfurt" and lh["vs"] == 1
    assert lh["alt_m"] == 1400
    pv = next(p for p in planes if p["callsign"] == "DEKMB")
    assert pv["flight"] == "D-EKMB" and pv["airline"] == "Privat" and pv["codes"] == "–"
    # Projektion: Ort liegt in der Kartenmitte, 25 km = 190 px
    x, y = flights.project(lat, lon, flights.zoom_for(lat, 25), lat, lon + 25 / (111.32 * math.cos(math.radians(lat))))
    assert abs(x - (344 + 190)) < 3 and abs(y - 210) < 1


def test_settings_migration_adds_flights(tmp_data):
    import json as _json
    from app import config
    (tmp_data / "settings.json").write_text(_json.dumps({"pages": ["start", "radar"]}))
    config._cache = None
    s = config.load()
    assert s["pages"][:2] == ["flights", "start"] and s["flights"]["radius_km"] == 25


def test_routes_fallback_adsbdb(monkeypatch):
    import asyncio
    from app import flights
    flights._routes.clear()

    async def routeset(c, todo):  # adsb.lol kennt nur DLH359, EXS69E unplausibel
        return {"DLH359": {"plausible": 1, "_airports": [{"iata": "BRE", "location": "Bremen", "lat": 53.047, "lon": 8.787},
                                                         {"iata": "FRA", "location": "Frankfurt", "lat": 50.033, "lon": 8.571}]},
                "EXS69E": {"plausible": 0, "_airports": [{"iata": "X"}, {"iata": "Y"}]}}

    calls = []

    async def adsbdb(c, cs):
        calls.append(cs)
        js = {"response": {"flightroute": {"origin": {"iata_code": "HAM", "municipality": "Hamburg", "latitude": 53.63, "longitude": 9.988},
                                           "destination": {"iata_code": "TFS", "municipality": "Teneriffa", "latitude": 28.04, "longitude": -16.57}}}}
        return flights._from_adsbdb(js) if cs == "EXS69E" else None

    monkeypatch.setattr(flights, "_routeset", routeset)
    monkeypatch.setattr(flights, "_adsbdb", adsbdb)
    planes = [{"callsign": c, "lat": 53, "lon": 8.6, "track": 200} for c in ("DLH359", "EXS69E", "CFG9KP")]
    asyncio.run(flights.fetch_routes(planes))
    assert sorted(calls) == ["CFG9KP", "EXS69E"]
    assert flights.route_label(flights._routes["DLH359"][1]) == ("BRE → FRA", "Bremen – Frankfurt")
    assert flights.route_label(flights._routes["EXS69E"][1]) == ("HAM → TFS", "Hamburg – Teneriffa")
    assert flights._routes["CFG9KP"][1] is None


def test_yesterday_facts():
    from app import facts
    yd = date(2026, 12, 20)
    recent = {}
    for i in range(1, 120):
        d = yd - timedelta(days=i)
        recent[d.isoformat()] = {"txk": 6.0, "tmk": 3.0, "rsk": 0.0 if i < 10 else 2.0, "sdk": 1.0}
    recent[date(2026, 10, 4).isoformat()]["txk"] = 15.0        # letzter so warmer Tag
    recent[date(2026, 10, 29).isoformat()]["rsk"] = 13.0       # 52 Tage vorher mehr Regen
    recent[yd.isoformat()] = {"txk": 14.2, "tmk": 9.0, "rsk": 12.4, "sdk": 0.5}
    texts = [c["before"] + c["value"] + c["after"] for c in facts.yesterday_candidates(yd, recent)]
    assert "Gestern war mit bis zu 14,2 °C der wärmste Tag seit dem 4. Oktober." in texts
    assert "So viel wie gestern hat es seit 52 Tagen nicht geregnet: 12,4 Liter pro Quadratmeter." in texts
    assert not any("kälteste" in t or "sonnig" in t for t in texts)

    # Trockenphase: gestern kein Regen, 9 Tage am Stück
    recent[yd.isoformat()] = {"txk": 5.0, "tmk": 3.0, "rsk": 0.0, "sdk": 0.0}
    texts = [c["before"] + c["value"] + c["after"] for c in facts.yesterday_candidates(yd, recent)]
    assert "Bis gestern hat es 10 Tage lang nicht geregnet." in texts

    # Datenlücke: keine "seit"-Behauptung
    del recent[date(2026, 11, 15).isoformat()]
    recent[yd.isoformat()] = {"txk": 14.2, "tmk": 9.0, "rsk": 0.5, "sdk": 0.5}
    texts = [c["before"] + c["value"] + c["after"] for c in facts.yesterday_candidates(yd, recent)]
    assert not any("wärmste" in t for t in texts)



def test_route_fits_rejects_wrong_routes():
    from app import flights
    ltn_dub = {"_airports": [{"iata": "LTN", "lat": 51.875, "lon": -0.368}, {"iata": "DUB", "lat": 53.421, "lon": -6.27}]}
    assert not flights.route_fits(ltn_dub, 53.15, 8.2, 250)            # bei Oldenburg: weit weg von der Strecke
    cph_cdg = {"_airports": [{"iata": "CPH", "lat": 55.618, "lon": 12.656}, {"iata": "CDG", "lat": 49.01, "lon": 2.548}]}
    assert flights.route_fits(cph_cdg, 53.15, 8.75, 232)               # liegt auf der Strecke, fliegt Richtung Paris
    assert not flights.route_fits(cph_cdg, 53.15, 8.75, 52)            # falsche Richtung (alte Strecke, Rückflug)
    assert not flights.route_fits({"_airports": [{"iata": "A"}, {"iata": "B"}]}, 53, 8, 0)  # ohne Koordinaten
