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
