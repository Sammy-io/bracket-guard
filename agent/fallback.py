"""Deterministic fallback agent: used only when Gemini can't be reached (no key, quota, network).

Owner: Ghazi. Written by Samira's Claude in build step 10 (please review).

It runs the same tools in a fixed order through the same `dispatch` (so the approval gate and
the numbers rule still apply) and writes plain template messages from the tools' own figures.
The demo never dies just because the language model is down; the UI says it's in this mode.
"""
from __future__ import annotations

import re

from core.options import kinds_to_avoid
from tools.registry import dispatch

EV_WORDS = re.compile(r"\b(car|ev|charg\w*|tesla|byd)\b", re.I)
KWH = re.compile(r"(\d+(?:\.\d+)?)\s*kwh", re.I)


def planned_ev_from_note(note: str | None) -> float:
    """'We plan to charge the car on 28 Nov, about 20 kWh' -> 20.0 (0 if not about the car)."""
    if not note or not EV_WORDS.search(note):
        return 0.0
    m = KWH.search(note)
    return float(m.group(1)) if m else 0.0


class Fallback:
    def __init__(self, ctx, record_step):
        self.ctx = ctx
        self.step = record_step          # callable(name, args) -> output, records the step

    def _call(self, name, **args):
        return self.step(name, args)

    def run(self, household_id, reading_kwh=None, note=None, photo_path=None) -> dict:
        h = self._call("get_household", household_id=household_id)
        if not h.get("ok"):
            return {"status": "done", "message": h["error"]}
        if photo_path and not reading_kwh:
            r = self._call("read_meter_photo", household_id=household_id, photo_path=photo_path)
            if not r.get("ok") or r.get("reading_kwh") is None:
                return {"status": "done", "message": (r.get("error") or "I couldn't read the photo.")
                        + " Please type the number on the meter instead."}
            reading_kwh = r["reading_kwh"]
        if reading_kwh not in (None, ""):
            r = self._call("record_reading", household_id=household_id, reading_kwh=str(reading_kwh))
            if not r.get("ok"):
                return {"status": "done", "message": f"{r['error']} Nothing was planned with the old data."}
        u = self._call("get_cycle_usage", household_id=household_id)
        if not u.get("ok"):
            return {"status": "done", "message": u["error"]}
        w = self._call("get_weather", household_id=household_id)
        f = self._call("forecast_end_of_cycle", household_id=household_id,
                       planned_ev_kwh=planned_ev_from_note(note))
        if not f.get("ok"):
            return {"status": "done", "message": f["error"]}
        if h.get("has_ev"):
            self._call("get_ev_share", household_id=household_id)
        weather_note = "" if w.get("ok") else " (live weather unavailable, so no weather adjustment)"
        if not f["crosses_600"] and not f["range_crosses_600"]:
            return {"status": "done", "message":
                    f"You're on track: about {f['forecast_kwh']} kWh by {f['cycle_end']}, under 600 kWh"
                    f"{weather_note}. No changes needed."}
        return self._propose(household_id, f, weather_note)

    def _propose(self, household_id, f, weather_note="", avoid=None):
        o = self._call("find_plan_options", household_id=household_id, **({"avoid": avoid} if avoid else {}))
        if not o.get("ok"):
            return {"status": "done", "message": o["error"]}
        if not o["plans"]:
            msg = o.get("note") or ("You're on track to stay under 600 kWh." if o["under_limit"]
                                    else "I found no change that helps without touching what you protect.")
            return {"status": "done", "message": msg}
        p = o["plans"][0]
        steps = "; ".join(a["title"] for a in p["actions"])
        reach = ("That keeps you under 600 kWh." if p["reaches_limit"]
                 else "You are already past 600 kWh this cycle, so the support is lost, but every kWh saved "
                      "still cuts the bill." if f.get("already_over_600")
                 else "That gets close to 600 kWh but not under it.")
        msg = (f"Forecast: {f['forecast_kwh']} kWh this cycle{weather_note}, JD {f['bill_jd']:.2f}. "
               f"Plan: {steps}. After the plan: {p['kwh_after']} kWh. {reach} "
               f"Saves JD {p['saved_jd']:.2f} and {p['co2_kg_saved']} kg CO2. Approve, edit or reject?")
        r = self._call("propose_plan", household_id=household_id, plan_rank=p["rank"], message=msg)
        if not r.get("ok"):
            return {"status": "done", "message": r["error"]}
        return {"status": "proposed"}

    def resume(self, plan: dict, decision: str, note: str | None = None) -> dict:
        pid, hid = plan["id"], plan["household_id"]
        if decision == "rejected":
            return {"status": "done", "message": "Understood. Nothing will be sent."}
        if decision == "edited":
            f = self.ctx.forecast.get(hid)
            if f is None:
                return {"status": "done", "message": "Please run the agent again to make a new plan."}
            return self._propose(hid, f, avoid=kinds_to_avoid(note) or None)
        self._call("log_plan", approved_plan_id=pid)
        sent = 0
        for a in plan["options"][0]["actions"]:
            text = a["title"] + (f" ({a['how']})" if a.get("how") else "")
            if a["kind"] == "water_heater":
                r = self._call("schedule_device", approved_plan_id=pid, device="water heater", schedule=a["title"])
            else:
                when = "before 2 pm" if a["kind"] == "ev_public" else "daily at 19:00"
                r = self._call("send_reminder", approved_plan_id=pid, text=text, when=when)
            sent += 1 if r.get("ok") else 0
        return {"status": "done", "message": f"Plan {pid} logged and {sent} reminder(s) sent."}
