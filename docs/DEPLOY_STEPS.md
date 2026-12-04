# Deploy DarkGuard on Render (free): step by step

One free Render web service runs the **whole app** (website + API + scanner). The database is a free
Neon Postgres. Vercel is optional and not needed.

You set **one value by hand**: your Neon connection string. Everything else is generated or fixed.

## 1. Neon database

1. Sign up at neon.tech, then **Create project** (any region; pick the same area as your Render region).
2. On the dashboard, open **Connect** and copy the **connection string**. With or without "Connection pooling" both
   work: DarkGuard switches a `-pooler` host to the direct host automatically.
3. Keep it private. If it was ever shown in a screenshot or chat, click **Reset password** in Neon and copy the new one.

## 2a. New service on Render (recommended)

1. Sign up at render.com with GitHub and allow access to the **Darkguard** repo.
2. **New → Blueprint**, pick the repo. Render reads `render.yaml` and shows **one free web service** named `darkguard`.
3. It asks for **one value**: `DG_DATABASE_ADMIN_URL`. Paste the Neon connection string.
4. Click **Apply**. The first build takes about 10–15 minutes.

## 2b. Or fix the service you already created

Open the service → **Settings**:

| Setting | Value |
| --- | --- |
| Root Directory | **empty** (delete `backend`) |
| Dockerfile Path | `./Dockerfile` |
| Docker Build Context Directory | `.` |
| Branch | `main` |
| Instance Type | Free |
| Health Check Path | `/api/health` |

Then **Environment**: delete everything and add exactly these 7 (or paste `deploy/secrets/render-free.env`
after running `python deploy/make_render_env.py`):

| Key | Value |
| --- | --- |
| `DG_ENV` | `production` |
| `DG_CELERY_EAGER` | `true` |
| `DG_AUTO_MIGRATE` | `true` |
| `DG_COOKIE_SECURE` | `true` |
| `DG_ENFORCE_MFA` | `false` (MFA optional; set `true` to require it for owners and admins) |
| `DG_SECRETS_KEY` | any long random string (40+ characters). Click "Generate" in Render, or use the file. Keep a copy |
| `DG_DATABASE_ADMIN_URL` | your Neon connection string |

You do **not** need `DG_DATABASE_URL`, `DG_DATABASE_OWNER_URL`, `DG_DATABASE_SYSTEM_URL` or `DG_JWT_SECRET` any more.
They are derived from `DG_SECRETS_KEY` and the Neon string. Old values that still contain `NEON_HOST` are ignored.

Save, then **Manual Deploy → Deploy latest commit**.

## 3. Check it works

- The logs show `roles and database ... ready`, `migrations applied`, then `Uvicorn running`.
- `https://<your-service>.onrender.com/api/health` returns `{"status":"ok"}`.
- `https://<your-service>.onrender.com/` opens the DarkGuard sign-in page.

## 4. First use

1. Register and create your organization. Without an email service you are signed in straight away (no
   verification step). Once you add SMTP (step 5), new accounts must verify their email; set
   `DG_REQUIRE_EMAIL_VERIFICATION=false` to keep it off, or `true` to force it on.
2. Optional: set up MFA in Settings. It is required only if you set `DG_ENFORCE_MFA=true`.
3. Optional Super Admin: in Neon's **SQL Editor** run
   `UPDATE users SET is_platform_admin = true WHERE email = 'you@yourcompany.com';`

## Demo store and demo mode

To deploy the DeskNest demonstration store on Vercel and run a demo, see [DEMO_SCRIPT.md](DEMO_SCRIPT.md).
Settings → **Demo mode** creates a pre-filled sample organization.

## 5. Optional settings (Render → Environment)

Email (so verification and alert emails arrive):

```text
DG_MAIL_BACKEND=smtp
DG_SMTP_HOST=<smtp host>
DG_SMTP_PORT=587
DG_SMTP_USER=<smtp login>
DG_SMTP_PASSWORD=<smtp password>
DG_MAIL_FROM=no-reply@yourdomain.com
```

Keep evidence files after restarts (free Supabase Storage or Cloudflare R2):

```text
DG_EVIDENCE_BACKEND=s3
DG_S3_BUCKET=<bucket>
DG_S3_REGION=<region>
DG_S3_ENDPOINT_URL=<S3 endpoint>
AWS_ACCESS_KEY_ID=<key>
AWS_SECRET_ACCESS_KEY=<secret>
```

## 6. Vercel (optional)

Not needed: the Render service serves the website. If you still want the website on Vercel, set the `/api`
destination in `frontend/vercel.json` to your Render URL, import the repo in Vercel with **Root Directory**
`frontend`, and add **no** environment variables.

## Paid setup (scheduled scans, background workers)

Use **New → Blueprint** with the file path `render-full.yaml`. Environment files for each service:
`deploy/secrets/render-full-api.env`, `render-full-worker.env`, `render-full-scheduler.env`.

## Free-plan limits

The service sleeps after ~15 minutes idle (the first visit takes about a minute), has 512 MB RAM (one scan at a
time), runs no scheduled scans, and wipes evidence files on restart unless you add S3/R2 storage.

## Troubleshooting

| Log line | Fix |
| --- | --- |
| `DATABASE SETUP STOPPED: the database users ... already exist with a different password`, or `password authentication failed for user 'darkguard_app'` | Leftover users from an earlier setup. Create a **new Neon project** (or delete the roles `darkguard_app`, `darkguard_owner`, `darkguard_system` on Neon's Roles page), put the new connection string in `DG_DATABASE_ADMIN_URL`, and redeploy. Don't change `DG_SECRETS_KEY` afterwards |
| `missing "=" after "NEON_CONNECTION_STRING"` | `DG_DATABASE_ADMIN_URL` still holds the placeholder; paste the real Neon string |
| `password authentication failed for user "neondb_owner"` | The Neon string is wrong or its password was reset; copy it again |
| `DG_SECRETS_KEY must be set in production` | Add `DG_SECRETS_KEY` (any long random string) |
| `could not translate host name` | The Neon string was cut off when pasting; copy it again in full |
| Build fails at `npm` or `pip` | Send the red lines from the build log |

## Automatic monitoring (no clicks)

Once set up, DarkGuard checks everything on its own and you only read reports:

1. **Your website:** add it in Assets, verify it (DNS, file or meta tag), set **Scan frequency** to daily/weekly. Run one
   scan from a template (e.g. home → product → cart); the scheduled scans repeat that journey. Without a template the
   scheduled scan crawls up to 10 pages.
2. **Your marketplace seller accounts (Amazon SP-API, Flipkart Seller API, Shopify, WooCommerce):** connect them in
   Marketplaces with the official API credentials. Every connected account is re-synced and re-checked once a day.
3. **Results:** new findings show on the dashboard and in Notifications; download reports from Reports.

The free Render plan sleeps after 15 minutes without visits, and the scheduler only runs while it is awake. Keep it awake
with a free uptime monitor (e.g. UptimeRobot) that opens `https://<your-app>.onrender.com/api/health` every 10 minutes,
or use the paid setup (`render-full.yaml`) with a Celery beat worker.
