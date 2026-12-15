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
import math
import os
import re
import tempfile
from pathlib import Path

import altair as alt
import pandas as pd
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
from core.ev_share import for_household as ev_share_for  # noqa: E402
from core.history import THRESHOLDS, before_after, cycle_series, usage_by_period  # noqa: E402
from core.forecast import forecast_cycle, heating_cooling_projection  # noqa: E402
from core.i18n import LANGS, action_title, ar_error, t  # noqa: E402
from core.options import WATER_HEATER_KW, WATER_HEATER_MAX_SHARE, appliance_breakdown  # noqa: E402
from core.simulator import SimulatorError, ev_available_kwh, simulate  # noqa: E402
from reports.report import build_report  # noqa: E402

st.set_page_config(page_title="Bracket Guard", page_icon="⚡", layout="centered")
NEW = "+ New household (your own numbers)"


# ------------------------------------------------------------------ language (English / العربية)

def lang() -> str:
    return st.session_state.get("lang", "en")


def tr(en: str, ar: str) -> str:
    """UI text in the chosen language. Numbers are formatted by the caller from computed values."""
    return ar if lang() == "ar" else en


def err_text(msg) -> str:
    """A tool error in the chosen language (tools write English; known errors have an Arabic version)."""
    msg = "" if msg is None else str(msg)
    return (ar_error(msg) or msg) if lang() == "ar" else msg


# chart / table labels that come from core/ in English
LABELS_AR = {
    "Measured": "المقاس", "Forecast": "التوقع", "Forecast low": "أقل توقع", "Forecast high": "أعلى توقع",
    "With the plan": "مع الخطة", "Without the plan": "بدون الخطة",
    "up to 300": "لحد 300", "301–600": "301–600", "over 600": "فوق 600",
    "300 kWh: 50 -> 100 fils": "300 kWh: من 50 لـ 100 فلس",
    "600 kWh: 100 -> 200 fils, JD 2 support lost": "600 kWh: من 100 لـ 200 فلس، وبيروح دعم 2 دينار",
}
DEMO_NOTE_AR = "بدنا نشحن السيارة بالبيت يوم 28 تشرين الثاني، حوالي 20 kWh."


def tl(label: str) -> str:
    return LABELS_AR.get(label, label) if lang() == "ar" else label


# Palette (also in .streamlit/config.toml): limestone canvas, ivory cards, sand borders,
# emerald actions, amber at the 300 kWh step, terracotta at the 600 kWh cliff.
EMERALD, EMERALD_SOFT, AMBER, TERRA = "#1B5E43", "#6E9C84", "#D97706", "#C2410C"
SAND, INK, MUTED, LIMESTONE = "#E5DFD5", "#1F2A24", "#6B675F", "#FAF8F5"
CHART_BG, CHART_GRID = "#FFFFFF", "#EFEAE2"
LIGHT_PALETTE = dict(EMERALD="#1B5E43", EMERALD_SOFT="#6E9C84", AMBER="#D97706", TERRA="#C2410C",
                     SAND="#E5DFD5", INK="#1F2A24", MUTED="#6B675F", CHART_BG="#FFFFFF", CHART_GRID="#EFEAE2")
DARK_PALETTE = dict(EMERALD="#5DB58B", EMERALD_SOFT="#3E7D60", AMBER="#F0A848", TERRA="#EE8A63",
                    SAND="#2A3630", INK="#E6ECE8", MUTED="#9AA59F", CHART_BG="#141D19", CHART_GRID="#24302A")


def is_dark() -> bool:
    """True when the viewer picked the dark theme (menu ⋮ → Settings). Unknown → light."""
    try:
        return (st.context.theme.type or "light") == "dark"
    except Exception:
        return False


def apply_palette() -> None:
    """Chart colours follow the active theme (values only; every number still comes from core/)."""
    globals().update(DARK_PALETTE if is_dark() else LIGHT_PALETTE)

