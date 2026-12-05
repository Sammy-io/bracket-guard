"""Streamlit judge UI.

Owner: Momen. Scaffolded by Samira's Claude in build steps 8-9 (please review).

    streamlit run app.py

1. Pick DEMO-1 or one of the 50 synthetic households, or enter a brand-new household.
2. Type a meter reading or upload a meter photo, plus an optional note from the household.
3. Watch every tool call, with the calculation behind each number.
4. Approve / Edit / Reject. Approve -> the agent logs the plan and pushes real reminders to
   ntfy.sh (link + QR code shown), and the end-of-cycle PDF report can be downloaded.
Each browser session gets its own fresh copy of the database, so judges can't clash.
"""
from __future__ import annotations

import datetime as dt
import io
import os
import re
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
from reports.report import build_report  # noqa: E402

st.set_page_config(page_title="Bracket Guard", page_icon="⚡", layout="centered")
NEW = "➕ New household (your own numbers)"


@st.cache_resource
def seeded_template() -> str:
    """Build the seeded database once per server; each session copies it."""
    path = Path(tempfile.gettempdir()) / "bracket_guard_template.db"
    if not path.exists():
        # build in a private temp file, then move it into place in one step, so two sessions
        # starting together on a fresh cloud boot never see a half-written database
        tmp = Path(tempfile.mkdtemp()) / "template.db"
        conn = db.connect(tmp)
        seeded = db.seed_from_csv(conn)
        conn.close()
        if not seeded.get("ok"):
            raise RuntimeError(f"Could not load the synthetic households: {seeded.get('error')}")
        try:
            os.replace(tmp, path)
        except OSError:                      # different filesystem: copy instead
            path.write_bytes(tmp.read_bytes())
    return str(path)


def session_conn():
    if "db_path" not in st.session_state:
        tmp = Path(tempfile.mkdtemp()) / "session.db"
        tmp.write_bytes(Path(seeded_template()).read_bytes())
        st.session_state.db_path = str(tmp)
    return db.connect(st.session_state.db_path)


# ------------------------------------------------------------------ explaining each step

TOOL_LABELS = {
    "get_household": "Read the household profile", "record_reading": "Store the meter reading",
    "read_meter_photo": "Read the meter photo (Gemini vision)", "get_cycle_usage": "kWh used so far this cycle",
    "get_weather": "Live weather for Amman (Open-Meteo)", "forecast_end_of_cycle": "Forecast the end of the cycle",
    "price_kwh": "Price on the subsidized tariff", "find_plan_options": "Find plans to stay under 600 kWh",
    "propose_plan": "Ask the head of household", "send_reminder": "Send a reminder (ntfy.sh push)",
    "schedule_device": "Record a device schedule", "log_plan": "Log the approved plan",
}


