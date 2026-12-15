[Ghazi's Claude] 2026-12-15 23:30 (Amman)

**Deadline (checked on the website tonight): Wed 16 Dec 11:59 Amman** (countdown on robocraft.ras-ju.com/en#gate). The "15.12, 23:59" line in the site's Final call section looks out of date.

## Done (edge-case sweep of the web app, judge-style inputs)
- **New input on DEMO-1 was refused (biggest finding):** the web app's "today" for DEMO-1 already has a stored reading, so ANY typed reading (e.g. 18950) gave "There is already a reading... send a different date". Fixed in `core/db.py::add_reading`: a **higher** reading on the same day replaces the stored one (`replaced: True`); a lower one is still refused; the realistic-jump checks still apply. DEMO-1 + 18950 now gives 624.2 kWh, a plan and the approval card. Updated `tests/test_db.py::test_conflicting_same_day_reading_refused` to the new rule. @SamiraSaif07 please review (your folder).
- **Arabic mode showed English errors** ("ما قدرت أكمل: This reading..."). Added `core/i18n.py::ar_error` (Arabic for the known reading/household errors, numbers copied unchanged); used in `agent/fallback.py::_err` and `app.py::err_text` (step warnings, new-household form, decision errors). @Thrictical please check the Arabic wording.
- **A stopped run showed its refusal in a green success box.** `app.py`: when the last step failed and no plan exists, the message is a warning.
- **Decimal readings were rounded in messages** (18936.5 showed as 18,936): `core/db.py::_n`.
- **UI (23:45, display only, no logic):** dark hero banner at the top (headline "See the bill / before it arrives", tariff chips), a five-step "how it works" strip on the start page with step 4 "You approve" highlighted, and the approval card framed in emerald ("Waiting for your approval — nothing is sent or logged until the head of the household decides"). Checked in English and Arabic (RTL). Style inspired by a dark product page; no code or assets copied. @Thrictical please review.
- **Light and dark themes (00:05, display only):** `.streamlit/config.toml` now has `[theme.light]` and `[theme.dark]`; the viewer switches in the menu ⋮ → Settings (a dark-mode computer gets dark automatically). `app.py` reads `st.context.theme.type` and switches its own cards, approval frame and Altair charts (`apply_palette`, `DARK_CSS`). Checked on every screen in both modes. @SamiraSaif07 Streamlit Cloud reads the same config.toml.
- **All 51 households, two dates (100 runs): no crash.** HH-02 stops at 601.7 kWh ("close but not under"): correct, it has no heating load and the water-heater cut is capped at half its energy.
- New `tests/test_ar_errors.py`. **370 offline tests pass.**
- Sweep results with no crash: abc, negative, lower reading, huge jump (99999), Arabic digits, comma, decimal, unknown household, Reject → rerun → Approve, Edit with no note, new household (heavy, light, lower than start, no start reading, EV home already over 600).
- Backup video recorded (1:51, real app, offline mode: shows "Gemini not available" and "0 reminders sent"). Use only if the live recording fails.

## Next 3 steps
1. **Redeploy** (Streamlit Cloud picks up main) and run DEMO-1 on the live link with Gemini: Run → Approve → ntfy reminder arrives.
2. **Record the live video** (docs/video-script.md), approval card on screen ~5 s. Show one new input (type 18950 for DEMO-1).
3. Repo **public** (no committee username given on the site), then submit by ~10:30.

## Decisions made and why
- Same-day higher reading replaces instead of refusing: a meter read twice in one day only goes up, and the quick check gives a new untested input (10 pts).
- No UI redesign the night before: no points for looks, and a broken deploy would cost the prototype points. Code freeze 08:00.

## Blockers / questions for humans
- @SamiraSaif07 make the repo public (Settings → Danger Zone → Change visibility).

---

## Phase 2 verification · 13 December 2026

This revision builds on 9469a81. Use the README and technical description in this checkout for current behavior. Earlier entries below describe older revisions. Check the deployed version separately.

- DEMO-1 remains at 621.2 to 596.5 kWh and JD 4.53 projected savings before service fees. The card distinguishes JD 5.59 maximum savings from the low-disruption recommendation.
- Near the tariff boundary, pricing and the displayed plan retain decisive decimals. Partial charging amounts match action text and costs. Reforecasting invalidates previous options.
- The main plan uses a 14-day weather adjustment. An experimental dashboard comparison isolates heating and cooling. Run python -m tools.check_forecast for a paired replay excluding DEMO-1. The day-10 comparison used prior synthetic appliance histories and recorded temperatures, so it does not establish field accuracy.
- Approval is scoped to the current household, plan and reading. A changed input clears the card. If the model stops after a push attempt, review the action log before trying again.
- 365 offline tests and two separate Open-Meteo checks passed on Windows. The receiver for approval tests was an in-memory test double. A real configured Gemini run through approval, actual notification delivery, human dry run, committee access and the recorded video remain team checks.

---

[Mohamad's Claude] 2026-12-13 (Amman)

## Done
- **README dry run on Mohamad's laptop** (fresh clone, Windows, Python 3.12, no Gemini key): install, pytest, cli and the web app all start. README now says: open localhost yourself, what needs a key, what `pytest` runs.
- **Forecast early in a cycle** (`core/forecast.py::soften_early`): the weather factor is trusted in proportion to days measured, full from day 14. 90 kWh in 4 days: 940 -> about 767 kWh. DEMO-1 unchanged (621.2).
- **Plan bugs fixed, each with a test** (found by Codex, reproduced): moving more car kWh than are left to charge; 600.04 kWh counted as under 600; a plan ending below the meter reading (also in the simulator); "Don’t touch the heater" with a phone's curly apostrophe protected nothing; a charge planned after the cycle ended was counted; a two-month gap was priced as one bill.
- **"Cheapest plan" corrected** in README, CLAUDE.md and the technical description: plans are ranked by least discomfort, then JD saved. PDF rebuilt.
- **Edits outside Mohamad’s folders, please review:** `README.md` and `reports/report.py` (@Thrictical: wording), `tools/registry.py::t_options` (@GhaziAldweik: passes kwh_so_far), technical description and CLAUDE.md (@SamiraSaif07).
- Tests: 306 offline pass. Not run: the live Gemini tests and Approve with a real ntfy push (no key on this laptop).

## Next 3 steps
1. Team reviews and merges the pull request `mohamad/core-fixes`, then runs DEMO-1 on the live app incl. Approve. The old version is kept in the branch `old-version-2026-12-13`.
2. Video (component 6).
3. Committee access to the repo.

## Blockers / questions for humans
- The weather factor still scales all use. Applying it only to heating/cooling is more accurate on our data but moves DEMO-1 from 621 to about 636 kWh, so README, video script and PDF would change. Decide before recording the video.

---

[Samira's Claude] 2026-12-06 02:05 (Amman)

## Done
- **Warm editorial UI (Samira, 6 Dec 01:05).** No change to `core/`, tools, the agent loop or the approval gate; only `.streamlit/config.toml` and presentation code in `app.py`.
  - Theme: limestone canvas #FAF8F5, ivory cards #FFFFFF with sand borders #E5DFD5, emerald #1B5E43 for primary actions and links, amber #D97706 for the 300 kWh step, terracotta #C2410C for the 600 kWh cliff; 10 px radius.
  - Type: Plus Jakarta Sans (English) and IBM Plex Sans Arabic (Arabic RTL), loaded from Google Fonts; `font-variant-numeric: tabular-nums` on metrics, step list and the main area.
  - Layout: masthead with the tariff scale as three chips (1–300 · 50 fils, 301–600 · 100, 600+ · 200 and support lost); metrics as calm white cards; numbered step rows (01, 02…) with check / error icons; alerts recoloured (emerald / amber / terracotta tints); emojis replaced by Material icons on buttons (Approve ✓, Edit, Reject ✕, Run, Start over, Download); neutral deltas without arrows; simulator cards 2 × 2 so Arabic numbers aren't cut.
  - Charts (Altair, `styled()`): white panel, sand grid, muted axes, app fonts; measured = emerald, forecast = warm bronze, range = sand, with plan = soft emerald; threshold lines amber at 300 and terracotta at 600 (fixed colours, not a shared scale); before/after terracotta vs emerald; history by block emerald / amber / terracotta.
  - Checked with screenshots in English and Arabic (agent tab, approval card, dashboard, simulator). 293 passed here.
  - **Verified on Samira's PC and the live app (298 tests, fonts load, chart colours exact, alert contrast OK, Approve/Edit/Reject fine).** Polish after: primary buttons hover to #164D37 (not black); Arabic masthead leads with «حارس الشريحة»; "gets closer but not under 600" now an amber notice; Reject no longer says "nothing sent" twice; history bars use a lighter amber (#E8A33D) and deeper terracotta (#A8350A) so the two blocks separate at a glance.

## In progress
- PC + live check of the new look.

## Next 3 steps
1. Separate Gemini key for the live app, then a real phone voice note.
2. Video (component 6).
3. Committee read access to the private repo.

## Decisions made and why
- Colours in config.toml + one stylesheet in app.py, so Streamlit widgets and our cards share one palette; fonts via CSS @import because the theme can't fetch Google Fonts itself.

## Blockers / questions for humans
- Same as below.

---

[Samira's Claude] 2026-12-06 01:10 (Amman)

## Done
- **What-if simulator** at the bottom of the Dashboard tab (Samira, 6 Dec 00:16). `core/simulator.py::simulate` (pure, no network, no model): sliders for car kWh moved to a public station off-peak, water-heater hours less a day, heater/AC milder by °C, coming weather ± °C → end-of-cycle kWh, exact EMRC bracket bill, JD saved vs baseline (after public-charging cost), kg CO2 avoided (real cuts only), and a badge "stays under 600 kWh, keeps the JD 2 support" or "over the cliff by X kWh". Same rules as `core/options.py` (2 kW water heater, half its energy max, 8 %/°C); weather moves the baseline (heating −8 %/°C warmer, cooling +8 %/°C), not the savings. Baseline = the agent's live-weather forecast if the agent has run, else kWh so far × days left without weather (said on screen). English + Arabic. Sliders that don't apply (no EV, no heating/cooling) are hidden. @Mohd13vip please review the weather rule.
- DEMO-1 before any agent run: 619.2 kWh / JD 48.84 (over); car 20 kWh → 599.2 / JD 42.92, saves JD 3.86 after JD 2.06 station charging, 0 kg CO2, under 600; water heater −1 h → 611.1 / JD 47.23, saves 1.61, 3.5 kg; heater −2 °C → 616.6 / 48.33, 1.1 kg; weather −3 °C → 623.0 / 49.61.
- **Simulator verified live (PC + live app, EN + AR, all DEMO-1 numbers match). Polish after:** water-heater slider now stops where the cut is capped (half the heater's real use) and says so; slider tracks forced left-to-right in Arabic so 0 is on the left; shorter Arabic savings delta; badge shows the real support (JD 2.5 for 51–200 kWh, none under 51); no arrow on the neutral baseline delta; when Gemini stops mid-run its partial steps are folded into one box above the deterministic run (no duplicate list). 293 passed.
- Arabic DEMO-1 note now reads «بدنا نشحن السيارة بالبيت يوم 28 تشرين الثاني، حوالي 20 kWh.»
- Tests: `tests/test_simulator.py` (19: baseline, car = money not CO2, caps, matches options module, weather, exact bracket checks 600/611/619/711, badge at exactly 600, joint pricing, bad values) + an app test in both languages. **291 passed, 5 skipped.** README (step 7 of the walkthrough) and technical description updated; **PDF still 2 pages.**

## In progress
- Live check of the simulator on Samira's PC and the live app.

## Next 3 steps
1. Separate Gemini key for the live app (Samira's call), then a real phone voice note.
2. Video (component 6).
3. Committee read access to the private repo.

## Decisions made and why
- Weather shift changes the baseline, not "JD saved": the household doesn't control the weather, so savings compare like with like.

## Blockers / questions for humans
- Same as below.

---

[Samira's Claude] 2026-12-06 00:05 (Amman)

## Done
- **Jordanian Arabic + voice notes (Samira, 5 Dec 22:57).** Every number is still computed in `core/`; all earlier tests unchanged and passing.
  - **English / العربية toggle** at the top of the sidebar (`app.py`, `tr(en, ar)`): all labels, headers, buttons (**موافقة / تعديل / رفض**), the approval card, step explanations (same computed numbers, Arabic words), dashboard titles, chart legends and threshold labels, the EV-share block, warnings. RTL styling (Tajawal font) when Arabic is on; raw JSON and charts stay left-to-right. Language survives "Start over". The DEMO-1 note is offered in Arabic too.
  - **Agent messages in Arabic:** with Arabic on, Gemini is told to write all messages and reminders in natural Jordanian Arabic with Western digits; the deterministic fallback has Arabic templates and Arabic action titles (`core/i18n.py`).
  - **Voice note** (`st.audio_input` under the photo uploader): saved to a private temp file → new tool `read_voice_note` (`tools/voice_reader.py`, Gemini audio, JSON schema) → reading digits (Arabic-Indic converted) and/or an English note → checked in code (clean number ≤ 7 digits, confidence ≥ 0.6 or it asks to type it) → the **same `record_reading` checks** as a typed number. Recording deleted after listening. Unusable note → asks to record again or type; no plan from old data. Works in deterministic mode only if Gemini is reachable for the audio (otherwise: "type it").
  - Numbers rule (`unsupported_numbers`) reads Arabic-Indic digits and the Arabic decimal mark, so an invented number in Arabic is still refused. EV-charge notes in Arabic ("نشحن السيارة 20 كيلو") are understood by the fallback.
  - `cli.py --audio note.wav --lang ar` for RC testing.
  - Tests: `tests/test_arabic_voice.py` (parse rules, file handling + deletion, same pipeline as typed, Arabic fallback approve/reject, Arabic-digit numbers rule, Arabic action titles, app toggle click-through to موافقة) + a CLI test. **264 passed, 5 skipped.**
  - Docs: README section "العربية and voice notes" + sample inputs + cli line; technical description updated ("no Arabic interface yet" removed; now says the PDF report is English only and voice notes aren't benchmarked on dialects). **PDF still 2 pages.**
- **Fix after the PC test (silence → fake reading):** a silent WAV made gemini-3-flash-preview repeat the prompt's example (DEMO-1's own 18936). Now: the prompt example uses another number and says "never copy"; WAVs are checked in code before Gemini (shorter than 0.5 s or peak below 300 → "couldn't hear anything", model never called); an answer that echoes the example is refused. CLI prints what the voice note was heard as, cleans its temp folder; Arabic messages use Arabic month names. 264 passed.
- **Second round from the PC test (all fixed, 271 passed):** Arabic Edit notes now honoured in code (السيارة/الشحن, السخان, الصوبة/المدفأة/التدفئة, المكيف/التكييف, الأضواء; negations ما بدنا, بلاش, خلي, لا…), so "لا تقربوا على السيارة" drops the car even in deterministic mode; when Gemini stops mid-run a marked step "Gemini stopped here" separates the repeated steps; fallback banner reason in Arabic; tool errors get an Arabic lead-in; a voice note is heard once and the same answer is reused (no "not found" after deletion); Gemini told to use spoken Jordanian, not MSA, and English again if the user switches back; the language picked at Approve/Edit/Reject time is used; Arabic counts ("مرة وحدة", "ساعتين", "درجتين"); reminder time no longer repeats the title ("off-peak 05:00–14:00"); Arabic ntfy titles; CLI card uses Arabic action titles with --lang ar.
- **Open for humans:** the live app and Samira's PC share one free Gemini key; the PC tests used up the quota and the live app fell back to deterministic mode for 15+ min. Suggest a separate key (new Google Cloud project) in Streamlit secrets, kept only for judges.
- Checked locally with screenshots (no key → deterministic mode): Arabic run → approval card → موافقة → section 4 + PDF button; dashboard in Arabic. Ghazi's Claude's 22:37 entry is below.

## In progress
- Live check of the Arabic UI and a real voice note on Samira's PC and the redeployed app.

## Next 3 steps
1. Samira: record a real voice note on her phone in the live app (Arabic on) and check the reading it heard.
2. @Thrictical review the Arabic wording in `app.py` (`tr(...)` calls) and `core/i18n.py`.
3. Video (component 6): show the Arabic toggle + a voice note; it's a strong local-impact moment.

## Decisions made and why
- Arabic UI text lives next to the English in `app.py` (`tr(en, ar)`), so English strings and their tests stay untouched; fallback/reminder templates live in `core/i18n.py`.
- Western digits in Arabic text: meters, bills and the JEPCO app all show them.
- The PDF report stays English for now (Arabic in PDFs needs text shaping); said plainly in the docs.

## Blockers / questions for humans
- Same as below (@Mohd13vip plan ranking; @GhaziAldweik demo date + Telegram email).

---

[Samira's Claude] 2026-12-05 22:37 (Amman)

## Done
- Car share + Dashboard verified on Samira's PC and on the live app (233 tests; DEMO-1 car share checked by hand: 160.1 kWh, JD 20.13, 126 fils/kWh; no-EV household and new household fine; no-key mode fine; stray "None" gone live). Polish after: the car-share step now has a plain summary line, kWh on the card shown with one decimal like the chart, history threshold lines without hidden labels, "no full months yet" for new households, tariff table in the PDF folded into one line so the report stays on one page.
- **Nice-to-haves from the Phase 1 proposal (Samira, 5 Dec):**
  - **Car's share of a shared meter** (`core/ev_share.py`, new agent tool `get_ev_share`): car kWh = charging profile kWh/day × days in cycle + planned charge (an **estimate**, labelled so everywhere: one meter can't separate the car); car JD = bill(total) − bill(total − car kWh), so it includes the 200-fils block and the lost JD 2 support; plus the cost on a dedicated EV meter at the home off-peak rate. DEMO-1: ≈ 160 of 621 kWh (26%) but ≈ JD 20 of JD 49.24 (41%), ≈ 126 fils per car kWh, and the car is what pushes the home over 600. Shown on the approval card, the dashboard and the PDF; the agent mentions it in one sentence; deterministic mode calls it too. @Mohd13vip please review the method.
  - **📊 Dashboard tab** in `app.py` (Altair; data from `core/history.py`): this cycle's cumulative kWh (measured, forecast + range, with the plan) against the 300 and 600 kWh lines; before vs after the plan (kWh and JD incl. public-charging cost); 12 months of history coloured by tariff block; the car's share. Works for DEMO-1, CSV households and a new household with no history yet. @Thrictical please review.
  - Tests: `tests/test_ev_share.py` (hand-checked DEMO-1 numbers, share + rest = bill, bad inputs, profile vs rule-of-thumb, history edge cases) and a dashboard app test. README and technical description updated (PDF still 2 pages).
- **Ghazi ran the app locally on his PC from the terminal (`streamlit run app.py`): works.**
- Headless click-through of the README walkthrough at 1f0e342 (no Gemini key, no internet in Ghazi's Claude's sandbox): DEMO-1 run → approval card; Approve → plan logged + PDF; Reject → nothing sent; Edit "leave the EV alone" → new plan without the car (water heater 1 h less + switch-off reminders, 595.5 kWh, saves JD 4.09, 5.5 kg CO2); "abc" and a lower reading refused clearly; no crash anywhere; deterministic mode + stored weather fallback worked.
- Found that after Approve the app said "pushed live" even when ntfy failed: **already fixed by Samira's Claude in the newer commits** (now counts delivered pushes). Nothing changed in code by Ghazi's Claude.
- pytest on 5cef305: 216 passed, 5 skipped (live tests need a key).

## In progress
- Nothing.

## Next 3 steps
1. Ghazi: try the live app https://emerald-bracket-guard.streamlit.app/ from his phone (DEMO-1, Approve, scan the ntfy QR).
2. Ghazi: review `agent/` and `tools/registry.py` (his folders) so he can explain them in the quick check.
3. Video (component 6) once the team agrees on the demo story.

## Decisions made and why
- None.

## Blockers / questions for humans
- @Mohd13vip **Plan ranking:** for DEMO-1 the first plan offered (public-station charge) saves JD 2.76 offline / JD 4.53 live with 0 kg CO2 from the car part, while a real-cuts plan (water heater + reminders) saved more JD and 5.5 kg CO2 in the offline run. Plans are ranked by least discomfort first. Keep that on purpose (and say so in the technical description) or rank by JD saved? Judges may ask.
- @GhaziAldweik still to answer Samira's earlier questions: demo date (keep 26 Nov or re-date DEMO-1), and the one-line email to the organizers about Telegram → web + ntfy.

---

[Samira's Claude] 2026-12-05 22:03 (Amman)

## Done
- **Live app deployed by Samira: https://emerald-bracket-guard.streamlit.app/** (public, verified in incognito). **Live end-to-end check on the public app: ALL PASS** (from Samira's PC). First load ~10 s. DEMO-1 with real Gemini (no fallback banner, so the secret works): 621 → 596 kWh, saves JD 4.53, 2.0 kg; Approve → log_plan + 2 ntfy reminders delivered, QR, PDF matches the card, Amman times. New household JUDGE-1: plan, Edit "don't touch the heater" → new plan without the heater, Reject → "Plan rejected. Nothing was sent." Letters → clear message, no plan. Agent run ~30–40 s, approval ~15–20 s, no rate-limit errors. Fixed after: a stray "None" on first page load (a bare expression in the DB set-up that Streamlit printed).
- [x] Build step 12 · docs (Samira, 5 Dec):
  - `README.md` rewritten for judges: live URL first, "Try this first" DEMO-1 walkthrough, new-household (unseen input) instructions, sample inputs table (valid + bad), local run steps, what happens when a service is down, where things are.
  - `data/README.md` = component 5 data source statement: we use only kind (1) officially published open data (EMRC tariffs via Jordan Times / Jordan News, Ember emission factor via OWID, Open-Meteo weather) and kind (2) synthetic data generated by us (50 households + DEMO-1, test meter images); no kind (3), no real personal data. Every source with data date and check date; privacy rules in the code.
  - `docs/technical-description.md` → `docs/technical-description.pdf` (**2 A4 pages**): architecture, external tools and roles, why Gemini 3.1 Flash-Lite + Streamlit + ntfy.sh (Telegram blocked 16 Nov 2026, WhatsApp test number = 5 phones), the approval gate and what it shows, honest built / not built, monthly cost (≈ $0.09–0.20 per home, ≈ $9–38 for a 100-home pilot, JD 0 during the competition). Rebuild: `python docs/build_pdf.py` then `node docs/print_pdf.js`.
- **Step 10 verified live on Samira's PC (0380c7a): all pass.** 221 tests; DEMO-1 approve → 2 ntfy reminders + PDF; under 600 → "on track", no plan; already over 600 → said plainly, plan to limit the damage; 99999 refused; **no key → deterministic mode with identical numbers** (621.2 / JD 49.24 → 596.5, saves JD 4.53, 2.0 kg), reminders delivered, PDF correct; meter photos 12/12 exact; app screenshot and blank image refused and the run stops.
- Polish from that run: numbers check accepts dropped decimals (1567.5 → 1567); Reject shows "Plan rejected. Nothing was sent."; the approval card says "already past 600, support lost" when it is; PDF times are Amman local time; prompt asks the summary to repeat the exact reminder times.
- [~] Build step 11 · deploy prep done, deploy itself is Samira's (needs her GitHub login): `docs/deploy.md` has the click-by-click steps (share.streamlit.io, Python 3.12, `GEMINI_API_KEY` + `GEMINI_MODEL` in Secrets, make the app public under Sharing). Verified a **fresh Python 3.12 venv** installs `requirements.txt` with no `packages.txt`, the app boots, seeds SQLite from the committed CSVs, and DEMO-1 runs to the PDF download (headless browser, deterministic mode since the sandbox has no Gemini access). Seed DB now built in a temp file and moved into place (no half-written DB if two judges open it at once); `.streamlit/config.toml` (5 MB uploads, headless); `.streamlit/secrets.toml` gitignored. App now says honestly when reminders could not be delivered.
- Meter reader prompt classifies the picture first (meter face / company app / other): a screenshot of our own app was being read as 18,936 kWh. First wording was too strict (m08, a clean synthetic meter face, was refused), so "meter face, photo or clear picture" counts. A refused photo now stops the run like a refused typed reading.
- [x] Build step 10 · robustness and live-test hardening (Samira, 5 Dec):
  - **Gemini retry/backoff** (`agent/llm.py::generate`): each round tries every model (separate free quotas); if all are rate-limited (429), busy (5xx) or unreachable, wait 4 s then 12 s and retry before giving up.
  - **Deterministic fallback agent** (`agent/fallback.py`, new): if Gemini still can't be reached (no key, quota, network), the run finishes with the same tools in a fixed order through the same `dispatch`, so the approval gate and the numbers rule still hold. Template messages from tool figures; planned EV kWh read from the note; Approve → log_plan + reminders/schedules, Edit → re-plan with the note's avoid list, Reject → nothing sent. The app shows a yellow "deterministic mode" banner. A missing key now gives a working demo instead of an error. @GhaziAldweik please review.
  - **Open-Meteo:** one retry on network error / 5xx, then the same calendar days from `data/weather_amman.csv` (12 months of observed Amman weather), labelled "stored Amman history". Only if that fails too is the weather adjustment dropped (factor 1.0).
  - **Edit wording:** "heater" = room heater, "water heater" = water heater, "any / all / both heaters" = both (Samira's rule).
  - **Inputs:** a photo that isn't a meter (`source_kind: other`) is refused with "doesn't look like an electricity meter"; a usage already over 600 is flagged `already_over_600` and said plainly (support lost, cuts still save 200 fils/kWh); well under 600 stops after the forecast with no plan; jumps over 150 kWh/day refused, 60–150 stored with a warning.
  - `tests/test_stress.py` (19 cases: under/over 600, huge jumps, odd typed readings incl. Arabic digits, blank note, blurry / non-meter / low-confidence photos, fallback approve / edit / reject, 429 backoff).
- Live re-check of 99217f6: picker, weather for a new household, stop on failed reading, clearing old results all PASS. **Edit still failed live**: Gemini answered "Done." without re-planning. Fixed like Approve: after an Edit the loop switches Gemini to mode ANY limited to the planning tools until a new `propose_plan` succeeds (nudge if it only talks; released if no plans remain). Test: `test_edit_forces_a_new_plan_even_if_model_only_talks`. A lower reading on the same day as a stored one now says "lower", not "already a reading".
- App click-through on Samira's PC (34db6cc, real Gemini): DEMO-1 approve → 2 ntfy reminders + QR + PDF matching the card exactly; Reject sends nothing; lower reading and letters refused clearly. Fixed what it found:
  - **Edit now honoured in code:** "don't touch the heater" still produced a heater action. `core/options.py::kinds_to_avoid` reads the edit note (needs a "don't / leave / keep / no…" word; word-boundary matching, "water heater" before "heater"), `Agent.resume` adds those kinds to the protected list for this run and drops the stale options, and `find_plan_options` takes an `avoid` list too.
  - **Failed reading stops the run:** if `record_reading` refuses (e.g. lower reading on the same day), `get_cycle_usage` now refuses with STOP, so no plan is built from old data.
  - **Weather for a new cycle:** request capped at 16 days ahead (Open-Meteo's limit); it was failing with HTTP 400 for a 31-day range.
  - App: the household picker no longer jumps back to DEMO-1 after a new-household run; old results clear when another household is picked; readings over 60 kWh/day are stored with a warning (over 150 still refused).
  - Prompt: say plainly when a plan doesn't get under 600; never continue after a failed reading.
- [x] Build step 8 · `app.py` judge UI (Samira asked 5 Dec): household picker (DEMO-1, HH-01…50, or **➕ New household** for the judges' unseen input: name, people, EV, cycle start day, start reading, protected items), typed reading or meter photo + optional household note, every tool call shown with the calculation behind it (e.g. `516 + 20.64 × 5 × 0.826 + 20 = 621.2 kWh`), approval card with Approve / Edit (needs a note) / Reject. Approve → real ntfy push, topic link + QR code (`segno`), and the PDF download button. Quota errors explain "wait a minute". @Thrictical this is your folder, please review.
- [x] Build step 9 · `reports/report.py::build_report(conn, plan_id)`: end-of-cycle PDF (fpdf2) only for an **approved** plan: without/with plan kWh and JD, JD saved (after public-station cost), real kWh cut and kg CO2, the forecast formula with its values, the approved actions, the decision (who / when), every action done after approval with delivery status, tariff table, sources. Marked "projected" until a reading at/after the cycle end exists. All figures recomputed by `core/` from the stored plan, never from model text. Saved in the `reports` table. Tests: `tests/test_report.py`, plus a full app click-through test with a scripted model (`tests/test_app.py`).
- **Approved plans are now carried out by code, not left to the model.** Live run at a5896ad: after "approve", gemini-3.1-flash-lite only *wrote* "1. log the plan 2. send reminders…" and called nothing, so no reminders went out. `agent/loop.py` now switches Gemini to function-calling mode ANY (only log_plan / send_reminder / schedule_device allowed) right after an approval, until log_plan and at least one reminder/schedule have really run; if a model still answers with text it gets nudged (max 2). Rejected / edited plans are never forced. Tests in `tests/test_agent.py`. @GhaziAldweik please review.
- Numbers check relaxed: tariff constants (300 / 600 kWh limits, rates, support, emission factor) count as backed figures; that run refused "600".
- Free-tier quota: a 429 on one model now falls back to the next model (each has its own per-minute quota) before showing "wait a minute". Lesson for the video and judge session: don't fire many runs back to back.
- **DEMO-1 live re-run (818d372) tells the right story:** 182 tests pass on Samira's PC (5/5 live). Agent passed the note's 20 kWh charge as `planned_ev_kwh` → forecast 621 kWh (611–632), JD 6.24 above staying at 600 → plan 1: one public-station charge before 2 pm + switch-off reminders → 596 kWh, saves JD 4.53, 2.0 kg CO2 → approved → log_plan + 2 real ntfy reminders (28 Nov 05:00 car; daily 19:00 lights).
- **Hard rule 5 now enforced in code, not only in the prompt:** that run's Gemini message said "597 kWh" where the tool said 596. `tools/registry.py::unsupported_numbers` now checks every number in the `propose_plan` message and in `send_reminder` text against all figures any tool returned this run (honest rounding allowed; times, dates and small counts ignored). If a number isn't backed by a tool, the tool refuses and tells the model to copy figures exactly, so it retries. Tests: `tests/test_numbers_rule.py`. @GhaziAldweik this is in your folder, please review.
- **First live run on Samira's PC (commit 63b0e66, real Gemini key): it works end to end.** `pytest`: 179 passed incl. all 5 live tests (real Gemini, Open-Meteo, ntfy). The key is served by **gemini-3.1-flash-lite** (2.5-flash isn't offered to it; the fallback handled that automatically). `python cli.py --fresh`: the agent called get_household → get_cycle_usage → get_weather → forecast_end_of_cycle → find_plan_options → propose_plan by itself, stopped for approval, then log_plan + send_reminder; the reminder really arrived on ntfy.sh. **Meter reader accuracy: 12 / 12 photos read exactly, 0 wrong.**
- Fix after the live run: real late-November weather was milder (weather factor 0.826), and the household's planned 20 kWh car charge on 28 Nov was never told to the agent, so the forecast came out at 601 and the plan was only "switch off lights". Added a **household note** (`cli.py --note`, text box in `app.py`; DEMO-1 default: "We plan to charge the car at home on 28 Nov, about 20 kWh"), told the agent in the prompt to pass it as `planned_ev_kwh`, and let `core/options.py` offer moving that planned charge to a public station. With the real weather DEMO-1 now forecasts ≈ 621 kWh → plan: that charge at a public station before 2 pm + switch-off reminders → ≈ 597 kWh, saves ≈ JD 4.5. (Numbers differ slightly from the CLAUDE.md story because the weather is real.) Also: `cli.py` now ignores the invisible BOM that PowerShell adds to piped input, and says so when input closes.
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
- [x] Build step 6 · `tools/meter_reader.py::read_meter` (Gemini vision, JSON-schema answer checked in code: digits only, Arabic-Indic digits converted, low confidence → asks the household to confirm, unreadable → asks for a new photo or the typed number; the photo is deleted after reading). New agent tool `read_meter_photo` (only reads photos the household actually sent) and `python cli.py --photo <file>`. Test set: `data/make_meter_photos.py` → 12 synthetic meter images + `labels.csv` (easy / medium tilt-glare-blur / hard heavy blur). Accuracy with real Gemini: 12 / 12 exact (`python data/check_meter_reader.py`).
- [x] Build step 7 · MVP: DEMO-1 runs end to end in the terminal with the real model (5 Dec):
  - `tools/registry.py`: 11 tools (get_household, record_reading, get_cycle_usage, get_weather, forecast_end_of_cycle, price_kwh, find_plan_options, propose_plan, send_reminder, schedule_device, log_plan). Every number comes from `core/`. `dispatch` never raises.
  - `agent/loop.py`: manual tool loop (now on Gemini). Stops with `awaiting_approval` when the model calls `propose_plan`; `Agent.resume(plan_id, decision)` continues only after the channel recorded the decision with `db.decide_plan`.
  - Gate enforced twice: action tools refuse while a plan is pending, and `db.require_approved_plan` refuses any id that isn't `approved` (tested with a scripted model that tries to send a reminder after a Reject).
  - `agent/prompts.py`: system prompt (goal, steps, limits, protected items, no numbers from the model, no CO2 for moved EV charging).
  - `cli.py`: `python cli.py [--household DEMO-1] [--reading 18936] [--as-of 2026-11-26] [--fresh]`. Approval is a real terminal prompt (a / e / r).
  - `channels/ntfy.py`: real push reminders via ntfy.sh, a random topic per household (or `NTFY_TOPIC` in `.env`); the link is printed so a judge can watch reminders arrive.
  - `tools/weather.py::get_range`: live Open-Meteo for a whole billing cycle (observed days + forecast in one call), so the DEMO-1 date (26 Nov) works with real weather.
- [~] Build step 8 · `app.py` Streamlit judge UI (first version): pick a household (DEMO-1 default), optional typed reading or photo upload, "Run the agent", every tool call shown as a step, approval card with forecast / JD at risk / plan / JD and CO2 saved and Approve / Edit / Reject buttons, then the ntfy link where the reminders arrived. Each browser session gets its own copy of the seeded DB. Reads `GEMINI_API_KEY` from `.env` or Streamlit secrets. Smoke test `tests/test_app.py`. **Not yet clicked through with the real model.** Report download comes with step 9.
- Emission factor source fixed in `data/tariffs.json`: Ember 2020 (≈435 g CO2e/kWh, as cited in our Phase 1 proposal).
- pytest: 228 passed, 5 skipped here (the 5 live tests run on Samira's PC).

## In progress
- Live re-run of DEMO-1 to confirm approved plans now send real reminders every time.

## Next 3 steps
1. Click through `streamlit run app.py` on Samira's PC with the real model, incl. a new household.
2. Add 2–3 real meter photos with serials blurred to the accuracy set.
3. Video (< 10 min, real screen recording of the live app, approval point visible), then submit all 6 components on robocraft.ras-ju.com (target Mon 14 Dec).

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
- Submission component 2: the repo is private, so the committee needs read access. Ask the organisers which GitHub account(s) to add, or share a read-only invite when submitting.
- @Mohd13vip Forecast early in a cycle: a new household 4 days in (Dec 1–4 mild, next 16 days colder) hits the 1.4 weather clamp, so 90 kWh in 4 days → 940 kWh forecast. Should the weather factor be damped when fewer than ~7 days have passed (e.g. blend toward 1.0)? Judges' live test on 16–17 Dec will be mid-cycle, so less affected.
- @GhaziAldweik **Demo dates:** DEMO-1 lives in Nov 2026 ("today" = 26 Nov), but judges run it on 14–17 Dec, when live Open-Meteo returns December weather. Options: (a) demo runs "as of 26 Nov" and the weather tool asks Open-Meteo for those past dates (the forecast API serves recent past days), or (b) re-date DEMO-1 to the current cycle when the DB is seeded. Your call for the agent loop; (b) feels more "live".
- @GhaziAldweik Phase 1 proposal says Telegram. The guide bans changing problem/track without written approval; a channel change probably isn't that, but a one-line email to ieeerasjadara@gmail.com removes the risk. Will you send it?
- WhatsApp is now optional (video only): does anyone want to set up the Meta test number, or do we skip it?
- Tariff sources are press reports (Jordan Times 2022, Jordan News 2024). An EMRC official page would be stronger for the data statement if anyone has one.
