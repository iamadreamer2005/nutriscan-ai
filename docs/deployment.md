# NutriScan AI — Deployment Guide

The project deploys as **one Render web service** that runs the Flask API and
also serves the `web/` frontend, plus a **Supabase** project for authentication
and PostgreSQL. The Android app is built locally and points at the Render URL.

```
Render (Flask + Gunicorn + web/) ──► Supabase (Auth + Postgres + RLS)
        │
        └──► Open Food Facts API, USDA FoodData Central (optional), NVIDIA NIM API
```

---

## 1. Supabase setup

### 1.1 Create the project

1. Sign in at <https://supabase.com> and create a project (free tier).
2. Choose a strong database password and the region closest to your users
   (Mumbai/Singapore for India).
3. Wait for provisioning to finish.

### 1.2 Run the SQL scripts

Open **SQL Editor → New query** and run, in this order:

1. `database/schema.sql` — creates `profiles`, `products`, `scans`, indexes and
   the `updated_at` trigger.
2. `database/policies.sql` — enables Row-Level Security and creates the
   per-user policies. **The app is not secure until this file has run.**
3. `database/seed_demo.sql` — optional; only for the clearly-labelled demo
   account. Skip it in production.

Verify RLS:

```sql
select tablename, rowsecurity from pg_tables where schemaname = 'public';
```

`profiles` and `scans` must show `rowsecurity = true`.

### 1.3 Google OAuth

1. Google Cloud Console → **APIs & Services → Credentials → Create credentials
   → OAuth client ID → Web application**.
2. Authorised JavaScript origin: `http://localhost:5000` (development) and
   `https://<your-service>.onrender.com` (production).
3. Authorised redirect URI:
   `https://<PROJECT-REF>.supabase.co/auth/v1/callback`.
4. Supabase → **Authentication → Providers → Google**: enable, paste Client ID
   and Client Secret, save.
5. Supabase → **Authentication → URL Configuration**:
   * Site URL: `https://<your-service>.onrender.com`
   * Redirect URLs: `https://<your-service>.onrender.com/**` and, for local work,
     `http://localhost:5000/**`.

If the redirect URL is missing, Google sign-in returns to a blank page or the
Supabase error page.

### 1.4 Collect credentials

From **Project Settings → API**:

| Supabase value | Render env var | Exposed to browser? |
| --- | --- | --- |
| Project URL | `SUPABASE_URL` | Yes (also via `/api/config`) |
| `anon` `public` key | `SUPABASE_ANON_KEY` | Yes (also via `/api/config`) |
| `service_role` key | `SUPABASE_SERVICE_ROLE_KEY` | **No — server only** |
| JWT Secret (legacy) | `SUPABASE_JWT_SECRET` | **No — server only** |

### 1.5 JWT verification

The backend verifies tokens with `PyJWT` against either the legacy HS256 secret
(`SUPABASE_JWT_SECRET`) or the project's JWKS (`SUPABASE_JWKS_URL`, derived from
`SUPABASE_URL` when blank). Asymmetric `RS256`, `ES256` and `EdDSA` tokens are
supported through an algorithm allowlist and require `role=authenticated`, with
audience `authenticated` and clock-skew handling via `JWT_LEEWAY_SECONDS`.
`exp` and `sub` are required, and `iss` is checked when `SUPABASE_JWT_ISSUER`
is set. The user id always comes from the verified `sub` claim; the frontend
cannot assert an identity.

On a new asymmetric project you do **not** need to enable the legacy HS256
secret: leave `SUPABASE_JWT_SECRET` blank and let JWKS verification run.

---

## 2. Render deployment

### 2.1 Option A — Blueprint (`render.yaml`)

1. Push the repository to GitHub.
2. Render Dashboard → **New → Blueprint** → select the repository.
3. Render reads `render.yaml`, which defines:
   * `rootDir: backend`
   * `buildCommand: pip install --upgrade pip && pip install -r requirements.txt`
   * `startCommand: gunicorn -c gunicorn.conf.py wsgi:app`
   * `healthCheckPath: /api/ready`
4. Render prompts for every `sync: false` variable (see the table below). Fill
   them in, then **Apply**.

### 2.2 Option B — manual web service

1. Render → **New → Web Service** → connect the repository.
2. Settings:
   * Root Directory: `backend`
   * Runtime: Python 3.12
   * Build Command: `pip install --upgrade pip && pip install -r requirements.txt`
   * Start Command: `gunicorn -c gunicorn.conf.py wsgi:app`
   * Health Check Path: `/api/ready`
3. Add the environment variables below.
4. Deploy.

