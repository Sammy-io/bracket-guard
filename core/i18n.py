"""English / Arabic text for the deterministic fallback agent and its reminders (app.py has its own UI text).

Owner: Momen (UI text). Written by Samira's Claude (please review the Arabic wording).

Only words live here. Every number shown next to these words still comes from core/ and tools/;
`t()` just drops those computed values into the sentence with str.format.
Arabic uses Western digits (0-9) on purpose: meters, bills and the JEPCO app all show them.
"""
from __future__ import annotations

import re

LANGS = {"en": "English", "ar": "العربية"}

AR = {
    'voice_failed': 'ما قدرت أفهم الرسالة الصوتية.',
    'fb_on_track': 'وضعك منيح: تقريباً {forecast} kWh لآخر الدورة ({end})، تحت 600 kWh{weather}. ما في داعي لأي تغيير.',
    'fb_no_weather': ' (الطقس المباشر مش متاح، فما في تعديل حسب الطقس)',
    'fb_plan': 'التوقع: {forecast} kWh هالدورة{weather}، والفاتورة {bill} دينار. الخطة: {steps}. بعد الخطة: {after} kWh. {reach} بتوفّر {saved} دينار و{co2} كغ CO2. بتوافق، بتعدّل، ولا بترفض؟',
    'fb_reach_ok': 'هيك بتضل تحت 600 kWh.',
    'fb_reach_over': 'صرت فوق 600 kWh هالدورة فراح الدعم، بس كل kWh بتوفّره بيقلل الفاتورة.',
    'fb_reach_close': 'هيك بتقرّب من 600 kWh بس ما بتنزل تحتها.',
    'fb_rejected': 'تمام. ما رح ينبعت إشي.',
    'fb_rerun': 'شغّل الوكيل مرة ثانية عشان نعمل خطة جديدة.',
    'fb_done': 'الخطة {pid} انحفظت وانبعت {sent} تذكير.',
    'fb_type_reading': ' اكتب الرقم اللي على العداد بدل هيك.',
    'fb_old_data': ' ما خططنا إشي على البيانات القديمة.',
    'fb_no_change': 'ما لقيت تغيير بيساعد بدون ما نلمس الأشياء اللي محميّة عندكم.',
    'fb_under': 'وضعك منيح وبتضل تحت 600 kWh.',
    'fb_problem': 'ما قدرت أكمل:',
    'when_ev': 'خارج الذروة 05:00–14:00',
    'when_daily': 'كل يوم الساعة 7 المسا',
}

EN = {
    'voice_failed': "I couldn't understand the voice note.",
    'fb_on_track': "You're on track: about {forecast} kWh by {end}, under 600 kWh{weather}. No changes needed.",
    'fb_no_weather': ' (live weather unavailable, so no weather adjustment)',
    'fb_plan': 'Forecast: {forecast} kWh this cycle{weather}, JD {bill}. Plan: {steps}. After the plan: {after} kWh. {reach} Saves JD {saved} and {co2} kg CO2. Approve, edit or reject?',
    'fb_reach_ok': 'That keeps you under 600 kWh.',
    'fb_reach_over': 'You are already past 600 kWh this cycle, so the support is lost, but every kWh saved still cuts the bill.',
    'fb_reach_close': 'That gets close to 600 kWh but not under it.',
    'fb_rejected': 'Understood. Nothing will be sent.',
    'fb_rerun': 'Please run the agent again to make a new plan.',
    'fb_done': 'Plan {pid} logged and {sent} reminder(s) sent.',
    'fb_type_reading': ' Please type the number on the meter instead.',
    'fb_old_data': ' Nothing was planned with the old data.',
    'fb_no_change': 'I found no change that helps without touching what you protect.',
    'fb_under': "You're on track to stay under 600 kWh.",
    'when_ev': 'off-peak 05:00–14:00',
    'when_daily': 'daily at 19:00',
}


def t(key: str, lang: str = "en", **values) -> str:
    """Text for `key` in `lang`; falls back to English, then to the key itself. Never raises."""
    table = AR if lang == "ar" else EN
    text = table.get(key) or EN.get(key) or key
    try:
        return text.format(**values) if values else text
    except (KeyError, IndexError, ValueError):
        return text


