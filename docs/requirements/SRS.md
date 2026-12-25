# Software Requirements Specification (SRS)
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Phase | Phase 1 — Requirements & Architecture |
| Status | Awaiting Human Approval |
| Repository | `ai-content-personalization` (currently empty, not yet git-initialized) |

---

## 1. Introduction

### 1.1 Purpose
This Software Requirements Specification (SRS) defines the functional requirements, non-functional requirements, use cases, external interfaces, constraints, and unresolved requirements for the **Multi-Agent AI Content Personalization Engine**. It serves as the single authoritative baseline for all four coding agents and the Project Owner.

### 1.2 Scope
The platform is a web-based AI educational application that dynamically personalizes learning content based on each learner's profile, preferences, knowledge level, learning objectives, and feedback. It supports two content ingestion modes feeding a shared multi-agent personalization and validation pipeline:

- **Mode A — Topic-Based Content Generation:** Learner supplies an educational topic; the platform generates baseline educational content and personalizes it.
- **Mode B — Document-Based Personalization:** Learner uploads a `PDF`, `DOCX`, or `TXT` document; the platform extracts and normalizes section-based text and generates source-grounded personalized learning material while preserving the original content for comparison.

### 1.3 User Roles & Personas
| Role Identifier | Description | Privilege Scope |
| --- | --- | --- |
| `learner` | Default authenticated end user | Manages own profile, documents, lessons, versions, feedback, progress, and sessions |
| `admin` | Authorized operations/security administrator | Views system health, redacted AI usage metrics, security audit logs, and restricted account status controls. **No default access to private learner documents or lesson bodies** (see Section 7, `GAP-09`). |
| `unauthenticated` | Anonymous visitor | May access landing page, public health check (`/health/live`), and auth initiation/verification endpoints only |

### 1.4 Definitions & Abbreviations
- **OIDC:** OpenID Connect (federated authentication protocol over OAuth 2.0).
- **OTP:** One-Time Password delivered via email.
- **Baseline Content:** Either AI-generated canonical lesson content (Mode A) or extracted, normalized document sections (Mode B) retained as the comparison reference.
- **Personalized Version:** An immutable snapshot of adapted, validated, delivery-ready lesson content bound to a specific preference snapshot and workflow run.
- **RBAC:** Role-Based Access Control.
- **CSRF:** Cross-Site Request Forgery.

---

## 2. Functional Requirements

> All protected endpoints and operations enforce server-side authentication and ownership/role authorization. Requirement IDs map directly to `ACCEPTANCE_CRITERIA.md`, `API_CONTRACTS.md`, and `TEST_STRATEGY.md`.

### 2.1 Authentication & Identity Management (`FR-AUTH`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-AUTH-01` | Support Google Sign-In using standard OpenID Connect (Authorization Code + PKCE, `state`, and `nonce` verification) via a maintained library/service. | Must | No custom crypto protocols |
| `FR-AUTH-02` | Support Email OTP authentication using cryptographically random, single-use, time-limited, hashed OTP codes with strict attempt limits. | Must | Generic response prevents account enumeration |
| `FR-AUTH-03` | Enforce email verification where required before granting access to protected learner operations. | Must | Tracks `email_verified_at` |
| `FR-AUTH-04` | Manage sessions server-side using HTTP-only, `Secure`, appropriate `SameSite` cookies; never store session/auth tokens in `localStorage` or `sessionStorage`. | Must | Supports idle/absolute expiration |
| `FR-AUTH-05` | Provide secure logout that invalidates the server-side session and clears auth cookies; support listing and revoking active sessions and revoking all sessions. | Must | CSRF protected |
| `FR-AUTH-06` | Provide user profile management (display name, linked auth methods overview, account status visibility). | Must | Email changes require re-verification |
| `FR-AUTH-07` | Enforce RBAC (`learner`, `admin`) server-side on every protected operation. Frontend checks are UX-only. | Must | Default-deny policy |
| `FR-AUTH-08` | Support account recovery workflow for locked-out or inaccessible accounts without relying on email matching alone to bypass identity proofing. | Must | Exact flow pending approval (`DEC-03`) |
| `FR-AUTH-09` | Record security-relevant authentication events (login success/failure, OTP request/verify, logout, revocation, role/status change, linking attempt) in an audit log without logging secrets/OTPs. | Must | Requires `auth_audit_logs` table approval (`DEC-01`) |
| `FR-AUTH-10` | Support explicit, authenticated account linking when associating a second identity provider (`google_oidc` and `email_otp`) with an existing user. Never auto-link by email address alone. | Must | Requires step-up verification |

