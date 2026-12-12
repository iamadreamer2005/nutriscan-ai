# NutriScan AI — Complete Setup Guide

This guide sets up the **web app**, **Flask API**, **Supabase database/auth**,
**NVIDIA NIM** commentary and the **Android shell**. The app must start and score
products **without** an NVIDIA key; AI commentary is the only feature that needs
it.

> NutriScan AI is educational. It is not medical advice, not official Nutri-Score
> and not certified by FSSAI, ICMR-NIN or WHO.

---

## 1. Prerequisites

| Requirement | Notes |
| --- | --- |
| Python 3.11+ | Tested with the project virtualenv on Windows. `python --version` |
| Internet access | For Open Food Facts (product data) and optionally NVIDIA |
| Supabase account | Production auth + PostgreSQL; optional for a local demo |
| NVIDIA API key | Optional. From <https://build.nvidia.com> |
| Android Studio | Optional, for the Android app. JDK 17/21, SDK 35 |
| Node.js | Optional. Only used for `node --check` JS syntax checks; no build step |

Get the code into a folder, then open a PowerShell window at the project root
(the folder containing `backend/`, `web/` and `android/`).

---

## 2. Run locally on Windows (no external accounts)

> **Shortcut:** `first_run.bat` in the project root creates `backend/.env` from
> `backend/.env.example` with `ALLOW_DEMO_MODE=true`, installs dependencies and
> starts the server. Use `first_run.bat tests` or `first_run.bat android`
> (JDK 17/21 + Android SDK) for the other modes. Exit code `0` means success.
> See [installation.md](installation.md).

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `backend\.env` and set at least:

```ini
FLASK_DEBUG=true
ALLOW_DEMO_MODE=true
DATABASE_URL=sqlite:///nutriscan.db
NVIDIA_API_KEY=
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
SUPABASE_JWT_SECRET=
```

Then start the server:

```powershell
python run.py
```

Open <http://localhost:5000>. Choose **Try the demo** on the login page. The demo
account is clearly labelled and all data it creates is marked as sample data.
Its fixed identity is `demo@nutriscan.local` / UUID
`00000000-0000-0000-0000-0000000000d0`; local SQLite/in-memory storage
auto-seeds sample scans for it on first run when demo mode is on.

Local API keys belong in `backend/.env`; see
**[../CONFIGURE_API_KEYS.md](../CONFIGURE_API_KEYS.md)** for which key goes where.
Never commit `.env` or paste real keys into docs.

What happens with this minimal setup:

* A local SQLAlchemy/SQLite database (`backend/nutriscan.db`) stores profiles,
  scans and the product cache, so history survives restarts. Set
  `DATABASE_URL=memory` for a throwaway in-memory run.
* Product lookup uses the real Open Food Facts API.
* Scoring is deterministic and labelled **rule-based**. No AI request is made.
* The web app is installable as a PWA from a Chromium browser and can show
  previously loaded assessments offline.

If PowerShell blocks the activation script:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

To run without activating the venv, use
`.\.venv\Scripts\python.exe run.py`.

---

## 3. Environment variables

Copy `backend/.env.example` to `backend/.env`. Never commit `.env`.

