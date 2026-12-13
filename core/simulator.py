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
from core.tariffs import emission_factor, ev_rate, price

LIMITS = {"ev_shift_kwh": (0.0, 200.0), "water_heater_hours": (0.0, 6.0),
          "setpoint_delta_c": (0.0, 5.0), "weather_shift_c": (-10.0, 10.0)}


class SimulatorError(ValueError):
    pass


def _num(name, value) -> float:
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
    return round(max(0.0, breakdown.get("ev", 0.0)) * max(0, days_left) + max(0.0, planned_ev_kwh or 0.0), 1)


def simulate(forecast: dict, breakdown: dict, *, ev_shift_kwh=0.0, water_heater_hours=0.0,
             setpoint_delta_c=0.0, weather_shift_c=0.0, limit_kwh: float = LIMIT_KWH) -> dict:
    """Projected end of cycle for one set of slider values.

    forecast: output of forecast_end_of_cycle (needs forecast_kwh, days_left; planned_ev_kwh optional).
    breakdown: kWh/day per appliance from core.options.appliance_breakdown.
    """
    try:
        base_kwh = float(forecast["forecast_kwh"])
        days = int(forecast["days_left"])
    except (KeyError, TypeError, ValueError):
        raise SimulatorError("Run the forecast first: forecast_kwh and days_left are needed") from None
    days = max(0, days)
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
    on_meter = min(base_kwh, max(0.0, float(forecast.get("kwh_so_far") or 0.0)))   # already used: can't be saved
    baseline = max(on_meter, base_kwh + weather_kwh)

    ev_moved = min(ev_shift, ev_available_kwh(breakdown, days, forecast.get("planned_ev_kwh", 0.0)))
    wh_cut = min(wh_hours * WATER_HEATER_KW, wh * WATER_HEATER_MAX_SHARE) * days
    setpoint_cut = min(1.0, SETPOINT_SAVING_PER_C * delta) * (heat_w + cool_w) * days
    planned = ev_moved + wh_cut + setpoint_cut
    if planned > baseline - on_meter:         # more than what is still to come: scale every cut to fit
        fit = (baseline - on_meter) / planned
        ev_moved, wh_cut, setpoint_cut = ev_moved * fit, wh_cut * fit, setpoint_cut * fit
    real_cut = wh_cut + setpoint_cut
    after = round(max(0.0, baseline - ev_moved - real_cut), 6)

    station_jd = round(ev_moved * ev_rate("off_peak", "public_station"), 2)
    bill_base, bill_after = price(baseline), price(after)
    return {
        "ok": True,
        "baseline_kwh": round(baseline, 1), "forecast_kwh": round(base_kwh, 1),
        "weather_kwh": round(weather_kwh, 1),
        "kwh_after": round(after, 1),
        "ev_moved_kwh": round(ev_moved, 1), "ev_available_kwh": ev_available_kwh(
            breakdown, days, forecast.get("planned_ev_kwh", 0.0)),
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
        "kwh_to_limit": round(after - limit_kwh, 1),
    }
