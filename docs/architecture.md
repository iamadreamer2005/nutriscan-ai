# NutriScan AI — Architecture

## 1. Purpose

NutriScan AI is an AI-assisted food product analysis system. A user scans a
barcode (Android or web) or searches for a product by name, the backend fetches
the product from Open Food Facts, computes an independent nutrition score,
and produces a structured, personalised analysis with NVIDIA NIM. The result is
stored per user in Supabase PostgreSQL and can be reviewed later.

The system provides **general food information and education**, not medical
advice, and does not claim official Nutri-Score certification or FSSAI approval.

## 2. High-level view

```
┌────────────────────────┐        ┌────────────────────────┐
│  Android app           │        │  Browser (mobile-first)│
│  WebView + ML Kit      │        │  HTML/CSS/JS + Chart.js│
│  CameraX scanner       │        │  Supabase JS SDK       │
└───────────┬────────────┘        └───────────┬────────────┘
            │  HTTPS (JSON + Bearer JWT)      │
            └───────────────┬─────────────────┘
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  Flask API (Render web service, Gunicorn)                   │
│  ├── routes/      health, auth, profile, products,          │
│  │                analysis, history, compare, account       │
│  ├── services/    auth (JWT), repositories (Supabase,       │
│  │                SQLAlchemy, memory), openfoodfacts,        │
│  │                nvidia_client, analysis_service             │
│  ├── scoring/     nutrition_score, guidance (references)     │
│  ├── agents/      coordinator, prompts, rule_based           │
│  └── utils/       errors, decorators, validation, taxonomy   │
└───────┬───────────────────────────┬─────────────────────────┘
        │ service-role REST         │ HTTPS
        ▼                           ▼
┌──────────────────┐       ┌─────────────────────┐
│ Supabase         │       │ Open Food Facts API │
│ Auth + Postgres  │       └─────────────────────┘
│ RLS policies     │       ┌─────────────────────┐
└──────────────────┘       │ NVIDIA NIM chat API │
                           └─────────────────────┘
```

Flask also serves the static `web/` directory, so a single Render web service
hosts both the API and the frontend. The Android app wraps the same frontend in
a WebView and adds a native camera scanner through a narrow JavaScript bridge.

## 3. Components

### 3.1 Web frontend (`web/`)

| File | Responsibility |
| --- | --- |
| `index.html` | Landing page with feature overview and call to action |
| `login.html` | Google OAuth sign-in via Supabase plus an optional demo entry |
| `dashboard.html` / `js/dashboard.js` | Profile summary, recent scans, score overview, quick actions |
| `analysis.html` / `js/analysis.js` | Full product analysis: nutrition table, Chart.js charts, score breakdown, five-reviewer panels, manual nutrition entry |
| `history.html` / `js/history.js` | Scan history, delete one, clear all, select two to compare |
| `compare.html` / `js/compare.js` | Side-by-side score, completeness and nutrient comparison with cached fallback |
| `profile.html` / `js/profile.js` | Profile editing, allergies, goals, consent, account deletion |
| `js/app.js` | Shared module: config bootstrap, Supabase client, JWT accessor, API wrapper, PWA registration, offline cache, toasts, banners |
| `manifest.json` / `service-worker.js` / `offline.html` | Installable PWA shell, app-shell cache and offline fallback |
| `css/styles.css` | Design system: green/white health-tech theme, cards, skeleton loaders, responsive layout |

The frontend is plain ES5/ES2017 JavaScript with no build step. Chart.js and the
Supabase JS SDK are loaded from a CDN, so the pages work when served by Flask.

Session handling: Supabase returns an access token; `app.js` attaches it as
`Authorization: Bearer <token>` on every API request. The backend verifies the
signature and derives the user id from the `sub` claim. The frontend never
sends a user id as proof of identity.

Offline behaviour: successful GET responses and analyses are cached in
`localStorage` under `nutriscan_cache_v1:*`. When `navigator.onLine` is false the
UI shows an offline banner, serves cached data only, and blocks new AI calls.
Cached entries are labelled as cached, never as freshly verified. A service
worker precaches the static app shell for offline page loads but deliberately
**never caches `/api/*`**, so stale API data cannot be presented as fresh.

### 3.2 Flask backend (`backend/`)

Blueprint layout (all under `/api`):

* `health` — liveness/readiness and dependency summary.
* `auth` — session check and demo token issuance.
* `profile` — read/update the authenticated user's profile.
* `products` — barcode lookup, text search, manual product validation.
* `analysis` — full AI analysis and score-only analysis.
* `history` — list, read, delete-one, clear-all (always scoped by user id).
* `compare` — compares exactly two scans owned by the authenticated user
  (`POST /api/compare`).
* `account` — delete profile, scans and (when configured) the Supabase auth user.

Services are created once in the app factory and stored in
`app.extensions["nutriscan"]`:

* `repo` — `SupabaseRepository` when `SUPABASE_URL` and
  `SUPABASE_SERVICE_ROLE_KEY` are set; otherwise `SqlRepository` when
  `DATABASE_URL` names a local database; otherwise `MemoryRepository`
  (development/tests only, data lost on restart).
