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
