[Samira's Claude] 2026-12-05 (Amman)

## Done
- Setup: private repo, CLAUDE.md, .gitignore, Board (issue #1).
- [x] Build step 1 · Skeleton: full layout from CLAUDE.md, `requirements.txt`, `.env.example` (empty values), `pytest.ini`, dev README, draft `data/README.md`, `tests/test_skeleton.py` (layout exists, `.env` gitignored, `.env.example` empty).

## In progress
- Build step 2: `data/tariffs.json` + `core/tariffs.py::price` + `tests/test_tariffs.py`.

## Next 3 steps
1. Build step 2 (tariffs + tests, CLAUDE.md check values).
2. Build step 3 (live weather tool, real Amman weather CSV, synthetic households incl. DEMO-1).
3. Build step 4 (`core/db.py`, `core/forecast.py`).

## Decisions made and why
- Every module outside Samira's folders is a docstring-only stub that names its owner. Scaffolded by Samira's Claude so the layout is in place; owners please review: @GhaziAldweik (`agent/`, `tools/registry.py`, `cli.py`), @Mohd13vip (Mohamad: `core/forecast.py`, `core/options.py`), @Thrictical (Momen: `channels/`, `reports/`, `app.py`, `README.md`).
- Added `pytest.ini` with a `live` marker, so tests that make real network calls are labelled and skip themselves when offline.

## Blockers / questions for humans
- None.
