# System Architecture Document
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.2.0-draft |
| Architectural Style | Modular Monolith (8-Layer Separation) |
| Status | Awaiting Human Approval (`DEC-03`, `DEC-06`, `DEC-14`, `DEC-16` Pending — recommendations are not approved) |

---

## 1. Architectural Principles

1. **Modular Monolith First:** Single deployable backend service with strict internal package boundaries. No microservices unless a demonstrated technical bottleneck justifies the operational overhead.
2. **Contract-First Collaboration:** `contracts/openapi.yaml` and `contracts/agent-schemas/` define exact boundaries between Frontend, Backend, and AI modules.
3. **Clear Layer Boundaries & Zero Circular Dependencies:** Dependencies flow strictly downward/inward toward domain schemas and repositories.
4. **Dependency Injection:** FastAPI `Depends()` injects DB sessions, current authenticated principal, repositories, services, storage adapters, email adapters, and AI clients — enabling clean unit testing with mocks.
5. **Infrastructure Isolation:** Vendor-specific code (Neon pool, S3/R2 SDK, Google OIDC, email API, LLM SDKs) lives behind narrow adapter interfaces.
6. **Security by Design:** Default-deny authorization, server-managed HTTP-only sessions, untrusted-data framing for AI inputs, private storage, and structured redacted logging.

---

## 2. High-Level System Architecture

```mermaid
flowchart LR
    U["Browser Client (React + TS + Tailwind)"]
    FE["Frontend Presentation Layer"]
    API["FastAPI Backend (API + Middleware)"]
    AUTH["Auth & Authorization Layer"]
    SVC["Business Logic Layer (Services)"]
    DOC["Document Processing Layer"]
    AI["AI Orchestration Layer (LangGraph + 5 Agents)"]
    REPO["Persistence Layer (SQLAlchemy + Alembic)"]
    DB[("Neon PostgreSQL")]
    OBJ[("Private Cloud Object Storage")]
    OIDC["Google OIDC"]
    MAIL["Email Provider (OTP)"]
    LLM["AI Model Provider (TBD)"]

    U --> FE
    FE -->|"HTTPS JSON + HttpOnly Cookie + CSRF"| API
    API --> AUTH
    API --> SVC
    AUTH --> REPO
    AUTH --> OIDC
    AUTH --> MAIL
    SVC --> DOC
    SVC --> AI
    SVC --> REPO
    DOC --> OBJ
    AI --> LLM
    REPO --> DB
```

---

## 3. Eight-Layer Separation & Module Boundaries

| Layer | Directory | Responsibilities | Allowed Dependencies | Forbidden Dependencies |
| --- | --- | --- | --- | --- |
| 1. Frontend Presentation | `frontend/src/` | UI components, routing, forms, state, accessible Diff Viewer, typed API client | `contracts/openapi.yaml` (via generated/typed DTOs) | Direct DB, LLM, or storage access; `localStorage` tokens |
| 2. Backend API | `backend/app/api/` | FastAPI routers, request validation, HTTP status mapping, dependency wiring, structured error envelope | `auth/`, `services/`, `schemas/`, `core/` | Direct SQLAlchemy queries; raw LLM SDK calls |
| 3. Authentication & Authorization | `backend/app/auth/` | Google OIDC, Email OTP, server-managed sessions, CSRF validation, RBAC guards, audit event emission | `repositories/`, `core/`, external OIDC/email interfaces | Frontend assumptions; business logic for lessons |
| 4. Business Logic | `backend/app/services/` | Lesson lifecycle, versioning, diff computation, feedback confirmation, dashboard aggregation, workflow dispatch | `repositories/`, `ai/`/`workflows/` interface, `document_processing/` interface, `schemas/`, `core/` | FastAPI request/response objects (`Request`, `HTTPException` leakage) |
| 5. AI Orchestration | `backend/app/agents/`, `workflows/`, `ai/` | LangGraph workflow, 5 application agents, structured outputs, prompt boundaries, LLM adapter, token accounting | `schemas/`, `core/`, LLM provider SDK (isolated in `ai/`) | Direct DB session writes; HTTP routers; shell/arbitrary tools |
| 6. Database Persistence | `backend/app/models/`, `repositories/`, `migrations/` | SQLAlchemy ORM entities, ownership-scoped repository queries, Alembic schema migrations | `core/` (DB config), SQLAlchemy | FastAPI, LangGraph, external HTTP APIs |
| 7. Document Processing | `backend/app/document_processing/` | File signature/size validation, safe PDF (`PyMuPDF`), DOCX (`python-docx`), TXT parsing, section normalization | `core/`, object storage interface | Direct DB mutations; LLM calls |
| 8. External Service Integrations | Adapters in `services/integrations/`, `ai/providers/`, `auth/providers/` | Private object storage (S3/R2/GCS), Email OTP delivery, Google OIDC HTTP client, LLM API client | `core/` settings + vendor SDKs | Business rules |

