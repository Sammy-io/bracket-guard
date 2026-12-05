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
    w = dispatch(ctx, "get_weather", {"household_id": "DEMO-1"})
    assert w["ok"] and w["source"].startswith("stored Amman history")      # fallback, still real data
    f = dispatch(ctx, "forecast_end_of_cycle", {"household_id": "DEMO-1"})
    assert f["ok"] and f["weather_used"] is True


def test_weather_down_and_no_history_forecast_still_works(ctx, monkeypatch):
    class Down:
        def get(self, *a, **k):
            import requests
            raise requests.ConnectionError("offline")
    from tools import weather
    monkeypatch.setattr(weather, "HISTORY_CSV", ROOT / "missing.csv")
    monkeypatch.setattr(weather.from_history, "__defaults__", (None, ROOT / "missing.csv"))
    ctx.weather_session = Down()
    dispatch(ctx, "get_cycle_usage", {"household_id": "DEMO-1"})
    assert dispatch(ctx, "get_weather", {"household_id": "DEMO-1"})["ok"] is False
    f = dispatch(ctx, "forecast_end_of_cycle", {"household_id": "DEMO-1"})
    assert f["ok"] and f["weather_used"] is False


# ------------------------------------------------------------------ the loop, with a scripted model

from google.genai import errors, types  # noqa: E402


def call(name, **args):
    return types.FunctionCall(name=name, args=args, id=f"c-{name}")


def reply(*calls, text=None):
    parts = [types.Part(function_call=c) for c in calls] or [types.Part.from_text(text=text or "")]
    return NS(candidates=[NS(content=types.Content(role="model", parts=parts))],
              function_calls=list(calls) or None, text=text)


class ScriptedModel:
    """Stands in for google.genai.Client: client.models.generate_content(...)."""
    def __init__(self, script, fail_models=()):
        self.script, self.calls, self.fail_models = list(script), [], set(fail_models)
        self.models = self

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        if model in self.fail_models:
            raise errors.ClientError(404, {"error": {"message": "model not found", "status": "NOT_FOUND"}})
        return self.script.pop(0)


def test_loop_stops_at_approval_and_acts_after(ctx):
    script = [
        reply(call("get_cycle_usage", household_id="DEMO-1"), call("get_weather", household_id="DEMO-1")),
        reply(call("forecast_end_of_cycle", household_id="DEMO-1")),
        reply(call("find_plan_options", household_id="DEMO-1")),
        reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="Charge at a station?")),
    ]
    model = ScriptedModel(script)
    agent = Agent(ctx.conn, AS_OF, client=model, notifier=ctx.notifier, weather_session=FakeWeather())
    r = agent.run("DEMO-1")
    assert r["status"] == "awaiting_approval" and ctx.notifier.sent == []
    pid = r["plan_id"]
    assert agent.resume(pid, "approved")["status"] == "error"          # decision not recorded yet
    db.decide_plan(ctx.conn, pid, "approved", decided_by="test")
    model.script += [reply(call("log_plan", approved_plan_id=pid),
                           call("send_reminder", approved_plan_id=pid, text="Charge before 2 pm")),
                     reply(text="Done.")]
    done = agent.resume(pid, "approved")
    assert done["status"] == "done" and done["message"] == "Done."
    assert len(agent.ctx.notifier.sent) == 1
    # the pending function responses went out together with the approval message, in one user turn
    last_user = [c for c in model.calls[-2]["contents"] if c.role == "user"][-1]
    assert any(p.function_response for p in last_user.parts) and any(p.text for p in last_user.parts)
    assert model.calls[0]["config"].automatic_function_calling.disable is True


