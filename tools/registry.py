"""Tool schemas + dispatch for the agent loop.

Owner: Ghazi. Scaffolded by Samira's Claude in build step 7 (please review).

Every tool here makes a real call (SQLite, Open-Meteo, ntfy.sh) and every number it
returns is computed in code (CLAUDE.md hard rules 1 and 5). The language model only picks
which tool to call next and writes the words.

Approval gate (hard rule 4): `propose_plan` stores the plan as 'proposed' and the loop
stops for the human. Only the approval channel (web button / terminal prompt) can mark it
approved, through core.db.decide_plan. The action tools (send_reminder, schedule_device,
log_plan) all call core.db.require_approved_plan first and refuse otherwise.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from channels import ntfy
from core import db
from core.forecast import ForecastError, forecast_cycle
from core.options import OptionsError, build_options, kinds_to_avoid
from core.tariffs import TariffError, cost_of_crossing, load_tariffs, next_threshold_kwh, price
from tools import meter_reader, voice_reader, weather


@dataclass
class ToolContext:
    conn: Any
    as_of: dt.date
    notifier: Callable[..., dict] = ntfy.send
    weather_session: Any = None
    usage: dict = field(default_factory=dict)        # household_id -> cycle_usage
    weather: dict = field(default_factory=dict)      # household_id -> degree-day summary
    forecast: dict = field(default_factory=dict)     # household_id -> forecast
    options: dict = field(default_factory=dict)      # household_id -> build_options result
    awaiting_plan_id: int | None = None              # set by propose_plan: loop must stop
    photos: set = field(default_factory=set)
    voice_notes: set = field(default_factory=set)      # audio paths the household actually sent
    voice_results: dict = field(default_factory=dict)  # audio path -> what was heard (the file is gone after)
    lang: str = "en"                                   # language of messages to the household
    vision_client: Any = None
    avoid: dict = field(default_factory=dict)          # household -> kinds the household said not to touch (Edit)
    reading_error: dict = field(default_factory=dict)  # household -> why its new reading was not stored
    push_attempts: set = field(default_factory=set)   # (plan id, title, body), including unknown delivery
    active_household: str | None = None
    current_plan_id: int | None = None    # remains bound while this run executes an approval
    figures: set = field(default_factory=set)        # every number a tool returned (hard rule 5)


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


HID = {"type": "string", "description": "Household id, e.g. DEMO-1"}
PLAN_ID = {"type": "integer", "description": "Id of a plan the household APPROVED"}

TOOLS: list[dict] = [
    {"name": "get_household",
     "description": "Household profile: people, EV, appliances, protected items it must never touch, latest meter readings.",
     "input_schema": _obj({"household_id": HID}, ["household_id"])},
    {"name": "record_reading",
     "description": "Store a meter reading (kWh shown on the meter). Checks it is a number, not lower than "
                    "the last reading and not an impossible jump. Use the date of 'today' unless told otherwise.",
     "input_schema": _obj({"household_id": HID,
                           "reading_kwh": {"type": "string", "description": "The meter number as given"},
                           "read_on": {"type": "string", "description": "YYYY-MM-DD, optional"}},
                          ["household_id", "reading_kwh"])},
    {"name": "read_meter_photo",
     "description": "Read the kWh number from the household's meter photo (Gemini vision). Returns the reading "
                    "and confidence; then call record_reading with it. If it asks to confirm, ask the household.",
     "input_schema": _obj({"household_id": HID, "photo_path": {"type": "string"}}, ["household_id", "photo_path"])},
    {"name": "read_voice_note",
     "description": "Understand the household's voice note (Jordanian Arabic or English, Gemini audio): returns the "
                    "meter reading it contains (then call record_reading with it) and/or a household note in English "
                    "(use it like a typed note, e.g. a planned car charge -> planned_ev_kwh).",
     "input_schema": _obj({"household_id": HID, "audio_path": {"type": "string"}}, ["household_id", "audio_path"])},
    {"name": "get_cycle_usage",
     "description": "kWh used so far in the current billing cycle, days elapsed and days left, from stored readings.",
     "input_schema": _obj({"household_id": HID}, ["household_id"])},
    {"name": "get_weather",
     "description": "LIVE Open-Meteo temperatures for Amman over the current billing cycle: heating+cooling "
                    "degree-days so far and forecast for the days left. Call after get_cycle_usage.",
     "input_schema": _obj({"household_id": HID}, ["household_id"])},
    {"name": "forecast_end_of_cycle",
     "description": "Forecast end-of-cycle kWh (with range) from the cycle usage and, if fetched, the weather. "
                    "planned_ev_kwh: extra EV charging the household told you about.",
     "input_schema": _obj({"household_id": HID, "planned_ev_kwh": {"type": "number"}}, ["household_id"])},
    {"name": "get_ev_share",
     "description": "For a household with an electric car charged on the house meter: ESTIMATED kWh and JD the "
                    "car adds to this cycle's forecast bill (incremental method, from the charging profile), "
                    "and what a dedicated EV meter off-peak would cost. Call after forecast_end_of_cycle.",
     "input_schema": _obj({"household_id": HID}, ["household_id"])},
    {"name": "price_kwh",
     "description": "Bill in JD for a kWh total on the subsidized tariff, its bracket, and the extra JD caused by going over 600.",
     "input_schema": _obj({"kwh": {"type": "number"}}, ["kwh"])},
    {"name": "find_plan_options",
     "description": "Ranked plans that bring the forecast under 600 kWh, with kWh, JD and CO2 for each. "
                    "Skips the household's protected items. Call after forecast_end_of_cycle. "
                    "avoid: things the household said not to touch in an Edit (e.g. ['heater', 'car']).",
     "input_schema": _obj({"household_id": HID, "avoid": {"type": "array", "items": {"type": "string"}}},
                          ["household_id"])},
    {"name": "propose_plan",
     "description": "Store one ranked plan and ask the head of household to Approve / Edit / Reject. "
                    "After this call STOP: nothing may be sent until the household decides.",
     "input_schema": _obj({"household_id": HID,
                           "plan_rank": {"type": "integer", "description": "rank from find_plan_options"},
                           "message": {"type": "string", "description": "Short message to the household explaining the plan"}},
                          ["household_id", "plan_rank", "message"])},
    {"name": "send_reminder",
     "description": "Send a real push reminder to the household. Only for an APPROVED plan.",
     "input_schema": _obj({"approved_plan_id": PLAN_ID, "text": {"type": "string"},
                           "when": {"type": "string", "description": "When it applies, e.g. 'tomorrow 10:00'"}},
                          ["approved_plan_id", "text"])},
    {"name": "schedule_device",
     "description": "Record a device schedule (e.g. water heater on 05:00-06:00 only) and notify the household. "
                    "Only for an APPROVED plan.",
     "input_schema": _obj({"approved_plan_id": PLAN_ID, "device": {"type": "string"},
                           "schedule": {"type": "string"}}, ["approved_plan_id", "device", "schedule"])},
    {"name": "log_plan",
     "description": "Log the approved plan as active for this cycle. Only for an APPROVED plan.",
     "input_schema": _obj({"approved_plan_id": PLAN_ID}, ["approved_plan_id"])},
]
ACTION_TOOLS = {"send_reminder", "schedule_device", "log_plan"}


def _need(ctx: ToolContext, table: dict, hid: str, step: str) -> dict | None:
    if hid not in table:
        return {"ok": False, "error": f"Call {step} for {hid} first."}
    return None


def _household_topic(ctx: ToolContext, hid: str) -> str:
    import os
    if os.environ.get("NTFY_TOPIC"):
        return os.environ["NTFY_TOPIC"]
    h = db.get_household(ctx.conn, hid)
    profile = h["profile"]
    if not profile.get("ntfy_topic"):
        profile["ntfy_topic"] = ntfy.new_topic(hid)
        db.upsert_household(ctx.conn, hid, h["people"], h["has_ev"], profile=profile,
                            protected=h["protected"], cycle_start_day=h["cycle_start_day"])
    return profile["ntfy_topic"]


# ---------------------------------------------------------------- handlers

def t_get_household(ctx, household_id):
    h = db.get_household(ctx.conn, household_id)
    if h is None:
        return {"ok": False, "error": f"Unknown household '{household_id}'. Known: "
                                      + ", ".join(db.list_households(ctx.conn)[:10])}
    readings = db.get_readings(ctx.conn, household_id)[-3:]
    return {"ok": True, **{k: h[k] for k in ("id", "people", "has_ev", "protected")},
            "profile": {k: v for k, v in h["profile"].items() if k != "ntfy_topic"},
            "latest_readings": [{"read_on": r["read_on"], "reading_kwh": r["reading_kwh"]} for r in readings],
            "today": ctx.as_of.isoformat()}


def _invalidate_reading(ctx, household_id):
    # Even a rejected input makes a previously calculated plan unsafe to use.
    for table in (ctx.usage, ctx.weather, ctx.forecast, ctx.options):
        table.pop(household_id, None)
    ctx.current_plan_id = ctx.awaiting_plan_id = None
    ctx.figures.clear()
    ctx.reading_error[household_id] = "the new reading still needs to be stored"


def t_record_reading(ctx, household_id, reading_kwh, read_on=None):
    _invalidate_reading(ctx, household_id)
    res = db.add_reading(ctx.conn, household_id, reading_kwh, read_on or ctx.as_of, source="typed")
    if not res.get("ok"):
        ctx.reading_error[household_id] = res.get("error", "")
        res["next"] = "Do not forecast with old data. Tell the household why and how to send the reading again."
    else:
        ctx.reading_error.pop(household_id, None)
    return res


def t_read_voice_note(ctx, household_id, audio_path):
    if audio_path not in ctx.voice_notes:
        return {"ok": False, "error": "Unknown voice note. Use the audio path given in the household's message."}
    if audio_path in ctx.voice_results:   # the recording is deleted after one listen: same answer again
        return ctx.voice_results[audio_path]
    _invalidate_reading(ctx, household_id)
    res = voice_reader.read_voice(audio_path, client=ctx.vision_client)
    ctx.voice_results[audio_path] = res
    if not res.get("ok"):          # the household meant to give us something: don't plan from old data
        ctx.reading_error[household_id] = res.get("error", "the voice note could not be understood")
        res["next"] = "Do not forecast with old data. Ask them to record again or type it, then stop."
    elif res.get("reading_kwh") is None:  # a note-only recording needs no new reading
        ctx.reading_error.pop(household_id, None)
    return res


def t_read_meter_photo(ctx, household_id, photo_path):
    if photo_path not in ctx.photos:
        return {"ok": False, "error": "Unknown photo. Use the photo path given in the household's message."}
    _invalidate_reading(ctx, household_id)
    res = meter_reader.read_meter(photo_path, client=ctx.vision_client)
    if not res.get("ok"):          # same rule as a refused typed reading: never plan from old data
        ctx.reading_error[household_id] = res.get("error", "the photo could not be read")
        res["next"] = "Do not forecast with old data. Ask for a clearer photo or the typed number, then stop."
    # A recognized photo reading still needs to pass record_reading.
    return res


def t_get_cycle_usage(ctx, household_id):
    if household_id in ctx.reading_error:
        return {"ok": False, "error": "STOP: the household's new reading was not stored ("
                + ctx.reading_error[household_id] + ") Ask them to check it and send it again; "
                "do not forecast or propose a plan from old data."}
    res = db.cycle_usage(ctx.conn, household_id, as_of=ctx.as_of)
    if household_id in ctx.usage and ctx.usage[household_id] != res:
        # Another channel may have recorded a reading while this run was open.
        _invalidate_reading(ctx, household_id)
    if res.get("ok"):
        ctx.reading_error.pop(household_id, None)
        ctx.usage[household_id] = res
    return res


def t_get_weather(ctx, household_id):
    if (miss := _need(ctx, ctx.usage, household_id, "get_cycle_usage")):
        return miss
    u = ctx.usage[household_id]
    start = dt.date.fromisoformat(u["baseline_on"])
    end = dt.date.fromisoformat(u["cycle_end"]) - dt.timedelta(days=1)
    latest = dt.date.fromisoformat(u["latest_on"])
    end = min(end, latest + dt.timedelta(days=15))    # Open-Meteo forecasts at most 16 days ahead
    res = weather.get_range(start, max(end, start), today=latest, session=ctx.weather_session)
    source = "open-meteo (live)"
    if not res.get("ok"):                 # live API down: same calendar days from stored Amman history
        hist = weather.from_history(start, max(end, start), today=latest)
        if not hist.get("ok"):
            return res
        res, source = hist, f"stored Amman history ({res['error'].split('.')[0]})"
    days = res["days"]
    past = [d for d in days if d["date"] < u["latest_on"]]
    future = [d for d in days if d["date"] >= u["latest_on"]]
    summary = {
        "ok": True, "source": source,
        "past_days": len(past), "past_degree_days": round(sum(d["hdd"] + d["cdd"] for d in past), 1),
        "forecast_days": len(future), "forecast_degree_days": round(sum(d["hdd"] + d["cdd"] for d in future), 1),
        "past_mean_temp_c": round(sum(d["t_mean"] for d in past) / len(past), 1) if past else None,
        "forecast_mean_temp_c": round(sum(d["t_mean"] for d in future) / len(future), 1) if future else None,
    }
    ctx.weather[household_id] = summary
    return summary


def t_forecast(ctx, household_id, planned_ev_kwh=0.0):
    if (miss := _need(ctx, ctx.usage, household_id, "get_cycle_usage")):
        return miss
    u = ctx.usage[household_id]
    ctx.current_plan_id = ctx.awaiting_plan_id = None
    # Even a failed reforecast must not leave an old option available to propose.
    ctx.options.pop(household_id, None)
    ctx.forecast.pop(household_id, None)
    w = ctx.weather.get(household_id)
    try:
        f = forecast_cycle(
            u["kwh_so_far"], u["days_elapsed"], u["days_left"],
            past_degree_days=w["past_degree_days"] if w and w["past_days"] == u["days_elapsed"] else None,
            forecast_degree_days=w["forecast_degree_days"] if w else None,
            forecast_days=w["forecast_days"] if w else None,
            planned_ev_kwh=planned_ev_kwh or 0.0,
            previous_daily_rate=u.get("previous_daily_rate"))
    except ForecastError as exc:
        return {"ok": False, "error": str(exc)}
    f.update(ok=True, household_id=household_id, cycle_end=u["cycle_end"],
             weather_source=w.get("source", "unspecified") if f["weather_used"] else "no adjustment",
             bill_jd=price(f["forecast_kwh"])["total_jd"],
             extra_jd_over_600=cost_of_crossing(f["forecast_kwh"]),
             crosses_600=f["forecast_kwh"] > 600, range_crosses_600=f["high"] > 600,
             already_over_600=u["kwh_so_far"] > 600)
    ctx.forecast[household_id] = f
    return f


def t_ev_share(ctx, household_id):
    if (miss := _need(ctx, ctx.forecast, household_id, "forecast_end_of_cycle")):
        return miss
    from core.ev_share import for_household
    return for_household(db.get_household(ctx.conn, household_id), ctx.forecast[household_id],
                         month=ctx.as_of.month)


def t_price(ctx, kwh):
    try:
        p = price(kwh)
        return {"ok": True, **p, "extra_jd_over_600": cost_of_crossing(kwh),
                "next_threshold_kwh": next_threshold_kwh(kwh)}
    except TariffError as exc:
        return {"ok": False, "error": str(exc)}


def t_options(ctx, household_id, avoid=None):
    if (miss := _need(ctx, ctx.forecast, household_id, "forecast_end_of_cycle")):
        return miss
    f, h = ctx.forecast[household_id], db.get_household(ctx.conn, household_id)
    extra = [str(a) for a in (avoid or []) if isinstance(a, str)]
    for kind in extra:                      # remember for later rounds of this conversation
        ctx.avoid.setdefault(household_id, [])
        if kind not in ctx.avoid[household_id]:
            ctx.avoid[household_id].append(kind)
    protected = list(h["protected"]) + ctx.avoid.get(household_id, [])
    try:
        res = build_options(f["forecast_kwh"], f["days_left"], profile=h["profile"],
                            daily_rate=f["daily_rate"], has_ev=h["has_ev"], protected=protected,
                            month=ctx.as_of.month, planned_ev_kwh=f.get("planned_ev_kwh", 0.0),
                            kwh_so_far=f["kwh_so_far"])
    except OptionsError as exc:
        return {"ok": False, "error": str(exc)}
    ctx.options[household_id] = res
    return {"ok": True, "needed_kwh": res["needed_kwh"], "under_limit": res["under_limit"],
            "skipped_protected": res["skipped"], "appliance_breakdown_estimated": res["estimated"],
            "note": res.get("note"),
            "plans": [{k: p[k] for k in ("rank", "actions", "reaches_limit", "kwh_after", "bill_before_jd",
                                         "bill_after_jd", "extra_cost_jd", "saved_jd", "real_cut_kwh",
                                         "co2_kg_saved")} for p in res["plans"]]}


# --- hard rule 5: numbers in household-facing text must come from tool results -------------
_TIME = re.compile(r"\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:am|pm)\b|\b\d{4}-\d{2}-\d{2}\b", re.I)
_NUM = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
SMALL_FREE = 31          # day numbers, hours, counts ("2 hours", "28 Nov") are not computed figures


def _numbers_in(obj, out: set) -> set:
    if isinstance(obj, bool):
        return out
    if isinstance(obj, set):
        out |= obj
    elif isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers_in(v, out)
    elif isinstance(obj, str):
        for m in _NUM.findall(obj):
            out.add(float(m.replace(",", "")))
    return out


def _matches(value: float, known: set) -> bool:
    for k in known:
        for nd in (0, 1, 2, 3):
            if abs(round(k, nd) - value) < 1e-9 or abs(round(k * 1000) - value) < 1e-9:  # JD 0.103 = 103 fils
                return True
        if value.is_integer() and k >= 0 and int(k) == value:      # decimals dropped: 1567.5 -> 1567
            return True
    return False


def unsupported_numbers(text: str, *sources) -> list[str]:
    """Numbers in text that no tool result gives (allowing honest rounding). Times/dates are ignored."""
    known: set = set()
    for src in sources:
        _numbers_in(src, known)
    bad = []
    text = (text or "").translate(ARABIC_DIGITS).replace("٫", ".").replace("٬", ",")
    for m in _NUM.findall(_TIME.sub(" ", text)):
        v = float(m.replace(",", ""))
        if v.is_integer() and v <= SMALL_FREE:
            continue
        if not _matches(v, known):
            bad.append(m)
    return bad


def _tariff_figures() -> set:
    try:
        t = load_tariffs()
        t.pop("sources", None)
        return _numbers_in(t, set())
    except Exception:
        return {300.0, 600.0}


TARIFF_FIGURES = _tariff_figures()      # bracket limits, rates, support, emission factor


def _figure_sources(ctx, household_id, plan=None):
    return [TARIFF_FIGURES, ctx.figures, ctx.usage.get(household_id), ctx.forecast.get(household_id),
            ctx.weather.get(household_id), plan, db.get_household(ctx.conn, household_id)]


def t_propose(ctx, household_id, plan_rank, message):
    if (miss := _need(ctx, ctx.options, household_id, "find_plan_options")):
        return miss
    plans = {p["rank"]: p for p in ctx.options[household_id]["plans"]}
    if plan_rank not in plans:
        return {"ok": False, "error": f"No plan with rank {plan_rank}. Ranks: {sorted(plans)}"}
    bad = unsupported_numbers(message, *_figure_sources(ctx, household_id, plans[plan_rank]))
    if bad:
        return {"ok": False, "error": f"Your message has numbers that no tool returned: {', '.join(bad)}. "
                "Copy every kWh / JD / kg CO2 figure exactly from the tool results (or leave it out) and "
                "call propose_plan again."}
    u = ctx.usage[household_id]
    plan = {**plans[plan_rank], "message": message}
    res = db.create_plan(ctx.conn, household_id, u["cycle_start"], ctx.forecast[household_id], [plan])
    if res.get("ok"):
        ctx.current_plan_id = ctx.awaiting_plan_id = res["plan_id"]
        res["next"] = "Waiting for the head of household to Approve / Edit / Reject. Do not call any action tool."
    return res


def _gate(ctx, approved_plan_id) -> dict:
    if (isinstance(approved_plan_id, bool) or approved_plan_id != ctx.current_plan_id
            or ctx.current_plan_id is None):
        raise db.ApprovalError("This plan does not belong to the current run.")
    plan = db.require_approved_plan(ctx.conn, approved_plan_id)
    hid = plan["household_id"]
    if ctx.active_household is not None and hid != ctx.active_household:
        raise db.ApprovalError("This approval belongs to a different household.")
    if hid in ctx.reading_error or ctx.usage.get(hid) != db.cycle_usage(ctx.conn, hid, ctx.as_of):
        raise db.ApprovalError("Meter data changed. Run a new forecast before approving.")
    return plan


def _notify_once(ctx, plan, body, title):
    topic = _household_topic(ctx, plan["household_id"])
    key = (plan["id"], title, body)
    if key in ctx.push_attempts:
        raise db.ApprovalError("This notification was already attempted. Check the action log.")
    ctx.push_attempts.add(key)  # a timeout can occur after the receiver accepted the push
    try:
        return ctx.notifier(topic, body, title=title)
    except Exception:
        return {"ok": False, "error": "Could not confirm delivery. Check the receiver before retrying."}


def t_send_reminder(ctx, approved_plan_id, text, when=None):
    plan = _gate(ctx, approved_plan_id)
    bad = unsupported_numbers(text, *_figure_sources(ctx, plan["household_id"], plan))
    if bad:
        return {"ok": False, "error": f"Reminder has numbers that no tool returned: {', '.join(bad)}. "
                "Copy figures exactly from the tool results or leave them out."}
    body = f"{text} ({when})" if when else text
    sent = _notify_once(ctx, plan, body,
                        title="تذكير من Bracket Guard" if ctx.lang == "ar" else "Bracket Guard reminder")
    db.log_action(ctx.conn, plan["id"], "send_reminder", {"text": text, "when": when, "delivery": sent},
                  status="done" if sent.get("ok") else "failed")
    return sent


def t_schedule_device(ctx, approved_plan_id, device, schedule):
    plan = _gate(ctx, approved_plan_id)
    sent = _notify_once(ctx, plan,
                        f"جدول جديد ({device}): {schedule}" if ctx.lang == "ar" else
                        f"New schedule for the {device}: {schedule}",
                        title="جدول من Bracket Guard" if ctx.lang == "ar" else "Bracket Guard schedule")
    a = db.log_action(ctx.conn, plan["id"], "schedule_device",
                      {"device": device, "schedule": schedule, "delivery": sent},
                      status="done" if sent.get("ok") else "failed")
    return {"ok": True, "action_id": a["action_id"], "notified": sent.get("ok", False),
            "note": ("Schedule recorded and notification sent. No smart plug is connected." if sent.get("ok")
                     else "Schedule recorded. Notification failed. No smart plug is connected.")}


def t_log_plan(ctx, approved_plan_id):
    plan = _gate(ctx, approved_plan_id)
    for action in db.get_actions(ctx.conn, plan["id"]):
        if action["kind"] == "log_plan":
            return {"ok": True, "action_id": action["id"], "plan_id": plan["id"]}
    a = db.log_action(ctx.conn, plan["id"], "log_plan",
                      {"actions": [x["title"] for x in plan["options"][0]["actions"]],
                       "kwh_after": plan["options"][0]["kwh_after"], "saved_jd": plan["options"][0]["saved_jd"]})
    return {"ok": True, "action_id": a["action_id"], "plan_id": plan["id"]}


HANDLERS = {
    "get_household": t_get_household, "record_reading": t_record_reading,
    "read_meter_photo": t_read_meter_photo, "read_voice_note": t_read_voice_note,
    "get_cycle_usage": t_get_cycle_usage, "get_weather": t_get_weather,
    "forecast_end_of_cycle": t_forecast, "price_kwh": t_price, "get_ev_share": t_ev_share, "find_plan_options": t_options,
    "propose_plan": t_propose, "send_reminder": t_send_reminder,
    "schedule_device": t_schedule_device, "log_plan": t_log_plan,
}


def dispatch(ctx: ToolContext, name: str, args: dict) -> dict:
    """Run one tool. Never raises: errors come back as {"ok": False, "error": ...}."""
    handler = HANDLERS.get(name)
    if handler is None:
        return {"ok": False, "error": f"Unknown tool '{name}'."}
    if not isinstance(args, dict):
        return {"ok": False, "error": "Tool input must be an object."}
    if ctx.active_household is not None and args.get("household_id", ctx.active_household) != ctx.active_household:
        return {"ok": False, "error": "REFUSED: this run is restricted to the selected household."}
    if name in ACTION_TOOLS and ctx.awaiting_plan_id is not None:
        # belt and braces: even a valid id is refused while a decision is pending
        plan = db.get_plan(ctx.conn, ctx.awaiting_plan_id)
        if plan and plan["status"] == "proposed":
            return {"ok": False, "error": "REFUSED: the household has not decided yet."}
    try:
        result = handler(ctx, **args)
        if isinstance(result, dict) and result.get("ok", True):
            _numbers_in(result, ctx.figures)
        return result
    except db.ApprovalError as exc:
        return {"ok": False, "error": f"REFUSED by the approval gate: {exc}"}
    except TypeError as exc:
        return {"ok": False, "error": f"Bad arguments for {name}: {exc}"}
    except Exception as exc:  # never crash the loop (hard rule 6)
        return {"ok": False, "error": f"{name} failed: {type(exc).__name__}: {exc}"}


def to_text(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, default=str)
