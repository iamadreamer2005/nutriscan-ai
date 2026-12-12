# NutriScan AI

**AI-Powered Food Product Analysis and Personalized Nutrition Recommendation System**

A working end-to-end project: scan a packaged-food barcode (Android or web) or
search by name, retrieve real product data from Open Food Facts, compute an
independent 0–100 nutrition score, and get a structured, personalised
explanation from NVIDIA NIM — with a deterministic rule-based fallback when the
AI is unavailable.

> NutriScan AI provides general food information and education. It is not
> medical advice, is not an official Nutri-Score calculation, and is not
> certified or approved by FSSAI, ICMR-NIN or WHO.

---

## Features

* **Barcode scanning** — native Android app using CameraX + Google ML Kit
  (EAN-13, EAN-8, UPC-A, UPC-E, CODE-128); web barcode entry fallback.
* **Product lookup & search** — Open Food Facts by barcode or name, with a
  server-side cache and an explicit "not found / add manually" path.
* **Transparent scoring** — energy, sugars, saturated fat, sodium vs. fibre,
  protein and fruit/vegetable content, with separate solid/beverage rules,
  missing-field reporting and a data-completeness percentage.
* **Multi-reviewer AI council** — Nutrition, Ingredient, Personalization, Critical
  and Council Coordinator reviewers coordinated in a single NVIDIA NIM request
  with `reasoning_effort: medium`; validated JSON schema; automatic rule-based
  fallback labelled as such.
* **Personal profiles** — age group, diet, allergies, activity level, goals and
  optional consented health conditions used for suitability.
* **Private history** — every scan stored per user; reopen, compare two products,
  delete one, clear all, request account deletion. Supabase RLS plus server-side
  user scoping.
* **Google sign-in** — Supabase Auth with JWT verification in Flask.
* **Premium responsive UI** — green/white health-tech design system with a
  rendered SVG hero, inline icon sprite, glass top bar, gradient/sheen buttons,
  scroll-reveal motion, pointer spotlight, animated score rings and count-ups
  (all disabled automatically under `prefers-reduced-motion`), Chart.js
  visualisations, skeletons, empty/error states, toasts and confirmation dialogs.
* **Installable PWA + offline viewing** — manifest, service worker and cached
  analyses readable offline and clearly marked as cached; no AI calls are
  attempted offline.
* **Automated tests** — 151 pytest tests covering scoring, normalisation, NVIDIA
  request construction and fallback, auth (including JWKS), products, analysis,
  comparison, history isolation, profile, account deletion, production config
  validation, security headers, readiness probes and rate limiting.
* **Production hardened** — fail-fast config validation, JWT/JWKS verification,
  CSP/HSTS and other security headers, request IDs, structured access logs,
  readiness probe, Gunicorn config, Dockerfile and CI.

---

## Project structure

```
NutriScanAI/
├── android/                  Android Studio project (WebView + ML Kit scanner)
│   ├── app/                  Activities, layouts, resources, offline page
│   ├── build.gradle
│   ├── settings.gradle
│   └── README.md
├── backend/                  Flask REST API
│   ├── app/
│   │   ├── agents/           Coordinator, prompts, rule-based engine
│   │   ├── routes/           health, auth, profile, products, analysis, history, compare, account
│   │   ├── scoring/          Nutrition score engine + guidance references
│   │   ├── models/           SQLAlchemy models for local persistence
│   │   ├── services/         auth, repositories (Supabase/SQLAlchemy/memory), Open Food Facts, NVIDIA, analysis
│   │   └── utils/            errors, decorators, validation, taxonomy, logging, production hardening
│   ├── tests/                pytest suite (151 tests)
│   ├── requirements.txt      Pinned runtime dependencies
│   ├── requirements-dev.txt  Runtime deps + pytest
│   ├── run.py                Local entry point
│   ├── wsgi.py               Gunicorn entry point
│   ├── gunicorn.conf.py      Production Gunicorn settings
│   └── .env.example
├── web/                      Frontend served by Flask
│   ├── index.html  login.html  dashboard.html
│   ├── analysis.html  history.html  compare.html  profile.html  404.html  500.html  offline.html
│   ├── manifest.json         PWA manifest
│   ├── service-worker.js     App-shell cache (never caches /api/*)
│   ├── assets/icons/         PWA icons + UI icon sprite (`sprite.svg`)
│   ├── assets/img/           Brand mark and rendered hero artwork
│   ├── css/styles.css        Design system, layout and motion styles
│   └── js/app.js  motion.js  landing.js  login.js  dashboard.js  analysis.js  history.js  compare.js  profile.js
├── database/
│   ├── schema.sql            Tables, constraints, indexes, trigger
│   ├── policies.sql          RLS policies
│   ├── seed_demo.sql         Optional, clearly-labelled sample data
│   └── migrations/
│       └── 001_initial_schema.sql  Idempotent combined schema + RLS
├── docs/
│   ├── production.md         Production checklist, security and deployment
│   ├── setup.md              Complete Windows + Supabase + NVIDIA + Android setup
│   ├── architecture.md
│   ├── installation.md       Short pointer to setup.md
│   ├── deployment.md
│   ├── api-documentation.md
│   └── project-report.md
├── .github/workflows/ci.yml  Tests, JS syntax, Android + Docker build checks
├── Dockerfile                Non-root production image
├── .dockerignore
├── .gitignore
├── CONFIGURE_API_KEYS.md     Where to put local API keys (backend/.env)
├── README.md
└── render.yaml
```