### 2.2 Learner Management (`FR-LRN`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-LRN-01` | Provide a learner dashboard summarizing recent lessons, in-progress/completed items, uploaded documents, pending feedback recommendations, and profile snapshot. | Must | Scoped to authenticated user |
| `FR-LRN-02` | Provide a learning preference questionnaire capturing all mandatory learner preferences. | Must | Onboarding + editable anytime |
| `FR-LRN-03` | Support learning level selection (`beginner`, `intermediate`, `advanced`). | Must | Enum-validated |
| `FR-LRN-04` | Support preferred explanation style (`concise`, `step_by_step`, `analogy_rich`, `socratic`, `example_driven`). | Must | Enum-validated |
| `FR-LRN-05` | Support preferred language selection (BCP 47 / ISO language code; default `en`). | Must | Exact language matrix pending (`GAP-08`) |
| `FR-LRN-06` | Support desired content length (`short`, `medium`, `long`). | Must | Mapped to target word/token ranges |
| `FR-LRN-07` | Support structured learning objectives (bounded list of short learner-defined goals). | Must | Max count & length validated |
| `FR-LRN-08` | Provide learning history and lesson progress tracking (`not_started`, `in_progress`, `completed`, completion percentage, timestamps). | Must | Exact completion rules pending (`GAP-11`) |

### 2.3 Content Generation & Shared Workflow (`FR-GEN`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-GEN-01` | Accept validated educational topic input (title/topic prompt, optional sub-goals, optional override preferences) for Mode A. | Must | Length-bounded, sanitized |
| `FR-GEN-02` | Generate and persist immutable baseline content for Mode A before personalization runs. | Must | Used as comparison source in Diff Viewer |
| `FR-GEN-03` | Execute the shared multi-agent workflow (`Preference Analysis → Baseline Preparation → Adaptation → Validation → Delivery`) for both Mode A and Mode B. | Must | Bounded retries, timeouts, token/cost caps |
| `FR-GEN-04` | Validate personalized content using deterministic checks first and optional AI-assisted rubric evaluation; persist structured validation results. | Must | Explicitly does not claim guaranteed factual correctness |
| `FR-GEN-05` | Persist lessons, immutable personalized versions, agent run telemetry (without secrets/internal prompts), and workflow status. | Must | Ownership-scoped |
| `FR-GEN-06` | Maintain full content version history per lesson and support re-personalization to produce a new version without overwriting prior versions. | Must | Tracks `version_number` and preference snapshot |
| `FR-GEN-07` | Expose safe workflow status tracking (`pending` → `completed`/`failed`/`timed_out`/`cancelled`) and actionable non-sensitive error messages. | Must | Never leaks stack traces or raw LLM errors |

