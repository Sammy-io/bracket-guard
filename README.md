# Bracket Guard ⚡ — keep a Jordanian home under 600 kWh

**Live app: https://emerald-bracket-guard.streamlit.app/** (no sign-in, nothing to install)

Team Emerald Energy · RoboCraft 2.0.0, Phase 2 · Energy track

Households on Jordan's subsidized electricity tariff pay 50 / 100 / 200 fils per kWh at 300 / 600 kWh and
lose their JD 2 monthly support above 600 kWh. Bracket Guard is an AI agent that takes a meter reading
(typed or a photo), forecasts the end of the billing month with live Amman weather, prices it on the real
tariff and, if the home will cross 600 kWh, proposes the plan that changes least at home while staying under, and shows what it saves. **Nothing happens until
the head of household presses Approve**; then it sends real reminders (ntfy.sh push) and produces an
end-of-cycle PDF report (kWh, JD and kg CO2 saved).

## Try this first: DEMO-1 (2 minutes, in the live app)
1. Open the live app. The household list already shows **DEMO-1** (fictional: 4 people, BYD Dolphin charged
   at home; bills Jul 680, Aug 711, Sep 625, Oct 611 kWh). "Today" is 26 Nov 2026. The meter read 18,420 on
   1 Nov and 18,936 on 26 Nov. The note says they plan a 20 kWh car charge on 28 Nov.
2. Press **Run the agent**. Watch each step with its calculation: 516 kWh used in 25 days → live weather for
   Amman → forecast ≈ **621 kWh** (JD ≈ 49.24, about JD 6.24 more than at 600) → plans priced on the tariff.
3. The **approval card** shows the proposed plan: charge the car once at a public station before 2 pm (off-peak,
   103 fils/kWh) plus switch-off reminders → ≈ **596 kWh**, saves ≈ **JD 4.53** and 2 kg CO2.
   (Exact figures move a little with the real weather.)
4. Press **Approve**. The plan is logged, reminders are pushed live to an ntfy.sh link (open it or scan the QR
   code with your phone), and **Download end-of-cycle PDF report** appears.
5. Try **Edit** (e.g. "don't touch the heater") or **Reject** (nothing is sent) on another run.
6. Open the **📊 Dashboard** tab: this cycle's kWh against the 300 and 600 kWh lines (measured, forecast with its
   range, and with the plan), the bill and kWh before vs after the plan, 12 months of history, and the
   **car's share of the meter**: for DEMO-1 the car is about a quarter of the kWh but about 40% of the bill,
   because its kWh land in the 200-fils block and cost the JD 2 support. This share is an *estimate* from the
   household's charging profile (one house meter can't separate the car), shown with its formula.
7. At the bottom of the Dashboard, the **What if…?** simulator: move the sliders (car kWh charged at a public
   station off-peak, water-heater hours less, heater/AC milder by °C, coming weather warmer/colder) and the
   end-of-cycle kWh, the exact bracket bill, JD saved, kg CO2 avoided and a "stays under 600 kWh / keeps the
   JD 2 support" badge update instantly. Pure `core/` math, no AI call, in English and Arabic. For DEMO-1
   before running the agent (no weather): 619.2 kWh, JD 48.84, over 600; car slider to 20 kWh → 599.2 kWh,
   under 600 (JD 42.92), saves JD 3.86 after JD 2.06 of station charging.

## العربية and voice notes
Choose **العربية** at the top of the sidebar: the whole app switches to Jordanian Arabic with a right-to-left
layout (buttons **موافقة / تعديل / رفض**), and the agent writes its messages and reminders in Arabic. Under the
reading you can also **record a voice note** (e.g. «العداد 18936، وبدنا نشحن السيارة 20 كيلو»): Gemini turns it
into a reading and/or a note, and the number then goes through exactly the same checks as a typed reading.
Every number is still computed in `core/`; the numbers check also reads Arabic-Indic digits. The PDF report
stays in English.

## Your own case (unseen input)
Pick **➕ New household** at the bottom of the list: name, people, electric car yes/no, billing-cycle start
day, the meter reading at the start of the cycle, anything never to touch; then today's reading or a meter
photo, and an optional note. Example: 5 people, EV yes, start 12000 on 1 Dec, today 5 Dec reading 12090.

