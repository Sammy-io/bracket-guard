"""Streamlit judge UI.

Owner: Momen. Scaffolded by Samira's Claude in build step 8 (please review).

    streamlit run app.py

Pick a household (or DEMO-1), optionally type a reading or upload a meter photo, run the
agent, watch every tool call, then Approve / Edit / Reject at the approval card. Only after
Approve does the agent log the plan and push real reminders to an ntfy.sh link shown on the
page. Each browser session gets its own fresh copy of the database, so judges can't clash.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
from pathlib import Path

import streamlit as st

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Streamlit Community Cloud keeps keys in st.secrets; copy them to the environment.
try:
    for key in ("GEMINI_API_KEY", "GEMINI_MODEL", "NTFY_TOPIC"):
        if key in st.secrets and not os.environ.get(key):
            os.environ[key] = st.secrets[key]
except Exception:
    pass

from agent.loop import Agent  # noqa: E402
from channels import ntfy  # noqa: E402
from core import db  # noqa: E402

st.set_page_config(page_title="Bracket Guard", page_icon="⚡", layout="centered")


@st.cache_resource
def seeded_template() -> str:
    """Build the seeded database once per server; each session copies it."""
    path = Path(tempfile.gettempdir()) / "bracket_guard_template.db"
    if not path.exists():
        conn = db.connect(path)
        db.seed_from_csv(conn)
        conn.close()
    return str(path)


def session_conn():
    if "db_path" not in st.session_state:
        tmp = Path(tempfile.mkdtemp()) / "session.db"
        tmp.write_bytes(Path(seeded_template()).read_bytes())
        st.session_state.db_path = str(tmp)
    return db.connect(st.session_state.db_path)


TOOL_LABELS = {
    "get_household": "Read the household profile", "record_reading": "Store the meter reading",
    "read_meter_photo": "Read the meter photo (Gemini vision)", "get_cycle_usage": "kWh used so far this cycle",
    "get_weather": "Live weather for Amman (Open-Meteo)", "forecast_end_of_cycle": "Forecast end of cycle",
    "price_kwh": "Price on the subsidized tariff", "find_plan_options": "Find plans to stay under 600 kWh",
    "propose_plan": "Ask the head of household", "send_reminder": "Send a reminder (ntfy push)",
    "schedule_device": "Record a device schedule", "log_plan": "Log the approved plan",
}


def show_steps(steps):
    for i, s in enumerate(steps, 1):
        out = s["output"]
        ok = out.get("ok", True)
        with st.expander(f"{'✅' if ok else '⚠️'} {i}. {TOOL_LABELS.get(s['tool'], s['tool'])}", expanded=not ok):
            if not ok:
                st.warning(out.get("error"))
            st.json({"input": s["input"], "output": out}, expanded=False)


def show_approval(result):
    plan = result["plan"]["options"][0]
    f = result["plan"]["forecast"]
    st.subheader("🛑 Approval needed")
    c1, c2, c3 = st.columns(3)
    c1.metric("Forecast", f"{f['forecast_kwh']:.0f} kWh", f"range {f['low']:.0f}–{f['high']:.0f}", delta_color="off")
    c2.metric("Bill if nothing changes", f"JD {f['bill_jd']:.2f}")
    c3.metric("Extra for going over 600", f"JD {f['extra_jd_over_600']:.2f}")
    st.markdown("**Proposed plan**")
    for a in plan["actions"]:
        st.markdown(f"- {a['title']}")
    c1, c2, c3 = st.columns(3)
    c1.metric("After the plan", f"{plan['kwh_after']:.0f} kWh")
    c2.metric("Saves", f"JD {plan['saved_jd']:.2f}")
    c3.metric("CO2 saved", f"{plan['co2_kg_saved']:.1f} kg")
    if not plan["reaches_limit"]:
        st.info("This plan gets closer but does not reach 600 kWh.")
    if result.get("message"):
        st.markdown(f"> {result['message']}")


def main():
    st.title("⚡ Bracket Guard")
    st.caption("Keeps a Jordanian home under 600 kWh, the line where the bill jumps. "
               "Nothing is sent until the head of household approves.")
    conn = session_conn()

    with st.sidebar:
        st.header("Household")
        ids = db.list_households(conn)
        hid = st.selectbox("Household", ids, index=ids.index("DEMO-1") if "DEMO-1" in ids else 0,
                           help="DEMO-1 is the case to try first. HH-01…HH-50 are synthetic households.")
        as_of = st.date_input("Today (for the agent)", value=db.DEMO_AS_OF)
        h = db.get_household(conn, hid)
        st.caption(f"{h['people']} people · EV: {'yes' if h['has_ev'] else 'no'}")
        last = db.get_readings(conn, hid)[-1:]
        if last:
            st.caption(f"Last reading: {last[0]['reading_kwh']:,.0f} kWh on {last[0]['read_on']}")
        reading = st.text_input("New meter reading (optional)", placeholder="e.g. 18936")
        note = st.text_input("Note from the household (optional)",
                             value=db.DEMO_NOTE if hid == "DEMO-1" else "",
                             help="e.g. a car charge they plan, guests coming, a trip away")
        photo = st.file_uploader("…or a meter photo", type=["jpg", "jpeg", "png", "webp"])
        run = st.button("Run the agent", type="primary", use_container_width=True)
        if st.button("Start over (fresh data)", use_container_width=True):
            for k in list(st.session_state):
                del st.session_state[k]
            st.rerun()

    if run:
        photo_path = None
        if photo is not None:
            photo_path = str(Path(tempfile.mkdtemp()) / Path(photo.name).name)
            Path(photo_path).write_bytes(photo.getvalue())
        agent = Agent(conn, as_of=as_of)
        with st.spinner("The agent is working…"):
            result = agent.run(hid, reading_kwh=reading or None, note=note or None, photo_path=photo_path)
        st.session_state.update(agent=agent, result=result, hid=hid)

    result = st.session_state.get("result")
    agent = st.session_state.get("agent")
    if not result:
        st.info("Pick DEMO-1 and press **Run the agent** to try the main case.")
        return
    agent.ctx.conn = conn  # Streamlit reruns open a new connection

    st.subheader("What the agent did")
    show_steps(result.get("steps", []))

    if result["status"] == "awaiting_approval":
        show_approval(result)
        note = st.text_input("If you choose Edit, say what to change", key="edit_note")
        c1, c2, c3 = st.columns(3)
        decision = None
        if c1.button("✅ Approve", type="primary", use_container_width=True):
            decision = "approved"
        if c2.button("✏️ Edit", use_container_width=True):
            decision = "edited"
        if c3.button("❌ Reject", use_container_width=True):
            decision = "rejected"
        if decision:
            db.decide_plan(conn, result["plan_id"], decision, decided_by="head of household (web)", note=note or None)
            with st.spinner("Carrying out your decision…"):
                st.session_state.result = agent.resume(result["plan_id"], decision, note or None)
            st.rerun()
    elif result["status"] == "error":
        st.error(result["error"])
    else:
        st.success(result.get("message") or "Done.")
        sent = [s["output"] for s in result.get("steps", []) if s["tool"] in ("send_reminder", "schedule_device")]
        topic = (db.get_household(conn, st.session_state.hid) or {}).get("profile", {}).get("ntfy_topic") \
            or os.environ.get("NTFY_TOPIC")
        if topic:
            st.markdown(f"📲 Reminders were pushed to **[{ntfy.topic_url(topic)}]({ntfy.topic_url(topic)})**. "
                        "Open it in any browser to see them.")
        elif sent:
            st.caption("Reminders were attempted; see the steps above for delivery status.")


main()
