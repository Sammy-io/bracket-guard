"""A previous run's approval must never authorize another household or a replay."""
import datetime as dt

import pytest

from agent.loop import Agent
from core import db
from tests.test_agent import AS_OF, FakeWeather, _proposed, call, reply, run_pipeline
from tests.test_agent import ctx, seeded_path  # noqa: F401
from tests.test_stress import NoGemini
from tools.registry import dispatch


def _offline(ctx, on=AS_OF):
    return Agent(ctx.conn, on, client=NoGemini(), notifier=ctx.notifier, weather_session=FakeWeather())


def _approve(ctx, pid):
    assert db.decide_plan(ctx.conn, pid, "approved", decided_by="test")["ok"]


def test_only_current_run_can_act_and_only_once(ctx):
    agent = _offline(ctx)
    old = agent.run("DEMO-1")["plan_id"]
    first_context = agent.ctx
    _approve(ctx, old)
    pid = agent.run("DEMO-1")["plan_id"]
    assert agent.resume(old, "approved")["status"] == "error"
    assert agent.resume(pid, "proposed")["status"] == "error"
    _approve(ctx, pid)
    for scope in (first_context, agent.ctx):
        assert not dispatch(scope, "send_reminder", {"approved_plan_id": old, "text": "old"})["ok"]
    assert not ctx.notifier.sent
    assert agent.resume(pid, "approved")["status"] == "done"
    sent = len(ctx.notifier.sent)
    assert sent
    assert agent.resume(pid, "approved")["status"] == "error"
    assert not dispatch(agent.ctx, "send_reminder", {"approved_plan_id": pid, "text": "repeat"})["ok"]
    assert len(ctx.notifier.sent) == sent


def test_wrong_household_is_refused_before_access_or_write(ctx):
    agent = _offline(ctx)
    agent.run("DEMO-1")
    for tool in ("get_household", "get_cycle_usage", "find_plan_options", "record_reading"):
        result = dispatch(agent.ctx, tool, {"household_id": "HH-07"})
        assert not result["ok"] and "REFUSED" in result["error"]


def test_new_run_after_invalid_reading_cannot_reuse_old_plan(ctx):
    agent = _offline(ctx)
    pid = agent.run("DEMO-1")["plan_id"]
    assert agent.run("DEMO-1", reading_kwh="100")["status"] == "done"
    _approve(ctx, pid)
    assert agent.resume(pid, "approved")["status"] == "error"
    assert not ctx.notifier.sent and not agent.ctx.options


@pytest.mark.parametrize("reading", ["100", "18936"])
def test_every_meter_attempt_invalidates_existing_numbers_and_approval(ctx, reading):
    run_pipeline(ctx)
    pid = dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "OK?"})["plan_id"]
    dispatch(ctx, "record_reading", {"household_id": "DEMO-1", "reading_kwh": reading})
    assert not any((ctx.usage, ctx.weather, ctx.forecast, ctx.options))
    assert not dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "old"})["ok"]
    _approve(ctx, pid)
    assert not dispatch(ctx, "log_plan", {"approved_plan_id": pid})["ok"]


def test_changed_reading_from_another_channel_prevents_stale_approval(ctx):
    later = AS_OF + dt.timedelta(days=1)
    agent = _offline(ctx, later)
    pid = agent.run("DEMO-1")["plan_id"]
    assert db.add_reading(ctx.conn, "DEMO-1", 18960, later)["ok"]
    _approve(ctx, pid)
    assert not dispatch(agent.ctx, "send_reminder", {"approved_plan_id": pid, "text": "old"})["ok"]
    assert agent.resume(pid, "approved")["status"] == "error"
    assert not ctx.notifier.sent


@pytest.mark.parametrize("sent", [True, False])
def test_fallback_resumes_after_log_and_never_replays_a_push(ctx, sent):
    agent, model, pid = _proposed(ctx)
    model.script.append(reply(call("log_plan", approved_plan_id=pid)))
    if sent:
        model.script.append(reply(call("send_reminder", approved_plan_id=pid, text="Charge at station")))
    # Exhausting the script simulates an outage in the middle of the approval.
    done = agent.resume(pid, "approved")
    assert done["status"] == "done" and done["fallback"]
    kinds = [row["kind"] for row in db.get_actions(ctx.conn, pid)]
    assert kinds.count("log_plan") == 1
    assert len(ctx.notifier.sent) == (1 if sent else len(db.get_plan(ctx.conn, pid)["options"][0]["actions"]))
    if sent:
        assert "already attempted" in done["message"]


def test_refresh_after_external_reading_clears_old_proposal(ctx):
    ctx.as_of = AS_OF + dt.timedelta(days=1)
    run_pipeline(ctx)
    pid = dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "OK?"})["plan_id"]
    assert db.add_reading(ctx.conn, "DEMO-1", 18960, ctx.as_of)["ok"]
    assert dispatch(ctx, "get_cycle_usage", {"household_id": "DEMO-1"})["ok"]
    assert ctx.usage["DEMO-1"]["latest_kwh"] == 18960 and not ctx.options
    _approve(ctx, pid)
    assert not dispatch(ctx, "log_plan", {"approved_plan_id": pid})["ok"]


def test_ambiguous_delivery_is_not_replayed_by_model_or_fallback(ctx):
    agent, model, pid = _proposed(ctx)
    attempts = []

    def timeout(topic, text, title):
        attempts.append(text)
        raise TimeoutError("response lost after accepting notification")

    agent.ctx.notifier = timeout
    model.script.append(reply(call("log_plan", approved_plan_id=pid)))
    model.script.extend([reply(call("send_reminder", approved_plan_id=pid, text="Charge at station"))] * 2)
    done = agent.resume(pid, "approved")
    assert "already attempted" in done["message"]
    assert attempts == ["Charge at station"]
    assert [row["status"] for row in db.get_actions(ctx.conn, pid)] == ["done", "failed"]