The build uses Gunicorn's `gthread` worker class; `gunicorn.conf.py` reads
`PORT`, `WEB_CONCURRENCY`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT` and related
variables, with a 120 s default timeout because a cold free instance plus an
NVIDIA request can exceed Gunicorn's 30-second default. Render routes traffic
only to the injected `$PORT`.

### 2.3 Environment variables

| Variable | Value | Notes |
| --- | --- | --- |
| `PYTHON_VERSION` | `3.12.6` | Set in `render.yaml` |
| `ENVIRONMENT` | `production` | Enables fail-fast validation |
| `APP_VERSION` | `1.0.0` | Reported by `/api/health` and `/api/config` |
| `FLASK_DEBUG` | `false` | Never true in production |
| `FLASK_SECRET_KEY` | long random string | Generate with `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `LOG_LEVEL` | `INFO` | |
| `TRUST_PROXY_HEADERS` | `true` | Only behind Render's trusted proxy |
| `FORCE_HTTPS` | `true` | Redirects and enables HSTS |
| `TRUSTED_HOSTS` | `<your-service>.onrender.com` | Comma-separated Host-header allowlist |
| `CORS_ORIGINS` | `https://<your-service>.onrender.com` | Exact origin(s), comma separated. Never `*` in production |
| `SUPABASE_URL` | `https://xxxx.supabase.co` | |
| `SUPABASE_ANON_KEY` | `eyJ...` | |
| `SUPABASE_SERVICE_ROLE_KEY` | `eyJ...` | Secret; server only |
| `SUPABASE_JWT_SECRET` | `...` | Legacy HS256 projects |
| `SUPABASE_JWKS_URL` | optional | Asymmetric keys; derived from `SUPABASE_URL` when blank |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Default |
| `JWT_LEEWAY_SECONDS` | `30` | Clock-skew allowance |
| `NVIDIA_API_KEY` | `nvapi-...` | Secret; server only. Blank = rule-based only |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Shared base URL |
| `NVIDIA_MODEL` | `nvidia/nemotron-3-ultra-550b-a55b` | Confirmed model id |
| `NVIDIA_REASONING_EFFORT` | `medium` | Shared setting for every AI feature |
| `NVIDIA_API_URL` | optional full override | Normally derived from `NVIDIA_BASE_URL` |
| `OFF_USER_AGENT` | `NutriScanAI/1.0 (VTU project; you@example.com)` | Open Food Facts asks clients to identify themselves |
| `USDA_FDC_API_KEY` | optional | Free key from https://api.data.gov/signup/; fills missing nutrition from USDA FoodData Central |
| `ALLOW_DEMO_MODE` | `false` | `true` only for a supervised demo |
| `ALLOW_MEMORY_DB` | `false` | Forces Supabase; prevents silent data loss |
| `RATE_LIMIT_PER_MINUTE` | `60` | Per host; counters shared across Gunicorn workers via local SQLite |
| `PRODUCT_CACHE_TTL_HOURS` | `24` | Server-side product cache TTL; `cached_at` always stored |

`NVIDIA_TIMEOUT_SECONDS`, `NVIDIA_MAX_TOKENS`, `NVIDIA_TEMPERATURE`,
`OFF_BASE_URL` and `OFF_TIMEOUT_SECONDS` have safe defaults and can be omitted.

### 2.4 Verify the deployment

```bash
curl https://<your-service>.onrender.com/api/health
curl https://<your-service>.onrender.com/api/ready
```

`/api/health` is liveness and always answers while the process is up.
`/api/ready` also checks the storage backend and returns `503` with
`"status": "unavailable"` if it cannot reach Supabase.

Expected:

```json
{
  "status": "ok",
  "dependencies": {
    "storage": "supabase",
    "ai": "nvidia_nim",
    "product_database": "open_food_facts"
  }
}
```

Then open the site root, sign in with Google, scan/search a product, and check
that the scan appears in history. If `storage` is `memory`, the Supabase
variables are missing or the deploy has not restarted.

### 2.5 Free-tier caveats

* The service sleeps after ~15 minutes of inactivity. The next request can take
  30–60 seconds; the health check wakes it.
* 512 MB RAM, shared CPU: keep `--workers 2`.
* Free instance disks are ephemeral; everything must live in Supabase. Do not
  enable `ALLOW_MEMORY_DB` in production.
* Render's free PostgreSQL is not used by this project; Supabase is the database.
* Custom domains and always-on instances require a paid plan.

### 2.6 Updating

With `autoDeploy: true`, pushing to the connected branch triggers a rebuild.
Changing `database/*.sql` is **not** automatic: re-run the changed script in the
Supabase SQL Editor.

---

## 3. Android release configuration

1. Set the deployed URL at build time:

```bash
cd android
./gradlew assembleRelease -Pnutriscan.releaseUrl=https://<your-service>.onrender.com
```

or change the default `releaseUrl` in `android/app/build.gradle`.
2. The release build refuses cleartext HTTP
   (`android:usesCleartextTraffic="false"` and a network security config that
   only whitelists `10.0.2.2`/localhost for debug), so the URL must be HTTPS.
3. Create `android/keystore.properties` (git-ignored) to sign with your own key;
   otherwise the APK is signed with the debug key and is installable but not
   publishable.
4. Install:

```bash
adb install -r app/build/outputs/apk/release/app-release.apk
```

Never ship a build that points at a laptop's LAN IP or at an HTTP backend.

---

## 4. Post-deployment checklist

- [ ] `schema.sql` and `policies.sql` executed; RLS enabled on `profiles` and `scans`.
- [ ] No `.env` file in the repository (`git status` clean of it).
- [ ] Render variables set; none of them appear in `web/` or `android/`.
- [ ] `/api/health` shows `supabase` and `nvidia_nim`.
- [ ] `/api/ready` returns `200` with `"storage": "ok"`.
- [ ] Google redirect URLs include the Render domain.
- [ ] A second test account cannot see the first account's history.
- [ ] Deleting a scan, clearing history and deleting the account all work.
- [ ] `NVIDIA_API_KEY` invalid → analysis still returns with `generated_by: "rule_based"`.
- [ ] Android release APK points at the HTTPS URL.
