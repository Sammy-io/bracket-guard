"""What-if simulator (Dashboard): pure core/ math, checked by hand."""
import pytest

from core.options import build_options
from core.simulator import SimulatorError, ev_available_kwh, simulate
from core.tariffs import price

F = {"forecast_kwh": 621.2, "days_left": 5, "planned_ev_kwh": 20.0}      # DEMO-1-like
B = {"base": 8.0, "water_heater": 4.0, "heating": 5.0, "cooling": 0.0, "ev": 4.67}


def test_no_sliders_is_the_baseline():
    s = simulate(F, B)
    assert s["kwh_after"] == s["baseline_kwh"] == 621.2
    assert s["saved_jd"] == 0 and s["co2_kg_avoided"] == 0 and s["bill_after_jd"] == price(621.2)["total_jd"]
    assert not s["under_limit"] and not s["keeps_support"]


def test_moving_the_car_saves_money_not_co2():
    s = simulate(F, B, ev_shift_kwh=40)
    assert s["ev_moved_kwh"] == 40 and s["kwh_after"] == 581.2 and s["co2_kg_avoided"] == 0
    station = round(40 * 0.103, 2)                                           # public off-peak 103 fils
    assert s["public_charging_jd"] == station
    assert s["saved_jd"] == round(price(621.2)["total_jd"] - price(581.2)["total_jd"] - station, 2)
    assert s["under_limit"] and s["keeps_support"] and s["support_jd"] == 2.0


def test_car_shift_is_capped_at_what_is_left_to_charge():
    assert ev_available_kwh(B, 5, 20) == 43.4                               # 4.67 x 5 + 20
    assert simulate(F, B, ev_shift_kwh=200)["ev_moved_kwh"] == 43.4
    assert simulate(F, {**B, "ev": 0}, ev_shift_kwh=50, )["ev_moved_kwh"] == 20  # only the planned charge


def test_water_heater_matches_the_plan_rule():
    s = simulate(F, B, water_heater_hours=1)                                # 2 kW x 1 h x 5 days
    assert s["water_heater_cut_kwh"] == 10.0 and s["co2_kg_avoided"] == round(10 * 0.435, 1)
    assert simulate(F, B, water_heater_hours=4)["water_heater_cut_kwh"] == 10.0   # max half of 4 kWh/day


def test_setpoint_matches_the_options_module():
    """Same rule as the agent's plan options: 8 % of heating per degree."""
    s = simulate(F, B, setpoint_delta_c=2)
    assert s["setpoint_cut_kwh"] == round(5.0 * 0.08 * 2 * 5, 1) == 4.0
    opts = build_options(621.2, 5, profile={"appliance_kwh_per_day_last_30d": B}, has_ev=True)
    heat2 = next(o for o in opts["options"] if o["kind"] == "heating_setpoint" and o["level"] == 2)
    assert heat2["real_cut_kwh"] == s["setpoint_cut_kwh"]


@pytest.mark.parametrize("shift,heat_change", [(-3, +6.0), (3, -6.0), (0, 0.0)])
def test_weather_changes_the_baseline_not_the_savings(shift, heat_change):
    s = simulate(F, B, weather_shift_c=shift)        # colder: heating load up 8 %/°C x 5 kWh/day x 5 days
    assert s["weather_kwh"] == heat_change and s["baseline_kwh"] == round(621.2 + heat_change, 1)
    assert s["saved_jd"] == 0 and s["co2_kg_avoided"] == 0


def test_warmer_summer_raises_cooling():
    summer = {**B, "heating": 0.0, "cooling": 6.0}
    assert simulate(F, summer, weather_shift_c=2)["weather_kwh"] == round(6 * 0.16 * 5, 1)


@pytest.mark.parametrize("kwh,total", [(600, 43.00), (611, 47.20), (619, 48.80), (711, 67.20)])
def test_bills_use_the_exact_brackets(kwh, total):
    s = simulate({"forecast_kwh": kwh, "days_left": 0}, B)
    assert s["bill_after_jd"] == total
    assert s["under_limit"] == (kwh <= 600) and s["keeps_support"] == (kwh <= 600)


def test_badge_switches_exactly_at_600():
    f = {"forecast_kwh": 610.0, "days_left": 5}
    assert simulate(f, B, ev_shift_kwh=10)["under_limit"]                    # 600.0 -> under
    assert not simulate(f, B, ev_shift_kwh=5)["under_limit"]                 # 605.0 -> over


def test_combined_cuts_are_priced_jointly():
    s = simulate(F, B, ev_shift_kwh=20, water_heater_hours=1, setpoint_delta_c=1)
    assert s["kwh_after"] == round(621.2 - 20 - 10 - 2, 1)
    assert s["bill_after_jd"] == price(s["kwh_after"])["total_jd"]


@pytest.mark.parametrize("kw", [{"ev_shift_kwh": "abc"}, {"weather_shift_c": float("nan")}])
def test_bad_slider_values_raise_a_clear_error(kw):
    with pytest.raises(SimulatorError):
        simulate(F, B, **kw)


def test_out_of_range_values_are_clamped_and_never_negative():
    s = simulate({"forecast_kwh": 50, "days_left": 30}, B, water_heater_hours=99, setpoint_delta_c=99,
                 ev_shift_kwh=-5, weather_shift_c=99)
    assert s["kwh_after"] >= 0 and s["ev_moved_kwh"] == 0


def test_missing_forecast_is_a_clear_error():
    with pytest.raises(SimulatorError, match="forecast"):
        simulate({}, B)


def test_support_amount_is_the_real_one():
    small = simulate({"forecast_kwh": 171.6, "days_left": 0}, B)
    assert small["support_jd"] == 2.5 and small["keeps_support"]                # 51-200 kWh tier
    assert simulate({"forecast_kwh": 40, "days_left": 0}, B)["support_jd"] == 0  # no support under 51


def test_gemini_stopping_mid_run_is_marked_once():
    from types import SimpleNamespace as NS
    from agent.loop import Agent
    from core import db
    from tests.test_agent import AS_OF, FakeWeather, Outbox, call, reply
    import pathlib, tempfile
    conn = db.connect(pathlib.Path(tempfile.mkdtemp()) / "x.db")
    db.seed_from_csv(conn)

    class OneThenDown:
        models = None
        def __init__(self):
            self.models, self.n = self, 0
        def generate_content(self, model, contents, config):
            self.n += 1
            if self.n == 1:
                return reply(call("get_household", household_id="DEMO-1"))
            raise ConnectionError("network down")

    r = Agent(conn, AS_OF, client=OneThenDown(), notifier=Outbox(), weather_session=FakeWeather()).run("DEMO-1")
    tools = [s["tool"] for s in r["steps"]]
    assert tools.count("switch_to_fallback") == 1 and tools.index("switch_to_fallback") == 1
    assert r["status"] == "awaiting_approval" and r.get("fallback")