def action_title(action: dict, lang: str = "en") -> str:
    """Arabic title for an action built in core/options.py (same kind and level, same numbers)."""
    if lang != "ar":
        return action.get("title", "")
    kind, n = action.get("kind"), action.get("level")
    if kind == "ev_public":
        if "kwh_off_meter" in action:
            return f"انقل {action['kwh_off_meter']:g} kWh من شحن السيارة بالبيت لمحطة عامة بين 5 الصبح و2 الظهر"
        times = "مرة وحدة" if n == 1 else ("مرتين" if n == 2 else f"{n} مرات")
        return f"اشحن السيارة {times} بمحطة عامة قبل الساعة 2 الظهر بدل البيت"
    if kind == "water_heater":
        hours = "ساعة وحدة" if n == 1 else ("ساعتين" if n == 2 else f"{n} ساعات")
        return f"شغّل سخان الماء أقل بـ{hours} كل يوم"
    deg = "درجة وحدة" if n == 1 else ("درجتين" if n == 2 else f"{n} درجات")
    if kind == "heating_setpoint":
        return f"نزّل حرارة الصوبة/المدفأة {deg}"
    if kind == "cooling_setpoint":
        return f"ارفع حرارة المكيف {deg}"
    if kind == "standby":
        return "تذكير تطفي الأضواء والأجهزة اللي على وضع الاستعداد"
    return action.get("title", "")


# Tool errors are written in English (tests and logs rely on that). In Arabic mode the household
# sees these Arabic versions instead; the numbers are copied from the English message unchanged.
_AR_ERRORS = [
    (r"Unknown household '([^']*)'\. Known: (.*)", "ما في بيت اسمه '{0}'. البيوت الموجودة: {1}"),
    (r"Unknown household '([^']*)'\.?", "ما في بيت اسمه '{0}'."),
    (r"'(.*)' is not a meter number\..*", "'{0}' مش رقم عداد. ابعت أرقام بس، مثلاً 18936."),
    (r"A meter reading cannot be negative\.?", "قراءة العداد ما بتكون بالسالب."),
    (r"'(.*)' is not a date\..*", "'{0}' مش تاريخ. اكتبه هيك: YYYY-MM-DD."),
    (r"This reading \(([\d,.]+)\) is lower than the one already stored for (\S+) \(([\d,.]+)\)\..*",
     "هالقراءة ({0}) أقل من القراءة المحفوظة بتاريخ {1} ({2}). العداد بس بيزيد: راجع الأرقام."),
    (r"There is already a reading of ([\d,.]+) kWh on (\S+)\..*",
     "في قراءة محفوظة {0} kWh بتاريخ {1}. ابعت تاريخ ثاني أو صحّح هديك القراءة أول."),
    (r"This reading \(([\d,.]+)\) is lower than the last one \(([\d,.]+) on (\S+)\)\..*",
     "هالقراءة ({0}) أقل من آخر قراءة ({1} بتاريخ {2}). العداد بس بيزيد: راجع الأرقام أو ابعت صورة أوضح."),
    (r"This reading means ([\d,.]+) kWh a day since (\S+), which is not realistic.*",
     "هالقراءة معناها {0} kWh باليوم من {1}، وهاد مش منطقي لبيت. راجع الأرقام."),
    (r"This reading \(([\d,.]+)\) is higher than a later one \(([\d,.]+) on (\S+)\)\..*",
     "هالقراءة ({0}) أعلى من قراءة بعدها ({1} بتاريخ {2}). راجع التاريخ."),
]


def ar_error(msg: str) -> str | None:
    """Arabic version of a known tool error, or None if the message isn't one we know. Never raises."""
    try:
        text = (msg or "").strip()
        for pattern, ar in _AR_ERRORS:
            m = re.fullmatch(pattern, text, flags=re.S)
            if m:
                return ar.format(*m.groups())
    except Exception:
        return None
    return None
