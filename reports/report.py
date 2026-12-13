"""End-of-cycle PDF report (kWh, JD, kg CO2 saved).

Owner: Momen. Scaffolded by Samira's Claude in build step 9 (please review).

    build_report(conn, plan_id, out_path=None) -> {"ok", "path", "pdf" (bytes), "report_id", "figures"}

Only an APPROVED plan gets a report. Every number in it is computed here from the stored
plan, readings and tariff (core/), never taken from the language model's text (hard rule 5).
While the cycle is still running the report is marked "projected": it shows the forecast
without the plan, the expected result with the plan, and what was actually done.
"""
from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path

from core import db
from core.tariffs import emission_factor, load_tariffs, price

TITLE_BLUE = (20, 60, 120)


def _amman(ts: str | None) -> str:
    """SQLite 'YYYY-MM-DD HH:MM:SS' in UTC -> Amman local time, labelled."""
    if not ts:
        return "?"
    try:
        from zoneinfo import ZoneInfo
        t = dt.datetime.fromisoformat(str(ts)).replace(tzinfo=dt.timezone.utc)
        return f"{t.astimezone(ZoneInfo('Asia/Amman')):%Y-%m-%d %H:%M} (Amman time)"
    except Exception:
        return f"{ts} UTC"
GREY = (90, 90, 90)


def _latin(text) -> str:
    """Core PDF fonts are Latin-1 only: map common symbols, drop the rest."""
    s = str(text if text is not None else "")
    for a, b in {"–": "-", "—": "-", "→": "->", "≈": "~", "×": "x", "₂": "2", "°": " deg ",
                 "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...", "•": "-", "±": "+/-"}.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def _action_text(payload: dict) -> str:
    """Describe non-Latin notifications honestly in the English-only report."""
    text = payload.get("text") or (f"{payload.get('device')}: {payload.get('schedule')}"
                                   if payload.get("device") else "plan logged")
    if payload.get("when"):
        text += f" ({payload['when']})"
    if any("\u0600" <= ch <= "\u06ff" for ch in text):
        return "Arabic notification (original text in the action log)"
    return text


def _figures(conn, plan: dict) -> dict:
    """All report numbers, computed from stored data with core/ functions."""
    f = plan["forecast"]
    chosen = plan["options"][0]
    before_kwh = float(f["forecast_kwh"])
    after_kwh = float(chosen["kwh_after"])
    p_before, p_after = price(before_kwh), price(after_kwh)
    extra = float(chosen.get("extra_cost_jd", 0.0))
    real_cut = float(chosen.get("real_cut_kwh", 0.0))
    saved_jd = round(p_before["total_jd"] - p_after["total_jd"] - extra, 2)
    return {
        "kwh_so_far": f.get("kwh_so_far"), "days_elapsed": f.get("days_elapsed"), "days_left": f.get("days_left"),
        "daily_rate": f.get("daily_rate"), "weather_factor": f.get("weather_factor"),
        "weather_source": f.get("weather_source", "unspecified"),
        "weather_used": f.get("weather_used"), "planned_ev_kwh": f.get("planned_ev_kwh", 0.0),
        "low": f.get("low"), "high": f.get("high"),
        "before_kwh": before_kwh, "after_kwh": after_kwh,
        "before_jd": p_before["total_jd"], "after_jd": p_after["total_jd"],
        "before_bracket": p_before.get("bracket"), "after_bracket": p_after.get("bracket"),
        "extra_cost_jd": round(extra, 2), "saved_jd": saved_jd,
        "kwh_off_meter": round(before_kwh - after_kwh, 1), "real_cut_kwh": round(real_cut, 1),
        "co2_kg_saved": round(real_cut * emission_factor(), 1),
    }


