"""channels/ntfy.py: request shape offline, plus one live delivery test."""
from types import SimpleNamespace as NS

import pytest
import requests

from channels import ntfy


class Rec:
    def __init__(self, status=200, exc=None):
        self.status, self.exc = status, exc

    def post(self, url, data=None, headers=None, timeout=None):
        if self.exc:
            raise self.exc
        self.url, self.data, self.headers = url, data, headers
        return NS(status_code=self.status, json=lambda: {"id": "abc"})


def test_send_posts_text_to_topic():
    r = Rec()
    out = ntfy.send("bg-test", "Charge before 2 pm", session=r)
    assert out["ok"] and r.url.endswith("/bg-test") and r.data == "Charge before 2 pm".encode()


@pytest.mark.parametrize("session", [Rec(status=500), Rec(exc=requests.ConnectionError("x"))])
def test_send_failures_are_messages(session):
    assert ntfy.send("t", "x", session=session)["ok"] is False


def test_topic_is_random_and_safe():
    a, b = ntfy.new_topic("DEMO-1"), ntfy.new_topic("DEMO-1")
    assert a != b and a.startswith("bracket-guard-demo1-")


@pytest.mark.live
def test_live_ntfy_delivery():
    try:
        out = ntfy.send(ntfy.new_topic("pytest"), "Bracket Guard test message")
    except Exception:
        pytest.skip("ntfy unreachable")
    if not out["ok"] and "unreachable" in out["error"]:
        pytest.skip("ntfy unreachable from here")
    assert out["ok"], out
