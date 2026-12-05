"""Build step 10: weird judge inputs and outages. Runs the deterministic fallback agent (no Gemini)
plus the real tools, so every path a judge can hit is exercised offline."""
import datetime as dt
import json
from types import SimpleNamespace as NS

import pytest
from google.genai import errors

from agent import llm
from agent.fallback import planned_ev_from_note
from agent.loop import Agent
from core import db
from tests.test_agent import AS_OF, FakeWeather, Outbox, ScriptedModel, reply, seeded_path  # noqa: F401

TODAY = dt.date(2026, 12, 16)          # a day in the judges' live-test window


class NoGemini:
    """Every call fails as if Google were unreachable."""
    def __init__(self):
        self.models = self

    def generate_content(self, model, contents, config):
        raise ConnectionError("network down")


class Vision:
    def __init__(self, answer):
        self.answer, self.models = answer, self

    def generate_content(self, model, contents, config):
        return NS(text=json.dumps(self.answer))


@pytest.fixture
def conn(seeded_path, tmp_path):
    path = tmp_path / "bg.db"
    path.write_bytes(seeded_path.read_bytes())
    return db.connect(path)


def judge_household(conn, start_kwh=12000, people=4, ev=False, hid="JUDGE-1"):
    db.upsert_household(conn, hid, people, ev, profile={"synthetic": True, "entered_by": "judge"})
    assert db.add_reading(conn, hid, start_kwh, dt.date(2026, 12, 1))["ok"]
    return hid


def agent(conn, vision=None):
    return Agent(conn, TODAY, client=NoGemini(), notifier=Outbox(), weather_session=FakeWeather(),
                 vision_client=vision)


def tools(r):
    return [s["tool"] for s in r["steps"]]


def test_well_under_600_stops_early_without_cuts(conn):
    hid = judge_household(conn)
    r = agent(conn).run(hid, reading_kwh="12150")           # 150 kWh in 15 days -> ~310 kWh
    assert r["status"] == "done" and "on track" in r["message"].lower()
    assert "propose_plan" not in tools(r) and "find_plan_options" not in tools(r)
    assert r["model"] == "deterministic fallback"


def test_already_over_600_is_said_plainly(conn):
    hid = judge_household(conn, ev=True)
    r = agent(conn).run(hid, reading_kwh="12640")           # 640 kWh in 15 days
    assert r["status"] == "awaiting_approval"
    f = r["plan"]["forecast"]
    assert f["already_over_600"] and f["forecast_kwh"] > 600
    assert "already past 600" in r["message"]
    assert not r["plan"]["options"][0]["reaches_limit"]


@pytest.mark.parametrize("reading", ["99999", "15000"])
def test_huge_jump_is_refused_and_nothing_is_planned(conn, reading):
    hid = judge_household(conn)
    r = agent(conn).run(hid, reading_kwh=reading)
    assert r["status"] == "done" and "propose_plan" not in tools(r)
    assert "not realistic" in r["message"] and "old data" in r["message"]


def test_high_but_possible_reading_is_stored_with_a_warning(conn):
    hid = judge_household(conn)
    r = agent(conn).run(hid, reading_kwh="13200")           # 80 kWh/day
    rec = next(s for s in r["steps"] if s["tool"] == "record_reading")
    assert rec["output"]["ok"] and "very high" in rec["output"]["warning"]


@pytest.mark.parametrize("reading", ["abc", "", "   ", "-5", "1e9", "١٢٣٤٥"])
def test_odd_typed_readings_never_crash(conn, reading):
    hid = judge_household(conn)
    r = agent(conn).run(hid, reading_kwh=reading)
    assert r["status"] in ("done", "awaiting_approval")


def test_blank_note_is_fine(conn):
    r = agent(conn).run("DEMO-1", note="")
    assert r["status"] == "awaiting_approval"


