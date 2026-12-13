import pytest


def _online() -> bool:
    # The service root may fail even when the endpoint used by the app is healthy.
    from tools.weather import get_forecast
    return get_forecast(days=1, timeout=8).get("ok", False)


@pytest.fixture(scope="session")
def online():
    if not _online():
        pytest.skip("no internet access to Open-Meteo; live test skipped")
    return True


@pytest.fixture(autouse=True)
def no_real_backoff(request, monkeypatch):
    """Offline tests must not actually sleep between Gemini retries (live tests keep the real wait)."""
    if request.node.get_closest_marker("live") is None:
        # Prevent accidental external calls even in Streamlit fallback tests.
        import requests

        def offline(*args, **kwargs):
            raise requests.ConnectionError("offline test")

        monkeypatch.setattr(requests.sessions.Session, "request", offline)
        from agent import llm
        waits = []
        monkeypatch.setattr(llm, "SLEEP", waits.append)
        from tools import weather
        monkeypatch.setattr(weather, "SLEEP", waits.append)
        return waits
    return None
