"""Arabic interface + voice notes: the numbers still come from code, the gate still holds.

Offline: the voice "model" is a fake that returns the structured answer Gemini would give."""
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from core import db
from core.i18n import action_title, t
from agent.loop import Agent
from tests.test_agent import AS_OF, FakeWeather, Outbox  # noqa: F401
from tests.test_stress import NoGemini, agent, conn, judge_household, seeded_path, tools  # noqa: F401, F811
from tools import voice_reader
from tools.registry import unsupported_numbers

ROOT = Path(__file__).resolve().parents[1]


def answer(**kw):
    base = {"understood": True, "transcript": "العداد ثمنتعشر ألف تسعمية ستة وتلاتين", "language": "ar",
            "reading_digits": "18936", "note_en": "", "confidence": 0.9}
    return {**base, **kw}


class Ears:
    """Fake Gemini for audio: returns one JSON answer and remembers what it was sent."""
    def __init__(self, ans):
        self.ans, self.models, self.sent = ans, self, None

    def generate_content(self, model, contents, config):
        self.sent = contents
        return NS(text=json.dumps(self.ans))


def wav(tmp_path, name="note.wav"):
    p = tmp_path / name
    p.write_bytes(b"RIFF" + b"\0" * 4000)
    return p


# ------------------------------------------------------------------ parse_answer (pure)

def test_reading_and_note_are_parsed():
    r = voice_reader.parse_answer(answer(note_en="We will charge the car, about 20 kWh"))
    assert r["ok"] and r["reading_kwh"] == 18936 and "20 kWh" in r["note"]


def test_arabic_indic_digits_are_converted():
    assert voice_reader.parse_answer(answer(reading_digits="١٨٩٣٦"))["reading_kwh"] == 18936


@pytest.mark.parametrize("bad,expect", [
    (answer(understood=False), "couldn't understand"),
    (answer(reading_digits="18 tausend"), "clean number"),
    (answer(reading_digits="123456789"), "clean number"),
    (answer(reading_digits="", note_en=""), "no meter reading"),
    ("not a dict", "no usable answer"),
])
def test_bad_answers_fail_politely(bad, expect):
    r = voice_reader.parse_answer(bad)
    assert r["ok"] is False and expect in r["error"]


def test_low_confidence_asks_to_confirm():
    r = voice_reader.parse_answer(answer(confidence=0.3))
    assert r["ok"] is False and r["needs_confirmation"] and "type the number" in r["error"]


def test_note_only_is_fine():
    r = voice_reader.parse_answer(answer(reading_digits="", note_en="Guests are coming next week"))
    assert r["ok"] and r["reading_kwh"] is None and r["note"]


# ------------------------------------------------------------------ read_voice (file handling)

def test_read_voice_sends_audio_and_deletes_it(tmp_path):
    p = wav(tmp_path)
    ears = Ears(answer())
    r = voice_reader.read_voice(p, client=ears)
    assert r["ok"] and r["reading_kwh"] == 18936
    assert not p.exists()                                     # privacy: recording deleted
    assert any(getattr(getattr(x, "inline_data", None), "mime_type", "") == "audio/wav" for x in ears.sent)


@pytest.mark.parametrize("name,data,expect", [
    ("note.txt", b"x" * 5000, "WAV"), ("note.wav", b"x", "empty"),
])
def test_read_voice_rejects_bad_files(tmp_path, name, data, expect):
    p = tmp_path / name
    p.write_bytes(data)
    r = voice_reader.read_voice(p, client=Ears(answer()))
    assert r["ok"] is False and expect in r["error"]


def test_read_voice_missing_file(tmp_path):
    assert voice_reader.read_voice(tmp_path / "gone.wav", client=Ears(answer()))["ok"] is False


# ------------------------------------------------------------------ same pipeline as a typed reading

