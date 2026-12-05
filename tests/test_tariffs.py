"""Build step 2: tariff maths. The check values come straight from CLAUDE.md."""
import pytest

from core.tariffs import (
    TariffError, bracket, cost_of_crossing, emission_factor, ev_period, ev_rate,
    next_threshold_kwh, price, support_jd, load_tariffs,
)


@pytest.mark.parametrize("kwh, total", [(600, 43.00), (611, 47.20), (619, 48.80), (711, 67.20)])
def test_claude_md_check_values(kwh, total):
    assert price(kwh)["total_jd"] == pytest.approx(total)


@pytest.mark.parametrize("kwh, energy, support, total, br", [
    (0, 0.0, 0.0, 0.0, 1),
    (50, 2.5, 0.0, 2.5, 1),
    (51, 2.55, 2.5, 0.05, 1),
    (100, 5.0, 2.5, 2.5, 1),
    (200, 10.0, 2.5, 7.5, 1),
    (201, 10.05, 2.0, 8.05, 1),
    (300, 15.0, 2.0, 13.0, 1),
    (301, 15.1, 2.0, 13.1, 2),
    (516, 36.6, 2.0, 34.6, 2),
    (601, 45.2, 0.0, 45.2, 3),
])
def test_price_breakdown(kwh, energy, support, total, br):
    p = price(kwh)
    assert p["energy_jd"] == pytest.approx(energy)
    assert p["support_jd"] == pytest.approx(support)
    assert p["total_jd"] == pytest.approx(total)
    assert p["bracket"] == br


def test_first_600_always_cost_the_same():
    # Progressive: going over 600 only adds 0.200 per extra kWh plus the lost support.
    assert price(700)["energy_jd"] - price(600)["energy_jd"] == pytest.approx(20.0)


def test_crossing_600_loses_support():
    assert support_jd(600) == 2.0
    assert support_jd(600.5) == 0.0
    assert price(601)["total_jd"] - price(600)["total_jd"] == pytest.approx(2.2)


def test_demo1_cost_of_crossing():
    # CLAUDE.md demo: forecast ~619 kWh costs JD 5.80 more than staying at 600.
    assert cost_of_crossing(619) == pytest.approx(5.80)
    assert cost_of_crossing(600) == 0.0
    assert cost_of_crossing(450) == 0.0


def test_fractional_kwh():
    assert price(300.5)["bracket"] == 2
    assert price(300.5)["energy_jd"] == pytest.approx(15.05)


def test_bill_never_negative():
    # 51 kWh: energy 2.55 minus support 2.5 = 0.05, still >= 0
    for kwh in range(0, 1000, 7):
        assert price(kwh)["total_jd"] >= 0


def test_next_threshold():
    assert next_threshold_kwh(120) == 300
    assert next_threshold_kwh(516) == 600
    assert next_threshold_kwh(600) == 600
    assert next_threshold_kwh(650) is None


def test_bracket_edges():
    assert [bracket(k) for k in (300, 301, 600, 601)] == [1, 2, 2, 3]


@pytest.mark.parametrize("bad", [-1, "abc", None, "", float("nan"), float("inf"), True, [600]])
def test_bad_input_raises_clear_error(bad):
    with pytest.raises(TariffError):
        price(bad)


def test_numeric_string_is_accepted():
    assert price("611")["total_jd"] == pytest.approx(47.20)


def test_ev_rates():
    assert ev_rate("off_peak", "public_station") == 0.103
    assert ev_rate("peak", "home") == 0.160
    with pytest.raises(TariffError):
        ev_rate("night")
    with pytest.raises(TariffError):
        ev_rate("peak", "office")


@pytest.mark.parametrize("hour, period", [
    (5, "off_peak"), (13, "off_peak"), (14, "partial"), (16, "partial"),
    (17, "peak"), (22, "peak"), (23, "partial"), (0, "partial"), (4, "partial"),
])
def test_ev_period(hour, period):
    assert ev_period(hour) == period


def test_every_hour_has_one_ev_period():
    for h in range(24):
        assert ev_period(h) in ("off_peak", "partial", "peak")
    with pytest.raises(TariffError):
        ev_period(24)


def test_demo1_public_charge_saving():
    # Moving one 20 kWh charge off the house meter to a public station off-peak:
    # house bill drops from 619 to 599 kWh, the station charges 20 x 0.103.
    saving = price(619)["total_jd"] - price(599)["total_jd"] - 20 * ev_rate("off_peak", "public_station")
    assert saving == pytest.approx(3.84, abs=0.01)


def test_emission_factor_and_sources():
    assert emission_factor() == 0.435
    t = load_tariffs()
    for section in ("residential_subsidized", "monthly_support", "ev_time_of_use", "emission_factor"):
        assert "source" in t[section] and "checked" in t[section]