| Variable | Purpose | Default |
| --- | --- | --- |
| `FLASK_SECRET_KEY` | Flask session/signing secret | placeholder |
| `FLASK_DEBUG` | Local debug mode | `false` |
| `HOST`, `PORT` | Local bind address | `0.0.0.0`, `5000` |
| `CORS_ORIGINS` | Comma-separated allowed browser origins | localhost only |
| `DATABASE_URL` | Local SQLAlchemy URL; `memory` disables persistence | `sqlite:///nutriscan.db` |
| `SUPABASE_URL` | Supabase project URL | blank |
| `SUPABASE_ANON_KEY` | Public anon key (safe for browser) | blank |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only key; bypasses RLS | blank |
| `SUPABASE_JWT_SECRET` | Supabase JWT secret used to verify tokens | blank |
| `SUPABASE_JWT_AUDIENCE` | Expected audience | `authenticated` |
| `NVIDIA_API_KEY` | Server-only NIM key | blank |
| `NVIDIA_BASE_URL` | NVIDIA NIM base URL | `https://integrate.api.nvidia.com/v1` |
| `NVIDIA_MODEL` | Shared model for all AI features | `nvidia/nemotron-3-ultra-550b-a55b` |
| `NVIDIA_REASONING_EFFORT` | `low`, `medium` or `high` | `medium` |
| `NVIDIA_TIMEOUT_SECONDS` | Request timeout | `45` |
| `NVIDIA_MAX_TOKENS` | Response cap | `1600` |
| `ALLOW_DEMO_MODE` | Enables the labelled demo login. Defaults to `true` for local development; production validation **refuses** `true`. | `true` (local) |
| `ALLOW_MEMORY_DB` | Fallback when no database is configured | `true` |
| `RATE_LIMIT_PER_MINUTE` | Per-host API limit. Counters are shared across Gunicorn workers through a local SQLite store by default. | `60` |
| `PRODUCT_CACHE_TTL_HOURS` | Server-side product cache TTL. `cached_at` is always written. | `24` |
| `OFF_BASE_URL`, `OFF_USER_AGENT` | Open Food Facts endpoint and identifying user agent | world.openfoodfacts.org |

Storage selection order:

1. **Supabase** if `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are set.
2. **Local SQLAlchemy/SQLite** if `DATABASE_URL` is set and not `memory`.
3. **In-memory** only if `ALLOW_MEMORY_DB=true` and no database is configured.

---

## 4. Supabase: database, RLS and Google sign-in

### 4.1 Create the project

1. Create a project at <https://supabase.com> and note the region.
2. Open **SQL Editor → New query**.
3. Run `database/schema.sql`, then `database/policies.sql`.
4. Optionally run `database/seed_demo.sql` for clearly-labelled sample rows.

This creates `profiles`, `scans` and `products`, enables Row Level Security and
adds owner-only policies. The Flask backend uses the service-role key for its own
writes **and** scopes every query by the verified JWT `sub`, so a policy mistake
does not expose another user's rows.

### 4.2 Google OAuth

1. In Google Cloud Console create an OAuth 2.0 Client ID (Web application).
2. Add authorised redirect URI:
   `https://<project-ref>.supabase.co/auth/v1/callback`
3. In Supabase: **Authentication → Providers → Google**, enable it and paste the
   Client ID and Client Secret.
4. In Supabase: **Authentication → URL Configuration**:
   * Site URL: `http://localhost:5000` for local development.
   * Redirect URLs: `http://localhost:5000/dashboard.html` and your deployed
     `https://<your-service>.onrender.com/dashboard.html`.
5. Google sign-in is initiated with `signInWithOAuth({ provider: "google",
   options: { redirectTo: origin + "/dashboard.html" } })`.

### 4.3 Credentials for Flask

From **Project Settings → API** copy:

* `SUPABASE_URL`
* `SUPABASE_ANON_KEY`
* `SUPABASE_SERVICE_ROLE_KEY` (never expose this to the browser)
* `SUPABASE_JWT_SECRET` from **JWT Settings**, for legacy HS256 projects.
* For projects using asymmetric signing keys, set `SUPABASE_JWKS_URL` (it is
  derived from `SUPABASE_URL` when left blank). The verifier accepts HS256
  secrets **and** asymmetric `RS256`/`ES256`/`EdDSA` tokens via JWKS, and
  requires `role=authenticated`. `SUPABASE_JWT_SECRET` is then optional.

Restart Flask after editing `.env`. `/api/config` returns the public URL and
anon key only — never the service-role key or JWT secret.

---

## 5. NVIDIA NIM

1. Create a key at <https://build.nvidia.com>.
2. Set it **only** in `backend/.env` or the Render dashboard:

```ini
NVIDIA_API_KEY=nvapi-...
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
NVIDIA_REASONING_EFFORT=medium
```

3. Restart Flask and check:

```powershell
Invoke-RestMethod http://localhost:5000/api/config | ConvertTo-Json -Depth 5
```

`ai_enabled` should be `true` and `ai_model` should be
`nvidia/nemotron-3-ultra-550b-a55b`. The key itself is never returned.

All AI features use one shared `NvidiaClient`. A single `/chat/completions`
request covers five reviewer roles:

