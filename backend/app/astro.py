"""Sonnenauf- und -untergang (NOAA-Näherung, genau auf ca. 1 Minute)."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone


def _sun_utc(d: date, lat: float, lon: float, rising: bool) -> datetime | None:
    zenith = 90.833
    n = d.timetuple().tm_yday
    lng_hour = lon / 15.0
    t = n + ((6 if rising else 18) - lng_hour) / 24.0
    m = 0.9856 * t - 3.289
    l = (m + 1.916 * math.sin(math.radians(m)) + 0.020 * math.sin(math.radians(2 * m)) + 282.634) % 360
    ra = math.degrees(math.atan(0.91764 * math.tan(math.radians(l)))) % 360
    ra = (ra + (math.floor(l / 90) * 90 - math.floor(ra / 90) * 90)) / 15.0
    sin_dec = 0.39782 * math.sin(math.radians(l))
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = (math.cos(math.radians(zenith)) - sin_dec * math.sin(math.radians(lat))) / (cos_dec * math.cos(math.radians(lat)))
    if cos_h > 1 or cos_h < -1:
        return None  # Polarnacht / Mitternachtssonne
    h = (360 - math.degrees(math.acos(cos_h))) if rising else math.degrees(math.acos(cos_h))
    h /= 15.0
    local_t = h + ra - 0.06571 * t - 6.622
    ut = (local_t - lng_hour) % 24
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(hours=ut)


def sun_times(d: date, lat: float, lon: float, tz) -> tuple[datetime | None, datetime | None]:
    rise = _sun_utc(d, lat, lon, True)
    sset = _sun_utc(d, lat, lon, False)
    return (rise.astimezone(tz) if rise else None, sset.astimezone(tz) if sset else None)
