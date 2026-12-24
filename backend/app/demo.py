"""Demo-Modus (DEMO=1): erfundene Daten für Sensoren, Vorhersage, Warnungen,
Radar und DWD-Historie. Zum Ausprobieren auf dem iPad, bevor Home Assistant
und Internetzugang eingerichtet sind."""
from __future__ import annotations

import base64
import math
import random
import time
import zlib
from array import array
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import brightsky, db, dwd, flights, homeassistant

STATION = "00691"


def _temp(d: date, year_seed: int) -> float:
    doy = d.timetuple().tm_yday
    rnd = random.Random(d.toordinal() * 7 + year_seed)
    return 9.5 - 8.5 * math.cos(2 * math.pi * (doy - 20) / 365) + rnd.gauss(0, 3.2)


def seed_history() -> None:
    if db.daily_count(STATION) > 1000:
        return
    rows = []
    d = date(1890, 1, 1)
    end = date.today() - timedelta(days=2)
    while d <= end:
        rnd = random.Random(d.toordinal())
        t = _temp(d, 0) + (d.year - 1950) * 0.015
        rain = max(0.0, rnd.gauss(0, 5)) if rnd.random() < 0.55 else 0.0
        doy = d.timetuple().tm_yday
        sun_max = 8 + 8 * -math.cos(2 * math.pi * (doy - 10) / 365)
        sun = None if d.year < 1950 else round(max(0.0, min(sun_max, rnd.uniform(0, sun_max) - rain * 0.3)), 1)
        rows.append({
            "date": d.isoformat(), "tmk": round(t, 1), "txk": round(t + rnd.uniform(2, 6), 1),
            "tnk": round(t - rnd.uniform(2, 6), 1), "rsk": round(rain, 1), "sdk": sun,
            "shk": round(max(0.0, -t * 3 + rnd.gauss(0, 2)), 0) if t < 0 else 0.0,
            "fx": round(rnd.uniform(6, 22) + (10 if rnd.random() < 0.03 else 0), 1),
        })
        d += timedelta(days=1)
    db.upsert_daily(STATION, rows)
    db.set_meta(f"dwd_full_{STATION}", str(int(time.time())))
    db.set_meta(f"dwd_updated_{STATION}", str(int(time.time())))


def seed_sensors() -> None:
    now = int(time.time())
    for i in range(0, 36 * 60, 5):
        ts = now - i * 60
        h = (ts % 86400) / 3600
        db.add_reading("aussen", "t", ts, round(2.0 + 2.5 * math.sin((h - 9) / 24 * 2 * math.pi) - i / 2000, 1))
        db.add_reading("aussen", "h", ts, round(85 - 6 * math.sin((h - 9) / 24 * 2 * math.pi), 0))
        db.add_reading("innen", "t", ts, round(20.8 - 0.4 * math.sin((h - 15) / 24 * 2 * math.pi), 1))
        db.add_reading("innen", "h", ts, round(61 + 3 * math.sin(i / 90), 0))