## Sample inputs
| Input | Household | What happens |
|---|---|---|
| (nothing) + default note | DEMO-1 | Main case above: plan, approval, reminders, PDF |
| reading `12030`, start 12000 on the 1st, today the 5th | New household | "On track" (~255 kWh): stops, no plan, no cuts |
| reading `12090`, 5 people, EV | New household | Plan over 600; try Edit "don't touch the heater" |
| start 12000 on 6 Nov (cycle day 6), reading `12640` on 5 Dec, EV | New household | Already past 600: says so plainly, plan to limit the bill |
| photo `data/meter_photos/m01.png` (true 4,821) … `m10.png` | Any | Gemini vision reads the kWh register (12/12 exact in our test) |
| `abc12`, `-5`, `١٢٣٤٥` (Arabic digits are accepted) | Any | Clear message, no crash |
| Voice note «العداد 18936» (Arabic UI) | DEMO-1 | Same plan as the typed reading, messages in Arabic |
| Voice note with no number, or a mumble | Any | Asks to record again or type it; no plan from old data |
| `99999` | New household | Refused: not a realistic daily use; no plan from old data |
| A reading lower than the last one | Any | Refused: meters only go up |
| A photo that is not a meter (screenshot, poster, blank) | Any | "Doesn't look like an electricity meter"; asks for a photo or the typed number |
| Edit with "don't touch any heater" | After a plan | New plan without room heater and water heater changes |

## Run it locally
Requirements: Git, Python 3.11+ (tested on 3.12 and 3.13), internet, about 450 MB of free space (the install takes
about 2 minutes). A free Gemini API key is needed for the AI agent, meter photos and voice notes; without one the
app still runs in deterministic mode (yellow banner). While the repository is private, `git clone` asks you to
sign in with a GitHub account that has access.
```
git clone https://github.com/SamiraSaif07/bracket-guard.git
cd bracket-guard
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
```
Use PowerShell on Windows. If it says running scripts is disabled, run `Set-ExecutionPolicy -Scope Process RemoteSigned`
first (it applies to that window only) and activate again. In Command Prompt, leave out the `# ...` comments.

Put your key in `.env`: `GEMINI_API_KEY=...` (free at https://aistudio.google.com/apikey). Optional:
`GEMINI_MODEL=gemini-3.1-flash-lite`. Never commit `.env`.

```
streamlit run app.py              # the web app: then open http://localhost:8501 yourself (Ctrl+C stops it)
python cli.py --fresh             # the same agent in the terminal: DEMO-1, approve with a / e / r
python cli.py --household HH-07   # any of the 50 synthetic households
python cli.py --photo data/meter_photos/m03.png   # needs the Gemini key
python cli.py --audio note.wav --lang ar   # needs the key and your own recording (WAV/MP3/M4A/OGG)
pytest                            # about 1 minute; without a Gemini key expect 309 passed, 2 skipped
pytest -m "not live"              # only the 306 offline tests (no calls to Gemini, Open-Meteo or ntfy)
```
The database (SQLite) is built automatically from `data/households.csv` on first start.

## If something is down during a live test
- **Gemini rate limit** (free tier): it tries the other free models, then waits and retries automatically.
- **Gemini unreachable or no key**: the app finishes in **deterministic mode** (yellow banner): same tools,
  same numbers, same approval gate, template messages. The demo never stops.
- **Open-Meteo unreachable**: the forecast uses the same days from stored Amman weather history.
- **ntfy.sh unreachable**: the plan is still logged; the app says the reminders could not be delivered.
- The free Gemini tier allows a few runs a minute: if many people use the app at once, wait a minute.

## Where things are
| Part | Files |
|---|---|
| Web app (judge UI, approval card, PDF download) | `app.py` |
| Agent loop, prompt, Gemini client, offline fallback | `agent/loop.py`, `agent/prompts.py`, `agent/llm.py`, `agent/fallback.py` |
| Tools the agent calls (+ approval gate, numbers check) | `tools/registry.py`, `tools/weather.py`, `tools/meter_reader.py` |
| Pricing, forecast, plan options, SQLite | `core/tariffs.py`, `core/forecast.py`, `core/options.py`, `core/db.py` |
| Car's share of the meter, dashboard data | `core/ev_share.py`, `core/history.py` |
| Reminders, PDF | `channels/ntfy.py`, `reports/report.py` |
| Data and its sources | `data/` and **[data/README.md](data/README.md)** |
| Technical description (≤ 2 pages) | [docs/technical-description.pdf](docs/technical-description.pdf) |
| Deploying your own copy | [docs/deploy.md](docs/deploy.md) |

All households are synthetic. No real personal data is used anywhere.
