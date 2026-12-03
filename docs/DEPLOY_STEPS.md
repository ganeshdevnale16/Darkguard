# Deploy DarkGuard: quick steps (free setup)

Free Neon database + one free Render web service (backend) + Vercel (frontend).
For more detail, the paid setup and troubleshooting, see [DEPLOY_VERCEL.md](DEPLOY_VERCEL.md).

## 1. Neon database

1. Sign up at neon.tech and click **Create project**: region Asia Pacific (Singapore), Postgres 16.
2. Click **Connect** and copy the connection string, for example:
   `postgresql://neondb_owner:XXXX@ep-cool-name-123456.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`
   - **NEON_CONNECTION_STRING** is the whole string.
   - **NEON_HOST** is only the part between `@` and `/neondb` (e.g. `ep-cool-name-123456.ap-southeast-1.aws.neon.tech`).

## 2. Render env file

Generate the file (fresh secrets, saved in the git-ignored `deploy/secrets/` folder):

```bash
python deploy/make_render_env.py
```

Open `deploy/secrets/render.env` and change only these:

| Find | Replace with | Times |
| --- | --- | --- |
| `NEON_CONNECTION_STRING` | the whole Neon string | 1 |
| `NEON_HOST` | only the host part | 3 |

Do not change the other lines. Keep a private copy of `DG_SECRETS_KEY`: without it, stored AI and marketplace keys can't be read. Never commit this file. A placeholder version is in `deploy/render.env.example.json`.

## 3. Render (backend)

1. Sign up at render.com with GitHub and allow access to the **Darkguard** repo.
2. Either choose **New → Blueprint** and pick the repo (it uses `render.yaml`, the free setup), or choose **New → Web Service** and fill in:
   - Name `darkguard-api`, Region Singapore, Branch `main`
   - Root Directory `backend`, Language **Docker**, Instance **Free**
   - Advanced → Health Check Path `/api/health`
3. **Environment → Add from .env** and paste the edited `render.env` (11 variables).
4. Create or deploy. The first build takes 10–15 minutes.
5. The logs should show `roles and database neondb ready` and `migrations applied`.
6. `https://<your-service>.onrender.com/api/health` should return `{"status":"ok"}`.

## 4. Vercel (frontend)

1. In `frontend/vercel.json`, set the `/api` destination to your Render URL and commit:
   ```json
   { "source": "/api/:path*", "destination": "https://<your-service>.onrender.com/api/:path*" }
   ```
2. In Vercel choose **Add New → Project**, import **Darkguard**, and set **Root Directory** to `frontend`.
3. **Environment variables: none.** `deploy/vercel.env.example.json` is intentionally `{}`.
4. Click **Deploy** and open your `*.vercel.app` site.

## 5. Optional Render variables

Email (needed so verification emails arrive):

```text
DG_MAIL_BACKEND=smtp
DG_SMTP_HOST=<smtp host>
DG_SMTP_PORT=587
DG_SMTP_USER=<smtp login>
DG_SMTP_PASSWORD=<smtp password>
DG_MAIL_FROM=no-reply@yourdomain.com
```

Keep evidence after restarts (free storage from Supabase Storage or Cloudflare R2):

```text
DG_EVIDENCE_BACKEND=s3
DG_S3_BUCKET=<bucket>
DG_S3_REGION=<region>
DG_S3_ENDPOINT_URL=<S3 endpoint>
AWS_ACCESS_KEY_ID=<key>
AWS_SECRET_ACCESS_KEY=<secret>
```

## 6. First use

1. Register on the Vercel site, create your organization, and set up MFA (Settings).
2. Optional Super Admin: run this in Neon's SQL Editor:
   `UPDATE users SET is_platform_admin = true WHERE email = 'you@yourcompany.com';`
3. Under Integrations & AI, add an AI key and click Test. Under Digital Assets, add and verify your site, then run a scan.

## Free-setup limits

- The service sleeps after ~15 minutes idle (first visit takes ~1 minute).
- 512 MB RAM, so run one scan at a time.
- No scheduled scans.
- Evidence is wiped on restart unless you add the S3 variables.