def _sources() -> list[str]:
    t = load_tariffs()
    out = []
    for key in ("residential_subsidized", "monthly_support", "ev_time_of_use", "emission_factor"):
        src = (t.get(key) or {}).get("source")
        if src:
            out.append(f"{key.replace('_', ' ')}: {src}")
    out.append("Weather: Open-Meteo (open-meteo.com), API or stored history, Amman 31.95 N 35.93 E.")
    return out


def build_report(conn, plan_id: int, out_path: str | Path | None = None) -> dict:
    """Write the PDF for an approved plan. Never raises: errors come back as {"ok": False}."""
    try:
        from fpdf import FPDF
    except ImportError:
        return {"ok": False, "error": "fpdf2 is not installed (pip install -r requirements.txt)."}
    plan = db.get_plan(conn, plan_id)
    if plan is None:
        return {"ok": False, "error": f"No plan {plan_id}."}
    if plan["status"] != "approved":
        return {"ok": False, "error": "A report is only made for an approved plan."}
    h = db.get_household(conn, plan["household_id"]) or {}
    chosen = plan["options"][0]
    fig = _figures(conn, plan)
    f = plan["forecast"]
    cycle_end = f.get("cycle_end") or ""
    actions = db.get_actions(conn, plan_id)
    readings = db.get_readings(conn, plan["household_id"])

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, margin=12)
    pdf.add_page()
    w = pdf.epw

    def heading(text):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(*TITLE_BLUE)
        pdf.cell(w, 7, _latin(text), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "", 10)

    def line(text, bold=False):
        pdf.set_font("Helvetica", "B" if bold else "", 10)
        pdf.multi_cell(w, 5, _latin(text), new_x="LMARGIN", new_y="NEXT")

    def table(rows, widths):
        pdf.set_font("Helvetica", "", 10)
        for i, row in enumerate(rows):
            pdf.set_font("Helvetica", "B" if i == 0 else "", 10)
            for cell, cw in zip(row, widths):
                pdf.cell(w * cw, 6, _latin(cell), border=1)
            pdf.ln(6)

    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*TITLE_BLUE)
    pdf.cell(w, 10, "Bracket Guard - end-of-cycle report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*GREY)
    pdf.set_font("Helvetica", "", 10)
    status = "projected savings"
    label = plan["household_id"]
    if not label.isascii():
        label = f"for plan #{plan_id}"
    line(f"Household {label} (synthetic) | {h.get('people', '?')} people | "
         f"EV: {'yes' if h.get('has_ev') else 'no'} | cycle {plan['cycle_start']} to {cycle_end} | "
         f"{status}")
    pdf.set_text_color(0, 0, 0)

    heading("Result")
    table([["", "Without the plan", "With the plan"],
           ["kWh this cycle", f"{fig['before_kwh']}", f"{fig['after_kwh']}"],
           ["Bill (JD)", f"{fig['before_jd']:.2f}", f"{fig['after_jd']:.2f}"],
           ["Over 600 kWh?", "yes" if fig["before_kwh"] > 600 else "no",
            "yes" if fig["after_kwh"] > 600 else "no"]], [0.4, 0.3, 0.3])
    pdf.ln(2)
    line(f"Money saved: JD {fig['saved_jd']:.2f} (after JD {fig['extra_cost_jd']:.2f} paid at public "
         f"charging stations, excluding fees).", bold=True)
    line(f"Energy really cut: {fig['real_cut_kwh']:.1f} kWh -> {fig['co2_kg_saved']:.1f} kg CO2 avoided "
         f"({emission_factor()} kg CO2/kWh). kWh moved off the house meter: {fig['kwh_off_meter']:.1f}.")
    line("Only reductions in energy use count toward avoided emissions. Moving a charge counts as zero.")

    if h.get("has_ev"):
        from core.ev_share import for_household
        ev = for_household(h, f, month=int(str(plan["cycle_start"])[5:7]))
        if ev.get("ok"):
            heading("Car charging on the house meter (estimate)")
            line(f"Car: {ev['ev_kwh']:.1f} kWh of {ev['total_kwh']:.1f} kWh ({ev['ev_pct_kwh']:.0f}%), adding "
                 f"JD {ev['ev_jd']:.2f} to the bill ({ev['ev_pct_jd']:.0f}%), i.e. {ev['ev_fils_per_kwh']} fils per car kWh. "
                 f"Bill without the car: JD {ev['bill_without_ev_jd']:.2f}."
                 + (" The car pushes the home over 600 kWh." if ev["ev_pushes_over_600"] else ""))
            line(f"On a dedicated EV meter at the home off-peak rate the same kWh would cost JD "
                 f"{ev['dedicated_meter_offpeak_jd']:.2f}. Estimate, not metered: car kWh = {ev['ev_kwh_per_day']} "
                 f"kWh/day ({ev['estimated_from']}) x {ev['cycle_days']} days + {ev['planned_ev_kwh']:.0f} kWh planned; "
                 "car JD = bill with the car - bill without it.")

    heading("How the forecast was made")
    line(f"forecast = kWh so far + daily rate x days left x weather factor + planned EV kWh")
    line(f"         = {fig['kwh_so_far']} + {fig['daily_rate']} x {fig['days_left']} x {fig['weather_factor']} "
         f"+ {fig['planned_ev_kwh']} = {fig['before_kwh']} kWh  (range {fig['low']}-{fig['high']})")
    line(f"Weather: {fig['weather_source']}. Daily degree-day ratio clamped 0.7-1.4, phased in over 14 days."
         if fig["weather_used"] else "Weather unavailable or incomplete. Neutral factor 1.0.")
    if readings:
        r0, r1 = readings[0], readings[-1]
        line(f"Meter readings stored: {len(readings)} (first {r0['reading_kwh']:,.0f} on {r0['read_on']}, "
             f"latest {r1['reading_kwh']:,.0f} on {r1['read_on']}).")

    heading("Approved plan")
    for a in chosen.get("actions", []):
        line(f"- {a.get('title', a) if isinstance(a, dict) else a}")
    line(f"Decision: {plan['status']} by {plan.get('decided_by') or '?'} on {_amman(plan.get('decided_at'))}.")

    heading("What was done after approval")
    if not actions:
        line("Nothing yet.")
    for a in actions:
        p = a["payload"] or {}
        what = _action_text(p)
        delivery = p.get("delivery") or {}
        sent = "" if a["kind"] == "log_plan" else (" - delivered" if delivery.get("ok") else " - NOT delivered")
        line(f"- {a['kind']}: {what}{sent}")

    heading("Subsidized tariff used")
    line("JD per kWh: 0.050 for 1-300 kWh, 0.100 for 301-600 kWh, 0.200 above 600 kWh (each block only for the kWh "
         "inside it). Monthly support: JD 2.5 (51-200 kWh), JD 2 (201-600 kWh), none above 600. Bill = energy - support.")

    heading("Sources")
    pdf.set_font("Helvetica", "", 8)
    for s in _sources():
        pdf.multi_cell(w, 4.5, _latin(s), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*GREY)
    pdf.multi_cell(w, 4.5, _latin(f"Generated {_amman(dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S'))} by Bracket Guard. All figures "
                                  "computed by code from stored readings and the tariff; synthetic household."),
                   new_x="LMARGIN", new_y="NEXT")

    data = bytes(pdf.output())
    path = Path(out_path) if out_path else Path(tempfile.mkdtemp()) / f"bracket-guard-plan{plan_id}.pdf"
    path.write_bytes(data)
    saved = db.save_report(conn, plan["household_id"], plan["cycle_start"], cycle_end, fig["after_kwh"],
                           fig["after_jd"], saved_jd=fig["saved_jd"], saved_kwh=fig["real_cut_kwh"],
                           co2_kg_saved=fig["co2_kg_saved"], path=str(path))
    return {"ok": True, "path": str(path), "pdf": data, "report_id": saved.get("report_id"), "figures": fig}
