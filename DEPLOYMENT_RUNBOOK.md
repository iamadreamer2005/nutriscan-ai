# NutriScan AI — Free-Tier Deployment Runbook

Everything account-free is already done locally. The remaining steps need your
free accounts. Follow this file top to bottom; send me the values listed at the
end and I will wire them into the git-ignored config and finish the push.

## 0. Already completed ✅

- Backend suite: **151 passed**; Python compile, JS syntax, PWA manifest and all
  asset references verified.
- App boot verified in **development** (health/ready/root = 200) and in a
  simulated **production** config (fail-fast validation passes, Supabase backend
  selected, health/config = 200).
- Stale "140 passed" text fixed in README and docs.
- `.env.production` template created at the project root (**git-ignored**),
  including a freshly generated 64-character `FLASK_SECRET_KEY`.
- Local git repository initialised and committed: `86ec6fe` (132 files, no
  secrets, no `.venv`, no `.env`, no APKs), plus `4944756` (this runbook).
- Production Docker image `nutriscan-ai:latest` **built successfully** and smoke
  tested as a real container: `/api/health` = 200, `/api/ready` = 200,
  `/` = 200. Test container removed afterwards.

## Deployed instance

- Live URL: **https://nutriscan-ai-kakk.onrender.com/**
- Render Service ID: `srv-dcepe7o473hc738o0mig`
- **Verified live (2026-12-13):** `/api/health` 200 with
  `ai=nvidia_nim, storage=supabase, product_database=open_food_facts`;
  `/api/ready` 200 `storage ok`; `/api/config` 200 `ai_enabled=true`,
  `demo_mode_available=false`; `/` 200; authenticated `/api/auth/session`,
  `/api/profile` and `/api/history` all 200 with a real Supabase JWT.
- Fixed deployment issue: the first deploy failed because `TRUSTED_HOSTS` was
  set to the wrong hostname, making Render health checks return 400. After
  setting it to `nutriscan-ai-kakk.onrender.com`, the service went Live.
- Android **release APK built successfully** with JDK 17:
  `android/app/build/outputs/apk/release/app-release.apk` (~25.8 MB), with
  `WEB_APP_URL = https://nutriscan-ai-kakk.onrender.com`. It is signed with the
  debug key (installable, not publishable) because no `keystore.properties`
  was supplied — create one for Play Store signing.
