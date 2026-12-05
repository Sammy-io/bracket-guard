"""Google Gemini client shared by the agent loop and the meter reader.

Owner: Ghazi. Written by Samira's Claude when the team switched from Claude Haiku to the
free Gemini API (decision 2026-12-05, so any judge can run it at no cost).

- Key: GEMINI_API_KEY (in .env locally, in Streamlit secrets when deployed).
- Model: GEMINI_MODEL if set, else the first of MODELS that this key can use. Free-tier
  access differs by account (e.g. gemini-2.5-flash is only offered to keys that used 2.5
  before), so on "model not found / not allowed" we move to the next one.
"""
from __future__ import annotations

import os

DEFAULT_MODELS = ["gemini-2.5-flash", "gemini-3.1-flash-lite", "gemini-3-flash-preview"]
MODEL_UNAVAILABLE_CODES = {400, 403, 404}


class LLMUnavailable(RuntimeError):
    """No key, no usable model, quota exhausted or network down. The message is user-facing."""


def models() -> list[str]:
    preferred = os.environ.get("GEMINI_MODEL", "").strip()
    return ([preferred] if preferred else []) + [m for m in DEFAULT_MODELS if m != preferred]


def make_client():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise LLMUnavailable("No GEMINI_API_KEY. Put it in .env (see .env.example) or in Streamlit secrets.")
    from google import genai
    return genai.Client(api_key=key)


def clean_schema(schema):
    """Gemini's function schemas don't need additionalProperties; drop it everywhere."""
    if isinstance(schema, dict):
        return {k: clean_schema(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [clean_schema(v) for v in schema]
    return schema


def generate(client, contents, config, model_hint: str | None = None):
    """Call generate_content, falling back across models. Returns (response, model_used)."""
    from google.genai import errors
    candidates = ([model_hint] if model_hint else []) + [m for m in models() if m != model_hint]
    last = None
    quota_hit = False
    for model in candidates:
        try:
            return client.models.generate_content(model=model, contents=contents, config=config), model
        except errors.APIError as exc:
            last = exc
            if exc.code == 429:          # free tier: each model has its own per-minute quota
                quota_hit = True
                continue
            if exc.code in (401,) or (exc.code == 400 and "API key" in str(exc.message)):
                raise LLMUnavailable("The Gemini API key was refused. Check GEMINI_API_KEY.") from exc
            if exc.code in MODEL_UNAVAILABLE_CODES:
                continue
            raise LLMUnavailable(f"Gemini error {exc.code}: {exc.message}") from exc
        except Exception as exc:
            raise LLMUnavailable(f"Gemini unreachable ({type(exc).__name__}).") from exc
    if quota_hit:
        raise LLMUnavailable("The free Gemini quota is used up for now. Wait a minute and try again.") from last
    raise LLMUnavailable(f"No Gemini model available for this key (tried {', '.join(candidates)}): {last}")
