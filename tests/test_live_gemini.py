"""LIVE end-to-end checks with the real Gemini API, Open-Meteo and ntfy.sh.

Run on a machine with GEMINI_API_KEY in .env:   pytest -m live -v
Skipped automatically when there is no key or no internet.
"""
import datetime as dt
import os
import shutil
from pathlib import Path

import pytest

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from agent.loop import Agent
from core import db
from tools.meter_reader import read_meter

ROOT = Path(__file__).resolve().parents[1]
pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")),
                                 reason="no GEMINI_API_KEY")]


def test_live_gemini_reads_demo_meter_image(tmp_path):
    src = ROOT / "data" / "meter_photos" / "demo1_18936.png"
    photo = tmp_path / src.name
    shutil.copy(src, photo)
    r = read_meter(photo)
    assert r["ok"], r
    assert r["reading_kwh"] == 18936
    assert not photo.exists()            # deleted after reading


def test_live_demo1_end_to_end(tmp_path, online):
    conn = db.connect(tmp_path / "live.db")
    db.seed_from_csv(conn)
    agent = Agent(conn, as_of=dt.date(2026, 11, 26))
    r = agent.run("DEMO-1", reading_kwh="18936")
    assert r["status"] == "awaiting_approval", r.get("error") or r.get("message")
    tools_used = [s["tool"] for s in r["steps"]]
    assert {"forecast_end_of_cycle", "find_plan_options", "propose_plan"} <= set(tools_used)
    assert not {"send_reminder", "log_plan", "schedule_device"} & set(tools_used)   # gate: nothing before approval
    f = r["plan"]["forecast"]
    assert 600 < f["forecast_kwh"] < 660

    db.decide_plan(conn, r["plan_id"], "approved", decided_by="pytest live")
    done = agent.resume(r["plan_id"], "approved")
    assert done["status"] == "done", done.get("error")
    actions = db.get_actions(conn, r["plan_id"])
    kinds = {a["kind"] for a in actions}
    assert "log_plan" in kinds and "send_reminder" in kinds
    assert any(a["payload"].get("delivery", {}).get("ok") for a in actions if a["kind"] == "send_reminder")
