"""Build step 3: synthetic households. Generator is tested on a small made-up weather year;
the committed data/households.csv (from real Amman weather) is checked when present."""
import csv
import datetime as dt
import math
from collections import defaultdict
from pathlib import Path

import pytest

from data import make_households as mh

ROOT = Path(__file__).resolve().parents[1]


def fake_weather():
    rows, d = [], dt.date(2025, 12, 1)
    while d <= dt.date(2026, 11, 30):
        mean = 18 + 9 * math.sin(2 * math.pi * (d.timetuple().tm_yday - 105) / 365)
        rows.append({"date": d, "hdd": max(0.0, 18 - mean), "cdd": max(0.0, mean - 24)})
        d += dt.timedelta(days=1)
    return rows


@pytest.fixture(scope="module")
def rows():
    return mh.generate(fake_weather())


def monthly(rows, hid):
    m = defaultdict(float)
    for r in rows:
        if r["household_id"] == hid:
            m[r["date"].strftime("%Y-%m")] += r["total_kwh"]
    return {k: round(v, 2) for k, v in m.items()}


def demo1_checks(rows):
    m = monthly(rows, "DEMO-1")
    for month, kwh in {"2026-07": 680, "2026-08": 711, "2026-09": 625, "2026-10": 611}.items():
        assert m[month] == pytest.approx(kwh, abs=0.01)
    demo = [r for r in rows if r["household_id"] == "DEMO-1"]
    nov = [r for r in demo if r["date"].strftime("%Y-%m") == "2026-11"]
    so_far = sum(r["total_kwh"] for r in nov if r["date"].day <= 25)
    assert so_far == pytest.approx(516, abs=0.01)           # 18,936 - 18,420
    assert sum(r["total_kwh"] for r in nov) == pytest.approx(619, abs=0.01)
    assert [r["ev_kwh"] for r in nov if r["date"].day > 25] == [0, 0, 20, 0, 0]
    assert all(r["people"] == 4 and r["has_ev"] for r in demo)


def test_demo1_matches_claude_md(rows):
    demo1_checks(rows)


def test_fifty_households_plus_demo(rows):
    ids = {r["household_id"] for r in rows}
    assert len(ids) == 51 and "DEMO-1" in ids


def test_no_negative_loads_and_totals_add_up(rows):
    for r in rows:
        assert all(r[k] >= 0 for k in mh.LOADS), r
        assert r["total_kwh"] == pytest.approx(sum(r[k] for k in mh.LOADS), abs=0.011)


def test_generator_is_reproducible(rows):
    again = mh.generate(fake_weather())
    assert again == rows


def test_realistic_mix_of_brackets(rows):
    months = [v for hid in {r["household_id"] for r in rows} if hid != "DEMO-1"
              for v in monthly(rows, hid).values()]
    over_600 = sum(v > 600 for v in months) / len(months)
    under_300 = sum(v <= 300 for v in months) / len(months)
    assert 0.05 < over_600 < 0.4 and 0.1 < under_300 < 0.6


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(),
                    reason="data/households.csv not generated yet")
def test_committed_households_csv():
    with open(ROOT / "data" / "households.csv", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    assert list(raw[0]) == mh.COLUMNS
    parsed = []
    for r in raw:
        p = {k: float(r[k]) for k in mh.LOADS + ["total_kwh"]}
        p.update(household_id=r["household_id"], date=dt.date.fromisoformat(r["date"]),
                 people=int(r["people"]), has_ev=r["has_ev"] == "1")
        parsed.append(p)
    demo1_checks(parsed)


@pytest.mark.skipif(not (ROOT / "data" / "weather_amman.csv").exists(),
                    reason="data/weather_amman.csv not fetched yet")
def test_committed_weather_csv_covers_a_year():
    w = mh.load_weather()
    assert len(w) >= 365
    assert w[0]["date"] <= dt.date(2025, 12, 1) and w[-1]["date"] >= dt.date(2026, 11, 30)