### 2.4 Document Processing (`FR-DOC`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-DOC-01` | Provide secure authenticated multipart file upload storing binaries in private cloud object storage using server-generated safe identifiers. | Must | No binaries in PostgreSQL |
| `FR-DOC-02` | Validate file size, allowed extension, and actual file format (magic bytes / parser inspection). Reject mismatches, macros/executables, and encrypted PDFs safely. | Must | Default proposed caps: 10 MB PDF/DOCX, 2 MB TXT (`DEC-07`) |
| `FR-DOC-03` | Extract text from PDF files using PyMuPDF (`fitz`) with page and processing-time limits. | Must | OCR for scanned PDFs out of scope for MVP |
| `FR-DOC-04` | Extract text from DOCX files using `python-docx` safely (protecting against zip-bomb/decompression abuse and macro formats like `.docm`). | Must | Paragraphs/headings/lists |
| `FR-DOC-05` | Process TXT files with encoding detection/validation (UTF-8 strict or controlled fallback) and normalization. | Must | Reject null-byte/binary payloads |
| `FR-DOC-06` | Segment extracted text into ordered, normalized sections (`document_sections`) preserving heading hierarchy and source references. | Must | Original extracted content preserved |
| `FR-DOC-07` | Enforce strict ownership on document listing, section retrieval, personalization, and deletion; treat all extracted text as **untrusted data** during AI processing. | Must | Prompt-injection trust boundary |
| `FR-DOC-08` | Support source-grounded personalization for Mode B referencing original `document_sections`, flagging unsupported claims in validation. | Must | Retains original sections for Diff Viewer |

### 2.5 Feedback & Continuous Personalization (`FR-FBK`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-FBK-01` | Collect structured feedback per lesson version: difficulty rating (1–5), clarity rating (1–5), usefulness rating (1–5), and optional bounded written feedback. | Must | Ownership enforced |
| `FR-FBK-02` | Execute the Feedback Agent on submitted feedback to evaluate ratings and text and produce structured preference adjustment recommendations. | Must | Stored as `pending_review` if changes proposed |
| `FR-FBK-03` | Never silently overwrite significant learner profile preferences based on AI feedback recommendations. | Must | Explicit user confirmation required |
| `FR-FBK-04` | Allow the learner to explicitly `accept` or `dismiss` each proposed preference recommendation; accepting updates `learner_profiles` and logs the change. | Must | Atomic update |
| `FR-FBK-05` | Display historical feedback and recommendation statuses on the lesson and dashboard views. | Should | Read-only history |

### 2.6 Change Diff Viewer (`FR-DIFF`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-DIFF-01` | Display side-by-side comparison between original/baseline content and a selected personalized version (and optionally between any two versions of the same lesson). | Must | Ownership verified server-side |
| `FR-DIFF-02` | Visually highlight added text, removed text, and modified text with accessible non-color-only indicators (labels/icons/patterns/ARIA). | Must | WCAG AA compliant |
| `FR-DIFF-03` | Compute deterministic structural/text diffs on normalized content (never using unsanitized HTML rendering). | Must | XSS-safe rendering |
| `FR-DIFF-04` | Display metadata alongside diff (version numbers, timestamp, preference snapshot summary, validation status). | Should | Enhances transparency |

### 2.7 Administrative Features (`FR-ADM`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-ADM-01` | Restrict all `/api/v1/admin/*` endpoints strictly to authenticated users with role `admin`. | Must | Default-deny + audit failed attempts |
| `FR-ADM-02` | Provide application health monitoring view (API liveness, DB readiness, object storage readiness, AI provider configuration status, aggregated workflow failure rates). | Must | No secrets exposed |
| `FR-ADM-03` | Provide searchable, paginated security audit log visibility (`auth_audit_logs` and redacted AI usage aggregates). | Must | Read-only, PII-minimized |
| `FR-ADM-04` | Provide restricted account management (view user metadata, suspend/reactivate learner accounts with reason, revoke user sessions). Prevent self-suspension and removal of last active admin. | Must | Fully audited |

---

## 3. Non-Functional Requirements (`NFR`)