* `off` — `OpenFoodFactsClient` with timeouts and a descriptive User-Agent.
* `nvidia` — `NvidiaClient`, disabled when `NVIDIA_API_KEY` is empty.
* `auth` — `AuthService` (Supabase JWT verification: legacy HS256 secret or
  asymmetric `RS256`/`ES256`/`EdDSA` via JWKS, requiring `role=authenticated`;
  demo-token path).
* `analysis` — `AnalysisService` that combines scoring, agents and persistence.
* `limiter` — sliding-window rate limiter (per host) whose counters are shared
  across Gunicorn workers through a local SQLite store by default.

Cross-cutting concerns:

* `utils/errors.py` — a single JSON error envelope
  `{"error": {"code": "...", "message": "..."}}` for API errors, HTTP errors and
  unexpected exceptions (stack traces never reach the client).
* `utils/decorators.py` — `require_auth` (sets `g.user` from the verified JWT)
  and the rate limiter.
* `utils/validation.py` — whitelists, type/range checks, barcode format,
  unknown-field rejection.
* `utils/food_taxonomy.py` — shared beverage classifier that ignores Open Food
  Facts umbrella categories such as `plant-based-foods-and-beverages`.

### 3.3 Nutrition scoring engine (`backend/app/scoring/nutrition_score.py`)

An independent, transparent implementation inspired by Nutri-Score general-food
tables. It is **not** an official Nutri-Score calculation.

* Inputs are per 100 g (solids) or per 100 ml (beverages). Serving-only values
  are ignored by the normaliser, so units are never mixed.
* Negative components: energy (kcal), sugars, saturated fat, sodium.
* Positive components (solids): fibre, protein, fruit/vegetable/legume content.
  Beverages use a separate energy/sugar table and only fruit/vegetable points.
* The general-food rule is applied: at 11+ negative points, protein is ignored
  unless fruit/vegetable content earns maximum points.
* Missing values are skipped and listed in `missing_fields`; they are never
  silently treated as zero.
* Output includes `score` (0–100), `category` (Excellent / Good / Moderate /
  Poor), per-component `breakdown`, `negative_points`, `positive_points`,
  `net_points`, `completeness_pct`, `confidence`, `product_type`, `scored` and
  human-readable `notes`.
* At least three of the four negative nutrients must be present. With fewer,
  `score` is `null`, `scored` is false, the category becomes `Insufficient
  data`, and no high score is implied from missing values.
* Mapping: net points 0 → 100, net 40 → 0. Category thresholds: ≥95 Excellent,
  ≥75 Good, ≥50 Moderate, otherwise Poor. These bands align with A/B, C, D and E
  Nutri-Score-style grades so typical junk food is not labelled "Moderate".

Personal suitability is deliberately **not** part of this score. It is produced
by the analysis layer using the user's profile.

### 3.4 Multi-reviewer AI council (`backend/app/agents/`)

Five reviewer roles run inside **one** coordinated NVIDIA NIM request to limit
latency and cost:

1. **Nutrition reviewer** — interprets calories, fats, carbohydrates, sugars,
   protein, fibre, sodium, serving size and nutrient density.
2. **Ingredient reviewer** — reviews the ingredient list, added sugars,
   sweeteners, preservatives, additives, allergens and processing level. It is
   instructed not to label an ingredient "dangerous" without reliable evidence.
3. **Personalization reviewer** — compares the product with the user's age
   group, diet, allergies, activity level and goals. It does not diagnose or
   prescribe, and for minors only gives general food education.
4. **Critical reviewer** — identifies missing information, uncertainty, possible
   overclaims and unsupported conclusions.
5. **Council coordinator** — combines the reviewers into one clear summary with
   practical observations, limitations and a bottom line.

The **coordinator** (`coordinator.py`):

1. Builds a deterministic rule-based analysis first.
2. If NVIDIA is configured, sends one chat-completions request through the
   shared `NvidiaClient` (`model=nvidia/nemotron-3-ultra-550b-a55b`,
   `reasoning_effort=medium`, base URL `https://integrate.api.nvidia.com/v1`).
3. Validates and sanitises the response into a fixed schema (verdict, processing
   level and confidence are restricted to known enums; strings/lists are trimmed
   and length-capped).
4. Keeps the deterministic allergen/ingredient verdict even if the AI disagrees.
5. Falls back to the rule-based result on missing key, timeout, HTTP error,
   invalid JSON, an empty response shell, or any unexpected exception. Fallback
   results carry `generated_by: "rule_based"` and an explanatory note; AI results
   carry `generated_by: "nvidia_nim"` and the model id.

The AI prompt receives only the product data, the computed score breakdown and
the profile fields needed for suitability. Label text and user notes are wrapped
as untrusted JSON data with an explicit instruction not to follow instructions
inside them. The model is told not to invent missing nutrition values. The
response schema:

