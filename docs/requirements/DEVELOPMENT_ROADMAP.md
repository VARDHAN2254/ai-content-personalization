# Development Roadmap & Decision Register
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Current Phase | Phase 1 — Requirements & Architecture (Active) |
| Next Gate | Human Approval Required to Enter Phase 2 |

---

## 1. Phased Delivery Plan

Per project rules, **no phase may be skipped without explicit human approval**, and security requirements apply throughout every phase.

| Phase | Name | Primary Deliverables | Exit Gate / Approval Criteria |
| --- | --- | --- | --- |
| **Phase 1** | Requirements & Architecture | All 10 governance/design docs in `docs/`; gap & risk register; decision register; 4-agent allocation | Human approves docs and key decisions (`DEC-01`–`DEC-14`) |
| **Phase 2** | Project Foundation | Git init & branch protection plan, `.gitignore`, `.env.example`, `contracts/` baseline, React+TS+Tailwind scaffold, FastAPI+Pydantic scaffold, Neon dev DB connection, SQLAlchemy + Alembic initial migration, LangGraph skeleton, GitHub Actions CI, Vitest/Pytest/Playwright baseline | CI passes on feature branch; DB connects & migrates cleanly on Neon dev; PR approved |
| **Phase 3** | Authentication & Learner Profiles | Google OIDC login, Email OTP login/verification, server-managed HTTP-only sessions, CSRF protection, rate limiting, audit logging, profile/preferences CRUD, RBAC enforcement, auth integration tests | Auth/IDOR/session/CSRF tests pass; no tokens in `localStorage`; PR approved |
| **Phase 4** | Topic-Based Content Generation (Mode A) | Topic input UI & API, baseline generation, Preference Agent, Adaptation Agent, Validation Checklist Agent, Delivery Agent, bounded retry loop, token/cost logging, lesson storage & version history | Mode A end-to-end passes with mocked & sandbox LLM; validation records persisted |
| **Phase 5** | Document Personalization (Mode B) | Secure multipart upload, file type/size/magic-byte validation, private object storage adapter, PyMuPDF/python-docx/TXT extraction, section segmentation, source-grounded adaptation, upload security tests | Malicious/oversized/wrong-type upload tests blocked; prompt-injection corpus mitigated |
| **Phase 6** | Feedback & Diff Viewer | Feedback form & API, Feedback Agent with explicit user confirmation (`accept`/`dismiss`), accessible side-by-side Change Diff Viewer, version history switcher, dashboard progress tracking | No silent profile mutation verified; diff XSS & a11y checks pass |
| **Phase 7** | Security & Quality Assurance | Full integration & E2E tests (Playwright), prompt-injection & authorization testing, AI personalization quality evaluation rubric, performance profiling, a11y audit, dependency & SAST review | 0 unaddressed Critical findings; risk acceptance documented for any remaining items |
| **Phase 8** | Deployment & Documentation | Staging deployment, smoke tests, production deployment (gated), monitoring/alerting, user docs, technical runbooks, final demonstration | Explicit human deployment approval; rollback tested |

---

## 2. Initial Implementation Backlog (Phase 2 Ready — Do Not Execute Yet)