| ID | Category | Requirement | Target / Metric |
| --- | --- | --- | --- |
| `NFR-SEC-01` | Security | Zero hardcoded secrets; `.env` ignored by Git; secrets injected via environment / managed secret store. | Verified by CI secret scanning |
| `NFR-SEC-02` | Security | Server-side authorization & ownership checks on 100% of user-scoped resources; IDOR tests mandatory. | 0 unauthorized access findings |
| `NFR-SEC-03` | Security | Strict input validation via Pydantic (backend) and schema/UX validation (frontend); parameterized SQL via SQLAlchemy. | No raw SQL interpolation |
| `NFR-SEC-04` | Security | CSP, HSTS (prod), `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Frame-Options: DENY`, strict CORS allowlist. | Verified in integration tests |
| `NFR-SEC-05` | Security | Rate limiting on auth/OTP, uploads, and AI generation endpoints. | Configurable per-route quotas |
| `NFR-SEC-06` | Security | Prompt-injection mitigation: treat all uploaded docs and user topics/feedback as untrusted data with strict role boundaries and output schema validation. | Tested with adversarial corpus |
| `NFR-SEC-07` | Security | Dependency vulnerability scanning, SAST, and lockfile enforcement in CI. | 0 unaddressed Critical CVEs in prod |
| `NFR-SEC-08` | Security | Never expose internal system prompts, API keys, stack traces, or raw provider errors to clients. | Verified in error-handling tests |
| `NFR-REL-01` | Reliability | Bounded AI workflow execution with explicit timeouts, max retry limits (e.g., max 1 validation-driven revision), and graceful failure states. | No infinite loops |
| `NFR-REL-02` | Reliability | Atomic DB transactions for state transitions (lesson/version persistence, OTP consumption, recommendation acceptance). | Verified by integration tests |
| `NFR-REL-03` | Reliability | Idempotency considerations for feedback/generation submissions and safe retry on transient storage/DB failures. | Documented per endpoint |
| `NFR-REL-04` | Reliability | Health checks separate liveness (`/health/live`) from dependency readiness (`/health/ready`). | Returns 503 when DB unavailable |
| `NFR-PERF-01` | Performance | Standard CRUD API p95 latency (excluding AI calls and large uploads). | < 300 ms (target under dev/staging baseline) |
| `NFR-PERF-02` | Performance | Frontend initial route load and accessible interactive state. | Keep bundle lean; lazy-load Diff Viewer |
| `NFR-PERF-03` | Performance | Non-blocking handling of AI personalization & document extraction workflows (async status polling or worker). | API returns workflow ID promptly (`DEC-06`) |
| `NFR-PERF-04` | Performance | Paginated list endpoints with bounded `limit` (max 100). | No unbounded SELECT * |
| `NFR-MAINT-01` | Maintainability | Modular monolith with clear layer boundaries, zero circular imports, and type checking (`mypy`/strict TS). | Enforced in CI |
| `NFR-MAINT-02` | Maintainability | Contract-first development (`contracts/openapi.yaml` and `contracts/agent-schemas/`). | Changes require approval |
| `NFR-MAINT-03` | Maintainability | Structured JSON logging with correlation/request IDs and PII/secret redaction. | Standard across backend |
| `NFR-MAINT-04` | Maintainability | Schema changes exclusively via versioned Alembic migrations with downgrade review. | Never ad-hoc prod DDL |
| `NFR-A11Y-01` | Accessibility | Frontend targets WCAG 2.1 Level AA (keyboard nav, focus management, labels, contrast, ARIA status updates). | Verified by automated + manual checks |
| `NFR-A11Y-02` | Accessibility | Diff Viewer conveys additions, removals, and modifications via text/markers as well as color. | Tested in component tests |
| `NFR-COST-01` | Cost Control | Track input tokens, output tokens, latency, model ID, and estimated cost per `agent_run`. | Stored in DB |
| `NFR-COST-02` | Cost Control | Enforce per-request token limits and per-user daily/hourly generation quotas. | Exact caps pending (`DEC-09`) |
| `NFR-COST-03` | Cost Control | Prefer deterministic checks in Validation and Delivery agents to minimize LLM invocations. | Documented in `AGENT_WORKFLOW.md` |
| `NFR-PRIV-01` | Privacy | Private cloud object storage with no public bucket ACLs; encrypted in transit (TLS) and at rest. | Enforced by storage adapter |
| `NFR-PRIV-02` | Privacy | Account/document deletion removes user-accessible content and schedules object storage purge. | Retention SLA pending (`DEC-10`) |
| `NFR-PRIV-03` | Privacy | Selected AI provider must support data privacy commitments (zero training on API payloads preferred). | Evaluated in `DEC-02` |

