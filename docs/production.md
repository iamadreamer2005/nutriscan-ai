# NutriScan AI — Production Guide

This build is hardened for a real HTTPS deployment. It still starts locally with
no external credentials, but `ENVIRONMENT=production` turns on fail-fast checks
that refuse to boot with unsafe defaults.

> NutriScan AI is educational. It is not medical advice, is not official
> Nutri-Score and is not certified or approved by FSSAI, ICMR-NIN or WHO.

---

## 1. What is production-ready in this build

| Area | Implementation |
| --- | --- |
| Configuration | `ENVIRONMENT=production` validation in `app/utils/production.py`; refuses weak secrets, demo mode, `*` CORS, HTTP origins, debug mode or non-durable storage |
| Authentication | Supabase JWT verification for **both** legacy `HS256` secrets and asymmetric `RS256`/`ES256`/`EdDSA` keys via JWKS; algorithm allowlist; clock-skew limit |
| Transport | HTTPS redirect and HSTS in production; `ProxyFix` only behind a trusted proxy; optional `TRUSTED_HOSTS` Host-header allowlist |
| Browser security | CSP without inline scripts, `X-Content-Type-Options`, `X-Frame-Options: DENY`, `frame-ancestors 'none'`, Referrer-Policy, Permissions-Policy, COOP/CORP |
| Errors | JSON errors for `/api/*`, styled HTML pages for browsers, request IDs, no stack traces or secrets in responses |
| Caching | API responses `no-store`; static assets cacheable; `service-worker.js` always revalidated |
| Logging | Request IDs, method/path/status/duration access logs, credential redaction filter |
| Rate limiting | Thread-safe sliding window, bounded memory, counters shared across Gunicorn workers via local SQLite, `429` + `Retry-After` |
| Health | `/api/health` liveness and `/api/ready` dependency readiness (used by Render/Docker) |
| Deployment | Gunicorn config, Dockerfile, Render blueprint, GitHub Actions CI |
| Dependencies | Exact pins in `requirements.txt`; dev-only tools separated |

---

## 2. Required production environment

