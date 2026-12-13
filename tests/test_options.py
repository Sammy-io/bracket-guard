"""Build step 5: core/options.py. CO2 only for real cuts; protected items are never touched."""
import pytest

from core.options import OptionsError, build_options, evaluate
from core.tariffs import price

DEMO1_PROFILE = {"appliance_kwh_per_day_last_30d":
                 {"base": 9.33, "water_heater": 3.23, "heating": 3.2, "cooling": 0.0, "ev": 4.67}}


def demo(**kw):
    args = dict(profile=DEMO1_PROFILE, daily_rate=20.64, has_ev=True)
    args.update(kw)
    return build_options(619.2, 5, **args)


def test_demo1_best_plan_is_one_public_charge():
    r = demo()
    best = r["plans"][0]
    assert [(a["kind"], a["level"]) for a in best["actions"]] == [("ev_public", 1)]
    assert best["kwh_after"] == pytest.approx(599.2)
    assert best["saved_jd"] == pytest.approx(3.84, abs=0.05)     # CLAUDE.md: ~JD 3.84
    assert best["co2_kg_saved"] == 0                             # moved, not saved
    assert best["reaches_limit"]


def test_demo1_also_offers_a_real_cut_plan_with_co2():
    r = demo()
    real = [p for p in r["plans"] if p["real_cut_kwh"] > 0]
    assert real and real[0]["co2_kg_saved"] == pytest.approx(real[0]["real_cut_kwh"] * 0.435, abs=0.1)


def test_ev_option_saves_money_not_co2():
    ev = [o for o in demo()["options"] if o["kind"] == "ev_public"][0]
    assert ev["real_cut_kwh"] == 0 and ev["co2_kg_saved"] == 0 and ev["extra_cost_jd"] == pytest.approx(2.06)


def test_real_cut_co2_matches_claude_md_rule():
    # 19 kWh of real cuts at 0.435 kg/kWh -> 8.3 kg, and staying at 600 saves JD 5.80 from 619
    action = {"kwh_off_meter": 19, "real_cut_kwh": 19, "extra_cost_jd": 0}
    e = evaluate(619, [action])
    assert e["co2_kg_saved"] == pytest.approx(8.3, abs=0.05) and e["saved_jd"] == pytest.approx(5.80)


def test_protected_items_are_skipped():
    r = demo(protected=["car", "Heating"])
    kinds = {a["kind"] for p in r["plans"] for a in p["actions"]}
    assert "ev_public" not in kinds and "heating_setpoint" not in kinds
    assert {s["kind"] for s in r["skipped"]} == {"ev_public", "heating_setpoint"}


def test_when_nothing_reaches_the_limit_best_partial_plan_is_flagged():
    r = demo(protected=["car"])
    assert r["plans"] and not r["plans"][0]["reaches_limit"]
    assert r["plans"][0]["kwh_after"] < 619.2


def test_under_limit_needs_no_plan():
    r = build_options(560, 5, profile=DEMO1_PROFILE, daily_rate=20, has_ev=True)
    assert r["under_limit"] and r["plans"] == []


def test_cycle_over_returns_note():
    r = build_options(611, 0, profile=DEMO1_PROFILE, daily_rate=20, has_ev=True)
    assert r["plans"] == [] and "ended" in r["note"]


def test_unknown_profile_uses_estimate_and_flags_it():
    r = build_options(640, 10, profile=None, daily_rate=21, has_ev=False, month=7)
    assert r["estimated"] is True
    kinds = {o["kind"] for o in r["options"]}
    assert "cooling_setpoint" in kinds and "heating_setpoint" not in kinds and "ev_public" not in kinds


def test_plan_savings_are_priced_jointly_not_summed():
    for p in demo()["plans"]:
        assert p["bill_after_jd"] == price(p["kwh_after"])["total_jd"]
        assert p["saved_jd"] == pytest.approx(p["bill_before_jd"] - p["bill_after_jd"] - p["extra_cost_jd"], abs=0.01)


def test_ranking_prefers_least_discomfort():
    plans = [p for p in demo()["plans"] if p["reaches_limit"]]
    assert [p["discomfort"] for p in plans] == sorted(p["discomfort"] for p in plans)


@pytest.mark.parametrize("args", [("x", 5), (619, "y"), (-1, 5), (619, -2), (float("nan"), 5)])
def test_bad_input(args):
    with pytest.raises(OptionsError):
        build_options(*args)


def test_planned_ev_charge_can_be_moved_to_public_station():
    # a household with no EV history but a 20 kWh charge planned: the charge itself is movable
    without = build_options(615, 5, daily_rate=20, has_ev=True, profile=None)
    with_planned = build_options(615, 5, daily_rate=20, has_ev=True, profile=None, planned_ev_kwh=20)
    count = lambda r: sum(1 for o in r["options"] if o["kind"] == "ev_public")
    assert count(with_planned) >= count(without)
    assert count(with_planned) >= 1


def test_kinds_to_avoid_reads_edit_notes():
    from core.options import kinds_to_avoid
    assert kinds_to_avoid("don't touch the heater") == ["heating_setpoint"]
    assert kinds_to_avoid("leave the water heater alone") == ["water_heater"]
    assert kinds_to_avoid("please lower the heater more") == []
    assert set(kinds_to_avoid("no AC changes, keep the car at home")) == {"cooling_setpoint", "ev_public"}
    assert kinds_to_avoid("no changes, go back to place") == []


def test_any_heater_means_both_heaters():
    from core.options import kinds_to_avoid
    assert set(kinds_to_avoid("don't touch any heater")) == {"heating_setpoint", "water_heater"}
    assert set(kinds_to_avoid("leave all heaters alone")) == {"heating_setpoint", "water_heater"}
    assert kinds_to_avoid("don't touch the heater") == ["heating_setpoint"]


def _profile(**kw):
    return {"appliance_kwh_per_day_last_30d": {"base": 0, "water_heater": 0, "heating": 0, "cooling": 0, "ev": 0, **kw}}


def test_never_moves_more_than_the_car_still_has_to_charge():
    # only 10 kWh of charging left: 615 -> 605, not 595, so this plan does not stay under 600
    best = build_options(615, 1, profile=_profile(ev=10), has_ev=True)["plans"][0]
    assert best["kwh_after"] == 605 and best["reaches_limit"] is False
    assert best["actions"][0]["how"].startswith("10 kWh in total")


def test_just_over_600_is_not_rounded_into_success():
    best = build_options(601, 1, profile=_profile(base=9.6))["plans"][0]      # really 600.04 kWh
    assert best["reaches_limit"] is False and best["bill_after_jd"] == 45.01


def test_a_plan_never_goes_below_the_meter_reading():
    r = build_options(615.5, 1, profile=_profile(ev=14.5), has_ev=True, planned_ev_kwh=5.5, kwh_so_far=601)
    assert r["plans"][0]["kwh_after"] == 601 and not r["plans"][0]["reaches_limit"]
    from core.simulator import simulate
    s = simulate({"forecast_kwh": 615.5, "days_left": 1, "planned_ev_kwh": 5.5, "kwh_so_far": 601},
                 _profile(ev=14.5)["appliance_kwh_per_day_last_30d"], ev_shift_kwh=20)
    assert s["kwh_after"] == 601 and not s["under_limit"]


def test_curly_apostrophe_from_a_phone_is_honoured():
    from core.options import kinds_to_avoid
    assert kinds_to_avoid(f"Don{chr(0x2019)}t touch the heater") == ["heating_setpoint"]
    assert kinds_to_avoid(f"don{chr(0x2019)}t move the car") == ["ev_public"]
