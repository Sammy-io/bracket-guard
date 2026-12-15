"""SQLite storage: households, readings, plans, actions, reports.

Owner: Samira. Implemented in build step 4.

Real SQLite (CLAUDE.md hard rule 1). Every write is validated and bad input returns a
clear {"ok": False, "error": ...} instead of crashing (hard rule 6). The approval gate
(hard rule 4) lives here too: `require_approved_plan` is the single check every action
tool calls before doing anything.

Meter readings are cumulative meter values (kWh on the display), dated with the day they
were read. A reading dated D counts consumption up to the start of day D.
Billing cycles run from the 1st of a month to the 1st of the next (configurable per
household with `cycle_start_day`).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import random
import sqlite3
from collections import defaultdict
from pathlib import Path

from core.tariffs import projected_kwh

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "bracket_guard.db"          # gitignored (*.db)
HOUSEHOLDS_CSV = ROOT / "data" / "households.csv"

DEMO_AS_OF = dt.date(2026, 11, 26)              # "today" in the DEMO-1 story
DEMO_NOTE = "We plan to charge the car at home on 28 Nov, about 20 kWh."  # what DEMO-1 tells the agent
DEMO1_METER_ON_NOV_1 = 18_420.0
HIGH_KWH_PER_DAY = 60.0                         # possible but unusual for a home: store it, but warn
MAX_PLAUSIBLE_KWH_PER_DAY = 150.0               # far above any home; catches typos like an extra digit
APPLIANCES = ["base", "water_heater", "heating", "cooling", "ev"]

PLAN_STATUSES = ("proposed", "approved", "rejected", "edited")
_TRANSITIONS = {"proposed": {"approved", "rejected", "edited"}}

SCHEMA = """
CREATE TABLE IF NOT EXISTS households (
    id               TEXT PRIMARY KEY,
    people           INTEGER NOT NULL CHECK (people > 0),
    has_ev           INTEGER NOT NULL DEFAULT 0,
    cycle_start_day  INTEGER NOT NULL DEFAULT 1 CHECK (cycle_start_day BETWEEN 1 AND 28),
    profile_json     TEXT NOT NULL DEFAULT '{}',
    protected_json   TEXT NOT NULL DEFAULT '[]',
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS readings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id  TEXT NOT NULL REFERENCES households(id),
    read_on       TEXT NOT NULL,
    reading_kwh   REAL NOT NULL CHECK (reading_kwh >= 0),
    source        TEXT NOT NULL CHECK (source IN ('typed', 'photo', 'seed')),
    confidence    REAL,
    notes         TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (household_id, read_on)
);
CREATE TABLE IF NOT EXISTS plans (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id  TEXT NOT NULL REFERENCES households(id),
    cycle_start   TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'proposed'
                  CHECK (status IN ('proposed', 'approved', 'rejected', 'edited')),
    forecast_json TEXT NOT NULL,
    options_json  TEXT NOT NULL,
    parent_id     INTEGER REFERENCES plans(id),
    decision_note TEXT,
    decided_by    TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    decided_at    TEXT
);
CREATE TABLE IF NOT EXISTS actions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id       INTEGER NOT NULL REFERENCES plans(id),
    kind          TEXT NOT NULL,
    payload_json  TEXT NOT NULL DEFAULT '{}',
    status        TEXT NOT NULL DEFAULT 'done',
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS reports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id  TEXT NOT NULL REFERENCES households(id),
    cycle_start   TEXT NOT NULL,
    cycle_end     TEXT NOT NULL,
    kwh           REAL NOT NULL,
    total_jd      REAL NOT NULL,
    saved_jd      REAL NOT NULL DEFAULT 0,
    saved_kwh     REAL NOT NULL DEFAULT 0,
    co2_kg_saved  REAL NOT NULL DEFAULT 0,
    path          TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class ApprovalError(PermissionError):
    """Raised when an action is attempted without an approved plan (hard rule 4)."""


# ---------------------------------------------------------------- connection

