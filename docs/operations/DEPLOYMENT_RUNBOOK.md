# Deployment Runbook
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Scope | Staging & Production deployment procedures (no live deployment executed in Phase 8) |
| Prerequisite Gate | Complete all pending items in [RELEASE_CHECKLIST.md](../RELEASE_CHECKLIST.md) and [RISK_ACCEPTANCE.md](../security/RISK_ACCEPTANCE.md) |

---

## 1. Environment Variable Matrix (Matches `backend/app/core/config.py`)

> [!IMPORTANT]
> Never commit `.env` files or inject production credentials into local workstations. Manage staging/production values exclusively in your platform's secret manager.

| Variable | Dev Default | Staging / Production Rule | Notes |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | **`staging` or `production`** | Enforces hardened cookie, debug, email, and key-ring validators at startup |
| `APP_DEBUG` | `false` | **`false`** (enforced) | Disables `/docs` and verbose errors |
| `API_PREFIX` | `/api/v1` | `/api/v1` | Matches `contracts/openapi.yaml` |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Exact HTTPS origin | Used for OIDC callback redirects |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Exact HTTPS allowlist (no `*`) | Wildcards rejected at startup |
| `TRUSTED_PROXY_CIDRS` | `""` | Explicit ingress/LB CIDRs | Required so `X-Forwarded-For` cannot be spoofed |
| `SESSION_COOKIE_NAME` | `dev_session` | **`__Host-session`** (enforced) | `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, no `Domain` |
| `CSRF_COOKIE_NAME` | `csrf_token` | **`__Host-csrf`** (enforced) | `Secure`, `SameSite=Lax`, `Path=/`, no `Domain` |
| `OIDC_FLOW_COOKIE_NAME` | `oidc_flow` | **`__Host-oidc_flow`** (enforced) | `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, `Max-Age=600` |
| `COOKIE_SECURE` | `false` | **`true`** (enforced) | Requires HTTPS termination |
| `DATABASE_URL` | `""` | Neon pooled TLS URI | Runtime app connection |
| `DATABASE_MIGRATION_URL` | `""` | Neon direct TLS URI | Used solely during Alembic migration step |
| `GOOGLE_OIDC_CLIENT_ID` | `""` | Managed secret | From Google Cloud OAuth consent screen |
| `GOOGLE_OIDC_CLIENT_SECRET` | `""` | Managed secret | Never log or expose to frontend |
| `GOOGLE_OIDC_REDIRECT_URI` | `http://localhost:8000/...` | Exact HTTPS callback URI | Must match Google console allowlist |
| `OTP_ACTIVE_HMAC_KEY_ID` | `otp_k1` | Must exist in `OTP_HMAC_KEYS_JSON` | Supports zero-downtime key rotation |
| `OTP_HMAC_KEYS_JSON` | `""` | JSON map of key ID -> CSPRNG pepper | Keep retiring key until OTP TTL expires |
| `EMAIL_PROVIDER` | `mailpit` | **Cannot be `memory`/`stub`** (enforced) | Staging pick (`DEC-05`): `resend` (Brevo SMTP fallback via `smtp`) |
| `RESEND_API_KEY` | `""` | Required when `EMAIL_PROVIDER=resend` | Managed secret; never log API keys or OTPs |
| `EMAIL_FROM_ADDRESS` | `no-reply@example.com` | Verified sender domain | Resend requires custom domain SPF/DKIM for arbitrary recipients |
| `LLM_PROVIDER` | `mock` | `mock` (offline) or `gemini` (staging opt-in) | Staging pick (`DEC-02`): Google Gemini API (AI Studio free tier) |
| `GEMINI_API_KEY` | `""` | Required when `LLM_PROVIDER=gemini` | Managed secret; sent via `x-goog-api-key` header only |
| `GEMINI_MODEL_DEFAULT` | `gemini-3.8-flash` | Non-deprecated Gemini Flash model | Avoid deprecated `2.5` models |
| `GEMINI_MODEL_LIGHT` | `gemini-3.8-flash-lite` | Optional lighter model | Used for Preference / Validation Checklist agents |
| `GEMINI_TIMEOUT_SECONDS` | `45` | `5`–`120` | Per-call timeout before bounded backoff retry |
| `AI_PROVIDER` | `mock` | `mock` (legacy/admin metadata field) | Preserved for existing `/admin/health` compatibility |
| `OBJECT_STORAGE_PROVIDER` | `local` | `local` (offline) or `s3` (staging opt-in) | Staging pick (`DEC-04`): Neon Object Storage (Backblaze B2 fallback) |
| `S3_BUCKET` | `""` | Required when `OBJECT_STORAGE_PROVIDER=s3` | Private bucket only (block public ACLs) |
| `AWS_ENDPOINT_URL_S3` | `""` | Required when `OBJECT_STORAGE_PROVIDER=s3` | HTTPS endpoint in staging/prod; path-style + SigV4 enforced |
| `AWS_REGION` | `aws-us-east-1` | Required when `OBJECT_STORAGE_PROVIDER=s3` | Neon regions: `aws-us-east-2`, `aws-us-east-1`, `aws-eu-central-1`, `aws-ap-southeast-1` |
| `AWS_ACCESS_KEY_ID` | `""` | Required when `OBJECT_STORAGE_PROVIDER=s3` | Managed secret; least-privilege bucket IAM |
| `AWS_SECRET_ACCESS_KEY` | `""` | Required when `OBJECT_STORAGE_PROVIDER=s3` | Managed secret; never log or expose |
| `OBJECT_STORAGE_BACKEND` | `local` | `local` (legacy field) | Preserved for backwards compatibility |
| `LOCAL_STORAGE_ROOT` | tempdir | N/A when `OBJECT_STORAGE_PROVIDER=s3` | Alias in `.env.example`: `STORAGE_LOCAL_DIR` |
| `DOC_PARSE_CPU_LIMIT_S` | `10` | `10` | Alias in `.env.example`: `PARSER_CPU_SECONDS` |
| `DOC_PARSE_MEMORY_LIMIT_MB` | `512` | `512` | Alias in `.env.example`: `PARSER_MEMORY_MB` |
| `DOC_PARSE_TIMEOUT_S` | `15` | `15` | Alias in `.env.example`: `PARSER_TIMEOUT_SECONDS` |
| `VITE_API_BASE_URL` | `/api/v1` | Same-origin `/api/v1` (recommended) | Public Vite build arg; **never** store secrets here |

