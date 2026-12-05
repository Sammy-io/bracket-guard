"""Build step 4: core/forecast.py."""
import pytest

from core.forecast import ForecastError, forecast_cycle, weather_factor
from core.tariffs import cost_of_crossing


def test_demo1_forecast_without_weather():
    f = forecast_cycle(516, 25, 5)
    assert f["daily_rate"] == pytest.approx(20.64)
    assert f["forecast_kwh"] == pytest.approx(619.2)
    assert f["weather_used"] is False and f["weather_factor"] == 1.0
    assert f["low"] == pytest.approx(516 + 103.2 * 0.9, abs=0.05)
    assert f["high"] == pytest.approx(516 + 103.2 * 1.1, abs=0.05)
    assert cost_of_crossing(f["forecast_kwh"]) == pytest.approx(5.8, abs=0.05)


def test_formula_with_weather_and_ev():
    # 10 dd/day so far, 12 dd/day forecast -> factor 1.2
    f = forecast_cycle(300, 10, 20, past_degree_days=100, forecast_degree_days=84,
                       forecast_days=7, planned_ev_kwh=20)
    assert f["weather_factor"] == pytest.approx(1.2)
    assert f["forecast_kwh"] == pytest.approx(300 + 30 * 20 * 1.2 + 20)


@pytest.mark.parametrize("past, future, expected", [
    (100, 1000, 1.4),     # much colder ahead -> capped
    (100, 10, 0.7),       # much milder ahead -> floored
    (0, 0, 1.0),          # mild then mild -> no change
    (5, 3, 1.0),          # both under 1 dd/day -> treated as mild
])
def test_weather_factor_clamp_and_mild(past, future, expected):
    assert weather_factor(past, 10, future, 10) == pytest.approx(expected)


def test_weather_factor_missing_is_none():
    assert weather_factor(None, 10, 5, 5) is None
    assert weather_factor(10, 0, 5, 5) is None


def test_new_cycle_uses_previous_rate():
    f = forecast_cycle(0, 0, 30, previous_daily_rate=15)
    assert f["forecast_kwh"] == pytest.approx(450) and f["rate_source"] == "previous readings"


def test_few_days_without_history_still_forecasts():
    f = forecast_cycle(40, 2, 28)
    assert f["forecast_kwh"] == pytest.approx(600) and "less reliable" in f["rate_source"]


def test_last_day_forecast_is_what_is_on_the_meter():
    f = forecast_cycle(611, 30, 0)
    assert f["forecast_kwh"] == f["low"] == f["high"] == 611


@pytest.mark.parametrize("args", [(-1, 10, 5), ("x", 10, 5), (100, 2.5, 5), (100, 10, None),
                                  (0, 0, 30), (float("nan"), 10, 5)])
def test_bad_input_raises_forecast_error(args):
    with pytest.raises(ForecastError):
        forecast_cycle(*args)
