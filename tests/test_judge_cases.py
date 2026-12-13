"""Regression cases for the competition demo and fresh inputs."""
import datetime as dt

import pytest

from core import db
from core.ev_share import EVShareError, ev_share
from core.forecast import ForecastError, forecast_cycle
from core.options import OptionsError, build_options
from core.simulator import simulate
from core.tariffs import price
from tests.test_agent import FakeWeather, Outbox, run_pipeline
from tests.test_options import DEMO1_PROFILE
from tools.registry import ToolContext, dispatch


@pytest.mark.parametrize("day,expected", [(1, 1.029), (4, 1.114), (10, 1.286), (13, 1.371), (14, 1.4), (22, 1.4)])
def test_weather_ramp_does_not_scale_the_planned_charge(day, expected):
    f = forecast_cycle(20 * day, day, 30 - day, past_degree_days=0, forecast_degree_days=200,
                       forecast_days=8, planned_ev_kwh=20)
    assert f["raw_weather_factor"] == 1.4 and f["weather_factor"] == expected
    assert f["forecast_kwh"] == round(20 * day + 20 * (30 - day) * expected + 20, 1)


def test_early_example_and_no_weather():
    f = forecast_cycle(90, 4, 27, past_degree_days=0, forecast_degree_days=200, forecast_days=16)
    assert f["forecast_kwh"] == 766.8
    assert forecast_cycle(90, 4, 27)["forecast_kwh"] == 697.5
    assert forecast_cycle(0, 0, 30, previous_daily_rate=18)["weather_factor"] == 1


@pytest.mark.parametrize("window", [True, float("inf"), 0.5, -1])
def test_bad_forecast_window(window):
    with pytest.raises(ForecastError):
        forecast_cycle(90, 4, 27, forecast_days=window)


def test_demo_rank_one_vs_max_savings():
    f = forecast_cycle(516, 25, 5, past_degree_days=60.5, forecast_degree_days=10, planned_ev_kwh=20)
    assert (f["weather_factor"], f["forecast_kwh"]) == (0.826, 621.2)
    p = build_options(f["forecast_kwh"], 5, profile=DEMO1_PROFILE, has_ev=True,
                      planned_ev_kwh=20, kwh_so_far=516)["plans"][0]
    assert (p["kwh_after"], p["saved_jd"], p["max_saving_under_limit_jd"]) == (596.5, 4.53, 5.59)
    assert p["co2_kg_saved"] == 2 and p["extra_cost_jd"] == 2.06
    assert p["bill_after_jd"] == price(p["kwh_after"])["total_jd"]


@pytest.mark.parametrize("ev,n", [(0, 0), (9.99, 0), (10, 1), (19.99, 1), (20, 1), (39.99, 2), (40, 2), (100, 3)])
def test_sessions_include_real_partial_topups_with_zero_ev_history(ev, n):
    profile = {"appliance_kwh_per_day_last_30d": {"ev": 0}}
    r = build_options(720, 3, profile=profile, has_ev=True, planned_ev_kwh=ev)
    assert len(r["options"]) == n
    for plan in r["plans"]:
        action = plan["actions"][0]
        assert action["kwh_off_meter"] <= ev
        assert action["extra_cost_jd"] == plan["extra_cost_jd"]
        assert f"{action['kwh_off_meter']:g} kWh" in action["title"]


def test_never_reverse_existing_usage():
    profile = {"ev": 20, "heating": 80, "water_heater": 5, "base": 30, "cooling": 0}
    r = build_options(623, 1, profile={"appliance_kwh_per_day_last_30d": profile},
                      kwh_so_far=602, has_ev=True)
    assert r["plans"] and all(p["kwh_after"] >= 602 for p in r["plans"] + r["options"])
    assert all(not p["reaches_limit"] for p in r["plans"])
    f = {"forecast_kwh": 623, "days_left": 1, "kwh_so_far": 602}
    s = simulate(f, profile, ev_shift_kwh=20, water_heater_hours=2, setpoint_delta_c=4)
    assert (s["kwh_after"], s["real_cut_kwh"], s["co2_kg_avoided"]) == (602, 1, 0.4)
    s = simulate(f, profile, weather_shift_c=6, ev_shift_kwh=20)
    assert s["baseline_kwh"] == s["kwh_after"] == 602
    assert s["saved_jd"] == s["public_charging_jd"] == 0


def test_finished_cycle_has_no_future_charging():
    f = forecast_cycle(602, 30, 0, planned_ev_kwh=20)
    assert f["forecast_kwh"] == 602 and f["planned_ev_kwh"] == 0
    assert simulate({**f, "planned_ev_kwh": 20}, {"ev": 20}, ev_shift_kwh=20)["ev_moved_kwh"] == 0


def test_small_excess_cannot_round_away_support_loss():
    f = forecast_cycle(600.04, 30, 0)
    assert f["forecast_kwh"] > 600 and price(f["forecast_kwh"])["support_jd"] == 0
    assert not build_options(600.04, 1)["under_limit"]
    r = build_options(620.04, 1, planned_ev_kwh=20, has_ev=True)
    assert not r["plans"][0]["reaches_limit"]
    s = simulate({"forecast_kwh": 620.04, "planned_ev_kwh": 20, "days_left": 1}, {}, ev_shift_kwh=20)
    assert not s["keeps_support"] and not s["under_limit"] and s["kwh_after"] > 600
    assert price(600)["total_jd"] == 43 and price(601)["total_jd"] == 45.2


