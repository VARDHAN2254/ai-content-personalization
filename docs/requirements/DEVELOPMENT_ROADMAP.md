# Development Roadmap & Decision Register
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.9.0 |
| Current Phase | Phase 8 — Deployment & Documentation (Active) |
| Next Gate | Final Release Approval & Live Vendor Sign-Off |

---

## 1. Phased Delivery Plan

Per project rules, **no phase may be skipped without explicit human approval**, and security requirements apply throughout every phase.

| Phase | Name | Primary Deliverables | Functional / Quality Exit Gate | Explicit Security Exit Criteria |
| --- | --- | --- | --- | --- |
| **Phase 1** | Requirements & Architecture | All 10 governance/design docs in `docs/`; gap & risk register; decision register; budget register; 4-agent allocation | Human approves docs and key decisions (`DEC-01`–`DEC-16`) | Threat model (`TH-01`–`TH-11`), trust boundaries, prompt-injection limits, privacy/DPA gates, and least-privilege RBAC documented and reviewed |
| **Phase 2** | Project Foundation | Branch protection & repo hygiene, `.gitignore`, `.env.example`, split contracts (`BACK-02A`/`BACK-02B`), independent React/FastAPI/AI scaffolds, Neon dev DB, Alembic core + `workflow_jobs` migration plan (`DEC-06`), auth migration gated on `DEC-03`, CI + test harnesses | CI passes on feature branches; contracts validated; DB connects & migrates cleanly on Neon dev; PR approved | `gitleaks` secret scan, `bandit` SAST, `pip-audit`/`npm audit`, `CODEOWNERS`, Dependabot, and `main` branch protection enabled; zero real secrets or `.env` committed; staging/prod cookie/header config defaults asserted |
| **Phase 3** | Authentication & Learner Profiles | Google OIDC, Email OTP, server-managed HTTP-only sessions, context-specific CSRF, shared rate limiting, audit logging, profile/preferences CRUD, RBAC, auth integration tests | `AC-AUTH-01`–`10`, `AC-LRN-01`–`03` pass; PR approved | No session tokens/IDs in JSON or `localStorage`; session rotation, CSRF lifecycle, OTP abuse limits/HMAC rotation, `__Host-` prod cookie flags, trusted-proxy check, and 4-actor IDOR/RBAC tests pass |
| **Phase 4** | Topic-Based Content Generation (Mode A) | Durable PostgreSQL job runner (claiming, leases, crash recovery, idempotency, cancel), independent `personalization_graph`, baseline generator, Preference/Adaptation/Validation/Delivery agents, Mode A API & UI, version history, reliability tests | `AC-GEN-01`–`07` pass with `MockLLMClient` & sandbox LLM; Golden Set calibrated | Retry/timeout/token/quota caps verified; `failed` validation never converts to `passed_with_warnings`; canary/safety checks pass; zero direct PII sent to LLM; least-privilege worker DB posture verified; job reliability suite (`TEST_STRATEGY.md` §3.5) passes |
| **Phase 5** | Document Personalization (Mode B) | Secure multipart upload, isolated parser sandbox (`PyMuPDF`/`python-docx`/`TXT`), private object storage adapter, section segmentation, source-grounded adaptation, upload security tests | `AC-DOC-01`–`06` pass; PR approved | Malicious upload corpus (polyglot, macro, zip-bomb, XXE, path traversal, encrypted PDF) blocked; parser sandbox CPU/memory/timeout/FS/network isolation & temp cleanup verified; private bucket blocks public ACLs; prompt-injection corpus shows `0` leaks |
| **Phase 6** | Feedback & Diff Viewer | Feedback form & API, independent `feedback_graph` (Feedback Agent + explicit `accept`/`dismiss`), accessible side-by-side Diff Viewer, version switcher, progress tracking | `AC-FBK-01`–`03`, `AC-DIFF-01`–`02` pass; manual screen-reader check complete | Zero silent `learner_profiles` mutations verified; XSS/malicious Markdown (`<script>`, `javascript:`) escaped in Lesson & Diff Viewer; Workflow B failure isolation verified; composite ownership FKs enforced |
| **Phase 7** | Security & Quality Assurance | Full integration, contract, DB, job, and Playwright E2E suites; human-reviewed Golden-Set eval; performance profiling; a11y audit; dependency & SAST review | ≥80% target coverage on critical backend modules; 100% `AC-*` mapped & executed; `0` unresolved P0/P1 defects | `0` unaddressed Critical CVEs/findings; red-team prompt-injection review complete; dual-reviewed Golden-Set quality thresholds met; DPA/privacy/consent review signed off; any residual risks documented in `docs/security/RISK_ACCEPTANCE.md` with owner & expiry |
| **Phase 8** | Deployment & Documentation | Staging deployment, backup-restore/rollback/storage-deletion/secret-rotation drills, production deployment (gated), monitoring/alerting, user/tech docs, final demo | Smoke tests pass on staging & prod; explicit human go-live approval | TLS/HSTS/CSP/CORS/trusted-proxy verified on staging; backup restore + tombstone replay, migration rollback, deploy rollback, secret rotation (`hmac_key_id`), and `24h` object deletion SLA tested; prod secrets in managed store only |

