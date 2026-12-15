# Quick check prep: likely judge questions, one section per member

The quick check (top 15 teams, 16–17 Dec) is 4 minutes of a **new input the team hasn't seen** and 4 minutes of **direct technical questions to each member** (6 + 3 points). Every answer below is taken from the code in this repo; file and function names are there so you can open them if a judge asks "show me".

**Rule for everyone:** if you don't know, say which file has the answer and who owns it. Never guess a number.

---

## Everyone: the 30-second answer

> Jordanian homes pay 50 / 100 / 200 fils per kWh, and above 600 kWh they also lose the JD 2 monthly support. Bracket Guard takes a meter reading (typed, photo or voice note), forecasts the end-of-cycle kWh with live Amman weather, and if the home will cross 600 it builds the least-disruptive plan to stay under. The head of household approves, edits or rejects. Only after approval does it send real push reminders, log the plan and produce a PDF report. All kWh, JD and CO2 figures come from code, never from the language model.

---

## Ghazi: agent loop, prompts, approval gate (`agent/`, `tools/registry.py`)

**1. Why is this an agent and not a script?**
The model gets a goal and 14 tools and decides which to call and in what order (`agent/loop.py`, up to `MAX_STEPS = 20`). It reacts to tool results: a refused reading stops the run, a protected appliance changes the plan, an Edit note sends it back to `find_plan_options`. Tools: `get_household`, `record_reading`, `read_meter_photo`, `read_voice_note`, `get_cycle_usage`, `get_weather`, `forecast_end_of_cycle`, `get_ev_share`, `price_kwh`, `find_plan_options`, `propose_plan`, and the three action tools `send_reminder`, `schedule_device`, `log_plan`.

