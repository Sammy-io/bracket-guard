"""What-if simulator for the Dashboard: move the sliders, see the end-of-cycle kWh, bill and CO2.

Owner: Mohamad. Written by Samira's Claude (please review the weather rule).

Pure functions, no network, no LLM: it reuses the forecast and the same rules as core/options.py,
so a slider set to a plan's levels gives the same kWh as that plan.

  baseline  = forecast + weather shift          (weather is not the household's doing)
  after     = baseline - EV kWh moved - water-heater cut - setpoint cut
  saved JD  = bill(baseline) - bill(after) - cost of charging at the public station
  CO2       = real cuts only (moving the car's charge saves money, not energy)

Weather shift: warmer weather (+1 °C) lowers the heating load and raises the cooling load by the
same SETPOINT_SAVING_PER_C (8 %) per degree that a milder thermostat saves. Same rule, both ways.
"""
from __future__ import annotations

import math

from core.options import LIMIT_KWH, SETPOINT_SAVING_PER_C, WATER_HEATER_KW, WATER_HEATER_MAX_SHARE
from core.tariffs import emission_factor, ev_rate, price, projected_kwh

LIMITS = {"ev_shift_kwh": (0.0, 200.0), "water_heater_hours": (0.0, 6.0),
          "setpoint_delta_c": (0.0, 5.0), "weather_shift_c": (-10.0, 10.0)}


class SimulatorError(ValueError):
    pass


def _num(name, value) -> float:
    if isinstance(value, bool):
        raise SimulatorError(f"{name} must be a number")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise SimulatorError(f"{name} must be a number") from None
    if math.isnan(v) or math.isinf(v):
        raise SimulatorError(f"{name} must be a number")
    lo, hi = LIMITS.get(name, (-math.inf, math.inf))
    return min(max(v, lo), hi)


def ev_available_kwh(breakdown: dict, days_left: int, planned_ev_kwh: float = 0.0) -> float:
    """Car kWh still to be charged at home this cycle: the most that can be moved to a station."""
    if days_left <= 0:
        return 0.0
    return round(max(0.0, breakdown.get("ev", 0.0)) * max(0, days_left) + max(0.0, planned_ev_kwh or 0.0), 1)


def simulate(forecast: dict, breakdown: dict, *, ev_shift_kwh=0.0, water_heater_hours=0.0,
             setpoint_delta_c=0.0, weather_shift_c=0.0, limit_kwh: float = LIMIT_KWH) -> dict:
    """Projected end of cycle for one set of slider values.

    forecast: output of forecast_end_of_cycle (needs forecast_kwh, days_left; planned_ev_kwh optional).
    breakdown: kWh/day per appliance from core.options.appliance_breakdown.
    """
    try:
        base_kwh = _num("forecast_kwh", forecast["forecast_kwh"])
        used = _num("kwh_so_far", forecast.get("kwh_so_far", 0.0))
        days = _num("days_left", forecast["days_left"])
        if not days.is_integer() or days < 0 or not 0 <= used <= base_kwh:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SimulatorError("Run the forecast first: forecast_kwh and days_left are needed") from None
    days = int(days)
    ev_shift = _num("ev_shift_kwh", ev_shift_kwh)
    wh_hours = _num("water_heater_hours", water_heater_hours)
    delta = _num("setpoint_delta_c", setpoint_delta_c)
    shift = _num("weather_shift_c", weather_shift_c)
    heat = max(0.0, float(breakdown.get("heating", 0.0)))
    cool = max(0.0, float(breakdown.get("cooling", 0.0)))
    wh = max(0.0, float(breakdown.get("water_heater", 0.0)))

    # weather: + warmer -> less heating, more cooling (load can't go below zero)
    heat_w = heat * max(0.0, 1 - SETPOINT_SAVING_PER_C * shift)
    cool_w = cool * max(0.0, 1 + SETPOINT_SAVING_PER_C * shift)
    weather_kwh = (heat_w - heat + cool_w - cool) * days
    # Keep precision until the last subtraction. Rounding 620.04 to 620 before
    # moving 20 kWh would incorrectly restore the JD 2 credit.
    baseline = max(used, round(base_kwh + weather_kwh, 10))
    weather_kwh = baseline - base_kwh

    # Allocate only future kWh, in the same order as the controls. Do not count
    # impossible cuts toward either the CO2 figure or the station bill.
    available = max(0.0, baseline - used)
    ev_max = min(available, ev_available_kwh(breakdown, days, forecast.get("planned_ev_kwh", 0.0)))
    ev_moved = min(ev_shift, ev_max)
    wh_cut = min(wh_hours * WATER_HEATER_KW * days, wh * WATER_HEATER_MAX_SHARE * days,
                 available - ev_moved)
    setpoint_cut = min(SETPOINT_SAVING_PER_C * delta * (heat_w + cool_w) * days,
                       available - ev_moved - wh_cut)
    real_cut = wh_cut + setpoint_cut
    after = max(used, projected_kwh(max(0.0, round(baseline - ev_moved - real_cut, 10))))

    baseline = projected_kwh(baseline)
    station_jd = round(ev_moved * ev_rate("off_peak", "public_station"), 2)
    bill_base, bill_after = price(baseline), price(after)
    return {
        "ok": True,
        "baseline_kwh": baseline, "forecast_kwh": projected_kwh(base_kwh),
        "weather_kwh": round(weather_kwh, 1),
        "kwh_after": after,
        "ev_moved_kwh": round(ev_moved, 1), "ev_available_kwh": round(ev_max, 1),
        "water_heater_cut_kwh": round(wh_cut, 1), "setpoint_cut_kwh": round(setpoint_cut, 1),
        "real_cut_kwh": round(real_cut, 1),
        "bill_baseline_jd": bill_base["total_jd"], "bill_after_jd": bill_after["total_jd"],
        "public_charging_jd": station_jd,
        "saved_jd": round(bill_base["total_jd"] - bill_after["total_jd"] - station_jd, 2),
        "co2_kg_avoided": round(real_cut * emission_factor(), 1),
        "under_limit": after <= limit_kwh,
        "keeps_support": bill_after["support_jd"] > 0,
        "support_jd": bill_after["support_jd"],
        "bracket": bill_after["bracket"],
        "kwh_to_limit": round(after - limit_kwh, 8),
    }