---

## 2. Implementation Backlog (Phase 2–6 — Do Not Execute Yet)

### Phase 2: Project Foundation
> **Parallelism Note:** Once `BACK-02A` is approved, Backend (`BACK-03`) and Frontend (`BACK-06`) can scaffold **independently**. Once `BACK-02B` is approved, AI (`BACK-05`) can scaffold **independently** using `MockLLMClient` without waiting for `BACK-02A`, `BACK-03`, or live `DEC-02` credentials.

| Issue ID | Title | Owner Agent | Dependencies | Priority |
| --- | --- | --- | --- | --- |
| `BACK-01` | Repo hygiene: verify `.gitignore`, add `.gitattributes`, `.env.example`, `CONTRIBUTING.md`, `SECURITY.md`, `README.md` *(repo initialized as private GitHub repo)* | Agent 4 (DevOps/QA) | Human approval | P0 |
| `BACK-02A` | Author minimal approved API contracts (`contracts/openapi.yaml` — health, auth, profile, docs, lessons, jobs, feedback, admin, cursor pagination, `AsyncJobResponse`, error envelope) | Agent 2 (Backend; reviewed by 1, 3, 4 & Human) | Phase 1 approval | P0 |
| `BACK-02B` | Author AI-agent JSON/Pydantic schemas (`contracts/agent-schemas/*.json` — all 5 agents, validation statuses, `workflow_run_id` contract) | Agent 3 (AI; reviewed by 2, 4 & Human) | Phase 1 approval | P0 |
| `BACK-03` | Scaffold `backend/` (FastAPI, Pydantic v2, settings loader, structured redacted logging, canonical `/health/live`, `/health/ready`, error envelope, security headers middleware) | Agent 2 (Backend) | `BACK-02A`, `DEC-15` | P0 |
| `BACK-04` | Configure SQLAlchemy 2.x engine, Neon PostgreSQL dev connection, Alembic setup, and non-auth core domain tables (`learner_profiles`, `documents`, `document_sections`, `lessons`, `personalized_versions`, `agent_runs`, `validation_results`, `feedback`, `learning_progress`) with composite ownership FKs | Agent 2 (Backend) | `BACK-03`, `DEC-15` | P0 |
| `BACK-04A` | Plan & author `workflow_jobs` schema and Alembic migration design (atomic claiming, leases, crash recovery, cancellation, idempotency, `request_payload_hash`, partial unique indexes) | Agent 2 (Backend; reviewed by 3, 4 & Human) | `BACK-04`, `DEC-06` | P0 |
| `BACK-04B` | Finalize & author initial authentication Alembic migration (`users`, `auth_accounts`, `sessions`, `email_otp_challenges`, `auth_audit_logs`, canonical `email` check) — **strictly gated on `DEC-03`** | Agent 2 (Backend; reviewed by 4 & Human) | `BACK-04`, `DEC-01`, **`DEC-03`** | P0 |
| `BACK-05` | Scaffold `backend/app/ai/`, `backend/app/agents/`, and `backend/app/workflows/` with `LLMClient` interface, `MockLLMClient`, and separate `personalization_graph` / `feedback_graph` skeletons *(live vendor adapter added later after `DEC-02`)* | Agent 3 (AI) | `BACK-02B`, `DEC-15` | P0 |
| `BACK-06` | Scaffold `frontend/` (Vite + React + TypeScript strict + Tailwind CSS + router + cookie/CSRF API client + typed DTOs from `openapi.yaml` + error boundary) | Agent 1 (Frontend) | `BACK-02A`, `DEC-15` | P0 |
| `BACK-07` | Configure GitHub Actions CI (triggers per `TEST_STRATEGY.md` §5, lint, typecheck, contract drift, Alembic upgrade/downgrade, Pytest, Vitest, `gitleaks`, `bandit`, `pip-audit`, `npm audit`), `CODEOWNERS`, `dependabot.yml`, and `main` branch protection checklist | Agent 4 (DevOps/QA) | `BACK-01`, `BACK-03`, `BACK-05`, `BACK-06` | P0 |
| `BACK-08` | Set up Playwright E2E harness and mocked-backend smoke test | Agent 4 (DevOps/QA) | `BACK-06` | P1 |