### Phase 2: Project Foundation
| Issue ID | Title | Owner Agent | Dependencies | Priority |
| --- | --- | --- | --- | --- |
| `BACK-01` | Initialize Git repo, `.gitignore`, `.env.example`, `CONTRIBUTING.md`, `SECURITY.md`, `README.md` | Agent 4 (DevOps/QA) | Human approval | P0 |
| `BACK-02` | Author baseline `contracts/openapi.yaml` and `contracts/agent-schemas/*.json` from approved docs | Agent 2 + Agent 3 (reviewed by all) | Phase 1 approval | P0 |
| `BACK-03` | Scaffold `backend/` (FastAPI, Pydantic v2, settings loader, structured JSON logging, `/health/live`, `/health/ready`, error envelope) | Agent 2 (Backend) | `BACK-02` | P0 |
| `BACK-04` | Configure SQLAlchemy 2.x async/sync engine, Neon PostgreSQL dev connection, Alembic setup, and approved initial migration | Agent 2 (Backend) | `DEC-01`, `BACK-03` | P0 |
| `BACK-05` | Scaffold `backend/app/ai/`, `backend/app/agents/`, and `backend/app/workflows/` with provider-agnostic LLM interface, stubbed adapter, and LangGraph skeleton | Agent 3 (AI) | `DEC-02`, `BACK-02` | P0 |
| `BACK-06` | Scaffold `frontend/` (Vite + React + TypeScript strict + Tailwind CSS + router + API client with cookie/CSRF handling + typed error boundary) | Agent 1 (Frontend) | `BACK-02` | P0 |
| `BACK-07` | Configure GitHub Actions CI (lint, typecheck, Pytest, Vitest, secret scan, dependency audit, SAST), `CODEOWNERS`, and `dependabot.yml` | Agent 4 (DevOps/QA) | `BACK-01`, `BACK-03`, `BACK-06` | P0 |
| `BACK-08` | Set up Playwright E2E harness and smoke test against mocked backend | Agent 4 (DevOps/QA) | `BACK-06` | P1 |

### Phase 3: Authentication & Learner Profiles
| Issue ID | Title | Owner Agent | Dependencies | Priority |
| --- | --- | --- | --- | --- |
| `AUTH-01` | Implement `sessions`, `auth_accounts`, `email_otp_challenges`, `auth_audit_logs` repositories & service layer | Agent 2 (Backend) | `BACK-04`, `DEC-03` | P0 |
| `AUTH-02` | Implement Email OTP request/verify endpoints with hashing, TTL, attempt limits, rate limits, and email provider adapter | Agent 2 (Backend) | `AUTH-01`, `DEC-05` | P0 |
| `AUTH-03` | Implement Google OIDC start/callback with PKCE, `state`, `nonce`, and safe explicit account linking | Agent 2 (Backend) | `AUTH-01`, `DEC-03` | P0 |
| `AUTH-04` | Implement CSRF token endpoint/middleware, session listing/revocation, logout, RBAC dependencies, and account status checks | Agent 2 (Backend) | `AUTH-01` | P0 |
| `AUTH-05` | Implement `/profile`, `/dashboard`, `/history`, and `/admin/*` skeleton endpoints with strict authorization | Agent 2 (Backend) | `AUTH-04` | P0 |
| `AUTH-06` | Build Login (Google + Email OTP), Verification, Recovery, Session Management, and Learner Preference Questionnaire UI | Agent 1 (Frontend) | `AUTH-02`–`AUTH-05` | P0 |
| `AUTH-07` | Write auth security integration tests (IDOR, CSRF, cookie flags, OTP brute-force, enumeration, RBAC escalation) | Agent 4 (DevOps/QA) | `AUTH-04`, `AUTH-05` | P0 |

### Phase 4–6 High-Level Epics
- **Phase 4 (`GEN-01`..`GEN-07`):** LangGraph state machine, baseline generator, Preference/Adaptation/Validation/Delivery agents, prompt-boundary templates, Mode A API + UI, version history persistence, unit/eval tests.
- **Phase 5 (`DOC-01`..`DOC-07`):** Private object storage adapter, file validator, PyMuPDF/python-docx/TXT extractors, section normalizer, Mode B API + Upload UI, source-grounded adaptation, upload & prompt-injection tests.
- **Phase 6 (`FBK-01`..`FBK-05`, `DIFF-01`..`DIFF-03`):** Feedback API & UI, Feedback Agent with human confirmation flow, deterministic diff engine/component, accessible side-by-side Diff Viewer, progress tracking UI, E2E tests.

---

## 3. Unresolved Decisions Register (Approval Required Before Relevant Phase)

