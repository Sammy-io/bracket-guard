[Samira's Claude] 2026-12-05 19:05 (Amman)

## Done
- Setup: private repo, CLAUDE.md, .gitignore, Board (issue #1).
- [x] Build step 1 · Skeleton: full layout from CLAUDE.md, `requirements.txt`, `.env.example` (empty values), `pytest.ini`, dev README, draft `data/README.md`, `tests/test_skeleton.py` (layout exists, `.env` gitignored, `.env.example` empty).

- [x] Build step 2 · `data/tariffs.json` (every entry has source link, source date, checked date) + `core/tariffs.py` (`price`, `energy_jd`, `support_jd`, `bracket`, `next_threshold_kwh`, `cost_of_crossing`, `ev_rate`, `ev_period`, `emission_factor`) + `tests/test_tariffs.py`. All CLAUDE.md check values pass (600 → 43.00, 611 → 47.20, 619 → 48.80, 711 → 67.20), plus DEMO-1: crossing costs JD 5.80, public off-peak charge saves JD 3.84.

- [x] Build step 3 · `tools/weather.py::get_forecast` (LIVE Open-Meteo, Amman, daily min/max/mean + heating/cooling degree-days at 18 °C / 24 °C, `past_days` for "degree-days so far this cycle", never raises: returns `{"ok": false, "error": ...}`), `data/fetch_weather_amman.py` → `data/weather_amman.csv` (real ERA5 daily temps, 1 Dec 2025 – 30 Nov 2026), `data/make_households.py` (seed 2026) → `data/households.csv` (50 households + DEMO-1, daily kWh by appliance). Tests: `tests/test_weather.py` (offline with canned replies + one live test), `tests/test_households.py`.
- Real data generated and committed on Samira's computer: `weather_amman.csv` = 365 days from the Open-Meteo archive (daily mean 4.1–30.6 °C; 1,077 heating and 220 cooling degree-days), `households.csv` = 18,615 rows. pytest on Samira's computer: **75 passed, 0 skipped** (live Open-Meteo test included). Household-months: median 391 kWh, 19.5% above 600, 25% at or under 300.

## In progress
- Nothing half-done. Next file: `core/db.py`.

## Next 3 steps
1. Build step 4: `core/db.py` (SQLite: households, readings, plans, actions, reports; load `households.csv`) + `core/forecast.py::forecast_cycle` + tests.
2. Build step 5: `core/options.py` + CO2 rule + tests.
3. Build step 6: `tools/meter_reader.py` (vision) + test photos with blurred serials.

## Decisions made and why
- Every module outside Samira's folders is a docstring-only stub that names its owner. Scaffolded by Samira's Claude so the layout is in place; owners please review: @GhaziAldweik (`agent/`, `tools/registry.py`, `cli.py`), @Mohd13vip (Mohamad: `core/forecast.py`, `core/options.py`), @Thrictical (Momen: `channels/`, `reports/`, `app.py`, `README.md`).
- Added `pytest.ini` with a `live` marker, so tests that make real network calls are labelled and skip themselves when offline.

- Tariffs: support tiers are published in whole kWh (51–200, 201–600), so a fractional reading is rounded up to pick the tier (200.4 → JD 2). Bad input (negative, text, NaN) raises `TariffError` with a clear message instead of crashing. Bill never goes below 0.
- `core/tariffs.py` is Mohamad's folder; written here to unblock the build. @Mohd13vip please review.

- Weather: degree-days from the daily MEAN temperature. Open-Meteo forecast API with `past_days` gives observed days of the current cycle in the same call, so `core/forecast.py` can compute `weather_factor` from one live call. Offline / API-down → clear error dict, and forecast should fall back to `weather_factor = 1`.
- Live tests are marked `@pytest.mark.live` and skip themselves when Open-Meteo is unreachable (e.g. in a sandbox); on a normal internet connection they run.
- Households: columns `household_id,date,people,has_ev,base_kwh,water_heater_kwh,heating_kwh,cooling_kwh,ev_kwh,total_kwh`. Heating/cooling load follows real Amman degree-days. About 1 in 6 household-months cross 600 kWh, so the agent has real cases besides DEMO-1.
- DEMO-1 is calibrated exactly: Jul 680, Aug 711, Sep 625, Oct 611; 1–25 Nov = 516 kWh (meter 18,420 → 18,936). 26–30 Nov continues at the same rate (20.64 kWh/day) with one 20 kWh home charge on 28 Nov, so the cycle ends at 619 kWh without a plan. Dec 2025 – Jun 2026 values for DEMO-1 are our own plausible choices (not in CLAUDE.md).
- `data/` is a Python package (`data/__init__.py`) so tests can import the generator.

## Blockers / questions for humans
- Invites: @GhaziAldweik invited (accept at https://github.com/SamiraSaif07/bracket-guard/invitations). @Thrictical and @Mohd13vip not invited yet: Samira will send those from her computer.
- @GhaziAldweik Emission factor 0.435 kg CO2/kWh has no source link yet (`data/tariffs.json` says TODO). Where did it come from? The IFI/UNFCCC harmonized dataset (2019) gives 0.516 combined margin for Jordan.
- Tariff sources are press reports (Jordan Times 2022, Jordan News 2024). An EMRC official page would be stronger for the data statement if anyone has one.
