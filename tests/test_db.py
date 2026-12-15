"""Build step 4: core/db.py on a real (in-memory) SQLite database."""
import datetime as dt
from pathlib import Path

import pytest

from core import db

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.upsert_household(c, "T-1", people=3, has_ev=False)
    return c


def test_schema_has_all_tables(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"households", "readings", "plans", "actions", "reports"} <= names


def test_household_roundtrip(conn):
    db.upsert_household(conn, "T-2", 4, True, profile={"ac": True}, protected=["fridge"])
    h = db.get_household(conn, "T-2")
    assert h["people"] == 4 and h["has_ev"] is True
    assert h["profile"] == {"ac": True} and h["protected"] == ["fridge"]
    assert db.get_household(conn, "nope") is None


@pytest.mark.parametrize("kwargs", [{"household_id": ""}, {"people": 0}, {"people": "4"},
                                    {"cycle_start_day": 31}])
def test_household_bad_input(conn, kwargs):
    args = {"household_id": "X", "people": 2, **kwargs}
    assert db.upsert_household(conn, **args)["ok"] is False


def test_add_reading_and_duplicate_is_harmless(conn):
    r1 = db.add_reading(conn, "T-1", 1000, "2026-11-01")
    r2 = db.add_reading(conn, "T-1", "1,000", "2026-11-01")
    assert r1["ok"] and r2["ok"] and r2["duplicate"] and r1["reading_id"] == r2["reading_id"]
    assert len(db.get_readings(conn, "T-1")) == 1


def test_arabic_digits_accepted(conn):
    assert db.add_reading(conn, "T-1", "١٨٩٣٦", "2026-11-26")["reading_kwh"] == 18936


@pytest.mark.parametrize("value", ["abc", "", None, "12a", float("nan"), True, -5])
def test_non_numbers_refused_with_message(conn, value):
    r = db.add_reading(conn, "T-1", value, "2026-11-01")
    assert r["ok"] is False and r["error"]


def test_lower_than_last_reading_refused(conn):
    db.add_reading(conn, "T-1", 1000, "2026-11-01")
    r = db.add_reading(conn, "T-1", 990, "2026-11-10")
    assert r["ok"] is False and "lower" in r["error"]


def test_higher_than_later_reading_refused(conn):
    db.add_reading(conn, "T-1", 1000, "2026-11-20")
    r = db.add_reading(conn, "T-1", 1100, "2026-11-10")
    assert r["ok"] is False and "later" in r["error"]


def test_implausible_jump_refused(conn):
    db.add_reading(conn, "T-1", 1000, "2026-11-01")
    r = db.add_reading(conn, "T-1", 10000, "2026-11-02")   # extra digit typo
    assert r["ok"] is False and "realistic" in r["error"]


def test_conflicting_same_day_reading_refused(conn):
    # 15 Dec: a HIGHER reading on the same day now replaces the stored one (a judge typing a new
    # reading for DEMO-1 on its demo day was refused before). A LOWER one is still refused.
    db.add_reading(conn, "T-1", 1000, "2026-11-01")
    assert db.add_reading(conn, "T-1", 995, "2026-11-01")["ok"] is False
    assert db.add_reading(conn, "T-1", 1005, "2026-11-01")["replaced"] is True


def test_unknown_household_and_bad_date(conn):
    assert db.add_reading(conn, "ghost", 1, "2026-11-01")["ok"] is False
    assert db.add_reading(conn, "T-1", 1, "26/11/2026")["ok"] is False


def test_cycle_bounds():
    assert db.cycle_bounds(dt.date(2026, 11, 26)) == (dt.date(2026, 11, 1), dt.date(2026, 12, 1))
    assert db.cycle_bounds(dt.date(2026, 12, 31)) == (dt.date(2026, 12, 1), dt.date(2027, 1, 1))
    assert db.cycle_bounds(dt.date(2026, 2, 10), 15) == (dt.date(2026, 1, 15), dt.date(2026, 2, 15))


def test_cycle_usage_with_start_reading(conn):
    db.add_reading(conn, "T-1", 900, "2026-10-01")
    db.add_reading(conn, "T-1", 1000, "2026-11-01")
    db.add_reading(conn, "T-1", 1300, "2026-11-16")
    u = db.cycle_usage(conn, "T-1")
    assert u["kwh_so_far"] == 300 and u["days_elapsed"] == 15 and u["days_left"] == 15
    assert u["previous_daily_rate"] == pytest.approx(100 / 31, abs=0.01)


def test_cycle_usage_interpolates_missing_start(conn):
    db.add_reading(conn, "T-1", 1000, "2026-10-27")
    db.add_reading(conn, "T-1", 1100, "2026-11-06")   # 10 kWh/day, so 1 Nov ~ 1050
    u = db.cycle_usage(conn, "T-1")
    assert u["baseline_kwh"] == pytest.approx(1050) and u["kwh_so_far"] == pytest.approx(50)
    assert u["note"]


def test_cycle_usage_no_readings(conn):
    assert db.cycle_usage(conn, "T-1")["ok"] is False


def test_approval_gate(conn):
    plan = db.create_plan(conn, "T-1", "2026-11-01", {"forecast_kwh": 619}, [{"id": "ev"}])
    pid = plan["plan_id"]
    for bad in (None, 9999, "x", True, pid):            # pid is still only 'proposed'
        with pytest.raises(db.ApprovalError):
            db.log_action(conn, bad, "send_reminder")
    assert db.decide_plan(conn, pid, "approved", decided_by="head of household")["ok"]
    a = db.log_action(conn, pid, "send_reminder", {"text": "charge at station"})
    assert a["ok"] and db.get_actions(conn, pid)[0]["payload"]["text"] == "charge at station"


def test_rejected_plan_never_acts(conn):
    pid = db.create_plan(conn, "T-1", "2026-11-01", {}, [])["plan_id"]
    db.decide_plan(conn, pid, "rejected", decided_by="head")
    with pytest.raises(db.ApprovalError):
        db.log_action(conn, pid, "log_plan")


def test_decision_only_once(conn):
    pid = db.create_plan(conn, "T-1", "2026-11-01", {}, [])["plan_id"]
    assert db.decide_plan(conn, pid, "rejected", "head")["ok"]
    assert db.decide_plan(conn, pid, "approved", "head")["ok"] is False
    assert db.decide_plan(conn, pid, "maybe", "head")["ok"] is False
    assert db.decide_plan(conn, 12345, "approved", "head")["ok"] is False


def test_save_report(conn):
    assert db.save_report(conn, "T-1", "2026-11-01", "2026-12-01", 599, 42.9, saved_jd=3.84)["ok"]


def test_file_database_persists(tmp_path):
    path = tmp_path / "x.db"
    c = db.connect(path)
    db.upsert_household(c, "P", 2)
    c.close()
    assert db.get_household(db.connect(path), "P")["people"] == 2


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_seed_demo1_matches_claude_md():
    c = db.connect(":memory:")
    res = db.seed_from_csv(c)
    assert res["ok"] and res["households"] == 51
    readings = {r["read_on"]: r["reading_kwh"] for r in db.get_readings(c, "DEMO-1")}
    assert readings["2026-11-01"] == 18420 and readings["2026-11-26"] == 18936
    assert max(readings) == "2026-11-26"                 # nothing from "the future"
    u = db.cycle_usage(c, "DEMO-1")
    assert (u["kwh_so_far"], u["days_elapsed"], u["days_left"]) == (516, 25, 5)
    assert db.seed_from_csv(c)["readings_added"] == 0    # re-running is safe