@pytest.mark.parametrize("answer,expected", [
    ({"readable": False, "reading_digits": "", "confidence": 0.1, "source_kind": "meter_display", "notes": "blurry"},
     "couldn't read"),
    ({"readable": True, "reading_digits": "0790123456", "confidence": 0.9, "source_kind": "other",
      "notes": "a phone number on a poster"}, "doesn't look like an electricity meter"),
    ({"readable": True, "reading_digits": "12250", "confidence": 0.3, "source_kind": "meter_display", "notes": ""},
     "not sure"),
])
def test_bad_photos_ask_for_a_better_photo_or_typed_number(conn, tmp_path, monkeypatch, answer, expected):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    hid = judge_household(conn)
    photo = tmp_path / "x.jpg"
    photo.write_bytes(b"\xff\xd8\xff fake")
    r = agent(conn, vision=Vision(answer)).run(hid, photo_path=str(photo))
    assert r["status"] == "done" and expected in r["message"] and "type" in r["message"]
    assert "propose_plan" not in tools(r)


def test_fallback_full_flow_approve_sends_reminders(conn):
    a = agent(conn)
    r = a.run("DEMO-1", note=db.DEMO_NOTE)
    assert r["status"] == "awaiting_approval" and r["plan"]["forecast"]["planned_ev_kwh"] == 20
    assert any(s["tool"] == "send_reminder" for s in r["steps"]) is False
    db.decide_plan(conn, r["plan_id"], "approved", decided_by="test")
    done = a.resume(r["plan_id"], "approved")
    assert done["status"] == "done" and "reminder" in done["message"]
    kinds = [x["kind"] for x in db.get_actions(conn, r["plan_id"])]
    assert kinds[0] == "log_plan" and len(kinds) >= 2
    assert a.ctx.notifier.sent


def test_fallback_edit_honours_note_and_reject_sends_nothing(conn):
    a = agent(conn)
    hid = judge_household(conn, ev=True, people=5)
    r = a.run(hid, reading_kwh="12600")
    assert r["status"] == "awaiting_approval"
    db.decide_plan(conn, r["plan_id"], "edited", decided_by="test", note="don't touch any heater")
    r2 = a.resume(r["plan_id"], "edited", "don't touch any heater")
    assert r2["status"] == "awaiting_approval" and r2["plan_id"] != r["plan_id"]
    kinds = {x["kind"] for x in r2["plan"]["options"][0]["actions"]}
    assert not kinds & {"heating_setpoint", "water_heater"}
    db.decide_plan(conn, r2["plan_id"], "rejected", decided_by="test")
    r3 = a.resume(r2["plan_id"], "rejected")
    assert r3["status"] == "done" and a.ctx.notifier.sent == []


def test_rate_limit_waits_then_succeeds(conn, monkeypatch, no_real_backoff):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    class Busy(ScriptedModel):
        rounds = 0

        def generate_content(self, model, contents, config):
            if Busy.rounds < len(llm.DEFAULT_MODELS):         # every model rate-limited in round 1
                Busy.rounds += 1
                raise errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
            return super().generate_content(model, contents, config)
    r = Agent(conn, AS_OF, client=Busy([reply(text="On track.")])).run("DEMO-1")
    assert r["status"] == "done" and r.get("fallback") is None
    assert no_real_backoff == [llm.RETRY_DELAYS[0]]


def test_planned_ev_from_note():
    assert planned_ev_from_note(db.DEMO_NOTE) == 20
    assert planned_ev_from_note("guests coming, about 30 kWh more") == 0
    assert planned_ev_from_note("") == 0 and planned_ev_from_note(None) == 0


def test_refused_photo_stops_the_run_even_for_the_model(conn, tmp_path, monkeypatch):
    """Gemini path: after a refused photo, get_cycle_usage refuses, so no plan from old data."""
    from tools.registry import ToolContext, dispatch
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    photo = tmp_path / "blue.jpg"
    photo.write_bytes(b"\xff\xd8\xff fake")
    ctx = ToolContext(conn=conn, as_of=AS_OF, vision_client=Vision(
        {"readable": False, "reading_digits": "", "confidence": 0.0, "source_kind": "other", "notes": "solid blue"}))
    ctx.photos.add(str(photo))
    assert dispatch(ctx, "read_meter_photo", {"household_id": "DEMO-1", "photo_path": str(photo)})["ok"] is False
    stop = dispatch(ctx, "get_cycle_usage", {"household_id": "DEMO-1"})
    assert stop["ok"] is False and "STOP" in stop["error"]