---

## 2. Same-Registrable-Site Cookie & Proxy Topology (`DEC-14`)

> **Staging Vendor Picks (Approved — Not Yet Deployed):**
> - **LLM (`DEC-02`):** Google Gemini API (AI Studio free tier, no card, hard HTTP `429` cap; configurable non-deprecated model IDs via `GEMINI_MODEL_DEFAULT` / `GEMINI_MODEL_LIGHT`).
> - **Object Storage (`DEC-04`):** Neon Object Storage (5 GB included on Neon Free, no card, S3-compatible, private buckets, path-style addressing, SigV4 only; supported regions `aws-us-east-2`, `aws-us-east-1`, `aws-eu-central-1`, `aws-ap-southeast-1`; Backblaze B2 noted as 10 GB no-card fallback via the same S3 adapter).
> - **Email (`DEC-05`):** Resend (3,000 emails/mo, 100/day free, no card; custom domain SPF/DKIM required for arbitrary recipient OTP delivery; Brevo noted as SMTP fallback).
> - **Hosting (`DEC-14`):** Render Free Web Service (FastAPI API from `backend/Dockerfile`, background `workflow_jobs` runner inside API process for staging) + Render Static Site (frontend SPA) + Neon Postgres.

1. Serve Frontend (`https://app.example.com`) and reverse-proxy `/api/v1/*` to Backend on the **same origin** (preferred) — or configure a same-parent-domain / `/api` rewrite rule on Render Static Site — so HTTP-only `__Host-session`, `__Host-csrf`, and `__Host-oidc_flow` cookies work reliably with `SameSite=Lax` and `connect-src 'self'`.
2. Configure `TRUSTED_PROXY_CIDRS` to match **only** your ingress/load-balancer subnets (e.g., Render edge egress CIDRs) so spoofed `X-Forwarded-For` headers from arbitrary clients are ignored.
3. Verify TLS termination forwards `X-Forwarded-Proto: https` and enables HSTS (`max-age=31536000; includeSubDomains` is emitted automatically by the backend in `staging`/`production`).

---

## 3. Release Sequence & Alembic Migrations

1. Verify target branch CI is green (Contracts, Backend + Postgres 16 + `mypy` + `bandit` + `pip-audit`, Frontend + `npm audit`, E2E + `@axe-core/playwright`, Secret Scan, Containers).
2. Capture a **Neon PostgreSQL branch snapshot / restore point** before running migrations.
3. Run database migrations using the **direct** (non-pooled) connection URI:
   ```bash
   alembic heads          # Must return exactly 1 head
   alembic upgrade head
   ```
4. Bootstrap the first administrator **once** (refuses if an active admin already exists):
   ```bash
   python -m scripts.bootstrap_admin --email <admin@example.com> --display-name "Platform Admin"
   ```
5. Roll out the new immutable `backend` and `frontend` container images (zero baked-in secrets).
6. Run post-deploy smoke checks (below).

---

## 4. Post-Deploy Smoke Test Checklist

- [ ] `GET /api/v1/health/live` returns `200 {"status": "ok"}`.
- [ ] `GET /api/v1/health/ready` returns `200 {"checks": {"database": "ok"}}` (no hostnames/credentials leaked).
- [ ] Security headers present on HTTPS responses: `Strict-Transport-Security`, `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`.
- [ ] Login via Email OTP and Google OIDC sets `__Host-session` (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, no `Domain`) and **zero** tokens in JSON or `localStorage`.
- [ ] Authenticated learner creates a Mode A lesson, uploads a small `.txt` (`201`) and `.pdf` (`202`), inspects Diff Viewer, submits feedback, and marks lesson complete.
- [ ] Non-admin receives `403` on `GET /api/v1/admin/health`; admin receives `200`.
