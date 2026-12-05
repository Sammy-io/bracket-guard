"""End-of-cycle forecast, v1 (kept explainable on purpose).

Owner: Mohamad. Implemented by Samira's Claude in build step 4 (please review).

    forecast = kwh_so_far + daily_rate x days_left x weather_factor + planned_ev_kwh

- daily_rate = kwh_so_far / days_elapsed (falls back to the previous cycle's daily rate
  when fewer than MIN_DAYS_FOR_OWN_RATE days have passed).
- weather_factor compares the average heating+cooling degree-days per day forecast for the
  rest of the cycle with the average per day so far (bases 18 C and 24 C, from
  tools/weather.py). Averages below 1 degree-day/day are treated as 1, so two mild
  stretches give a factor of 1 instead of dividing tiny numbers. Clamped to 0.7-1.4.
  No weather (API down) -> factor 1.0, and the result says so.
- Range: +/-10% of the part still to come (the kWh already on the meter are known).

Pure function, no network, no LLM (CLAUDE.md hard rule 5).
"""
from __future__ import annotations

import math

WEATHER_FACTOR_MIN = 0.7
WEATHER_FACTOR_MAX = 1.4
MILD_DD_PER_DAY = 1.0
RANGE_PCT = 0.10
MIN_DAYS_FOR_OWN_RATE = 3


class ForecastError(ValueError):
    """Inputs that cannot produce a forecast."""


def _num(name: str, value, minimum: float = 0.0) -> float:
    if isinstance(value, bool):
        raise ForecastError(f"{name} must be a number")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ForecastError(f"{name} must be a number, got {value!r}") from None
    if math.isnan(v) or math.isinf(v):
        raise ForecastError(f"{name} must be finite")
    if v < minimum:
        raise ForecastError(f"{name} cannot be below {minimum}, got {v}")
    return v


def weather_factor(past_degree_days: float | None, past_days: int | None,
                   forecast_degree_days: float | None, forecast_days: int | None) -> float | None:
    """Ratio of forecast to past degree-days per day, clamped. None if weather is missing."""
    if None in (past_degree_days, past_days, forecast_degree_days, forecast_days):
        return None
    if past_days <= 0 or forecast_days <= 0:
        return None
    past = max(_num("past_degree_days", past_degree_days) / past_days, MILD_DD_PER_DAY)
    future = max(_num("forecast_degree_days", forecast_degree_days) / forecast_days, MILD_DD_PER_DAY)
    return round(min(WEATHER_FACTOR_MAX, max(WEATHER_FACTOR_MIN, future / past)), 3)


def forecast_cycle(kwh_so_far, days_elapsed, days_left, *,
                   past_degree_days: float | None = None,
                   forecast_degree_days: float | None = None,
                   forecast_days: int | None = None,
                   planned_ev_kwh: float = 0.0,
                   previous_daily_rate: float | None = None) -> dict:
    """Forecast the kWh at the end of the billing cycle.

    past_degree_days: heating+cooling degree-days summed over the days_elapsed so far.
    forecast_degree_days: summed over the forecast days still in this cycle
    (forecast_days of them; defaults to days_left).
    Returns {forecast_kwh, low, high, daily_rate, days_left, weather_factor,
             weather_used, rate_source, remaining_kwh}.
    """
    so_far = _num("kwh_so_far", kwh_so_far)
    elapsed = _num("days_elapsed", days_elapsed)
    left = _num("days_left", days_left)
    ev = _num("planned_ev_kwh", planned_ev_kwh)
    if elapsed != int(elapsed) or left != int(left):
        raise ForecastError("days must be whole numbers")
    elapsed, left = int(elapsed), int(left)

    if elapsed >= MIN_DAYS_FOR_OWN_RATE:
        rate, rate_source = so_far / elapsed, "this cycle"
    elif previous_daily_rate is not None:
        rate, rate_source = _num("previous_daily_rate", previous_daily_rate), "previous readings"
    elif elapsed > 0:
        rate, rate_source = so_far / elapsed, "this cycle (few days, less reliable)"
    else:
        raise ForecastError("Need at least one day of readings, or a previous daily rate, to forecast.")

    wf = weather_factor(past_degree_days, elapsed if elapsed > 0 else None,
                        forecast_degree_days, forecast_days if forecast_days is not None else left)
    weather_used = wf is not None
    wf = wf if weather_used else 1.0

    remaining = rate * left * wf + ev
    forecast = so_far + remaining
    return {
        "kwh_so_far": round(so_far, 1),
        "daily_rate": round(rate, 2),
        "days_elapsed": elapsed,
        "days_left": left,
        "weather_factor": wf,
        "weather_used": weather_used,
        "rate_source": rate_source,
        "planned_ev_kwh": round(ev, 1),
        "remaining_kwh": round(remaining, 1),
        "forecast_kwh": round(forecast, 1),
        "low": round(so_far + remaining * (1 - RANGE_PCT), 1),
        "high": round(so_far + remaining * (1 + RANGE_PCT), 1),
    }