### Phase 3: Authentication & Learner Profiles
| Issue ID | Title | Owner Agent | Dependencies | Priority |
| --- | --- | --- | --- | --- |
| `AUTH-01` | Implement `users`, `auth_accounts`, `sessions`, `email_otp_challenges`, `auth_audit_logs` repositories & service layer (canonical email, public `session_handle_id`, `hmac_key_id` ring) | Agent 2 (Backend) | `BACK-04B`, **`DEC-03`**, `DEC-01` | P0 |
| `AUTH-02` | Implement Email OTP request/verify with per-email/IP limits, `60s` cooldown, 1-active challenge, supersede-on-resend, atomic consume, and email adapter | Agent 2 (Backend) | `AUTH-01`, `DEC-05`, shared rate-limit store decision | P0 |
| `AUTH-03` | Implement Google OIDC start/callback with PKCE (`S256`), `state`, `nonce`, redirect allowlist, and explicit authenticated account linking | Agent 2 (Backend) | `AUTH-01`, **`DEC-03`** | P0 |
| `AUTH-04` | Implement CSRF token lifecycle (pre-auth / OIDC / session-bound), session rotation/expiry/revocation, `__Host-` cookie deployment rules, trusted proxy parsing, RBAC, and account status checks | Agent 2 (Backend) | `AUTH-01` | P0 |
| `AUTH-05` | Implement `/profile`, `/dashboard`, `/history`, and metadata-only `/admin/*` endpoints with strict authorization | Agent 2 (Backend) | `AUTH-04`, `DEC-11` | P0 |
| `AUTH-06` | Build Login (Google + Email OTP), Verification, Recovery, Session Management, and Learner Preference Questionnaire UI | Agent 1 (Frontend) | `BACK-02A`, `AUTH-02`–`AUTH-05` | P0 |
| `AUTH-07` | Write auth lifecycle, IDOR 4-actor matrix, CSRF, `__Host-` cookie, spoofed proxy, OTP race/cooldown/HMAC rotation, and cross-worker rate-limit tests (`AC-AUTH-01`–`10`) | Agent 4 (DevOps/QA) | `AUTH-04`, `AUTH-05` | P0 |

