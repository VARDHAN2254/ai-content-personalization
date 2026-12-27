# Multi-Agent AI Content Personalization Engine

An AI-powered educational platform that dynamically personalizes learning content according to each learner's preferences, knowledge level, learning objectives, and explicit feedback.

> **Project Status:** **Phases 1–7 complete and merged to `main`** (all 5/5 GitHub Actions CI jobs passing, including 65/65 backend tests with 74% coverage on tracked modules, `mypy --strict`, `bandit`, `pip-audit`, `npm audit`, `gitleaks`, and Playwright E2E + `@axe-core/playwright` WCAG 2 AA checks). **Phase 8 (Deployment & Documentation)** packages Dockerfiles, local Compose orchestration, operational runbooks, user guide, and pre-production release checklist. Live cloud vendors (`DEC-02`, `DEC-04`, `DEC-05`, `DEC-14`) remain pending — the app runs offline with deterministic mock LLM adapters and local private storage by default.

## Supported Modes
- **Mode A — Topic-Based Content Generation (`POST /api/v1/lessons/topic`):** Generates an immutable baseline lesson from a topic and adapts/validates it for the learner.
- **Mode B — Document-Based Personalization (`POST /api/v1/documents`, `POST /api/v1/lessons/from-document`):** Securely validates and ingests `PDF`, `DOCX`, and `TXT` files into private storage, parses untrusted files inside an isolated subprocess sandbox, and generates source-grounded personalized lessons with section citations.

## Architecture Overview (Modular Monolith)
- **Frontend:** React 19, TypeScript 6 (strict), Tailwind CSS 4, Vite 8, React Router 7.
- **Backend:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic.
- **Database & Durable Queue (`DEC-06`):** Neon PostgreSQL (PostgreSQL 16) with durable `workflow_jobs` (`FOR UPDATE SKIP LOCKED`, `lease_token` CAS, crash-recovery sweeper, cooperative 24h `Idempotency-Key`, cancellation).
- **AI Orchestration:** Two strictly independent LangGraph workflows:
  - **Workflow A (`personalization_graph`):** Preference -> Baseline -> Adaptation -> Validation Checklist (strict non-downgrade gate) -> Deterministic Delivery.
  - **Workflow B (`feedback_graph`):** Feedback Agent proposing allowlisted preference adjustments (`requires_user_confirmation=true`, never mutates `learner_profiles` or `users.role`).
- **Auth (`DEC-03` Option A):** Google OIDC (`Authlib` + `joserfc` RS256 + PKCE `S256`) + PostgreSQL DB-backed `HttpOnly` sessions (`__Host-` cookies in staging/prod) + HMAC-hashed Email OTP + shared PostgreSQL rate-limit counters (`DEC-16`).

## Local Quickstart

### Option 1: Docker Compose (Full Local Stack)
```bash
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000/api/v1/health/live`
- Mailpit (local OTP inbox): `http://localhost:8025`

### Option 2: Manual Dev Setup
1. Copy `.env.example` to `.env` (local placeholders only — **never** commit `.env`).
2. **Backend:**
   ```bash
   cd backend
   python -m venv .venv
   # Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
   pip install -r requirements.lock && pip install --no-deps -e .
   alembic upgrade head   # requires local/dev DATABASE_URL
   uvicorn app.main:app --reload
   ```
3. **Frontend:**
   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

## Testing & Verification Commands
```bash
# Backend
cd backend
ruff check app tests alembic scripts
mypy app tests alembic scripts
bandit -r app -c pyproject.toml
python -m pytest --cov=app/auth --cov=app/document_processing --cov=app/agents --cov=app/workflows
python -m scripts.eval_golden_set
pip-audit

# Frontend
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
npm run test:e2e   # includes @axe-core/playwright WCAG 2 AA checks
npm audit --audit-level=high
```

## Security Highlights
- Zero tokens in JSON responses or `localStorage`; session secrets live strictly inside `HttpOnly` cookies (`__Host-` prefix with `Path=/` and no `Domain` in staging/prod).
- Context-specific CSRF protection (OIDC `state`/`nonce`/PKCE, pre-auth double-submit OTP CSRF, session-bound CSRF token hash + `Origin` checks).
- Untrusted document parser runs in a scrubbed subprocess (`shell=False`, no DB/API secrets, socket block, `15s` timeout, Unix `RLIMIT_CPU`/`RLIMIT_AS`), rejecting encrypted PDFs, `.docm`/`vbaProject.bin`, zip-bombs, null bytes, and invalid UTF-8.
- Strict non-downgrade validation gate blocks unsafe/canary-leaking drafts (`result_version_id = null`, sanitized diagnostics only).
- Pure React rendering in `SafeMarkdown` and `DiffViewer` (zero `dangerouslySetInnerHTML`, `http:`/`https:` link allowlist, non-color diff markers).

## Key Documentation
- **Operations & Release:**
  - [User Guide](./docs/USER_GUIDE.md)
  - [Release Checklist](./docs/RELEASE_CHECKLIST.md)
  - [Deployment Runbook](./docs/operations/DEPLOYMENT_RUNBOOK.md)
  - [Rollback & Recovery Runbook](./docs/operations/ROLLBACK_AND_RECOVERY.md)
  - [Monitoring & Alerting Guide](./docs/operations/MONITORING_AND_ALERTING.md)
  - [Risk Acceptance & QA Traceability](./docs/security/RISK_ACCEPTANCE.md)
- **Design & Governance:**
  - [SRS](./docs/requirements/SRS.md) · [Roadmap & Decisions](./docs/requirements/DEVELOPMENT_ROADMAP.md) · [Acceptance Criteria](./docs/requirements/ACCEPTANCE_CRITERIA.md)
  - [Architecture](./docs/architecture/ARCHITECTURE.md) · [API Contracts](./docs/architecture/API_CONTRACTS.md) · [Agent Workflow](./docs/architecture/AGENT_WORKFLOW.md)
  - [Database Design](./docs/database/DATABASE_DESIGN.md) · [Security Requirements](./docs/security/SECURITY_REQUIREMENTS.md) · [Test Strategy](./docs/testing/TEST_STRATEGY.md)
  - [OpenAPI 3.1 Contract](./contracts/openapi.yaml) · [Security Policy](./SECURITY.md) · [Contributing](./CONTRIBUTING.md)
