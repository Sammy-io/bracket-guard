"""Run the agent from the terminal.

Owner: Ghazi. Scaffolded by Samira's Claude in build step 7 (please review).

    python cli.py                                  # DEMO-1, stored readings, "today" = 26 Nov 2026
    python cli.py --household DEMO-1 --reading 18936
    python cli.py --household HH-07 --as-of 2026-11-26
    python cli.py --photo data/meter_photos/demo1_18936.png
    python cli.py --audio note.wav --lang ar       # voice note (Jordanian Arabic or English)
    python cli.py --fresh                          # rebuild bracket_guard.db from data/households.csv

The approval point is a real prompt: nothing is sent until you type a, e or r.
Reminders go to https://ntfy.sh/<topic>; the link is printed so you can watch them arrive.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from agent.loop import Agent
from core import db
from core.i18n import action_title


def show_step(step: dict) -> None:
    out = step["output"]
    status = "ok" if out.get("ok", True) else "ERROR"
    args = ", ".join(f"{k}={v}" for k, v in step["input"].items() if k != "message")
    print(f"  -> {step['tool']}({args})  [{status}]")
    if not out.get("ok", True):
        print(f"     {out.get('error')}")
    elif step["tool"] == "forecast_end_of_cycle":
        print(f"     forecast {out['forecast_kwh']} kWh (range {out['low']}-{out['high']}), "
              f"bill JD {out['bill_jd']:.2f}, extra over 600: JD {out['extra_jd_over_600']:.2f}, "
              f"weather factor {out['weather_factor']}{'' if out['weather_used'] else ' (no weather)'}")
    elif step["tool"] == "switch_to_fallback":
        print(f"     Gemini stopped ({out.get('reason')}); deterministic mode runs the same tools from the start")
    elif step["tool"] == "read_voice_note":
        print(f"     heard: {out.get('transcript', '')!r} -> reading {out.get('reading_kwh')}, note {out.get('note')!r}")
    elif step["tool"] == "read_meter_photo":
        print(f"     read {out.get('reading_kwh')} kWh (confidence {out.get('confidence')})")
    elif step["tool"] in ("send_reminder", "schedule_device") and out.get("url"):
        print(f"     delivered: {out['url']}")


def show_plan(result: dict, lang: str = "en") -> None:
    plan = result["plan"]["options"][0]
    f = result["plan"]["forecast"]
    print("\n" + "=" * 64)
    print(f"APPROVAL NEEDED · plan #{result['plan_id']}")
    print(f"Forecast {f['forecast_kwh']} kWh by {f.get('cycle_end')} → JD {f['bill_jd']:.2f} "
          f"(JD {f['extra_jd_over_600']:.2f} more than staying at 600)")
    for a in plan["actions"]:
        print(f"  • {action_title(a, lang)}")
    print(f"After the plan: {plan['kwh_after']} kWh, JD {plan['bill_after_jd']:.2f}, "
          f"saves JD {plan['saved_jd']:.2f}, CO2 saved {plan['co2_kg_saved']:.1f} kg")
    if not plan["reaches_limit"]:
        print("  (this plan gets closer but does not reach 600 kWh)")
    if result.get("message"):
        print(f"\nMessage to the household:\n{result['message']}")
    print("=" * 64)


def ask_decision() -> tuple[str, str | None]:
    while True:
        try:
            answer = input("Approve, Edit or Reject? [a/e/r] ").strip().lstrip("\ufeff").strip().lower()
        except EOFError:
            print("\nNo answer (input closed), so the plan is rejected. Nothing was sent.")
            return "rejected", "no answer (input closed)"
        if answer in ("a", "approve"):
            return "approved", None
        if answer in ("r", "reject"):
            return "rejected", None
        if answer in ("e", "edit"):
            return "edited", input("What should change? ").strip() or None
        print("Please type a, e or r.")


TEMP_DIRS: list[str] = []


def _copy_input(path, label):
    """Temp copy of a file the reader will delete; None if not given, False if missing."""
    if not path:
        return None
    import shutil
    import tempfile
    from pathlib import Path
    src = Path(path)
    if not src.is_file():
        print(f"{label} not found: {src}")
        return False
    folder = tempfile.mkdtemp()
    TEMP_DIRS.append(folder)
    dst = str(Path(folder) / src.name)
    shutil.copy(src, dst)
    return dst


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Bracket Guard agent (terminal)")
    ap.add_argument("--household", default="DEMO-1")
    ap.add_argument("--reading", help="new meter reading (as the household typed it)")
    ap.add_argument("--photo", help="meter photo to read (a copy is used; your file is not deleted)")
    ap.add_argument("--audio", help="voice note with the reading and/or a note (a copy is used)")
    ap.add_argument("--lang", choices=("en", "ar"), default="en", help="language for messages and reminders")
    ap.add_argument("--note", help="message from the household (DEMO-1 default: its planned EV charge)")
    ap.add_argument("--as-of", default=db.DEMO_AS_OF.isoformat(), help="'today' for the agent (YYYY-MM-DD)")
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--fresh", action="store_true", help="rebuild the database from data/households.csv")
    args = ap.parse_args(argv)

    try:
        as_of = dt.date.fromisoformat(args.as_of)
    except ValueError:
        print(f"--as-of must be YYYY-MM-DD, got {args.as_of!r}")
        return 2

    if args.fresh:
        from pathlib import Path
        Path(args.db).unlink(missing_ok=True)
    conn = db.connect(args.db)
    if not db.list_households(conn):
        seeded = db.seed_from_csv(conn, as_of=as_of)
        if not seeded.get("ok"):
            print(seeded["error"])
            return 1
        print(f"Database ready: {seeded['households']} households, readings up to {seeded['as_of']}.")

    agent = Agent(conn, as_of=as_of, on_step=show_step)
    print(f"Bracket Guard · {args.household} · today = {as_of}")
    photo = _copy_input(args.photo, "Photo")      # the readers delete their input after reading (privacy)
    audio = _copy_input(args.audio, "Voice note")
    if photo is False or audio is False:
        return 2
    note = args.note if args.note is not None else (db.DEMO_NOTE if args.household == "DEMO-1" else None)
    if note:
        print(f"Household note: {note}")
    result = agent.run(args.household, reading_kwh=args.reading, note=note or None, photo_path=photo,
                       audio_path=audio, lang=args.lang)

    while result["status"] == "awaiting_approval":
        show_plan(result, args.lang)
        decision, note = ask_decision()
        db.decide_plan(conn, result["plan_id"], decision, decided_by="head of household (terminal)", note=note)
        result = agent.resume(result["plan_id"], decision, note)

    if result["status"] == "error":
        print(f"\nCould not finish: {result['error']}")
        return 1
    print("\n" + result.get("message", ""))
    return 0


def _cleanup():
    import shutil
    while TEMP_DIRS:
        shutil.rmtree(TEMP_DIRS.pop(), ignore_errors=True)


if __name__ == "__main__":
    # Piped Windows output may default to cp1252, which cannot encode arrows or Arabic.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    finally:
        _cleanup()