### Phase 4: Topic-Based Content Generation (Mode A) & Durable Job Runner
| Issue ID | Title | Owner Agent | Dependencies | Priority |
| --- | --- | --- | --- | --- |
| `GEN-01` | Implement PostgreSQL-backed durable job runner (`FOR UPDATE SKIP LOCKED`, `150s` leases / `30s` heartbeat, `lease_token` CAS, crash-recovery sweeper, `max_attempts = 3` backoff, cancellation, `Idempotency-Key` + `request_payload_hash`, duplicate prevention) & least-privilege worker DB posture | Agent 2 (Backend) | `BACK-04A`, `DEC-06` | P0 |
| `GEN-02` | Implement live `LLMClient` adapter (post-`DEC-02` privacy/DPA gate), PII-stripping prompt builder, token/cost tracking, and timeout caps | Agent 3 (AI) | `BACK-05`, `DEC-02`, `DEC-09` | P0 |
| `GEN-03` | Implement `personalization_graph` (baseline generator, Preference, Adaptation, Validation Checklist with **no auto-conversion of `failed` → `passed_with_warnings`**, deterministic Delivery) | Agent 3 (AI) | `GEN-02`, `DEC-08`, `DEC-09` | P0 |
| `GEN-04` | Wire Mode A API endpoints (`POST /lessons/topic`, `/personalize`, `/jobs/{id}`, `/jobs/{id}/cancel`, `/lessons/{id}/status`, `/versions`, `/versions/{vid}`) returning canonical `AsyncJobResponse` | Agent 2 (Backend) | `GEN-01`, `GEN-03`, `AUTH-05` | P0 |
| `GEN-05` | Build Mode A Topic Input, async polling/cancel UI, Lesson Viewer, and Version History switcher | Agent 1 (Frontend) | `GEN-04`, `AUTH-06` | P0 |
| `GEN-06` | Write durable job reliability test suite (`TEST_STRATEGY.md` §3.5: concurrent claiming, worker crash, lease expiry, crash recovery, idempotency conflict, cancellation, duplicate prevention, retry exhaustion) | Agent 4 (DevOps/QA) | `GEN-01`, `GEN-04` | P0 |
| `GEN-07` | Build initial Golden Set & calibrate `personalization_graph` validation thresholds (`AC-GEN-01`–`07`) | Agent 3 + Agent 4 (Human review) | `GEN-03` | P1 |

### Phase 5–6 High-Level Epics
- **Phase 5 (`DOC-01`..`DOC-07`):** Private object storage adapter (`DEC-04`), file validator, isolated subprocess parser sandbox (`PyMuPDF`/`python-docx`/`TXT`, CPU/mem/timeout/FS/network caps, `DEC-07`), section normalizer, Mode B API + snapshot preservation on delete (`source_document_deleted_at`), Upload UI, source-grounded adaptation, upload & prompt-injection tests (`AC-DOC-01`–`06`).
- **Phase 6 (`FBK-01`..`FBK-05`, `DIFF-01`..`DIFF-03`):** Feedback API & UI, independent `feedback_graph` (`agent_runs.feedback_id` acyclic link) with explicit `accept`/`dismiss`, deterministic diff engine/component, accessible side-by-side Diff Viewer, manual screen-reader check, progress tracking UI, E2E tests (`AC-FBK-01`–`03`, `AC-DIFF-01`–`02`).

---

## 3. Decisions Register (Approved & Pending)

> **Important:** Only decisions marked **Approved** below have explicit human Project Owner sign-off. All **Pending** items remain unapproved proposals. (`DEC-01`–`DEC-15` are preserved verbatim; `DEC-16` was added during Phase 1 review to address cross-worker rate limiting.)