---

## 4. Core Use Cases

| ID | Use Case | Primary Actor | Trigger | Main Success Outcome |
| --- | --- | --- | --- | --- |
| `UC-01` | Sign in with Google OIDC | Learner/Admin | Clicks "Continue with Google" | OIDC callback verified, session cookie set, audit event logged, redirected to dashboard |
| `UC-02` | Sign in / Verify via Email OTP | Learner | Submits email address | Generic confirmation returned, hashed OTP emailed; valid code establishes verified session |
| `UC-03` | Configure Learning Preferences | Learner | Onboarding or Profile settings | Validated profile saved with level, style, language, length, and objectives |
| `UC-04` | Generate Topic Lesson (Mode A) | Learner | Submits educational topic | Baseline generated → personalized → validated → delivered → persisted as v1 |
| `UC-05` | Upload & Personalize Document (Mode B) | Learner | Uploads PDF/DOCX/TXT | Validated, stored privately, extracted to sections → personalized → validated → delivered as v1 |
| `UC-06` | Re-personalize Lesson | Learner | Updates preferences & clicks Re-personalize | New immutable version (`v2+`) generated from preserved baseline/sections |
| `UC-07` | Compare Versions (Diff Viewer) | Learner | Opens Diff tab on lesson | Side-by-side accessible diff highlights added, removed, and modified content |
| `UC-08` | Submit Feedback & Review Recommendation | Learner | Rates lesson & submits notes | Feedback saved, Feedback Agent proposes adjustment, user explicitly accepts or dismisses |
| `UC-09` | Monitor Health, Audit Logs & Suspend User | Admin | Opens Admin Console | Views live health, audit logs, AI usage aggregates; suspends abusive account with reason |
| `UC-10` | Recover Account / Manage Sessions | Learner | Loses access or notices unfamiliar session | Revokes session(s) or completes approved recovery flow; audit event recorded |

---

## 5. External Interfaces & Service Dependencies

| Interface | Type | Status |
| --- | --- | --- |
| Browser Client (React + TS + Tailwind) | HTTPS / JSON REST + Cookies | Planned (Phase 2+) |
| Neon PostgreSQL | Managed Serverless Postgres (TLS) | Required external service |
| AI Model Provider API | HTTPS REST / SDK (TBD) | Requires selection (`DEC-02`) |
| Private Cloud Object Storage | S3-compatible / Cloud SDK (TBD) | Requires selection (`DEC-04`) |
| Google OIDC Provider | OAuth 2.0 / OIDC HTTPS | Requires OAuth client credentials |
| Transactional Email Provider | HTTPS API / SMTP for OTP | Requires selection (`DEC-05`) |
| GitHub & GitHub Actions | SCM & CI/CD | Requires repository initialization |

---

## 6. Out of Scope (Initial MVP)
- OCR for scanned/image-only PDFs or image-based DOCX elements.
- Real-time collaborative editing or multi-user shared classrooms.
- Native mobile apps (responsive web only).
- Payment processing, subscriptions, or billing.
- Microservices decomposition, Kubernetes orchestration, or multi-region active-active deployment.
- Audio/video ingestion or TTS narration.
- Support for legacy binary `.doc`, macro-enabled `.docm`, `.ppt`, or `.xlsx` uploads.

---

## 7. Identified Missing & Conflicting Requirements

