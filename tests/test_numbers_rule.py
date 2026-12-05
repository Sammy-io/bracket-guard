"""Hard rule 5: figures the agent writes to the household must come from tool results."""
from tools.registry import unsupported_numbers

PLAN = {"kwh_after": 596.4, "saved_jd": 4.53, "co2_kg_saved": 2.0, "forecast_kwh": 621.2,
        "how": "1 x 20 kWh at a public station, 103 fils/kWh"}


def test_exact_and_honestly_rounded_figures_pass():
    msg = "Forecast 621 kWh. After the plan 596 kWh (596.4), saves JD 4.53 and 2 kg CO2. 103 fils/kWh."
    assert unsupported_numbers(msg, PLAN) == []


def test_times_dates_and_small_counts_are_ignored():
    assert unsupported_numbers("Charge on 28 Nov before 2 pm, start 05:00 on 2026-11-28, 2 hours less", PLAN) == []


def test_invented_or_misrounded_figures_are_caught():
    assert unsupported_numbers("After the plan 597 kWh, saves JD 4.60", PLAN) == ["597", "4.60"]


def test_tariff_limits_count_as_tool_figures():
    from tools.registry import TARIFF_FIGURES
    assert unsupported_numbers("Stay under 600 kWh; above 300 kWh it costs 100 fils", TARIFF_FIGURES) == []