| ID | Decision Topic | Options | Recommended / Approved Direction | Needed Before | Status |
| --- | --- | --- | --- | --- | --- |
| `DEC-01` | Schema additions beyond 12 initial tables | (A) Add `auth_audit_logs` + `email_otp_challenges` (with `hmac_key_id`) in Postgres; (B) External audit/OTP store only | **Option (A)** approved: transactional consistency in Neon Postgres without extra vendor deps. | Phase 2 (`BACK-04B`) | **Approved (Option A)** |
| `DEC-02` | Primary AI Model / Provider | (A) Google Gemini API; (B) OpenAI API; (C) Anthropic Claude API; (D) Multi-provider adapter with tiered routing | **Staging Approved: Google Gemini API (AI Studio free tier)** — no credit card required, hard HTTP `429` cap; configurable model IDs (default to current non-deprecated Flash / Flash-Lite variants such as `gemini-3.8-flash` / `gemini-3.8-flash-lite`; avoid deprecated `2.5` models). Opt-in `GeminiLLMClient` behind `LLMClient`; `MockLLMClient` remains the offline dev/CI default. | Phase 4 (`GEN-02`) / Staging | **Approved — Staging (Google Gemini API free tier)** |
| `DEC-03` | Authentication Implementation | (A) FastAPI + `Authlib` (Google OIDC) + DB-backed sessions + custom hashed OTP via email API; (B) Managed Auth SaaS (Clerk/Auth0/Descope); (C) Self-hosted Ory/Keycloak | **Option (A)** approved: `Authlib` OIDC + Postgres DB-backed sessions + hashed OTP. | Phase 2 (`BACK-04B`) / Phase 3 | **Approved (Option A)** |
| `DEC-04` | Private Cloud Object Storage | (A) Cloudflare R2 (zero egress); (B) AWS S3; (C) Google Cloud Storage; (D) Local MinIO/temp strictly for dev/test; (E) Neon Object Storage (S3-compatible) | **Staging Approved: Neon Object Storage** (5 GB included on Neon Free, no card, S3-compatible, private buckets, path-style addressing, SigV4 only; supported regions `aws-us-east-2`, `aws-us-east-1`, `aws-eu-central-1`, `aws-ap-southeast-1`; Backblaze B2 noted as 10 GB no-card fallback via the same S3 adapter). `LocalObjectStorageAdapter` remains the offline dev/CI default. | Phase 5 / Staging | **Approved — Staging (Neon Object Storage; B2 fallback)** |
| `DEC-05` | Transactional Email Provider (OTP & Verification) | (A) Resend; (B) AWS SES; (C) Postmark; (D) Local Mailpit stub for dev | **Staging Approved: Resend** (3,000 emails/mo, 100/day free, no card; custom domain SPF/DKIM required for arbitrary recipient OTP delivery; Brevo noted as SMTP fallback). `MailpitEmailSender` / `InMemoryEmailSender` remain offline dev/CI defaults. | Phase 3 (`AUTH-02`) / Staging | **Approved — Staging (Resend; Brevo SMTP fallback)** |
| `DEC-06` | Async Workflow Execution Model | (A) FastAPI `BackgroundTasks` (fragile on restart); (B) PostgreSQL-backed durable `workflow_jobs` runner; (C) Redis + Celery/ARQ/Dramatiq | **Option (B) approved** with **exclusive-arc nullable FK columns** (`lesson_id`, `document_id`, `feedback_id`), composite ownership FKs, `num_nonnulls(...) = 1`, `job_type` consistency CHECK, and 3 per-target active-job partial unique indexes. | Phase 2 (`BACK-04A`) / Phase 4 | **Approved (Option B — Exclusive-Arc FKs)** |
| `DEC-07` | Document Upload & Sandbox Limits | `10 MB` PDF/DOCX, `2 MB` TXT (`<= 256 KB` sync threshold), `50` pages, `200k` chars, `10s` CPU, `256–512 MB` RSS, `15s` timeout, DOCX zip-bomb/XXE limits, no OCR | **Proposed defaults approved** incl. `TXT <= 256 KB` synchronous upload threshold. | Phase 5 | **Approved** |
| `DEC-08` | Supported Languages | (A) English UI + small explicit ISO allowlist; (B) English only for MVP | **Option (A) with English-only UI**; evaluate non-English validation quality before claiming parity. | Phase 4 (`GEN-03`) | Pending |
| `DEC-09` | Token, Retry, Timeout, Rate-Limit & Cost Caps | Max `1` revision retry, `max_attempts = 3` infra retries, `45s`/`120s` timeouts, `20` lessons/user/day, OTP caps (`5/h`, `10/24h`, `60s` cooldown) | **Accept proposed defaults** and recalibrate after Phase 4 benchmarking. | Phase 3 / Phase 4 | Pending |
| `DEC-10` | Data Retention, Snapshot & Backup Policy | OTP `24h`, sessions `30d`, jobs `30d`/`90d`, docs/sections purge `24h`, audit `365d`, `source_document_deleted_at` snapshot retention, `0d`/`30d` account grace, `7–30d` Neon PITR | **Accept proposed defaults** pending institutional/legal review (plus `NFR-PRIV-05` consent storage choice). | Phase 3 / Phase 5 | Pending |
| `DEC-11` | Admin RBAC & Bootstrap | (A) Least-privilege metadata-only admin (no private lesson/doc bodies) + CLI first-admin bootstrap; (B) Moderation content access | **Option (A)** approved: least-privilege metadata-only admin + one-time CLI bootstrap. | Phase 3 (`AUTH-05`) | **Approved (Option A)** |
| `DEC-12` | Progress Tracking & Diff Scope | Manual status + Mark Complete; Diff supports baseline↔version and version↔version | **Accept proposed defaults**. | Phase 6 | Pending |
| `DEC-13` | Shared Folder Ownership Mapping | Map `core/`, `schemas/`, `services/`, `document_processing/`, `contracts/` to exact primary/review owners | **Approved**: 4-agent folder ownership matrix in [`AGENT_TASK_ALLOCATION.md`](./AGENT_TASK_ALLOCATION.md). | Phase 2 | **Approved** |
| `DEC-14` | Staging/Prod Hosting, Cookie Topology & Budget | (A) Static CDN + Container API + Neon (same-registrable-site domain); (B) Single PaaS (API + static) | **Staging Approved: Render Free Web Service** (FastAPI API from `backend/Dockerfile`, background `workflow_jobs` runner inside API process for staging) **+ Render Static Site** (frontend SPA) **+ Neon Postgres**. Configure `TRUSTED_PROXY_CIDRS` and same-parent-domain or `/api` proxy for HTTP-only `SameSite` session cookies. | Phase 7 / Phase 8 / Staging | **Approved — Staging (Render + Neon Postgres)** |
| `DEC-15` | Major Package Version Approval | Verify compatible maintained versions & commit lockfiles for React, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, LangGraph, PyMuPDF, python-docx, Authlib, Playwright, Vitest | **Approved**: verify and lock latest compatible maintained versions before installing. | Phase 2 | **Approved** |
| `DEC-16` *(new)* | Cross-Worker Rate-Limit Backing Store | (A) PostgreSQL counters (no extra infra); (B) Managed cache (e.g., Redis/Upstash) | **Option (A) approved**: PostgreSQL counters (no extra Redis infra for MVP). | Phase 3 (`AUTH-02`) | **Approved (Option A)** |

