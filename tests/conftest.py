import socket

import pytest


def _online(host: str = "api.open-meteo.com") -> bool:
    try:
        socket.create_connection((host, 443), timeout=3).close()
    except OSError:
        return False
    import requests
    try:  # a proxy may accept the socket but refuse the host
        return requests.get(f"https://{host}", timeout=5).status_code < 500
    except requests.RequestException:
        return False


@pytest.fixture(scope="session")
def online():
    if not _online():
        pytest.skip("no internet access to Open-Meteo; live test skipped")
    return True


@pytest.fixture(autouse=True)
def no_real_backoff(request, monkeypatch):
    """Offline tests must not actually sleep between Gemini retries (live tests keep the real wait)."""
    if request.node.get_closest_marker("live") is None:
        from agent import llm
        waits = []
        monkeypatch.setattr(llm, "SLEEP", waits.append)
        from tools import weather
        monkeypatch.setattr(weather, "SLEEP", waits.append)
        return waits
    return None
