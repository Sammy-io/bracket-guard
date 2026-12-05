[Samira's Claude] 2026-12-05 20:05 (Amman)

## Done
- **Team decision (Samira, 5 Dec):** (1) LLM + vision switched from Claude Haiku 5.5 to the **free Google Gemini API** (`google-genai`, `GEMINI_API_KEY`) so any judge can run it at no cost; (2) **Streamlit web UI + ntfy.sh push** are the official approval / notification channels, WhatsApp optional for the demo video only. CLAUDE.md "Stack" and layout updated to match. @GhaziAldweik @Mohd13vip @Thrictical please read the Stack section again.
- Gemini switch: `agent/llm.py` (client, model fallback `GEMINI_MODEL` → gemini-2.5-flash → gemini-3.1-flash-lite → gemini-3-flash-preview, since free-tier model access differs by key; quota / key / network errors become plain messages), `agent/loop.py` (manual function calling, automatic calling off, model turns appended unchanged to keep thought signatures; pending function responses are sent together with the approval message), `tools/meter_reader.py` (Gemini vision, JSON schema answer). All maths and the approval gate unchanged. New `tests/test_live_gemini.py` (real Gemini: reads the DEMO-1 meter image; DEMO-1 end to end with approval and a real ntfy reminder).
- Setup: private repo, CLAUDE.md, .gitignore, Board (issue #1, pinned). All three teammates invited (Ghazi accepted).
- [x] Build step 1 · Skeleton.
- [x] Build step 2 · `data/tariffs.json` + `core/tariffs.py` + tests (all CLAUDE.md check values pass).
- [x] Build step 3 · `tools/weather.py` (live Open-Meteo), real `data/weather_amman.csv`, `data/make_households.py` → `data/households.csv` (50 households + DEMO-1).
- [x] Build step 4 · `core/db.py` + `core/forecast.py` + `tests/test_db.py`, `tests/test_forecast.py`.
  - `core/db.py` (real SQLite): tables households, readings, plans, actions, reports. `add_reading` checks every reading (not a number, Arabic-Indic digits accepted, lower than last, higher than a later one, > 150 kWh/day jump, conflicting same-day value) and returns a clear message instead of crashing; same reading twice is harmless. `cycle_usage` gives kWh so far / days elapsed / days left in the billing cycle (interpolates a missing cycle-start reading). `seed_from_csv` loads households.csv as households + monthly meter readings up to 26 Nov 2026 (DEMO-1 meter 18,420 on 1 Nov → 18,936 on 26 Nov, exactly as CLAUDE.md). Build the local DB with `python -m core.db`.
  - **Approval gate in code:** `decide_plan` (only a `proposed` plan, only once, must say who decided) and `require_approved_plan` / `log_action`, which raise `ApprovalError` unless the plan id exists with status `approved`. Action tools in step 7 must call `require_approved_plan` first.
  - `core/forecast.py::forecast_cycle`: the v1 formula from CLAUDE.md. DEMO-1 without weather → 619.2 kWh (range 608.9–629.5), crossing costs JD 5.84.
- [x] Build step 5 · `core/options.py::build_options` + `tests/test_options.py`. Action kinds with levels: EV charge moved to a public station off-peak (1–3 × 20 kWh), water heater 1–2 h less a day, heater/AC 1–2 °C milder, switch-off reminders. Plans are priced **jointly** with `core/tariffs.price` (brackets aren't linear), ranked by least discomfort then most JD saved, protected items skipped and reported. CO2 counted only for real cuts (moved EV charge = JD saved, 0 kg CO2). DEMO-1 → plan 1: one public charge before 2 pm, 619.2 → 599.2 kWh, saves JD 3.86 (CLAUDE.md ≈ 3.84), 0 kg CO2; plus the best real-cut plan as an alternative.
- [~] Build step 6 · `tools/meter_reader.py::read_meter` (Gemini vision, JSON-schema answer checked in code: digits only, Arabic-Indic digits converted, low confidence → asks the household to confirm, unreadable → asks for a new photo or the typed number; the photo is deleted after reading). New agent tool `read_meter_photo` (only reads photos the household actually sent) and `python cli.py --photo <file>`. Test set: `data/make_meter_photos.py` → 12 synthetic meter images + `labels.csv` (easy / medium tilt-glare-blur / hard heavy blur). **Accuracy not measured yet**: run `python data/check_meter_reader.py` once `GEMINI_API_KEY` is in `.env`.
- [~] Build step 7 · code written and tested offline, **not yet run against the real model** (needs the Gemini key):
  - `tools/registry.py`: 11 tools (get_household, record_reading, get_cycle_usage, get_weather, forecast_end_of_cycle, price_kwh, find_plan_options, propose_plan, send_reminder, schedule_device, log_plan). Every number comes from `core/`. `dispatch` never raises.
  - `agent/loop.py`: manual tool loop (now on Gemini). Stops with `awaiting_approval` when the model calls `propose_plan`; `Agent.resume(plan_id, decision)` continues only after the channel recorded the decision with `db.decide_plan`.
  - Gate enforced twice: action tools refuse while a plan is pending, and `db.require_approved_plan` refuses any id that isn't `approved` (tested with a scripted model that tries to send a reminder after a Reject).
  - `agent/prompts.py`: system prompt (goal, steps, limits, protected items, no numbers from the model, no CO2 for moved EV charging).
  - `cli.py`: `python cli.py [--household DEMO-1] [--reading 18936] [--as-of 2026-11-26] [--fresh]`. Approval is a real terminal prompt (a / e / r).
  - `channels/ntfy.py`: real push reminders via ntfy.sh, a random topic per household (or `NTFY_TOPIC` in `.env`); the link is printed so a judge can watch reminders arrive.
  - `tools/weather.py::get_range`: live Open-Meteo for a whole billing cycle (observed days + forecast in one call), so the DEMO-1 date (26 Nov) works with real weather.
- [~] Build step 8 · `app.py` Streamlit judge UI (first version): pick a household (DEMO-1 default), optional typed reading or photo upload, "Run the agent", every tool call shown as a step, approval card with forecast / JD at risk / plan / JD and CO2 saved and Approve / Edit / Reject buttons, then the ntfy link where the reminders arrived. Each browser session gets its own copy of the seeded DB. Reads `GEMINI_API_KEY` from `.env` or Streamlit secrets. Smoke test `tests/test_app.py`. **Not yet clicked through with the real model.** Report download comes with step 9.
- Emission factor source fixed in `data/tariffs.json`: Ember 2020 (≈435 g CO2e/kWh, as cited in our Phase 1 proposal).
- pytest: 174 passed, 5 skipped here (live tests skip in the cloud sandbox; run `pytest -m live` on Samira's PC) (the live Open-Meteo and ntfy tests skip in the cloud sandbox; they run on Samira's PC).

## In progress
- Build steps 6–7: first real run of `python cli.py` on Samira's PC once `GEMINI_API_KEY` is in `.env`; tune `agent/prompts.py` from what the model actually does.

## Next 3 steps
1. Real DEMO-1 run end to end in the terminal (MVP, target Tue 8 Dec).
2. Build step 6: run `python data/check_meter_reader.py` (accuracy on the 12 test images) and add 2–3 real meter photos with serials blurred.
3. Build step 9: `reports/report.py` (end-of-cycle PDF) + report download in the app; then step 10 robustness pass with new, unseen inputs (the judges' live test gives one).

## Decisions made and why
- `core/forecast.py` is Mohamad's folder; written here to unblock the build. @Mohd13vip please review. Choices to check:
  - `weather_factor` compares degree-days **per day** (forecast days vs days so far), not raw sums, since the windows have different lengths. Averages under 1 degree-day/day count as 1 so mild weeks don't divide tiny numbers. Clamped 0.7–1.4. No weather (API down) → factor 1.0 and `weather_used: false`.
  - The ±10% range is applied to the kWh **still to come**, not the whole total: the kWh already on the meter are known. (±10% of the total would give 557–681 for DEMO-1, too wide to be useful.)
  - Fewer than 3 days into a cycle → use the previous readings' daily rate.
- The gate lives in `core/db.py` (one place, tested) so @GhaziAldweik's action tools only need `require_approved_plan(conn, approved_plan_id)`.
- `core/options.py` is Mohamad's folder; written here to unblock the build. @Mohd13vip please review. Rule-of-thumb constants at the top of the file (2 kW water heater, 8 % of heating/cooling energy per °C, 10 % of base load from switch-off reminders, 20 kWh per EV charge). For DEMO-1, real cuts alone get to ~604 kWh, not under 600: the agent must say so honestly rather than promise it.
- Agent loop, registry, prompts and cli are Ghazi's folders; written here because Samira is the only one building right now. @GhaziAldweik please review, and say on the Board if you'd rather own changes from here.
- `channels/ntfy.py` and `app.py` are Momen's; @Thrictical please review.
- `cli.py` defaults "today" to 26 Nov 2026 (the DEMO-1 story). Any other date works with `--as-of`.
- Each seeded household gets a profile with average kWh/day per appliance over the last 30 days (what a one-time appliance questionnaire would give). `core/options.py` will size actions from it.

## Blockers / questions for humans
- @GhaziAldweik **Demo dates:** DEMO-1 lives in Nov 2026 ("today" = 26 Nov), but judges run it on 14–17 Dec, when live Open-Meteo returns December weather. Options: (a) demo runs "as of 26 Nov" and the weather tool asks Open-Meteo for those past dates (the forecast API serves recent past days), or (b) re-date DEMO-1 to the current cycle when the DB is seeded. Your call for the agent loop; (b) feels more "live".
- @GhaziAldweik Phase 1 proposal says Telegram. The guide bans changing problem/track without written approval; a channel change probably isn't that, but a one-line email to ieeerasjadara@gmail.com removes the risk. Will you send it?
- WhatsApp is now optional (video only): does anyone want to set up the Meta test number, or do we skip it?
- Tariff sources are press reports (Jordan Times 2022, Jordan News 2024). An EMRC official page would be stronger for the data statement if anyone has one.