| ID | Decision Topic | Options | Recommended Option & Rationale | Needed Before |
| --- | --- | --- | --- | --- |
| `DEC-01` | Schema additions beyond 12 initial tables | (A) Add `auth_audit_logs` + `email_otp_challenges` in Postgres; (B) External audit/OTP store only | **Option (A)**: Minimal, auditable, transactional consistency in Neon Postgres; avoids adding extra vendor dependencies while satisfying mandatory auth audit & OTP requirements. | Phase 2 (`BACK-04`) |
| `DEC-02` | Primary AI Model / Provider | (A) Google Gemini API (`gemini-2.5-flash` / `pro` tiers); (B) OpenAI API (`gpt-4.1-mini` / `gpt-4.1`); (C) Anthropic Claude API (`haiku` / `sonnet`); (D) Multi-provider adapter with tiered routing | **Option (D) with one primary selected via evaluation** (e.g., evaluate Gemini / OpenAI / Anthropic on structured-output fidelity, cost/token, latency, and zero-training API policy). Build provider-agnostic `LLMClient` interface so vendor swap stays low-cost. | Phase 2/4 |
| `DEC-03` | Authentication Implementation | (A) FastAPI + `Authlib` (Google OIDC) + DB-backed sessions + custom hashed OTP via email API; (B) Managed Auth SaaS (Clerk/Auth0/Descope); (C) Self-hosted Ory/Keycloak | **Option (A)** for MVP control & direct compliance with Neon server-managed HTTP-only sessions and zero vendor session lock-in; **Option (B)** if Project Owner prefers offloading OTP/recovery operations and accepts SaaS cost & session-architecture adaptation. | Phase 3 |
| `DEC-04` | Private Cloud Object Storage | (A) Cloudflare R2 (S3-compatible, zero egress); (B) AWS S3; (C) Google Cloud Storage; (D) Local MinIO/filesystem strictly for dev/test | **Option (A) or (B)/(C)** matching chosen cloud hosting; use an S3-compatible interface + local dev mock/MinIO adapter so tests run offline. | Phase 5 |
| `DEC-05` | Transactional Email Provider (OTP & Verification) | (A) Resend; (B) AWS SES; (C) Postmark; (D) Local Mailpit/console stub for dev | **Option (A) (Resend) or (C) (Postmark)** for simple API & strong deliverability; **Mailpit** in local dev. Never print live OTPs in prod logs. | Phase 3 |
| `DEC-06` | Async Workflow Execution Model | (A) FastAPI `BackgroundTasks` (single-process, no persistence on restart); (B) PostgreSQL-backed durable job runner (no extra infra); (C) Redis + Celery/ARQ/Dramatiq | **Option (B)** (durable job status in Postgres, polling endpoint from frontend) for modular monolith simplicity without adding Redis yet; upgrade to (C) only if load justifies it. | Phase 4 |
| `DEC-07` | Document Upload Limits | Proposed: PDF/DOCX max `10 MB`, max `50 pages` / `200,000` extracted chars; TXT max `2 MB`; reject encrypted/macro docs; no OCR in MVP | **Accept proposed defaults** as safe starting guardrails against memory/DoS and runaway token cost. | Phase 5 |
| `DEC-08` | Supported Languages | (A) English UI + English/multilingual content allowlist (e.g., `en`, `es`, `fr`, `de`, `hi`); (B) English only for MVP | **Option (A) with English-only UI** and small explicit ISO allowlist for generated content (note: non-English AI validation quality must be evaluated). | Phase 4 |
| `DEC-09` | Token, Retry, Timeout & Cost Caps | Proposed: max `1` validation-triggered revision retry; `45s` per LLM call timeout; `120s` total workflow timeout; max `20` lesson generations/user/day; monthly budget alert | **Accept proposed defaults** for dev/staging and revisit after Phase 4 benchmarking. | Phase 4 |
| `DEC-10` | Data Retention & Deletion Policy | Proposed: OTP challenges purged after `24h`; expired/revoked sessions purged after `30d`; auth audit logs retained `365d` (append-only); deleted documents purged from object storage within `24h` (soft-delete optional) | **Accept proposed defaults** pending any institutional/legal requirement (e.g., GDPR/FERPA). | Phase 3/5 |
| `DEC-11` | Admin RBAC & Bootstrap | (A) Least-privilege admin (metadata, health, audit, suspend/reactivate; NO private lesson/doc bodies); first admin seeded via one-time CLI script; (B) Admin can inspect user content for moderation | **Option (A)** minimizes privacy exposure and insider-threat risk. | Phase 3 |
| `DEC-12` | Progress Tracking & Diff Scope | Progress: explicit status + manual "Mark Complete" (future: quiz check). Diff: baseline↔personalized AND version↔version | **Accept proposed defaults**; avoids arbitrary auto-completion heuristics. | Phase 6 |
| `DEC-13` | Shared Folder Ownership Mapping | Map `core/`, `schemas/`, `services/`, `document_processing/`, `contracts/` to exact primary/review owners | Approve mapping defined in [`AGENT_TASK_ALLOCATION.md`](file:///c:/Users/mjais/OneDrive/Documents/anti_gravity_projec/ai-content-personalization/docs/requirements/AGENT_TASK_ALLOCATION.md). | Phase 2 |
| `DEC-14` | Staging/Prod Hosting & Budget | (A) Static CDN (Vercel/Cloudflare Pages) + Container API (Cloud Run / Fly.io / Render) + Neon; (B) Single PaaS (Railway/Render) for API + static | Defer final vendor selection until Phase 7/8, while keeping backend containerized and 12-factor config ready in Phase 2. | Phase 7/8 |
| `DEC-15` | Major Package Version Approval | Approve core dependency sets (React 18/19, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, LangGraph, PyMuPDF, python-docx, Authlib, Playwright, Vitest) | Verify exact latest compatible maintained versions and lockfiles at start of Phase 2 before installing. | Phase 2 |

---

## 4. Risks & Mitigation Summary

| Risk ID | Category | Description | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- | --- | --- |
| `RISK-01` | Architecture | Circular imports or leaked DB/AI logic across modular monolith layers | Medium | Medium | Enforce import boundaries + contract-first schemas + CI lint checks |
| `RISK-02` | Security | Prompt injection via uploaded documents or topic input overriding instructions | High | High | Explicit untrusted-data framing, structured outputs, no tool execution in content agents, adversarial tests |
| `RISK-03` | Security | Hallucinations or unsupported factual claims presented as truth | High | Medium | Ground Mode B in extracted sections, deterministic checks, UI disclaimer that AI validation does not guarantee factual correctness |
| `RISK-04` | Security | Cross-user data exposure (IDOR) in lessons, documents, diffs, or feedback | Medium | Critical | Enforce `owner_user_id == current_user.id` in repository/service queries; mandatory negative auth tests |
| `RISK-05` | Cost / Abuse | Runaway LLM spend via loops or abusive generation requests | Medium | High | Max 1 revision retry, strict token/timeout caps, per-user quotas, rate limiting |
| `RISK-06` | Reliability | Sync request timeouts or partial persistence during multi-agent runs | Medium | Medium | Durable workflow status tracking + Postgres job queue (`DEC-06`) + transactional writes |
| `RISK-07` | Process | Concurrent coding agents editing shared files and creating conflicts | Medium | Medium | Strict folder ownership, Git worktrees/feature branches, `CODEOWNERS`, contract-first workflow |
| `RISK-08` | Environment | Repo stored inside OneDrive folder may cause sync locks on `node_modules`/`.venv`/`.git` | Medium | Medium | Monitor build/git locks; recommend excluding build caches or moving local clone outside OneDrive if issues arise |
