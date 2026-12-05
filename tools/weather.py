"""LIVE Open-Meteo weather for Amman: daily temperatures and heating/cooling degree-days.

Owner: Samira. Implemented in build step 3.

This is a real tool (CLAUDE.md hard rule 1): every call goes to the Open-Meteo API
(free, no key). It never raises on network or data problems (hard rule 6); it returns
{"ok": False, "error": "..."} so the agent can tell the household and carry on.

Degree-days use the daily mean temperature with the bases from CLAUDE.md:
heating below 18 °C, cooling above 24 °C.
"""
from __future__ import annotations

import csv
import datetime as dt
import time
from pathlib import Path
from typing import Any

import requests

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AMMAN = {"name": "Amman", "latitude": 31.95, "longitude": 35.93, "timezone": "Asia/Amman"}
HEATING_BASE_C = 18.0
COOLING_BASE_C = 24.0
DAILY_VARS = "temperature_2m_max,temperature_2m_min,temperature_2m_mean"


def degree_days(t_mean: float) -> tuple[float, float]:
    """(heating, cooling) degree-days for one day's mean temperature in °C."""
    hdd = max(0.0, HEATING_BASE_C - t_mean)
    cdd = max(0.0, t_mean - COOLING_BASE_C)
    return round(hdd, 2), round(cdd, 2)


HISTORY_CSV = Path(__file__).resolve().parents[1] / "data" / "weather_amman.csv"
RETRY_WAIT = 1.5          # seconds before the one retry of a failed Open-Meteo call
SLEEP = time.sleep        # tests replace this


def _get(http, params, timeout):
    """GET with one retry on network errors or 5xx; returns the response or raises RequestException."""
    for attempt in (0, 1):
        try:
            resp = http.get(FORECAST_URL, params=params, timeout=timeout)
            if resp.status_code < 500 or attempt == 1:
                return resp
        except requests.RequestException:
            if attempt == 1:
                raise
        SLEEP(RETRY_WAIT)