Set these in the Render dashboard (or your host's secret manager). Never commit
them.

```ini
ENVIRONMENT=production
APP_VERSION=1.0.0
FLASK_SECRET_KEY=<random 48+ chars>
FLASK_DEBUG=false
LOG_LEVEL=INFO

# Exact browser origin(s) that call the API. HTTPS only, never "*".
CORS_ORIGINS=https://nutriscan-ai.onrender.com

# Behind Render's TLS proxy:
TRUST_PROXY_HEADERS=true
FORCE_HTTPS=true
TRUSTED_HOSTS=nutriscan-ai.onrender.com

SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<anon key>
SUPABASE_SERVICE_ROLE_KEY=<service-role key>
# Legacy HS256 projects:
SUPABASE_JWT_SECRET=<jwt secret>
# OR asymmetric-signing projects (derived automatically from SUPABASE_URL):
SUPABASE_JWKS_URL=https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json
SUPABASE_JWT_AUDIENCE=authenticated
JWT_LEEWAY_SECONDS=30

NVIDIA_API_KEY=<nvapi key or blank>
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
NVIDIA_REASONING_EFFORT=medium

ALLOW_DEMO_MODE=false
ALLOW_MEMORY_DB=false
RATE_LIMIT_PER_MINUTE=60
OFF_USER_AGENT=NutriScanAI/1.0 (your contact)
```

Generate a secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Fail-fast validation

With `ENVIRONMENT=production`, startup raises a clear `RuntimeError` listing
every unsafe setting. The app will not start if:

- `FLASK_SECRET_KEY` is missing, short or a placeholder;
- `FLASK_DEBUG` is true;
- `ALLOW_DEMO_MODE` is true;
- `CORS_ORIGINS` is empty, contains `*`, or uses `http://`;
- Supabase URL/anon/service keys are missing (or Supabase URL is not HTTPS);
- no durable database is configured;
- neither `SUPABASE_JWT_SECRET` nor `SUPABASE_JWKS_URL` is available.

It also warns when `TRUSTED_HOSTS` or `TRUST_PROXY_HEADERS` are unset.

Local development (`ENVIRONMENT=development`) keeps the convenient demo/SQLite
setup and skips these checks.

---

## 3. Supabase setup

1. Create the project and run `database/schema.sql`, then `database/policies.sql`
   in the SQL editor. RLS is mandatory.
2. **Authentication → URL Configuration**:
   - Site URL: `https://<your-service>.onrender.com`
   - Redirect URLs: `https://<your-service>.onrender.com/dashboard.html`
     and, for local work, `http://localhost:5000/dashboard.html`
3. **Authentication → Providers → Google**: enable and paste the OAuth client
   ID/secret. Redirect URI:
   `https://<project-ref>.supabase.co/auth/v1/callback`.
4. **Project Settings → API**: copy the URL, anon key and service-role key.
5. **JWT signing**:
   - Legacy HS256: copy the JWT secret into `SUPABASE_JWT_SECRET`.
   - New asymmetric keys: leave `SUPABASE_JWKS_URL` blank (derived from
     `SUPABASE_URL`) or set it explicitly. The backend fetches and caches the
     public keys; the service-role key is never used for user verification.

The service-role key is server-only. `/api/config` exposes only the Supabase
URL, anon key, model name, reviewer list and version.

---

## 4. Render deployment

`render.yaml` is configured for:

- `ENVIRONMENT=production`, `TRUST_PROXY_HEADERS=true`, `FORCE_HTTPS=true`
- `gunicorn -c gunicorn.conf.py wsgi:app`
- readiness probe `/api/ready`

Steps:

1. Push the repository to GitHub (never commit `.env`).
2. Render → **New → Blueprint** → select the repository.
3. Fill the secret variables marked `sync: false` in the dashboard, including
   `CORS_ORIGINS` and `TRUSTED_HOSTS` with the exact deployed hostname.
4. Deploy and confirm:
   - `GET /api/health` → `200` and `"status": "ok"`
   - `GET /api/ready` → `200` and `"storage": "ok"` (or `503` if the DB is down)
5. Add the deployed URL to Supabase redirect URLs and rebuild the Android app
   against the HTTPS URL.

Free instances sleep after inactivity; the first request may be slow. Gunicorn
timeouts are 120 s to tolerate a cold NVIDIA call.

---

## 5. Docker deployment

```powershell
cd NutriScan_AI_Production
docker build -t nutriscan-ai .
docker run --rm -p 8000:8000 --env-file backend/.env nutriscan-ai
```

The image runs as a non-root user, exposes port `8000`, and has a container
health check against `/api/health`. Use the production environment values from
section 2 (or a reverse proxy that terminates TLS).

---

## 6. Health, logging and monitoring

- `GET /api/health` — liveness; cheap, no database call.
- `GET /api/ready` — readiness; checks the active storage backend and returns
  `503` when unavailable.
- Every response carries `X-Request-ID`. Send your own safe ID to correlate
  browser and server logs.
- API errors include `error.request_id`; quote it in support requests.
- Logs include method, path, status and duration. A redaction filter removes
  bearer tokens, `nvapi-*` keys and JWT-looking strings.
- `429` responses include `Retry-After`.

Recommended alerts: readiness failures, 5xx rate, p95 latency above 2 s, and
Supabase connection errors.

---

## 7. Security notes and limitations

- **Rate limiting is per host, shared across workers on one instance.** By
  default the sliding-window counters are persisted in a small local SQLite
  store, so Gunicorn workers on a single Render instance enforce one shared
  limit. The limit is still per host and per instance; for multiple instances
  add a shared Redis-backed store, otherwise the effective limit is multiplied
  by the number of instances.
- **CSP allows inline styles** because the design system uses `style` attributes.
  Scripts are external and must not be re-inlined; there is a test for this.
- **No SQLAlchemy migrations in production.** Supabase DDL is managed by
  `database/schema.sql` and `database/policies.sql`; SQLAlchemy `create_all` is
  only for local runs. Use Supabase migrations for schema changes.
- **External services are not simulated in CI.** Tests use fakes; live NVIDIA,
  Open Food Facts and Google OAuth need real credentials.
- **Backups**: enable Supabase point-in-time recovery or scheduled backups and
  test a restore. Scans are snapshots; deleting an account is irreversible.
- Gunicorn does not run natively on Windows; use Docker, WSL or a Linux host for
  the production server. `python run.py` remains the local development server.

---

## 8. Verification commands

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app tests run.py wsgi.py gunicorn.conf.py
```

```powershell
Get-ChildItem ..\web\js\*.js | ForEach-Object { node --check $_.FullName }
node --check ..\web\service-worker.js
Get-Content ..\web\manifest.json -Raw | ConvertFrom-Json
```

Current result: **151 passed** (includes production configuration, security
headers, readiness, rate limiting and JWKS tests).

To prove fail-fast validation, start with a deliberately unsafe setting:

```powershell
$env:ENVIRONMENT="production"
$env:FLASK_SECRET_KEY="dev-only-insecure-secret-change-me"
.\.venv\Scripts\python.exe -c "from app import create_app; create_app()"
# RuntimeError: Refusing to start with an unsafe production configuration...
```
