# Deploy Bracket Guard on Streamlit Community Cloud (build step 11)

Checked 5 Dec 2026: a fresh Python 3.12 environment installs `requirements.txt` with no system
packages (no `packages.txt` needed: fpdf2, segno and google-genai are pure Python / wheels), builds the
SQLite database from the committed CSVs on first start, and runs DEMO-1 to the PDF download.

1. Go to https://share.streamlit.io and sign in with the GitHub account **SamiraSaif07** (the repo owner;
   deploying needs admin rights on the repo). Allow access to private repositories if GitHub asks.
2. Click **Create app** (top right) → **Yup, I have an app**.
3. Repository `SamiraSaif07/bracket-guard`, branch `main`, main file path `app.py`.
4. **App URL**: choose a short subdomain, e.g. `bracket-guard` → `https://bracket-guard.streamlit.app`.
5. Click **Advanced settings**:
   - **Python version**: 3.12.
   - **Secrets**: paste (with your real key between the quotes):
     ```toml
     GEMINI_API_KEY = "your-key-here"
     GEMINI_MODEL = "gemini-3.1-flash-lite"
     ```
     `GEMINI_MODEL` skips models your key can't use. Optional: `NTFY_TOPIC = "bracket-guard-demo"` to send
     every reminder to one fixed channel (otherwise each household gets its own random topic).
   - **Save**.
6. Click **Deploy** and wait for the first build (a few minutes).
7. **Make it public** (an app from a private repo starts private): on the app, **⋮ / Settings → Sharing →
   "This app is public and searchable"** → Save. Check the link in a private/incognito window.
8. Apps sleep after a while without visitors: open the link yourself shortly before the judges do.

To change the key later: app **Settings → Secrets**, edit, Save (the app restarts).
Never put the key in the repo; `.env` and `.streamlit/secrets.toml` are gitignored.