**2. Which language model, and why?**
Google Gemini, free tier, through the `google-genai` SDK (`agent/llm.py`). It supports tool calling and vision, and any judge can run it at no cost. Models are tried in order: `gemini-2.5-flash`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`. We use temperature 0.2 so the tool choices stay consistent.

**3. How is the approval enforced in code, not just in the prompt?**
Three layers. (a) `core/db.py::require_approved_plan` raises unless the plan id exists **and** its status is `approved`; `log_action` calls it too, so nothing can be logged without approval. (b) `tools/registry.py::_gate` also checks that the plan belongs to this run and this household and that the meter data hasn't changed since the forecast. (c) `dispatch` refuses every action tool while a decision is still pending. Tests: `tests/test_approval_scope.py`.

**4. How do you stop the model from inventing numbers?**
`tools/registry.py::unsupported_numbers`: before `propose_plan` or `send_reminder` runs, every number in the model's message is compared with the numbers the tools actually returned plus the tariff file. If one doesn't match, the tool refuses and tells the model to copy the figure exactly. Tests: `tests/test_numbers_rule.py`.

**5. What happens if Gemini is down or out of quota?**
The app runs the same tools in a fixed order (`agent/fallback.py`): same numbers, same approval gate, template messages in English or Arabic. The screen says so plainly ("deterministic mode"). It never crashes.

**6. What does Edit do?**
The household's note (e.g. "don't touch the heater, my mother is ill") is parsed into protected appliance kinds (`core/options.py::kinds_to_avoid`), and the agent builds a new plan without those actions. The new plan goes back through the same approval.

---

## Mohamad: forecast, pricing, options, impact math, tests (`core/`, `tests/`)

**1. How do you price a bill?**
`core/tariffs.py::price`: progressive brackets 1–300 at 0.050, 301–600 at 0.100, above 600 at 0.200 JD/kWh, minus the monthly support (JD 2.5 for 51–200 kWh, JD 2 for 201–600, none above 600). Checks that must pass: 600 kWh → JD 43.00, 611 → 47.20, 619 → 48.80, 711 → 67.20. Sources and dates are in `data/tariffs.json`.

**2. How does the forecast work?**
`core/forecast.py::forecast_cycle`: kWh so far + daily rate × days left × weather factor + planned EV kWh. The weather factor is the forecast heating + cooling degree-days (bases 18 °C and 24 °C) divided by the degree-days so far this cycle, clamped to 0.7–1.4. Early in a cycle it is blended in gradually and only trusted fully from day 14 (`soften_early`). The range shown is ±10%.

**3. Why not machine learning for the forecast?**
One household has a few readings per month: too little data to train a model honestly. A formula a household and a judge can check by hand is more trustworthy. `python -m tools.check_forecast` replays it on the synthetic households.

**4. How is the plan chosen?**
`core/options.py::build_options` tries every combination of action levels (moving EV charges to a public station, fewer water-heater hours, a milder heater or AC setpoint, standby reminders). It keeps the combinations that reach ≤ 600 kWh, then ranks them by **least discomfort first, then most JD saved**. If nothing reaches 600, it says so honestly and shows the closest plan.

**5. How do you count CO2?**
0.435 kg CO2 per kWh, and only for real cuts. Charging the car at a public station saves money on the house bill but not energy, so it counts as 0 kg CO2.

**6. How do you know the math is right?**
370 offline tests (`pytest`): tariff checks, forecast edge cases, plan bugs found and fixed (e.g. 600.04 counted as under 600, curly apostrophes in "don't touch"), and a sweep of all 51 households on two dates with no crash.

---

## Samira: data, weather, meter reader, DB, deployment (`data/`, `tools/weather.py`, `tools/meter_reader.py`, `core/db.py`)

**1. Where does your data come from? Is any of it real personal data?**
No real personal data. `data/households.csv` holds 50 synthetic households + DEMO-1, generated by `data/make_households.py` with a fixed random seed, so it is reproducible. Daily kWh follows real Amman temperatures (`data/weather_amman.csv`, used only to generate the data). Tariffs come from official sources with links and dates in `data/tariffs.json`. Full statement: `data/README.md`.

**2. Is the weather live?**
Yes. `tools/weather.py` calls the Open-Meteo API (`api.open-meteo.com/v1/forecast`) for Amman with a 10-second timeout. If it is down, the agent uses the stored Amman history, says so on screen, and keeps going.

**3. How does the meter photo reader work?**
`tools/meter_reader.py`: Gemini vision returns a structured answer (digits, confidence, notes). Code then checks it: below 60% confidence it asks the household to confirm instead of guessing. The prompt tells the model to ignore serial and account numbers, and the photo is **deleted after the reading is extracted** (privacy rule). Accuracy was checked on `data/meter_photos` with true labels.

**4. What stops a bad reading?**
`core/db.py::add_reading` refuses: non-numbers, negatives, a reading lower than the previous one ("meters only go up"), and anything implying more than 150 kWh/day. Above 60 kWh/day it stores the reading with a warning. Arabic digits and commas are accepted. A higher reading on the same day replaces the earlier one.

**5. What's in the database?**
SQLite with five tables: `households`, `readings`, `plans`, `actions`, `reports`. Every action row points to an approved plan.

**6. How is it deployed, and where are the keys?**
Streamlit Community Cloud from the `main` branch. Keys (`GEMINI_API_KEY`, `NTFY_TOPIC`) are Streamlit secrets or a local `.env`, which is gitignored. Only `.env.example` with empty values is committed.

---

## Momen: channels, UI, report, README (`channels/`, `reports/`, `app.py`, `README.md`)

**1. Why not WhatsApp or Telegram?**
Telegram was blocked in Jordan on 16 Nov 2026. The WhatsApp Cloud API test number only reaches 5 verified phones, so a judge couldn't receive anything. We use **ntfy.sh** push notifications: real, free, no account, and anyone can open the channel link or scan the QR code in the app to watch reminders arrive (`channels/ntfy.py`). Production cost with WhatsApp per-message pricing is in the technical description.

**2. Where is the human approval point on screen?**
After the plan, in the framed "Waiting for your approval" card with Approve / Edit / Reject (`app.py::agent_view`). Nothing is sent or logged before a button is pressed. Reject sends nothing and logs no action.

**3. What is the "real action with a verifiable effect"?**
After Approve: a push reminder is delivered to the household's ntfy channel (verifiable on any phone), the plan and each action are written to SQLite, and an end-of-cycle PDF report (kWh, JD, kg CO2) can be downloaded (`reports/report.py`).

**4. Does it work in Arabic?**
Yes. The whole UI, the agent's messages, reminders and error messages switch to Arabic with right-to-left layout. Numbers stay in Western digits because meters and JEPCO bills use them.

**5. How does a judge test their own case?**
Pick **"+ New household"**, enter people, EV yes/no, the cycle-start reading and today's reading, then Run. Or pick DEMO-1 and type any higher reading (e.g. 18950).

**6. What isn't done?**
Say it plainly (it's also in the technical description): no smart-plug control (`schedule_device` sends a notification and records the schedule only), the car's share of the bill is an estimate because one house meter can't separate it, and the forecast is validated on synthetic data, not real households.

---

## The live new-input test (4 min): what to do

1. Ask the judge for the numbers, then use **+ New household** (or DEMO-1 with a higher reading).
2. Narrate the steps as they appear: reading stored → weather → forecast → plan.
3. **Stop on the approval card** and say "nothing is sent until I decide." Then press Approve and show the reminder arrive on a phone.
4. If they give garbage ("abc", a lower reading), say "watch: it refuses and plans nothing." That's a feature.
5. If Gemini or the internet fails: say so. The app finishes in deterministic mode, and failures outside the team's control are rescheduled, not penalized.
