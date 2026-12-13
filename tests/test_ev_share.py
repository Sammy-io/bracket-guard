"""EV share of a shared meter and the dashboard data: numbers from code, checked by hand."""
import pytest

from core import db
from core.ev_share import EVShareError, ev_kwh_for_cycle, ev_share, for_household
from core.history import before_after, cycle_series, usage_by_period
from core.tariffs import price


def test_demo1_ev_share_by_hand():
    s = ev_share(621.2, 160.1)
    # without the car: 300 x 0.05 + 161.1 x 0.10 - 2 support = 29.11 ; with it: 15 + 30 + 21.2 x 0.20 = 49.24
    assert s["bill_without_ev_jd"] == 29.11 and s["bill_jd"] == 49.24
    assert s["ev_jd"] == pytest.approx(20.13) and s["house_kwh"] == 461.1
    assert s["ev_pct_kwh"] == 25.8 and s["ev_pct_jd"] == 40.9      # a quarter of the kWh, 41% of the bill
    assert s["ev_pushes_over_600"] and s["support_lost_jd"] == 2.0
    assert s["dedicated_meter_offpeak_jd"] == pytest.approx(160.1 * 0.108, abs=0.01)


def test_incremental_share_sums_to_the_bill():
    for total, ev in ((250, 40), (480, 100), (650, 200), (900, 120), (100, 0)):
        s = ev_share(total, ev)
        assert s["ev_jd"] + s["bill_without_ev_jd"] == pytest.approx(s["bill_jd"], abs=0.011)
        assert s["bill_jd"] == price(total)["total_jd"]


def test_car_kwh_in_low_bracket_cost_little():
    s = ev_share(280, 30)                   # whole home in the 50-fils block, same support tier
    assert s["ev_fils_per_kwh"] == 50 and not s["ev_pushes_over_600"]


@pytest.mark.parametrize("total,ev", [(-1, 0), (100, -5), (100, 150), ("abc", 1), (float("nan"), 1)])
def test_bad_inputs_raise_clear_errors(total, ev):
    with pytest.raises(EVShareError):
        ev_share(total, ev)


def test_cycle_kwh_and_household_wrapper():
    assert ev_kwh_for_cycle(4.67, 30, 20) == pytest.approx(160.1)
    conn = db.connect(":memory:")
    db.seed_from_csv(conn)
    f = {"forecast_kwh": 621.2, "days_elapsed": 25, "days_left": 5, "daily_rate": 20.64, "planned_ev_kwh": 20}
    demo = for_household(db.get_household(conn, "DEMO-1"), f, month=11)
    assert demo["ok"] and demo["estimated_from"] == "household profile" and demo["ev_kwh"] == pytest.approx(160.1)
    no_ev = next(h for h in db.list_households(conn) if not db.get_household(conn, h)["has_ev"])
    assert for_household(db.get_household(conn, no_ev), f)["applies"] is False
    db.upsert_household(conn, "NEW", 3, True, profile={})
    est = for_household(db.get_household(conn, "NEW"), {**f, "planned_ev_kwh": 0}, month=12)
    assert est["ok"] and "rule of thumb" in est["estimated_from"]
    assert est["ev_kwh"] == pytest.approx(round(20.64 * 0.2, 2) * 30, abs=0.2)


def test_usage_by_period_and_edge_cases():
    rows = [{"read_on": "2026-10-01", "reading_kwh": 17809}, {"read_on": "2026-11-01", "reading_kwh": 18420},
            {"read_on": "2026-11-26", "reading_kwh": 18936}]
    p = usage_by_period(rows)
    assert [x["kwh"] for x in p] == [611, 516]
    assert p[0]["bill_jd"] == 47.2 and p[1]["partial"] and p[1]["bill_jd"] is None
    assert usage_by_period([]) == [] and usage_by_period(rows[:1]) == []
    assert usage_by_period([{"read_on": "x"}, {"reading_kwh": 3}]) == []


def test_a_gap_of_several_months_is_not_priced_as_one_bill():
    p = usage_by_period([{"read_on": "2026-01-01", "reading_kwh": 0}, {"read_on": "2026-03-01", "reading_kwh": 800}])
    assert p[0]["bill_jd"] is None and p[0]["partial"] and p[0]["label"] == "Jan 2026 (59 days)"


def test_cycle_series_and_before_after():
    u = {"baseline_on": "2026-11-01", "latest_on": "2026-11-26", "cycle_end": "2026-12-01", "kwh_so_far": 516}
    f = {"forecast_kwh": 621.2, "low": 610.7, "high": 631.7}
    plan = {"kwh_after": 596.5, "extra_cost_jd": 2.06}
    pts = cycle_series(u, f, plan)
    assert {p["series"] for p in pts} == {"Measured", "Forecast", "Forecast low", "Forecast high", "With the plan"}
    ba = before_after(f, plan)
    assert ba[0]["jd"] == 49.24 and ba[1]["jd"] == pytest.approx(price(596.5)["total_jd"] + 2.06)
