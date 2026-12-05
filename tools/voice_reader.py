"""Voice note -> meter reading and/or household note (Gemini audio understanding).

Owner: Samira. Written by Samira's Claude for the Arabic accessibility nice-to-have.

A household can speak instead of typing, in Jordanian Arabic or English, e.g.
"العداد بيقرا ثمانطعش ألف وتسعمية وستة وتلاتين" or "we'll charge the car tomorrow, about 20 kilo".
Gemini returns a JSON answer that is checked in code here; the reading then goes through the
same `record_reading` validation as a typed one (hard rules 5 and 6). The audio file is deleted
right after it is read (privacy).
"""
from __future__ import annotations

import json
from pathlib import Path

MEDIA_TYPES = {".wav": "audio/wav", ".mp3": "audio/mp3", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
               ".webm": "audio/webm", ".aac": "audio/aac", ".flac": "audio/flac"}
MAX_BYTES = 8 * 1024 * 1024        # about 4 minutes of WAV; a voice note is a few seconds
MIN_CONFIDENCE = 0.6

PROMPT = """This is a short voice note from a household in Jordan about their electricity, usually in Jordanian
Arabic, sometimes English or mixed. Do two things:
1. If they say their electricity meter reading (the kWh number on the meter), write it as digits only in
   reading_digits (e.g. "سبع آلاف وميتين وخمسة" -> "7205"). If they say no meter reading, leave it empty.
   Never put other numbers there (phone numbers, money, dates, a planned car charge).
2. Put everything else they say that matters for their electricity use (plans, car charging, guests, travel,
   things not to touch) in note_en as one short plain-English sentence, keeping any kWh amounts as digits
   (e.g. "Guests are staying for a week."). Empty if nothing else.
Also give transcript (what they said, in the original language), language ("ar", "en" or "mixed"),
and confidence (0 to 1) that the reading digits are exactly what they said.
The examples above only show the format: never copy them. Use only what is actually said in the audio.
If the audio is silent, noise, or not understandable, set understood to false, leave reading_digits and
note_en empty, and say why in transcript."""

MIN_SECONDS = 0.5
MIN_PEAK = 300                     # 16-bit peak amplitude; below this a WAV is silence (normal speech: thousands)
PROMPT_ECHOES = ("سبع آلاف وميتين وخمسة", "7205", "Guests are staying for a week")


def wav_silence_error(data: bytes) -> str | None:
    """Code-side check before calling Gemini: a WAV that is too short or silent is refused.
    Returns an error message, or None if it has sound (or isn't a WAV we can inspect)."""
    import array
    import io
    import wave
    try:
        with wave.open(io.BytesIO(data)) as w:
            width, rate, frames = w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(frames)
    except (wave.Error, EOFError, ValueError):
        return None                                  # not a plain PCM WAV: let the model judge
    if rate <= 0 or frames / rate < MIN_SECONDS:
        return "The voice note is too short. Please record it again and say the meter reading."
    if width == 2:
        samples = array.array("h", raw[: len(raw) // 2 * 2])
        peak = max((abs(x) for x in samples), default=0)
    elif width == 1:
        peak = max((abs(b - 128) for b in raw), default=0) * 256
    else:
        return None
    if peak < MIN_PEAK:
        return "I couldn't hear anything in the voice note. Please record it again closer to the microphone, or type the reading."
    return None

SCHEMA = {
    "type": "object",
    "properties": {
        "understood": {"type": "boolean"},
        "transcript": {"type": "string"},
        "language": {"type": "string", "enum": ["ar", "en", "mixed"]},
        "reading_digits": {"type": "string"},
        "note_en": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["understood", "transcript", "language", "reading_digits", "note_en", "confidence"],
    "additionalProperties": False,
}


def _fail(msg: str) -> dict:
    return {"ok": False, "error": msg}


def parse_answer(answer: dict) -> dict:
    """Check Gemini's structured answer in code. Pure function (tested offline)."""
    if not isinstance(answer, dict):
        return _fail("The voice note gave no usable answer. Please type the reading instead.")
    transcript = str(answer.get("transcript", ""))[:500]
    echoed = " ".join(str(answer.get(k, "")) for k in ("transcript", "note_en"))
    if any(e in echoed for e in PROMPT_ECHOES) or str(answer.get("reading_digits", "")).strip() == "7205":
        return _fail("I couldn't hear a clear reading in the voice note (the reader only repeated its example). "
                     "Please record it again or type the reading.")
    if not answer.get("understood"):
        return _fail("I couldn't understand the voice note. Please record it again closer to the "
                     "microphone, or type the reading.")
    digits = str(answer.get("reading_digits", "") or "").strip()
    digits = digits.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).replace(",", "").replace(" ", "")
    if "." in digits:
        digits = digits.split(".")[0]
    note = str(answer.get("note_en", "") or "").strip()[:300]
    out = {"ok": True, "transcript": transcript, "language": answer.get("language", "ar"),
           "reading_kwh": None, "note": note or None}
    if digits:
        if not digits.isdigit() or len(digits) > 7:
            return _fail("I heard a reading but it wasn't a clean number. Please type it instead.")
        try:
            confidence = max(0.0, min(1.0, float(answer.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence < MIN_CONFIDENCE:
            return {"ok": False, "needs_confirmation": True, "reading_kwh": int(digits), "transcript": transcript,
                    "error": f"I think you said {int(digits):,} kWh but I'm not sure. Please type the number to confirm."}
        out["reading_kwh"] = int(digits)
    if out["reading_kwh"] is None and not out["note"]:
        return _fail("The voice note had no meter reading or household note in it. Please try again or type it.")
    return out


def read_voice(audio_path: str | Path, client=None, keep_audio: bool = False) -> dict:
    """Never raises. Deletes the audio afterwards unless keep_audio."""
    path = Path(audio_path)
    try:
        if not path.is_file():
            return _fail("Voice note not found. Please record it again.")
        media_type = MEDIA_TYPES.get(path.suffix.lower())
        if media_type is None:
            return _fail("Please send the voice note as WAV, MP3, M4A, OGG or WEBM.")
        data = path.read_bytes()
        if len(data) < 1000:
            return _fail("The voice note is empty. Please record it again.")
        if len(data) > MAX_BYTES:
            return _fail("The voice note is too long. Please keep it under a minute.")
        if media_type == "audio/wav" and (silent := wav_silence_error(data)):
            return _fail(silent)
        from agent import llm
        try:
            if client is None:
                client = llm.make_client()
            from google.genai import types
            config = types.GenerateContentConfig(response_mime_type="application/json",
                                                 response_json_schema=llm.clean_schema(SCHEMA), temperature=0)
            response, model = llm.generate(client, [types.Part.from_bytes(data=data, mime_type=media_type), PROMPT],
                                           config)
        except llm.LLMUnavailable as exc:
            return _fail(f"Voice notes are unavailable right now ({exc}). Please type the reading instead.")
        try:
            answer = json.loads(response.text or "")
        except (ValueError, TypeError):
            return _fail("The voice reader gave an unclear answer. Please type the reading instead.")
        result = parse_answer(answer)
        result["model"] = model
        return result
    finally:
        if not keep_audio:
            try:
                path.unlink(missing_ok=True)       # privacy: recordings are not kept
            except OSError:
                pass
