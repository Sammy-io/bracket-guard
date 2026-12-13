"""Tool-use loop: goal in, plan + actions out.

Owner: Ghazi. Scaffolded by Samira's Claude in build step 7, switched to Google Gemini
(google-genai SDK, free tier) on 2026-12-05. Please review.

A manual function-calling loop (automatic function calling OFF) because it must stop at the
human approval point: when the model calls propose_plan, the loop returns
{"status": "awaiting_approval", "plan_id": ...}. The channel (terminal prompt in cli.py,
buttons in app.py) records the household's decision with core.db.decide_plan, then calls
Agent.resume(...) and the model carries on with the action tools.
The model's turns are appended back unchanged so Gemini's thought signatures are kept.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from agent import llm
from agent.prompts import SYSTEM_PROMPT
from core import db
from tools.registry import ACTION_TOOLS, TOOLS, ToolContext, dispatch

MAX_STEPS = 20


REPLAN_TOOLS = ["find_plan_options", "forecast_end_of_cycle", "get_cycle_usage", "get_household", "get_ev_share",
                "get_weather", "price_kwh", "propose_plan"]


def _tool_config(force_actions: bool = False, force_replan: bool = False):
    """force_actions: after an approval the model MUST call action tools (mode ANY), so an
    approved plan can't end in text that only describes what it would do."""
    from google.genai import types
    decls = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                       parameters_json_schema=llm.clean_schema(t["input_schema"]))
             for t in TOOLS]
    return types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[types.Tool(function_declarations=decls)],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
            mode="ANY", allowed_function_names=sorted(ACTION_TOOLS))) if force_actions else
        types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
            mode="ANY", allowed_function_names=REPLAN_TOOLS)) if force_replan else None,
        temperature=0.2,
    )