- Final backend suite re-run after deployment: **151 passed**.
  (<https://dashboard.render.com/web/srv-dcepe7o473hc738o0mig>)
- `TRUSTED_HOSTS` and `CORS_ORIGINS` must use **`nutriscan-ai-kakk.onrender.com`**,
  not `nutriscan-ai.onrender.com`. Supabase redirect URLs / Site URL must use
  the same hostname. The Android release URL default has been updated to match.

## 1. Supabase — free project (your step)

1. Open <https://supabase.com> → **Sign in** (GitHub is easiest) → **New project**.
2. Name: `nutriscan-ai`. Generate a database password and **save it** (you may
   never need it, but keep it). Region: nearest to you (e.g. Singapore/Mumbai).
   Plan: **Free**. Click **Create project** and wait for provisioning (~1–2 min).
3. **SQL Editor → New query** → paste the entire contents of
   `database/schema.sql` → **Run**.
4. **New query** → paste `database/policies.sql` → **Run**.
   ⚠️ RLS is mandatory; the app is not safe without it.
5. **New query → paste `database/grants_fix.sql` → Run.** In new projects,
   tables created by the SQL Editor are not auto-granted to the API roles;
   without this the service-role key gets `403 permission denied for table`.
6. Verify RLS in a new query:

   ```sql
   select tablename, rowsecurity from pg_tables where schemaname = 'public';
   ```

   `profiles` and `scans` must both show `true`.
7. **Skip `database/seed_demo.sql`** — it is demo data only.
8. Sign-in choice (pick one):
   - **Easiest / no extra credentials:** use the **email magic link** button on
     the login page. Supabase Email auth is enabled by default. Free-tier email
     sending is rate-limited, which is fine for a project demo.
   - **Google sign-in (optional):** Google Cloud Console → OAuth client ID
     (Web) → authorised redirect
     `https://<PROJECT-REF>.supabase.co/auth/v1/callback`; then Supabase →
     **Authentication → Providers → Google** → paste Client ID/Secret → enable.
     Also set **Authentication → URL Configuration**: Site URL
     `https://nutriscan-ai.onrender.com` and redirect URLs
     `https://nutriscan-ai.onrender.com/**`.
8. From **Project Settings → API** copy:
   - **Project URL** → `SUPABASE_URL`
   - **anon public key** → `SUPABASE_ANON_KEY`
   - **service_role secret key** → `SUPABASE_SERVICE_ROLE_KEY` (server only)
9. From **Project Settings → API → JWT Settings** copy the **JWT secret** →
   `SUPABASE_JWT_SECRET`. If your new project uses asymmetric signing keys
   instead, leave it blank — the backend derives the JWKS URL automatically.

> Free-tier note: Supabase pauses free projects after a period of inactivity;
> the first request after a pause takes longer. Confirm the exact policy in your
> dashboard, and keep the project warm before a demo.

## 2. NVIDIA NIM API key — free (your step)

1. Open <https://build.nvidia.com> → sign in (free account).
2. Go to **API keys** (or **Models → get API key**) → **Generate API key**.
3. Copy the `nvapi-...` key and send it to me. Without it the deployed app still
   works, but every assessment is labelled **rule-based**.

## 3. GitHub repository — free (your step)

1. Open <https://github.com> → **New repository**.
2. Name it `nutriscan-ai` (any name works). Public or private — both fine.
3. **Do NOT** tick "Add a README", ".gitignore" or a license — it must be empty.
4. Click **Create repository** and paste the clone URL back to me:
   `https://github.com/<your-username>/nutriscan-ai.git`
5. I will push the prepared commit from your machine.

## 4. Render deployment — free (after steps 1–3)

1. Sign in at <https://render.com> with GitHub → **New → Blueprint** → select
   the repository.
2. Service name: `nutriscan-ai` (this fixes the URL:
   `https://nutriscan-ai.onrender.com`). Tell me if you choose a different name.
3. Render reads `render.yaml`. Fill every `sync: false` variable using
   `.env.production` (root, git-ignored) and the credentials you sent me.
   Critical ones:
   - `FLASK_SECRET_KEY` = the generated value in `.env.production`
   - `TRUSTED_HOSTS` = `nutriscan-ai.onrender.com`
   - `CORS_ORIGINS` = `https://nutriscan-ai.onrender.com`
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`,
     `SUPABASE_JWT_SECRET` (or `SUPABASE_JWKS_URL`)
   - `NVIDIA_API_KEY`
   - `OFF_USER_AGENT` (set a real contact email)
4. Click **Apply** and wait for the first deploy (a few minutes).
   `ALLOW_DEMO_MODE=false`, `ALLOW_MEMORY_DB=false`, `ENVIRONMENT=production`
   are already set in `render.yaml` — do not change them.

## 5. Verify the live service

```bash
curl https://nutriscan-ai-kakk.onrender.com/api/health
curl https://nutriscan-ai-kakk.onrender.com/api/ready
```

Expect `"status": "ok"`, `ready` = `200` with `"storage": "ok"`, and
`dependencies.storage = "supabase"`. Then open the site, sign in with the email
magic link (or Google, if configured), scan/search a product, and confirm it
appears in history.

> Product data: Open Food Facts is the primary live source. For products with
> missing nutrients, an optional free USDA FoodData Central key
> (`USDA_FDC_API_KEY`, https://api.data.gov/signup/) enables verified-nutrition
> enrichment/fallback. The browser camera scanner (barcode + QR) is on the
> Dashboard and Analysis pages; keep the service worker at `nutriscan-v7` or newer.

> Free-tier note: Render free web services sleep after inactivity; the first
> request can take 30–60 s. The disk is ephemeral — that is why all data lives
> in Supabase.

## 6. Send me these values when ready

1. Supabase Project URL
2. Supabase anon key
3. Supabase service_role key
4. Supabase JWT secret — or "use JWKS"
5. NVIDIA `nvapi-...` key
6. GitHub repo URL
7. Chosen Render service name (default: `nutriscan-ai`)

Paste them in chat; I will place them **only** in the git-ignored
`.env.production` and never in a tracked file. If you prefer, fill
`.env.production` yourself and just send me the GitHub URL.