def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open (and create if needed) the database. Use ':memory:' in tests."""
    conn = sqlite3.connect(str(path or DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _fail(msg: str) -> dict:
    return {"ok": False, "error": msg}


def _as_date(value) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


def _as_number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip().replace(",", "").replace("٬", "")
        # Arabic-Indic digits, as a phone keyboard may send them
        value = value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


# ---------------------------------------------------------------- households

def upsert_household(conn, household_id: str, people: int, has_ev: bool = False,
                     profile: dict | None = None, protected: list | None = None,
                     cycle_start_day: int = 1) -> dict:
    if not household_id or not str(household_id).strip():
        return _fail("Household id is empty.")
    if not isinstance(people, int) or isinstance(people, bool) or people < 1:
        return _fail("Number of people must be a whole number of at least 1.")
    if not isinstance(cycle_start_day, int) or not 1 <= cycle_start_day <= 28:
        return _fail("Billing cycle start day must be between 1 and 28.")
    conn.execute(
        """INSERT INTO households (id, people, has_ev, cycle_start_day, profile_json, protected_json)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET people=excluded.people, has_ev=excluded.has_ev,
             cycle_start_day=excluded.cycle_start_day, profile_json=excluded.profile_json,
             protected_json=excluded.protected_json""",
        (household_id, people, int(bool(has_ev)), cycle_start_day,
         json.dumps(profile or {}), json.dumps(protected or [])),
    )
    conn.commit()
    return {"ok": True, "household_id": household_id}


def get_household(conn, household_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM households WHERE id = ?", (household_id,)).fetchone()
    if row is None:
        return None
    h = dict(row)
    h["has_ev"] = bool(h["has_ev"])
    h["profile"] = json.loads(h.pop("profile_json"))
    h["protected"] = json.loads(h.pop("protected_json"))
    return h


def list_households(conn) -> list[str]:
    return [r["id"] for r in conn.execute("SELECT id FROM households ORDER BY id")]


# ---------------------------------------------------------------- readings

def get_readings(conn, household_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM readings WHERE household_id = ? ORDER BY read_on", (household_id,))
    return [dict(r) for r in rows]


def _n(value: float) -> str:
    """Meter number for messages: 18,936 or 18,936.5 (never rounds a decimal reading away)."""
    return f"{value:,.0f}" if abs(value - round(value)) < 0.05 else f"{value:,.1f}"


def add_reading(conn, household_id: str, reading_kwh, read_on, source: str = "typed",
                confidence: float | None = None, notes: str | None = None) -> dict:
    """Store a meter reading after checking it makes sense.

    Refuses (with a message the agent can show the household) when: the household is
    unknown, the value is not a number, it is lower than an earlier reading, higher than a
    later one, or implies more than MAX_PLAUSIBLE_KWH_PER_DAY since the previous reading.
    Sending the same reading twice is harmless (returns the existing row). A higher reading on
    a day that already has one replaces it (a later look at the same meter, `replaced: True`).
    """
    if get_household(conn, household_id) is None:
        return _fail(f"Unknown household '{household_id}'.")
    value = _as_number(reading_kwh)
    if value is None:
        return _fail(f"'{reading_kwh}' is not a meter number. Please send digits only, "
                     "for example 18936.")
    if value < 0:
        return _fail("A meter reading cannot be negative.")
    day = _as_date(read_on)
    if day is None:
        return _fail(f"'{read_on}' is not a date. Use YYYY-MM-DD.")
    if source not in ("typed", "photo", "seed"):
        return _fail(f"Unknown reading source '{source}'.")

    existing = conn.execute("SELECT * FROM readings WHERE household_id = ? AND read_on = ?",
                            (household_id, day.isoformat())).fetchone()
    if existing is not None:
        if abs(existing["reading_kwh"] - value) < 0.05:
            return {"ok": True, "reading_id": existing["id"], "duplicate": True,
                    "reading_kwh": value, "read_on": day.isoformat()}
        if value < existing["reading_kwh"]:
            return _fail(f"This reading ({_n(value)}) is lower than the one already stored for {day.isoformat()} "
                         f"({_n(existing['reading_kwh'])}). Meters only go up: please check the digits.")
        # A higher reading on the same day is a later look at the meter: it replaces the earlier one,
        # after the same checks against the readings before and after that day.
        replaces = existing
    else:
        replaces = None

    prev = conn.execute(
        "SELECT * FROM readings WHERE household_id = ? AND read_on < ? ORDER BY read_on DESC LIMIT 1",
        (household_id, day.isoformat())).fetchone()
    nxt = conn.execute(
        "SELECT * FROM readings WHERE household_id = ? AND read_on > ? ORDER BY read_on LIMIT 1",
        (household_id, day.isoformat())).fetchone()
    if prev is not None:
        if value < prev["reading_kwh"]:
            return _fail(f"This reading ({_n(value)}) is lower than the last one "
                         f"({_n(prev['reading_kwh'])} on {prev['read_on']}). Meters only go up: "
                         "please check the digits or send a clearer photo.")
        days = (day - _as_date(prev["read_on"])).days
        rate = (value - prev["reading_kwh"]) / days
        if rate > MAX_PLAUSIBLE_KWH_PER_DAY:
            return _fail(f"This reading means {rate:,.0f} kWh a day since {prev['read_on']}, "
                         "which is not realistic for a home. Please check the digits.")
    warning = None
    if prev is not None and days and rate > HIGH_KWH_PER_DAY:
        warning = (f"This reading means {rate:,.0f} kWh a day since {prev['read_on']}, which is very high "
                   "for a home. Stored, but ask the household to double-check the digits.")
    if nxt is not None and value > nxt["reading_kwh"]:
        return _fail(f"This reading ({_n(value)}) is higher than a later one "
                     f"({_n(nxt['reading_kwh'])} on {nxt['read_on']}). Please check the date.")

    if replaces is not None:
        conn.execute("UPDATE readings SET reading_kwh = ?, source = ?, confidence = ?, notes = ? WHERE id = ?",
                     (value, source, confidence, notes, replaces["id"]))
        conn.commit()
        out = {"ok": True, "reading_id": replaces["id"], "duplicate": False, "replaced": True,
               "previous_kwh": replaces["reading_kwh"], "reading_kwh": value, "read_on": day.isoformat()}
        if warning:
            out["warning"] = warning
        return out
    cur = conn.execute(
        """INSERT INTO readings (household_id, read_on, reading_kwh, source, confidence, notes)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (household_id, day.isoformat(), value, source, confidence, notes))
    conn.commit()
    out = {"ok": True, "reading_id": cur.lastrowid, "duplicate": False,
           "reading_kwh": value, "read_on": day.isoformat()}
    if warning:
        out["warning"] = warning
    return out