---

## 4. Risks & Mitigation Summary

| Risk ID | Category | Description | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- | --- | --- |
| `RISK-01` | Architecture | Circular imports or leaked DB/AI logic across modular monolith layers | Medium | Medium | Enforce import boundaries, split contracts (`BACK-02A`/`BACK-02B`), and CI lint checks |
| `RISK-02` | Security | Prompt injection via uploaded documents, topics, or feedback overriding instructions | High | High | 5-layer defense-in-depth, zero tools/secrets, output validation, adversarial corpus (acknowledge non-100% LLM immunity) |
| `RISK-03` | Quality / Trust | Hallucinations or unsupported factual claims presented as truth | High | Medium | Ground Mode B in sections, never auto-downgrade `failed` → `passed_with_warnings`, Golden-Set calibration, visible non-guarantee disclaimer |
| `RISK-04` | Security | Cross-user data exposure (IDOR) in lessons, documents, diffs, jobs, or feedback | Medium | Critical | Enforce `owner_user_id` predicates + PostgreSQL composite ownership FKs + 4-actor IDOR test matrix |
| `RISK-05` | Cost / Abuse | Runaway LLM spend via loops, abuse, or unmonitored usage | Medium | High | Max `1` revision retry, strict timeouts/tokens, daily quota, budget alerts (§5) |
| `RISK-06` | Reliability | Worker crashes, duplicate runs, or partial persistence during async jobs | Medium | Medium | `workflow_jobs` table (`SKIP LOCKED`, leases, CAS, crash sweeper, `Idempotency-Key` + payload hash) + reliability tests (`GEN-06`) |
| `RISK-07` | Process | Concurrent coding agents editing shared files or drifting from contracts | Medium | Medium | Strict folder ownership, Git worktrees, `CODEOWNERS`, contract parity CI, weekly checkpoints (§6) |
| `RISK-08` | Environment | Repo inside OneDrive may cause sync locks on `.git/`, `node_modules/`, or `.venv/` | Medium | Medium | Monitor locks early in Phase 2; exclude build caches or move local clone outside OneDrive if needed |
| `RISK-09` | Security / Scale | Per-process in-memory rate limits bypassed across multiple API workers | Medium | High | Select shared rate-limit backing store (`DEC-16`) + cross-worker test in `AUTH-07` |
| `RISK-10` | Schedule / Rework | Starting auth DB migrations before `DEC-03` approval causes schema rework | Medium | Medium | Gate `BACK-04B` and `AUTH-01` explicitly on `DEC-03` approval |
| `RISK-11` | Budget | Unplanned cloud/LLM costs exceeding project budget | Medium | Medium | Track spend against Budget Register (§5); use offline mocks in CI and alert thresholds on live services |

