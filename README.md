# DarkGuard AI

DarkGuard AI is a multi-tenant SaaS platform that detects, documents and tracks remediation of potential dark patterns on websites a business is authorised to test. The first rule pack covers India's CCPA Guidelines for Prevention and Regulation of Dark Patterns, 2023.

> Findings are **potential** dark patterns for human review. The product never declares a legal violation. The India rule pack is marked **DRAFT**. Every category name, definition and annexure reference must be verified against the official Gazette text by qualified counsel before production use.

The product blueprint is in [`docs/blueprint/`](docs/blueprint/DarkGuard-AI-Product-Blueprint-v0.1.md).

## What works today (release 0.1)

| Area | Status |
| --- | --- |
| Registration, email verification, password reset, login lockout, TOTP MFA (enforced for owner/admin/compliance head/legal roles), refresh-token rotation with reuse detection, session list and revoke | Built, tested |
| Organisations (multi-org users, GSTIN validation), invitations, 13 roles, permission catalogue, assigned-only roles, time-boxed access, API keys with scopes | Built, tested |
| Tenant isolation: API org scoping **plus** Postgres row-level security on every tenant table | Built, tested (API and raw-SQL tests) |
| Hash-chained, append-only audit log (DB function + trigger), search, CSV export, chain verification | Built, tested |
| Digital assets: 10 types; ownership verification by DNS TXT, meta tag or well-known file; authorisation letter upload; encrypted test credentials | Built, tested |
| Playwright scan engine: URL, crawl, and scripted journeys (checkout, subscription/cancellation). SSRF guard on every request, payment submission blocked, CAPTCHA/bot walls stop the scan, downloads refused, PII masked in screenshots/DOM/text | Built, tested against the demo shop |
| Detection: **Drip Pricing, Basket Sneaking, False Urgency, Confirm Shaming, Subscription Trap**. Each is an independent rule set with positive, negative and edge-case tests; INSUFFICIENT_EVIDENCE notes; legal-review flags | Built, tested |
| Multi-provider AI: OpenAI, Anthropic Claude, Google Gemini (API key or Vertex), Azure OpenAI, Claude in Microsoft Foundry, other Microsoft Foundry models (Model Inference API). API key or Entra ID auth for Azure/Foundry | Built; request shapes unit-tested with faked SDK clients. **Not tested against live provider accounts** (no keys in this environment) |
| Evidence: SHA-256 at capture, re-verified on every download, access log, ZIP export with hash manifest, retention job | Built, tested |
| Risk scoring with per-factor explanation; findings workflow with full state machine and history; assignment with SLA; comments; remediation with maker-checker, retest and before/after | Built, tested end to end |
| Continuous monitoring: scheduled scans (Celery beat), scan-to-scan diff, reopening a resolved finding when the pattern returns, de-duplicated notifications (in-app + email) | Built; scheduler logic not covered by automated tests |
| Reports: Executive Summary, Assessment, Open Findings, Remediation and Audit Trail reports, in PDF and Excel | Built, tested |
| Marketplaces: Shopify (Admin GraphQL), WooCommerce (REST), Amazon SP-API, and Flipkart Seller API via official APIs; Myntra/Meesho via manual evidence or authorised public inspection | Built; tested with mocked HTTP. Amazon and Flipkart endpoints are marked to re-verify in their partner portals |
| Dashboard with filters and drill-down, Super Admin panel (orgs, plans, jobs, health, AI usage, authorisation review) | Built |
| **Compliance Checklists**: product reviews against Legal Metrology, FSSAI, Consumer Protection / E-Commerce and Cosmetics checkpoints (18 items from the customer's review table; submitted references kept, suggested references marked "to verify"), owners, evidence uploads, maker-checker decisions, automatic product-page checks, sign-off, PDF/Excel reports. **Checkpoint library** per organization: add custom checkpoints (also under new frameworks), edit wording, switch built-in ones off/on, restore; add or remove checkpoints inside a review. Reviews keep a copy of each checkpoint | Built, tested |
| React frontend covering all 16 navigation sections plus Super Admin | Built, type-checks, and the main flow was driven end to end in a browser |

### Not built yet (planned, see blueprint section 16)

- The remaining 8 detection categories. Detectors exist for 5; the rule pack lists all 13.
- Mobile app scanning (Appium), change-triggered/visual-diff scans, authenticated SSO journeys.
- SSO/SAML, custom roles UI, approval workflow for sensitive Super Admin actions.
- 7 further report types, white-label templates, Slack/Teams/webhooks/Jira.
- Live Razorpay billing. Plan changes are recorded as `pending_payment` and activated by a platform admin.
- A signed evidence manifest (the ZIP carries a SHA-256 of the manifest, not a signature).
- EU/US rule packs.

## Architecture

```text
frontend/      React + Vite + TypeScript + Tailwind (all screens)
backend/
  app/api/          FastAPI routers (auth, orgs, assets, scans, findings, evidence, remediation, reports, ai, marketplaces, admin)
  app/core/         config, DB + tenant context, security, permissions, audit chain, crypto, notifications
  app/scanner/      Playwright journey runner, extraction script, SSRF guard
  app/detection/    per-category detectors, pipeline, risk model
  app/ai/           provider adapters + prompts (rules decide; AI only scores text and writes explanations)
  app/marketplaces/ connectors + sync
  app/evidence/     hashed object storage (local or S3)
  app/reports/      PDF / Excel builders
  app/rulepacks/    versioned regulatory packs (JSON)
  app/workers/      Celery tasks, scan runner, scheduler
  migrations/       Alembic (schema, RLS policies, audit function)
  tests/            pytest: auth, RBAC, tenant isolation, detectors, AI adapters, marketplaces, end-to-end scans
demo-shop/     deliberately deceptive local test site (demo data) with a "fixed" mode for retests
```

Three Postgres roles: `darkguard_owner` runs migrations, `darkguard_app` serves requests and is subject to RLS, and `darkguard_system` is used only by the scheduler and retention jobs. It reads across tenants through dedicated RLS policies, so no superuser or BYPASSRLS privilege is needed (this works on managed Postgres).

## Run locally

Requirements: Python 3.12+, Node 20+, PostgreSQL 16, Redis 7, and Chromium for Playwright.

```bash
python -m venv .venv && . .venv/bin/activate
```

```bash
pip install -r backend/requirements.txt && python -m playwright install chromium
```

```bash
cd backend && PGHOST=localhost PGUSER=postgres ./scripts/bootstrap_db.sh && alembic upgrade head
```

Start the API. `DG_CELERY_EAGER=true` runs scans in-process, so no worker is needed for local use:

```bash
cd backend && DG_CELERY_EAGER=true DG_ALLOW_PRIVATE_TARGETS=true uvicorn app.main:app --port 8000
```

Start the demo shop (optional, for trying scans):

```bash
python demo-shop/server.py --port 8765
```

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:5173 and register. Outside production, verification tokens are shown in the UI because no email server is configured. Add the asset `http://localhost:8765`, verify it with the well-known file method, and start a "Checkout journey" scan. The demo shop's token can be set with `curl -X POST localhost:8765/__demo/token -d <token>`.

With workers instead of eager mode:

```bash
cd backend && celery -A app.workers.celery_app worker -Q scans,default,celery -l info
```

```bash
cd backend && celery -A app.workers.celery_app beat -l info
```

API docs are served at http://localhost:8000/api/docs.

### Hosting (Vercel + container backend)

The root `Dockerfile` builds one image with the website and the API, so a single free Render web service runs the whole app (Vercel optional). Quick steps: [`docs/DEPLOY_STEPS.md`](docs/DEPLOY_STEPS.md). Full guide: [`docs/DEPLOY_VERCEL.md`](docs/DEPLOY_VERCEL.md). It uses `frontend/vercel.json` and the Render Blueprints `render.yaml` (free) and `render-full.yaml` (paid).

### Docker

`docker-compose.yml` defines postgres, redis, migrate, api, worker, beat and web (plus `demo-shop` under the `demo` profile). Copy `.env.example` to `.env` and fill in the secrets first. These images were not built in the environment where this release was written (no Docker daemon there), so treat the first `docker compose up --build` as unverified.

## Tests

```bash
cd backend && python -m pytest -q
```

The suite creates a `darkguard_test` database through the real migration (RLS included) and runs real Chromium scans against the demo shop. It currently has 55 passing tests.

## AI providers

Each organisation configures its own providers under **Integrations & AI**. Keys are encrypted with `DG_SECRETS_KEY`, are write-only, and every call is logged in `ai_runs` with provider, model, prompt version, tokens, cost and outcome.

| Provider | Settings | Notes |
| --- | --- | --- |
| Anthropic Claude | API key; model defaults to `claude-opus-5-5` | Structured outputs, low effort for classification, server-side refusal fallbacks |
| OpenAI | API key, model | Strict JSON-schema response format |
| Google Gemini | API key (or Vertex project + location), model | JSON-schema response |
| Azure OpenAI | endpoint, api_version, deployment; API key or Entra ID | |
| Claude in Microsoft Foundry | resource name; API key or Entra ID | `AnthropicFoundry` client; refusals fall back to rule-only output |
| Microsoft Foundry models | inference endpoint, model; API key or Entra ID | Azure AI Model Inference API (`azure-ai-inference`) |

Scanned page text is treated as untrusted data. AI output must match a schema, may only reference known snippet IDs, and is rejected if it uses legal-conclusion wording. When that happens the product uses template text instead. Costs are computed from published Claude rates; for other providers, set `price_in_per_mtok` / `price_out_per_mtok` on the config.

## Security notes

- Passwords use Argon2id. Access JWTs last 10 minutes and are held in memory; refresh tokens are HttpOnly, SameSite=Strict, rotated, and an old token presented again revokes the session family.
- Authorisation is enforced in the API on every route and again by Postgres RLS.
- The scanner resolves and checks every request (private, loopback, link-local and metadata IPs blocked) and only navigates to the asset's domains. It never submits payments and stops at CAPTCHAs.
- Secrets never appear in API responses or audit logs.
- Not yet done: penetration test, dependency-scanning gate in CI, production secret management. No certification is claimed.
