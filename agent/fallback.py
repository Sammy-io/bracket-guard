"""Deterministic fallback agent: used only when Gemini can't be reached (no key, quota, network).

Owner: Ghazi. Written by Samira's Claude in build step 10 (please review).

It runs the same tools in a fixed order through the same `dispatch` (so the approval gate and
the numbers rule still apply) and writes plain template messages from the tools' own figures.
The demo never dies just because the language model is down; the UI says it's in this mode.
"""
from __future__ import annotations

import re

from core.i18n import action_title, ar_error, t
from core.options import kinds_to_avoid
from core import db

EV_WORDS = re.compile(r"\b(car|ev|charg\w*|tesla|byd)\b|سيار|شحن|نشحن|بشحن", re.I)
KWH = re.compile(r"(\d+(?:\.\d+)?)\s*(?:kwh|كيلو\s*واط|كيلو)", re.I)
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def planned_ev_from_note(note: str | None) -> float:
    """'We plan to charge the car on 28 Nov, about 20 kWh' -> 20.0 (0 if not about the car)."""
    if not note or not EV_WORDS.search(note):
        return 0.0
    note = note.translate(ARABIC_DIGITS)
    m = KWH.search(note)
    return float(m.group(1)) if m else 0.0


class Fallback:
    def __init__(self, ctx, record_step, lang="en"):
        self.ctx = ctx
        self.step = record_step          # callable(name, args) -> output, records the step
        self.lang = lang

    def _err(self, msg: str) -> str:
        """Tool errors are written in English; in Arabic mode say so in Arabic first."""
        if self.lang != "ar":
            return msg
        return ar_error(msg) or f"{t('fb_problem', 'ar')} {msg}"

    def _call(self, name, **args):
        return self.step(name, args)

    def run(self, household_id, reading_kwh=None, note=None, photo_path=None,
            audio_path=None, lang=None) -> dict:
        L = self.lang = lang or self.lang
        h = self._call("get_household", household_id=household_id)
        if not h.get("ok"):
            return {"status": "done", "message": self._err(h["error"])}
        if audio_path and not reading_kwh:
            v = self._call("read_voice_note", household_id=household_id, audio_path=audio_path)
            if not v.get("ok"):
                return {"status": "done", "message": self._err(v.get("error") or t("voice_failed", L))
                        + t("fb_type_reading", L)}
            reading_kwh = v.get("reading_kwh")
            note = " ".join(x for x in (note, v.get("note")) if x) or None
        if photo_path and not reading_kwh:
            r = self._call("read_meter_photo", household_id=household_id, photo_path=photo_path)
            if not r.get("ok") or r.get("reading_kwh") is None:
                return {"status": "done", "message": self._err(r.get("error") or "I couldn't read the photo.")
                        + t("fb_type_reading", L)}
            reading_kwh = r["reading_kwh"]
        if reading_kwh not in (None, ""):
            r = self._call("record_reading", household_id=household_id, reading_kwh=str(reading_kwh))
            if not r.get("ok"):
                return {"status": "done", "message": self._err(r["error"]) + t("fb_old_data", L)}
        u = self._call("get_cycle_usage", household_id=household_id)
        if not u.get("ok"):
            return {"status": "done", "message": self._err(u["error"])}
        w = self._call("get_weather", household_id=household_id)
        f = self._call("forecast_end_of_cycle", household_id=household_id,
                       planned_ev_kwh=planned_ev_from_note(note))
        if not f.get("ok"):
            return {"status": "done", "message": self._err(f["error"])}
        if h.get("has_ev"):
            self._call("get_ev_share", household_id=household_id)
        weather_note = "" if w.get("ok") else t("fb_no_weather", L)
        if not f["crosses_600"] and not f["range_crosses_600"]:
            return {"status": "done", "message": t("fb_on_track", L, forecast=f["forecast_kwh"],
                                                   end=f["cycle_end"], weather=weather_note)}
        return self._propose(household_id, f, weather_note)

    def _propose(self, household_id, f, weather_note="", avoid=None):
        L = self.lang
        o = self._call("find_plan_options", household_id=household_id, **({"avoid": avoid} if avoid else {}))
        if not o.get("ok"):
            return {"status": "done", "message": self._err(o["error"])}
        if not o["plans"]:
            if L == "ar":
                msg = t("fb_under", L) if o["under_limit"] else t("fb_no_change", L)
            else:
                msg = o.get("note") or (t("fb_under", L) if o["under_limit"] else t("fb_no_change", L))
            return {"status": "done", "message": msg}
        p = o["plans"][0]
        steps = ("؛ " if L == "ar" else "; ").join(action_title(a, L) for a in p["actions"])
        reach = t("fb_reach_ok" if p["reaches_limit"] else
                  "fb_reach_over" if f.get("already_over_600") else "fb_reach_close", L)
        msg = t("fb_plan", L, forecast=f["forecast_kwh"], weather=weather_note, bill=f"{f['bill_jd']:.2f}",
                steps=steps, after=p["kwh_after"], reach=reach, saved=f"{p['saved_jd']:.2f}",
                co2=p["co2_kg_saved"])
        r = self._call("propose_plan", household_id=household_id, plan_rank=p["rank"], message=msg)
        if not r.get("ok"):
            return {"status": "done", "message": self._err(r["error"])}
        return {"status": "proposed"}

    def resume(self, plan: dict, decision: str, note: str | None = None) -> dict:
        L = self.lang
        pid, hid = plan["id"], plan["household_id"]
        if decision == "rejected":
            return {"status": "done", "message": t("fb_rejected", L)}
        if decision == "edited":
            f = self.ctx.forecast.get(hid)
            if f is None:
                return {"status": "done", "message": t("fb_rerun", L)}
            return self._propose(hid, f, avoid=kinds_to_avoid(note) or None)
        # If the model stopped after initiating a push, its free-form message
        # cannot reliably be matched to individual plan items. Never replay it.
        existing = db.get_actions(self.ctx.conn, pid)
        if (any(key[0] == pid for key in self.ctx.push_attempts)
                or any(a["kind"] in ("send_reminder", "schedule_device") for a in existing)):
            msg = ("تمت محاولة إرسال إشعار. راجع سجل الإجراءات للتأكد من التوصيل. لم نكرر الإرسال."
                   if L == "ar" else
                   "A notification was already attempted. Check the action log for delivery and remaining steps. "
                   "No notifications were repeated.")
            return {"status": "done", "message": msg}
        logged = self._call("log_plan", approved_plan_id=pid)
        if not logged.get("ok"):
            return {"status": "done", "message": self._err(logged["error"])}
        sent = 0
        for a in plan["options"][0]["actions"]:
            title = action_title(a, L)
            text = title + (f" ({a['how']})" if a.get("how") and L != "ar" else "")
            if a["kind"] == "water_heater":
                r = self._call("schedule_device", approved_plan_id=pid, device="water heater", schedule=title)
            else:
                when = None if a["kind"] == "ev_public" else t("when_daily", L)
                r = self._call("send_reminder", approved_plan_id=pid, text=text, when=when)
            sent += 1 if r.get("ok") and r.get("notified", True) else 0
        return {"status": "done", "message": t("fb_done", L, pid=pid, sent=sent)}