def test_arabic_bare_protected_items():
    r = build_options(621.2, 5, profile=DEMO1_PROFILE, has_ev=True, protected=["السيارة", "السخان"])
    assert {o["kind"] for o in r["skipped"]} == {"ev_public", "water_heater"}


@pytest.mark.parametrize("amount,days", [(float("inf"), 5), (620, 2.5), (True, 1)])
def test_planner_rejects_invalid_inputs(amount, days):
    with pytest.raises(OptionsError):
        build_options(amount, days)


def test_ev_share_rejects_boolean():
    with pytest.raises(EVShareError):
        ev_share(600, True)


def test_reforecast_invalidates_ranked_plans():
    conn = db.connect(":memory:")
    db.seed_from_csv(conn)
    ctx = ToolContext(conn=conn, as_of=dt.date(2026, 11, 26), weather_session=FakeWeather(), notifier=Outbox())
    run_pipeline(ctx)
    assert ctx.options["DEMO-1"]["plans"]
    assert dispatch(ctx, "forecast_end_of_cycle", {"household_id": "DEMO-1", "planned_ev_kwh": 20})["ok"]
    assert "DEMO-1" not in ctx.options
    assert not dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "OK?"})["ok"]


def test_failed_schedule_notification_is_reported_honestly():
    conn = db.connect(":memory:")
    db.seed_from_csv(conn)
    ctx = ToolContext(conn=conn, as_of=dt.date(2026, 11, 26), weather_session=FakeWeather(),
                      notifier=lambda *a, **kw: {"ok": False, "error": "offline"})
    run_pipeline(ctx)
    proposal = dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "OK?"})
    pid = proposal["plan_id"]
    db.decide_plan(conn, pid, "approved", decided_by="test")
    ctx.awaiting_plan_id = None
    r = dispatch(ctx, "schedule_device", {"approved_plan_id": pid, "device": "heater", "schedule": "morning"})
    assert r["ok"] and not r["notified"] and "failed" in r["note"]
    assert db.get_actions(conn, pid)[0]["status"] == "failed"


def test_card_dashboard_and_report_agree_at_the_support_cliff():
    from core.history import before_after
    from reports.report import _figures
    f = {"forecast_kwh": 601.0}
    p = build_options(601, 1, profile={"appliance_kwh_per_day_last_30d": {"base": 9.6}})["plans"][0]
    assert p["kwh_after"] == 600.04 and p["bill_after_jd"] == 45.01
    assert before_after(f, p)[1] == {"case": "With the plan", "kwh": 600.04, "jd": 45.01}
    fig = _figures(None, {"forecast": f, "options": [p]})
    assert fig["after_kwh"] == 600.04 and fig["saved_jd"] == p["saved_jd"] == 0.19


def test_ev_topup_capped_before_pricing_and_describing_it():
    r = build_options(615.5, 1, has_ev=True, planned_ev_kwh=20, kwh_so_far=601)
    p = r["plans"][0]
    action = p["actions"][0]
    assert action["kwh_off_meter"] == p["kwh_off_meter"] == 14.5
    assert action["extra_cost_jd"] == p["extra_cost_jd"] == 1.49
    assert "14.5 kWh" in action["how"] and "14.5 kWh" in action["title"]


def test_english_report_marks_arabic_notifications_without_corrupting_the_log():
    from reports.report import _action_text
    payload = {"text": "اشحن السيارة", "when": "الصبح"}
    assert _action_text(payload) == "Arabic notification (original text in the action log)"
    assert payload["text"] == "اشحن السيارة"
    assert _action_text({"text": "Charge", "when": "05:00"}) == "Charge (05:00)"

@pytest.mark.parametrize("change", ["reading", "note", "date"])
def test_changing_inputs_invalidates_approval(monkeypatch, change):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=60).run()
    app.sidebar.button[0].click().run()
    assert not app.exception and any(b.label == "Approve" for b in app.button)
    if change == "reading":
        app.sidebar.text_input[0].set_value("18937").run()
    elif change == "note":
        app.sidebar.text_input[1].set_value("No car charge this week").run()
    else:
        app.sidebar.date_input[0].set_value(dt.date(2026, 11, 27)).run()
    assert not app.exception
    assert any("inputs changed" in w.value for w in app.warning)
    assert not any(b.label == "Approve" for b in app.button)
    assert "agent" not in app.session_state


def test_dashboard_weather_comparison_keeps_the_proposal(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=60).run()
    app.sidebar.button[0].click().run()
    assert not app.exception
    plan_id = app.session_state["result"]["plan_id"]
    assert any(m.label == "Experimental forecast" for m in app.metric)
    app.sidebar.radio[0].set_value("ar").run()
    assert not app.exception
    assert any(m.label == "توقّع تجريبي" for m in app.metric)
    assert app.session_state["result"]["plan_id"] == plan_id
    next(b for b in app.button if b.label == "رفض").click().run()
    assert not app.exception and app.session_state["last_decision"] == "rejected"
    assert not any("قبل وبعد الخطة" in s.value for s in app.subheader)