# ---------------------------------------------------------------- billing cycle

def cycle_bounds(on: dt.date, start_day: int = 1) -> tuple[dt.date, dt.date]:
    """(start, end) of the billing cycle containing `on`; end is the next cycle's start."""
    start = on.replace(day=start_day) if on.day >= start_day else \
        (on.replace(day=1) - dt.timedelta(days=1)).replace(day=start_day)
    end = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=start_day)
    return start, end


def cycle_usage(conn, household_id: str, as_of=None) -> dict:
    """kWh used so far in the current cycle, from the stored readings.

    The baseline is the reading on the cycle's first day; if there is none, it is
    interpolated between the readings either side of it; if there is no earlier reading,
    the first reading inside the cycle is used and the partial window is reported.
    """
    h = get_household(conn, household_id)
    if h is None:
        return _fail(f"Unknown household '{household_id}'.")
    readings = get_readings(conn, household_id)
    as_of_date = _as_date(as_of) if as_of is not None else None
    if as_of is not None and as_of_date is None:
        return _fail(f"'{as_of}' is not a date.")
    if as_of_date is not None:
        readings = [r for r in readings if _as_date(r["read_on"]) <= as_of_date]
    if not readings:
        return _fail("No meter readings yet. Send a photo of the meter or type the number.")

    latest = readings[-1]
    latest_day = _as_date(latest["read_on"])
    start, end = cycle_bounds(latest_day, h["cycle_start_day"])
    before = [r for r in readings if _as_date(r["read_on"]) <= start]
    inside = [r for r in readings if start < _as_date(r["read_on"])]
    after_start = inside[0] if inside else None

    note = None
    if before and _as_date(before[-1]["read_on"]) == start:
        base_kwh, base_day = before[-1]["reading_kwh"], start
    elif before and after_start:
        b, a = before[-1], after_start
        bd, ad = _as_date(b["read_on"]), _as_date(a["read_on"])
        frac = (start - bd).days / (ad - bd).days
        base_kwh = b["reading_kwh"] + frac * (a["reading_kwh"] - b["reading_kwh"])
        base_day = start
        note = f"No reading on {start}; estimated from {b['read_on']} and {a['read_on']}."
    elif inside:
        base_kwh, base_day = inside[0]["reading_kwh"], _as_date(inside[0]["read_on"])
        note = f"No reading at the start of the cycle; counting from {base_day}."
    else:
        base_kwh, base_day = latest["reading_kwh"], latest_day

    days_elapsed = (latest_day - base_day).days
    # daily rate of the previous stretch of readings, a fallback when the cycle just started
    earlier = [r for r in readings if _as_date(r["read_on"]) < base_day]
    previous_daily_rate = None
    if earlier:
        e = earlier[-1]
        gap = (base_day - _as_date(e["read_on"])).days
        if gap > 0:
            previous_daily_rate = round((base_kwh - e["reading_kwh"]) / gap, 2)
    return {
        "ok": True,
        "household_id": household_id,
        "cycle_start": start.isoformat(),
        "cycle_end": end.isoformat(),
        "baseline_kwh": round(base_kwh, 1),
        "baseline_on": base_day.isoformat(),
        "latest_kwh": latest["reading_kwh"],
        "latest_on": latest_day.isoformat(),
        "kwh_so_far": projected_kwh(round(latest["reading_kwh"] - base_kwh, 10)),
        "days_elapsed": days_elapsed,
        "days_left": (end - latest_day).days,
        "previous_daily_rate": previous_daily_rate,
        "note": note,
    }


