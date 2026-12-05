"""Claude vision on a meter photo -> {reading_kwh, confidence, notes}.

Owner: Samira. Implemented in build step 6.

A real tool (CLAUDE.md hard rule 1): it sends the photo to Claude Haiku 5.5 and asks for a
structured answer (JSON schema), then checks that answer in code. The model only reads
digits; it never decides anything about the bill.

Privacy (hard rule 3): the photo is deleted after the reading is extracted unless
keep_photo=True (used only for the labelled test photos in data/meter_photos/). We ask the
model to ignore serial/account numbers and never return them.
Never raises (hard rule 6): problems come back as {"ok": False, "error": ...}.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

MODEL = os.environ.get("BRACKET_GUARD_MODEL", "claude-haiku-5-5")
MAX_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MIN_CONFIDENCE = 0.6

PROMPT = """This is a photo of an electricity meter display, or a screenshot of the JEPCO app, from a home in Jordan.
Read the cumulative energy reading in kWh (the main register, usually labelled kWh or code 1.8.0).
Ignore serial numbers, account numbers, dates, voltage, power (kW) and tariff register numbers; never repeat them.
Digits may be Arabic-Indic (٠١٢٣٤٥٦٧٨٩): convert them to 0-9. Drop decimals after the kWh register's decimal point.
If you cannot read the kWh register with confidence, set readable to false and explain in notes what the household
should do (for example: closer photo, less glare)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "readable": {"type": "boolean"},
        "reading_digits": {"type": "string", "description": "kWh register digits only, e.g. 18936; empty if unreadable"},
        "confidence": {"type": "number", "description": "0 to 1"},
        "source_kind": {"type": "string", "enum": ["meter_display", "jepco_app", "other"]},
        "notes": {"type": "string"},
    },
    "required": ["readable", "reading_digits", "confidence", "source_kind", "notes"],
    "additionalProperties": False,
}


def _fail(msg: str) -> dict:
    return {"ok": False, "error": msg}


def parse_answer(answer: dict) -> dict:
    """Check the model's structured answer in code. Pure function (tested offline)."""
    if not isinstance(answer, dict):
        return _fail("The meter reader returned nothing usable. Please type the number instead.")
    notes = str(answer.get("notes", ""))[:300]
    if not answer.get("readable"):
        return _fail(f"I couldn't read the meter: {notes or 'unclear photo'}. "
                     "Please send a closer photo without glare, or type the number.")
    digits = str(answer.get("reading_digits", "")).strip()
    digits = digits.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).replace(",", "").replace(" ", "")
    if "." in digits:
        digits = digits.split(".")[0]
    if not digits.isdigit() or len(digits) > 7:
        return _fail("The photo didn't give a clean kWh number. Please type the number on the meter.")
    try:
        confidence = max(0.0, min(1.0, float(answer.get("confidence", 0))))
    except (TypeError, ValueError):
        confidence = 0.0
    if confidence < MIN_CONFIDENCE:
        return {"ok": False, "error": f"I read {int(digits):,} kWh but I'm not sure (confidence {confidence:.0%}). "
                                      "Please confirm the number or send a clearer photo.",
                "reading_kwh": int(digits), "confidence": confidence, "needs_confirmation": True}
    return {"ok": True, "reading_kwh": int(digits), "confidence": round(confidence, 2),
            "source_kind": answer.get("source_kind", "other"), "notes": notes}


def read_meter(image_path: str | Path, client=None, keep_photo: bool = False) -> dict:
    path = Path(image_path)
    try:
        if not path.is_file():
            return _fail("Photo not found. Please send it again.")
        media_type = MEDIA_TYPES.get(path.suffix.lower())
        if media_type is None:
            return _fail("Please send the photo as JPG, PNG or WEBP.")
        data = path.read_bytes()
        if not data:
            return _fail("The photo is empty. Please send it again.")
        if len(data) > MAX_BYTES:
            return _fail("The photo is too large (over 5 MB). Please send a smaller one.")
        if client is None:
            if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
                return _fail("The photo reader is not configured (no API key). Please type the number instead.")
            import anthropic
            client = anthropic.Anthropic()
        try:
            response = client.messages.create(
                model=MODEL, max_tokens=1000,
                output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                                 "data": base64.standard_b64encode(data).decode()}},
                    {"type": "text", "text": PROMPT}]}])
        except Exception as exc:
            return _fail(f"The photo reader is unavailable right now ({type(exc).__name__}). "
                         "Please type the number instead.")
        if getattr(response, "stop_reason", None) == "refusal":
            return _fail("The photo reader declined this image. Please type the number instead.")
        text = next((b.text for b in response.content if getattr(b, "type", "") == "text"), "")
        try:
            answer = json.loads(text)
        except ValueError:
            return _fail("The photo reader gave an unclear answer. Please type the number instead.")
        result = parse_answer(answer)
        result["model"] = MODEL
        return result
    finally:
        if not keep_photo:
            try:
                path.unlink(missing_ok=True)       # privacy: photos are not kept
            except OSError:
                pass


if __name__ == "__main__":  # python -m tools.meter_reader photo.jpg
    import sys
    print(json.dumps(read_meter(sys.argv[1], keep_photo=True), indent=2))
