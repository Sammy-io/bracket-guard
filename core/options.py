"""Candidate actions to stay under the next bracket, with kWh / JD / CO2 for each.

Owner: Mohamad. Implemented by Samira's Claude in build step 5 (please review).

Pure functions, no network, no LLM (CLAUDE.md hard rule 5): every number a household sees
about a plan comes from here and from core/tariffs.py.

Kinds of action (each has levels; a plan uses at most one level per kind):
  ev_public        move N home EV charges to a public station off-peak (05:00-14:00).
                   Takes kWh off the house meter but the car still uses them, so it saves
                   money, NOT energy: co2_kg_saved = 0 (CLAUDE.md CO2 rule).
  water_heater     1 or 2 fewer water-heater hours a day.        (real cut)
  heating_setpoint heater 1 or 2 C milder.                        (real cut)
  cooling_setpoint AC 1 or 2 C warmer.                            (real cut)
  standby          switch-off reminders for standby/idle loads.   (real cut)
Anything on the household's protected list is skipped and reported as skipped.
"""
from __future__ import annotations

import itertools
import math
import re

from core.tariffs import emission_factor, ev_rate, price

LIMIT_KWH = 600.0
EV_SESSION_KWH = 20.0          # one typical home charge (BYD Dolphin top-up in the demo)
MAX_EV_SESSIONS_MOVED = 3
WATER_HEATER_KW = 2.0          # typical Jordanian electric tank element
WATER_HEATER_MAX_SHARE = 0.5   # never cut more than half of the heater's energy
SETPOINT_SAVING_PER_C = 0.08   # ~8% of heating/cooling energy per degree (rule of thumb)
STANDBY_SHARE_OF_BASE = 0.10   # share of base load (standby, lights, idle devices) reminders can remove

# discomfort points: lower is better; used to pick the least uncomfortable plan
COMFORT = {"standby": 0.5, "ev_public": 1.0, "water_heater": 1.0,
           "heating_setpoint": 2.0, "cooling_setpoint": 2.0}

# words a household might use for its protected list -> kinds they protect
PROTECT_ALIASES = {
    "ev": "ev_public", "car": "ev_public", "ev_public": "ev_public",
    "water_heater": "water_heater", "water heater": "water_heater", "boiler": "water_heater",
    "heating": "heating_setpoint", "heater": "heating_setpoint", "heating_setpoint": "heating_setpoint",
    "ac": "cooling_setpoint", "cooling": "cooling_setpoint", "air conditioning": "cooling_setpoint",
    "cooling_setpoint": "cooling_setpoint",
    "standby": "standby",
}


class OptionsError(ValueError):
    pass


def appliance_breakdown(profile: dict | None, daily_rate: float, month: int, has_ev: bool) -> tuple[dict, bool]:
    """kWh/day per appliance. Uses the profile when it has one; otherwise an estimate from
    the daily rate (returned flag = True means 'estimated, ask the household to confirm')."""
    per_day = (profile or {}).get("appliance_kwh_per_day_last_30d")
    if per_day:
        return {k: float(per_day.get(k, 0.0)) for k in ("base", "water_heater", "heating", "cooling", "ev")}, False
    winter = month in (11, 12, 1, 2, 3)
    shares = {"water_heater": 0.20, "heating": 0.25 if winter else 0.0,
              "cooling": 0.0 if winter else 0.25, "ev": 0.20 if has_ev else 0.0}
    shares["base"] = 1.0 - sum(shares.values())
    return {k: round(daily_rate * v, 2) for k, v in shares.items()}, True


# phones type curly apostrophes by default ("Don’t"); read them all as a plain one
_APOSTROPHES = str.maketrans({0x2019: "'", 0x2018: "'", 0x02BC: "'", 0x60: "'"})

NEGATIONS = ("don't", "dont", "do not", "not ", "no ", "never", "leave", "keep", "without", "avoid", "except",
             "لا", "بدون", "ما بد", "بلاش", "خلي", "خلّي", "اترك", "سيب", "ممنوع", "بلا")

