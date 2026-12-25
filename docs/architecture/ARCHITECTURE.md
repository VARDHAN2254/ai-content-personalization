# System Architecture Document
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Architectural Style | Modular Monolith (8-Layer Separation) |
| Status | Awaiting Human Approval |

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

### 5.1 Authentication & CSRF Request Flow
1. Browser loads app and calls `GET /api/v1/auth/csrf` to obtain a CSRF token paired with a signed/cookie-bound token (double-submit pattern).
2. Login occurs via Google OIDC (`/auth/google/start` → `/auth/google/callback`) or Email OTP (`/auth/otp/request` → `/auth/otp/verify`).
3. Backend creates a row in `sessions` storing the **SHA-256 hash** of a cryptographically random opaque session token (`secrets.token_urlsafe(32)`), and sends the raw token only inside an `HttpOnly`, `Secure`, `SameSite=Lax` cookie (`__Host-session` in HTTPS prod; configurable dev cookie on `localhost` HTTP).
4. Every protected request looks up the session hash, verifies expiry/revocation/user status (`active`), checks `email_verified_at` where required, and loads the user's `role`.
5. State-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) verify `X-CSRF-Token` matches the session/CSRF cookie token (plus `Origin`/`Referer` check).

### 5.2 Shared Lesson Personalization Execution Flow (Async-Safe)
1. Client submits `POST /api/v1/lessons/topic` (Mode A) or `POST /api/v1/lessons/from-document` (Mode B).
2. API validates input, enforces ownership & per-user quota, creates `lessons` row (`workflow_status = 'pending'`) and returns `202 Accepted` with `lesson_id` and status polling URL.
3. Workflow execution runs via approved async strategy (`DEC-06` — recommended: PostgreSQL-backed durable job runner within the monolith, avoiding premature Redis/Celery infrastructure).
4. Worker runs LangGraph pipeline, updating `workflow_status` at each milestone, persisting `baseline_content` (Mode A) or reading `document_sections` (Mode B), recording every `agent_runs` and `validation_results` entry, and storing the immutable `personalized_versions` snapshot.
5. Frontend polls `GET /api/v1/lessons/{lesson_id}/status` with backoff until terminal state (`completed`, `failed`, `timed_out`, `cancelled`).

### 5.3 Error Handling & Correlation IDs
- Middleware assigns `X-Request-ID` (`req_<ulid>`) to every request and echoes it in response headers and structured logs.
- All errors return the standard JSON envelope defined in `API_CONTRACTS.md` without stack traces, SQL snippets, secrets, or raw LLM responses.

### 5.4 Diff Computation Architecture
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