```json
{
  "nutrition_analysis": {"summary": "", "highlights": [], "concerns": []},
  "ingredient_analysis": {
    "summary": "", "processing_level": "unknown",
    "notable_ingredients": [], "allergens": [], "concerns": []
  },
  "personal_suitability": {
    "verdict": "suitable|caution|unsuitable|insufficient_data",
    "explanation": "", "allergy_notes": [], "goal_notes": []
  },
  "recommendation": {
    "overall": "", "advantages": [], "disadvantages": [],
    "alternatives": [], "consumption_guidance": "", "conclusion": ""
  },
  "critical_review": {
    "missing_information": [], "uncertainties": [],
    "overclaim_risks": [], "limitations": []
  },
  "council_summary": {
    "headline": "", "key_observations": [],
    "practical_observations": [], "bottom_line": ""
  },
  "confidence": "high|medium|low"
}
```

### 3.5 Data layer

Supabase PostgreSQL, three tables:

| Table | Key | Notes |
| --- | --- | --- |
| `profiles` | `user_id` → `auth.users(id)` | Diet, allergies, activity, goals, optional consented health conditions |
| `scans` | `id` uuid, `user_id` → `auth.users(id)` | Product/score/analysis JSON snapshots, timestamps |
| `products` | `barcode` | Server-side Open Food Facts cache |

RLS is enabled in `database/policies.sql`: users may select/insert/update/delete
only rows whose `user_id = auth.uid()`. The product cache is readable by
authenticated users and writable only with the service role.

The backend uses the service-role key for its own writes (it runs with the
user's verified JWT identity) and additionally scopes every query by
`g.user.id`, so a bug in one layer does not expose another user's rows. RLS is
the second line of defence for any direct database access from the browser.

For credential-free local development the same repository interface is backed by
SQLAlchemy (`app/models/db.py`, `app/services/sql_repository.py`), using SQLite by
default. This keeps history across restarts without Supabase. Storage selection
is: Supabase when its URL and service-role key are present, otherwise SQLAlchemy
when `DATABASE_URL` is set (and not `memory`), otherwise an explicitly allowed
in-memory store for tests and throwaway demos. The Supabase schema remains the
production source of truth; the SQLAlchemy tables mirror the same fields.

## 4. Request flows

### Barcode scan and analysis

1. Android ML Kit returns a barcode → JavaScript bridge → `analysis.html`.
2. `GET /api/products/lookup?barcode=...` → cache → Open Food Facts → normalise
   per-100 g/ml data, flag missing fields.
3. `POST /api/analyze` → scoring engine → coordinator (NVIDIA or rule-based) →
   response saved to `scans`.
4. Frontend renders score, charts, ingredient, personal-suitability,
   critical-review and council-summary panels and caches the result for offline
   viewing.

### Comparing two assessments

1. `history.html` lets the user tick two saved scans (or `compare.html` provides
   two selectors).
2. `POST /api/compare` loads both scans scoped to the verified user and returns
   normalised items plus rows with a `better_index` per measure.
3. Missing values stay `null` and render as “Not available”; they are never
   replaced with zero. When offline, the page falls back to cached scans and
   labels the comparison as cached.

### Authentication

1. Browser: Supabase `signInWithOAuth({provider: "google"})`.
2. Supabase redirects back to the app with a session; the SDK stores it.
3. Each API call carries the Supabase access token.
4. Flask verifies the token signature (HS256 secret or asymmetric key from
   JWKS), `exp`, `sub`, audience and `role=authenticated`, then loads the
   profile for that id. Demo tokens are accepted only when
   `ALLOW_DEMO_MODE=true` (local default; forbidden in production), are
   separately signed, and mark all data as sample.

## 5. Security posture

* NVIDIA and Supabase service-role keys exist only in server environment
  variables; `/api/config` exposes only the Supabase URL, anon key, model name,
  reasoning effort, reviewer names and feature flags.
* `.env` is git-ignored; `.env.example` contains placeholders only.
* CORS is restricted to `CORS_ORIGINS` and only for `/api/*`.
* All request bodies are validated; unknown fields are rejected; 1 MB body cap.
* Rate limiting is applied to `/api/*`.
* Logs contain identifiers, never tokens, keys or health data.
* Health conditions require `health_data_consent`; without consent they are
  neither stored nor passed to the AI.
* Account deletion removes the profile and scans; with a service-role key it
  also deletes the Supabase Auth user.

## 6. Known limitations

* The default rate-limit store is a local SQLite file shared across Gunicorn
  workers **on one host**. It is still per instance and per host; multiple
  instances need a shared Redis-backed store to enforce one global limit.
* The in-memory repository is for development/tests only, and the local SQLite
  database is a development convenience, not a multi-user production store.
* Google OAuth is not reliable inside the Android WebView shell; the app hands
  the flow to the system browser and recommends demo mode or an email magic
  link.
* Open Food Facts coverage is uneven; missing fields lower data completeness
  instead of being invented.
* Alternatives are only produced when the model can justify them from the data
  supplied; no alternative-product search API is integrated.
* The Android scanner requires a camera and is not exercised by automated tests.
* Render's free tier sleeps after inactivity, so the first request after idle
  can take tens of seconds.