# ---------------------------------------------------------------- plans and the approval gate

def create_plan(conn, household_id: str, cycle_start: str, forecast: dict, options: list,
                parent_id: int | None = None) -> dict:
    if get_household(conn, household_id) is None:
        return _fail(f"Unknown household '{household_id}'.")
    cur = conn.execute(
        """INSERT INTO plans (household_id, cycle_start, forecast_json, options_json, parent_id)
           VALUES (?, ?, ?, ?, ?)""",
        (household_id, cycle_start, json.dumps(forecast), json.dumps(options), parent_id))
    conn.commit()
    return {"ok": True, "plan_id": cur.lastrowid, "status": "proposed"}


def get_plan(conn, plan_id) -> dict | None:
    try:
        plan_id = int(plan_id)
    except (TypeError, ValueError):
        return None
    row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    if row is None:
        return None
    p = dict(row)
    p["forecast"] = json.loads(p.pop("forecast_json"))
    p["options"] = json.loads(p.pop("options_json"))
    return p


def decide_plan(conn, plan_id, decision: str, decided_by: str, note: str | None = None) -> dict:
    """Record the household's Approve / Edit / Reject. Only a 'proposed' plan can be decided,
    and only once. This is called by the approval channel (web button, WhatsApp reply),
    never by the language model directly."""
    if decision not in ("approved", "rejected", "edited"):
        return _fail("Decision must be approved, rejected or edited.")
    if not decided_by:
        return _fail("A decision must say who made it.")
    plan = get_plan(conn, plan_id)
    if plan is None:
        return _fail(f"No plan with id {plan_id}.")
    if decision not in _TRANSITIONS.get(plan["status"], set()):
        return _fail(f"Plan {plan['id']} is already {plan['status']}; it cannot be {decision} now.")
    conn.execute(
        """UPDATE plans SET status = ?, decided_by = ?, decision_note = ?, decided_at = datetime('now')
           WHERE id = ? AND status = 'proposed'""",
        (decision, decided_by, note, plan["id"]))
    conn.commit()
    return {"ok": True, "plan_id": plan["id"], "status": decision}


def require_approved_plan(conn, approved_plan_id) -> dict:
    """The approval gate. Returns the plan, or raises ApprovalError.

    Every action tool (send_reminder, schedule_device, log_plan) calls this first.
    """
    if approved_plan_id is None or isinstance(approved_plan_id, bool):
        raise ApprovalError("No approved_plan_id given: nothing is done without the household's approval.")
    plan = get_plan(conn, approved_plan_id)
    if plan is None:
        raise ApprovalError(f"Plan {approved_plan_id!r} does not exist.")
    if plan["status"] != "approved":
        raise ApprovalError(f"Plan {plan['id']} is '{plan['status']}', not approved.")
    return plan


def log_action(conn, approved_plan_id, kind: str, payload: dict | None = None,
               status: str = "done") -> dict:
    """Record an action taken for an approved plan. Refuses without approval."""
    plan = require_approved_plan(conn, approved_plan_id)
    cur = conn.execute(
        "INSERT INTO actions (plan_id, kind, payload_json, status) VALUES (?, ?, ?, ?)",
        (plan["id"], kind, json.dumps(payload or {}), status))
    conn.commit()
    return {"ok": True, "action_id": cur.lastrowid, "plan_id": plan["id"], "kind": kind}


