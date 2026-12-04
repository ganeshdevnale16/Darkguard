# Deploying DarkGuard AI (detailed guide)

> **Start with [DEPLOY_STEPS.md](DEPLOY_STEPS.md).** Since release 0.2, one Render service serves the website and the API, and the only database value you set is `DG_DATABASE_ADMIN_URL`: role URLs and the JWT secret are derived from `DG_SECRETS_KEY`. The manual role-URL steps below are still supported but no longer needed.

DarkGuard has two parts, and only one of them can run on Vercel.

| Part | Where | Why |
| --- | --- | --- |
| **Frontend** (React, `frontend/`) | **Vercel** | Static site; this is what Vercel is built for |
| **Backend** (FastAPI API, Celery worker and scheduler, Chromium scanner) | **A container host** such as Render (Blueprint included), Railway, Fly.io, AWS ECS or Azure Container Apps | Scans run real Chromium for minutes at a time, need background workers, Redis and Postgres. Vercel functions cannot run Chromium of this size, long jobs or Celery workers |

Vercel serves the UI and forwards every `/api/...` request to the backend (a rewrite in `frontend/vercel.json`). The browser therefore sees one site, which keeps the secure login cookie working.

```text
Browser ──► your-app.vercel.app ──(/api/* rewrite)──► darkguard-api (container)
                                                         ├── Postgres (row-level security)
                                                         ├── Redis ── Celery worker (Chromium) + scheduler
                                                         └── S3 / R2 bucket (evidence)
```

## Free trial on Render (no card)

The repo's default `render.yaml` is this free setup. The paid `render-full.yaml` asks for payment because Render has no free plan for background workers. The free setup runs everything in **one free web service** with a free **Neon** database.

| Limitation of the free setup | Why it matters |
| --- | --- |
| The service sleeps after ~15 minutes idle; the first visit takes ~1 minute to wake | Fine for trying it out |
| 512 MB RAM | Run one scan at a time; a big crawl may crash and need a retry |
| No scheduled scans | Scans run when you start them |
| Evidence is stored on the instance disk and is **wiped on every restart or redeploy** | Add a free storage bucket (Supabase Storage, or Cloudflare R2) for anything you need to keep |

**Step A: free database (Neon).**
1. Sign up at neon.tech, create a project (choose an Asia Pacific region close to your Render region), and copy the **connection string**. It looks like `postgresql://neondb_owner:XXXX@ep-....neon.tech/neondb?sslmode=require`.
2. Choose three passwords using **only letters and digits** (so they need no escaping in URLs): `pw1`, `pw2`, `pw3`.

**Step B: free web service on Render.** Either:
- **New → Blueprint**, select the repo (it uses `render.yaml`, the free setup, automatically); or
- **New → Web Service**, select the repo, Language **Docker**, Root Directory `backend`, Instance type **Free**, Health Check Path `/api/health`.

Set these environment variables (the Blueprint prompts for them):

| Key | Value |
| --- | --- |
| `DG_ENV` | `production` |
| `DG_CELERY_EAGER` | `true` (scans run inside the API; no worker needed) |
| `DG_AUTO_MIGRATE` | `true` (creates roles and tables on start; no Shell needed) |
| `DG_COOKIE_SECURE` | `true` |
| `DG_ENFORCE_MFA` | `true` |
| `DG_JWT_SECRET` | 48+ random characters |
| `DG_SECRETS_KEY` | output of `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (keep a copy) |
| `DG_DATABASE_ADMIN_URL` | the Neon connection string from Step A |
| `DG_DATABASE_OWNER_URL` | `postgresql+psycopg://darkguard_owner:pw1@<neon-host>/neondb?sslmode=require` |
| `DG_DATABASE_URL` | `postgresql+psycopg://darkguard_app:pw2@<neon-host>/neondb?sslmode=require` |
| `DG_DATABASE_SYSTEM_URL` | `postgresql+psycopg://darkguard_system:pw3@<neon-host>/neondb?sslmode=require` |

`<neon-host>` is the part after `@` and before `/neondb` in the Neon string (for example `ep-cool-name-123456.ap-southeast-1.aws.neon.tech`).

Optional, to keep evidence across restarts: `DG_EVIDENCE_BACKEND=s3`, `DG_S3_BUCKET`, `DG_S3_REGION`, `DG_S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` from Supabase Storage (S3 connection settings) or Cloudflare R2.

**Step C.** Deploy. In the Render logs you should see `roles and database neondb ready` and `migrations applied`, then `https://<your-service>.onrender.com/api/health` returns `{"status":"ok"}`.

