"""Chart data for the household dashboard. Pure functions, no network, no plotting.

Owner: Mohamad (core). Written by Samira's Claude for the dashboard nice-to-have.
Every number shown on the dashboard comes from here or from core/tariffs, never from the model.
"""
from __future__ import annotations

import datetime as dt

from core.tariffs import price, projected_kwh


def _d(x) -> dt.date:
    return x if isinstance(x, dt.date) else dt.date.fromisoformat(str(x)[:10])


def usage_by_period(readings: list[dict]) -> list[dict]:
    """kWh between consecutive meter readings, oldest first, with the bill for full months.

    Each item: {start, end, days, kwh, label, partial, bill_jd}. A period shorter than 27 days is
    marked partial (e.g. the current cycle so far) and gets no bill. So does a gap longer than 35 days:
    it covers more than one bill, and each bill has its own 300 / 600 kWh blocks. Bad or out-of-order rows are skipped.
    """
    rows = []
    for r in readings or []:
        try:
            rows.append((_d(r["read_on"]), float(r["reading_kwh"])))
        except (KeyError, TypeError, ValueError):
            continue
    rows.sort()
    out = []
    for (d0, k0), (d1, k1) in zip(rows, rows[1:]):
        days = (d1 - d0).days
        if days <= 0 or k1 < k0:
            continue
        kwh = projected_kwh(round(k1 - k0, 10))
        partial = not 27 <= days <= 35
        note = "" if not partial else " (so far)" if days < 27 else f" ({days} days)"
        out.append({"start": d0.isoformat(), "end": d1.isoformat(), "days": days, "kwh": kwh,
                    "label": d0.strftime("%b %Y") + note,
                    "partial": partial, "bill_jd": None if partial else price(kwh)["total_jd"]})
    return out


def cycle_series(usage: dict, forecast: dict, plan: dict | None = None) -> list[dict]:
    """Cumulative kWh in the current cycle: measured points, the forecast (with its range) and the
    end of cycle after the plan. Each item: {date, kwh, series}."""
    start, latest, end = _d(usage["baseline_on"]), _d(usage["latest_on"]), _d(usage["cycle_end"])
    so_far = float(usage["kwh_so_far"])
    pts = [{"date": start.isoformat(), "kwh": 0.0, "series": "Measured"},
           {"date": latest.isoformat(), "kwh": projected_kwh(so_far), "series": "Measured"}]
    for name, key in (("Forecast", "forecast_kwh"), ("Forecast low", "low"), ("Forecast high", "high")):
        if forecast.get(key) is not None:
            pts += [{"date": latest.isoformat(), "kwh": projected_kwh(so_far), "series": name},
                    {"date": end.isoformat(), "kwh": projected_kwh(float(forecast[key])), "series": name}]
    if plan and plan.get("kwh_after") is not None:
        pts += [{"date": latest.isoformat(), "kwh": projected_kwh(so_far), "series": "With the plan"},
                {"date": end.isoformat(), "kwh": projected_kwh(float(plan["kwh_after"])), "series": "With the plan"}]
    return pts


def before_after(forecast: dict, plan: dict) -> list[dict]:
    """kWh and JD without and with the plan (JD recomputed from the tariff, incl. public-charging cost)."""
    before, after = float(forecast["forecast_kwh"]), float(plan["kwh_after"])
    extra = float(plan.get("extra_cost_jd") or 0.0)
    return [
        {"case": "Without the plan", "kwh": projected_kwh(before), "jd": price(before)["total_jd"]},
        {"case": "With the plan", "kwh": projected_kwh(after), "jd": round(price(after)["total_jd"] + extra, 2)},
    ]


THRESHOLDS = [
    {"kwh": 300, "label": "300 kWh: 50 -> 100 fils"},
    {"kwh": 600, "label": "600 kWh: 100 -> 200 fils, JD 2 support lost"},
]
