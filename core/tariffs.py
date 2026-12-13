"""Electricity pricing for Jordanian households on the subsidized residential tariff.

Owner: Mohamad. Implemented by Samira's Claude in build step 2 (please review).

All JD figures in the app come from here, never from the LLM (CLAUDE.md hard rule 5).
Pure functions, no network. Values are loaded from ``data/tariffs.json``.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

TARIFFS_PATH = Path(__file__).resolve().parents[1] / "data" / "tariffs.json"


class TariffError(ValueError):
    """Raised for inputs that cannot be priced (negative, not a number)."""


@lru_cache(maxsize=1)
def load_tariffs(path: str | None = None) -> dict:
    with open(path or TARIFFS_PATH, encoding="utf-8") as f:
        return json.load(f)


def _as_kwh(kwh) -> float:
    if isinstance(kwh, bool):
        raise TariffError("kWh must be a number, not true/false")
    try:
        value = float(kwh)
    except (TypeError, ValueError):
        raise TariffError(f"kWh must be a number, got {kwh!r}") from None
    if math.isnan(value) or math.isinf(value):
        raise TariffError(f"kWh must be a finite number, got {kwh!r}")
    if value < 0:
        raise TariffError(f"kWh cannot be negative, got {value}")
    return value


def projected_kwh(kwh: float) -> float:
    """Keep extra precision when rounding to tenths would hide a tier crossing.

    For example 600.04 stays 600.04 in the planner, dashboard and report.
    Metered values passed directly to price() retain their original precision.
    """
    value = _as_kwh(kwh)
    rounded = round(value, 1)
    if rounded < value and (support_jd(rounded) != support_jd(value) or bracket(rounded) != bracket(value)):
        return value
    return rounded


def energy_jd(kwh) -> float:
    """Progressive energy charge before support."""
    kwh = _as_kwh(kwh)
    total = 0.0
    for block in load_tariffs()["residential_subsidized"]["blocks"]:
        top = block["to_kwh"] if block["to_kwh"] is not None else math.inf
        in_block = max(0.0, min(kwh, top) - block["from_kwh"])
        total += in_block * block["jd_per_kwh"]
    return round(total, 3)


def support_jd(kwh) -> float:
    """Monthly support deducted from the bill (0 above 600 kWh).

    Tiers are published in whole kWh (51-200, 201-600); a fractional reading belongs
    to the tier whose range it falls in when rounded up (e.g. 200.4 -> 201-600 tier).
    """
    kwh = _as_kwh(kwh)
    whole = math.ceil(kwh)
    for tier in load_tariffs()["monthly_support"]["tiers"]:
        if tier["from_kwh"] <= whole <= tier["to_kwh"]:
            return tier["jd"]
    return 0.0


def bracket(kwh) -> int:
    """1 for 0-300 kWh, 2 for 301-600, 3 above 600."""
    kwh = _as_kwh(kwh)
    blocks = load_tariffs()["residential_subsidized"]["blocks"]
    for i, block in enumerate(blocks, start=1):
        if block["to_kwh"] is None or kwh <= block["to_kwh"]:
            return i
    return len(blocks)


def price(kwh) -> dict:
    """Price a cycle's consumption.

    Returns {kwh, energy_jd, support_jd, total_jd, bracket}. total = energy - support,
    never below 0. Raises TariffError on negative or non-numeric input.
    """
    kwh = _as_kwh(kwh)
    energy = energy_jd(kwh)
    support = support_jd(kwh)
    return {
        "kwh": kwh,
        "energy_jd": round(energy, 2),
        "support_jd": round(support, 2),
        "total_jd": round(max(0.0, energy - support), 2),
        "bracket": bracket(kwh),
    }


def next_threshold_kwh(kwh) -> float | None:
    """The next kWh boundary that makes the bill jump (300 or 600), or None above 600."""
    kwh = _as_kwh(kwh)
    for block in load_tariffs()["residential_subsidized"]["blocks"]:
        if block["to_kwh"] is not None and kwh <= block["to_kwh"]:
            return float(block["to_kwh"])
    return None


def cost_of_crossing(forecast_kwh, limit_kwh: float = 600) -> float:
    """Extra JD paid for ending the cycle at forecast_kwh instead of exactly limit_kwh.

    0 if the forecast stays at or under the limit.
    """
    forecast_kwh = _as_kwh(forecast_kwh)
    if forecast_kwh <= limit_kwh:
        return 0.0
    return round(price(forecast_kwh)["total_jd"] - price(limit_kwh)["total_jd"], 2)


def ev_rate(period: str, where: str = "home") -> float:
    """EV charging JD/kWh for period in {off_peak, partial, peak}, where in {home, public_station}."""
    periods = load_tariffs()["ev_time_of_use"]["periods"]
    if period not in periods:
        raise TariffError(f"unknown EV period {period!r}; use one of {sorted(periods)}")
    if where not in ("home", "public_station"):
        raise TariffError(f"unknown charging place {where!r}; use 'home' or 'public_station'")
    return periods[period][where]


def ev_period(hour: int) -> str:
    """Time-of-use period for a clock hour 0-23 (Amman time)."""
    if not isinstance(hour, int) or isinstance(hour, bool) or not 0 <= hour <= 23:
        raise TariffError(f"hour must be an integer 0-23, got {hour!r}")
    for name, spec in load_tariffs()["ev_time_of_use"]["periods"].items():
        for start, end in spec["hours"]:
            inside = start <= hour < end if start < end else (hour >= start or hour < end)
            if inside:
                return name
    raise TariffError(f"no EV period covers hour {hour}")  # data error, not user error


def emission_factor() -> float:
    """kg CO2 per kWh for the Jordanian grid."""
    return load_tariffs()["emission_factor"]["kg_co2_per_kwh"]