---

## 5. Project Budget Register *(Estimates / Caps Pending Human Approval)*

> **Note:** Exact vendor pricing varies by region, plan, and usage. Figures below are **proposed monthly planning caps** (not approved vendor quotes) assuming free/hobby tiers during early dev and controlled spend during staging/MVP pilot. Paid upgrades require explicit human approval.

| Category | Vendor / Service | Dev / CI Target | Staging / MVP Target Cap | Primary Cost Drivers & Guardrails | Approval Status |
| --- | --- | --- | --- | --- | --- |
| **AI Model API** | TBD (`DEC-02`) | `$0` (`MockLLMClient` in CI) | TBD (e.g., hard monthly cap + `50%/80%/100%` alerts) | Input/output tokens, Mode B doc length, eval runs; guardrails: `20` lessons/user/day, `1` revision retry, `24k` in / `4k` out caps | Pending `DEC-02` & `DEC-09` |
| **Database** | Neon PostgreSQL | Free tier (dev branch) | Free/Launch tier (scale by compute hrs) | Compute hours, storage, PITR backup retention (`7–30d`); idle autosuspend in dev/staging | Pending `DEC-10` & `DEC-14` |
| **Private Object Storage** | TBD (`DEC-04`: R2 / S3 / GCS) | `$0` (local temp/MinIO) | Low single-digit GB cap | Stored bytes, PUT/GET ops, egress (R2 zero egress); guardrails: `10 MB` upload cap, `24h` purge on delete | Pending `DEC-04` |
| **Transactional Email** | TBD (`DEC-05`: Resend / Postmark / SES) | `$0` (Mailpit local stub) | Free/entry tier | OTP/verification email volume; guardrails: `60s` cooldown, `5/h` per-email cap | Pending `DEC-05` |
| **Hosting & CI** | TBD (`DEC-14`) + GitHub Actions | Free tier (private repo mins) | Entry container + static CDN cap | API container RAM/CPU (incl. isolated parser sandbox), CI minutes; monitor Actions usage | Pending `DEC-14` |

---

## 6. Weekly Four-Agent Integration Checkpoints

Conduct a structured **weekly integration checkpoint** (reviewed by the Project Owner) whenever active development is underway:

| Step | Participants | Checklist / Output |
| --- | --- | --- |
| **1. Contract & Schema Sync** | Agent 2, Agent 3, Agent 1 | Verify `contracts/openapi.yaml`, `contracts/agent-schemas/*.json`, TS DTOs, and Alembic heads have zero unapproved drift |
| **2. Branch & Ownership Audit** | Agent 4 + All | Confirm all active PRs use isolated feature branches/worktrees, touch only owned paths (or have approval), and pass CI gates |
| **3. Integration & Smoke Review** | Agent 1, Agent 2, Agent 3, Agent 4 | Validate latest integrated flow (mocks + staging when active), triage flaky/failing tests, review job/auth/upload error metrics |
| **4. Security, Cost & Risk Pulse** | Agent 4 + Human Owner | Review Dependabot/CVE/secret-scan alerts, AI token/cost spend vs. §5 Budget Register, open `RISK-*` items, and `RISK_ACCEPTANCE.md` expiries |
| **5. Approval Gate & Next Week Plan** | Human Project Owner | Resolve blocked `DEC-*` approvals, re-prioritize backlog issues, and sign off cross-agent handoffs |