---

## Quick start (Windows)

```powershell
cd NutriScanAI\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env      # set ALLOW_DEMO_MODE=true for a credential-free demo
python run.py
```

Open <http://localhost:5000>. Flask serves both the API and the frontend.

Minimum `.env` for a local try-out:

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

This uses the clearly-labelled demo account and a local SQLAlchemy/SQLite
database, so history survives restarts. Set `DATABASE_URL=memory` for a
throwaway run. Product lookup still hits the real Open Food Facts API.
Without `NVIDIA_API_KEY`, every assessment is produced by the deterministic
rule engine and labelled as rule-based.

Run the tests:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
# 151 passed
```

Full step-by-step instructions, including Supabase, Google OAuth, NVIDIA,
local startup and Android builds: **[docs/setup.md](docs/setup.md)**.

### One-command local setup (`first_run.bat`)

From the project root on Windows, `first_run.bat` automates setup. It creates
`backend/.env` from `backend/.env.example` with **demo mode enabled for local
use** (`ALLOW_DEMO_MODE=true`), installs dependencies, and then performs the
selected action:

| Invocation | What it does |
| --- | --- |
| `first_run.bat` (no arguments) | Default: set up, run the Flask server, then open <http://localhost:5000> |
| `first_run.bat tests` | Set up if needed, then run the backend pytest suite |
| `first_run.bat android` | Set up if needed, then build the Android debug APK (requires **JDK 17 or 21** and the **Android SDK**, platform 35) |

The script signals success with exit code `0`. A non-zero exit code means setup
or the requested step failed (for example a missing JDK/SDK for `android`, a
failed dependency install, or failing tests); read the console output above the
final line. Re-running it is safe: existing `.env` values and the local SQLite
database are preserved.

For where to put your own keys, see **[CONFIGURE_API_KEYS.md](CONFIGURE_API_KEYS.md)**.
Edit `backend/.env` (the local file created from the template); never commit it
and never paste real keys into issues or docs.

---

## Credentials you must configure

| Credential | Where to get it | Where it goes |
| --- | --- | --- |
| `NVIDIA_API_KEY` | <https://build.nvidia.com> | `backend/.env`, Render env |
| `SUPABASE_URL` | Supabase → Project Settings → API | `backend/.env`, Render env |
| `SUPABASE_ANON_KEY` | same | `backend/.env`, Render env (public) |
| `SUPABASE_SERVICE_ROLE_KEY` | same (secret) | `backend/.env`, Render env only |
| `SUPABASE_JWT_SECRET` | Supabase → API → JWT Settings (legacy) | `backend/.env`, Render env only |
| Google OAuth Client ID/Secret | Google Cloud Console | Supabase → Auth → Providers → Google |
| `FLASK_SECRET_KEY` | generate a random string | `backend/.env`, Render env |

Model: `nvidia/nemotron-3-ultra-550b-a55b`
Base URL: `https://integrate.api.nvidia.com/v1`
Endpoint: `https://integrate.api.nvidia.com/v1/chat/completions`
Reasoning effort: `medium`

No `.env` file, key or token is ever committed; `.env.example` contains
placeholders only.

**Local API keys:** put them in `backend/.env` (created from
`backend/.env.example` by `first_run.bat`). Step-by-step guidance on which key
goes where is in **[CONFIGURE_API_KEYS.md](CONFIGURE_API_KEYS.md)**. The demo
account (`demo@nutriscan.local`, fixed UUID
`00000000-0000-0000-0000-0000000000d0`) works without any keys when
`ALLOW_DEMO_MODE=true`.

**Product cache:** lookups are cached server-side with `cached_at` always
stored. The TTL is configurable with `PRODUCT_CACHE_TTL_HOURS` (default `24`).

**Rate limiting:** requests are limited per host. By default the sliding-window
counters are shared across Gunicorn workers through a small local SQLite store,
so a multi-worker single-instance deployment enforces one shared limit. The
limit is still **per host** and per instance; add a shared Redis store if you
run multiple instances.

---

## API summary