> **Circular Dependency Guardrail:** Services call `workflows/` via a clean dataclass/Pydantic input/output interface. `workflows/` does not import `services/` or `repositories/`; the calling service persists returned `agent_runs`, `validation_results`, and `personalized_versions` inside an atomic DB transaction (or callback hook passed via DI).

---

## 4. Target Directory Structure

```text
ai-content-personalization/
├── .github/
│   ├── workflows/            # CI (lint, test, security, build)
│   ├── CODEOWNERS
│   └── dependabot.yml
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── app/              # Router, providers, layouts, error boundary
│   │   ├── components/       # Reusable UI primitives (accessible)
│   │   ├── features/         # auth, dashboard, profile, lessons, documents, diff, feedback, admin
│   │   ├── hooks/            # Shared React hooks
│   │   ├── services/         # Typed HTTP API client (credentials: 'include', CSRF header)
│   │   └── types/            # API & domain TS types synced with OpenAPI
│   └── tests/                # Vitest unit/component + Playwright E2E
├── backend/
│   ├── app/
│   │   ├── api/              # Versioned FastAPI routers (/api/v1/*)
│   │   ├── auth/             # OIDC, OTP, sessions, CSRF, RBAC, audit helpers
│   │   ├── core/             # Config, logging, exceptions, security headers, rate limiting
│   │   ├── models/           # SQLAlchemy ORM models
│   │   ├── schemas/          # Pydantic request/response DTOs
│   │   ├── repositories/     # Ownership-scoped data access
│   │   ├── services/         # Domain services + storage/email adapter interfaces
│   │   ├── agents/           # 5 specialized application agents
│   │   ├── workflows/        # LangGraph workflow graph & bounded state machine
│   │   ├── ai/               # LLMClient interface, provider adapters, mock client, cost calc
│   │   └── document_processing/  # Validator + PyMuPDF/python-docx/TXT extractors + segmenter
│   ├── migrations/           # Alembic environment and versions
│   └── tests/                # Pytest unit, integration, authz, upload, AI, security tests
├── contracts/
│   ├── openapi.yaml
│   └── agent-schemas/
├── docs/
│   ├── requirements/
│   ├── architecture/
│   ├── database/
│   ├── security/
│   ├── testing/
│   └── deployment/
├── scripts/
├── .gitignore
├── .env.example
├── README.md
├── CONTRIBUTING.md
└── SECURITY.md
```

---

## 5. Key Cross-Cutting Flows

### 5.1 Authentication, Session Lifecycle & Context-Specific CSRF Flow

> **Pending Decision (`DEC-03`):** The self-managed session/OTP architecture described below represents Option (A) and remains pending final approval of this document.

- **Public Metadata ID vs. Secret Session Token:**
  - `sessions.id` (UUID) is a **non-secret public handle** (`session_handle_id` in API) used solely for listing and revoking an owner's own sessions (`DELETE /api/v1/auth/sessions/{session_handle_id}`). It **never** authenticates a request and is **never** accepted as a credential.
  - The **secret session token** (`secrets.token_urlsafe(32)`, 256-bit CSPRNG) is transmitted **exclusively** via an `HttpOnly`, `Secure` (staging/prod), `SameSite=Lax` cookie (`__Host-session` in HTTPS prod; `dev_session` in local HTTP dev). It is **never** returned in JSON bodies, URLs, or `localStorage`, and only its SHA-256 hash (`sessions.token_hash`) is persisted in PostgreSQL.