| ID | Type | Issue Description | Impact | Proposed Resolution / Linked Decision |
| --- | --- | --- | --- | --- |
| `GAP-01` | Conflict | Section 10 specifies 12 DB tables, while Sections 2 & 11 mandate auth audit logging and Email OTP login/verification/recovery. | Cannot persist OTP challenges or audit logs securely without extra tables or an external IdP. | Approve 2 additional tables: `auth_audit_logs` and `email_otp_challenges` (`DEC-01`). |
| `GAP-02` | Ambiguity | "Account recovery" is mandatory, but auth is passwordless (Google OIDC + Email OTP). | Unclear what recovery mechanism is needed beyond OTP login + admin assistance. | Define passwordless recovery flow (`DEC-03`). |
| `GAP-03` | Ambiguity | "Maintained OIDC and email OTP-capable authentication solution" vs. "server-managed HTTP-only sessions in Neon PostgreSQL". | Managed SaaS auth (Clerk/Auth0) owns session storage; Authlib + custom DB sessions give full Neon control. | Choose architecture in `DEC-03`. |
| `GAP-04` | Missing | AI model provider and concrete token/cost caps are unspecified. | Blocks cost estimation, privacy review, and live AI integration. | Evaluate and select provider + dev/prod caps (`DEC-02`, `DEC-09`). |
| `GAP-05` | Missing | Cloud object storage vendor and transactional email vendor are unspecified. | Blocks Phase 3 (OTP email) and Phase 5 (document storage) live integration. | Select providers (`DEC-04`, `DEC-05`). |
| `GAP-06` | Missing | Sync vs. async execution model for multi-agent workflow and large document parsing is unspecified. | Risk of HTTP timeouts and lost work on crashes. | Select PostgreSQL-backed job execution or FastAPI background worker (`DEC-06`). |
| `GAP-07` | Missing | Specific file size, page count, and character limits are not defined. | Risk of DoS/memory exhaustion during parsing and high LLM costs. | Approve defaults (`DEC-07`). |
| `GAP-08` | Missing | Supported languages list (UI vs. generated content) is unspecified. | Impacts Validation Agent checks, prompts, and frontend i18n. | MVP: English UI, validated ISO content language list (`DEC-08`). |
| `GAP-09` | Missing | Admin RBAC scope is undefined (can admins view private content, promote admins, delete accounts, export data? How is initial admin created?). | Privacy and privilege-escalation risk. | Least privilege: metadata/audit only + CLI bootstrap for first admin (`DEC-11`). |
| `GAP-10` | Missing | Data retention windows (audit logs, soft-deleted accounts, orphaned objects, OTP records) are unspecified. | Compliance and storage cost risk. | Approve retention policy (`DEC-10`). |
| `GAP-11` | Missing | Progress tracking completion criteria and Diff Viewer comparison scope (baseline vs. version vs. arbitrary version pairs) are underspecified. | Affects API & UI UX. | Support manual status + optional read marker; compare baseline↔version and version↔version (`DEC-12`). |
| `GAP-12` | Missing | Directory structure includes `backend/app/core/`, `schemas/`, `services/`, `document_processing/` without explicit ownership in Section 7. | Could cause merge conflicts or ownership violations between agents. | Confirm ownership mapping in `AGENT_TASK_ALLOCATION.md` (`DEC-13`). |
| `GAP-13` | Missing | Deployment targets (staging/production hosting) and budget constraints are unspecified. | Blocks Phase 8 planning and CORS/cookie configuration design. | Select hosting platform (`DEC-14`). |
| `GAP-14` | Missing | Workspace is currently not a Git repository; branch protection & `CODEOWNERS` require GitHub remote setup. | Blocks feature-branch PR workflow until initialized. | Initialize Git repo with human approval before Phase 2. |

---

## 8. Unresolved Decisions Requiring Human Approval

All decisions referenced above (`DEC-01` through `DEC-15`) are consolidated with recommended options, alternatives, and risks in [`DEVELOPMENT_ROADMAP.md`](file:///c:/Users/mjais/OneDrive/Documents/anti_gravity_projec/ai-content-personalization/docs/requirements/DEVELOPMENT_ROADMAP.md#L61-L80) and summarized in the Phase 1 approval gate report.
