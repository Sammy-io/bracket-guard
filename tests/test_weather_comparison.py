"""The weather comparison must leave the actual planning forecast intact."""
import pytest

from core.forecast import ForecastError, forecast_cycle, heating_cooling_projection
from tools.check_forecast import _prior_share


def test_early_comparison_scales_only_sensitive_use_and_preserves_original():
    f = forecast_cycle(80, 4, 26, past_degree_days=4, forecast_degree_days=260, planned_ev_kwh=20)
    before = f.copy()
    assert f["weather_factor"] == 1.114
    assert heating_cooling_projection(f, 0) == 620
    assert heating_cooling_projection(f, 0.25) == 672
    assert heating_cooling_projection(f, 1) == 828
    assert f == before


def test_demo_weather_decrease_and_ev():
    f = forecast_cycle(516, 25, 5, past_degree_days=60.5, forecast_degree_days=10, planned_ev_kwh=20)
    assert f["forecast_kwh"] == 621.2
    assert heating_cooling_projection(f, 0.25) == 634.7
    assert heating_cooling_projection(f, 1) == f["forecast_kwh"]


def test_previous_readings_still_define_rate():
    f = forecast_cycle(40, 2, 28, previous_daily_rate=10, past_degree_days=2, forecast_degree_days=100)
    assert heating_cooling_projection(f, 0.5) == 376


def test_missing_weather_or_closed_cycle():
    f = forecast_cycle(12.29, 3, 28, planned_ev_kwh=20)
    assert heating_cooling_projection(f, 0.25) == f["forecast_kwh"]
    closed = forecast_cycle(600.04, 30, 0, planned_ev_kwh=20)
    assert heating_cooling_projection(closed, 0.25) == 600.04


def test_replay_keeps_unrounded_meter_delta_and_tariff_boundary():
    f = forecast_cycle(200.01, 10, 20, past_degree_days=10, forecast_degree_days=100)
    assert heating_cooling_projection(f, 0, metered_kwh=200.01) == pytest.approx(600.03)


@pytest.mark.parametrize("bad", [-0.1, 1.1, True, None, float("nan"), float("inf")])
def test_invalid_share_is_rejected_even_without_weather(bad):
    with pytest.raises(ForecastError):
        heating_cooling_projection(forecast_cycle(20, 1, 29), bad)


def test_replay_uses_only_history_in_preceding_30_calendar_days():
    history = [
        ("2026-01-01", 100, 100),  # more than 30 days ago
        ("2026-01-02", 10, 5),
        ("2026-01-31", 15, 0),
        ("2026-02-01", 100, 100),  # first unobserved day
        ("2026-02-02", 100, 100),
    ]
    assert _prior_share(history, "2026-02-01") == 0.2
    assert _prior_share(history, "2026-01-01") == 0
