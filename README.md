# Bracket Guard

**Emerald Energy · RoboCraft 2.0.0 · Phase 2 · Energy**

[Open the public demo](https://emerald-bracket-guard.streamlit.app/) · [Technical description](docs/technical-description.pdf) · [Data sources](data/README.md)

The public deployment may be on an earlier revision. Run this checkout locally to see the changes described below. The [code repository](https://github.com/SamiraSaif07/bracket-guard) is private. Ask the owner for access before cloning.

For Jordanian households on the subsidized residential tariff, crossing 600 kWh means 200 fils per additional kWh and loss of the JD 2 monthly credit. Bracket Guard forecasts the cycle, offers a **low-disruption plan**, then waits for a person to approve, edit or reject it. The dashboard compares scenarios. Electricity charges and savings are estimates. Use fictional inputs only. Gemini processes inputs when enabled, and approved reminders go to a public ntfy topic accessible to anyone who knows the link.

## Try DEMO-1 first

1. Leave DEMO-1 selected with **Today** set to 26 November 2026. Leave the optional reading empty and keep the note about an **extra** 20 kWh charge on 28 November. The database already has 18,420 on 1 November and 18,936 on 26 November.
2. Press **Run the agent**. Look for 516 kWh in 25 days and 5 days left. This is a **historical replay**. The app requests temperatures for the case dates from Open-Meteo. Check the source in the weather step. The household is fictional.
3. At a weather factor of 0.826, expect **621.2 kWh**, JD 49.24 and JD 6.24 above the cost at 600. With other weather, read the values on the card. Rank 1 prioritizes the lowest discomfort score among plans reaching 600 or less, then higher net JD saved. If none reach 600, the planner minimizes projected meter use and shows the shortfall.
4. **Pause at Approval needed.** In the example, moving one 20 kWh charge to a public station between 05:00 and 14:00 and switching off idle loads brings the meter to **596.5 kWh**. JD 49.24 − JD 42.65 − JD 2.06 in station energy = **JD 4.53** projected saving before any service fee. A more disruptive combination saves JD 5.59. Only the 4.7 kWh of real cuts count toward the estimated 2.0 kg CO2 avoided.
5. **Approve** records the decision and triggers real push attempts. The time in a reminder is part of its text. Open the ntfy link or scan the QR, verify the message and download the English PDF. For Arabic notifications the English report shows the language and delivery status. The original text remains in the action log. Delivery failures are recorded. A model interruption after a push attempt stops automatic sends. Check the action log and receiver for any remaining reminders before retrying. To avoid sending anything, press **Reject**. For **Edit**, type "leave the car alone" before pressing the button, check the revised proposal, then decide again.
6. If you change the reading, date, household, uploaded media or note, **Run the agent** again. The old approval controls disappear. Use the separate **Edit** field to request a change to an existing proposal.
7. Under **Dashboard**, compare measured use, forecast, the plan, history and the estimated EV share. The car accounts for about 160.1 kWh (25.8%) and JD 20.13 (40.9%). In **What if**, before running the agent the baseline omits weather and the extra charge. Move 20 kWh to a station to change 619.2 to 599.2 kWh, save JD 3.86 and avoid zero CO2 from shifting alone.

## Run this version locally

Use Git, Python 3.12 (verified on 3.12.10) and internet for installation and external services. A Gemini key enables autonomous tool selection, photos and voice. Without a key, typed inputs still work through the explicitly labelled deterministic fallback. To demonstrate live autonomy, use a configured key and check the fallback banner is absent.

If you have this folder or an extracted package, open a terminal **inside the folder containing app.py** and skip cloning. To obtain the version on GitHub instead, use an authorized GitHub account.

```text
git clone https://github.com/SamiraSaif07/bracket-guard.git
cd bracket-guard
```

If you are reviewing [PR #2](https://github.com/SamiraSaif07/bracket-guard/pull/2) before it is merged, run `git switch mohamad/core-fixes` in that fresh clone. After the PR is merged, the default branch is enough.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

### macOS or Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
```

For Gemini, add your own key privately to the blank GEMINI_API_KEY field in .env using a text editor. [Get a key](https://aistudio.google.com/apikey). Set GEMINI_MODEL to gemini-3.1-flash-lite to request that model first. Otherwise the client tries its default list. Keep .env and .streamlit/secrets.toml out of Git. Restart the server after editing settings.

Start the web app on Windows with the first command below. On macOS/Linux use the activated environment's python in place of .\.venv\Scripts\python.exe for all remaining commands.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the **Local URL** shown in the terminal, usually http://localhost:8501. Headless mode is enabled, so the browser may stay closed. Keep the terminal running. Use Ctrl+C to stop it, or open another terminal in the same directory for the following checks. The app seeds a session database from the CSV.

### Optional CLI and verification

The CLI stores a local SQLite file. The --fresh flag rebuilds that file, so use it only for a disposable demo. At the decision prompt, r rejects, e edits and a approves real push attempts. Use the last two media commands only with Gemini enabled. Supply your own fictional recording for note.wav.

```powershell
.\.venv\Scripts\python.exe cli.py --fresh
.\.venv\Scripts\python.exe cli.py --household HH-07
.\.venv\Scripts\python.exe cli.py --photo data/meter_photos/demo1_18936.png
.\.venv\Scripts\python.exe cli.py --audio note.wav --lang ar
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m tools.check_forecast
```

Default tests exclude live calls. The optional command `python -m pytest -m live tests/test_weather.py` in an activated environment checks only Open-Meteo. The full `python -m pytest -m live` suite can use Gemini quota and **publish real ntfy messages**. Run it only when those effects are intended.

## Try another input

Choose **Start over**, then **+ New household** at the bottom of the picker. Set **Today** first. Use a different fictional name for each case or reset between cases. For the first three rows, use 5 people, EV on, no extra charge note, and a starting meter of 12000. Confirm both the cycle start day and the date next to the starting reading. Weather-dependent examples use a raw factor of 1.4.

| Today | Start | Reading | Expected behavior |
|---|---|---|---|
| 5 Dec 2026 | Day 1, 1 Dec | 12030 | On track. About 255.6 kWh with the early adjustment. |
| 5 Dec 2026 | Day 1, 1 Dec | 12090 | About 766.8 kWh. Best partial plan still above 600. Try protecting the car. |
| 5 Dec 2026 | Day 6, 6 Nov | 12640 | Already used 640 kWh. The plan may reduce costs but cannot restore support. |
| 16 Dec 2026 | Day 1, 1 Dec | 12150 | About 310 kWh in neutral weather. No plan needed. |
| 5 Dec 2026 | Day 1, 1 Dec | abc12, -5, 11900 or 99999 | Invalid, lower or implausible reading. No new plan. |
| 5 Dec 2026 | Day 1, 1 Dec | ١٢٠٩٠ | Arabic-Indic digits are accepted and validated like 12090. |

Select **العربية** for the Arabic interface. For a voice case, leave the typed field empty. For a photo case, use a matching baseline. File m03.png reads **12009**, which is below DEMO-1's stored reading. A rejected photo or recording should prompt a retry or typed input.

## How it works and where to look

- `agent/loop.py`, `agent/llm.py`, `agent/fallback.py` and `tools/registry.py` handle tool choice, model retries, fallback and approval. If Gemini is unavailable, the fallback runs a fixed sequence with templates. It cannot independently interpret photos or speech.
- `tools/weather.py` requests at most 16 forward days. Stored Amman history covers outages. Without usable weather the multiplier is 1. The forecast uses the **remaining** days and phases in the weather ratio over 14 elapsed days. The main forecast scales the whole regular daily rate. The ±10% range on remaining use is illustrative.
- After a run with weather, expand **What if weather affected only heating and cooling?** in the dashboard. This comparison applies the clamped weather ratio only to that share of regular demand. It uses the synthetic appliance profile when available and assumes 25% otherwise. The plan, extra charge and projected savings stay unchanged.
- Use the forecast check command above to replay 600 synthetic household-months excluding DEMO-1. With up to 16 days of observed future temperatures, day-10 mean absolute percentage error was 12.18% with the original ratio, 8.18% with the 14-day adjustment, 7.44% without weather and 4.37% with the prior heating and cooling share. Incorrect classifications at 600 kWh were 37, 22, 33 and 16 respectively. The comparison needs appliance estimates and has no real-home validation.
- `core/tariffs.py`, `forecast.py`, `options.py`, `ev_share.py` and `simulator.py` implement deterministic calculations. The bill models energy minus support, excluding other invoice charges. The 103 fils station rate excludes service commission. EV kWh are estimated from the profile or a 20% fallback plus only an extra charge.
- `core/db.py` stores readings and decisions. `app.py`, `channels/ntfy.py` and `reports/report.py` provide the UI, reminders and projected report. There is no automatic appliance switching.
- [Deployment notes](docs/deploy.md) · [Data and assumptions](data/README.md) · [Technical source](docs/technical-description.md)