# Arabic words (matched as substrings, since Arabic attaches ال / بال / عال to the word)
PROTECT_ALIASES_AR = {
    "سيار": "ev_public", "شحن": "ev_public", "الشاحن": "ev_public",
    "سخان": "water_heater", "الحمام": "water_heater", "الكيزر": "water_heater",
    "صوب": "heating_setpoint", "مدفأ": "heating_setpoint", "مدفا": "heating_setpoint",
    "دفاي": "heating_setpoint", "تدفئ": "heating_setpoint", "دفايات": "heating_setpoint",
    "مكيف": "cooling_setpoint", "مكيّف": "cooling_setpoint", "تكييف": "cooling_setpoint", "تبريد": "cooling_setpoint",
    "الاستعداد": "standby", "الأضواء": "standby", "الاضواء": "standby", "الإنارة": "standby",
}


def kinds_to_avoid(note: str | None) -> list[str]:
    """Action kinds a free-text edit note asks to leave alone, e.g. "don't touch the heater".
    Deterministic, so an Edit is honoured even if the language model forgets it."""
    text = f" {str(note or '').lower().translate(_APOSTROPHES)} "
    if not any(n in text for n in NEGATIONS):
        return []
    found = []
    if re.search(r"\b(any|all|both|every)\s+(of\s+the\s+)?heaters?\b", text):   # "any heater", "all heaters"
        found += ["heating_setpoint", "water_heater"]
        text = re.sub(r"\b(water\s+)?heaters?\b", " ", text)
    for alias in sorted(PROTECT_ALIASES, key=len, reverse=True):     # "water heater" before "heater"
        pattern = r"\b" + re.escape(alias.replace("_", " ")) + r"s?\b"
        if re.search(pattern, text):
            text = re.sub(pattern, " ", text)
            if PROTECT_ALIASES[alias] not in found:
                found.append(PROTECT_ALIASES[alias])
    for alias, kind in PROTECT_ALIASES_AR.items():
        if alias in text and kind not in found:
            found.append(kind)
    return found


def _protected_kinds(protected) -> set[str]:
    kinds = set()
    for item in protected or []:
        kind = PROTECT_ALIASES.get(str(item).strip().lower())
        if kind:
            kinds.add(kind)
    return kinds


