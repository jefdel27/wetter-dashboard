"""Wetterfakten zum heutigen Kalendertag aus den DWD-Tageswerten.

Feste deutsche Satzvorlagen, keine KI. Kandidaten werden bewertet und
rotieren über den Tag. "seit <Jahr>" wird nur geschrieben, wenn die Reihe
für diese Größe lückenlos ist.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]
ORD = {1: "", 2: "zweit", 3: "dritt"}

RED, BLUE, YELLOW, WHITE = "#FF453A", "#64D2FF", "#FFD60A", "#FFFFFF"


def de(v: float, d: int = 1) -> str:
    s = f"{v:.{d}f}"
    if s.startswith("-") and float(s) == 0:
        s = s[1:]  # kein "−0"
    return s.replace(".", ",").replace("-", "−")


def day_name(d: date) -> str:
    return f"{d.day}. {MONTHS[d.month - 1]}"


def _fact(kind, score, before, value, after, color):
    return {"type": kind, "score": score, "before": before, "value": value, "after": after, "color": color}


def _series(rows, col, exclude_year):
    return [(int(r["date"][:4]), r[col]) for r in rows if r[col] is not None and int(r["date"][:4]) != exclude_year]


def _span_text(series, today_year) -> str:
    """'seit 1890' bei lückenloser Reihe, sonst 'in 87 Messjahren'."""
    years = sorted(y for y, _ in series)
    first = years[0]
    if len(years) == today_year - first:  # alle Jahre bis einschließlich Vorjahr vorhanden
        return f"seit {first}"
    return f"in {len(years)} Messjahren"


def candidates(rows: list, today: date, *, forecast_max=None, forecast_min=None,
               yesterday=None, yesterday_rows=None, rows_by_year=None) -> list[dict]:
    """rows: alle Tageswerte zum heutigen Kalendertag (alle Jahre).
    yesterday: Tageswerte von gestern (dict mit txk/tnk), yesterday_rows: Historie zu gestern.
    rows_by_year: {Jahr: Zeile} für 'heute vor X Jahren'."""
    out: list[dict] = []
    dn = day_name(today)
    month = today.month
    winter = month in (11, 12, 1, 2, 3)
    summer = month in (6, 7, 8)

    tx = _series(rows, "txk", today.year)
    tn = _series(rows, "tnk", today.year)
    rr = _series(rows, "rsk", today.year)
    sd = _series(rows, "sdk", today.year)
    sh = _series(rows, "shk", today.year)
    fx = _series(rows, "fx", today.year)

    if len(tx) >= 10:
        y, v = max(tx, key=lambda p: p[1])
        s = 50 + (15 if summer else 0)
        if forecast_max is not None:
            s += max(0, 10 - (v - forecast_max)) * 3
        out.append(_fact("record_warm", s, f"Der wärmste {dn} war {y} mit ", f"{de(v)} °C", ".", RED))
        if forecast_max is not None and forecast_max > v:
            out.append(_fact("ranking", 98, "Mit bis zu ", f"{de(forecast_max)} °C",
                             f" könnte heute der wärmste {dn} {_span_text(tx, today.year)} werden.", RED))
    if len(tn) >= 10:
        y, v = min(tn, key=lambda p: p[1])
        s = 50 + (15 if winter else 0)
        if forecast_min is not None:
            s += max(0, 10 - (forecast_min - v)) * 3
        out.append(_fact("record_cold", s, f"Der kälteste {dn} war {y} mit ", f"{de(v)} °C", ".", BLUE))
        if forecast_min is not None and forecast_min < v:
            out.append(_fact("ranking", 98, "Mit Tiefstwerten um ", f"{de(forecast_min)} °C",
                             f" könnte heute der kälteste {dn} {_span_text(tn, today.year)} werden.", BLUE))
    if len(rr) >= 10:
        y, v = max(rr, key=lambda p: p[1])
        if v >= 5:
            out.append(_fact("record_wet", 40 + min(20, v - 5), f"Der nasseste {dn} war {y} mit ",
                             f"{de(v)} Litern", " Regen pro Quadratmeter.", BLUE))
    if len(sd) >= 10:
        y, v = max(sd, key=lambda p: p[1])
        if v >= 1:
            out.append(_fact("record_sunny", 35 + (10 if summer else 0), f"Der sonnigste {dn} war {y} mit ",
                             f"{de(v)} Stunden", " Sonnenschein.", YELLOW))
    if len(sh) >= 10:
        y, v = max(sh, key=lambda p: p[1])
        if v >= 1:
            out.append(_fact("record_snow", 45 + (15 if winter else 0) + min(15, v / 2),
                             f"Die höchste Schneedecke an einem {dn} lag {y} bei ",
                             f"{de(v, 0)} Zentimetern", ".", WHITE))
    if len(fx) >= 10:
        y, v = max(fx, key=lambda p: p[1])
        kmh = v * 3.6
        if kmh >= 60:
            out.append(_fact("record_gust", 35 + min(20, (kmh - 60) / 3),
                             f"Die stärkste Böe an einem {dn} wurde {y} mit ",
                             f"{de(kmh, 0)} Kilometern pro Stunde", " gemessen.", WHITE))

    # Heute vor X Jahren
    for n in (10, 25, 50, 100):
        r = (rows_by_year or {}).get(today.year - n)
        if r is None:
            continue
        lead = f"Heute vor {n} Jahren "
        bonus = 8 if n in (50, 100) else 0
        if r["shk"] is not None and r["shk"] >= 1:
            out.append(_fact("years_ago", 42 + bonus, lead + "lagen ", f"{de(r['shk'], 0)} Zentimeter", " Schnee.", WHITE))
        elif r["rsk"] is not None and r["rsk"] >= 10:
            out.append(_fact("years_ago", 38 + bonus, lead + "fielen ", f"{de(r['rsk'])} Liter",
                             " Regen pro Quadratmeter.", BLUE))
        elif r["txk"] is not None:
            hot = r["txk"] >= 25
            cold = r["txk"] <= 0
            verb = "wurde es bis zu " if not cold else "blieb es den ganzen Tag bei höchstens "
            out.append(_fact("years_ago", 30 + bonus + (8 if hot or cold else 0), lead + verb,
                             f"{de(r['txk'])} °C", " warm." if not cold else ".",
                             RED if r["txk"] > 5 else BLUE))

    # Einordnung von gestern
    if yesterday and yesterday_rows:
        yd = today - timedelta(days=1)
        ydn = day_name(yd)
        for col, word, color in (("txk", "wärmste", RED), ("tnk", "kälteste", BLUE)):
            v = yesterday.get(col)
            ser = _series(yesterday_rows, col, yd.year)
            if v is None or len(ser) < 20:
                continue
            vals = [x for _, x in ser]
            rank = 1 + sum(1 for x in vals if (x > v if col == "txk" else x < v))
            if rank <= 3:
                out.append(_fact("ranking", 90 - (rank - 1) * 10, "Gestern war mit ", f"{de(v)} °C",
                                 f" der {ORD[rank]}{word} {ydn} {_span_text(ser, yd.year)}.", color))
    return out


MIN_GAP = 14  # erst ab zwei Wochen ist "seit ..." eine Nachricht
MIN_DRY = 7


def _since_text(gap: int) -> str:
    if gap < 60:
        return f"{gap} Tagen"
    if gap < 365:
        return f"{gap // 30} Monaten"
    return "über einem Jahr"


def _date_text(d: date, ref: date) -> str:
    return f"dem {day_name(d)}" + (f" {d.year}" if (ref - d).days > 300 else "")


def _last_at_least(recent: dict, yd: date, col: str, v: float, lower: bool = False):
    """Jüngster Tag vor gestern mit einem Wert >= v (bzw. <= v).
    Gibt (Tag, Abstand) zurück; None, wenn eine Datenlücke die Aussage unsicher macht."""
    d = yd - timedelta(days=1)
    stop = yd - timedelta(days=400)
    while d > stop:
        r = recent.get(d.isoformat())
        x = r.get(col) if r else None
        if x is None:
            return None  # Lücke: lieber nichts behaupten
        if (x <= v) if lower else (x >= v):
            return d, (yd - d).days
        d -= timedelta(days=1)
    return "over", 400


def yesterday_candidates(yd: date, recent: dict) -> list[dict]:
    """Gestern im Vergleich zu den letzten Wochen und Monaten."""
    y = recent.get(yd.isoformat()) or {}
    out: list[dict] = []

    def score(gap):
        return 40 + min(45, gap / 4)

    if y.get("txk") is not None:
        res = _last_at_least(recent, yd, "txk", y["txk"])
        if res and res[1] >= MIN_GAP:
            since = "seit über einem Jahr" if res[0] == "over" else f"seit {_date_text(res[0], yd)}"
            out.append(_fact("yesterday", score(res[1]), "Gestern war mit bis zu ", f"{de(y['txk'])} °C",
                             f" der wärmste Tag {since}.", RED))
    if y.get("tmk") is not None:
        res = _last_at_least(recent, yd, "tmk", y["tmk"], lower=True)
        if res and res[1] >= MIN_GAP:
            since = "seit über einem Jahr" if res[0] == "over" else f"seit {_date_text(res[0], yd)}"
            out.append(_fact("yesterday", score(res[1]), "Gestern war mit durchschnittlich ", f"{de(y['tmk'])} °C",
                             f" der kälteste Tag {since}.", BLUE))
    if y.get("rsk") is not None and y["rsk"] >= 1:
        res = _last_at_least(recent, yd, "rsk", y["rsk"])
        if res and res[1] >= MIN_GAP:
            out.append(_fact("yesterday", score(res[1]), "So viel wie gestern hat es seit ", _since_text(res[1]),
                             f" nicht geregnet: {de(y['rsk'])} Liter pro Quadratmeter.", BLUE))
    if y.get("sdk") is not None and y["sdk"] >= 1:
        res = _last_at_least(recent, yd, "sdk", y["sdk"])
        if res and res[1] >= MIN_GAP:
            out.append(_fact("yesterday", score(res[1]), "So sonnig wie gestern war es seit ", _since_text(res[1]),
                             f" nicht: {de(y['sdk'])} Stunden Sonnenschein.", YELLOW))
    if y.get("rsk") is not None and y["rsk"] < 0.1:
        n = 0
        d = yd
        while True:
            r = recent.get(d.isoformat())
            if not r or r.get("rsk") is None or r["rsk"] >= 0.1:
                break
            n += 1
            d -= timedelta(days=1)
        if n >= MIN_DRY and r and r.get("rsk") is not None:  # Beginn der Trockenphase ist sicher bekannt
            out.append(_fact("yesterday", 35 + min(45, n * 2), "Bis gestern hat es ", f"{n} Tage",
                             " lang nicht geregnet.", YELLOW))
    return out


def pick(cands: list[dict], enabled: dict, now: datetime, rotate_minutes: float) -> dict | None:
    cs = [c for c in cands if enabled.get(c["type"], True)]
    if not cs:
        return None
    cs.sort(key=lambda c: -c["score"])
    cs = cs[:6]
    seq = []
    for c in cs:
        seq.extend([c] * max(1, math.ceil(c["score"] / 30)))
    slot = int((now.hour * 60 + now.minute) // max(1, rotate_minutes))
    # Tageswechsel verschiebt den Start, damit nicht jeden Morgen derselbe Fakt kommt.
    idx = (slot + now.toordinal()) % len(seq)
    c = seq[idx]
    return {k: c[k] for k in ("type", "before", "value", "after", "color")}