- **Session Rotation, Expiration & Revocation:**
  1. **Rotation:** Issue a fresh secret session token and a fresh session-bound CSRF token (immediately revoking the superseded session row) on initial login (`google_oidc` or `email_otp`), email verification elevation, explicit account linking, role/privilege change, account recovery completion, and periodic active rotation (`12h`).
  2. **Expiration:** Idle timeout `24 hours` (sliding `last_seen_at`, throttled to avoid excess DB writes); absolute lifetime `7 days` (hard non-extendable cap).
  3. **Revocation:** Immediate DB revocation (`revoked_at = now()`) and cookie clearance on logout, individual session deletion, `revoke-all`, admin suspension, account recovery, or account deletion.
  4. **Prod Cookie & Proxy Rules:** Host-only `__Host-session`, `__Host-csrf`, and `__Host-oidc_flow` (`Max-Age=600`) must all use **`Path=/`**, `Secure`, `SameSite=Lax`, and **no `Domain` attribute** (RFC 6265bis requirement for `__Host-` prefix). Parse `X-Forwarded-*` only from explicit `TRUSTED_PROXY_CIDRS`; prefer same-registrable-site deployment (`DEC-14`) over `SameSite=None`.

- **CSRF Protection (Context-Specific):**
  1. **Google OIDC Redirects (`GET /auth/google/start`, `GET /auth/google/callback`):** Cannot carry custom headers; protected by single-use CSPRNG `state` + `nonce` + PKCE (`S256`) bound to a short-lived (`10 min`) `HttpOnly`, `Secure`, `SameSite=Lax` pre-auth flow cookie, verified in constant time against an exact registered redirect URI allowlist. Account-linking (`intent=link`) additionally requires an active authenticated session and `Origin` check.
  2. **Pre-Authentication OTP Endpoints (`POST /auth/otp/request`, `POST /auth/otp/verify`):** No session exists yet; protected by a short-lived (`15–30 min`) pre-auth double-submit CSRF cookie + `X-CSRF-Token` header (`GET /api/v1/auth/csrf`), strict `Origin` allowlist check (`Referer` fallback only if `Origin` absent), `application/json` content-type enforcement, and strict IP + email rate limits.
  3. **Authenticated State-Changing APIs (`POST`, `PUT`, `PATCH`, `DELETE`, including `logout`):** Protected by a **session-bound CSRF token** hashed in `sessions.csrf_token_hash`, verified in constant time against the `X-CSRF-Token` request header (plus strict `Origin` check and content-type enforcement). On login the pre-auth CSRF token is rotated; on logout/revocation it is invalidated and cleared.

### 5.2 Authorization Boundaries (Learner vs. Admin)
- **Least-Privilege Default:** Under proposed `DEC-11` Option (A), `admin` access covers operational/security metadata only (`admin/health`, redacted `auth_audit_logs`, aggregated `ai-usage`, `AdminUserSummary`, and restricted account suspend/reactivate). **Admins have zero default access to other users' private documents, extracted sections, lessons, diffs, feedback bodies, or profiles.**
- Every user-scoped resource query enforces `owner_user_id == current_user.id` and returns `404` on mismatch. Every `/api/v1/admin/*` route enforces `role == 'admin'` and returns `403` (audited) for learners.

### 5.3 Asynchronous Job Processing (PostgreSQL-Backed Runner — Proposed `DEC-06` Option B)
Two independent async/background pipelines exist: **Content Personalization** (`personalization_graph`, plus optional async document extraction) and **Feedback Analysis** (`feedback_graph`, triggered separately upon feedback submission).

