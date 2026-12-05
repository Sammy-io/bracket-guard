"""Build step 3: tools/weather.py. Offline tests use canned replies; the live test hits the real API."""
import datetime as dt

import pytest
import requests

from tools import weather
from tools.weather import degree_days, get_forecast, parse_daily

TODAY = dt.date(2026, 11, 26)


def payload(dates, tmax, tmin, tmean):
    return {"daily": {"time": dates, "temperature_2m_max": tmax,
                      "temperature_2m_min": tmin, "temperature_2m_mean": tmean}}


def test_degree_days_bases():
    assert degree_days(10) == (8.0, 0.0)
    assert degree_days(18) == (0.0, 0.0)
    assert degree_days(21) == (0.0, 0.0)
    assert degree_days(30) == (0.0, 6.0)


def test_parse_daily_splits_observed_and_forecast():
    p = payload(["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"],
                [15, 16, 14, 30], [5, 6, 4, 20], [10, 11, 9, 25])
    r = parse_daily(p, today=TODAY)
    assert r["ok"]
    assert [d["observed"] for d in r["days"]] == [True, True, False, False]
    assert r["past_hdd"] == pytest.approx(8 + 7)
    assert r["forecast_hdd"] == pytest.approx(9)
    assert r["forecast_cdd"] == pytest.approx(1)


def test_parse_daily_fills_missing_mean_and_skips_empty_day():
    p = payload(["2026-11-26", "2026-11-27"], [20, None], [10, None], [None, None])
    r = parse_daily(p, today=TODAY)
    assert r["ok"] and len(r["days"]) == 1
    assert r["days"][0]["t_mean"] == 15


@pytest.mark.parametrize("bad", [{}, {"daily": {}}, None, "x",
                                 payload(["2026-11-26"], [1, 2], [1], [1]),
                                 payload(["2026-11-26"], [None], [None], [None])])
def test_parse_daily_bad_payloads_fail_cleanly(bad):
    r = parse_daily(bad, today=TODAY)
    assert r["ok"] is False and r["error"]


class FakeResp:
    def __init__(self, status=200, body=None, json_error=False):
        self.status_code, self._body, self._json_error = status, body, json_error

    def json(self):
        if self._json_error:
            raise ValueError("not json")
        return self._body


class FakeSession:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.calls = resp, exc, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        if self.exc:
            raise self.exc
        return self.resp


def test_get_forecast_sends_amman_request():
    s = FakeSession(FakeResp(body=payload(["2099-01-01"], [10], [2], [6])))
    r = get_forecast(days=7, past_days=3, session=s)
    assert r["ok"] and r["source"] == "open-meteo" and "fetched_at" in r
    url, params, timeout = s.calls[0]
    assert url == weather.FORECAST_URL
    assert params["latitude"] == 31.95 and params["timezone"] == "Asia/Amman"
    assert params["forecast_days"] == 7 and params["past_days"] == 3
    assert timeout


@pytest.mark.parametrize("session", [
    FakeSession(exc=requests.ConnectionError("down")),
    FakeSession(exc=requests.Timeout("slow")),
    FakeSession(FakeResp(status=503)),
    FakeSession(FakeResp(json_error=True)),
    FakeSession(FakeResp(body={"error": True, "reason": "bad"})),
])
def test_get_forecast_never_raises_when_api_fails(session):
    r = get_forecast(session=session)
    assert r["ok"] is False and r["error"]


@pytest.mark.parametrize("kwargs", [{"days": 0}, {"days": 17}, {"days": "7"},
                                    {"past_days": -1}, {"past_days": 93}, {"days": True}])
def test_get_forecast_rejects_bad_arguments(kwargs):
    r = get_forecast(session=FakeSession(exc=AssertionError("must not call")), **kwargs)
    assert r["ok"] is False


@pytest.mark.live
def test_live_open_meteo_amman(online):
    r = get_forecast(days=7, past_days=2)
    assert r["ok"], r.get("error")
    assert len(r["days"]) >= 8
    for d in r["days"]:
        assert -15 < d["t_mean"] < 50
        assert d["hdd"] >= 0 and d["cdd"] >= 0


def test_get_range_marks_observed_days():
    class S:
        def get(self, url, params=None, timeout=None):
            self.params = params
            return FakeResp(body=payload(["2026-11-24", "2026-11-25", "2026-11-26"], [15, 15, 15], [5, 5, 5], [10, 10, 10]))
    s = S()
    r = weather.get_range("2026-11-24", "2026-11-26", today=dt.date(2026, 11, 26), session=s)
    assert r["ok"] and s.params["start_date"] == "2026-11-24" and r["past_hdd"] == 16
    assert weather.get_range("2026-11-26", "2026-11-01")["ok"] is False
    assert weather.get_range("x", "y")["ok"] is False


@pytest.mark.live
def test_live_open_meteo_range(online):
    today = dt.date.today()
    r = weather.get_range(today - dt.timedelta(days=10), today + dt.timedelta(days=3))
    assert r["ok"], r.get("error")
    assert any(d["observed"] for d in r["days"]) and any(not d["observed"] for d in r["days"])
