# Phase 2 video script (component 6)

**Rules:** under 10 minutes · a **real screen recording** · one full case from input to action · the **approval point clearly visible**.
**Target length:** 6–7 minutes. **Owner:** Momen (records and edits); every member speaks for their own part.
**Language:** English, simple sentences. Arabic subtitles are optional.

## Before recording

Make sure the recording matches the version the committee will open. Use fictional inputs and a fresh topic. Verify the model is active and the weather step used the API. Show the real result on screen even when it differs from the example below. Avoid a fallback-only recording, and verify the actual notification arrives before claiming delivery.

- Use the **live app**: https://emerald-bracket-guard.streamlit.app/. Open it once a few minutes before, because the first load takes about 10 s.
- Do **one practice run** of DEMO-1, then wait 2 minutes before recording (Gemini free tier allows a few runs a minute).
- Computer: screen recorder at 1080p (Windows: Xbox Game Bar `Win+Alt+R`, or OBS). Browser zoom 110–125% so numbers are readable. Close other tabs and notifications.
- Phone: have the **ntfy** app installed (or just a browser), and the phone's screen recorder ready. Samsung: swipe down → Screen recorder.
- Quiet room, one person per section, mic close.

## Scenes

| # | Time | Speaker | On screen | Say (roughly) |
|---|---|---|---|---|
| 1 | 0:00–0:35 | Ghazi | App home page | "In Jordan, homes pay 50, 100 or 200 fils per kWh, and above 600 kWh they also lose a JD 2 support. Families only find out when the bill comes. Bracket Guard is an AI agent that warns them mid-month and helps them stay under 600, but only with their approval." |
| 2 | 0:35–1:05 | Ghazi | Sidebar: DEMO-1 selected, reading + note | "This is DEMO-1, a fictional household with an electric car. Today is 26 November. The meter read 18,420 on the 1st and 18,936 today, and they plan to charge the car at home on the 28th." |
| 3 | 1:05–2:35 | Mohamad | Press **Run the agent**, scroll the steps slowly | "The agent decides which tool to call next. It reads usage: 516 kWh in 25 days. It requests Amman temperatures from Open-Meteo for this historical case. Our forecast code gives about 621 kWh, which costs about JD 6 more than staying at 600. Then it prices plan options on the real tariff. Every number you see comes from our code, not from the AI." Point at the calculation lines. |
| 4 | 2:35–3:35 | Ghazi | **Approval card** (hold 5+ seconds, zoom if needed) | "Here the agent stops. This is the human approval point. It shows the forecast, the extra cost, the plan (charge the car once at a public station before 2 pm, plus switch-off reminders), and the result: 596.5 kWh, saving about JD 4.53 before station fees. We prefer the least disruptive plan that works. No reminder goes out until the head of household approves. This gate is enforced in code: action tools refuse without an approved plan in the database." |
| 5 | 3:35–4:35 | Momen | Press **Approve** → reminder link + QR → **cut to the phone recording** showing the notification arriving → back to the app → **Download PDF** → show the PDF | "After approval, the plan is logged and reminders are posted with the intended times in the text. Here they arrive on a phone. The report shows projected savings in kWh, dinars and CO2, the actions taken and who approved the plan." |
| 6 | 4:35–5:15 | Momen | New run of DEMO-1 → **Edit**: "Don’t move the car" → new plan; then **Reject** → "Nothing was sent" | "The family wants to keep charging at home. Here is the revised plan without moving the car. Rejecting this new plan sends no further reminders." |
| 7 | 5:15–6:05 | Samira | **➕ New household** (e.g. 5 people, EV, start 12000 on 1 Dec, set Today to 5 Dec, reading 12090) → run; then type `abc12` → clear message; reset to DEMO-1, leave typed input blank and upload `data/meter_photos/demo1_18936.png` → reading extracted | "Judges can try any home. Here's a new household the system has never seen. This invalid input gets a clear error, and the agent can also read a meter photo with vision. A model outage leaves typed fallback available. Stored weather covers weather outages." |
| 8 | 6:05–6:45 | Ghazi | Technical description PDF, or a simple slide: 4 agent conditions ticked + cost line | "So it takes a goal and plans its own steps, calls real external tools, takes real actions, and always asks for human approval. Our example text workload costs about JD 0.06 per home each month, before hosting, retries or media. This plan projects JD 4.53 in savings before station fees." |
| 9 | 6:45–7:00 | All | Team slide (names + majors, optional) | "Team Emerald Energy. Thank you." |

## Must be visible (checklist for the editor)
- [ ] The URL of the live app at least once
- [ ] The agent's step-by-step tool calls with numbers
- [ ] The approval card held on screen for 5+ seconds, with Approve / Edit / Reject buttons
- [ ] Approve → a real notification arriving on the phone
- [ ] The PDF report
- [ ] One unseen input and one bad input handled
- [ ] Under 10 minutes total; no API keys or `.env` on screen

## Upload
Upload as **unlisted on YouTube** or to Google Drive with "anyone with the link can view", then test the link in a private window. Put the link in the submission form and in the README.