```text
API POST (Idempotency-Key)
   │  atomic INSERT workflow_jobs (status='queued')
   ▼
202 Accepted (Canonical AsyncJobResponse)
   │
Worker Pool (SELECT ... FOR UPDATE SKIP LOCKED)
   │  set status='running', locked_by, lease_token, lease_expires_at, attempt_count++
   ├─► Heartbeat renews lease_expires_at every 30s (checks cancel_requested_at)
   ├─► Executes isolated subprocess parser (for doc extraction) or LangGraph pipeline
   ├─► Compare-and-swap commit (WHERE id=:id AND lease_token=:tok)
   └─► Terminal state: completed | failed | timed_out | cancelled
```

- **Atomic Job Claiming:** Workers claim due jobs (`status IN ('queued','retry_scheduled') AND run_after <= now()`) with `SELECT ... FOR UPDATE SKIP LOCKED`, immediately committing `running` status, `locked_by`, unique `lease_token`, and `lease_expires_at` (`150s`).
- **Worker Leases & Heartbeat:** Active workers renew `lease_expires_at` every `30s`. Every state update and final write performs compare-and-swap on `lease_token` so a stalled/zombie worker can never overwrite a reclaimed job.
- **Crash Recovery:** Periodic sweeper reclaims jobs where `status = 'running' AND lease_expires_at < now()`, resetting to `retry_scheduled` (with backoff) if `attempt_count < max_attempts`, or marking `timed_out` / `failed` (`WORKER_LEASE_EXPIRED`) otherwise.
- **Retry Limits:** Transient infrastructure failures allow up to `max_attempts = 3` (`1` initial + `2` retries, exponential backoff `5s`, `20s` + jitter). Content validation revisions are separate (`max 1` revision within one attempt). Non-retryable errors (`VALIDATION_FAILED`, `INVALID_DOCUMENT`, `QUOTA_EXCEEDED`, `CANCELLED`) never retry.
- **Idempotency & Expiration:** Mutating async `POST` endpoints accept/enforce `Idempotency-Key` scoped uniquely to `(owner_user_id, job_type, idempotency_key)` (24h window via `idempotency_expires_at`) with `request_payload_hash` (SHA-256). Inside a transaction, an unexpired match returns the existing `job_id` (or `422 IDEMPOTENCY_KEY_CONFLICT` on payload mismatch); an **expired** match (`idempotency_expires_at <= now()`) atomically nulls the old key/hash before inserting the new job, retrying once on concurrent `23505` unique race. A periodic sweeper also clears expired keys.
- **Feedback Traceability (Acyclic):** Workflow B links `agent_runs.feedback_id` → `feedback.id` (composite `(feedback_id, lesson_id)` FK, zero circular FK back from `feedback`).
- **Document Deletion & Snapshots:** Mode B copies normalized baseline text into `lessons.baseline_content`/`baseline_sections_json`. Deleting a document immediately soft-deletes it, cancels queued extraction, and purges the binary and `document_sections` within `24h`; existing derived lessons with a populated snapshot can still be re-personalized (`source_document_deleted_at` set, `document_id` set `NULL`), while new Mode B lessons from the deleted document (`404`) and re-personalization of lessons lacking a prepared snapshot (`409 SOURCE_DOCUMENT_DELETED`) must fail. Deleting a lesson or account cascades derived content.
- **Cancellation:** `POST /api/v1/jobs/{job_id}/cancel` sets `cancel_requested_at`. Queued jobs cancel immediately; running jobs check cancellation between graph nodes and before final commit, exiting cleanly as `cancelled` with zero partial versions.
- **Duplicate Execution Prevention:** Enforced by `FOR UPDATE SKIP LOCKED`, `lease_token` CAS, partial unique index preventing multiple active jobs per `(resource_type, resource_id, job_type)`, and `UNIQUE (lesson_id, version_number)` on `personalized_versions`.
- **Least-Privilege Worker Isolation:** Workers run without OAuth, email/OTP-pepper, or admin secrets and use a scoped DB posture (no write access to `users`, `auth_accounts`, `sessions`, `email_otp_challenges`, or `learner_profiles`). LLM calls strip direct PII before sending to external providers (`DEC-02`).
- **Transactional Persistence & Partial-Failure Recovery:** Final completion commits `personalized_versions`, `validation_results`, `lessons` version bump/status, and `workflow_jobs` completion inside **one atomic DB transaction** guarded by `lease_token` CAS and `cancel_requested_at IS NULL`. Mid-run crashes or failed validation roll back cleanly without bumping `lessons.current_version_number` or exposing partial/unsafe drafts; completed `agent_runs` remain traceable via `workflow_run_id`.
- **Distributed Rate Limiting (`DEC-16`):** Multi-replica API deployments must enforce rate limits via a shared backing store (PostgreSQL counters or approved managed cache), never per-process memory alone.