class Agent:
    def __init__(self, conn, as_of: dt.date, client: Any = None, notifier=None,
                 weather_session=None, on_step=None, vision_client: Any = None):
        self.ctx = ToolContext(conn=conn, as_of=as_of, weather_session=weather_session)
        if notifier is not None:
            self.ctx.notifier = notifier
        self.client = client
        self.ctx.vision_client = vision_client or client
        self.model: str | None = None          # first model that worked, reused after
        self.contents: list = []
        self._pending_parts: list = []         # function responses waiting to be sent with the next user turn
        self.steps: list[dict] = []
        self._carry_out: int | None = None     # approved plan whose actions have not all run yet
        self._replan = False                   # after an Edit: a new plan must be proposed
        self._done_actions: set = set()
        self.fallback_reason: str | None = None   # set when Gemini is unreachable: deterministic mode
        self._request: tuple = ()
        self._decision: tuple | None = None
        self.on_step = on_step or (lambda step: None)

    # ------------------------------------------------------------ public

    def run(self, household_id: str, reading_kwh: str | None = None, note: str | None = None,
            photo_path: str | None = None, audio_path: str | None = None, lang: str = "en") -> dict:
        # Keep clients and transport settings but never carry a prior household's
        # conversation, uploaded files, plans or approval into a new request.
        old = self.ctx
        old.current_plan_id = old.awaiting_plan_id = None
        self.ctx = ToolContext(conn=old.conn, as_of=old.as_of, notifier=old.notifier,
                               weather_session=old.weather_session, vision_client=old.vision_client,
                               active_household=household_id)
        self.contents, self._pending_parts, self.steps = [], [], []
        self._carry_out, self._replan, self._done_actions = None, False, set()
        if reading_kwh or photo_path or audio_path:
            self.ctx.reading_error[household_id] = "process the household's new input first"
        text = f"Today is {self.ctx.as_of.isoformat()}. Household {household_id}. "
        if photo_path:
            self.ctx.photos.add(str(photo_path))
            text += f"The household sent a meter photo: {photo_path}. "
        elif reading_kwh:
            text += f"New meter reading from the household: {reading_kwh}. "
        else:
            text += "No new reading; use the stored readings. "
        if audio_path:
            self.ctx.voice_notes.add(str(audio_path))
            text += f"The household sent a voice note: {audio_path}. "
        if note:
            text += f"Household note: {note} "
        if lang == "ar":
            text += ("Write every message to the household, and every reminder text, in spoken Jordanian Arabic "
                     "(عامية أردنية, e.g. بدك، هلّق، منيح، شو), not formal MSA, "
                     "(Western digits 0-9 for all numbers; month and day names in Arabic, e.g. 28 تشرين الثاني).")
        self.lang = self.ctx.lang = lang
        self._request, self._decision = (household_id, reading_kwh, note, photo_path, audio_path, lang), None
        if self.fallback_reason:
            return self._fall_back(self.fallback_reason)
        self._user(text)
        return self._loop()

    def resume(self, plan_id: int, decision: str, note: str | None = None) -> dict:
        """Continue after the channel recorded the decision with core.db.decide_plan."""
        if (type(plan_id) is not int or plan_id != self.ctx.awaiting_plan_id
                or plan_id != self.ctx.current_plan_id or decision not in ("approved", "edited", "rejected")):
            return {"status": "error", "error": "Only the current pending plan can be resumed, once.",
                    "steps": self.steps}
        plan = db.get_plan(self.ctx.conn, plan_id)
        if plan is None or plan["status"] != decision or plan["household_id"] != self.ctx.active_household:
            return {"status": "error", "error": "Record the decision with core.db.decide_plan first.",
                    "steps": self.steps}
        self.ctx.awaiting_plan_id = None
        hid = plan["household_id"]
        if decision != "rejected" and self.ctx.usage.get(hid) != db.cycle_usage(self.ctx.conn, hid, self.ctx.as_of):
            self.ctx.current_plan_id = None
            return {"status": "error", "error": "Meter data changed. Run the forecast again.", "steps": self.steps}
        if decision == "edited":
            note = plan.get("decision_note") or note
        self._decision = (plan_id, decision, note)
        if decision == "approved":
            msg = (f"The head of household APPROVED plan {plan_id}. approved_plan_id={plan_id}. "
                   "Carry out the plan now: call log_plan, then send_reminder / schedule_device for each action.")
            self._carry_out, self._done_actions = plan_id, set()
        elif decision == "edited":
            from core.options import kinds_to_avoid
            avoid = kinds_to_avoid(note)
            hid = plan["household_id"]
            for kind in avoid:              # honoured in code even if the model forgets
                self.ctx.avoid.setdefault(hid, [])
                if kind not in self.ctx.avoid[hid]:
                    self.ctx.avoid[hid].append(kind)
            self.ctx.options.pop(hid, None)  # old options are stale: the model must call find_plan_options again
            self._replan = True
            msg = (f"The head of household asked to EDIT plan {plan_id}: {note or '(no note)'}. "
                   "Call find_plan_options again (pass anything they don't want touched as avoid), "
                   "then propose a new plan.")
        else:
            msg = f"The head of household REJECTED plan {plan_id}. Do not send anything. Confirm briefly."
        self.ctx.lang = getattr(self, "lang", "en")
        if self.ctx.lang == "ar":
            msg += " Reply to the household in spoken Jordanian Arabic (عامية أردنية), not formal MSA."
        else:
            msg += " Reply to the household in English."
        try:
            if self.fallback_reason:
                return self._fall_back(self.fallback_reason)
            self._user(msg)
            return self._loop()
        finally:
            # A subsequent edited proposal has its own pending id.
            if self.ctx.current_plan_id == plan_id:
                self.ctx.current_plan_id = None

    # ------------------------------------------------------------ internals

    def _record(self, name: str, args: dict) -> dict:
        out = dispatch(self.ctx, name, args)
        step = {"tool": name, "input": args, "output": out}
        self.steps.append(step)
        self.on_step(step)
        return out

    def _fall_back(self, reason: str) -> dict:
        """Gemini unreachable: finish this phase with the deterministic agent (same tools, same gate)."""
        from agent.fallback import Fallback
        if self.steps and self.fallback_reason is None:   # Gemini stopped mid-run: mark where the switch is
            step = {"tool": "switch_to_fallback", "input": {}, "output": {"ok": True, "reason": reason}}
            self.steps.append(step)
            self.on_step(step)
        self.fallback_reason = reason
        self._pending_parts = []
        fb = Fallback(self.ctx, self._record, getattr(self, "lang", "en"))
        if self._decision:
            plan_id, decision, note = self._decision
            out = fb.resume(db.get_plan(self.ctx.conn, plan_id), decision, note)
        else:
            if not self._request:
                return {"status": "error", "error": reason, "steps": self.steps, "fallback": reason}
            out = fb.run(*self._request)
        base = {"steps": self.steps, "model": "deterministic fallback", "fallback": reason}
        if self.ctx.awaiting_plan_id is not None:
            plan = db.get_plan(self.ctx.conn, self.ctx.awaiting_plan_id)
            return {**base, "status": "awaiting_approval", "plan_id": plan["id"], "plan": plan,
                    "message": plan["options"][0].get("message", "")}
        return {**base, "status": "done", "message": out.get("message", "Done.")}

    def _must_act(self) -> bool:
        """After approval: log_plan and at least one reminder/schedule must have run."""
        if self._carry_out is None:
            return False
        done = "log_plan" in self._done_actions and bool(self._done_actions & {"send_reminder", "schedule_device"})
        if done:
            self._carry_out = None
        return not done

    def _user(self, text: str) -> None:
        from google.genai import types
        parts = self._pending_parts + [types.Part.from_text(text=text)]
        self._pending_parts = []
        self.contents.append(types.Content(role="user", parts=parts))

    def _loop(self) -> dict:
        from google.genai import types
        try:
            client = self.client or llm.make_client()
            self.client = client
            if self.ctx.vision_client is None:
                self.ctx.vision_client = client
            config, forced = _tool_config(), _tool_config(force_actions=True)
            replan = _tool_config(force_replan=True)
        except llm.LLMUnavailable as exc:
            return self._fall_back(str(exc))

        nudges = 0
        for _ in range(MAX_STEPS):
            try:
                cfg = forced if self._must_act() else (replan if self._replan else config)
                response, self.model = llm.generate(client, self.contents, cfg, self.model)
            except llm.LLMUnavailable as exc:   # never crash (hard rule 6): finish without the model
                return self._fall_back(str(exc))
            cand = (response.candidates or [None])[0]
            if cand is None or cand.content is None:
                return {"status": "error", "error": "The model returned no answer (it may have been blocked).",
                        "steps": self.steps}
            self.contents.append(cand.content)

            calls = response.function_calls or []
            if not calls and self._replan and nudges < 2:
                nudges += 1
                self._user("You have not proposed a new plan yet. Call find_plan_options, then propose_plan.")
                continue
            if not calls and self._must_act() and nudges < 2:
                nudges += 1      # the model only described the actions: make it run them
                self._user(f"You have not carried out approved plan {self._carry_out} yet. Call log_plan and "
                           f"send_reminder now with approved_plan_id={self._carry_out}.")
                continue
            if not calls:
                return {"status": "done", "message": (response.text or "").strip(), "steps": self.steps,
                        "model": self.model}

            parts = []
            for call in calls:
                args = dict(call.args or {})
                out = dispatch(self.ctx, call.name, args)
                if call.name == "find_plan_options" and isinstance(out, dict) and out.get("ok") and not out.get("plans"):
                    self._replan = False     # nothing left to propose (e.g. everything is protected)
                if call.name in ACTION_TOOLS and isinstance(out, dict) and out.get("ok", True):
                    self._done_actions.add(call.name)
                step = {"tool": call.name, "input": args, "output": out}
                self.steps.append(step)
                self.on_step(step)
                part = types.Part.from_function_response(name=call.name, response=out)
                if getattr(call, "id", None):
                    part.function_response.id = call.id
                parts.append(part)

            if self.ctx.awaiting_plan_id is not None:
                self._replan = False
                # stop for the human; the function responses go out with the decision message
                self._pending_parts = parts
                plan_id = self.ctx.awaiting_plan_id
                plan = db.get_plan(self.ctx.conn, plan_id)
                return {"status": "awaiting_approval", "plan_id": plan_id, "plan": plan,
                        "message": plan["options"][0].get("message", ""), "steps": self.steps,
                        "model": self.model}
            self.contents.append(types.Content(role="user", parts=parts))
        return {"status": "error", "error": f"Stopped after {MAX_STEPS} steps.", "steps": self.steps}
