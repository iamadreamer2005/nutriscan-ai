# Where to put your API keys

Your local configuration file is:

```text
backend/.env
```

Open it in any text editor and paste values after the `=` signs. It is already
prepared with safe local defaults, so the app runs without any keys at all.

> `backend/.env` is git-ignored. Never upload it, share it, or paste its contents
> into a report, screenshot, chat, or public repository.

## 1. Run locally with no keys (recommended first)

Leave these blank:

```env
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
SUPABASE_JWT_SECRET=
NVIDIA_API_KEY=
```

Keep `ALLOW_DEMO_MODE=true`. You get the local SQLite database, demo login, and
the rule-based analysis engine.

## 2. Add real sign-in with Supabase

In the Supabase dashboard open **Project Settings -> API** and copy:

| Dashboard value | Put it in `backend/.env` |
| --- | --- |
| Project URL | `SUPABASE_URL=https://your-project.supabase.co` |
| `anon` public key | `SUPABASE_ANON_KEY=...` |
| `service_role` secret key | `SUPABASE_SERVICE_ROLE_KEY=...` |
| JWT Secret (Settings -> API -> JWT Settings) | `SUPABASE_JWT_SECRET=...` |

If your Supabase project uses asymmetric JWT signing keys (RS256/ES256), you can
leave `SUPABASE_JWT_SECRET` blank. The server derives the JWKS URL from
`SUPABASE_URL`, or you can set `SUPABASE_JWKS_URL` explicitly.

After configuring Supabase, set:

```env
ALLOW_DEMO_MODE=false
```

For a real deployment also set a strong `FLASK_SECRET_KEY`, exact
`CORS_ORIGINS`, and `ENVIRONMENT=production`. Production startup refuses to run
with demo mode enabled or missing secrets.

## 3. Add AI analysis with NVIDIA NIM

1. Create a key at <https://build.nvidia.com>.
2. Paste it here:

```env
NVIDIA_API_KEY=nvapi-your-key-here
```

Without this key the app still works using the deterministic rule-based
analysis. The key is read only by the backend and is never sent to the browser
or the Android app.

## 4. Generate strong local secrets (optional)

PowerShell:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Use the output for `FLASK_SECRET_KEY` and a separate output for
`DEMO_JWT_SECRET`.

## 5. Restart after editing

Close the backend window and run:

```text
first_run.bat
```

Then open <http://localhost:5000>. Check `http://localhost:5000/api/health` to
confirm whether storage, AI, and demo mode are configured.

## Do not commit

The repository ignores `backend/.env`. Only `backend/.env.example` (placeholder
values, no secrets) should ever be committed or shared.
