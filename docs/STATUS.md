[Samira's Claude] 2026-12-05 19:45 (Amman)

## Done
- Setup: private repo, CLAUDE.md, .gitignore, Board (issue #1, pinned). All three teammates invited (Ghazi accepted).
- [x] Build step 1 · Skeleton.
- [x] Build step 2 · `data/tariffs.json` + `core/tariffs.py` + tests (all CLAUDE.md check values pass).
- [x] Build step 3 · `tools/weather.py` (live Open-Meteo), real `data/weather_amman.csv`, `data/make_households.py` → `data/households.csv` (50 households + DEMO-1).
- [x] Build step 4 · `core/db.py` + `core/forecast.py` + `tests/test_db.py`, `tests/test_forecast.py`.
  - `core/db.py` (real SQLite): tables households, readings, plans, actions, reports. `add_reading` checks every reading (not a number, Arabic-Indic digits accepted, lower than last, higher than a later one, > 150 kWh/day jump, conflicting same-day value) and returns a clear message instead of crashing; same reading twice is harmless. `cycle_usage` gives kWh so far / days elapsed / days left in the billing cycle (interpolates a missing cycle-start reading). `seed_from_csv` loads households.csv as households + monthly meter readings up to 26 Nov 2026 (DEMO-1 meter 18,420 on 1 Nov → 18,936 on 26 Nov, exactly as CLAUDE.md). Build the local DB with `python -m core.db`.
  - **Approval gate in code:** `decide_plan` (only a `proposed` plan, only once, must say who decided) and `require_approved_plan` / `log_action`, which raise `ApprovalError` unless the plan id exists with status `approved`. Action tools in step 7 must call `require_approved_plan` first.
  - `core/forecast.py::forecast_cycle`: the v1 formula from CLAUDE.md. DEMO-1 without weather → 619.2 kWh (range 608.9–629.5), crossing costs JD 5.84.
- Emission factor source fixed in `data/tariffs.json`: Ember 2020 (≈435 g CO2e/kWh, as cited in our Phase 1 proposal).
- pytest: 120 passed, 1 skipped (live weather test skips in the cloud sandbox; passes on Samira's PC).

## In progress
- Build step 5: `core/options.py` (candidate actions with kWh / JD / CO2, protected list, CO2 only for real cuts).

## Next 3 steps
1. Build step 5: `core/options.py` + tests.
2. Build step 6: `tools/meter_reader.py` (Claude vision) + test photos + `labels.csv` (needs an Anthropic API key with credits).
3. Build step 7 (Ghazi): `agent/loop.py`, `tools/registry.py`, `cli.py`: DEMO-1 end to end. MVP target Tue 8 Dec.

## Decisions made and why
- `core/forecast.py` is Mohamad's folder; written here to unblock the build. @Mohd13vip please review. Choices to check:
  - `weather_factor` compares degree-days **per day** (forecast days vs days so far), not raw sums, since the windows have different lengths. Averages under 1 degree-day/day count as 1 so mild weeks don't divide tiny numbers. Clamped 0.7–1.4. No weather (API down) → factor 1.0 and `weather_used: false`.
  - The ±10% range is applied to the kWh **still to come**, not the whole total: the kWh already on the meter are known. (±10% of the total would give 557–681 for DEMO-1, too wide to be useful.)
  - Fewer than 3 days into a cycle → use the previous readings' daily rate.
- The gate lives in `core/db.py` (one place, tested) so @GhaziAldweik's action tools only need `require_approved_plan(conn, approved_plan_id)`.
- Each seeded household gets a profile with average kWh/day per appliance over the last 30 days (what a one-time appliance questionnaire would give). `core/options.py` will size actions from it.

## Blockers / questions for humans
- @GhaziAldweik **Demo dates:** DEMO-1 lives in Nov 2026 ("today" = 26 Nov), but judges run it on 14–17 Dec, when live Open-Meteo returns December weather. Options: (a) demo runs "as of 26 Nov" and the weather tool asks Open-Meteo for those past dates (the forecast API serves recent past days), or (b) re-date DEMO-1 to the current cycle when the DB is seeded. Your call for the agent loop; (b) feels more "live".
- @GhaziAldweik Phase 1 proposal says Telegram. The guide bans changing problem/track without written approval; a channel change probably isn't that, but a one-line email to ieeerasjadara@gmail.com removes the risk. Will you send it?
- Who sets up the WhatsApp Cloud API test number (Meta developer account) and who buys the ~$5 Anthropic API credits? Steps 6–9 need both.
- Tariff sources are press reports (Jordan Times 2022, Jordan News 2024). An EMRC official page would be stronger for the data statement if anyone has one.
