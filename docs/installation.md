# NutriScan AI — Installation Guide

The complete, maintained setup instructions live in **[setup.md](setup.md)**. It
covers Windows prerequisites, `.env`, Supabase schema/RLS, OAuth and JWT
verification, NVIDIA NIM, the web/PWA app, Android builds, Render deployment,
tests and troubleshooting.

This page is the quick install reference.

---

## 1. One-command local setup (`first_run.bat`)

From the project root on Windows, run `first_run.bat`. It creates
`backend/.env` from `backend/.env.example` with **demo mode enabled for local
use** (`ALLOW_DEMO_MODE=true`), installs backend dependencies if needed, and
then performs the selected action:

| Invocation | What it does |
| --- | --- |
| `first_run.bat` (no argument) | **Default:** set up, start the Flask server, then open <http://localhost:5000> |
| `first_run.bat tests` | Set up if needed, then run the backend pytest suite |
| `first_run.bat android` | Set up if needed, then build the Android debug APK. Requires **JDK 17 or 21** and the **Android SDK** (platform 35) |

**Exit codes:** `0` means success. A non-zero exit code means the selected step
failed — for example a missing JDK/Android SDK for `android`, a failed
dependency install, or failing tests. The console output above the final line
names the failing step. Re-running is safe: an existing `.env` and the local
`backend/nutriscan.db` are preserved.

Production validation **forbids** `ALLOW_DEMO_MODE=true`; the template only
enables it for local development.

---

## 2. Manual quick start

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# set ALLOW_DEMO_MODE=true in .env
python run.py
```

Then open <http://localhost:5000> and choose the demo login. No NVIDIA or
Supabase credentials are required for a rule-based local demo. The demo account
is `demo@nutriscan.local` with fixed UUID
`00000000-0000-0000-0000-0000000000d0`; local SQLite/in-memory storage
auto-seeds sample scans for it on first run when demo mode is on.

---

## 3. Local API keys

Edit **`backend/.env`** (created from `backend/.env.example`) and follow
**[../CONFIGURE_API_KEYS.md](../CONFIGURE_API_KEYS.md)** for exactly which key
goes in which variable. Never commit `.env` and never put real keys in docs,
issues or screenshots. The demo account needs no keys at all.

---

## 4. Android app

`first_run.bat android` (or `cd android; .\gradlew.bat assembleDebug`) builds
the debug APK. It requires **JDK 17 or 21** and the **Android SDK** with platform
35. The debug app expects the backend at `http://10.0.2.2:5000` on the emulator.

**WebView sign-in limitation:** Google OAuth is reliable in the system browser
and on desktop, but not inside the Android WebView shell. In the app, use
**demo mode** or an **email magic link**; when the shell detects a Supabase
OAuth navigation it shows a message and hands the flow to the system browser
instead of pretending the embedded flow works.

---

## 5. Rate limiting

API requests are limited per host (`RATE_LIMIT_PER_MINUTE`, default 60). The
sliding-window counters are shared across Gunicorn workers through a small
local SQLite store by default, so a multi-worker single-instance deployment
enforces one shared limit. It remains **per host** and per instance; add a
shared Redis store for multiple instances.
