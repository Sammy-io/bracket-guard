<div class="folio">EMERALD ENERGY &nbsp; / &nbsp; ROBOCRAFT 2.0.0 &nbsp; / &nbsp; ENERGY <span>TECHNICAL DESCRIPTION &nbsp; 1 / 2</span></div>

# Bracket Guard

**A Jordanian household can see the cost of crossing 600 kWh before the bill arrives.** The agent projects usage, compares changes to the household routine and waits for a decision before sending reminders.

[Public demo](https://emerald-bracket-guard.streamlit.app/) &nbsp; · &nbsp; [Private repository](https://github.com/SamiraSaif07/bracket-guard) &nbsp; · &nbsp; [Data sources](https://github.com/SamiraSaif07/bracket-guard/blob/main/data/README.md)

## How a reading becomes a decision

1. **Set the goal.** In Streamlit or the CLI, pick a fictional household, enter a meter reading and specify appliances to protect. Gemini can extract readings from a meter image or voice note. SQLite stores validated readings and rejects reversals, conflicting values and implausible jumps.
2. **Choose tools at runtime.** Gemini receives the household goal and available tool schemas. The Python loop dispatches calls, feeds results back to the model and stops at a proposal, completion or the step limit. The model can ask for weather, estimate the car’s share, compare feasible changes or stop early for a home on track.
3. **Calculate in Python.** The core module computes usage, charges, scenario savings and emissions. The proposal and reminder tools check numeric claims against tool results and constants. This helps catch invented figures but cannot verify the meaning of every sentence.
4. **Request approval.** The card shows the forecast and range, cost, actions, projected use, savings and CO2. The app stores a proposed plan and pauses. **Edit** asks for changes and a new proposal. **Reject** ends the case without action. **Approve** records who decided and when. Action tools verify the active plan and its SQLite approval. Changing inputs clears the card.
5. **Verify the effect.** After approval the agent logs the plan and can post reminders to ntfy.sh. The household can inspect the topic via a link or QR code. The PDF report shows projected savings and action delivery status. A schedule is a notification, with no connected appliance control.

## Tools and model choice

| Component | Role in the prototype |
|---|---|
| Gemini via google-genai | Function calling, vision, voice and bilingual language in one API. We recommend Gemini 3.1 Flash-Lite for cost. Model order depends on configuration and availability. |
| Open-Meteo | Requests daily temperatures for Amman by date. Historical demos replay the weather for the case dates. Stored temperatures provide a backup. |
| Streamlit, Altair and SQLite | English and Arabic interface, charts, session database, plan state and decision log. |
| ntfy.sh, segno and fpdf2 | External notifications, QR codes and a downloadable English report. |

**Data.** The team generated the homes and meter images. Public inputs include [EMRC tariffs](https://www.emrc.gov.jo/EBV4.0/Root_Storage/AR/0b8fa8c2-f40e-408e-a2cc-00f901e725d7_TarrifGuide.pdf), [Amman weather](https://open-meteo.com/) and a historical grid average of 0.435 kg CO2 per kWh. No real household records are included.

**Fallback behavior.** Without a working Gemini connection, a visible banner flags a fixed sequence with template messages. Typed readings still work. The fallback cannot demonstrate autonomous model decisions. If a push fails, the report records the failure.

<div class="folio next">BRACKET GUARD &nbsp; / &nbsp; CALCULATIONS AND EVIDENCE <span>TECHNICAL DESCRIPTION &nbsp; 2 / 2</span></div>

# What the household saves

## Why one extra kWh can cost JD 2.20

For eligible homes, the first 300 kWh cost 50 fils each, the next 300 cost 100 and only the excess costs 200. Monthly support is JD 2.50 at 51–200 kWh and JD 2 at 201–600. At **600 kWh** the model gives JD 15 + 30 − 2 = **JD&nbsp;43**. At **601** the credit disappears and the bill reaches **JD 45.20**. The estimate covers energy and support only.

## DEMO-1 · 26 November 2026

| Calculation | Projected result |
|---|---|
| Meter and forecast | 18,936 − 18,420 = 516 kWh in 25 days. With five days left and an extra EV charge, 516 + 20.64 × 5 × 0.826 + 20 = **621.2 kWh**. |
| Car on the shared meter | Estimated EV use is 4.67 × 30 + 20 = 160.1 kWh. Its incremental cost is JD 49.24 − JD 29.11 = **JD 20.13**, including the lost credit. |
| Lowest discomfort | Move 20 kWh to a station and reduce idle use by about 4.7 kWh. At **596.5 kWh**, savings are JD 49.24 − 42.65 − 2.06 = **JD 4.53** before station service fees. Only the idle reduction avoids CO2, about 2.0 kg. |

The planner prices combinations together and excludes protected actions. Among plans at or below 600 it minimizes discomfort points, then favors greater savings. A more disruptive combination saves **JD 5.59** in this case. If the target is unreachable, it shows the lowest achievable consumption among the candidates.

## Forecast quality and limits

The multiplier compares future and elapsed mean daily heating and cooling degree-days, with bases of 18 °C and 24 °C. Floor each mean at one, clamp the ratio to 0.7–1.4 and blend from neutral to full strength over 14 elapsed days. Missing weather gives 1. The ±10% range on remaining use is illustrative.

**Synthetic replay.** We tested 600 household-months, excluding DEMO-1, with up to 16 days of observed future temperatures. Day-10 mean absolute percentage error was 12.18% originally, 8.18% with the gradual adjustment and 7.44% without weather. These models misclassified 37, 22 and 33 crossings respectively. An experimental dashboard comparison adjusts heating and cooling alone. With prior appliance shares, error reached 4.37% with 16 incorrect classifications.

**Limitations.** The main plan still adjusts all regular usage. Appliance shares and savings are estimates. We have no utility connection, verified meter separation, real-home trial or delayed push scheduler. Use fictional data only. Gemini receives supplied inputs and anyone with the ntfy topic link can view messages.

## Monthly operating cost

Free-tier demo within quota. At [Gemini 3.1 Flash-Lite rates](https://ai.google.dev/gemini-api/docs/pricing), 300,000 input and 10,000 output text tokens per home cost **$0.09/month** (about JD 0.06). For 100 homes that is $9, plus an estimated $0–18 for hosting and notifications. Extra media, retries and model changes affect actual costs.