1. Nutrition reviewer
2. Ingredient reviewer
3. Personalization reviewer
4. Critical reviewer
5. Council coordinator

The response is validated into a fixed schema. On a missing key, timeout, HTTP
error, invalid JSON or an empty response, the API falls back to the deterministic
rule engine and sets `analysis.generated_by = "rule_based"`. The UI labels it
accordingly. A deterministic allergen conflict always overrides an AI verdict.

---

## 6. Web app and PWA

Flask serves `web/` and the API from the same origin:

* `/` — landing page
* `/login.html` — Google sign-in, email magic link, or demo login
* `/dashboard.html` — profile summary, recent scans, trend chart
* `/analysis.html` — barcode/manual/search analysis
* `/history.html` — saved scans, delete, clear, select two to compare
* `/compare.html` — side-by-side comparison
* `/profile.html` — preferences, allergies, goals, consent, account deletion

PWA files: `web/manifest.json`, `web/service-worker.js`, `web/offline.html` and
`web/assets/icons/`. The service worker precaches the app shell and **never
caches `/api/*`**. Saved scan data is cached in `localStorage` by `app.js` and is
always labelled as cached/stale. While offline, `app.js` rejects API calls, so no
new NVIDIA request is attempted.

To install: open the site in Chrome/Edge over `http://localhost` or HTTPS and use
the **Install app** button (or the browser menu → *Install app*).

---

## 7. Android app

### 7.1 Backend URL

`WEB_APP_URL` is a `buildConfigField` in `android/app/build.gradle`:

* Debug default: `http://10.0.2.2:5000` (emulator alias for the host PC).
* Release default: `https://nutriscan-ai.onrender.com` — change it to your URL.
* Override per build:

```powershell
cd android
.\gradlew.bat assembleDebug -Pnutriscan.webAppUrl=http://192.168.1.20:5000
.\gradlew.bat assembleRelease -Pnutriscan.releaseUrl=https://your-service.onrender.com
```

For a physical device, either deploy over HTTPS or use:

```powershell
adb reverse tcp:5000 tcp:5000
# then browse http://127.0.0.1:5000 inside the app
```

Cleartext HTTP is allowed only for `10.0.2.2`, `127.0.0.1` and `localhost` in
`res/xml/network_security_config.xml`.

### 7.2 Build

1. **Android Studio → File → Open** → select the `android` folder.
2. Use JDK 17 or 21 and install SDK Platform 35 if prompted.
3. Press **Run**, or from PowerShell:

```powershell
cd android
.\gradlew.bat assembleDebug
adb install -r app\build\outputs\apk\debug\app-debug.apk
```

### 7.3 Scanner behaviour

`MainActivity` hosts the WebView and exposes `window.NutriScanAndroid`.
`BarcodeScannerActivity` uses CameraX + Google ML Kit bundled barcode scanning
(EAN-13, EAN-8, UPC-A, UPC-E, CODE-128). Camera permission is requested only when
the scanner opens; denial returns to the app. Successful scans call
`window.onBarcodeScanned(code)` on the page (the value is JSON-escaped before
injection). Cancelling calls `window.onBarcodeScanCancelled()`, and an ML Kit
failure calls `window.onBarcodeScanError(message)` through a native path, with a
toast fallback when the page does not define the callback.

In-app navigation is limited to the configured origin: the shell parses the URL
and compares scheme/host/port exactly (no `startsWith` matching), so look-alike
hosts such as `http://10.0.2.2:5000.evil.com` are rejected and opened
externally.

> **WebView sign-in limitation.** Google OAuth is reliable in the system browser
> and on desktop, but not inside the Android WebView shell. There is no working
> embedded Google flow: when a Supabase OAuth navigation is detected the shell
> shows a message and hands it to the system browser. In the app, use **demo
> mode** (enabled by default locally) or an **email magic link**. A native
> custom-scheme OAuth return is documented as possible future work, not a
> supported path today.

> The Gradle wrapper (`gradlew`, `gradlew.bat` and `gradle-wrapper.jar`) is
> included. This repository's debug APK was built with
> `gradlew.bat :app:assembleDebug` on JDK 21 (Temurin) against SDK 35
> (Gradle 8.9, AGP 8.7.3). Android Studio's bundled JBR may be newer than
> Gradle 8.9 supports, so point `JAVA_HOME` at a JDK 17 or 21 install if the
> build fails with `Unsupported class file major version 69`.
>
> Output: `android/app/build/outputs/apk/debug/app-debug.apk`
> (~26 MB, package `com.nutriscan.ai.debug`).

