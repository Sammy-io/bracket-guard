"""Build step 6: tools/meter_reader.py. Offline with a stand-in model; the real accuracy check is
data/check_meter_reader.py (needs an API key)."""
import json
from types import SimpleNamespace as NS

import pytest

from tools.meter_reader import parse_answer, read_meter


def answer(**kw):
    base = {"readable": True, "reading_digits": "18936", "confidence": 0.95, "source_kind": "meter_display", "notes": ""}
    base.update(kw)
    return base


def test_parse_good_answer():
    r = parse_answer(answer())
    assert r["ok"] and r["reading_kwh"] == 18936


@pytest.mark.parametrize("digits, expected", [("١٨٩٣٦", 18936), ("18,936", 18936), ("18936.4", 18936), ("018 936", 18936)])
def test_parse_cleans_digits(digits, expected):
    assert parse_answer(answer(reading_digits=digits))["reading_kwh"] == expected


@pytest.mark.parametrize("bad", [answer(readable=False, notes="glare"), answer(reading_digits=""),
                                 answer(reading_digits="12a4"), answer(reading_digits="123456789"), None, "x"])
def test_parse_rejects_bad_answers(bad):
    assert parse_answer(bad)["ok"] is False


def test_low_confidence_asks_to_confirm():
    r = parse_answer(answer(confidence=0.3))
    assert r["ok"] is False and r["needs_confirmation"] and r["reading_kwh"] == 18936


class Model:
    """Stands in for google.genai.Client."""
    def __init__(self, text=None, exc=None):
        self.text, self.exc, self.kw = text, exc, None
        self.models = self

    def generate_content(self, model, contents, config):
        self.kw = {"model": model, "contents": contents, "config": config}
        if self.exc:
            raise self.exc
        return NS(text=self.text)


@pytest.fixture
def photo(tmp_path):
    p = tmp_path / "meter.jpg"
    p.write_bytes(b"\xff\xd8\xff fake jpeg bytes")
    return p


def test_read_meter_sends_image_and_deletes_photo(photo):
    m = Model(json.dumps(answer()))
    r = read_meter(photo, client=m)
    assert r["ok"] and r["reading_kwh"] == 18936
    assert r["model"] == m.kw["model"]
    assert m.kw["contents"][0].inline_data.mime_type == "image/jpeg"
    assert m.kw["config"].response_mime_type == "application/json"
    assert not photo.exists()                       # privacy rule


def test_keep_photo_for_labelled_tests(photo):
    read_meter(photo, client=Model(json.dumps(answer())), keep_photo=True)
    assert photo.exists()


@pytest.mark.parametrize("model", [Model(exc=ConnectionError("down")), Model("not json"), Model(None)])
def test_model_problems_are_messages(photo, model):
    r = read_meter(photo, client=model)
    assert r["ok"] is False and "type the number" in r["error"]


def test_bad_files(tmp_path):
    assert read_meter(tmp_path / "missing.jpg", client=Model("{}"))["ok"] is False
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"GIF89a")
    assert "JPG" in read_meter(gif, client=Model("{}"))["error"]
    empty = tmp_path / "e.png"
    empty.write_bytes(b"")
    assert read_meter(empty, client=Model("{}"))["ok"] is False


def test_no_key_message(photo, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert "type the number" in read_meter(photo)["error"]


def test_labelled_test_images_exist():
    import csv
    from pathlib import Path
    folder = Path(__file__).resolve().parents[1] / "data" / "meter_photos"
    rows = list(csv.DictReader(open(folder / "labels.csv", encoding="utf-8")))
    assert len(rows) >= 10 and any(r["file"].startswith("demo1_18936") for r in rows)
    for r in rows:
        assert (folder / r["file"]).is_file() and r["reading_kwh"].isdigit()


def test_registry_only_reads_photos_the_household_sent(tmp_path):
    from core import db
    from tools.registry import ToolContext, dispatch
    ctx = ToolContext(conn=db.connect(":memory:"), as_of=__import__("datetime").date(2026, 11, 26))
    out = dispatch(ctx, "read_meter_photo", {"household_id": "X", "photo_path": "/etc/passwd"})
    assert out["ok"] is False and "Unknown photo" in out["error"]