async def fake_hourly(lat, lon, start, end, tz, max_age=900):
    zone = ZoneInfo(tz)
    out = []
    t = datetime(start.year, start.month, start.day, tzinfo=zone)
    stop = datetime(end.year, end.month, end.day, tzinfo=zone) + timedelta(days=1)
    icons_day = ["cloudy", "partly-cloudy-day", "clear-day", "rain", "snow", "cloudy"]
    while t < stop:
        rnd = random.Random(int(t.timestamp()) // 3600)
        night = t.hour < 8 or t.hour >= 17
        temp = 1.5 + 2.8 * math.sin((t.hour - 9) / 24 * 2 * math.pi) + (t.toordinal() % 3) - 1
        icon = icons_day[(t.toordinal() + t.hour // 6) % len(icons_day)]
        if night and icon in ("partly-cloudy-day", "clear-day"):
            icon = icon.replace("day", "night")
        pop = rnd.choice([0, 5, 10, 30, 40, 70]) if icon in ("rain", "snow") else rnd.choice([0, 5, 10])
        out.append({
            "timestamp": t.isoformat(), "temperature": round(temp, 1), "icon": icon,
            "precipitation_probability": pop, "precipitation": 0.4 if icon in ("rain", "snow") else 0,
            "sunshine": 0 if night else rnd.choice([0, 20, 60]), "cloud_cover": rnd.randint(20, 100),
        })
        t += timedelta(hours=1)
    return out


async def fake_alerts(lat, lon, tz):
    now = datetime.now(ZoneInfo(tz))
    return [{
        "id": 1, "alert_id": "demo-glaette", "severity": "minor", "event_de": "GLÄTTE",
        "onset": (now - timedelta(hours=1)).isoformat(), "expires": (now + timedelta(hours=10)).isoformat(),
        "description_de": "Es tritt leichte Glätte durch überfrierende Nässe auf. (Demo)",
    }]


async def fake_radar(lat, lon, distance_m, tz, now):
    n = 61
    frames = []
    start = now.replace(second=0, microsecond=0) - timedelta(minutes=30 + now.minute % 5)
    for k in range(31):
        vals = array("H", [0] * (n * n))
        for cx, cy, r, peak in ((10, 40, 9, 300), (25, 50, 12, 120), (0, 20, 7, 600)):
            ox, oy = cx + k * 1.1, cy - k * 0.6
            for y in range(max(0, int(oy - r)), min(n, int(oy + r) + 1)):
                for x in range(max(0, int(ox - r)), min(n, int(ox + r) + 1)):
                    dd = math.hypot(x - ox, (y - oy) * 1.3) / r
                    if dd < 1:
                        vals[y * n + x] = max(vals[y * n + x], int(peak * (1 - dd) ** 2))
        frames.append({
            "timestamp": (start + timedelta(minutes=5 * k)).isoformat(),
            "source": "demo", "precipitation_5": base64.b64encode(zlib.compress(vals.tobytes())).decode(),
        })
    dlat = distance_m / 111320
    dlon = distance_m / (111320 * math.cos(math.radians(lat)))
    return {"radar": frames, "geometry": {"type": "Polygon", "coordinates": [
        [lon - dlon, lat + dlat], [lon + dlon, lat + dlat], [lon + dlon, lat - dlat], [lon - dlon, lat - dlat]]},
        "bbox": [0, 0, n - 1, n - 1]}


async def fake_poll(settings):
    homeassistant.status.update(ok=True, error=None, checked=int(time.time()))
    seed_sensors_recent()


async def fake_backfill(settings, hours=36):
    return None


async def fake_dwd(station, full=False):
    seed_history()
    return 0


def seed_sensors_recent() -> None:
    now = int(time.time())
    h = (now % 86400) / 3600
    db.add_reading("aussen", "t", now, round(2.0 + 2.5 * math.sin((h - 9) / 24 * 2 * math.pi), 1))
    db.add_reading("aussen", "h", now, 87)
    db.add_reading("innen", "t", now, 20.8)
    db.add_reading("innen", "h", now, 64)


DEMO_PLANES = [  # (hex, Rufzeichen, Typ, Kategorie, Ost-km, Nord-km, Kurs, kt, Fuß, ft/min, Strecke)
    ("3c6589", "DLH359", "CRJ9", "A3", -3.4, -1.8, 245, 230, 4600, 1200, ("BRE", "Bremen", "FRA", "Frankfurt")),
    ("3d2b8a", "DEKMB", "C172", "A1", -5.2, 6.8, 300, 100, 2000, 0, None),
    ("4ca7b4", "SAS563", "A20N", "A3", 7.5, 11.8, 232, 450, 37000, 0, ("CPH", "Kopenhagen", "CDG", "Paris")),
    ("4d2228", "RYR2738", "B38M", "A3", -13.8, -9.4, 222, 350, 14000, 1800, ("BRE", "Bremen", "ACE", "Lanzarote")),
    ("484f6d", "KLC1785", "E75L", "A3", 19.2, -0.6, 268, 160, 3000, -900, ("AMS", "Amsterdam", "BRE", "Bremen")),
    ("3c4b2c", "TUI2161", "B38M", "A3", 11.5, -17.6, 252, 430, 31000, 0, ("HAJ", "Hannover", "FUE", "Fuerteventura")),
    ("3c5ee2", "EWG9045", "A319", "A3", 16.5, -14.5, 226, 410, 33000, -1500, ("HAM", "Hamburg", "CGN", "Köln")),
]


async def fake_aircraft(lat, lon, radius_km):
    t = time.time()
    out = []
    for hx, cs, typ, cat, e, n, trk, kt, ft, vs, _ in DEMO_PLANES:
        km = kt * 1.852 / 3600 * ((t % 600) - 300)
        r = math.radians(trk)
        e2, n2 = e + math.sin(r) * km * 0.3, n + math.cos(r) * km * 0.3
        out.append({"hex": hx, "flight": cs.ljust(8), "t": typ, "category": cat, "r": "D-EKMB" if cs == "DEKMB" else None,
                    "lat": lat + n2 / 111.32, "lon": lon + e2 / (111.32 * math.cos(math.radians(lat))),
                    "alt_baro": ft, "gs": kt, "track": trk, "baro_rate": vs, "seen_pos": 1})
    out.append({"hex": "3c0001", "flight": "DLH1AB", "t": "A320", "alt_baro": "ground", "gs": 0,
                "lat": lat + 0.01, "lon": lon + 0.15, "track": 0})  # am Boden: wird ausgeblendet
    return out


AIRPORTS = {"BRE": {"lat": 53.047, "lon": 8.787}, "FRA": {"lat": 50.033, "lon": 8.571},
            "CPH": {"lat": 55.618, "lon": 12.656}, "CDG": {"lat": 49.010, "lon": 2.548},
            "ACE": {"lat": 28.946, "lon": -13.605}, "AMS": {"lat": 52.310, "lon": 4.768},
            "HAJ": {"lat": 52.461, "lon": 9.685}, "FUE": {"lat": 28.453, "lon": -13.864},
            "HAM": {"lat": 53.630, "lon": 9.988}, "CGN": {"lat": 50.866, "lon": 7.143}}


async def fake_routes(planes):
    now = time.time()
    for hx, cs, *_rest, route in DEMO_PLANES:
        if route:
            a, ac, b, bc = route
            flights._routes[cs] = (now, {"plausible": True, "_airports": [
                dict(AIRPORTS[a], iata=a, location=ac), dict(AIRPORTS[b], iata=b, location=bc)]})
        else:
            flights._routes[cs] = (now, None)


def enable() -> None:
    db.init()
    db.set_meta("demo_data", "1")
    seed_history()
    seed_sensors()
    brightsky.hourly = fake_hourly
    brightsky.alerts = fake_alerts
    brightsky.radar = fake_radar
    brightsky.status.update(ok=True, error=None)
    homeassistant.poll = fake_poll
    homeassistant.backfill = fake_backfill
    dwd.update = fake_dwd
    flights.fetch_aircraft = fake_aircraft
    flights.fetch_routes = fake_routes
