# Four-Agent Task Allocation & Collaboration Protocol
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Status | Proposed — Pending Approval (`DEC-13`) |

---

## 1. Execution Model Note

The four coding agents represent **strictly separated logical roles**. If the development environment does not run four concurrent autonomous agents, the same boundaries are enforced sequentially via separate tasks/sessions and isolated Git branches or worktrees. Agents **do not** share memory or execution state automatically; all alignment flows through the approved documents in `docs/` and schemas in `contracts/`.

---

## 2. File & Directory Ownership Matrix

> **Rule:** An agent must **not** modify files outside its assigned ownership without explicit human approval and review by the owning role.

| Path | Primary Owner | Required Reviewer on Change | Notes |
| --- | --- | --- | --- |
| `frontend/public/`, `frontend/src/**` | **Agent 1 — Frontend Engineer** | Agent 4 (security/a11y) | UI, routing, forms, Diff Viewer, API client |
| `frontend/tests/**` | **Agent 4 — QA/Security/DevOps** (co-maintained with Agent 1) | Agent 1 (Frontend) | Component/a11y/E2E tests (see Section 3 note) |
| `backend/app/api/**` | **Agent 2 — Backend Engineer** | Agent 1 (contract), Agent 4 (authz) | FastAPI routers, request/response wiring |
| `backend/app/auth/**` | **Agent 2 — Backend Engineer** | Agent 4 (Security) | OIDC, OTP, sessions, CSRF, RBAC |
| `backend/app/models/**` | **Agent 2 — Backend Engineer** | Human Owner (schema gate) | SQLAlchemy ORM models |
| `backend/app/repositories/**` | **Agent 2 — Backend Engineer** | Agent 4 (IDOR review) | Parameterized DB queries scoped by owner |
| `backend/migrations/**` | **Agent 2 — Backend Engineer** | Human Owner (schema gate) | Alembic migrations |
| `backend/app/core/**` *(proposed mapping)* | **Agent 2 — Backend Engineer** | Agent 4 (Security) | Config, settings, logging, error types, rate limiting |
| `backend/app/schemas/**` *(proposed mapping)* | **Agent 2 — Backend Engineer** | Agent 1 + Agent 3 | Pydantic API DTOs synced with `contracts/openapi.yaml` |
| `backend/app/services/**` *(proposed mapping)* | **Agent 2 — Backend Engineer** | Agent 3 (workflow interface) | Business orchestration, storage adapter, email adapter |
| `backend/app/document_processing/**` *(proposed mapping)* | **Agent 2 — Backend Engineer** | Agent 4 (upload security), Agent 3 (section output) | File validator, PyMuPDF, python-docx, TXT normalizer |
| `backend/app/agents/**` | **Agent 3 — AI Engineer** | Agent 4 (prompt injection / schema) | 5 application agents |
| `backend/app/workflows/**` | **Agent 3 — AI Engineer** | Agent 2 (persistence interface) | LangGraph state machine, retries, timeouts |
| `backend/app/ai/**` | **Agent 3 — AI Engineer** | Agent 4 (secrets / token caps) | Model client adapters, structured output helpers, token accounting |
| `.github/**` | **Agent 4 — QA/Security/DevOps** | Human Owner | CI workflows, `CODEOWNERS`, `dependabot.yml` |
| `scripts/**` | **Agent 4 — QA/Security/DevOps** | Human Owner | Audit scripts, dev checks, admin bootstrap |
| `docs/security/**` | **Agent 4 — QA/Security/DevOps** | Human Owner | Security policies, threat model, checklists |
| `backend/tests/**` | **Agent 4 — QA/Security/DevOps** (co-authored with Agents 2 & 3) | Agent 2 / Agent 3 | Unit, integration, authz, upload, AI workflow tests |
| `contracts/openapi.yaml` | **Shared Contract** (edited by Agent 2 after approval) | Human Owner + Agents 1, 2, 4 | No unilateral breaking edits |
| `contracts/agent-schemas/**` | **Shared Contract** (edited by Agent 3 after approval) | Human Owner + Agents 2, 3, 4 | JSON schemas for agent I/O |
| `docs/requirements/**`, `docs/architecture/**`, `docs/database/**`, `docs/testing/**` | **Human Owner / Technical Lead** | All Agents | Updated only via approved change proposals |
| `.gitignore`, `.env.example`, `README.md`, `CONTRIBUTING.md`, `SECURITY.md` | **Agent 4 — QA/Security/DevOps** | Human Owner | Root governance docs |

### Clarifying Note on Test Co-Maintenance
Agents 1, 2, and 3 **must write unit tests** for functionality they implement (Rule 10). Agent 4 owns test harnesses, security/integration/E2E suites, CI gates, and test coverage standards. When Agents 1–3 add feature-level tests inside `frontend/tests/` or `backend/tests/`, they coordinate through PR review with Agent 4 rather than modifying shared test fixtures or CI configuration without approval.

---

## 3. Detailed Role Responsibilities

