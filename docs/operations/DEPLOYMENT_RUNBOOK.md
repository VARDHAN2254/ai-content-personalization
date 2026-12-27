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
| `EMAIL_PROVIDER` | `mailpit` | **Cannot be `memory`** (enforced) | Implement approved `DEC-05` adapter before prod |
| `AI_PROVIDER` | `mock` | `mock` until `DEC-02` approved | Gate live LLM behind DPA & cost cap |
| `OBJECT_STORAGE_BACKEND` | `local` | S3-compatible adapter after `DEC-04` | Alias in `.env.example`: `STORAGE_PROVIDER` |
| `LOCAL_STORAGE_ROOT` | tempdir | N/A in cloud prod | Alias in `.env.example`: `STORAGE_LOCAL_DIR` |
| `DOC_PARSE_CPU_LIMIT_S` | `10` | `10` | Alias in `.env.example`: `PARSER_CPU_SECONDS` |
| `DOC_PARSE_MEMORY_LIMIT_MB` | `512` | `512` | Alias in `.env.example`: `PARSER_MEMORY_MB` |
| `DOC_PARSE_TIMEOUT_S` | `15` | `15` | Alias in `.env.example`: `PARSER_TIMEOUT_SECONDS` |
| `VITE_API_BASE_URL` | `/api/v1` | Same-origin `/api/v1` (recommended) | Public Vite build arg; **never** store secrets here |

---

## 2. Same-Registrable-Site Cookie & Proxy Topology (`DEC-14`)

1. Serve Frontend (`https://app.example.com`) and reverse-proxy `/api/v1/*` to Backend on the **same origin** (preferred) so `__Host-session`, `__Host-csrf`, and `__Host-oidc_flow` work reliably with `SameSite=Lax` and `connect-src 'self'`.
2. Configure `TRUSTED_PROXY_CIDRS` to match **only** your ingress/load-balancer subnets so spoofed `X-Forwarded-For` headers from arbitrary clients are ignored.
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
