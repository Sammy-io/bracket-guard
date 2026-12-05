"""Build step 8: the Streamlit app loads and fails politely without an API key."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
st_testing = pytest.importorskip("streamlit.testing.v1")


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_app_runs_and_explains_missing_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None, raising=False)
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert at.sidebar.selectbox[0].value == "DEMO-1"
    at.sidebar.button[0].click().run()
    assert not at.exception
    assert any("ANTHROPIC_API_KEY" in e.value for e in at.error)
