# Bracket Guard — technical description

**Team Emerald Energy · RoboCraft 2.0.0 Phase 2 · Energy track** · Live app: https://emerald-bracket-guard.streamlit.app/ · Code: github.com/SamiraSaif07/bracket-guard (private, read access for the committee)

Bracket Guard is an AI agent for Jordanian homes on the subsidized tariff (50 / 100 / 200 fils per kWh at 300 / 600 kWh; the JD 2 monthly support is lost above 600). From one meter reading it forecasts the billing month, and if the home will cross 600 kWh it proposes the plan that changes least at home while staying under, shows what it saves, waits for the head of household to approve, then acts.

## 1. Architecture: components and how they connect

1. **Input** (Streamlit web app `app.py`, or `cli.py`): pick a household or create a new one; type a reading, upload a meter photo or record a **voice note** (Jordanian Arabic or English); add a note. An **English / العربية** toggle switches every label, the approval card (موافقة / تعديل / رفض) and the agent's messages to Arabic with a right-to-left layout.
2. **Agent loop** (`agent/loop.py`): Gemini receives the goal, the system prompt (`agent/prompts.py`) and 14 tool schemas, and decides which tool to call next; each call is run by `tools/registry.py::dispatch` and its result goes back to the model, up to 20 steps. A typical run is 6 steps: household → reading (or photo) → usage this cycle → live weather → forecast → plan options → propose.
3. **Deterministic core** (`core/`, no network, unit-tested): `tariffs.price` (brackets + support), `forecast.forecast_cycle` (kWh so far + daily rate × days left × weather factor + planned EV kWh, ±10% range), `options.build_options` (candidate actions priced *jointly* on the tariff and ranked by least discomfort, then JD saved), `ev_share` (the car's share of a shared meter: car kWh = charging profile × days + planned charge, an estimate since one meter can't separate it; car JD = bill(total) − bill(total − car kWh), so it captures the 200-fils block and the lost JD 2 support), `history` (dashboard data), `db` (SQLite: households, readings, plans, actions, reports).
4. **Approval gate** (section 4). The loop stops; the web app shows the approval card.
5. **Dashboard tab**: Altair charts of this cycle against the 300 / 600 kWh lines, before vs after the plan, 12 months of history, the car's share, and a **what-if simulator** (`core/simulator.py`: sliders for car kWh moved off-peak, water-heater hours, heater/AC °C and a weather shift → end-of-cycle kWh, exact bracket bill, JD saved, kg CO2, and whether the home stays under 600 and keeps its support; same rules as the plan options, no model call); all from `core/`.
6. **Actions after approval**: `log_plan`, `send_reminder` and `schedule_device` push real notifications to the household's ntfy.sh topic (`channels/ntfy.py`); `reports/report.py` builds the end-of-cycle PDF from the stored plan.

Every kWh, JD and kg CO2 figure comes from `core/`; the language model only chooses tools and writes messages. This is enforced in code: `propose_plan` and `send_reminder` refuse any text containing a number that no tool returned (honest rounding allowed), and the model must rewrite it.

## 2. External tools and their role

| Tool | Role | Cost |
|---|---|---|
| Google Gemini API (`google-genai`) | Tool-calling agent; reads meter photos and voice notes (JSON-schema answer; digits, confidence and range checked in code, then the same `record_reading` checks as a typed number) | Free tier for the demo |
| Open-Meteo Forecast API | Live Amman temperatures (observed days + 16-day forecast) → heating/cooling degree-days → weather factor | Free, no key |
| ntfy.sh | Real push reminders; anyone opens the link or scans the QR code, no account | Free |
| SQLite | Readings, plans, the approval record, actions, reports | Free (built in) |
| Streamlit Community Cloud | Hosts the judge web app; key kept in Streamlit secrets | Free |
| fpdf2, segno | End-of-cycle PDF; QR code of the reminder link | Free (open source) |

## 3. Why Gemini, Streamlit and ntfy.sh

- **Gemini (`gemini-3.1-flash-lite`, with automatic fallback to `gemini-2.5-flash` / `gemini-3-flash-preview`)**: one free API gives reliable function calling *and* vision, so any judge can run the full agent at zero cost; Flash-Lite is fast, which matters in a 4-minute live check. Rate limits are handled with model fallback and backoff (4 s, 12 s).
- **Streamlit + ntfy.sh instead of a chat bot**: Phase 1 planned Telegram, but Telegram was blocked in Jordan on 16 Nov 2026, and the WhatsApp Cloud API test number can only message 5 pre-verified phones, so judges could not use either. A public web app with Approve / Edit / Reject buttons plus ntfy.sh push works for anyone, on any phone, with nothing to install. The problem and track are unchanged; WhatsApp remains an option for real deployment.