BASE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap');
:root { --bg-sand: #E5DFD5; --bg-ink: #1F2A24; --bg-muted: #6B675F; --bg-emerald: #1B5E43;
        --bg-amber: #D97706; --bg-terra: #C2410C; }
.block-container { padding-top: 3.4rem; max-width: 820px; }
/* hero banner (dark, inspired by cinematic product pages): only this block is dark */
.bg-hero { position: relative; overflow: hidden; border-radius: 18px; padding: 1.4rem 1.6rem 1.5rem;
  margin: 0 0 0.9rem; color: #EEF2EE;
  background:
    radial-gradient(ellipse 70% 90% at 92% 115%, rgba(217,119,6,0.30), transparent 60%),
    radial-gradient(ellipse 80% 100% at 105% -20%, rgba(27,94,67,0.75), transparent 62%),
    radial-gradient(ellipse 60% 70% at -10% 120%, rgba(194,65,12,0.18), transparent 60%),
    linear-gradient(160deg, #0E1A15 0%, #0A120E 55%, #0B0F0D 100%); }
.bg-hero::before { content: ""; position: absolute; width: 520px; height: 520px; right: -170px; top: -250px;
  border-radius: 50%; border: 1.5px solid rgba(214,232,222,0.28);
  box-shadow: 0 0 40px rgba(110,156,132,0.35), inset 0 0 60px rgba(110,156,132,0.18); pointer-events: none; }
.bg-hero::after { content: ""; position: absolute; width: 760px; height: 760px; right: -330px; top: -380px;
  border-radius: 50%; border: 1px solid rgba(241,211,166,0.16); pointer-events: none; }
.bg-hero > * { position: relative; z-index: 1; }
.bg-hero .bg-top { display: flex; justify-content: space-between; align-items: center; gap: 1rem;
  font-size: 0.78rem; color: rgba(238,242,238,0.62); margin-bottom: 1.4rem; }
.bg-hero .bg-mark { font-weight: 700; color: #FFFFFF; font-size: 0.95rem; letter-spacing: 0.01em; }
.bg-hero .bg-mark i { font-style: normal; color: #8FC3A6; }
.bg-hero .bg-eyebrow { color: #8FC3A6; }
.bg-hero .bg-title { color: #FFFFFF; font-size: 2.55rem; line-height: 1.08; letter-spacing: -0.03em; margin-top: 0.3rem; }
.bg-hero .bg-title .dim { display: block; color: rgba(238,242,238,0.55); font-weight: 600; }
.bg-hero .bg-lede { color: rgba(238,242,238,0.72); }
.bg-hero .bg-chip { background: rgba(255,255,255,0.06); border-color: rgba(255,255,255,0.16); color: #E7ECE8; }
.bg-hero .bg-chip.amber { border-color: rgba(241,211,166,0.45); color: #F6D9A8; }
.bg-hero .bg-chip.terra { border-color: rgba(238,170,140,0.5); color: #F4B79C; }
.bg-masthead.bg-hero { border-bottom: none; }
/* start page: how the agent works, five steps */
.bg-flow { display: flex; gap: 8px; margin: 0.4rem 0 1rem; flex-wrap: wrap; }
.bg-flow .bg-step { flex: 1 1 130px; background: #FFFFFF; border: 1px solid var(--bg-sand); border-radius: 12px;
  padding: 0.75rem 0.8rem; }
.bg-flow .bg-step b { display: block; font-size: 0.78rem; color: var(--bg-emerald); letter-spacing: 0.04em; margin-bottom: 0.2rem; }
.bg-flow .bg-step span { font-size: 0.86rem; color: var(--bg-ink); line-height: 1.35; }
.bg-flow .bg-step.bg-gate { border: 2px solid var(--bg-emerald); background: #EEF5F0; }
.bg-flow .bg-step small { display: block; color: var(--bg-muted); font-size: 0.74rem; margin-top: 0.25rem; }
/* the approval point: framed so it can't be missed */
.st-key-approval_gate { border: 2px solid var(--bg-emerald) !important; background: #F4F9F6; border-radius: 14px;
  padding: 0.9rem 1rem 1rem; }
.st-key-approval_gate blockquote, .st-key-approval_gate blockquote p { color: var(--bg-ink) !important; opacity: 1; }
.bg-gate-head { display: flex; align-items: center; gap: 0.5rem; font-weight: 700; color: var(--bg-emerald);
  font-size: 1.05rem; }
.bg-gate-sub { color: var(--bg-muted); font-size: 0.85rem; margin: 0.15rem 0 0.4rem; }
/* figures line up: kWh, JD and CO2 use tabular digits everywhere */
.stApp [data-testid="stMain"], [data-testid="stMetricValue"], [data-testid="stMetricDelta"],
.stApp [data-testid="stExpander"] summary, .stApp table { font-variant-numeric: tabular-nums; }
/* masthead */
.bg-masthead { border-bottom: 1px solid var(--bg-sand); padding-bottom: 1.1rem; margin-bottom: 0.6rem; }
.bg-eyebrow { font-size: 0.74rem; letter-spacing: 0.12em; text-transform: uppercase; color: var(--bg-emerald);
              font-weight: 600; margin-bottom: 0.35rem; }
.bg-title { font-size: 2.3rem; font-weight: 700; letter-spacing: -0.025em; color: var(--bg-ink); line-height: 1.1; }
.bg-title span { color: var(--bg-muted); font-weight: 500; }
.bg-lede { color: var(--bg-muted); font-size: 1.0rem; margin-top: 0.45rem; max-width: 60ch; }
.bg-scale { display: flex; gap: 0.5rem; flex-wrap: wrap; margin-top: 0.8rem; }
.bg-chip { font-size: 0.78rem; padding: 0.2rem 0.6rem; border-radius: 999px; border: 1px solid var(--bg-sand);
           background: #FFFFFF; color: var(--bg-ink); font-variant-numeric: tabular-nums; }
.bg-chip b { font-weight: 600; }
.bg-chip.amber { border-color: #F1D3A6; color: #92400E; }
.bg-chip.terra { border-color: #EEC2AE; color: #9A3412; }
/* headings */
.stApp h2, .stApp h3 { letter-spacing: -0.015em; color: var(--bg-ink); }
[data-testid="stSidebar"] h2 { font-size: 0.8rem; letter-spacing: 0.1em; text-transform: uppercase;
                               color: var(--bg-emerald); font-weight: 600; padding-top: 0.6rem; }
/* summary cards */
[data-testid="stMetric"] { background: #FFFFFF; border: 1px solid var(--bg-sand); border-radius: 12px;
                           padding: 0.85rem 1rem 0.75rem; }
[data-testid="stMetricLabel"] p { color: var(--bg-muted); font-size: 0.8rem; font-weight: 500; }
[data-testid="stMetricValue"] { letter-spacing: -0.02em; }
/* step list and boxes */
.stApp [data-testid="stExpander"] details { background: #FFFFFF; border: 1px solid var(--bg-sand); border-radius: 10px; }
.stApp [data-testid="stExpander"] summary p { font-size: 0.92rem; }
.stApp [data-testid="stAlertContainer"] { border-radius: 10px; border: 1px solid var(--bg-sand); background: #FFFFFF; color: var(--bg-ink); }
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { background: #EEF5F0; border-color: #CFE3D7; color: #14432F; }
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { background: #FDF6E7; border-color: #F1D9A8; color: #7C3A06; }
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { background: #FBEFE9; border-color: #EEC2AE; color: #8A2E0B; }
.stApp blockquote { border-left: 3px solid var(--bg-emerald); background: #FFFFFF; padding: 0.6rem 1rem;
                    border-radius: 0 10px 10px 0; color: var(--bg-ink); }
.stApp hr { border-color: var(--bg-sand); }
.stTabs [data-baseweb="tab"] p { font-weight: 600; }
/* primary buttons darken to a deeper emerald, never black */
.stApp [data-testid="stBaseButton-primary"]:hover, .stApp [data-testid="stBaseButton-primary"]:active,
.stApp [data-testid="stBaseButton-primary"]:focus:not(:active) { background-color: #164D37; border-color: #164D37; color: #FFFFFF; }
</style>
"""

DARK_CSS = """
<style>
:root { --bg-sand: #2A3630; --bg-ink: #E6ECE8; --bg-muted: #9AA59F; --bg-emerald: #5DB58B;
        --bg-amber: #F0A848; --bg-terra: #EE8A63; }
.bg-chip { background: #16201B; }
.bg-chip.amber { border-color: #6B4A1C; color: #F6C987; }
.bg-chip.terra { border-color: #6E3A26; color: #F4B79C; }
[data-testid="stMetric"], .stApp [data-testid="stExpander"] details, .stApp blockquote,
.bg-flow .bg-step { background: #141D19; }
.stApp [data-testid="stAlertContainer"] { background: #141D19; }
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { background: #12261C; border-color: #24543D; color: #BFE5D0; }
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { background: #2A2112; border-color: #5E4520; color: #F6D9A8; }
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { background: #2C1811; border-color: #6A3220; color: #F7C3AC; }
.bg-flow .bg-step.bg-gate { background: #12261C; border-color: #3E9B72; }
.st-key-approval_gate { background: #101F18; border-color: #3E9B72 !important; }
.bg-hero { box-shadow: 0 0 0 1px rgba(255,255,255,0.06); }
.stApp [data-testid="stBaseButton-primary"]:hover, .stApp [data-testid="stBaseButton-primary"]:active,
.stApp [data-testid="stBaseButton-primary"]:focus:not(:active) { background-color: #2F7F5C; border-color: #2F7F5C; }
</style>
"""

RTL_CSS = """
<style>
.stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp button, .stApp input, .stApp textarea,
.stApp [data-testid="stMarkdownContainer"], .bg-title, .bg-lede, .bg-eyebrow, [data-testid="stMetricValue"] {
  font-family: 'IBM Plex Sans Arabic', 'Plus Jakarta Sans', system-ui, sans-serif; }
.bg-eyebrow { letter-spacing: 0; }
.bg-hero::before { right: auto; left: -170px; } .bg-hero::after { right: auto; left: -330px; }
.bg-hero .bg-title { letter-spacing: 0; }
[data-testid="stSidebar"] h2 { letter-spacing: 0; }
.stApp [data-testid="stMain"], [data-testid="stSidebar"], .stApp [data-testid="stMarkdownContainer"],
.stApp [data-testid="stMetric"], .stApp [data-testid="stAlert"], .stApp [data-testid="stExpander"] summary,
.stApp input, .stApp textarea { direction: rtl; text-align: right; }
.stApp ul, .stApp ol { padding-right: 1.4em; padding-left: 0; }
.stApp li, .stApp li p { direction: rtl; text-align: right; }
.stApp blockquote { border-left: none; border-right: 3px solid #1B5E43; border-radius: 10px 0 0 10px; }
/* numbers in raw tool data, charts and slider tracks stay left-to-right */
.stApp [data-testid="stJson"], .stApp .vega-embed, .stApp code,
.stApp [data-testid="stSlider"] [data-baseweb="slider"], .stApp [data-testid="stSliderTickBar"] { direction: ltr; text-align: left; }
</style>
"""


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
    "get_weather": "Amman weather (Open-Meteo)", "forecast_end_of_cycle": "Forecast the end of the cycle",
    "read_voice_note": "Understand the voice note (Gemini audio)",
    "switch_to_fallback": "Gemini stopped here. Deterministic mode took over.",
    "price_kwh": "Price on the subsidized tariff", "get_ev_share": "Car's share of the meter (estimate)", "find_plan_options": "Find plans to stay under 600 kWh",
    "propose_plan": "Ask the head of household", "send_reminder": "Send a reminder (ntfy.sh push)",
    "schedule_device": "Record a device schedule", "log_plan": "Log the approved plan",
}


TOOL_LABELS_AR = {
    "get_household": "قراءة بيانات البيت", "record_reading": "حفظ قراءة العداد",
    "read_meter_photo": "قراءة صورة العداد (Gemini)",
    "switch_to_fallback": "Gemini وقف هون. الوكيل كمّل بالوضع الثابت.", "read_voice_note": "فهم الرسالة الصوتية (Gemini)",
    "get_cycle_usage": "الاستهلاك لحد هلّق بهالدورة", "get_weather": "طقس عمّان (Open-Meteo)",
    "forecast_end_of_cycle": "توقع آخر الدورة", "price_kwh": "السعر على التعرفة المدعومة",
    "get_ev_share": "حصة السيارة من العداد (تقدير)", "find_plan_options": "خطط عشان تضل تحت 600 kWh",
    "propose_plan": "سؤال رب الأسرة", "send_reminder": "إرسال تذكير (ntfy.sh)",
    "schedule_device": "تسجيل جدول جهاز", "log_plan": "تسجيل الخطة الموافق عليها",
}


def reason_text(reason: str) -> str:
    """Why Gemini is unavailable, in the chosen language (the English reason comes from agent/llm.py)."""
    if lang() != "ar":
        return reason
    r = (reason or "").lower()
    if "no gemini_api_key" in r:
        return "ما في مفتاح GEMINI_API_KEY"
    if "quota" in r:
        return "خلصت حصة Gemini المجانية مؤقتاً، جرّب بعد دقيقة"
    if "busy" in r:
        return "Gemini مشغول هلّق"
    if "refused" in r:
        return "مفتاح Gemini مرفوض"
    return "ما قدرنا نوصل لـ Gemini"


def tool_label(tool: str) -> str:
    return (TOOL_LABELS_AR if lang() == "ar" else TOOL_LABELS).get(tool, tool)


def explain(tool: str, out: dict) -> str | None:
    """One line showing the deterministic calculation behind a tool's numbers."""
    if lang() == "ar":
        return explain_ar(tool, out)
    try:
        if tool == "get_household":
            return f"{out['people']} people · EV: {'yes' if out['has_ev'] else 'no'} · protected: {out['protected'] or 'none'}"
        if tool == "record_reading":
            return (f"Stored {out.get('reading_kwh', '')} kWh on {out.get('read_on', '')} after the sanity checks."
                    + (f"  \n**Note:** {out['warning']}" if out.get("warning") else ""))
        if tool == "read_meter_photo":
            return f"Read **{out['reading_kwh']:,.0f} kWh** (confidence {out.get('confidence', '?')}); photo deleted after reading."
        if tool == "read_voice_note":
            got = [f"reading **{out['reading_kwh']} kWh**" if out.get("reading_kwh") is not None else "",
                   f"note: {out['note']}" if out.get("note") else ""]
            return (f"Heard: “{out.get('transcript', '')}” → " + " · ".join(g for g in got if g)
                    + "; audio deleted after listening.")
        if tool == "get_cycle_usage":
            return (f"{out['latest_kwh']:,.0f} − {out['baseline_kwh']:,.0f} (meter on {out['baseline_on']}) = "
                    f"**{out['kwh_so_far']} kWh** in {out['days_elapsed']} days · {out['days_left']} days left "
                    f"(cycle {out['cycle_start']} → {out['cycle_end']})")
        if tool == "get_weather":
            return (f"{out.get('source', 'Open-Meteo')} · Degree-days so far {out['past_degree_days']} over {out['past_days']} days · "
                    f"next {out['forecast_days']} days {out['forecast_degree_days']} "
                    f"(mean {out['past_mean_temp_c']} °C → {out['forecast_mean_temp_c']} °C)")
        if tool == "forecast_end_of_cycle":
            return (f"{out['kwh_so_far']} + {out['daily_rate']} kWh/day × {out['days_left']} days × weather "
                    f"{out['weather_factor']} + EV {out['planned_ev_kwh']} = **{out['forecast_kwh']} kWh** "
                    f"(range {out['low']}–{out['high']}) → bill JD {out['bill_jd']:.2f}, "
                    f"JD {out['extra_jd_over_600']:.2f} more than at 600 kWh")
        if tool == "get_ev_share":
            return (f"Car ≈ **{out['ev_kwh']:.1f} kWh** ({out['ev_pct_kwh']:.0f}%) adds **JD {out['ev_jd']:.2f}** "
                    f"({out['ev_pct_jd']:.0f}% of the bill): bill JD {out['bill_jd']:.2f} − JD "
                    f"{out['bill_without_ev_jd']:.2f} without the car · estimate, not metered")
        if tool == "price_kwh":
            return (f"{out['kwh']} kWh → energy JD {out['energy_jd']:.2f} − support JD {out['support_jd']:.2f} = "
                    f"**JD {out['total_jd']:.2f}**")
        if tool == "find_plan_options":
            if not out["plans"]:
                return "Already under 600 kWh: no plan needed." if out["under_limit"] else (out.get("note") or "")
            p = out["plans"][0]
            return (f"Need to avoid {out['needed_kwh']} kWh · first choice: {p['kwh_after']} kWh, JD "
                    f"{p['bill_before_jd']:.2f} → {p['bill_after_jd']:.2f}, saves JD {p['saved_jd']:.2f}, "
                    f"{p['co2_kg_saved']} kg CO2 · {len(out['plans'])} plan(s) priced jointly")
        if tool == "propose_plan":
            return f"Plan {out['plan_id']} saved as *proposed*. The agent stops here until a human decides."
        if tool in ("send_reminder", "schedule_device"):
            return "Delivered to ntfy.sh" if out.get("ok") and out.get("notified", True) else tr("Notification failed", "فشل إرسال التنبيه")
        if tool == "log_plan":
            return "Plan logged (allowed only because it is approved in the database)."
    except (KeyError, TypeError, ValueError):
        return None
    return None


def explain_ar(tool: str, out: dict) -> str | None:
    """Arabic version of explain(): the same computed numbers, Arabic words."""
    try:
        if tool == "get_household":
            prot = "، ".join(out["protected"]) if out["protected"] else "لا شيء"
            return f"{out['people']} أشخاص · سيارة كهربائية: {'نعم' if out['has_ev'] else 'لا'} · ممنوع نلمس: {prot}"
        if tool == "record_reading":
            return (f"انحفظت القراءة {out.get('reading_kwh', '')} kWh بتاريخ {out.get('read_on', '')} بعد فحص المنطقية."
                    + (f"  \n**تنبيه:** {out['warning']}" if out.get("warning") else ""))
        if tool == "read_meter_photo":
            return f"القراءة **{out['reading_kwh']:,.0f} kWh** (الثقة {out.get('confidence', '?')})؛ انحذفت الصورة بعد القراءة."
        if tool == "read_voice_note":
            got = [f"القراءة **{out['reading_kwh']} kWh**" if out.get("reading_kwh") is not None else "",
                   f"الملاحظة: {out['note']}" if out.get("note") else ""]
            return (f"سمعت: «{out.get('transcript', '')}» ← " + " · ".join(g for g in got if g)
                    + "؛ انحذف التسجيل بعد السماع.")
        if tool == "get_cycle_usage":
            return (f"{out['latest_kwh']:,.0f} − {out['baseline_kwh']:,.0f} (العداد بتاريخ {out['baseline_on']}) = "
                    f"**{out['kwh_so_far']} kWh** خلال {out['days_elapsed']} يوم · باقي {out['days_left']} يوم "
                    f"(الدورة {out['cycle_start']} ← {out['cycle_end']})")
        if tool == "get_weather":
            return (f"{out.get('source', 'Open-Meteo')} · درجات التدفئة/التبريد لحد هلّق {out['past_degree_days']} خلال {out['past_days']} يوم · "
                    f"الأيام الـ{out['forecast_days']} الجاية {out['forecast_degree_days']} "
                    f"(المعدل {out['past_mean_temp_c']} °C ← {out['forecast_mean_temp_c']} °C)")
        if tool == "forecast_end_of_cycle":
            return (f"{out['kwh_so_far']} + {out['daily_rate']} kWh/يوم × {out['days_left']} يوم × عامل الطقس "
                    f"{out['weather_factor']} + السيارة {out['planned_ev_kwh']} = **{out['forecast_kwh']} kWh** "
                    f"(المدى {out['low']}–{out['high']}) ← الفاتورة {out['bill_jd']:.2f} دينار، "
                    f"أكثر بـ {out['extra_jd_over_600']:.2f} دينار من 600 kWh")
        if tool == "get_ev_share":
            return (f"السيارة ≈ **{out['ev_kwh']:.1f} kWh** ({out['ev_pct_kwh']:.0f}%) بتزيد **{out['ev_jd']:.2f} دينار** "
                    f"({out['ev_pct_jd']:.0f}% من الفاتورة): {out['bill_jd']:.2f} − {out['bill_without_ev_jd']:.2f} "
                    f"بدون السيارة · تقدير، مش عداد منفصل")
        if tool == "price_kwh":
            return (f"{out['kwh']} kWh ← طاقة {out['energy_jd']:.2f} − دعم {out['support_jd']:.2f} = "
                    f"**{out['total_jd']:.2f} دينار**")
        if tool == "find_plan_options":
            if not out["plans"]:
                return "تحت 600 kWh أصلاً: ما في داعي لخطة." if out["under_limit"] else (out.get("note") or "")
            p = out["plans"][0]
            return (f"لازم نوفّر {out['needed_kwh']} kWh · الخيار الأول: {p['kwh_after']} kWh، الفاتورة "
                    f"{p['bill_before_jd']:.2f} ← {p['bill_after_jd']:.2f}، توفير {p['saved_jd']:.2f} دينار، "
                    f"{p['co2_kg_saved']} كغ CO2 · {len(out['plans'])} خطة محسوبة")
        if tool == "propose_plan":
            return f"الخطة {out['plan_id']} انحفظت *مقترحة*. الوكيل بيوقف هون لحد ما رب الأسرة يقرر."
        if tool in ("send_reminder", "schedule_device"):
            return "وصل على ntfy.sh" if out.get("ok") and out.get("notified", True) else tr("Notification failed", "فشل إرسال التنبيه")
        if tool == "log_plan":
            return "الخطة انسجلت (مسموح بس لأنها موافق عليها بقاعدة البيانات)."
    except (KeyError, TypeError, ValueError):
        return None
    return None


def show_steps(steps):
    """Each tool call. If Gemini stopped mid-run, its partial steps are folded into one box above the
    deterministic run, so the same tools don't appear twice in the list."""
    cut = next((i for i, s in enumerate(steps) if s["tool"] == "switch_to_fallback"), None)
    if cut is not None:
        reason = steps[cut]["output"].get("reason", "")
        with st.expander(tr(f"{cut} step(s) before Gemini stopped ({reason}); the same tools ran again below",
                            f"{cut} خطوة قبل ما يوقف Gemini ({reason_text(reason)})؛ نفس الأدوات انعادت تحت"),
                         icon=":material/pause_circle:"):
            for s in steps[:cut]:
                st.markdown(f"- {tool_label(s['tool'])}")
        steps = steps[cut + 1:]
    for i, s in enumerate(steps, 1):
        out = s["output"] if isinstance(s["output"], dict) else {"ok": True}
        ok = out.get("ok", True)
        line = explain(s["tool"], out) if ok else None
        with st.expander(f"{i:02d}  {tool_label(s['tool'])}"
                         + (f" — {re.sub(r'[*]', '', line)[:70]}…" if line and len(line) > 70 else
                            (f" — {re.sub(r'[*]', '', line)}" if line else "")), expanded=not ok,
                         icon=":material/check_circle:" if ok else ":material/error:"):
            if not ok:
                st.warning(err_text(out.get("error")))
            if line:
                st.markdown(line)
            st.json({"input": s["input"], "output": out}, expanded=False)


def show_approval(result, show_message: bool = True):
    plan = result["plan"]["options"][0]
    f = result["plan"]["forecast"]
    st.subheader(tr("Approval needed", "بدنا موافقتك"))
    c1, c2, c3 = st.columns(3)
    c1.metric(tr("Forecast", "التوقع"), f"{f['forecast_kwh']} kWh",
              tr("range", "المدى") + f" {f['low']}–{f['high']}", delta_color="off", delta_arrow="off")
    c2.metric(tr("Bill if nothing changes", "الفاتورة إذا ما تغيّر إشي"), jd(f['bill_jd']))
    c3.metric(tr("Extra for going over 600", "الزيادة لأنك فوق 600"), jd(f['extra_jd_over_600']))
    st.markdown(tr("**Proposed plan**", "**الخطة المقترحة**"))
    for a in plan["actions"]:
        how = a.get("how") if lang() == "en" else None
        st.markdown(f"- {action_title(a, lang())}" + (f"  \n  <small>{how}</small>" if how else ""),
                    unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    c1.metric(tr("After the plan", "بعد الخطة"), f"{plan['kwh_after']} kWh")
    c2.metric(tr("Saves", "التوفير"), jd(plan['saved_jd']))
    c3.metric(tr("CO2 saved", "CO2 أقل"), f"{plan['co2_kg_saved']:.1f} " + tr("kg", "كغ"))
    best = plan.get("max_saving_under_limit_jd")
    if best is not None and plan["reaches_limit"]:
        st.caption(tr(f"We rank by least disruption, then savings. The largest saving among plans at or below "
                      f"600 kWh is JD {best:.2f}.",
                      f"منرتّب الخطط حسب أقل تغيير بالروتين وبعدها التوفير. أكبر توفير ضمن حد 600 هو {best:.2f} دينار."))
    if plan["extra_cost_jd"]:
        st.caption(tr(f"Savings include JD {plan['extra_cost_jd']:.2f} for station energy. "
                      "Any station service fee reduces the saving.",
                      f"حسبنا تكلفة الشحن بالمحطة {plan['extra_cost_jd']:.2f} دينار. أي عمولة إضافية بتقلّل التوفير."))
    if f.get("already_over_600"):
        st.info(tr("This home is already past 600 kWh this cycle, so the monthly support is lost. "
                   "The plan still lowers the bill: every kWh above 600 costs 200 fils.",
                   "البيت صار فوق 600 kWh بهالدورة، فراح الدعم الشهري. الخطة بتنزّل الفاتورة برضه: "
                   "كل kWh فوق 600 سعره 200 فلس."))
    elif not plan["reaches_limit"]:
        st.warning(tr("This plan gets closer but does not reach 600 kWh.",
                   "الخطة بتقرّبك بس ما بتوصّلك تحت 600 kWh."))
    hh = db.get_household(session_conn(), result["plan"]["household_id"])
    if hh and hh.get("has_ev"):
        show_ev_share(ev_share_for(hh, f, month=dt.date.fromisoformat(result["plan"]["cycle_start"]).month),
                      compact=True)
    if show_message and result.get("message"):
        st.markdown(tr("**Message to the household**", "**رسالة للبيت**"))
        st.markdown(f"> {result['message']}")


# ------------------------------------------------------------------ EV share + dashboard

def show_ev_share(ev: dict, compact: bool = False):
    """The car's share of the shared house meter. Always labelled as an estimate."""
    if not ev or not ev.get("ok"):
        return
    if ev.get("capped_at_meter"):
        st.caption(tr("Profile estimate capped at the total forecast. Check the charging profile.",
                      "تقدير الشحن وصل لسقف توقع العداد. راجع بيانات السيارة."))
    st.markdown(tr("**Car charging on the house meter (estimate)**", "**شحن السيارة على عداد البيت (تقدير)**"))
    c1, c2, c3 = st.columns(3)
    c1.metric(tr("Car kWh this cycle", "kWh السيارة بهالدورة"), f"{ev['ev_kwh']:.1f} kWh",
              f"{ev['ev_pct_kwh']:.0f}% " + tr("of the meter", "من العداد"), delta_color="off", delta_arrow="off")
    c2.metric(tr("Car's share of the bill", "حصة السيارة من الفاتورة"), jd(ev['ev_jd']),
              f"{ev['ev_pct_jd']:.0f}% " + tr("of the bill", "من الفاتورة"), delta_color="off", delta_arrow="off")
    c3.metric(tr("What each car kWh really costs", "كم بتكلف كل kWh للسيارة فعلياً"),
              f"{ev['ev_fils_per_kwh']} " + tr("fils", "فلس"),
              tr("pushes the home over 600", "بتطلّع البيت فوق 600") if ev["ev_pushes_over_600"] else "",
              delta_color="off", delta_arrow="off")
    if lang() == "ar":
        if not compact:
            st.caption(f"على عداد خاص للسيارة بسعر خارج الذروة (05:00–14:00) نفس الكمية بتكلف "
                       f"{ev['dedicated_meter_offpeak_jd']:.2f} دينار. الفاتورة بدون السيارة: {ev['bill_without_ev_jd']:.2f} دينار.")
        st.caption(f"تقدير مش قياس: عداد البيت الواحد ما بيفصل السيارة. kWh السيارة = {ev['ev_kwh_per_day']} kWh/يوم "
                   f"× {ev['cycle_days']} يوم" + (f" + {ev['planned_ev_kwh']:.0f} kWh مخطط" if ev.get("planned_ev_kwh") else "")
                   + "؛ تكلفة السيارة = الفاتورة مع السيارة − الفاتورة بدونها.")
        return
    if not compact:
        st.caption(f"On a dedicated EV meter at the home off-peak rate (05:00–14:00) the same kWh would cost "
                   f"JD {ev['dedicated_meter_offpeak_jd']:.2f}. Bill without the car: JD {ev['bill_without_ev_jd']:.2f}.")
    st.caption(f"Estimate, not metered: one house meter can't separate the car. Car kWh = "
               f"{ev['ev_kwh_per_day']} kWh/day ({ev['estimated_from']}) × {ev['cycle_days']} days"
               + (f" + {ev['planned_ev_kwh']:.0f} kWh planned" if ev.get("planned_ev_kwh") else "")
               + "; car JD = bill with the car − bill without it.")


def _latest_output(result, tool):
    for s in reversed((result or {}).get("steps", [])):
        if s["tool"] == tool:
            out = s.get("output")
            return out if isinstance(out, dict) and out.get("ok", True) else None
        if s["tool"] == "record_reading" and tool in ("get_cycle_usage", "forecast_end_of_cycle", "propose_plan"):
            break
    return None


def styled(chart):
    """Calm chart styling that matches the page: sand grid, muted axes, the app's fonts."""
    font = "IBM Plex Sans Arabic" if lang() == "ar" else "Plus Jakarta Sans"
    return (chart.properties(background=CHART_BG, padding={"left": 8, "right": 8, "top": 10, "bottom": 6})
            .configure(font=font)
            .configure_text(font=font)
            .configure_view(strokeWidth=0)
            .configure_axis(labelColor=MUTED, titleColor=MUTED, domainColor=SAND, tickColor=SAND,
                            gridColor=CHART_GRID, labelFontSize=11, titleFontSize=11, titleFontWeight=500)
            .configure_legend(labelColor=INK, titleColor=MUTED, labelFontSize=11, symbolStrokeWidth=2)
            .configure_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4))


def _rules(y_max, labels=True):
    t = pd.DataFrame([{**r, "label": tl(r["label"])} for r in THRESHOLDS if r["kwh"] <= y_max * 1.15])
    if t.empty:
        return None
    # fixed colours per line (not an encoded scale, which layered charts would share with the data)
    layers = []
    for _, row in t.iterrows():
        one = t[t["kwh"] == row["kwh"]]
        colour = AMBER if row["kwh"] <= 300 else TERRA
        layers.append(alt.Chart(one).mark_rule(strokeDash=[5, 4], strokeWidth=1.4, color=colour).encode(y="kwh:Q"))
        if labels:
            layers.append(alt.Chart(one).mark_text(align="left", dx=4, dy=-7, fontSize=11, fontWeight=600,
                                                   color=colour).encode(y="kwh:Q", text="label:N", x=alt.value(4)))
    return alt.layer(*layers)


def show_dashboard(conn, hid, as_of):
    """Charts for the household picked in the sidebar. All numbers from core/, none from the model."""
    h = db.get_household(conn, hid)
    if h is None:
        st.info(tr("Run the agent for this new household first; its dashboard appears here.",
                   "شغّل الوكيل لهالبيت الجديد أول، وبعدين بتطلع لوحته هون."))
        return
    result = st.session_state.get("result") if st.session_state.get("hid") == hid else None
    usage = _latest_output(result, "get_cycle_usage") or db.cycle_usage(conn, hid, as_of=as_of)
    forecast = _latest_output(result, "forecast_end_of_cycle")
    plan = None
    prop = _latest_output(result, "propose_plan")
    if prop and prop.get("plan_id") and (result.get("status") == "awaiting_approval"
                                         or st.session_state.get("approved_plan_id") == prop["plan_id"]):
        stored = db.get_plan(conn, prop["plan_id"])
        if stored:
            plan, forecast = stored["options"][0], forecast or stored["forecast"]

    st.subheader(f"{hid} · " + tr("this billing cycle", "دورة الفاتورة الحالية"))
    if not usage or not usage.get("ok"):
        st.info(usage.get("error") if usage else tr("No readings yet.", "ما في قراءات لسا."))
    else:
        if forecast:
            pts = pd.DataFrame(cycle_series(usage, forecast, plan))
            pts["series"] = pts["series"].map(tl)
            y_max = float(pts["kwh"].max())
            colors = alt.Scale(domain=[tl(x) for x in ("Measured", "Forecast", "Forecast low", "Forecast high",
                                                         "With the plan")],
                               range=[EMERALD, "#8A7A5C", "#D9CFBF", "#D9CFBF", EMERALD_SOFT])
            lines = alt.Chart(pts).mark_line(point=True).encode(
                x=alt.X("date:T", title=None),
                y=alt.Y("kwh:Q", title=tr("kWh this cycle (cumulative)", "kWh بهالدورة (تراكمي)")),
                color=alt.Color("series:N", scale=colors, title=None),
                strokeDash=alt.condition(f"datum.series == '{tl('Forecast low')}' || "
                                         f"datum.series == '{tl('Forecast high')}'",
                                         alt.value([3, 3]), alt.value([1, 0])),
                tooltip=["series:N", "date:T", "kwh:Q"])
            rules = _rules(max(y_max, 600))
            st.altair_chart(styled((lines + rules) if rules is not None else lines), width="stretch",
                            theme=None)
            c1, c2, c3 = st.columns(3)
            c1.metric(tr("Used so far", "المستهلك لحد هلّق"), f"{usage['kwh_so_far']} kWh",
                      f"{usage['days_elapsed']} " + tr("days", "يوم"), delta_color="off", delta_arrow="off")
            c2.metric(tr("Forecast", "التوقع"), f"{forecast['forecast_kwh']} kWh",
                      f"{forecast['low']}–{forecast['high']}", delta_color="off", delta_arrow="off")
            c3.metric(tr("Bill if nothing changes", "الفاتورة إذا ما تغيّر إشي"), jd(forecast['bill_jd']))
        else:
            st.caption(tr(f"Used so far: {usage['kwh_so_far']} kWh in {usage['days_elapsed']} days. "
                          "Run the agent to see the forecast against the 300 and 600 kWh lines.",
                          f"المستهلك لحد هلّق: {usage['kwh_so_far']} kWh خلال {usage['days_elapsed']} يوم. "
                          "شغّل الوكيل عشان تشوف التوقع مقابل خطّي 300 و600 kWh."))

    if forecast and plan:
        st.subheader(tr("Before vs after the plan", "قبل وبعد الخطة"))
        ba = pd.DataFrame(before_after(forecast, plan))
        ba["case"] = ba["case"].map(tl)
        c1, c2 = st.columns(2)
        base = alt.Chart(ba).encode(x=alt.X("case:N", title=None, sort=None, axis=alt.Axis(labelAngle=0)),
                                    color=alt.Color("case:N", legend=None,
                                                    scale=alt.Scale(domain=[tl("Without the plan"), tl("With the plan")],
                                                                    range=[TERRA, EMERALD])))
        kwh = base.mark_bar().encode(y=alt.Y("kwh:Q", title="kWh"), tooltip=["case", "kwh"])
        kwh_text = base.mark_text(dy=-8).encode(y="kwh:Q", text=alt.Text("kwh:Q", format=".2~f"))
        r = _rules(float(ba["kwh"].max()), labels=False)
        c1.altair_chart(styled(kwh + kwh_text + r if r is not None else kwh + kwh_text), width="stretch",
                        theme=None)
        jd_bars = base.mark_bar().encode(y=alt.Y("jd:Q", title=tr("JD (incl. public charging)", "دينار (مع الشحن العام)")), tooltip=["case", "jd"])
        jd_text = base.mark_text(dy=-8).encode(y="jd:Q", text=alt.Text("jd:Q", format=".2f"))
        c2.altair_chart(styled(jd_bars + jd_text), width="stretch", theme=None)
        st.caption(tr("Dashed lines: 300 and 600 kWh. JD with the plan includes what the public charging costs.",
                      "الخطوط المتقطعة: 300 و600 kWh. الدينار مع الخطة بيشمل تكلفة الشحن بالمحطة العامة."))

    if forecast and h.get("has_ev"):
        show_ev_share(ev_share_for(h, forecast, month=as_of.month))

    st.subheader(tr("Past months", "الأشهر الماضية"))
    periods = usage_by_period(db.get_readings(conn, hid))
    if not periods:
        st.caption(tr("Not enough meter readings yet for a history (needs two readings).",
                      "ما في قراءات كفاية لسجل سابق (بدها قراءتين)."))
        return
    hist = pd.DataFrame(periods)
    hist["block"] = hist["kwh"].apply(lambda k: tl("over 600") if k > 600 else
                                      (tl("301–600") if k > 300 else tl("up to 300")))
    bars = alt.Chart(hist).mark_bar().encode(
        x=alt.X("label:N", sort=None, title=None), y=alt.Y("kwh:Q", title="kWh"),
        color=alt.Color("block:N", title=tr("Tariff block", "شريحة التعرفة"),
                        scale=alt.Scale(domain=[tl("up to 300"), tl("301–600"), tl("over 600")],
                                        range=[EMERALD, "#E8A33D", "#A8350A"])),
        tooltip=["label:N", "kwh:Q", "days:Q", "bill_jd:Q"])
    r = _rules(float(hist["kwh"].max()), labels=False)
    st.altair_chart(styled(bars + r if r is not None else bars), width="stretch", theme=None)
    full = hist[~hist["partial"]]
    if full.empty:
        st.caption(tr("No full months yet: only the current cycle so far. Dashed lines: 300 and 600 kWh.",
                      "ما في أشهر كاملة لسا، بس الدورة الحالية. الخطوط المتقطعة: 300 و600 kWh."))
    elif lang() == "ar":
        st.caption(f"الخطوط المتقطعة: 300 و600 kWh. {len(full)} شهر كامل، منها {int((full['kwh'] > 600).sum())} فوق 600 kWh. "
                   f"المعدل {full['kwh'].mean():.0f} kWh، والفواتير بين {full['bill_jd'].min():.2f} و{full['bill_jd'].max():.2f} دينار.")
    else:
        st.caption(f"Dashed lines: 300 and 600 kWh. {len(full)} full months: {int((full['kwh'] > 600).sum())} over 600 kWh. "
                   f"Average {full['kwh'].mean():.0f} kWh, bills JD {full['bill_jd'].min():.2f}–{full['bill_jd'].max():.2f}.")


def show_weather_comparison(forecast, breakdown, estimated):
    """Compare an alternative model without repricing the approved or proposed plan."""
    if not forecast.get("weather_used") or forecast.get("raw_weather_factor") is None:
        return
    total = sum(breakdown.values())
    assumed = estimated or total <= 0
    share = 0.25 if assumed else (breakdown["heating"] + breakdown["cooling"]) / total
    alternative = heating_cooling_projection(forecast, share)
    with st.expander(tr("What if weather affected only heating and cooling?",
                        "كيف بتتغيّر النتيجة لو أثّر الطقس بس على التدفئة والتبريد؟")):
        left, right = st.columns(2)
        left.metric(tr("Plan forecast", "توقّع الخطة"), f"{forecast['forecast_kwh']} kWh")
        right.metric(tr("Experimental forecast", "توقّع تجريبي"), f"{alternative} kWh")
        source = tr("assumed", "افتراض") if assumed else tr("synthetic appliance profile", "بيانات الأجهزة الافتراضية")
        st.caption(tr(
            f"Heating and cooling account for {share:.1%} of use ({source}). The comparison applies the full "
            "weather ratio to that share alone. Extra EV charging stays separate. The proposed plan uses the original forecast.",
            f"حصّة التدفئة والتبريد {share:.1%} من الاستهلاك ({source}). هون طبّقنا عامل الطقس الكامل بس على هالحصة. "
            "شحن السيارة الإضافي بيضل منفصل. الخطة بتعتمد على التوقّع الأصلي."))
        if (alternative > 600) != (forecast["forecast_kwh"] > 600):
            st.warning(tr("The forecasts disagree about crossing 600 kWh. Take another reading before relying on the estimate.",
                          "التوقّعين مختلفين بخصوص تجاوز 600 kWh. خذ قراءة جديدة قبل الاعتماد على التقدير."))


def show_simulator(conn, hid, as_of):
    """What-if sliders. Every number from core/simulator.py (no model call), so it updates instantly."""
    h = db.get_household(conn, hid)
    if h is None:
        return
    st.divider()
    st.subheader(tr("What if…? Try your own changes", "شو لو…؟ جرّب تغييراتك"))
    result = st.session_state.get("result") if st.session_state.get("hid") == hid else None
    forecast = _latest_output(result, "forecast_end_of_cycle")
    live = forecast is not None
    if forecast is None:                      # no agent run yet: same formula, no weather adjustment
        u = db.cycle_usage(conn, hid, as_of=as_of)
        if not u or not u.get("ok"):
            st.caption(tr("Needs this cycle's readings first.", "بدها قراءات هالدورة أول."))
            return
        try:
            forecast = forecast_cycle(u["kwh_so_far"], u["days_elapsed"], u["days_left"])
        except ValueError as exc:
            st.caption(str(exc))
            return
    breakdown, estimated = appliance_breakdown(h.get("profile"), forecast["daily_rate"], as_of.month, h["has_ev"])
    st.caption(tr("Baseline: the agent's forecast." if live else
                  "Baseline: kWh so far + daily average × days left. Weather and the extra charge are excluded.",
                  "الأساس: توقع الوكيل." if live else
                  "الأساس: الاستهلاك لحد هلّق + المعدل اليومي × الأيام الباقية، بدون الطقس والشحن الإضافي.")
               + tr(f" {forecast['days_left']} days left.", f" باقي {forecast['days_left']} يوم."))

    show_weather_comparison(forecast, breakdown, estimated)
    ev_max = ev_available_kwh(breakdown, forecast["days_left"], forecast.get("planned_ev_kwh", 0.0))
    ev_max = min(ev_max, 200.0, forecast["forecast_kwh"] - forecast.get("kwh_so_far", 0))
    c1, c2 = st.columns(2)
    k = f"sim_{hid}_"
    ev = 0 if ev_max < 5 else c1.slider(tr("EV charging moved to a public station off-peak (kWh)", "شحن السيارة المنقول لمحطة عامة خارج الذروة (kWh)"),
                   0, int(ev_max // 5 * 5), 0, step=5, key=k + "ev",
                   help=tr("Off the house meter, but the car still uses it: saves money, not CO2.",
                           "بينزل عن عداد البيت بس السيارة بتستهلكه: بيوفّر مصاري مش CO2."))
    wh_cap_h = math.ceil(breakdown["water_heater"] * WATER_HEATER_MAX_SHARE / WATER_HEATER_KW / 0.5) * 0.5
    wh = 0.0 if breakdown["water_heater"] <= 0 else c2.slider(tr("Water heater: hours less per day", "سخان الماء: ساعات أقل باليوم"),
                   0.0, max(0.5, wh_cap_h), 0.0, step=0.5, key=k + "wh",
                   help=tr(f"Up to half of what the heater really uses ({breakdown['water_heater']:.1f} kWh/day).",
                           f"لحد نص استهلاك السخان الفعلي ({breakdown['water_heater']:.1f} kWh باليوم)."))
    sp = 0 if breakdown["heating"] + breakdown["cooling"] <= 0 else c1.slider(tr("Heater / AC milder by (°C)", "الصوبة / المكيف أخف بـ (°C)"), 0, 4, 0, key=k + "sp",
                   help=tr("Heater lower in winter, AC higher in summer.", "الصوبة أوطى بالشتا، المكيف أعلى بالصيف."))
    wx = c2.slider(tr("Coming weather vs forecast (°C, + = warmer)", "الطقس الجاي مقارنة بالتوقع (°C، + = أدفى)"),
                   -6, 6, 0, key=k + "wx")
    try:
        sim = simulate(forecast, breakdown, ev_shift_kwh=ev, water_heater_hours=wh,
                       setpoint_delta_c=sp, weather_shift_c=wx)
    except SimulatorError as exc:
        st.caption(str(exc))
        return

    c1, c2 = st.columns(2)
    c3, c4 = st.columns(2)
    c1.metric(tr("End of cycle", "آخر الدورة"), f"{sim['kwh_after']} kWh",
              (f"{sim['kwh_after'] - sim['baseline_kwh']:+.1f} kWh"
               if sim["kwh_after"] != sim["baseline_kwh"] else None), delta_color="inverse")
    c2.metric(tr("Bill (EMRC brackets)", "الفاتورة (شرائح الهيئة)"), jd(sim["bill_after_jd"]),
              tr("baseline ", "الأساس ") + jd(sim["bill_baseline_jd"]), delta_color="off", delta_arrow="off")
    c3.metric(tr("Saved vs baseline", "التوفير عن الأساس"), jd(sim["saved_jd"]),
              (tr("after station ", "ناقص المحطة ") + jd(sim["public_charging_jd"]))
              if sim["public_charging_jd"] else None, delta_color="off", delta_arrow="off")
    c4.metric(tr("CO2 avoided", "CO2 أقل"), f"{sim['co2_kg_avoided']:.1f} " + tr("kg", "كغ"))
    if sim["ev_moved_kwh"]:
        st.caption(tr("The off-peak station estimate excludes service fees.",
                      "تقدير الشحن خارج الذروة ما بشمل عمولة المحطة."))
    if sim["under_limit"]:
        keep_en = f", and the JD {sim['support_jd']:g} monthly support is kept" if sim["support_jd"] else ""
        keep_ar = f"، والدعم الشهري {sim['support_jd']:g} دينار بيضل" if sim["support_jd"] else ""
        st.success(icon=":material/verified:", body=tr(f"Stays under 600 kWh ({abs(sim['kwh_to_limit'])} kWh to spare): "
                      f"no 200-fils kWh{keep_en}.",
                      f"بتضل تحت 600 kWh (باقي {abs(sim['kwh_to_limit'])} kWh): ما في kWh بـ200 فلس{keep_ar}."))
    else:
        st.error(icon=":material/warning:", body=tr(f"Over the 600 kWh cliff by {sim['kwh_to_limit']} kWh: those kWh cost 200 fils "
                    "and the JD 2 monthly support is lost.",
                    f"فوق حد 600 kWh بـ {sim['kwh_to_limit']} kWh: هدول سعرهم 200 فلس وبيروح الدعم الشهري 2 دينار."))
    parts = [tr(f"weather {sim['weather_kwh']:+.1f}", f"الطقس {sim['weather_kwh']:+.1f}"),
             tr(f"car moved −{sim['ev_moved_kwh']:.1f}", f"السيارة −{sim['ev_moved_kwh']:.1f}"),
             tr(f"water heater −{sim['water_heater_cut_kwh']:.1f}", f"السخان −{sim['water_heater_cut_kwh']:.1f}"),
             tr(f"heater/AC −{sim['setpoint_cut_kwh']:.1f}", f"الصوبة/المكيف −{sim['setpoint_cut_kwh']:.1f}")]
    st.caption(f"{sim['forecast_kwh']} kWh · " + " · ".join(parts) + f" = {sim['kwh_after']} kWh. "
               + tr("Same rules as the agent's plans (2 kW water heater, 8 % per °C); CO2 counts real cuts only.",
                    "نفس قواعد خطط الوكيل (سخان 2 kW، و8% لكل درجة)؛ الـCO2 بس للتوفير الحقيقي.")
               + (tr(" Appliance split estimated from the daily rate.", " توزيع الأجهزة تقديري من المعدل اليومي.")
                  if estimated else ""))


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
    st.caption(tr("For the live test: any household, any numbers. It's added to your session only.",
                  "للتجربة المباشرة: أي بيت وأي أرقام. بينضاف لجلستك بس."))
    hid = st.text_input(tr("Household name", "اسم البيت"), value="JUDGE-1").strip().upper().replace(" ", "-") or "JUDGE-1"
    people = st.number_input(tr("People living there", "عدد الساكنين"), 1, 15, 4)
    has_ev = st.checkbox(tr("Has an electric car charged at home", "عندهم سيارة كهربائية بتنشحن بالبيت"))
    start_day = st.number_input(tr("Billing cycle starts on day", "دورة الفاتورة بتبلّش يوم"), 1, 28, 1)
    start_reading = st.text_input(tr("Meter reading at the start of this cycle", "قراءة العداد ببداية هالدورة"),
                                  placeholder=tr("e.g. 12000", "مثلاً 12000"))
    default_start = as_of.replace(day=int(start_day)) if as_of.day >= start_day else \
        (as_of.replace(day=1) - dt.timedelta(days=1)).replace(day=int(start_day))
    start_on = st.date_input(tr("…read on", "…بتاريخ"), value=default_start)
    protected = st.text_input(tr("Never touch (optional)", "ممنوع نلمس (اختياري)"),
                              placeholder=tr("e.g. heating, AC", "مثلاً heating, AC"))
    return {"hid": hid, "people": int(people), "has_ev": has_ev, "start_day": int(start_day),
            "start_reading": start_reading, "start_on": start_on,
            "protected": [p.strip() for p in protected.split(",") if p.strip()]}


def create_new_household(conn, form) -> str | None:
    """Store the judge's household and its cycle-start reading. Returns an error message or None."""
    if not form["start_reading"].strip():
        return tr("Type the meter reading at the start of this cycle.",
                  "اكتب قراءة العداد ببداية هالدورة (start of this cycle).")
    household = db.get_household(conn, form["hid"])
    stored = db.get_readings(conn, form["hid"]) if household else []
    if stored:
        try:
            same = (household["profile"].get("entered_by") == "judge"
                    and household["people"] == form["people"] and household["has_ev"] == form["has_ev"]
                    and household["cycle_start_day"] == form["start_day"]
                    and household["protected"] == form["protected"]
                    and stored[0]["read_on"] == form["start_on"].isoformat()
                    and stored[0]["reading_kwh"] == float(form["start_reading"]))
        except ValueError:
            same = False
        if not same:
            return tr("That household already exists with different details. Pick a new name or press Start over.",
                      "اسم البيت مستخدم ببيانات مختلفة. اختار اسم جديد أو اضغط ابدأ من جديد.")
    else:
        r = db.upsert_household(conn, form["hid"], form["people"], form["has_ev"],
                                profile={"synthetic": True, "entered_by": "judge"},
                                protected=form["protected"], cycle_start_day=form["start_day"])
        if not r.get("ok"):
            return err_text(r["error"])
        r = db.add_reading(conn, form["hid"], form["start_reading"], form["start_on"], source="typed",
                           notes="cycle start (entered in the web app)")
        if not r.get("ok"):
            return err_text(r["error"])
    return None


# ------------------------------------------------------------------ page

def masthead() -> str:
    """Dark hero with the promise and the tariff scale, so the 300 and 600 kWh lines are visible from the start."""
    return (
        '<div class="bg-masthead bg-hero">'
        '<div class="bg-top"><span class="bg-mark">Bracket <i>Guard</i></span>'
        f'<span>{tr("Team Emerald Energy · RoboCraft 2.0", "فريق Emerald Energy · RoboCraft 2.0")}</span></div>'
        f'<div class="bg-eyebrow">{tr("Electricity planning for Jordanian homes", "تخطيط الكهربا للبيت الأردني")}</div>'
        + tr('<div class="bg-title">See the bill<span class="dim">before it arrives</span></div>',
             '<div class="bg-title">شوف فاتورتك<span class="dim">قبل ما توصل</span></div>') +
        '<div class="bg-lede">' + tr(
            "An AI agent that forecasts this month's kWh with live weather and plans how to stay at or "
            "below 600 kWh. Nothing is sent without the household's approval. Fictional data only.",
            "وكيل ذكي بيتوقع استهلاك الشهر مع الطقس المباشر وبيخطط كيف تضل تحت 600 kWh، "
            "الحد اللي بتقفز عنده الفاتورة. ما بينبعت إشي بدون موافقة رب البيت. بيانات وهمية فقط.") + '</div>'
        '<div class="bg-scale">'
        f'<span class="bg-chip"><b>1–300</b> kWh · 50 {tr("fils", "فلس")}</span>'
        f'<span class="bg-chip amber"><b>301–600</b> kWh · 100 {tr("fils", "فلس")}</span>'
        f'<span class="bg-chip terra"><b>&gt;600</b> kWh · 200 {tr("fils, support lost", "فلس، وبيروح الدعم")}</span>'
        '</div></div>')


def jd(x: float) -> str:
    return f"{x:.2f} دينار" if lang() == "ar" else f"JD {x:.2f}"


def save_upload(upload, default_name: str) -> str:
    """Write an uploaded photo / recorded voice note to a private temp file (the reader deletes it)."""
    name = Path(getattr(upload, "name", "") or default_name).name or default_name
    path = Path(tempfile.mkdtemp()) / name
    path.write_bytes(upload.getvalue())
    return str(path)


def main():
    with st.sidebar:
        st.radio("Language · اللغة", list(LANGS), format_func=LANGS.get, horizontal=True, key="lang")
        st.caption(tr("Light or dark: menu ⋮ (top right) → Settings → theme.",
                      "فاتح أو غامق: القائمة ⋮ (فوق) ← Settings ← theme."))
    apply_palette()
    st.markdown(BASE_CSS, unsafe_allow_html=True)
    if is_dark():
        st.markdown(DARK_CSS, unsafe_allow_html=True)
    if lang() == "ar":
        st.markdown(RTL_CSS, unsafe_allow_html=True)
    st.markdown(masthead(), unsafe_allow_html=True)
    conn = session_conn()

    with st.sidebar:
        st.header(tr("1 · Household", "1 · البيت"))
        ids = [i for i in db.list_households(conn)
               if (db.get_household(conn, i)["profile"] or {}).get("entered_by") != "judge"]
        options = ["DEMO-1"] + [i for i in ids if i != "DEMO-1"] + [NEW]   # stable list, so the choice survives reruns
        choice = st.selectbox(tr("Household", "البيت"), options, key="household_choice",
                              format_func=lambda o: tr(o, "+ بيت جديد (أرقامك أنت)") if o == NEW else o,
                              help=tr("DEMO-1 is the case to try first. HH-01…HH-50 are synthetic households.",
                                      "DEMO-1 هي الحالة اللي بنجربها أول. HH-01…HH-50 بيوت وهمية."))
        is_new = choice == NEW
        as_of = st.date_input(tr("Today (for the agent)", "اليوم (بالنسبة للوكيل)"),
                              value=dt.date.today() if is_new else db.DEMO_AS_OF)
        form = None
        if is_new:
            form = new_household_form(conn, as_of)
            hid = form["hid"]
        else:
            hid = choice
            h = db.get_household(conn, hid)
            st.caption(tr(f"{h['people']} people · EV: {'yes' if h['has_ev'] else 'no'}",
                          f"{h['people']} أشخاص · سيارة كهربائية: {'نعم' if h['has_ev'] else 'لا'}"))
            last = db.get_readings(conn, hid)[-1:]
            if last:
                st.caption(tr(f"Last reading: {last[0]['reading_kwh']:,.0f} kWh on {last[0]['read_on']}",
                              f"آخر قراءة: {last[0]['reading_kwh']:,.0f} kWh بتاريخ {last[0]['read_on']}"))

        st.header(tr("2 · Reading", "2 · القراءة"))
        reading = st.text_input(tr("Meter reading today" + ("" if is_new else " (optional)"),
                                   "قراءة العداد اليوم" + ("" if is_new else " (اختياري)")),
                                placeholder=tr("e.g. 18936", "مثلاً 18936"))
        photo = st.file_uploader(tr("…or a meter photo", "…أو صورة العداد"), type=["jpg", "jpeg", "png", "webp"])
        voice = st.audio_input(tr("…or a voice note (reading and/or note)", "…أو رسالة صوتية (القراءة و/أو ملاحظة)"),
                               key="voice_note",
                               help=tr("Say it in Jordanian Arabic or English, e.g. “العداد 18936، وبدنا نشحن "
                                       "السيارة 20 كيلو”. The number is checked by code like a typed reading.",
                                       "احكي بالعربي الأردني أو بالإنجليزي، مثلاً: «العداد 18936، وبدنا نشحن السيارة "
                                       "20 كيلو». الرقم بنفحصه بالكود مثل القراءة المكتوبة."))
        note = st.text_input(tr("Note from the household (optional)", "ملاحظة من البيت (اختياري)"),
                             value=tr(db.DEMO_NOTE, DEMO_NOTE_AR) if hid == "DEMO-1" else "",
                             key=f"note_{lang()}_{hid}",
                             help=tr("e.g. a car charge they plan, guests coming, a trip away",
                                     "مثلاً شحنة سيارة مخططة، ضيوف جايين، سفرة"))
        run = st.button(tr("Run the agent", "شغّل الوكيل"), type="primary", width="stretch",
                        icon=":material/play_arrow:")
        if st.button(tr("Start over (fresh data)", "ابدأ من جديد (بيانات جديدة)"), width="stretch",
                     icon=":material/restart_alt:"):
            keep = st.session_state.get("lang", "en")
            for k in list(st.session_state):
                del st.session_state[k]
            st.session_state.lang = keep
            st.rerun()

    # A decision applies only to the exact inputs that produced this proposal.
    # The two translations of the built-in demo note express the same request.
    case_note = db.DEMO_NOTE if hid == "DEMO-1" and note in (db.DEMO_NOTE, DEMO_NOTE_AR) else note
    case = (choice, hid, as_of, form, reading.strip(), case_note,
            getattr(photo, "file_id", None), getattr(voice, "file_id", None))
    if run or st.session_state.get("case_inputs") != case:
        changed = not run and st.session_state.get("result", {}).get("status") == "awaiting_approval"
        for key in ("result", "agent", "approved_plan_id", "last_decision", "edit_note"):
            st.session_state.pop(key, None)
        st.session_state.case_inputs = case
        if changed:
            st.warning(tr("The inputs changed. Run the agent again to review a new plan.",
                          "المدخلات تغيّرت. شغّل الوكيل من جديد عشان تراجع الخطة الجديدة."))
    if run:
        err = None
        if is_new:
            if form["start_on"] != db.cycle_bounds(as_of, form["start_day"])[0]:
                err = tr("Set the starting reading date to the first day of this billing cycle.",
                         "اختار تاريخ قراءة البداية بأول يوم من دورة الفاتورة.")
            else:
                err = create_new_household(conn, form)
            if not err and not reading.strip() and photo is None and voice is None:
                err = tr("Type today's meter reading, upload a photo of the meter, or record a voice note.",
                         "اكتب قراءة العداد اليوم، أو ارفع صورة العداد، أو سجّل رسالة صوتية.")
        if err:
            st.session_state.update(result={"status": "error", "error": err, "steps": []}, agent=None, hid=hid,
                                    approved_plan_id=None, last_decision=None)
        else:
            photo_path = save_upload(photo, "meter.png") if photo is not None else None
            audio_path = save_upload(voice, "voice_note.wav") if voice is not None else None
            agent = Agent(conn, as_of=as_of)
            with st.spinner(tr("The agent is working…", "الوكيل شغّال…")):
                try:
                    result = agent.run(hid, reading_kwh=reading or None, note=note or None, photo_path=photo_path,
                                       audio_path=audio_path, lang=lang())
                finally:
                    # A typed reading can bypass both readers. Clean only our own temporary copies.
                    for upload_path in (photo_path, audio_path):
                        if upload_path:
                            Path(upload_path).unlink(missing_ok=True)
            st.session_state.update(agent=agent, result=result, hid=hid, approved_plan_id=None, last_decision=None)

    tab_agent, tab_dash = st.tabs([tr("Agent", "الوكيل"), tr("Dashboard", "لوحة الاستهلاك")])
    with tab_dash:
        show_dashboard(conn, hid, as_of)
        show_simulator(conn, hid, as_of)
    with tab_agent:
        agent_view(conn)


def how_it_works() -> str:
    """Five steps of the agent for the start page (text only; no numbers, no logic)."""
    steps = [
        (tr("1 · READING", "1 · القراءة"), tr("Typed, photo or voice note", "مكتوبة، صورة أو رسالة صوتية"), "", ""),
        (tr("2 · FORECAST", "2 · التوقع"), tr("kWh by cycle end, with live Amman weather", "kWh لآخر الدورة مع طقس عمّان المباشر"), "", ""),
        (tr("3 · PLAN", "3 · الخطة"), tr("Least-disruption way to stay under 600", "أسهل طريقة تضل تحت 600"), "", ""),
        (tr("4 · YOU APPROVE", "4 · أنت بتوافق"), tr("Approve, edit or reject", "موافقة، تعديل أو رفض"),
         tr("Nothing is sent before this", "ما بينبعت إشي قبل هيك"), " bg-gate"),
        (tr("5 · ACTION", "5 · التنفيذ"), tr("Push reminders, plan log, PDF report", "تذكيرات، سجل الخطة، تقرير PDF"), "", ""),
    ]
    cells = "".join(f'<div class="bg-step{cls}"><b>{h}</b><span>{b}</span>'
                    + (f"<small>{note}</small>" if note else "") + "</div>"
                    for h, b, note, cls in steps)
    return f'<div class="bg-flow">{cells}</div>'


def agent_view(conn):
    result = st.session_state.get("result")
    agent = st.session_state.get("agent")
    if not result:
        st.info(tr("Pick **DEMO-1** and press **Run the agent** to try the main case. "
                   "To test your own case, choose *New household* at the bottom of the list.",
                   "اختار **DEMO-1** واكبس **شغّل الوكيل** عشان تجرب الحالة الأساسية. "
                   "لتجربة بيتك، اختار *بيت جديد* بآخر القائمة."))
        st.markdown(how_it_works(), unsafe_allow_html=True)
        return
    if agent is not None:
        agent.ctx.conn = conn  # Streamlit reruns open a new connection

    if result.get("fallback"):
        st.warning(tr(f"Gemini is not available right now ({result['fallback']}). Bracket Guard finished in "
                      "**deterministic mode**: same tools, same numbers, same approval gate, template messages.",
                      f"Gemini مش متاح هلّق ({reason_text(result['fallback'])}). Bracket Guard كمّل **بالوضع الثابت**: "
                      "نفس الأدوات، نفس الأرقام، نفس بوابة الموافقة، ورسائل جاهزة."))
    st.subheader(tr("3 · What the agent did", "3 · شو عمل الوكيل"))
    show_steps(result.get("steps", []))

    if result["status"] == "awaiting_approval":
        show_approval(result, show_message=False)
        gate = st.container(key="approval_gate")
        gate.markdown('<div class="bg-gate-head">'
                      + tr("Waiting for your approval", "بنستنى موافقتك") + "</div>"
                      + '<div class="bg-gate-sub">'
                      + tr("Nothing is sent or logged until the head of the household decides. "
                           "The action tools refuse to run without an approved plan.",
                           "ما بينبعت ولا بينسجل إشي قبل ما رب البيت يقرر. "
                           "أدوات التنفيذ بترفض تشتغل بدون خطة موافَق عليها.") + "</div>",
                      unsafe_allow_html=True)
        if result.get("message"):
            gate.markdown(f"> {result['message']}")
        edit_note = gate.text_input(tr("If you choose Edit, say what to change", "إذا بدك تعدّل، احكي شو نغيّر"),
                                  key="edit_note",
                                  placeholder=tr("e.g. don't touch the heater, my mother is ill",
                                                 "مثلاً: لا تقربوا على الصوبة، أمي مريضة"))
        c1, c2, c3 = gate.columns(3)
        decision = None
        if c1.button(tr("Approve", "موافقة"), type="primary", width="stretch", icon=":material/check:"):
            decision = "approved"
        if c2.button(tr("Edit", "تعديل"), width="stretch", icon=":material/edit:"):
            decision = "edited"
        if c3.button(tr("Reject", "رفض"), width="stretch", icon=":material/close:"):
            decision = "rejected"
        if decision == "edited" and not edit_note.strip():
            st.warning(tr("Type what to change first, then press Edit.", "اكتب شو بدك تغيّر أول، وبعدين اكبس تعديل."))
            decision = None
        if decision:
            r = db.decide_plan(conn, result["plan_id"], decision, decided_by="head of household (web)",
                               note=edit_note or None)
            if not r.get("ok", True):
                st.error(err_text(r.get("error")))
                return
            if decision == "approved":
                st.session_state.approved_plan_id = result["plan_id"]
            st.session_state.last_decision = decision
            agent.lang = agent.ctx.lang = lang()          # the language picked now, not at the first run
            with st.spinner(tr("Carrying out your decision…", "عم ننفّذ قرارك…")):
                st.session_state.result = agent.resume(result["plan_id"], decision, edit_note or None)
            st.rerun()
    elif result["status"] == "error":
        st.error(result["error"])
        if "quota" in result["error"].lower():
            st.caption(tr("The free Gemini tier allows a few runs a minute. Wait about a minute, then press Run again.",
                          "النسخة المجانية من Gemini بتسمح بكم تشغيلة بالدقيقة. استنى دقيقة وشغّل مرة ثانية."))
    else:
        msg = (result.get("message") or "").strip()
        if st.session_state.get("last_decision") == "rejected":
            st.info(tr("Plan rejected. Nothing was sent and nothing was logged as an action.",
                       "انرفضت الخطة. ما انبعت إشي وما انسجل أي إجراء.")
                    + (f"  \n{msg}" if msg and msg.lower() not in ("done", "done.")
                       and msg not in (t("fb_rejected", "en"), t("fb_rejected", "ar")) else ""))
        else:
            steps = result.get("steps") or []
            last = steps[-1].get("output") if steps and isinstance(steps[-1], dict) else None
            stopped = isinstance(last, dict) and last.get("ok") is False and not result.get("plan_id")
            if stopped:   # the run stopped on a refused input: show it as a warning, not a green success
                st.warning(msg or tr("Stopped.", "وقفنا."), icon=":material/error:")
            else:
                st.success(msg or tr("Done.", "تم."))

    pid = st.session_state.get("approved_plan_id")
    if pid and result["status"] == "done":
        st.subheader(tr("4 · Reminders and report", "4 · التذكيرات والتقرير"))
        topic = household_topic(conn, st.session_state.hid)
        if topic:
            url = ntfy.topic_url(topic)
            pushes = [s["output"] for s in result.get("steps", [])
                      if s["tool"] in ("send_reminder", "schedule_device") and isinstance(s["output"], dict)]
            delivered = sum(1 for o in pushes if o.get("ok") and o.get("notified", True))
            c1, c2 = st.columns([2, 1])
            if delivered:
                c1.markdown(tr(f"{delivered} reminder(s) were pushed live to **[{url}]({url})**. Open it in any "
                               "browser, or scan the code with your phone (the ntfy app can also subscribe to it).",
                               f"انبعت {delivered} تذكير مباشرة على **[{url}]({url})**. افتحه بأي متصفح، "
                               "أو امسح الرمز بتلفونك (وبتقدر تشترك فيه من تطبيق ntfy)."))
            else:
                c1.warning(tr(f"The reminders could not be delivered just now (see the steps above). "
                              f"Their channel is {url}. Check the action log before retrying.",
                              f"ما قدرنا نوصّل التذكيرات هلّق (شوف الخطوات فوق). قناتها {url}. راجع سجل الإجراءات قبل إعادة المحاولة."))
            png = qr_png(url)
            if png:
                c2.image(png, caption=tr("Scan to see the reminders", "امسح الرمز لتشوف التذكيرات"), width=160)
        rep = st.session_state.get(f"report_{pid}")
        if rep is None:
            rep = build_report(conn, pid)
            st.session_state[f"report_{pid}"] = rep
        if rep.get("ok"):
            st.download_button(tr("Download end-of-cycle PDF report", "نزّل تقرير آخر الدورة (PDF، بالإنجليزي)"),
                               icon=":material/download:", data=rep["pdf"],
                               file_name=Path(rep["path"]).name, mime="application/pdf",
                               type="primary", width="stretch")
        else:
            st.warning(tr("Report not available: ", "التقرير مش متاح: ") + str(rep.get("error")))


main()
