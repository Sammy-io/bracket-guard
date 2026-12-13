"""Run python -m tools.check_forecast for a paired synthetic replay, no network.

The future temperatures are realized observations, not archived forecast vintages.
This isolates the weather adjustment. It does not estimate field accuracy.
"""
from collections import defaultdict
from bisect import bisect_left
import csv
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

from core.forecast import forecast_cycle, heating_cooling_projection

DATA = Path(__file__).resolve().parents[1] / "data"


def _prior_share(history, first_unseen):
    """Use only known consumption in the preceding 30 calendar days, sorted by date."""
    start = (date.fromisoformat(first_unseen) - timedelta(days=30)).isoformat()
    prior = history[bisect_left(history, (start,)):bisect_left(history, (first_unseen,))]
    total = sum(row[1] for row in prior)
    return sum(row[2] for row in prior) / total if total else 0.0


def replay():
    months = defaultdict(list)
    # Appliance data for the benchmark must predate the forecast origin.
    by_home = defaultdict(list)
    with (DATA / "weather_amman.csv").open(encoding="utf-8") as stream:
        degree_days = {r["date"]: float(r["hdd"]) + float(r["cdd"]) for r in csv.DictReader(stream)}
    with (DATA / "households.csv").open(encoding="utf-8") as stream:
        for r in csv.DictReader(stream):
            if r["household_id"] != "DEMO-1":  # exclude hand-calibrated showcase
                hid = r["household_id"]
                kwh = float(r["total_kwh"])
                months[hid, r["date"][:7]].append((r["date"], kwh))
                by_home[hid].append((r["date"], kwh, float(r["heating_kwh"]) + float(r["cooling_kwh"])))
    for history in by_home.values():
        history.sort()

    for elapsed in (4, 10, 14, 20):
        for horizon in ("all", "16d"):
            errors = defaultdict(list)
            misses = defaultdict(int)
            missed_high = defaultdict(int)
            for (hid, _), rows in months.items():
                rows.sort()
                total = sum(k for _, k in rows)
                seen = sum(k for _, k in rows[:elapsed])
                future = rows[elapsed:] if horizon == "all" else rows[elapsed:elapsed + 16]
                left = len(rows) - elapsed
                past_dd = sum(degree_days[d] for d, _ in rows[:elapsed])
                future_dd = sum(degree_days[d] for d, _ in future)
                f = forecast_cycle(seen, elapsed, left, past_degree_days=round(past_dd, 1),
                                   forecast_days=len(future), forecast_degree_days=round(future_dd, 1))
                share = _prior_share(by_home[hid], rows[elapsed][0])
                for mode, prediction in (
                    ("original", round(seen + seen / elapsed * left * f["raw_weather_factor"], 1)),
                    ("ramp", f["forecast_kwh"]),
                    ("prior_hvac", heating_cooling_projection(f, share, metered_kwh=seen)),
                    ("fixed_25pct", heating_cooling_projection(f, 0.25, metered_kwh=seen)),
                    ("no_weather", forecast_cycle(seen, elapsed, left)["forecast_kwh"]),
                ):
                    errors[mode].append(100 * abs(prediction - total) / total)
                    misses[mode] += (prediction > 600) != (total > 600)
                    missed_high[mode] += prediction <= 600 < total
            print(f"day {elapsed:2} {horizon} n={len(months)}", "  ".join(
                f"{m}: MAPE {mean(e):.2f}%, wrong side {misses[m]} (missed crossings {missed_high[m]})" for m, e in errors.items()))


if __name__ == "__main__":
    replay()