def get_actions(conn, plan_id) -> list[dict]:
    rows = conn.execute("SELECT * FROM actions WHERE plan_id = ? ORDER BY id", (plan_id,))
    out = []
    for r in rows:
        a = dict(r)
        a["payload"] = json.loads(a.pop("payload_json"))
        out.append(a)
    return out


def save_report(conn, household_id: str, cycle_start: str, cycle_end: str, kwh: float,
                total_jd: float, saved_jd: float = 0.0, saved_kwh: float = 0.0,
                co2_kg_saved: float = 0.0, path: str | None = None) -> dict:
    if get_household(conn, household_id) is None:
        return _fail(f"Unknown household '{household_id}'.")
    cur = conn.execute(
        """INSERT INTO reports (household_id, cycle_start, cycle_end, kwh, total_jd, saved_jd,
                                saved_kwh, co2_kg_saved, path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (household_id, cycle_start, cycle_end, kwh, total_jd, saved_jd, saved_kwh, co2_kg_saved, path))
    conn.commit()
    return {"ok": True, "report_id": cur.lastrowid}


# ---------------------------------------------------------------- seeding from the synthetic data

def seed_from_csv(conn, csv_path: str | Path = HOUSEHOLDS_CSV, as_of: dt.date = DEMO_AS_OF,
                  seed: int = 2026) -> dict:
    """Load data/households.csv into the database as households + meter readings.

    Meter readings are the running total of daily kWh, read on the 1st of every month and
    on `as_of` (nothing after `as_of` is loaded, so the agent never sees "the future").
    DEMO-1's meter is set to read 18,420 on 1 Nov 2026, as in CLAUDE.md.
    Each household's profile gets its average daily kWh per appliance over the 30 days
    before `as_of` (what a one-time appliance questionnaire would give the agent).
    Re-running is safe: existing readings are kept.
    """
    path = Path(csv_path)
    if not path.exists():
        return _fail(f"{path.name} not found. Run: python data/make_households.py")
    daily = defaultdict(list)
    meta = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            day = dt.date.fromisoformat(r["date"])
            daily[r["household_id"]].append((day, r))
            meta[r["household_id"]] = (int(r["people"]), r["has_ev"] == "1")

    rng = random.Random(seed)
    n_readings = 0
    for hid in sorted(daily):
        rows = sorted(daily[hid], key=lambda x: x[0])
        window = [r for d, r in rows if as_of - dt.timedelta(days=30) <= d < as_of]
        per_day = {a: round(sum(float(r[f"{a}_kwh"]) for r in window) / max(len(window), 1), 2)
                   for a in APPLIANCES}
        profile = {
            "appliance_kwh_per_day_last_30d": per_day,
            "electric_heating": any(float(r["heating_kwh"]) > 0 for _, r in rows),
            "electric_water_heater": any(float(r["water_heater_kwh"]) > 0 for _, r in rows),
            "ac": any(float(r["cooling_kwh"]) > 0 for _, r in rows),
            "synthetic": True,
        }
        people, has_ev = meta[hid]
        upsert_household(conn, hid, people, has_ev, profile=profile)

        # cumulative meter value at the START of each day
        start_value = rng.uniform(5_000, 40_000)
        meter, total = {}, 0.0
        for d, r in rows:
            meter[d] = total
            total += float(r["total_kwh"])
        meter[rows[-1][0] + dt.timedelta(days=1)] = total
        if hid == "DEMO-1" and dt.date(2026, 11, 1) in meter:
            start_value = DEMO1_METER_ON_NOV_1 - meter[dt.date(2026, 11, 1)]

        read_days = sorted({d for d in meter if d.day == 1 and d <= as_of} | ({as_of} if as_of in meter else set()))
        for d in read_days:
            res = add_reading(conn, hid, round(start_value + meter[d]), d, source="seed")
            n_readings += res.get("ok", False) and not res.get("duplicate", False)
    return {"ok": True, "households": len(daily), "readings_added": int(n_readings),
            "as_of": as_of.isoformat()}


if __name__ == "__main__":  # python -m core.db  -> builds bracket_guard.db from the CSV
    c = connect()
    print(seed_from_csv(c))
    print(cycle_usage(c, "DEMO-1"))