| Method | Endpoint | Auth |
| --- | --- | --- |
| GET | `/api/health` | no |
| GET | `/api/config` | no |
| POST | `/api/auth/demo` | no (only when demo mode enabled) |
| GET | `/api/auth/session` | yes |
| GET, PUT | `/api/profile` | yes |
| GET | `/api/products/lookup?barcode=` | yes |
| GET | `/api/products/search?q=` | yes |
| POST | `/api/products/manual` | yes |
| POST | `/api/analyze` | yes |
| POST | `/api/analyze/nutrition` | yes |
| GET | `/api/history` | yes |
| GET, DELETE | `/api/history/{id}` | yes |
| DELETE | `/api/history` | yes |
| POST | `/api/compare` | yes |
| DELETE | `/api/account` | yes |

Request/response schemas and error codes:
**[docs/api-documentation.md](docs/api-documentation.md)**.

---

## Deployment

* **Render** — `render.yaml` defines a single Python web service rooted at
  `backend/`, serving both API and frontend, readiness check `/api/ready`,
  and Gunicorn started with `gunicorn -c gunicorn.conf.py wsgi:app`.
* **Supabase** — run the idempotent
  `database/migrations/001_initial_schema.sql` (or `database/schema.sql` then
  `database/policies.sql`), enable Google OAuth, add the deployment URL to the
  redirect allow-list. `database/seed_demo.sql` is optional demo data only.
* **Android** — build with
  `.\gradlew.bat assembleRelease -Pnutriscan.releaseUrl=https://<your-service>.onrender.com`.

Full walkthrough: **[docs/deployment.md](docs/deployment.md)**.

### Android WebView and sign-in (known limitation)

The Android app is a WebView shell around the same Flask-served frontend. Its
navigation is restricted to the configured app origin (parsed and compared
exactly — no prefix matching), and scanned barcodes are JSON-escaped before
being passed to `window.onBarcodeScanned()`; `onBarcodeScanCancelled()` and
`onBarcodeScanError()` are also reachable.

**Google OAuth is not reliable inside an embedded WebView** (Google blocks or
restricts WebView-based sign-in for many account types). When the shell detects
a Supabase OAuth navigation it shows a message and hands the flow to the system
browser; it does not pretend the embedded flow works. For sign-in inside the
app, use **demo mode** (enabled by default locally) or an **email magic link**.
Google OAuth is fully supported in the system browser and on desktop.

---

## Screenshots

| Web landing page | Android app (WebView + ML Kit) |
| --- | --- |
| ![Premium landing page](docs/screenshots/web-landing.png) | ![NutriScan AI Android app](docs/screenshots/android-app.png) |

---

## Documentation

| Document | Contents |
| --- | --- |
| [docs/production.md](docs/production.md) | Production checklist, required env, fail-fast validation, monitoring and limitations |
| [docs/setup.md](docs/setup.md) | Windows + Android Studio setup, `.env`, Supabase, Google, NVIDIA, tests |
| [docs/architecture.md](docs/architecture.md) | Components, request flows, reviewer council, scoring model, security, limitations |
| [docs/deployment.md](docs/deployment.md) | Supabase SQL/OAuth, Render, env vars, Android release |
| [docs/api-documentation.md](docs/api-documentation.md) | Every endpoint with examples and error codes |
| [docs/project-report.md](docs/project-report.md) | VTU-style report: abstract, design, implementation, testing, references |
| [android/README.md](android/README.md) | Android architecture, bridge contract, build and troubleshooting |
| [CONFIGURE_API_KEYS.md](CONFIGURE_API_KEYS.md) | Where to place local API keys (`backend/.env`) |

---

## Test status

`python -m pytest -q` in `backend/` → **151 passed**, no network access required
(fake Open Food Facts/NVIDIA clients, in-memory repository, temporary SQLite
databases).

Coverage highlights:

* production config validation (weak secrets, demo mode, CORS, storage, JWT);
* security headers and CSP, request IDs, JSON vs HTML error responses;
* readiness probe success and storage-failure paths;
* rate limiting (`429` + `Retry-After`) and JWT algorithm allowlisting;
* asymmetric `RS256` verification through a mocked JWKS endpoint;
* scoring thresholds, missing data, unit handling, bounds and beverage rules;
* NVIDIA payload construction, model/base URL, `medium` reasoning effort,
  missing-key and HTTP-error fallback;
* prompt safety (untrusted label text, consent-gated health data, no invented
  nutrition);
* deterministic allergen conflicts overriding an AI verdict;
* comparison validation and cross-user isolation;
* SQLAlchemy repository persistence and per-user scoping.

Not covered by automated tests and therefore documented as manual/limitation:

* Android camera scanner and WebView bridge (requires a device/emulator).
* Google OAuth round trip (requires a configured Google/Supabase project).
* Live NVIDIA NIM responses (requires a valid API key).
* Live Open Food Facts behaviour (tested manually; unit tests use fixtures).

## Security notes

* All third-party keys live server-side only.
* Every API request is authenticated by a verified JWT; the `sub` claim is the
  only identity the backend trusts.
* Health conditions require explicit consent and are never logged.
* RLS on `profiles` and `scans` prevents cross-user access at the database layer.
* CORS is restricted to configured origins; rate limiting, body-size limits,
  input whitelists and non-leaking error responses are enabled.
