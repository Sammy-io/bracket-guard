"""EV share of a shared house meter: how many kWh and JD the home car charging adds.

Owner: Mohamad. Written by Samira's Claude (nice-to-have from the Phase 1 interview: the car is
charged on the same meter as the house, so the family can't see what the car really costs).

The meter can't tell the car from the house, so the car's kWh is an ESTIMATE: the household's
charging profile (average EV kWh per day over the last 30 days, from the appliance questionnaire)
times the days in the cycle, plus any charge the household told us they plan. Without a profile
the share is a rule-of-thumb estimate and is flagged as such.

The JD share uses the INCREMENTAL method, which is what the progressive tariff really does:
    ev_jd = bill(total kWh) - bill(total kWh - EV kWh)
The car's kWh land on top of the house's kWh, in the most expensive block, and can also cost the
JD 2 monthly support. We also show what the same kWh would cost on a dedicated EV meter at the
home off-peak EV tariff (05:00-14:00), for comparison. Pure functions, no network.
"""
from __future__ import annotations

import math

from core.tariffs import ev_rate, price

LIMIT_KWH = 600.0


class EVShareError(ValueError):
    pass


def _num(name, value) -> float:
    if isinstance(value, bool):
        raise EVShareError(f"{name} must be a number")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise EVShareError(f"{name} must be a number") from None
    if math.isnan(v) or math.isinf(v) or v < 0:
        raise EVShareError(f"{name} must be a number of 0 or more")
    return v


def ev_share(total_kwh, ev_kwh) -> dict:
    """Split a cycle's kWh and bill between the home EV and everything else."""
    total = _num("total_kwh", total_kwh)
    ev = _num("ev_kwh", ev_kwh)
    if ev > total:
        raise EVShareError("EV kWh can't be more than the whole meter's kWh")
    house = round(total - ev, 10)  # avoid floating-point drift at tariff boundaries
    with_ev, without_ev = price(total), price(house)
    ev_jd = round(with_ev["total_jd"] - without_ev["total_jd"], 2)
    support_lost = round(without_ev["support_jd"] - with_ev["support_jd"], 2)
    dedicated = round(ev * ev_rate("off_peak", "home"), 2)
    return {
        "total_kwh": round(total, 1),
        "ev_kwh": round(ev, 1),
        "house_kwh": round(house, 1),
        "ev_pct_kwh": round(100 * ev / total, 1) if total else 0.0,
        "bill_jd": with_ev["total_jd"],
        "bill_without_ev_jd": without_ev["total_jd"],
        "ev_jd": ev_jd,
        "ev_pct_jd": round(100 * ev_jd / with_ev["total_jd"], 1) if with_ev["total_jd"] > 0 else 0.0,
        "ev_fils_per_kwh": round(1000 * ev_jd / ev) if ev else 0,
        "support_lost_jd": support_lost,
        "ev_pushes_over_600": house <= LIMIT_KWH < total,
        "dedicated_meter_offpeak_jd": dedicated,
        "dedicated_meter_saving_jd": round(ev_jd - dedicated, 2),
    }


def ev_kwh_for_cycle(ev_kwh_per_day, cycle_days, planned_ev_kwh=0.0) -> float:
    """Estimated EV kWh on the meter for a whole billing cycle."""
    return round(_num("ev_kwh_per_day", ev_kwh_per_day) * _num("cycle_days", cycle_days)
                 + _num("planned_ev_kwh", planned_ev_kwh or 0.0), 1)


def for_household(household: dict, forecast: dict, month: int | None = None) -> dict:
    """EV share of the forecast cycle for a stored household. Returns {"ok": False, ...} when it
    doesn't apply (no EV) instead of raising."""
    from core.options import appliance_breakdown
    if not household or not household.get("has_ev"):
        return {"ok": False, "applies": False, "error": "This household has no electric car on the meter."}
    try:
        days = int(forecast["days_elapsed"]) + int(forecast["days_left"])
        breakdown, estimated = appliance_breakdown(household.get("profile"), float(forecast["daily_rate"]),
                                                   int(month or 12), True)
        ev_cycle = ev_kwh_for_cycle(breakdown["ev"], days, forecast.get("planned_ev_kwh", 0.0))
        capped = ev_cycle > float(forecast["forecast_kwh"])
        ev_cycle = min(ev_cycle, float(forecast["forecast_kwh"]))
        out = ev_share(forecast["forecast_kwh"], ev_cycle)
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "applies": True, "error": f"Can't estimate the car's share: {exc}"}
    out.update(ok=True, applies=True, capped_at_meter=capped, estimated_from="household profile" if not estimated else
               "rule of thumb (20% of daily use); ask the household how often they charge",
               ev_kwh_per_day=round(breakdown["ev"], 2), cycle_days=days,
               planned_ev_kwh=round(float(forecast.get("planned_ev_kwh") or 0.0), 1),
               method="EV kWh = EV kWh/day x days in cycle + planned charge; "
                      "EV JD = bill(total) - bill(total - EV kWh)")
    return out