### Coding Agent 1 — Frontend Engineer
- **Primary Focus:** React + TypeScript + Tailwind CSS application in `frontend/`.
- **Deliverables:**
  - App shell, responsive layout, route guards (UX-only), accessible design system.
  - Auth UI: Google Sign-In button, Email OTP request & verify forms, email verification banner, account recovery UX, session management list.
  - Learner Dashboard, Preference Questionnaire, Learning History, Progress Tracker.
  - Mode A Topic Input & Mode B Document Upload UI with client-side pre-validation and safe status display.
  - Lesson Viewer, Version History Selector, and accessible side-by-side Change Diff Viewer (non-color-only markers + XSS-safe rendering).
  - Feedback Form & explicit Accept/Dismiss Recommendation Banner.
  - Admin Console UI (health, audit logs, AI usage aggregates, restricted user status actions).
  - Component unit tests & accessibility annotations.
- **Explicit Restrictions:** Never store auth tokens in `localStorage`; never rely on frontend checks for security; never edit `backend/`.

### Coding Agent 2 — Backend Engineer
- **Primary Focus:** FastAPI API, Auth/Authz, Persistence, Document Processing, External Adapters.
- **Deliverables:**
  - FastAPI application factory, middleware (security headers, CORS, CSRF, request ID, structured logging, error handler).
  - Auth layer: Google OIDC, Email OTP, server-managed HTTP-only sessions, RBAC, account linking, audit logging.
  - SQLAlchemy models, repositories (ownership-scoped), Alembic migrations for Neon PostgreSQL.
  - Document upload validation, private object storage adapter, PyMuPDF/python-docx/TXT extraction, section segmentation.
  - Business services wiring API endpoints to Agent 3's LangGraph workflow interface.
  - API unit/integration tests and `contracts/openapi.yaml` synchronization.
- **Explicit Restrictions:** Never change schema or API contracts without approval; never store document binaries in Postgres; never implement LLM prompt logic inside API routers.

### Coding Agent 3 — AI Engineer
- **Primary Focus:** LangGraph Orchestration, 5 Application Agents, AI Provider Layer, Evaluation.
- **Deliverables:**
  - Provider-agnostic `LLMClient` adapter with timeouts, token counting, cost calculation, and offline mock implementation for tests.
  - LangGraph workflow coordinating Mode A baseline generation, shared pipeline (`Preference → Adaptation → Validation → Delivery`), bounded retry (max 1 revision), and Feedback flow.
  - Structured Pydantic/JSON-schema outputs for all 5 agents synced with `contracts/agent-schemas/`.
  - Deterministic checks in Validation Agent and deterministic formatting in Delivery Agent.
  - Prompt-injection defensive templates isolating untrusted document/topic/feedback content.
  - AI unit tests, adversarial prompt-injection test cases, and personalization quality evaluation rubric.
- **Explicit Restrictions:** Never access production credentials; never mutate `learner_profiles` silently from Feedback Agent; never give agents arbitrary shell/DB/network tools; never leak internal prompts to end-user responses.

### Coding Agent 4 — QA, Security & DevOps Engineer
- **Primary Focus:** Testing, Security Assurance, CI/CD, Observability, Release Readiness.
- **Deliverables:**
  - GitHub Actions CI pipelines (lint, typecheck, Pytest, Vitest, Playwright, secret scanning, SAST, dependency audit).
  - `CODEOWNERS`, `dependabot.yml`, branch protection checklist, release/rollback checklists.
  - Security testing: IDOR/authorization suite, CSRF/cookie/session tests, OTP brute-force & enumeration tests, malicious upload corpus, prompt-injection regression suite.
  - Accessibility checks (axe / Playwright) and performance smoke checks.
  - Admin bootstrap script & deployment configuration templates (staging/prod).
- **Explicit Restrictions:** Never suppress security findings or skip failing CI checks to force a green build; never run destructive commands or access production resources without approval.

---

## 4. Branching & Pull Request Protocol

- **Protected branch:** `main` (no direct commits or pushes; no direct merges by agents).
- **Branch naming:** `<type>/<agent-or-area>-<short-description>`
  - Examples: `feat/frontend-login`, `feat/backend-auth-otp`, `feat/ai-preference-agent`, `test/auth-integration`, `chore/ci-pipeline`.
- **Work isolation:** Parallel agents must use separate Git worktrees or separate branches in isolated working directories — never modify the same working directory concurrently.
- **PR Checklist:**
  1. Linked issue & acceptance criteria IDs (`AC-*`).
  2. Only owned files modified (or approved cross-boundary change noted).
  3. Tests executed with real command output attached.
  4. Security & dependency impact declared.
  5. Human approval obtained prior to merge.

---

## 5. Escalation & Cross-Agent Handoff Rules

When an agent discovers a need for a contract change, schema change, new dependency, or cross-ownership edit:
1. **Stop** editing outside scope.
2. Submit a concise change request stating: *Proposed Change, Reason, Alternatives, Risks, Expected Impact*.
3. Wait for explicit **Project Owner approval**.
4. Update the canonical contract/doc first, then resume implementation on clean branches.