def from_history(start, end, today=None, path: Path = HISTORY_CSV) -> dict:
    """Fallback when Open-Meteo is unreachable: the same calendar days from our stored 12 months
    of observed Amman temperatures (data/weather_amman.csv, fetched from Open-Meteo). Never raises."""
    try:
        by_md = {}
        with open(path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                by_md[row["date"][5:]] = row
        s = start if isinstance(start, dt.date) else dt.date.fromisoformat(str(start))
        e = end if isinstance(end, dt.date) else dt.date.fromisoformat(str(end))
        today = today or dt.date.today()
        days, d = [], s
        while d <= e:
            row = by_md.get(d.isoformat()[5:]) or by_md.get("02-28" if d.strftime("%m-%d") == "02-29" else "")
            if row:
                mean = float(row["t_mean"])
                hdd, cdd = degree_days(mean)
                days.append({"date": d.isoformat(), "t_min": float(row["t_min"]), "t_max": float(row["t_max"]),
                             "t_mean": mean, "hdd": hdd, "cdd": cdd, "observed": d < today})
            d += dt.timedelta(days=1)
        if not days:
            return _fail("No stored weather for those dates.")
        return {"ok": True, "days": days, "source": "stored Amman history (live weather unreachable)"}
    except (OSError, ValueError, KeyError) as exc:
        return _fail(f"Stored weather unavailable ({type(exc).__name__}).")


def _fail(msg: str) -> dict:
    return {"ok": False, "source": "open-meteo", "error": msg}


def parse_daily(payload: dict, today: dt.date | None = None) -> dict:
    """Turn an Open-Meteo daily response into our shape. Pure function (tested offline)."""
    daily = payload.get("daily") if isinstance(payload, dict) else None
    if not isinstance(daily, dict) or "time" not in daily:
        return _fail("Weather service answered without daily data.")
    dates = daily.get("time") or []
    tmax = daily.get("temperature_2m_max") or [None] * len(dates)
    tmin = daily.get("temperature_2m_min") or [None] * len(dates)
    tmean = daily.get("temperature_2m_mean") or [None] * len(dates)
    if not (len(dates) == len(tmax) == len(tmin) == len(tmean)):
        return _fail("Weather service returned columns of different lengths.")

    today = today or dt.date.today()
    days: list[dict[str, Any]] = []
    for d, hi, lo, mean in zip(dates, tmax, tmin, tmean):
        if mean is None and hi is not None and lo is not None:
            mean = (hi + lo) / 2
        if mean is None:
            continue  # a missing day is skipped, not invented
        hdd, cdd = degree_days(mean)
        days.append({
            "date": d,
            "t_min": lo, "t_max": hi, "t_mean": round(mean, 1),
            "hdd": hdd, "cdd": cdd,
            "observed": dt.date.fromisoformat(d) < today,
        })
    if not days:
        return _fail("Weather service returned no usable temperatures.")
    future = [x for x in days if not x["observed"]]
    past = [x for x in days if x["observed"]]
    return {
        "ok": True,
        "source": "open-meteo",
        "location": AMMAN["name"],
        "days": days,
        "past_hdd": round(sum(x["hdd"] for x in past), 2),
        "past_cdd": round(sum(x["cdd"] for x in past), 2),
        "forecast_hdd": round(sum(x["hdd"] for x in future), 2),
        "forecast_cdd": round(sum(x["cdd"] for x in future), 2),
    }


def get_forecast(days: int = 7, past_days: int = 0, timeout: float = 10.0,
                 location: dict | None = None, session: requests.Session | None = None) -> dict:
    """Live daily forecast (and optionally recent observed days) for Amman.

    days: forecast days including today, 1-16. past_days: observed days before today, 0-92
    (used for "degree-days so far this cycle"). Never raises.
    """
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 16:
        return _fail("days must be a whole number from 1 to 16.")
    if not isinstance(past_days, int) or isinstance(past_days, bool) or not 0 <= past_days <= 92:
        return _fail("past_days must be a whole number from 0 to 92.")
    loc = location or AMMAN
    params = {
        "latitude": loc["latitude"], "longitude": loc["longitude"], "timezone": loc["timezone"],
        "daily": DAILY_VARS, "forecast_days": days, "past_days": past_days,
    }
    http = session or requests
    try:
        resp = _get(http, params, timeout)
    except requests.RequestException as exc:
        return _fail(f"Weather service unreachable ({type(exc).__name__}). "
                     "The forecast can continue without the weather adjustment.")
    if resp.status_code != 200:
        return _fail(f"Weather service error (HTTP {resp.status_code}). "
                     "The forecast can continue without the weather adjustment.")
    try:
        payload = resp.json()
    except ValueError:
        return _fail("Weather service sent a reply that is not JSON.")
    result = parse_daily(payload, today=_local_today(loc))
    if result["ok"]:
        result["fetched_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return result


def get_range(start, end, today=None, timeout: float = 10.0,
              location: dict | None = None, session: requests.Session | None = None) -> dict:
    """LIVE daily temperatures for a date range, e.g. a whole billing cycle.

    Uses the Open-Meteo forecast endpoint with start_date/end_date, which serves recent
    past days (observed) and up to 16 days ahead (forecast) in one call. Days before
    `today` are marked observed. Never raises.
    """
    try:
        s = start if isinstance(start, dt.date) else dt.date.fromisoformat(str(start))
        e = end if isinstance(end, dt.date) else dt.date.fromisoformat(str(end))
    except ValueError:
        return _fail("Dates must be YYYY-MM-DD.")
    if e < s:
        return _fail("End date is before start date.")
    if (e - s).days > 120:
        return _fail("Date range is too long (max 120 days).")
    loc = location or AMMAN
    params = {
        "latitude": loc["latitude"], "longitude": loc["longitude"], "timezone": loc["timezone"],
        "daily": DAILY_VARS, "start_date": s.isoformat(), "end_date": e.isoformat(),
    }
    http = session or requests
    try:
        resp = _get(http, params, timeout)
    except requests.RequestException as exc:
        return _fail(f"Weather service unreachable ({type(exc).__name__}). "
                     "The forecast can continue without the weather adjustment.")
    if resp.status_code != 200:
        return _fail(f"Weather service error (HTTP {resp.status_code}) for {s} to {e}. "
                     "The forecast can continue without the weather adjustment.")
    try:
        payload = resp.json()
    except ValueError:
        return _fail("Weather service sent a reply that is not JSON.")
    t = today if isinstance(today, dt.date) else (dt.date.fromisoformat(str(today)) if today else _local_today(loc))
    result = parse_daily(payload, today=t)
    if result["ok"]:
        result["fetched_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        result["start"], result["end"] = s.isoformat(), e.isoformat()
    return result


def _local_today(loc: dict) -> dt.date:
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo(loc["timezone"])).date()
    except Exception:  # tzdata missing on some Windows installs
        return dt.date.today()


if __name__ == "__main__":  # python -m tools.weather
    import json
    print(json.dumps(get_forecast(days=7, past_days=3), indent=2))