def candidate_levels(breakdown: dict, days_left: int, has_ev: bool,
                     planned_ev_kwh: float = 0.0) -> dict[str, list[dict]]:
    """All levels of every kind of action, each with kwh_off_meter / real_cut_kwh / extra_cost_jd."""
    levels: dict[str, list[dict]] = {}
    station = ev_rate("off_peak", "public_station")

    ev_left = breakdown["ev"] * days_left + max(0.0, float(planned_ev_kwh or 0.0))
    sessions = min(MAX_EV_SESSIONS_MOVED, int(ev_left // EV_SESSION_KWH + (ev_left % EV_SESSION_KWH >= 10)))
    if has_ev and sessions >= 1:
        # never move more than the car still has to charge at home this cycle
        moved = {n: min(n * EV_SESSION_KWH, round(ev_left, 2)) for n in range(1, sessions + 1)}
        levels["ev_public"] = [{
            "kind": "ev_public", "level": n,
            "title": f"Charge the car {n}x at a public station before 2 pm instead of at home",
            "kwh_off_meter": moved[n], "real_cut_kwh": 0.0,
            "extra_cost_jd": round(moved[n] * station, 3),
            "how": (f"{n} x {EV_SESSION_KWH:.0f} kWh" if moved[n] == n * EV_SESSION_KWH
                    else f"{moved[n]:.0f} kWh in total") + " at a public station, off-peak 05:00-14:00, "
                   f"{station * 1000:.0f} fils/kWh",
        } for n in range(1, sessions + 1)]

    wh = breakdown["water_heater"]
    if wh > 0:
        lv = []
        for hours in (1, 2):
            cut = min(hours * WATER_HEATER_KW, wh * WATER_HEATER_MAX_SHARE) * days_left
            if not lv or cut > lv[-1]["real_cut_kwh"] + 0.05:
                lv.append({"kind": "water_heater", "level": hours,
                           "title": f"Run the water heater {hours} hour{'s' * (hours > 1)} less a day",
                           "kwh_off_meter": round(cut, 2), "real_cut_kwh": round(cut, 2),
                           "extra_cost_jd": 0.0, "how": "reminder to switch it on later / off earlier"})
        levels["water_heater"] = lv

    for kind, key, word in (("heating_setpoint", "heating", "heater"), ("cooling_setpoint", "cooling", "AC")):
        load = breakdown[key]
        if load > 0:
            levels[kind] = [{
                "kind": kind, "level": c,
                "title": f"Set the {word} {c} °C {'lower' if key == 'heating' else 'higher'}",
                "kwh_off_meter": round(load * SETPOINT_SAVING_PER_C * c * days_left, 2),
                "real_cut_kwh": round(load * SETPOINT_SAVING_PER_C * c * days_left, 2),
                "extra_cost_jd": 0.0, "how": f"about {SETPOINT_SAVING_PER_C:.0%} of {word} energy per degree",
            } for c in (1, 2)]

    sb = breakdown["base"] * STANDBY_SHARE_OF_BASE * days_left
    if sb > 0:
        levels["standby"] = [{"kind": "standby", "level": 1,
                              "title": "Reminders to switch off lights, standby and idle devices",
                              "kwh_off_meter": round(sb, 2), "real_cut_kwh": round(sb, 2),
                              "extra_cost_jd": 0.0, "how": "evening reminder"}]
    return levels


def _joint(forecast_kwh: float, actions: list[dict], kwh_so_far: float = 0.0) -> tuple[float, float]:
    """(kWh at the end of the cycle, share of the actions that fits). kWh already on the meter can't
    be saved any more, so a plan never goes below the latest reading. Not rounded for display:
    600.04 kWh is over the line and must not count as 600."""
    off = sum(a["kwh_off_meter"] for a in actions)
    room = max(0.0, forecast_kwh - max(0.0, kwh_so_far))
    share = min(1.0, room / off) if off > 0 else 1.0
    return round(max(0.0, forecast_kwh - off * share), 6), share


def evaluate(forecast_kwh: float, actions: list[dict], kwh_so_far: float = 0.0) -> dict:
    """Joint effect of a set of actions on the bill (brackets are not linear, so actions
    are priced together, not summed)."""
    new_kwh, share = _joint(forecast_kwh, actions, kwh_so_far)
    off = sum(a["kwh_off_meter"] for a in actions) * share
    real = sum(a["real_cut_kwh"] for a in actions) * share
    extra = sum(a["extra_cost_jd"] for a in actions) * share
    before, after = price(forecast_kwh)["total_jd"], price(new_kwh)["total_jd"]
    return {
        "kwh_before": round(forecast_kwh, 1), "kwh_after": round(new_kwh, 1),
        "bill_before_jd": before, "bill_after_jd": after,
        "extra_cost_jd": round(extra, 2),
        "saved_jd": round(before - after - extra, 2),
        "kwh_off_meter": round(off, 1), "real_cut_kwh": round(real, 1),
        "co2_kg_saved": round(real * emission_factor(), 1),   # real cuts only
    }


def build_options(forecast_kwh, days_left, *, profile: dict | None = None, daily_rate: float | None = None,
                  has_ev: bool = False, protected=None, month: int = 11, planned_ev_kwh: float = 0.0,
                  limit_kwh: float = LIMIT_KWH, max_plans: int = 3, kwh_so_far: float = 0.0) -> dict:
    """Ranked plans that bring the forecast to limit_kwh or below.

    Returns {ok, needed_kwh, options (each action alone, with its own JD/CO2), plans
    (ranked: least discomfort, then most JD saved), skipped (protected), estimated}.
    If nothing gets under the limit, the best partial plan is returned with reaches_limit False.
    kwh_so_far: kWh already on the meter this cycle; no plan can end below it.
    """
    try:
        forecast_kwh = float(forecast_kwh)
        days_left = int(days_left)
    except (TypeError, ValueError):
        raise OptionsError("forecast_kwh and days_left must be numbers") from None
    if math.isnan(forecast_kwh) or forecast_kwh < 0 or days_left < 0:
        raise OptionsError("forecast_kwh and days_left cannot be negative")
    rate = float(daily_rate) if daily_rate is not None else 0.0

    needed = round(forecast_kwh - limit_kwh, 1)
    if needed <= 0:
        return {"ok": True, "needed_kwh": 0.0, "under_limit": True, "options": [], "plans": [],
                "skipped": [], "estimated": False}
    if days_left == 0:
        return {"ok": True, "needed_kwh": needed, "under_limit": False, "options": [], "plans": [],
                "skipped": [], "estimated": False,
                "note": "The cycle has ended; nothing can change this bill."}

    breakdown, estimated = appliance_breakdown(profile, rate, month, has_ev)
    levels = candidate_levels(breakdown, days_left, has_ev, planned_ev_kwh)
    blocked = _protected_kinds(protected)
    skipped = [{"kind": k, "reason": "on the household's protected list"} for k in levels if k in blocked]
    levels = {k: v for k, v in levels.items() if k not in blocked}

    options = []
    for lv in levels.values():
        for a in lv:
            options.append({**a, **evaluate(forecast_kwh, [a], kwh_so_far)})

    plans = []
    kinds = list(levels)
    for combo in itertools.product(*[[None] + levels[k] for k in kinds]):
        actions = [a for a in combo if a is not None]
        if not actions:
            continue
        ev = evaluate(forecast_kwh, actions, kwh_so_far)
        plans.append({
            "actions": [{k: a[k] for k in ("kind", "level", "title", "how", "kwh_off_meter",
                                            "real_cut_kwh", "extra_cost_jd")} for a in actions],
            "discomfort": round(sum(COMFORT[a["kind"]] * a["level"] for a in actions), 2),
            "reaches_limit": _joint(forecast_kwh, actions, kwh_so_far)[0] <= limit_kwh,
            **ev,
        })

    reaching = [p for p in plans if p["reaches_limit"]]
    if reaching:
        ranked = sorted(reaching, key=lambda p: (p["discomfort"], -p["saved_jd"], len(p["actions"])))
    else:
        ranked = sorted(plans, key=lambda p: (p["kwh_after"], p["discomfort"]))
    # keep plans that differ: drop any plan that is a superset of a better-ranked one
    chosen = []
    for p in ranked:
        sig = {(a["kind"], a["level"]) for a in p["actions"]}
        if any({(a["kind"], a["level"]) for a in c["actions"]} <= sig for c in chosen):
            continue
        chosen.append(p)
        if len(chosen) == max_plans:
            break
    # if no chosen plan saves energy (e.g. only moving EV charges), add the best real-cut
    # plan too, even if it falls short: the household may prefer it, and it saves CO2
    if chosen and not any(p["real_cut_kwh"] > 0 for p in chosen):
        real_only = [p for p in plans if all(a["real_cut_kwh"] > 0 for a in p["actions"])]
        if real_only:
            chosen.append(min(real_only, key=lambda p: (p["kwh_after"], p["discomfort"])))
    for i, p in enumerate(chosen, 1):
        p["rank"] = i

    return {"ok": True, "needed_kwh": needed, "under_limit": False, "options": options,
            "plans": chosen, "skipped": skipped, "estimated": estimated,
            "appliance_kwh_per_day": breakdown}