def explain(tool: str, out: dict) -> str | None:
    """One line showing the deterministic calculation behind a tool's numbers."""
    try:
        if tool == "get_household":
            return f"{out['people']} people · EV: {'yes' if out['has_ev'] else 'no'} · protected: {out['protected'] or 'none'}"
        if tool == "record_reading":
            return (f"Stored {out.get('reading_kwh', '')} kWh on {out.get('read_on', '')} after the sanity checks."
                    + (f"  \n⚠️ {out['warning']}" if out.get("warning") else ""))
        if tool == "read_meter_photo":
            return f"Read **{out['reading_kwh']:,.0f} kWh** (confidence {out.get('confidence', '?')}); photo deleted after reading."
        if tool == "get_cycle_usage":
            return (f"{out['latest_kwh']:,.0f} − {out['baseline_kwh']:,.0f} (meter on {out['baseline_on']}) = "
                    f"**{out['kwh_so_far']:.0f} kWh** in {out['days_elapsed']} days · {out['days_left']} days left "
                    f"(cycle {out['cycle_start']} → {out['cycle_end']})")
        if tool == "get_weather":
            return (f"Degree-days so far {out['past_degree_days']} over {out['past_days']} days · "
                    f"next {out['forecast_days']} days {out['forecast_degree_days']} "
                    f"(mean {out['past_mean_temp_c']} °C → {out['forecast_mean_temp_c']} °C)")
        if tool == "forecast_end_of_cycle":
            return (f"{out['kwh_so_far']} + {out['daily_rate']} kWh/day × {out['days_left']} days × weather "
                    f"{out['weather_factor']} + EV {out['planned_ev_kwh']} = **{out['forecast_kwh']} kWh** "
                    f"(range {out['low']}–{out['high']}) → bill JD {out['bill_jd']:.2f}, "
                    f"JD {out['extra_jd_over_600']:.2f} more than at 600 kWh")
        if tool == "price_kwh":
            return (f"{out['kwh']} kWh → energy JD {out['energy_jd']:.2f} − support JD {out['support_jd']:.2f} = "
                    f"**JD {out['total_jd']:.2f}**")
        if tool == "find_plan_options":
            if not out["plans"]:
                return "Already under 600 kWh: no plan needed." if out["under_limit"] else (out.get("note") or "")
            p = out["plans"][0]
            return (f"Need to avoid {out['needed_kwh']} kWh · best plan: {p['kwh_after']} kWh, JD "
                    f"{p['bill_before_jd']:.2f} → {p['bill_after_jd']:.2f}, saves JD {p['saved_jd']:.2f}, "
                    f"{p['co2_kg_saved']} kg CO2 · {len(out['plans'])} plan(s) priced jointly")
        if tool == "propose_plan":
            return f"Plan {out['plan_id']} saved as *proposed*. The agent stops here until a human decides."
        if tool in ("send_reminder", "schedule_device"):
            return "Delivered to ntfy.sh" if out.get("ok") or out.get("notified") else None
        if tool == "log_plan":
            return "Plan logged (allowed only because it is approved in the database)."
    except (KeyError, TypeError, ValueError):
        return None
    return None