**Step D.** Continue with [Step 2](#step-2-point-the-frontend-at-your-backend) (edit `frontend/vercel.json`) and [Step 3](#step-3-deploy-the-frontend-on-vercel) (Vercel) below.

When you outgrow the trial, move to the full setup (Step 1) by turning `DG_CELERY_EAGER` off and adding the worker and scheduler.

## What you need (full setup)

- A GitHub account with this repo, plus a Vercel account and a Render account (or another container host)
- A Postgres 16 database whose admin user can create roles. Render, Neon, Supabase and AWS RDS all allow this.
- An S3 bucket, or an S3-compatible one such as Cloudflare R2, for evidence. Container disks are wiped on redeploy, and the API and worker must share the files.

## Step 1: deploy the backend on Render

1. In Render choose **New → Blueprint**, pick this repository, and Render reads the file path you give. Set it to `render-full.yaml` for this paid setup. It creates `darkguard-api` (web), `darkguard-worker`, `darkguard-scheduler`, `darkguard-redis` and the `darkguard-db` Postgres database.
2. When Render asks for the `sync: false` values, generate the secrets first:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

   Use the output as `DG_SECRETS_KEY` and keep it safe: losing it makes stored provider and marketplace keys unreadable. Fill the S3 values (`DG_S3_BUCKET`, `DG_S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `DG_S3_ENDPOINT_URL` only for R2 or MinIO). Leave the three `DG_DATABASE_*` values blank for now.
3. **Create the database roles and tables.** Open the `darkguard-db` page in Render and copy its *External* connection details. Then, on your computer, inside `backend/` with the Python requirements installed, run the commands below. Use three strong passwords of your choice in place of `pw1`, `pw2`, `pw3`, and Render's admin user, password and host for the `PG*` values.

```bash
export DG_OWNER_DB_PASSWORD=pw1 DG_APP_DB_PASSWORD=pw2 DG_SYSTEM_DB_PASSWORD=pw3
```

```bash
PGHOST=<render-host> PGUSER=<render-admin-user> PGPASSWORD=<render-admin-password> PGSSLMODE=require PGADMIN_DB=darkguard ./scripts/bootstrap_db.sh darkguard
```

```bash
DG_DATABASE_OWNER_URL="postgresql+psycopg://darkguard_owner:pw1@<render-host>:5432/darkguard?sslmode=require" alembic upgrade head
```

4. Back in Render, set these on **each** of `darkguard-api`, `darkguard-worker` and `darkguard-scheduler` (all three need the same values). Use the database's **internal** host here.
   - `DG_DATABASE_URL` = `postgresql+psycopg://darkguard_app:pw2@<internal-host>:5432/darkguard`
   - `DG_DATABASE_OWNER_URL` = `postgresql+psycopg://darkguard_owner:pw1@<internal-host>:5432/darkguard`
   - `DG_DATABASE_SYSTEM_URL` = `postgresql+psycopg://darkguard_system:pw3@<internal-host>:5432/darkguard`
5. Redeploy all three services. Open `https://<your-api>.onrender.com/api/health`; it should return `{"status":"ok"}`.

Other container hosts work the same way. Build `backend/Dockerfile` three times with different start commands: the default for the API, `celery -A app.workers.celery_app worker -Q scans,default,celery -l info` for the worker, and `celery -A app.workers.celery_app beat -l info` for the scheduler. Give all three the same environment variables (see `.env.example`).

## Step 2: point the frontend at your backend

Edit **one line** in `frontend/vercel.json` so the destination is your API's address, then commit and push:

```json
{ "source": "/api/:path*", "destination": "https://YOUR-API-HOST/api/:path*" }
```

The file currently points at `https://darkguard-api.onrender.com`. That is Render's default address for a service named `darkguard-api`, but Render adds a suffix if the name is taken, so check your service's URL.

## Step 3: deploy the frontend on Vercel

1. In Vercel choose **Add New → Project** and import the GitHub repository.
2. Set **Root Directory** to `frontend`. This is important: the repo root is not the app. Vercel detects Vite and reads the build settings from `frontend/vercel.json`. You do not need any environment variables on Vercel.
3. Click **Deploy**. When it finishes, open the `*.vercel.app` URL.
4. Optional: add your own domain under **Settings → Domains**.

## Step 4: first sign-in and checks

1. Register on the Vercel URL. In production, verification and invitation tokens are sent by email, so configure email first. Set on the backend: `DG_MAIL_BACKEND=smtp`, `DG_SMTP_HOST`, `DG_SMTP_PORT`, `DG_SMTP_USER`, `DG_SMTP_PASSWORD`, `DG_MAIL_FROM` (any SMTP service, e.g. Amazon SES, SendGrid, Brevo).
2. Owners, admins, compliance heads and legal reviewers must set up MFA (Settings → Multi-factor authentication) and sign in again before they can open an organisation.
3. To make yourself the platform Super Admin, run this once against the database as the admin user:

```bash
psql "postgresql://<admin-user>:<admin-password>@<render-host>:5432/darkguard?sslmode=require" -c "UPDATE users SET is_platform_admin = true WHERE email = 'you@yourcompany.com'"
```

4. Under **Integrations & AI**, add your AI provider key(s) and press **Test**. Under **Digital Assets**, add your site, verify ownership, then run a scan.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Vercel page loads, but sign-in fails with a network error | The `/api` rewrite in `frontend/vercel.json` points at the wrong host, or the API is down. Check `https://<your-vercel-app>/api/health` |
| Refreshing a page such as `/findings` gives 404 | Root Directory is not `frontend`, so `vercel.json` was not read |
| Scans stay in "queued" | The worker is not running, or it uses a different `DG_REDIS_URL` from the API |
| `permission denied` or empty lists right after deploy | Migrations were not run, or a `DG_DATABASE_*` URL uses the wrong role. The API must use `darkguard_app`, never the admin user |
| Evidence images missing after a redeploy | `DG_EVIDENCE_BACKEND` is `local`; switch it to `s3` with a bucket |
| Scan fails with `blocked_target` | The URL is not on the verified asset's domain, or it resolves to a private address. This is intended |

## Costs and limits to know

- Render needs paid instance types for the worker and scheduler. Chromium needs about 1 GB of RAM per concurrent scan.
- Vercel's free plan is fine for the frontend. API calls go through Vercel's proxy, which may apply its own request-size or timeout limits; scans themselves run in the background worker, so only large evidence uploads (the API accepts up to 15 MB) could be affected. Check Vercel's current limits for proxied rewrites if an upload fails.
- Evidence and audit logs are retained per organisation (Organization → retention); set bucket lifecycle rules to match.
