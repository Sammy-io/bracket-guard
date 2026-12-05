"""Build step 7: tool registry, approval gate and the agent loop.

The tools are real (SQLite, our maths); Open-Meteo, ntfy and the language model are
replaced by stand-ins ONLY in these tests so they run offline and cost nothing.
`test_live_*` tests elsewhere hit the real services."""
import datetime as dt
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from agent.loop import Agent
from core import db
from tools import registry
from tools.registry import ToolContext, dispatch

ROOT = Path(__file__).resolve().parents[1]
AS_OF = dt.date(2026, 11, 26)
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(),
                                reason="households.csv missing")


class FakeWeather:
    """Answers like Open-Meteo: 12 C every day (6 heating degree-days a day)."""
    def get(self, url, params=None, timeout=None):
        start = dt.date.fromisoformat(params["start_date"])
        end = dt.date.fromisoformat(params["end_date"])
        days = [(start + dt.timedelta(d)).isoformat() for d in range((end - start).days + 1)]
        body = {"daily": {"time": days, "temperature_2m_max": [17] * len(days),
                          "temperature_2m_min": [7] * len(days), "temperature_2m_mean": [12] * len(days)}}
        return NS(status_code=200, json=lambda: body)


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, topic, text, title=""):
        self.sent.append((topic, text))
        return {"ok": True, "channel": "test", "url": f"https://ntfy.sh/{topic}"}


@pytest.fixture(scope="module")
def seeded_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "bg.db"
    db.seed_from_csv(db.connect(path))
    return path


@pytest.fixture
def ctx(seeded_path, tmp_path):
    path = tmp_path / "bg.db"
    path.write_bytes(seeded_path.read_bytes())
    return ToolContext(conn=db.connect(path), as_of=AS_OF, notifier=Outbox(), weather_session=FakeWeather())


def run_pipeline(ctx, hid="DEMO-1"):
    for name in ("get_cycle_usage", "get_weather", "forecast_end_of_cycle", "find_plan_options"):
        out = dispatch(ctx, name, {"household_id": hid})
        assert out["ok"], (name, out)
    return out


def test_tool_schemas_match_handlers():
    assert {t["name"] for t in registry.TOOLS} == set(registry.HANDLERS)
    for t in registry.TOOLS:
        assert t["input_schema"]["additionalProperties"] is False


def test_demo1_pipeline_numbers_come_from_code(ctx):
    opts = run_pipeline(ctx)
    f = ctx.forecast["DEMO-1"]
    assert f["kwh_so_far"] == 516 and f["days_left"] == 5
    assert f["weather_used"] and f["weather_factor"] == 1.0     # same weather before and after
    assert f["forecast_kwh"] == pytest.approx(619.2) and f["crosses_600"]
    assert opts["plans"][0]["saved_jd"] == pytest.approx(3.86, abs=0.05)


def test_action_tools_refused_before_and_without_approval(ctx):
    run_pipeline(ctx)
    p = dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "hi"})
    pid = p["plan_id"]
    for name, args in (("send_reminder", {"approved_plan_id": pid, "text": "x"}),
                       ("log_plan", {"approved_plan_id": pid}),
                       ("schedule_device", {"approved_plan_id": pid, "device": "heater", "schedule": "x"})):
        out = dispatch(ctx, name, args)
        assert out["ok"] is False and "REFUSED" in out["error"]
    ctx.awaiting_plan_id = None       # even outside the loop's own check, the DB gate holds
    assert "REFUSED" in dispatch(ctx, "log_plan", {"approved_plan_id": pid})["error"]
    assert "REFUSED" in dispatch(ctx, "log_plan", {"approved_plan_id": 99999})["error"]
    assert ctx.notifier.sent == []


def test_actions_run_after_approval(ctx):
    run_pipeline(ctx)
    pid = dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "hi"})["plan_id"]
    db.decide_plan(ctx.conn, pid, "approved", decided_by="test")
    assert dispatch(ctx, "log_plan", {"approved_plan_id": pid})["ok"]
    assert dispatch(ctx, "send_reminder", {"approved_plan_id": pid, "text": "Charge at the station",
                                           "when": "tomorrow 10:00"})["ok"]
    assert len(ctx.notifier.sent) == 1 and "station" in ctx.notifier.sent[0][1]
    kinds = [a["kind"] for a in db.get_actions(ctx.conn, pid)]
    assert kinds == ["log_plan", "send_reminder"]