def test_voice_reading_goes_through_the_same_checks(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    hid = judge_household(conn, start_kwh=12000)
    r = agent(conn, vision=Ears(answer(reading_digits="11000"))).run(hid, audio_path=str(wav(tmp_path)))
    assert "read_voice_note" in tools(r) and "record_reading" in tools(r)
    assert r["status"] == "done" and "propose_plan" not in tools(r)     # lower than last time: refused


def test_voice_reading_and_note_drive_the_plan(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    ears = Ears(answer(note_en="We plan to charge the car, about 20 kWh"))
    a = Agent(conn, AS_OF, client=NoGemini(), notifier=Outbox(), weather_session=FakeWeather(), vision_client=ears)
    r = a.run("DEMO-1", note="", audio_path=str(wav(tmp_path)))     # 26 Nov, DEMO-1's own day
    assert r["status"] == "awaiting_approval"
    assert r["plan"]["forecast"]["planned_ev_kwh"] == 20               # note from the voice note was used
    rec = next(s for s in r["steps"] if s["tool"] == "record_reading")
    assert rec["input"]["reading_kwh"] == "18936"


def test_unusable_voice_note_stops_and_asks_to_type(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    hid = judge_household(conn)
    r = agent(conn, vision=Ears(answer(understood=False))).run(hid, audio_path=str(wav(tmp_path)))
    assert r["status"] == "done" and "type" in r["message"].lower() and "propose_plan" not in tools(r)


def test_unknown_audio_path_is_refused(conn):
    from tools.registry import ToolContext, dispatch
    ctx = ToolContext(conn=conn, as_of=dt.date(2026, 11, 26))
    out = dispatch(ctx, "read_voice_note", {"household_id": "DEMO-1", "audio_path": "/etc/passwd"})
    assert out["ok"] is False and "Unknown voice note" in out["error"]


# ------------------------------------------------------------------ Arabic messages

def test_arabic_fallback_full_flow(conn):
    a = agent(conn)
    r = a.run("DEMO-1", note=db.DEMO_NOTE, lang="ar")
    assert r["status"] == "awaiting_approval"
    msg = r["message"]
    assert "التوقع" in msg and "بتوافق" in msg
    assert not unsupported_numbers(msg, r["plan"]["forecast"], r["plan"]["options"][0], {600})
    db.decide_plan(conn, r["plan_id"], "approved", decided_by="test")
    done = a.resume(r["plan_id"], "approved")
    assert done["status"] == "done" and "تذكير" in done["message"]
    assert any("السيارة" in text or "السخان" in text or "تذكير" in text for _, text in a.ctx.notifier.sent)


def test_arabic_reject_sends_nothing(conn):
    a = agent(conn)
    r = a.run("DEMO-1", lang="ar")
    db.decide_plan(conn, r["plan_id"], "rejected", decided_by="test")
    done = a.resume(r["plan_id"], "rejected")
    assert done["message"] == t("fb_rejected", "ar") and not a.ctx.notifier.sent


def test_english_is_unchanged_by_default(conn):
    r = agent(conn).run("DEMO-1", note=db.DEMO_NOTE)
    assert r["message"].startswith("Forecast:") and "Approve, edit or reject?" in r["message"]


def test_numbers_rule_reads_arabic_indic_digits():
    assert unsupported_numbers("التوقع ٦١٩ kWh", {619}) == []
    assert unsupported_numbers("التوقع ٧٧٧ kWh", {619}) == ["777"]       # invented number still caught
    assert unsupported_numbers("الفاتورة ٤٨٫٨٠ دينار", {48.8}) == []


@pytest.mark.parametrize("kind,level,word", [
    ("ev_public", 1, "محطة"), ("water_heater", 2, "سخان"), ("heating_setpoint", 1, "الصوبة"),
    ("cooling_setpoint", 2, "المكيف"), ("standby", 1, "تطفي"),
])
def test_action_titles_in_arabic_keep_the_numbers(kind, level, word):
    a = {"kind": kind, "level": level, "title": "English"}
    ar = action_title(a, "ar")
    assert word in ar
    assert action_title(a, "en") == "English"


def test_t_never_raises():
    assert t("missing-key", "ar") == "missing-key"
    assert t("fb_done", "ar") == t("fb_done", "ar")              # no values given: raw text, no crash


# ------------------------------------------------------------------ app toggle

st_testing = pytest.importorskip("streamlit.testing.v1")


@pytest.mark.skipif(not (ROOT / "data" / "households.csv").exists(), reason="households.csv missing")
def test_app_arabic_toggle_translates_and_runs(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None, raising=False)
    at = st_testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    at.sidebar.radio[0].set_value("ar").run()
    assert not at.exception
    assert any("direction: rtl" in m.value for m in at.markdown)
    assert at.sidebar.button[0].label.endswith("شغّل الوكيل")
    at.sidebar.button[0].click().run()
    assert not at.exception
    assert any("بدنا موافقتك" in s.value for s in at.subheader)
    labels = [b.label for b in at.button]
    assert any("موافقة" in x for x in labels) and any("تعديل" in x for x in labels) and any("رفض" in x for x in labels)
    approve = next(b for b in at.button if "موافقة" in b.label)
    approve.click().run()
    assert not at.exception
    assert any("التذكيرات والتقرير" in s.value for s in at.subheader)


def test_arabic_note_about_the_car_is_understood():
    from agent.fallback import planned_ev_from_note
    assert planned_ev_from_note("بدنا نشحن السيارة بالبيت يوم 28 نوفمبر، تقريباً 20 kWh.") == 20
    assert planned_ev_from_note("بدنا نشحن السيارة ٢٠ كيلو") == 20


def _real_wav(tmp_path, amplitude, seconds=3.0, name="v.wav"):
    import math
    import struct
    import wave
    p = tmp_path / name
    rate = 16000
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(amplitude * math.sin(i / 8))) for i in range(int(rate * seconds))))
    return p


