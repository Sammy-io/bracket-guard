"""Generate synthetic household consumption: 50 households + DEMO-1, daily kWh by appliance.

Owner: Samira. Build step 3. All households are fictional (CLAUDE.md hard rule 3).
Driven by the REAL Amman temperatures in data/weather_amman.csv (heating/cooling load
follows degree-days), with a fixed random seed so the file is reproducible.

    python data/fetch_weather_amman.py     # once, needs internet
    python data/make_households.py         # writes data/households.csv

DEMO-1 (the "try this first" case in CLAUDE.md) is calibrated to exact monthly totals:
Jul 680, Aug 711, Sep 625, Oct 611 kWh, and 516 kWh from 1 to 25 Nov (meter 18,420 on
1 Nov -> 18,936 on 26 Nov). It charges a BYD Dolphin at home in 20 kWh sessions.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import random
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEATHER = HERE / "weather_amman.csv"
OUT = HERE / "households.csv"
SEED = 2026
N_HOUSEHOLDS = 50

COLUMNS = ["household_id", "date", "people", "has_ev", "base_kwh", "water_heater_kwh",
           "heating_kwh", "cooling_kwh", "ev_kwh", "total_kwh"]
LOADS = ["base_kwh", "water_heater_kwh", "heating_kwh", "cooling_kwh", "ev_kwh"]

# DEMO-1 monthly targets (kWh). Jul-Oct and Nov 1-25 come from CLAUDE.md; the other
# months are plausible values for the same home (cold winter with electric heating).
DEMO1_MONTHS = {
    "2025-12": 575, "2026-01": 640, "2026-02": 590, "2026-03": 505, "2026-04": 440,
    "2026-05": 470, "2026-06": 590, "2026-07": 680, "2026-08": 711, "2026-09": 625,
    "2026-10": 611,
}
DEMO1_NOV_SO_FAR = ("2026-11-01", "2026-11-25", 516)
# What happens on 26-30 Nov if no plan is applied: the same daily rate (20.64 kWh/day),
# so the cycle ends at 619 kWh, including one 20 kWh home charge on 28 Nov that the
# plan can move to a public station.
DEMO1_NOV_REST = ("2026-11-30", 103)
DEMO1_NOV_REST_EV_DAY = "2026-11-28"
DEMO1_EV_SESSION_KWH = 20.0
DEMO1_EV_EVERY_DAYS = 4


def load_weather(path: Path = WEATHER) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"{path.name} not found. Run: python data/fetch_weather_amman.py")
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["date"] = dt.date.fromisoformat(r["date"])
        r["hdd"] = float(r["hdd"])
        r["cdd"] = float(r["cdd"])
    return rows


def make_profile(rng: random.Random, hid: str) -> dict:
    people = rng.choices(range(1, 9), weights=[4, 10, 14, 20, 20, 15, 10, 7])[0]
    return {
        "household_id": hid,
        "people": people,
        "has_ev": rng.random() < 0.18,
        "electric_water_heater": rng.random() < 0.65,   # the rest use solar or gas
        "electric_heating": rng.random() < 0.45,        # split AC / electric heater vs gas/diesel
        "ac_units": rng.choices([0, 1, 2, 3], weights=[20, 35, 30, 15])[0],
        "base_per_person": rng.uniform(0.9, 1.5),
        "heat_k": rng.uniform(0.9, 1.7),    # kWh per heating degree-day
        "cool_k": rng.uniform(0.8, 1.6),    # kWh per cooling degree-day per AC unit
        "ev_session": rng.uniform(12, 24),
        "ev_every": rng.choice([2, 3, 4, 5]),
        "ev_phase": rng.randrange(5),
    }


def daily_loads(p: dict, day: dict, idx: int, rng: random.Random) -> dict:
    n = lambda: rng.uniform(0.88, 1.12)  # noqa: E731  daily noise
    base = (2.4 + p["base_per_person"] * p["people"]) * n()
    if p["electric_water_heater"]:
        wh = 0.55 * p["people"] * (1 + day["hdd"] / 15) * n()
    else:
        wh = 0.0
    heating = p["heat_k"] * day["hdd"] * n() if p["electric_heating"] else 0.0
    cooling = p["ac_units"] * p["cool_k"] * day["cdd"] * n()
    ev = p["ev_session"] if p["has_ev"] and (idx + p["ev_phase"]) % p["ev_every"] == 0 else 0.0
    return {"base_kwh": base, "water_heater_kwh": wh, "heating_kwh": heating,
            "cooling_kwh": cooling, "ev_kwh": ev}


def _round_to_target(rows: list[dict], target: float) -> None:
    """Round every load to 0.01 kWh and make the rows sum exactly to target (fix on base)."""
    for r in rows:
        for k in LOADS:
            r[k] = round(r[k], 2)
    diff = round(target - sum(r[k] for r in rows for k in LOADS), 2)
    rows[-1]["base_kwh"] = round(rows[-1]["base_kwh"] + diff, 2)


def _scale_non_ev(rows: list[dict], target: float) -> float:
    ev = sum(r["ev_kwh"] for r in rows)
    other = sum(r[k] for r in rows for k in LOADS if k != "ev_kwh")
    factor = (target - ev) / other
    for r in rows:
        for k in LOADS:
            if k != "ev_kwh":
                r[k] *= factor
    return factor


def make_demo1(weather: list[dict], rng: random.Random) -> list[dict]:
    p = {"household_id": "DEMO-1", "people": 4, "has_ev": True, "electric_water_heater": True,
         "electric_heating": True, "ac_units": 2, "base_per_person": 1.2, "heat_k": 1.3,
         "cool_k": 1.2, "ev_session": DEMO1_EV_SESSION_KWH, "ev_every": DEMO1_EV_EVERY_DAYS,
         "ev_phase": 0}
    rows = []
    for i, day in enumerate(weather):
        r = daily_loads(p, day, i, rng)
        r.update(household_id="DEMO-1", date=day["date"], people=4, has_ev=True)
        rows.append(r)

    by_month = defaultdict(list)
    for r in rows:
        by_month[r["date"].strftime("%Y-%m")].append(r)
    for month, target in DEMO1_MONTHS.items():
        if month in by_month:
            _scale_non_ev(by_month[month], target)
            _round_to_target(by_month[month], target)

    start, end, target = DEMO1_NOV_SO_FAR
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    so_far = [r for r in rows if s <= r["date"] <= e]
    if so_far:
        _scale_non_ev(so_far, target)
        _round_to_target(so_far, target)

    rest_end, rest_target = DEMO1_NOV_REST
    re_ = dt.date.fromisoformat(rest_end)
    rest = [r for r in rows if e < r["date"] <= re_]
    if rest:
        for r in rest:
            r["ev_kwh"] = DEMO1_EV_SESSION_KWH if r["date"].isoformat() == DEMO1_NOV_REST_EV_DAY else 0.0
        _scale_non_ev(rest, rest_target)
        _round_to_target(rest, rest_target)
    return rows


def generate(weather: list[dict], seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for h in range(1, N_HOUSEHOLDS + 1):
        p = make_profile(rng, f"HH-{h:02d}")
        for i, day in enumerate(weather):
            r = daily_loads(p, day, i, rng)
            for k in LOADS:
                r[k] = round(r[k], 2)
            r.update(household_id=p["household_id"], date=day["date"],
                     people=p["people"], has_ev=p["has_ev"])
            out.append(r)
    out.extend(make_demo1(weather, random.Random(seed + 1)))
    for r in out:
        r["total_kwh"] = round(sum(r[k] for k in LOADS), 2)
    return out


def write(rows: list[dict], path: Path = OUT) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({**{k: r[k] for k in COLUMNS},
                        "date": r["date"].isoformat(), "has_ev": int(r["has_ev"])})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weather", type=Path, default=WEATHER)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    rows = generate(load_weather(args.weather))
    write(rows, args.out)
    print(f"wrote {len(rows)} rows ({N_HOUSEHOLDS} households + DEMO-1) to {args.out}")


if __name__ == "__main__":
    main()