def test_bad_inputs_never_crash(ctx):
    assert dispatch(ctx, "nope", {})["ok"] is False
    assert dispatch(ctx, "get_household", {"household_id": "ghost"})["ok"] is False
    assert dispatch(ctx, "record_reading", {"household_id": "DEMO-1", "reading_kwh": "abc"})["ok"] is False
    assert dispatch(ctx, "record_reading", {"household_id": "DEMO-1", "reading_kwh": "100"})["ok"] is False
    assert dispatch(ctx, "forecast_end_of_cycle", {"household_id": "DEMO-1"})["ok"] is False  # order
    assert dispatch(ctx, "price_kwh", {"kwh": -3})["ok"] is False
    assert dispatch(ctx, "get_cycle_usage", {"wrong": 1})["ok"] is False


def test_weather_down_forecast_still_works(ctx):
    class Down:
        def get(self, *a, **k):
            import requests
            raise requests.ConnectionError("offline")
    ctx.weather_session = Down()
    dispatch(ctx, "get_cycle_usage", {"household_id": "DEMO-1"})
    assert dispatch(ctx, "get_weather", {"household_id": "DEMO-1"})["ok"] is False
    f = dispatch(ctx, "forecast_end_of_cycle", {"household_id": "DEMO-1"})
    assert f["ok"] and f["weather_used"] is False


# ------------------------------------------------------------------ the loop, with a scripted model

def tool_use(i, name, **inp):
    return NS(type="tool_use", id=f"t{i}", name=name, input=inp)


def reply(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop)


class ScriptedModel:
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return self.script.pop(0)


def test_loop_stops_at_approval_and_acts_after(ctx):
    script = [
        reply(tool_use(1, "get_cycle_usage", household_id="DEMO-1"),
              tool_use(2, "get_weather", household_id="DEMO-1")),
        reply(tool_use(3, "forecast_end_of_cycle", household_id="DEMO-1")),
        reply(tool_use(4, "find_plan_options", household_id="DEMO-1")),
        reply(tool_use(5, "propose_plan", household_id="DEMO-1", plan_rank=1, message="Charge at a station?")),
        # after approval:
        reply(tool_use(6, "log_plan", approved_plan_id=1),
              tool_use(7, "send_reminder", approved_plan_id=1, text="Charge at the station before 2 pm")),
        reply(NS(type="text", text="Done."), stop="end_turn"),
    ]
    model = ScriptedModel(script)
    agent = Agent(ctx.conn, AS_OF, client=model, notifier=ctx.notifier, weather_session=FakeWeather())
    r = agent.run("DEMO-1")
    assert r["status"] == "awaiting_approval" and ctx.notifier.sent == []
    pid = r["plan_id"]
    assert agent.resume(pid, "approved")["status"] == "error"          # decision not recorded yet
    db.decide_plan(ctx.conn, pid, "approved", decided_by="test")
    script[0] = reply(tool_use(6, "log_plan", approved_plan_id=pid),
                      tool_use(7, "send_reminder", approved_plan_id=pid, text="Charge before 2 pm"))
    done = agent.resume(pid, "approved")
    assert done["status"] == "done" and done["message"] == "Done."
    assert len(agent.ctx.notifier.sent) == 1
    assert model.calls[0]["model"] == "claude-haiku-5-5"


def test_loop_rejected_sends_nothing(ctx):
    model = ScriptedModel([
        reply(tool_use(1, "get_cycle_usage", household_id="DEMO-1")),
        reply(tool_use(2, "forecast_end_of_cycle", household_id="DEMO-1")),
        reply(tool_use(3, "find_plan_options", household_id="DEMO-1")),
        reply(tool_use(4, "propose_plan", household_id="DEMO-1", plan_rank=1, message="ok?")),
        reply(tool_use(5, "send_reminder", approved_plan_id=1, text="sneaky")),   # model misbehaves
        reply(NS(type="text", text="Nothing sent."), stop="end_turn"),
    ])
    agent = Agent(ctx.conn, AS_OF, client=model, notifier=ctx.notifier)
    r = agent.run("DEMO-1")
    db.decide_plan(ctx.conn, r["plan_id"], "rejected", decided_by="test")
    done = agent.resume(r["plan_id"], "rejected")
    assert done["status"] == "done" and ctx.notifier.sent == []
    assert "REFUSED" in agent.steps[-1]["output"]["error"]


def test_loop_reports_model_errors_instead_of_crashing(ctx):
    class Broken:
        messages = NS(create=lambda **kw: (_ for _ in ()).throw(ConnectionError("down")))
    r = Agent(ctx.conn, AS_OF, client=Broken()).run("DEMO-1")
    assert r["status"] == "error" and "unavailable" in r["error"]


def test_missing_key_is_a_clear_error(ctx, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    r = Agent(ctx.conn, AS_OF).run("DEMO-1")
    assert r["status"] == "error" and "ANTHROPIC_API_KEY" in r["error"]
