# Bracket Guard

AI agent that keeps Jordanian homes under the next electricity bracket (RoboCraft 2.0.0, Phase 2).

> Work in progress. Full run instructions and the "try this case first" walkthrough (DEMO-1) come in build step 12. See `CLAUDE.md` and `docs/STATUS.md`.

## Quick start (developers)
```
python -m venv .venv
.venv\Scripts\activate        # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env        # then fill in keys; never commit .env
pytest
```

## Run the agent in the terminal (build step 7)
```
python cli.py                       # DEMO-1, "today" = 26 Nov 2026
python cli.py --reading 18936       # same, giving the reading the household sent
python cli.py --household HH-07     # any of the 50 synthetic households
```
Needs a free `GEMINI_API_KEY` in `.env` (get one at https://aistudio.google.com/apikey). The run stops at the approval point and waits for you to type a / e / r.
After approval, reminders are pushed to a link printed on screen (https://ntfy.sh/...): open it in a browser to watch them arrive.

## Run the web app (build steps 8–9)
```
streamlit run app.py
```
1. **Household:** DEMO-1 (try first), any of HH-01…HH-50, or **➕ New household** at the bottom of the list to enter your own case (people, EV, cycle start reading).
2. **Reading:** type today's meter reading or upload a meter photo; add an optional note (DEMO-1's note mentions a 20 kWh car charge planned for 28 Nov).
3. **Run the agent:** every tool call is listed with the calculation behind its numbers.
4. **Approve / Edit / Reject.** Approve sends real ntfy.sh reminders (link + QR code to open on a phone) and unlocks the **end-of-cycle PDF report** download. Reject sends nothing.

The free Gemini tier allows a few runs a minute: if you see "quota", wait a minute and run again.

### If something is down during a live test
- Gemini rate limit: the app waits and retries automatically (a few seconds).
- Gemini unreachable or no key: the app finishes in **deterministic mode** (yellow banner): same tools, same numbers, same approval gate, template messages.
- Open-Meteo unreachable: the forecast uses the same days from stored Amman weather history (`data/weather_amman.csv`).
