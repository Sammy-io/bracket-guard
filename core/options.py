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

from core.tariffs import emission_factor, ev_rate, price, projected_kwh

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
        else:
            # The Arabic UI also accepts bare protected appliance names.
            kinds.update(kinds_to_avoid("avoid " + str(item)))
    return kinds


def candidate_levels(breakdown: dict, days_left: int, has_ev: bool,
                     planned_ev_kwh: float = 0.0, remaining_kwh: float = math.inf) -> dict[str, list[dict]]:
    """All levels of every kind of action, each with kwh_off_meter / real_cut_kwh / extra_cost_jd."""
    levels: dict[str, list[dict]] = {}
    station = ev_rate("off_peak", "public_station")

    ev_left = min(remaining_kwh, breakdown["ev"] * days_left + max(0.0, float(planned_ev_kwh or 0.0)))
    # A final top-up of at least half a session is worth suggesting. Size it
    # before pricing so the card, reminder, cost and report all use the same kWh.
    if has_ev and days_left > 0 and ev_left >= EV_SESSION_KWH / 2:
        levels["ev_public"] = []
        for n in range(1, MAX_EV_SESSIONS_MOVED + 1):
            if ev_left - (n - 1) * EV_SESSION_KWH < EV_SESSION_KWH / 2:
                break
            moved = min(n * EV_SESSION_KWH, ev_left)
            amount = (f"{n} x {EV_SESSION_KWH:g} kWh" if moved == n * EV_SESSION_KWH
                      else f"{moved:g} kWh in total")
            levels["ev_public"].append({
                "kind": "ev_public", "level": n,
                "title": f"Move {moved:g} kWh of car charging to a public station",
                "kwh_off_meter": moved, "real_cut_kwh": 0.0,
                "extra_cost_jd": round(moved * station, 2),
                "how": f"{amount} at {station * 1000:g} fils/kWh before service fees, 05:00-14:00",
            })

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


def evaluate(forecast_kwh: float, actions: list[dict], kwh_so_far: float = 0.0) -> dict:
    """Joint effect of a set of actions on the bill (brackets are not linear, so actions
    are priced together, not summed)."""
    off = sum(a["kwh_off_meter"] for a in actions)
    if round(forecast_kwh - off, 10) < kwh_so_far:
        raise OptionsError("A plan cannot remove energy already recorded")
    real = sum(a["real_cut_kwh"] for a in actions)
    extra = sum(a["extra_cost_jd"] for a in actions)
    new_kwh = max(kwh_so_far, projected_kwh(round(forecast_kwh - off, 10)))
    before, after = price(forecast_kwh)["total_jd"], price(new_kwh)["total_jd"]
    return {
        "kwh_before": projected_kwh(forecast_kwh), "kwh_after": new_kwh,
        "bill_before_jd": before, "bill_after_jd": after,
        "extra_cost_jd": round(extra, 2),
        "saved_jd": round(before - after - extra, 2),
        "kwh_off_meter": round(off, 6), "real_cut_kwh": round(real, 6),
        "co2_kg_saved": round(real * emission_factor(), 1),   # real cuts only
    }


def build_options(forecast_kwh, days_left, *, profile: dict | None = None, daily_rate: float | None = None,
                  has_ev: bool = False, protected=None, month: int = 11, planned_ev_kwh: float = 0.0,
                  limit_kwh: float = LIMIT_KWH, max_plans: int = 3, kwh_so_far: float = 0.0) -> dict:
    """Ranked plans that bring the forecast to limit_kwh or below.

    Returns {ok, needed_kwh, options (each action alone, with its own JD/CO2), plans
    (ranked: least discomfort, then most JD saved), skipped (protected), estimated}.
    If nothing gets under the limit, the best partial plan is returned with reaches_limit False.
    """
    try:
        values = (forecast_kwh, days_left, kwh_so_far, planned_ev_kwh,
                  daily_rate if daily_rate is not None else 0, limit_kwh)
        if any(isinstance(v, bool) or not math.isfinite(float(v)) or float(v) < 0 for v in values):
            raise ValueError
        forecast_kwh, days, used, planned_ev_kwh, rate, limit_kwh = map(float, values)
        if not days.is_integer() or used > forecast_kwh:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise OptionsError("Use finite nonnegative amounts, whole days and usage no higher than forecast") from None
    days_left = int(days)
    remaining = round(forecast_kwh - used, 10)
    needed = round(forecast_kwh - limit_kwh, 10)
    if needed <= 0:
        return {"ok": True, "needed_kwh": 0.0, "under_limit": True, "options": [], "plans": [],
                "skipped": [], "estimated": False}
    if days_left == 0:
        return {"ok": True, "needed_kwh": needed, "under_limit": False, "options": [], "plans": [],
                "skipped": [], "estimated": False,
                "note": "The cycle has ended; nothing can change this bill."}

    breakdown, estimated = appliance_breakdown(profile, rate, month, has_ev)
    levels = candidate_levels(breakdown, days_left, has_ev, planned_ev_kwh, remaining)
    blocked = _protected_kinds(protected)
    skipped = [{"kind": k, "reason": "on the household's protected list"} for k in levels if k in blocked]
    levels = {k: v for k, v in levels.items() if k not in blocked}

    # A forecast can be smaller than the historic appliance profile suggests.
    # Discard impossible actions, including their costs and emissions.
    levels = {kind: [a for a in actions if 0 < a["kwh_off_meter"] <= remaining]
              for kind, actions in levels.items()}
    options = []
    for lv in levels.values():
        for a in lv:
            options.append({**a, **evaluate(forecast_kwh, [a], used)})

    plans = []
    kinds = list(levels)
    for combo in itertools.product(*[[None] + levels[k] for k in kinds]):
        actions = [a for a in combo if a is not None]
        if not actions or round(sum(a["kwh_off_meter"] for a in actions), 10) > remaining:
            continue
        ev = evaluate(forecast_kwh, actions, used)
        plans.append({
            "actions": [{k: a[k] for k in ("kind", "level", "title", "how", "kwh_off_meter",
                                            "real_cut_kwh", "extra_cost_jd")} for a in actions],
            "discomfort": round(sum(COMFORT[a["kind"]] * a["level"] for a in actions), 2),
            "reaches_limit": ev["kwh_after"] <= limit_kwh,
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
    # The diversity filter can hide the most economical superset. Keep a separate
    # comparison for the UI without changing the first recommendation or its rank.
    max_saving = max((p["saved_jd"] for p in reaching), default=None)
    for i, p in enumerate(chosen, 1):
        p["max_saving_under_limit_jd"] = max_saving
        p["rank"] = i

    return {"ok": True, "needed_kwh": needed, "under_limit": False, "options": options,
            "plans": chosen, "skipped": skipped, "estimated": estimated,
            "appliance_kwh_per_day": breakdown}
