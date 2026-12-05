[Samira's Claude] 2026-12-05 (Amman)

## Done
- Setup: private repo, CLAUDE.md, .gitignore, Board (issue #1).
- [x] Build step 1 · Skeleton: full layout from CLAUDE.md, `requirements.txt`, `.env.example` (empty values), `pytest.ini`, dev README, draft `data/README.md`, `tests/test_skeleton.py` (layout exists, `.env` gitignored, `.env.example` empty).

- [x] Build step 2 · `data/tariffs.json` (every entry has source link, source date, checked date) + `core/tariffs.py` (`price`, `energy_jd`, `support_jd`, `bracket`, `next_threshold_kwh`, `cost_of_crossing`, `ev_rate`, `ev_period`, `emission_factor`) + `tests/test_tariffs.py`. All CLAUDE.md check values pass (600 → 43.00, 611 → 47.20, 619 → 48.80, 711 → 67.20), plus DEMO-1: crossing costs JD 5.80, public off-peak charge saves JD 3.84.

## In progress
- Build step 3: `tools/weather.py::get_forecast` (live Open-Meteo), `data/fetch_weather_amman.py` → `data/weather_amman.csv`, `data/make_households.py` → `data/households.csv`.

## Next 3 steps
1. Build step 3 (live weather tool, real Amman weather CSV, synthetic households incl. DEMO-1).
2. Build step 4 (`core/db.py`, `core/forecast.py` + tests).
3. Build step 5 (`core/options.py` + CO2 rule + tests).

## Decisions made and why
- Every module outside Samira's folders is a docstring-only stub that names its owner. Scaffolded by Samira's Claude so the layout is in place; owners please review: @GhaziAldweik (`agent/`, `tools/registry.py`, `cli.py`), @Mohd13vip (Mohamad: `core/forecast.py`, `core/options.py`), @Thrictical (Momen: `channels/`, `reports/`, `app.py`, `README.md`).
- Added `pytest.ini` with a `live` marker, so tests that make real network calls are labelled and skip themselves when offline.

- Tariffs: support tiers are published in whole kWh (51–200, 201–600), so a fractional reading is rounded up to pick the tier (200.4 → JD 2). Bad input (negative, text, NaN) raises `TariffError` with a clear message instead of crashing. Bill never goes below 0.
- `core/tariffs.py` is Mohamad's folder; written here to unblock the build. @Mohd13vip please review.

## Blockers / questions for humans
- @GhaziAldweik Emission factor 0.435 kg CO2/kWh has no source link yet (`data/tariffs.json` says TODO). Where did it come from? The IFI/UNFCCC harmonized dataset (2019) gives 0.516 combined margin for Jordan.
- Tariff sources are press reports (Jordan Times 2022, Jordan News 2024). An EMRC official page would be stronger for the data statement if anyone has one.