## 4. The human approval gate

**Where:** after the agent calls `propose_plan`, the plan is stored with status `proposed` and the loop stops. **What the card shows:** forecast kWh with its range, bill if nothing changes, extra JD for crossing 600, each proposed action (and how), kWh after the plan, JD saved, kg CO2 saved, whether it really gets under 600 (or that 600 is already passed), and the agent's message. Buttons: **Approve / Edit** (with a note, e.g. "don't touch the heater") **/ Reject**.
**Enforced in code, three times:** (1) action tools refuse while a decision is pending; (2) every action tool calls `db.require_approved_plan(id)`, which raises unless that plan exists with status `approved`; (3) only the web button (or terminal prompt) can write the decision, once, with who and when. After Approve the loop forces Gemini to actually run `log_plan` and at least one reminder; after Edit it forces a new plan and removes what the note protects, also in code. Reject sends nothing.

## 5. Reliability for the live check

- **Bad inputs never crash:** letters, Arabic-Indic digits, lower than last reading, impossible jumps (> 150 kWh/day refused, > 60 warned), blurry or non-meter photos, already over 600, well under 600 (stops early, no cuts).
- **Outages:** Gemini down or no key → a deterministic agent runs the same tools and the same gate with template messages (yellow banner); Open-Meteo down → same days from stored Amman history; ntfy down → plan still logged, the app says delivery failed.
- **Tests:** 306 offline pytest cases plus 5 live ones (real Gemini, Open-Meteo, ntfy). Meter reader: 12 / 12 test images exact. DEMO-1 ran end to end with the live key on repeated runs.

## 6. What is built, and what is not (honestly)

**Built and working:** the full path from reading/photo to approved action; live weather; tariff-exact pricing; joint plan options; Approve / Edit / Reject; real push reminders; PDF report; dashboard; car's share of the meter; new-household input for unseen cases; Arabic interface and voice notes; deterministic fallback; public deployment.

**Not built yet:**

- No direct link to JEPCO / IDECO / EDCO accounts or smart meters: readings are typed or photographed by the household.
- No smart-plug control: `schedule_device` records the schedule and notifies the household; it does not switch a device.
- Plan sizes use rule-of-thumb appliance shares and constants (2 kW water heater, 8 % of heating/cooling per °C), not measured per-home data.
- The forecast is a simple, explainable model. In a backtest on our synthetic homes (612 monthly cycles, actual temperatures) its mean error was 8 % on days 4 and 10 and 3 % on day 25. The weather factor is softened in the first 14 days, but it still scales all use; from day 10 a forecast without weather was more accurate on this data, so the next step is to apply it to heating and cooling only.
- Meter-reader accuracy is measured on 12 synthetic images, not on real meter photos; voice notes are tested with recorded samples, not a dialect benchmark; the PDF report is English only; reminders are not tied to the household's own phone number (WhatsApp/SMS) in the demo.
- Data is synthetic: savings figures are illustrative, not measured on real homes.

## 7. Estimated monthly operating cost

Assumptions per household per month: 5 agent runs (weekly reading + one approval) at ≈ 60,000 input and 2,000 output tokens each, 2 meter photos, ≈ 10 reminders. Gemini 3.1 Flash-Lite paid tier: $0.25 per 1M input tokens, $1.50 per 1M output tokens. 1 USD = 0.709 JD.

| Item | Per household | 100-home pilot |
|---|---|---|
| Gemini (≈ 300 k in + 10 k out tokens; photos add < 1 %) | ≈ $0.09 (JD 0.06) | ≈ $9 (JD 6.4) |
| Hosting: Streamlit Community Cloud (pilot) or a small VPS | $0 | $0 – $12 |
| Reminders: ntfy.sh public topics (or ntfy Pro / self-hosted) | $0 | $0 – $6 |
| *Option:* WhatsApp utility messages (≈ $0.0106 each in Jordan, Oct 2026 rate card) | ≈ $0.11 | ≈ $11 |
| **Total** | **≈ $0.09 – 0.20 (≈ JD 0.06 – 0.14)** | **≈ $9 – 38 (≈ JD 6 – 27)** |

During the competition the cost is **JD 0** (free tiers). For comparison, DEMO-1's plan saves JD 4.53 in one month; a home that stays under 600 keeps its JD 2 support and avoids 200-fils kWh, so the service costs about 1–3 % of what it saves.
