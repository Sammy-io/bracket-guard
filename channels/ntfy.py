"""Real push notifications through ntfy.sh (free, no account, no recipient limit).

Owner: Momen. Scaffolded by Samira's Claude to unblock build step 7 (please review).

Why: the WhatsApp Cloud API test number can only message 5 verified phones, so judges
can't receive anything on it, and Telegram needs a VPN in Jordan. With ntfy, anyone who
opens https://ntfy.sh/<topic> (browser or the ntfy app) sees the reminders arrive live,
so the action is visible and verifiable outside the chat.

Topic: NTFY_TOPIC from .env, otherwise one random topic per household, kept in the DB
profile so the same link keeps working. Never raises: returns {"ok": False, "error": ...}.
"""
from __future__ import annotations

import os
import secrets

import requests

NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh")


def new_topic(household_id: str) -> str:
    safe = "".join(c for c in household_id.lower() if c.isalnum())[:12] or "home"
    return f"bracket-guard-{safe}-{secrets.token_hex(4)}"


def topic_url(topic: str) -> str:
    return f"{NTFY_SERVER}/{topic}"


def send(topic: str, text: str, title: str = "Bracket Guard", tags: str = "zap",
         timeout: float = 10.0, session=None) -> dict:
    if not topic or not text:
        return {"ok": False, "error": "A reminder needs a topic and some text."}
    http = session or requests
    try:
        resp = http.post(topic_url(topic), data=text.encode("utf-8"),
                         headers={"Title": title.encode("utf-8"), "Tags": tags}, timeout=timeout)
    except requests.RequestException as exc:
        return {"ok": False, "error": f"Notification service unreachable ({type(exc).__name__})."}
    if resp.status_code >= 300:
        return {"ok": False, "error": f"Notification service error (HTTP {resp.status_code})."}
    try:
        msg_id = resp.json().get("id")
    except ValueError:
        msg_id = None
    return {"ok": True, "channel": "ntfy", "topic": topic, "url": topic_url(topic), "message_id": msg_id}
