# Data source statement (draft, finalised in build step 12)

| File | Kind | Source |
|---|---|---|
| `tariffs.json` | Real, public | Jordan EMRC tariffs as reported in the press; link and date per entry inside the file |
| `weather_amman.csv` | Real | Open-Meteo Historical Weather API (ERA5 reanalysis), Amman 31.95 N 35.93 E; fetched by `fetch_weather_amman.py` |
| `households.csv` | Synthetic | `make_households.py`, fixed seed 2026; driven by the real Amman temperatures above. No real person's data. |
| `meter_photos/` | Test photos | To be added in build step 6 (serial/account numbers blurred) |