---

## 8. Render deployment

1. Push the project to GitHub (do not commit `.env`).
2. In Render choose **New → Blueprint** and select the repository. `render.yaml`
   creates one Python web service rooted at `backend/`.
3. Set the secret environment variables in the Render dashboard:
   `FLASK_SECRET_KEY`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`,
   `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET` (or `SUPABASE_JWKS_URL`
   for asymmetric keys), `NVIDIA_API_KEY`, `OFF_USER_AGENT`.
4. Set `CORS_ORIGINS` to your exact Render URL, e.g.
   `https://nutriscan-ai.onrender.com` (never `*` in production).
5. Set `TRUSTED_HOSTS` to the same host and keep
   `TRUST_PROXY_HEADERS=true`, `FORCE_HTTPS=true`, `ENVIRONMENT=production`.
6. Set `ALLOW_MEMORY_DB=false` and `ALLOW_DEMO_MODE=false`.
7. Deploy. Render runs `gunicorn -c gunicorn.conf.py wsgi:app`; liveness is
   `/api/health` and readiness (used by Render) is `/api/ready`.
8. Add the deployed `/dashboard.html` URL to Supabase redirect URLs.
9. Rebuild the Android release against the deployed HTTPS URL.

Free instances sleep after inactivity; the first request can be slow. The
Gunicorn timeout is 120 s to accommodate a cold NVIDIA request. Full production
details: **[production.md](production.md)**.

---

## 9. Tests and checks

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app tests run.py wsgi.py gunicorn.conf.py
```

Current result: **151 passed**, no network access required.

Optional frontend syntax checks (Node.js):

```powershell
Get-ChildItem ..\web\js\*.js | ForEach-Object { node --check $_.FullName }
node --check ..\web\service-worker.js
Get-Content ..\web\manifest.json -Raw | ConvertFrom-Json
```

The suite covers scoring thresholds/missing data/units/bounds, input validation
and API responses, NVIDIA payload construction/model/`medium` reasoning/fallback,
prompt safety and consent, comparison validation, auth isolation and the
SQLAlchemy repository. It does **not** test the Android UI, live Google OAuth,
live NVIDIA responses or live Open Food Facts responses.

---

## 10. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `ModuleNotFoundError: app` | Run from `backend/`, not the project root |
| Login page says Supabase is not configured | Set `SUPABASE_URL` + `SUPABASE_ANON_KEY`, or use demo mode |
| `401` on every API call | JWT secret/audience mismatch, or expired Supabase session |
| AI commentary missing | `NVIDIA_API_KEY` blank/invalid or no internet; rule-based results are expected |
| Product not found | Open Food Facts has no entry; use manual entry |
| CORS error in browser | Add the exact origin (scheme + host + port) to `CORS_ORIGINS` |
| PWA not installable | Serve over `http://localhost` or HTTPS; check `/manifest.json` and service worker |
| Android shows the offline page | Backend not running or `WEB_APP_URL` wrong; emulator uses `10.0.2.2` |
| Google sign-in fails in the Android app | Expected in the WebView shell; use demo mode or an email magic link, or sign in via the system browser |
| Gradle sync fails | Set Gradle JDK to 17 (or 21); install SDK 35 |

---

## 11. Security checklist

* `.env`, keys, local databases, virtualenvs and build outputs are git-ignored.
* `.env.example` contains placeholders only.
* The NVIDIA key and Supabase service-role key stay server-side.
* Every user-data route verifies the Supabase JWT; the token `sub` is the only
  trusted identity.
* Supabase RLS is enabled; Flask scopes queries by the verified user id as well.
* CORS is restricted to configured origins and `/api/*`.
* Request bodies are validated and size-limited; errors are consistent and do not
  leak secrets.
* Health conditions are stored and sent to the AI only with explicit consent.
* Account deletion removes the profile and scans; with a service-role key it also
  deletes the Supabase Auth user.
