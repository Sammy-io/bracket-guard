"""Build step 9: end-of-cycle PDF, only for approved plans, numbers from code."""
import pytest

from core import db
from reports.report import build_report
from tests.test_agent import AS_OF, Outbox, FakeWeather, run_pipeline, seeded_path  # noqa: F401
from tools.registry import ToolContext, dispatch


@pytest.fixture
def ctx(seeded_path, tmp_path):
    path = tmp_path / "bg.db"
    path.write_bytes(seeded_path.read_bytes())
    return ToolContext(conn=db.connect(path), as_of=AS_OF, notifier=Outbox(), weather_session=FakeWeather())


def _approved(ctx):
    run_pipeline(ctx)
    pid = dispatch(ctx, "propose_plan", {"household_id": "DEMO-1", "plan_rank": 1, "message": "ok?"})["plan_id"]
    return pid


def test_no_report_before_approval(ctx, tmp_path):
    pid = _approved(ctx)
    r = build_report(ctx.conn, pid, tmp_path / "r.pdf")
    assert r["ok"] is False and "approved" in r["error"]
    assert build_report(ctx.conn, 9999)["ok"] is False


def test_report_for_approved_plan(ctx, tmp_path):
    pid = _approved(ctx)
    db.decide_plan(ctx.conn, pid, "approved", decided_by="test")
    ctx.awaiting_plan_id = None
    dispatch(ctx, "log_plan", {"approved_plan_id": pid})
    dispatch(ctx, "send_reminder", {"approved_plan_id": pid, "text": "Charge before 2 pm", "when": "28 Nov 05:00"})
    r = build_report(ctx.conn, pid, tmp_path / "r.pdf")
    assert r["ok"], r
    assert r["pdf"][:5] == b"%PDF-" and (tmp_path / "r.pdf").stat().st_size > 1000
    fig = r["figures"]
    plan = db.get_plan(ctx.conn, pid)["options"][0]
    assert fig["after_kwh"] == pytest.approx(plan["kwh_after"], abs=0.05)
    assert fig["saved_jd"] == pytest.approx(plan["saved_jd"], abs=0.01)
    assert fig["co2_kg_saved"] == pytest.approx(plan["co2_kg_saved"], abs=0.05)
    row = ctx.conn.execute("SELECT * FROM reports WHERE id = ?", (r["report_id"],)).fetchone()
    assert row is not None and row["household_id"] == "DEMO-1"
