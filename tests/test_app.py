"""Build step 8: the Streamlit app loads and fails politely without an API key."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
st_testing = pytest.importorskip("streamlit.testing.v1")


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_app_runs_and_explains_missing_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None, raising=False)
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert at.sidebar.selectbox[0].value == "DEMO-1"
    at.sidebar.button[0].click().run()
    assert not at.exception
    assert any("GEMINI_API_KEY" in w.value for w in at.warning)      # runs in deterministic mode instead


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_app_demo1_approve_gives_ntfy_link_qr_and_pdf(monkeypatch):
    """Full click-through with a scripted model (no key, no network): approval card, Approve,
    ntfy link + QR, PDF download."""
    from types import SimpleNamespace as NS

    import requests

    from agent import llm
    from tests.test_agent import ScriptedModel, call, reply

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    monkeypatch.setattr(requests, "post", lambda *a, **k: NS(status_code=200, text="ok", json=lambda: {}))
    monkeypatch.setattr(requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("x")))
    model = ScriptedModel([
        reply(call("get_cycle_usage", household_id="DEMO-1")),
        reply(call("forecast_end_of_cycle", household_id="DEMO-1", planned_ev_kwh=20)),
        reply(call("find_plan_options", household_id="DEMO-1")),
        reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="Charge at a station before 2 pm?")),
        reply(call("log_plan", approved_plan_id=1)),
        reply(call("send_reminder", approved_plan_id=1, text="Charge before 2 pm", when="28 Nov 05:00")),
        reply(text="Done."),
    ])
    monkeypatch.setattr(llm, "make_client", lambda: model)
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    at.sidebar.button[0].click().run()
    assert not at.exception
    assert any("Approval needed" in s.value for s in at.subheader)
    approve = next(b for b in at.button if "Approve" in b.label)
    approve.click().run()
    assert not at.exception, at.exception
    assert any("Reminders and report" in s.value for s in at.subheader)
    assert any("ntfy.sh/" in m.value for m in at.markdown)
    assert any("forecast" in e.label.lower() for e in at.expander)
    assert at.get("download_button"), "PDF download button missing"
    import segno  # noqa: F401  (the QR image needs it)


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_app_new_household_needs_start_reading(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    at.sidebar.selectbox[0].select(at.sidebar.selectbox[0].options[-1]).run()
    assert not at.exception
    at.sidebar.button[0].click().run()
    assert any("start of this cycle" in e.value for e in at.error)


def test_qr_code_is_a_png():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    ns = {}
    exec(src[src.index("def qr_png"):src.index("def household_topic")], {"io": __import__("io")}, ns)
    png = ns["qr_png"]("https://ntfy.sh/bracket-guard-demo1-test")
    assert png and png[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_dashboard_renders_for_any_household(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert any("Past months" in s.value for s in at.subheader)              # DEMO-1 history from the DB
    at.sidebar.selectbox[0].select("HH-07").run()
    assert not at.exception and any("HH-07" in s.value for s in at.subheader)
    at.sidebar.selectbox[0].select(at.sidebar.selectbox[0].options[-1]).run()   # new household: no data yet
    assert not at.exception


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_what_if_simulator_updates_in_both_languages(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert any("What if" in s.value for s in at.subheader)
    assert any("Over the 600 kWh cliff" in e.value for e in at.error)          # DEMO-1 baseline ~619 kWh
    ev = next(s for s in at.slider if "EV charging" in s.label)
    ev.set_value(ev.max).run()
    assert not at.exception and any("Stays under 600 kWh" in s.value for s in at.success)
    at.sidebar.radio[0].set_value("ar").run()
    assert not at.exception and any("شو لو" in s.value for s in at.subheader)