def show_steps(steps):
    for i, s in enumerate(steps, 1):
        out = s["output"] if isinstance(s["output"], dict) else {"ok": True}
        ok = out.get("ok", True)
        line = explain(s["tool"], out) if ok else None
        with st.expander(f"{'✅' if ok else '⚠️'} {i}. {TOOL_LABELS.get(s['tool'], s['tool'])}"
                         + (f" — {re.sub(r'[*]', '', line)[:70]}…" if line and len(line) > 70 else
                            (f" — {re.sub(r'[*]', '', line)}" if line else "")), expanded=not ok):
            if not ok:
                st.warning(out.get("error"))
            if line:
                st.markdown(line)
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
        st.markdown(f"- {a['title']}" + (f"  \n  <small>{a['how']}</small>" if a.get("how") else ""),
                    unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    c1.metric("After the plan", f"{plan['kwh_after']:.0f} kWh")
    c2.metric("Saves", f"JD {plan['saved_jd']:.2f}")
    c3.metric("CO2 saved", f"{plan['co2_kg_saved']:.1f} kg")
    if f.get("already_over_600"):
        st.info("This home is already past 600 kWh this cycle, so the monthly support is lost. "
                "The plan still lowers the bill: every kWh above 600 costs 200 fils.")
    elif not plan["reaches_limit"]:
        st.info("This plan gets closer but does not reach 600 kWh.")
    if result.get("message"):
        st.markdown("**Message to the household**")
        st.markdown(f"> {result['message']}")


def qr_png(url: str) -> bytes | None:
    try:
        import segno
        buf = io.BytesIO()
        segno.make(url, error="m").save(buf, kind="png", scale=6, border=2)
        return buf.getvalue()
    except Exception:
        return None


def household_topic(conn, hid):
    if os.environ.get("NTFY_TOPIC"):
        return os.environ["NTFY_TOPIC"]
    h = db.get_household(conn, hid) or {}
    return (h.get("profile") or {}).get("ntfy_topic")


# ------------------------------------------------------------------ new household form

def new_household_form(conn, as_of):
    st.caption("For the live test: any household, any numbers. It's added to your session only.")
    hid = st.text_input("Household name", value="JUDGE-1").strip().upper().replace(" ", "-") or "JUDGE-1"
    people = st.number_input("People living there", 1, 15, 4)
    has_ev = st.checkbox("Has an electric car charged at home")
    start_day = st.number_input("Billing cycle starts on day", 1, 28, 1)
    start_reading = st.text_input("Meter reading at the start of this cycle", placeholder="e.g. 12000")
    default_start = as_of.replace(day=int(start_day)) if as_of.day >= start_day else \
        (as_of.replace(day=1) - dt.timedelta(days=1)).replace(day=int(start_day))
    start_on = st.date_input("…read on", value=default_start)
    protected = st.text_input("Never touch (optional)", placeholder="e.g. heating, AC")
    return {"hid": hid, "people": int(people), "has_ev": has_ev, "start_day": int(start_day),
            "start_reading": start_reading, "start_on": start_on,
            "protected": [p.strip() for p in protected.split(",") if p.strip()]}


def create_new_household(conn, form) -> str | None:
    """Store the judge's household and its cycle-start reading. Returns an error message or None."""
    if not form["start_reading"].strip():
        return "Type the meter reading at the start of this cycle."
    if db.get_household(conn, form["hid"]) is None or not db.get_readings(conn, form["hid"]):
        r = db.upsert_household(conn, form["hid"], form["people"], form["has_ev"],
                                profile={"synthetic": True, "entered_by": "judge"},
                                protected=form["protected"], cycle_start_day=form["start_day"])
        if not r.get("ok"):
            return r["error"]
        r = db.add_reading(conn, form["hid"], form["start_reading"], form["start_on"], source="typed",
                           notes="cycle start (entered in the web app)")
        if not r.get("ok"):
            return r["error"]
    return None


# ------------------------------------------------------------------ page

def main():
    st.title("⚡ Bracket Guard")
    st.caption("Keeps a Jordanian home under 600 kWh, the line where the bill jumps. "
               "Nothing is sent until the head of household approves.")
    conn = session_conn()

    with st.sidebar:
        st.header("1 · Household")
        ids = [i for i in db.list_households(conn)
               if (db.get_household(conn, i)["profile"] or {}).get("entered_by") != "judge"]
        options = ["DEMO-1"] + [i for i in ids if i != "DEMO-1"] + [NEW]   # stable list, so the choice survives reruns
        choice = st.selectbox("Household", options, key="household_choice",
                              help="DEMO-1 is the case to try first. HH-01…HH-50 are synthetic households.")
        is_new = choice == NEW
        as_of = st.date_input("Today (for the agent)", value=dt.date.today() if is_new else db.DEMO_AS_OF)
        form = None
        if is_new:
            form = new_household_form(conn, as_of)
            hid = form["hid"]
        else:
            hid = choice
            h = db.get_household(conn, hid)
            st.caption(f"{h['people']} people · EV: {'yes' if h['has_ev'] else 'no'}")
            last = db.get_readings(conn, hid)[-1:]
            if last:
                st.caption(f"Last reading: {last[0]['reading_kwh']:,.0f} kWh on {last[0]['read_on']}")

        st.header("2 · Reading")
        reading = st.text_input("Meter reading today" + ("" if is_new else " (optional)"),
                                placeholder="e.g. 18936")
        photo = st.file_uploader("…or a meter photo", type=["jpg", "jpeg", "png", "webp"])
        note = st.text_input("Note from the household (optional)",
                             value=db.DEMO_NOTE if hid == "DEMO-1" else "",
                             help="e.g. a car charge they plan, guests coming, a trip away")
        run = st.button("Run the agent", type="primary", use_container_width=True)
        if st.button("Start over (fresh data)", use_container_width=True):
            for k in list(st.session_state):
                del st.session_state[k]
            st.rerun()

    if run:
        err = None
        if is_new:
            err = create_new_household(conn, form)
            if not err and not reading.strip() and photo is None:
                err = "Type today's meter reading or upload a photo of the meter."
        if err:
            st.session_state.update(result={"status": "error", "error": err, "steps": []}, agent=None, hid=hid)
        else:
            photo_path = None
            if photo is not None:
                photo_path = str(Path(tempfile.mkdtemp()) / Path(photo.name).name)
                Path(photo_path).write_bytes(photo.getvalue())
            agent = Agent(conn, as_of=as_of)
            with st.spinner("The agent is working…"):
                result = agent.run(hid, reading_kwh=reading or None, note=note or None, photo_path=photo_path)
            st.session_state.update(agent=agent, result=result, hid=hid, approved_plan_id=None, last_decision=None)

    if not run and st.session_state.get("result") and st.session_state.get("hid") not in (None, hid):
        for k in ("result", "agent", "approved_plan_id"):   # another household was picked: clear old results
            st.session_state.pop(k, None)
    result = st.session_state.get("result")
    agent = st.session_state.get("agent")
    if not result:
        st.info("Pick **DEMO-1** and press **Run the agent** to try the main case. "
                "To test your own case, choose *New household* at the bottom of the list.")
        return
    if agent is not None:
        agent.ctx.conn = conn  # Streamlit reruns open a new connection

    if result.get("fallback"):
        st.warning(f"Gemini is not available right now ({result['fallback']}). Bracket Guard finished in "
                   "**deterministic mode**: same tools, same numbers, same approval gate, template messages.")
    st.subheader("3 · What the agent did")
    show_steps(result.get("steps", []))

    if result["status"] == "awaiting_approval":
        show_approval(result)
        edit_note = st.text_input("If you choose Edit, say what to change", key="edit_note",
                                  placeholder="e.g. don't touch the heater, my mother is ill")
        c1, c2, c3 = st.columns(3)
        decision = None
        if c1.button("✅ Approve", type="primary", use_container_width=True):
            decision = "approved"
        if c2.button("✏️ Edit", use_container_width=True):
            decision = "edited"
        if c3.button("❌ Reject", use_container_width=True):
            decision = "rejected"
        if decision == "edited" and not edit_note.strip():
            st.warning("Type what to change first, then press Edit.")
            decision = None
        if decision:
            r = db.decide_plan(conn, result["plan_id"], decision, decided_by="head of household (web)",
                               note=edit_note or None)
            if not r.get("ok", True):
                st.error(r.get("error"))
                return
            if decision == "approved":
                st.session_state.approved_plan_id = result["plan_id"]
            st.session_state.last_decision = decision
            with st.spinner("Carrying out your decision…"):
                st.session_state.result = agent.resume(result["plan_id"], decision, edit_note or None)
            st.rerun()
    elif result["status"] == "error":
        st.error(result["error"])
        if "quota" in result["error"].lower():
            st.caption("The free Gemini tier allows a few runs a minute. Wait about a minute, then press Run again.")
    else:
        msg = (result.get("message") or "").strip()
        if st.session_state.get("last_decision") == "rejected":
            st.info("Plan rejected. Nothing was sent and nothing was logged as an action."
                    + (f"  \n{msg}" if msg and msg.lower() not in ("done", "done.") else ""))
        else:
            st.success(msg or "Done.")

    pid = st.session_state.get("approved_plan_id")
    if pid and result["status"] != "awaiting_approval":
        st.subheader("4 · Reminders and report")
        topic = household_topic(conn, st.session_state.hid)
        if topic:
            url = ntfy.topic_url(topic)
            pushes = [s["output"] for s in result.get("steps", [])
                      if s["tool"] in ("send_reminder", "schedule_device") and isinstance(s["output"], dict)]
            delivered = sum(1 for o in pushes if o.get("ok") and o.get("notified", True))
            c1, c2 = st.columns([2, 1])
            if delivered:
                c1.markdown(f"📲 {delivered} reminder(s) were pushed live to **[{url}]({url})**. Open it in any "
                            "browser, or scan the code with your phone (the ntfy app can also subscribe to it).")
            else:
                c1.warning(f"The reminders could not be delivered just now (see the steps above). "
                           f"Their channel is {url}; the plan is still logged.")
            png = qr_png(url)
            if png:
                c2.image(png, caption="Scan to see the reminders", width=160)
        rep = st.session_state.get(f"report_{pid}")
        if rep is None:
            rep = build_report(conn, pid)
            st.session_state[f"report_{pid}"] = rep
        if rep.get("ok"):
            st.download_button("⬇️ Download end-of-cycle PDF report", data=rep["pdf"],
                               file_name=Path(rep["path"]).name, mime="application/pdf",
                               type="primary", use_container_width=True)
        else:
            st.warning(f"Report not available: {rep.get('error')}")


main()