def test_loop_rejected_sends_nothing(ctx):
    model = ScriptedModel([
        reply(call("get_cycle_usage", household_id="DEMO-1")),
        reply(call("forecast_end_of_cycle", household_id="DEMO-1")),
        reply(call("find_plan_options", household_id="DEMO-1")),
        reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="ok?")),
        reply(call("send_reminder", approved_plan_id=1, text="sneaky")),   # model misbehaves
        reply(text="Nothing sent."),
    ])
    agent = Agent(ctx.conn, AS_OF, client=model, notifier=ctx.notifier)
    r = agent.run("DEMO-1")
    db.decide_plan(ctx.conn, r["plan_id"], "rejected", decided_by="test")
    done = agent.resume(r["plan_id"], "rejected")
    assert done["status"] == "done" and ctx.notifier.sent == []
    assert "REFUSED" in agent.steps[-1]["output"]["error"]


def test_model_fallback_when_first_model_unavailable(ctx, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    model = ScriptedModel([reply(text="On track.")], fail_models={"gemini-2.5-flash"})
    r = Agent(ctx.conn, AS_OF, client=model).run("DEMO-1")
    assert r["status"] == "done" and r["model"] == "gemini-3.1-flash-lite"


def test_quota_and_network_errors_are_messages(ctx):
    class Quota(ScriptedModel):
        def generate_content(self, model, contents, config):
            raise errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})

    class Offline(ScriptedModel):
        def generate_content(self, model, contents, config):
            raise ConnectionError("down")
    r = Agent(ctx.conn, AS_OF, client=Quota([]), weather_session=FakeWeather()).run("DEMO-1")
    assert "quota" in r["fallback"] and r["status"] == "awaiting_approval"      # demo continues without Gemini
    r = Agent(ctx.conn, AS_OF, client=Offline([]), weather_session=FakeWeather()).run("DEMO-1")
    assert "unreachable" in r["fallback"]


def test_missing_key_is_a_clear_error(ctx, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    r = Agent(ctx.conn, AS_OF, weather_session=FakeWeather()).run("DEMO-1")
    assert "GEMINI_API_KEY" in r["fallback"] and r["model"] == "deterministic fallback"


def _proposed(ctx):
    model = ScriptedModel([
        reply(call("get_cycle_usage", household_id="DEMO-1")),
        reply(call("forecast_end_of_cycle", household_id="DEMO-1")),
        reply(call("find_plan_options", household_id="DEMO-1")),
        reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="Stay under 600 kWh?")),
    ])
    agent = Agent(ctx.conn, AS_OF, client=model, notifier=ctx.notifier)
    r = agent.run("DEMO-1")
    db.decide_plan(ctx.conn, r["plan_id"], "approved", decided_by="test")
    return agent, model, r["plan_id"]


def test_after_approval_actions_are_forced_in_code(ctx):
    agent, model, pid = _proposed(ctx)
    model.script += [reply(text="1. Log the plan. 2. Send reminders. I will now do that."),  # only talks
                     reply(call("log_plan", approved_plan_id=pid)),
                     reply(call("send_reminder", approved_plan_id=pid, text="Charge before 2 pm")),
                     reply(text="Done.")]
    done = agent.resume(pid, "approved")
    assert done["status"] == "done" and len(ctx.notifier.sent) == 1
    assert {a["kind"] for a in db.get_actions(ctx.conn, pid)} == {"log_plan", "send_reminder"}
    after = model.calls[-4:]
    fc = after[0]["config"].tool_config.function_calling_config
    assert fc.mode == "ANY" and set(fc.allowed_function_names) == registry.ACTION_TOOLS
    assert after[-1]["config"].tool_config is None          # back to normal once the plan was carried out


def test_rejected_plan_is_not_forced(ctx):
    model = ScriptedModel([
        reply(call("get_cycle_usage", household_id="DEMO-1")),
        reply(call("forecast_end_of_cycle", household_id="DEMO-1")),
        reply(call("find_plan_options", household_id="DEMO-1")),
        reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="ok?")),
        reply(text="Understood, nothing sent."),
    ])
    agent = Agent(ctx.conn, AS_OF, client=model, notifier=ctx.notifier)
    r = agent.run("DEMO-1")
    db.decide_plan(ctx.conn, r["plan_id"], "rejected", decided_by="test")
    assert agent.resume(r["plan_id"], "rejected")["status"] == "done"
    assert model.calls[-1]["config"].tool_config is None and ctx.notifier.sent == []


