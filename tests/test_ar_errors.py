"""Arabic mode shows tool errors in Arabic, with the same numbers (Ghazi's Claude, 15 Dec)."""
from core import db
from core.i18n import ar_error
from agent.fallback import Fallback


def test_known_errors_have_arabic_with_same_numbers():
    cases = {
        "'abc' is not a meter number. Please send digits only, for example 18936.": "'abc'",
        "A meter reading cannot be negative.": "بالسالب",
        "This reading (18,950) is lower than the last one (18,967 on 2026-11-28). Meters only go up: "
        "please check the digits or send a clearer photo.": "18,967",
        "There is already a reading of 18,936.5 kWh on 2026-11-26. Send a different date or correct "
        "that reading first.": "18,936.5",
        "Unknown household 'NOPE-9'. Known: DEMO-1, HH-01": "NOPE-9",
    }
    for en, must_have in cases.items():
        ar = ar_error(en)
        assert ar and must_have in ar and "Meters" not in ar


def test_unknown_error_returns_none_and_never_raises():
    assert ar_error("something new went wrong") is None
    assert ar_error(None) is None


def test_decimal_reading_is_not_rounded_in_message():
    conn = db.connect(":memory:")
    db.upsert_household(conn, "T-1", 3, False, profile={"synthetic": True})
    assert db.add_reading(conn, "T-1", 1000.5, "2026-11-01")["ok"]
    r = db.add_reading(conn, "T-1", 999, "2026-11-02")
    assert not r["ok"] and "1,000.5" in r["error"]


def test_fallback_arabic_error_message():
    fb = Fallback(ctx=None, record_step=lambda name, args: {"ok": False, "error": "Unknown household 'X'."}, lang="ar")
    out = fb.run("X")
    assert out["message"].startswith("ما في بيت اسمه")


def test_higher_reading_same_day_replaces_lower_is_refused():
    conn = db.connect(":memory:")
    db.upsert_household(conn, "T-2", 3, False, profile={"synthetic": True})
    db.add_reading(conn, "T-2", 1000, "2026-11-01")
    first = db.add_reading(conn, "T-2", 1200, "2026-11-20")
    r = db.add_reading(conn, "T-2", 1215, "2026-11-20")
    assert r["ok"] and r["replaced"] and r["reading_id"] == first["reading_id"]
    assert [x["reading_kwh"] for x in db.get_readings(conn, "T-2")] == [1000, 1215]
    assert not db.add_reading(conn, "T-2", 1210, "2026-11-20")["ok"]        # lower than stored today
    assert not db.add_reading(conn, "T-2", 99999, "2026-11-20")["ok"]       # unrealistic jump
