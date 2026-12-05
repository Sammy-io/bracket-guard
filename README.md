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