def test_quota_on_one_model_falls_back_to_the_next(ctx, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    class FirstQuota(ScriptedModel):
        def generate_content(self, model, contents, config):
            if model == "gemini-2.5-flash":
                raise errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
            return super().generate_content(model, contents, config)
    r = Agent(ctx.conn, AS_OF, client=FirstQuota([reply(text="On track.")])).run("DEMO-1")
    assert r["status"] == "done" and r["model"] == "gemini-3.1-flash-lite"


def test_edit_note_is_honoured_in_code(ctx):
    """'don't touch the heater' removes heater actions even if the model doesn't pass avoid."""
    agent, model, pid = _proposed(ctx)
    run_pipeline(ctx)
    ctx2 = agent.ctx
    ctx2.awaiting_plan_id = None
    p2 = dispatch(ctx2, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "ok?"})["plan_id"]
    db.decide_plan(ctx.conn, p2, "edited", decided_by="test", note="please don't touch the heater")
    model.script += [reply(call("find_plan_options", household_id="DEMO-1")),          # no avoid passed
                     reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="New plan?"))]
    r = agent.resume(p2, "edited", "please don't touch the heater")
    assert r["status"] == "awaiting_approval"
    kinds = {a["kind"] for p in agent.ctx.options["DEMO-1"]["plans"] for a in p["actions"]}
    assert "heating_setpoint" not in kinds
    assert any(s["kind"] == "heating_setpoint" for s in agent.ctx.options["DEMO-1"]["skipped"])


def test_failed_reading_stops_the_forecast(ctx):
    out = dispatch(ctx, "record_reading", {"household_id": "DEMO-1", "reading_kwh": "18000"})
    assert out["ok"] is False
    stop = dispatch(ctx, "get_cycle_usage", {"household_id": "DEMO-1"})
    assert stop["ok"] is False and "STOP" in stop["error"]


def test_weather_request_stays_within_16_days(ctx):
    seen = {}

    class Spy(FakeWeather):
        def get(self, url, params=None, timeout=None):
            seen.update(params)
            return super().get(url, params, timeout)
    ctx.weather_session = Spy()
    ctx.usage["DEMO-1"] = {"baseline_on": "2026-12-01", "cycle_end": "2027-01-01", "latest_on": "2026-12-05",
                           "kwh_so_far": 50, "days_elapsed": 4, "days_left": 27}
    assert dispatch(ctx, "get_weather", {"household_id": "DEMO-1"})["ok"]
    assert dt.date.fromisoformat(seen["end_date"]) <= dt.date(2026, 12, 20)


def test_edit_forces_a_new_plan_even_if_model_only_talks(ctx):
    agent, model, _ = _proposed(ctx)
    run_pipeline(ctx)
    agent.ctx.awaiting_plan_id = None
    p2 = dispatch(agent.ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "ok?"})["plan_id"]
    db.decide_plan(ctx.conn, p2, "edited", decided_by="test", note="don't touch the heater")
    model.script += [reply(text="Done."),                                             # only talks
                     reply(call("find_plan_options", household_id="DEMO-1")),
                     reply(call("propose_plan", household_id="DEMO-1", plan_rank=1, message="New plan?"))]
    r = agent.resume(p2, "edited", "don't touch the heater")
    assert r["status"] == "awaiting_approval" and r["plan_id"] != p2
    fc = model.calls[-3]["config"].tool_config.function_calling_config
    assert fc.mode == "ANY" and "propose_plan" in fc.allowed_function_names
    assert "send_reminder" not in fc.allowed_function_names
