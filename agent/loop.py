"""Tool-use loop: goal in, plan + actions out.

Owner: Ghazi. Scaffolded by Samira's Claude in build step 7 (please review).

A manual Messages-API loop (not the SDK tool runner) because it must stop at the human
approval point: when the model calls propose_plan, the loop returns
{"status": "awaiting_approval", "plan_id": ...}. The channel (terminal prompt in cli.py,
buttons in app.py) records the household's decision with core.db.decide_plan, then calls
Agent.resume(...) and the model carries on with the action tools.
"""
from __future__ import annotations

import datetime as dt
import os
from typing import Any

from agent.prompts import SYSTEM_PROMPT
from core import db
from tools.registry import TOOLS, ToolContext, dispatch, to_text

MODEL = os.environ.get("BRACKET_GUARD_MODEL", "claude-haiku-5-5")
MAX_STEPS = 20


class Agent:
    def __init__(self, conn, as_of: dt.date, client: Any = None, notifier=None,
                 weather_session=None, on_step=None, model: str = MODEL):
        self.ctx = ToolContext(conn=conn, as_of=as_of, weather_session=weather_session)
        if notifier is not None:
            self.ctx.notifier = notifier
        self.client = client
        self.model = model
        self.messages: list = []
        self.steps: list[dict] = []           # every tool call, for the UI and the video
        self.on_step = on_step or (lambda step: None)

    # ------------------------------------------------------------ public

    def run(self, household_id: str, reading_kwh: str | None = None, note: str | None = None,
            photo_path: str | None = None) -> dict:
        text = (f"Today is {self.ctx.as_of.isoformat()}. Household {household_id}. ")
        if photo_path:
            self.ctx.photos.add(str(photo_path))
            text += f"The household sent a meter photo: {photo_path}. "
        elif reading_kwh:
            text += f"New meter reading from the household: {reading_kwh}. "
        else:
            text += "No new reading; use the stored readings. "
        if note:
            text += f"Household note: {note}"
        self.messages.append({"role": "user", "content": text})
        return self._loop()

    def resume(self, plan_id: int, decision: str, note: str | None = None) -> dict:
        """Continue after the channel recorded the decision with core.db.decide_plan."""
        plan = db.get_plan(self.ctx.conn, plan_id)
        if plan is None or plan["status"] != decision:
            return {"status": "error", "error": "Record the decision with core.db.decide_plan first."}
        self.ctx.awaiting_plan_id = None
        if decision == "approved":
            msg = (f"The head of household APPROVED plan {plan_id}. approved_plan_id={plan_id}. "
                   "Carry out the plan now.")
        elif decision == "edited":
            msg = f"The head of household asked to EDIT plan {plan_id}: {note or '(no note)'}. Propose a new plan."
        else:
            msg = f"The head of household REJECTED plan {plan_id}. Do not send anything. Confirm briefly."
        self.messages.append({"role": "user", "content": msg})
        return self._loop()

    # ------------------------------------------------------------ loop

    def _client(self):
        if self.client is None:
            import anthropic
            if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
                raise RuntimeError("No ANTHROPIC_API_KEY. Put it in .env (see .env.example).")
            self.client = anthropic.Anthropic()
        return self.client

    def _loop(self) -> dict:
        try:
            client = self._client()
        except RuntimeError as exc:
            return {"status": "error", "error": str(exc), "steps": self.steps}
        for _ in range(MAX_STEPS):
            try:
                response = client.messages.create(
                    model=self.model, max_tokens=4000, system=SYSTEM_PROMPT,
                    tools=TOOLS, messages=self.messages)
            except Exception as exc:  # API down, bad key, rate limit: never crash (hard rule 6)
                return {"status": "error", "error": f"Language model unavailable: {type(exc).__name__}: {exc}",
                        "steps": self.steps}
            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                return {"status": "error", "error": "The model declined this request.", "steps": self.steps}
            if response.stop_reason == "pause_turn":
                continue
            calls = [b for b in response.content if b.type == "tool_use"]
            if not calls:
                return {"status": "done", "message": _text(response), "steps": self.steps}

            results = []
            for call in calls:
                out = dispatch(self.ctx, call.name, dict(call.input or {}))
                step = {"tool": call.name, "input": dict(call.input or {}), "output": out}
                self.steps.append(step)
                self.on_step(step)
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": to_text(out),
                                "is_error": not out.get("ok", True)})
            self.messages.append({"role": "user", "content": results})

            if self.ctx.awaiting_plan_id is not None:
                plan_id = self.ctx.awaiting_plan_id
                plan = db.get_plan(self.ctx.conn, plan_id)
                # let the model see the tool results next time; we stop here for the human
                return {"status": "awaiting_approval", "plan_id": plan_id, "plan": plan,
                        "message": plan["options"][0].get("message", ""), "steps": self.steps}
        return {"status": "error", "error": f"Stopped after {MAX_STEPS} steps.", "steps": self.steps}


def _text(response) -> str:
    return "\n".join(b.text for b in response.content if b.type == "text").strip()
