"""Auswertungen: letzte 30 Tage und Vergleich mit denselben Kalendertagen früherer Jahre."""
from __future__ import annotations

from datetime import date, timedelta

from . import db

N_DAYS = 30
YEAR_COLORS = ["#338CED", "#00A888", "#D28E05", "#E24D8B", "#9887EF"]
MONTHS_SHORT = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]


def window(end: date, n: int = N_DAYS) -> list[date]:
    return [end - timedelta(days=n - 1 - i) for i in range(n)]


def shift_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # 29. Februar
        return d.replace(year=d.year - years, day=28)


def label(days: list[date]) -> str:
    a, b = days[0], days[-1]
    return f"{a.day}. {MONTHS_SHORT[a.month - 1]} – {b.day}. {MONTHS_SHORT[b.month - 1]}"


def _r(v, d=1):
    return None if v is None else round(v, d)


def current_period(station: str, today: date, fill: dict[str, dict], today_temp: float | None) -> list[dict]:
    """Werte der letzten 30 Tage. Fehlende DWD-Tage werden mit Bright-Sky-Daten gefüllt,
    die Temperatur von heute mit dem Außensensor."""
    days = window(today)
    rows = db.daily_range(station, days[0].isoformat(), days[-1].isoformat())
    out = []
    for d in days:
        k = d.isoformat()
        r = rows.get(k)
        f = fill.get(k, {})
        t = r["tmk"] if r is not None and r["tmk"] is not None else f.get("tmk")
        if d == today and today_temp is not None:
            t = today_temp
        p = r["rsk"] if r is not None and r["rsk"] is not None else f.get("rsk")
        s = r["sdk"] if r is not None and r["sdk"] is not None else f.get("sdk")
        out.append({"date": k, "t": _r(t), "p": _r(p), "s": _r(s)})
    return out


def missing_days(station: str, today: date) -> list[date]:
    days = window(today)
    rows = db.daily_range(station, days[0].isoformat(), days[-1].isoformat())
    return [d for d in days if d.isoformat() not in rows
            or rows[d.isoformat()]["rsk"] is None or rows[d.isoformat()]["sdk"] is None
            or rows[d.isoformat()]["tmk"] is None]


def _mean(vals):
    v = [x for x in vals if x is not None]
    return sum(v) / len(v) if v else None


def _sum(vals, complete=True):
    v = [x for x in vals if x is not None]
    if not v or (complete and len(v) < len(vals)):
        return None
    return sum(v)


def last30(series: list[dict]) -> dict:
    days = [date.fromisoformat(x["date"]) for x in series]
    return {
        "label": label(days),
        "days": series,
        "t_mean": _r(_mean([x["t"] for x in series])),
        "p_sum": _r(_sum([x["p"] for x in series], complete=False)),
        "s_sum": _r(_sum([x["s"] for x in series], complete=False)),
        "p_partial": any(x["p"] is None for x in series),
        "s_partial": any(x["s"] is None for x in series),
    }


def _year_values(station: str, days: list[date], years_back: int, col: str) -> list[float | None]:
    shifted = [shift_years(d, years_back) for d in days]
    rows = db.daily_range(station, shifted[0].isoformat(), shifted[-1].isoformat())
    return [(rows[d.isoformat()][col] if d.isoformat() in rows else None) for d in shifted]


def _all_years_mean(station: str, days: list[date], col: str) -> list[float | None]:
    out = []
    for d in days:
        rows = db.daily_same_day(station, d.strftime("%m-%d"))
        out.append(_r(_mean([r[col] for r in rows if int(r["date"][:4]) < d.year])))
    return out


def compare(station: str, today: date, series: list[dict]) -> dict:
    days = window(today)
    cur_t = [x["t"] for x in series]
    cur_p = [x["p"] for x in series]
    cur_s = [x["s"] for x in series]

    # ---- Temperatur
    def line(back, color, dash=None):
        vals = _year_values(station, days, back, "tmk")
        return {"label": str(today.year - back), "color": color, "dash": dash,
                "values": [_r(v) for v in vals], "has_data": any(v is not None for v in vals)}

    recent = [line(b, YEAR_COLORS[i]) for i, b in enumerate(range(1, 6))]
    old = [line(b, YEAR_COLORS[i]) for i, b in zip((0, 1, 2, 4), (10, 25, 50, 100))]
    avg_all = _all_years_mean(station, days, "tmk")
    old.append({"label": "Ø gesamt", "color": "#FFFFFF", "dash": "6 5", "values": avg_all,
                "has_data": any(v is not None for v in avg_all)})

    cur_mean = _mean(cur_t)
    means5 = [_mean(l["values"]) for l in recent if sum(v is not None for v in l["values"]) >= 25]
    t_kpi = None
    if cur_mean is not None and means5:
        diff = cur_mean - sum(means5) / len(means5)
        t_kpi = {"value": round(diff, 1), "word": "wärmer" if diff >= 0 else "kälter"}

    temp = {
        "current": {"label": str(today.year), "values": cur_t},
        "kpi": t_kpi,
        "charts": [
            {"title": "Letzte 5 Jahre", "lines": recent},
            {"title": "Vor 10, 25, 50 und 100 Jahren", "lines": old},
        ],
    }

    # ---- Niederschlag / Sonne
    def bars(col, cur_vals, more, less):
        cur_sum = _sum(cur_vals, complete=False)

        def row(back):
            v = _sum(_year_values(station, days, back, col))
            return {"year": str(today.year - back), "value": _r(v)}

        last5 = [row(b) for b in range(1, 6)]
        groups = [
            {"title": "", "rows": [{"year": str(today.year), "value": _r(cur_sum), "current": True,
                                    "partial": any(v is None for v in cur_vals)}]},
            {"title": "Letzte 5 Jahre", "rows": last5},
            {"title": "Vor 10 Jahren", "rows": [row(10)]},
            {"title": "Vor 25 Jahren", "rows": [row(25)]},
            {"title": "Vor 50 Jahren", "rows": [row(50)]},
        ]
        # Klimamittel 1991–2020: nur vollständige Jahre, mindestens 20.
        norms = []
        for y in range(1991, 2021):
            back = today.year - y
            v = _sum(_year_values(station, days, back, col))
            if v is not None:
                norms.append(v)
        norm = _r(sum(norms) / len(norms)) if len(norms) >= 20 else None
        vals5 = [r["value"] for r in last5 if r["value"] is not None]
        kpi = None
        if cur_sum is not None and vals5 and sum(vals5) > 0:
            pct = round((cur_sum / (sum(vals5) / len(vals5)) - 1) * 100)
            kpi = {"value": pct, "word": more if pct >= 0 else less}
        return {"groups": groups, "norm": norm, "kpi": kpi}

    return {
        "label": label(days),
        "days": [d.isoformat() for d in days],
        "temp": temp,
        "precip": bars("rsk", cur_p, "mehr Regen", "weniger Regen"),
        "sun": bars("sdk", cur_s, "mehr Sonne", "weniger Sonne"),
    }