### 5.4 Document Parsing Isolation & Resource Limits
- Untrusted `PDF` (`PyMuPDF`), `DOCX` (`python-docx`), and `TXT` parsing executes in a **dedicated isolated worker subprocess/sandbox** with minimal environment variables (**no DB credentials, no LLM API keys, no object-storage write credentials**). Parent exchanges bounded bytes/JSON over IPC only.
- Resource limits (`DEC-07` proposed defaults): `10 MB` PDF/DOCX, `2 MB` TXT, `50` PDF pages, `200,000` extracted chars, **`10s` CPU limit**, `256–512 MB` RSS memory cap (cgroups/`RLIMIT_AS` in Linux containers), `15s` wall-clock timeout, **restricted filesystem (`noexec`, read-only input, isolated per-job temp dir)**, **no outbound/inbound network access**, max `2` concurrent parse jobs per user, and guaranteed temp-dir deletion in `finally` plus orphan sweeper.
- DOCX zip-bomb/XXE guards: max `500` entries, max `25 MB` total / `10 MB` single entry uncompressed, max `50:1` compression ratio, reject macros (`vbaProject.bin`), nested archives, and DTD/external entities.

### 5.5 Error Handling, Health Endpoints & Correlation IDs
- Middleware assigns `X-Request-ID` (`req_<ulid>`) to every request and echoes it in response headers and structured logs.
- All errors return the standard JSON envelope defined in [`API_CONTRACTS.md`](./API_CONTRACTS.md) without stack traces, SQL snippets, secrets, or raw LLM responses.
- Health endpoints (`/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/admin/health`) share a single canonical response shape (`status`, `timestamp`, optional `checks` and admin-only `metrics`).

### 5.6 Diff Computation Architecture
- Diffs are computed **deterministically** on normalized text/Markdown blocks (e.g., Python `difflib` / structured block-and-word diff returned as JSON ops: `equal`, `insert`, `delete`, `replace`).
- Frontend renders diff segments strictly as React text nodes (no `dangerouslySetInnerHTML`), guaranteeing XSS safety.

---

## 6. Architectural Decisions & Risks

| Decision / Risk | Trade-off Analysis | Mitigation / Recommendation |
| --- | --- | --- |
| Modular monolith vs. microservices | Lower operational complexity, ACID transactions, simpler local dev, vs. independent scaling of AI/doc parsing | Use modular monolith with clean worker interface so heavy extraction/AI tasks can be split to a separate worker process later without rewriting business logic |
| Sync HTTP vs. Async job polling | Sync simplifies MVP but risks HTTP timeouts (30–60s proxies) and lost state on browser refresh | Use `202 Accepted` + DB-backed status polling (`DEC-06`) |
| Neon PostgreSQL serverless pooling | Serverless cold starts and connection limits can exhaust naive pools | Configure SQLAlchemy pooled connections carefully (Neon pooler endpoint for runtime, direct endpoint for Alembic migrations) |
| OneDrive workspace path | Sync agents locking `.git/`, `node_modules/`, or `.venv/` | Flagged in `DEVELOPMENT_ROADMAP.md` (`RISK-08`); test early in Phase 2 |
| Local dev cookie flags | `Secure` + `__Host-` cookie prefix requires HTTPS | Allow explicit `APP_ENV=development` toggle to drop `Secure` only on `http://localhost` (never in staging/prod; CI verifies prod defaults) |