def test_silent_wav_is_refused_before_gemini(tmp_path):
    ears = Ears(answer())                       # a model that would "hear" 18936 anyway
    r = voice_reader.read_voice(_real_wav(tmp_path, 0), client=ears)
    assert r["ok"] is False and "couldn't hear anything" in r["error"]
    assert ears.sent is None                    # the model was never asked


def test_too_short_wav_is_refused(tmp_path):
    r = voice_reader.read_voice(_real_wav(tmp_path, 8000, seconds=0.2), client=Ears(answer()))
    assert r["ok"] is False and "too short" in r["error"]


def test_wav_with_sound_reaches_the_model(tmp_path):
    ears = Ears(answer())
    assert voice_reader.read_voice(_real_wav(tmp_path, 8000), client=ears)["ok"]
    assert ears.sent is not None


@pytest.mark.parametrize("echo", [
    answer(reading_digits="7205", transcript="سبع آلاف وميتين وخمسة"),
    answer(reading_digits="", transcript="", note_en="Guests are staying for a week."),
])
def test_model_repeating_the_prompt_example_is_refused(echo):
    r = voice_reader.parse_answer(echo)
    assert r["ok"] is False and "example" in r["error"]


def test_prompt_has_no_demo_reading():
    assert "18936" not in voice_reader.PROMPT and "never copy" in voice_reader.PROMPT


@pytest.mark.parametrize("note,kind", [
    ("لا تقربوا على السيارة", "ev_public"), ("ما بدنا نغيّر السخان", "water_heater"),
    ("بلاش الصوبة، أمي مريضة", "heating_setpoint"), ("خلي المكيف زي ما هو", "cooling_setpoint"),
])
def test_arabic_edit_notes_are_honoured_in_code(note, kind):
    from core.options import kinds_to_avoid
    assert kinds_to_avoid(note) == [kind]


def test_arabic_edit_drops_the_car_in_deterministic_mode(conn):
    a = agent(conn)
    r = a.run("DEMO-1", note=db.DEMO_NOTE, lang="ar")
    assert any(x["kind"] == "ev_public" for x in r["plan"]["options"][0]["actions"])
    db.decide_plan(conn, r["plan_id"], "edited", decided_by="test", note="لا تقربوا على السيارة")
    r2 = a.resume(r["plan_id"], "edited", "لا تقربوا على السيارة")
    assert r2["status"] == "awaiting_approval"
    assert all(x["kind"] != "ev_public" for x in r2["plan"]["options"][0]["actions"])


def test_voice_note_is_heard_once_then_the_same_answer_is_reused(conn, tmp_path):
    from tools.registry import ToolContext, dispatch
    ctx = ToolContext(conn=conn, as_of=dt.date(2026, 11, 26), vision_client=Ears(answer()))
    p = str(wav(tmp_path))
    ctx.voice_notes.add(p)
    first = dispatch(ctx, "read_voice_note", {"household_id": "DEMO-1", "audio_path": p})
    again = dispatch(ctx, "read_voice_note", {"household_id": "DEMO-1", "audio_path": p})
    assert first["ok"] and again == first                 # not "Voice note not found" after deletion


def test_arabic_reminder_titles(conn):
    a = agent(conn)
    r = a.run("DEMO-1", lang="ar")
    db.decide_plan(conn, r["plan_id"], "approved", decided_by="test")
    a.resume(r["plan_id"], "approved")
    assert a.ctx.notifier.sent and all("(" not in text or "قبل الساعة 2 الظهر (قبل" not in text
                                       for _, text in a.ctx.notifier.sent)
