"""Download 12 months of real daily temperatures for Amman into data/weather_amman.csv.

Owner: Samira. Build step 3. Source: Open-Meteo Historical Weather API (ERA5 reanalysis).
Used ONLY to generate synthetic household data (data/make_households.py); the live agent
uses tools/weather.py.

    python data/fetch_weather_amman.py [--start 2025-12-01 --end 2026-11-30]
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.weather import AMMAN, degree_days  # noqa: E402

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
OUT = Path(__file__).resolve().parent / "weather_amman.csv"
COLUMNS = ["date", "t_min", "t_max", "t_mean", "hdd", "cdd"]


def fetch(start: str, end: str) -> list[dict]:
    params = {
        "latitude": AMMAN["latitude"], "longitude": AMMAN["longitude"], "timezone": AMMAN["timezone"],
        "start_date": start, "end_date": end,
        "daily": "temperature_2m_max,temperature_2m_min,temperature_2m_mean",
    }
    resp = requests.get(ARCHIVE_URL, params=params, timeout=30)
    resp.raise_for_status()
    daily = resp.json()["daily"]
    rows = []
    for d, hi, lo, mean in zip(daily["time"], daily["temperature_2m_max"],
                               daily["temperature_2m_min"], daily["temperature_2m_mean"]):
        if mean is None and hi is not None and lo is not None:
            mean = (hi + lo) / 2
        if mean is None:
            raise SystemExit(f"No temperature for {d}; pick an end date that the archive covers.")
        hdd, cdd = degree_days(mean)
        rows.append({"date": d, "t_min": lo, "t_max": hi, "t_mean": round(mean, 1), "hdd": hdd, "cdd": cdd})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2025-12-01")
    ap.add_argument("--end", default="2026-11-30")
    args = ap.parse_args()
    rows = fetch(args.start, args.end)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} days to {OUT}")


if __name__ == "__main__":
    main()
