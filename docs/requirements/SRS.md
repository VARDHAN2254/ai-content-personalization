# Software Requirements Specification (SRS)
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.2.0-draft |
| Phase | Phase 1 — Requirements & Architecture |
| Status | Awaiting Human Approval (recommendations are not approved) |
| Repository | `VARDHAN2254/ai-content-personalization` (private GitHub repo initialized; branch protection pending) |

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

> All protected endpoints and operations enforce server-side authentication and ownership/role authorization. Requirement IDs map directly to [`ACCEPTANCE_CRITERIA.md`](./ACCEPTANCE_CRITERIA.md), [`API_CONTRACTS.md`](../architecture/API_CONTRACTS.md), and [`TEST_STRATEGY.md`](../testing/TEST_STRATEGY.md).

### 2.1 Authentication & Identity Management (`FR-AUTH`)

> **Pending Architecture Decision (`DEC-03`):** The concrete authentication implementation architecture—self-managed OIDC/OTP with database-backed sessions versus a managed OIDC/OTP identity provider—is **pending review and approval** of [`ARCHITECTURE.md`](../architecture/ARCHITECTURE.md). Requirements below define mandatory security and behavioral outcomes without finalizing vendor or library selection.

| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-AUTH-01` | Support Google Sign-In using standard OpenID Connect (Authorization Code + PKCE, `state`, and `nonce` verification) via a maintained library/service. | Must | No custom crypto protocols; implementation pending `DEC-03` |
| `FR-AUTH-02` | Support Email OTP authentication using cryptographically random, single-use, time-limited, hashed OTP codes with strict attempt limits. | Must | Generic response prevents account enumeration; pending `DEC-03` & `DEC-05` |
| `FR-AUTH-03` | Enforce email verification where required before granting access to protected learner operations. | Must | Tracks `email_verified_at` |
| `FR-AUTH-04` | Manage sessions server-side using HTTP-only, `Secure`, appropriate `SameSite` cookies; never return secret session tokens in JSON responses or store them in `localStorage`/`sessionStorage`. Public session UUID handles (`sessions.id`) are metadata-only and never authenticate requests. | Must | Supports rotation, idle/absolute expiration; session store pending `DEC-03` |
| `FR-AUTH-05` | Provide secure logout that invalidates the server-side session and clears session & CSRF cookies; rotate session/CSRF tokens on auth transitions; support listing/revoking active sessions by public handle and revoking all sessions. | Must | Session-bound CSRF protected |
| `FR-AUTH-06` | Provide user profile management (display name, linked auth methods overview, account status visibility). | Must | Email changes require re-verification |
| `FR-AUTH-07` | Enforce RBAC (`learner`, `admin`) server-side on every protected operation. Frontend checks are UX-only. Under least-privilege default (`DEC-11`), `admin` has no access to other users' private documents, lessons, diffs, feedback bodies, or profiles. | Must | Default-deny policy |
| `FR-AUTH-08` | Support account recovery workflow for locked-out or inaccessible accounts without relying on email matching alone to bypass identity proofing. | Must | Pending architecture review (`DEC-03`) |
| `FR-AUTH-09` | Record security-relevant authentication events (login success/failure, OTP request/verify, logout, revocation, role/status change, linking attempt) in an audit log without logging secrets/OTPs. | Must | Storage backing pending `DEC-01` & `DEC-03` |
| `FR-AUTH-10` | Support explicit, authenticated account linking when associating a second identity provider (`google_oidc` and `email_otp`) with an existing user. Never auto-link by email address alone. | Must | Requires step-up verification; flow pending `DEC-03` |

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
| `FR-GEN-03` | Execute the shared personalization and validation workflow (`Preference Analysis → Adaptation → Validation → Delivery`) after each mode's distinct preparation stage (see Section 2.3.1). | Must | Bounded retries, timeouts, token/cost caps |
| `FR-GEN-04` | Validate personalized content using deterministic checks first and optional AI-assisted rubric evaluation against measurable criteria (Section 2.3.2); persist sanitized validation diagnostics without exposing unsafe or invalid draft content to learners. | Must | Explicitly does not claim guaranteed factual correctness |
| `FR-GEN-05` | Persist lessons, immutable personalized versions, agent run telemetry (without secrets/internal prompts), and workflow status. | Must | Ownership-scoped |
| `FR-GEN-06` | Maintain full content version history per lesson and support re-personalization to produce a new version without overwriting prior versions. | Must | Tracks `version_number` and preference snapshot |
| `FR-GEN-07` | Expose safe asynchronous workflow status tracking (`pending` → `completed`/`failed`/`timed_out`/`cancelled`) and actionable non-sensitive error messages (see Section 2.3.3). | Must | Never leaks stack traces or raw LLM errors |

#### 2.3.1 Separate Processing Workflows: Mode A vs. Mode B
While both modes converge on the shared personalization, validation, delivery, and feedback stages, their ingestion and baseline preparation workflows are distinct:

| Stage | Mode A: Topic-Based Generation | Mode B: Document-Based Personalization | Shared / Distinct |
| --- | --- | --- | --- |
| 1. Input Validation | Validate topic string length/format, optional objectives, and preference overrides; apply untrusted-input framing and per-user quota checks. | Validate multipart upload (size, extension allowlist, magic bytes/parser structure, macro/encryption rejection), ownership, and quota. | Distinct |
| 2. Source Preparation | Enqueue lesson job; no file storage involved. | Store binary in private cloud object storage using server-generated opaque key; extract text (`PyMuPDF` / `python-docx` / `TXT`); normalize and segment into ordered `document_sections`. | Distinct |
| 3. Preference Analysis | Run Preference Agent on learner profile, objectives, and optional overrides. | Run Preference Agent on learner profile, objectives, selected section scope, and optional overrides. | Shared |
| 4. Baseline Preparation | Generate neutral, immutable baseline educational content from the topic via AI call and persist before adaptation (`baseline_content`). | Deterministically load owner-verified, extracted `document_sections` as the immutable baseline reference (no AI rewrite of source). | Distinct |
| 5. Content Adaptation | Adapt generated baseline to learner preferences while preserving objectives. | Generate **source-grounded** adaptation from extracted sections, attaching `source_section_indices` to each section; treat document text strictly as untrusted data. | Shared agent, mode-specific grounding |
| 6. Validation | Check schema, length, objective coverage, difficulty alignment, safety, and internal consistency against generated baseline. | All Mode A checks **plus** source-reference integrity (`source_section_indices` valid) and source-grounded unsupported-claim checks against `document_sections`. | Shared agent, Mode B adds grounding checks |
| 7. Delivery & Persistence | Deterministic formatting, HTML/URL sanitization, immutable version persistence (`v1+`), Diff Viewer comparison against generated baseline. | Deterministic formatting, HTML/URL sanitization, immutable version persistence (`v1+`), Diff Viewer comparison against original extracted document sections. | Shared |

> **Re-personalization, Source Deletion & Independent Feedback Workflow:** Re-personalization skips Stage 2 and Stage 4, reusing the preserved immutable baseline content (Mode A) or copied `baseline_content`/`baseline_sections_json` snapshot (Mode B) to produce a new `personalized_versions` record (`v2+`). If a Mode B source document is deleted, **existing lessons with a populated immutable snapshot can still be re-personalized** (`source_document_deleted_at` set, `document_id = NULL`), whereas creating a **new** Mode B lesson from that document (`404`) and re-personalizing a lesson whose snapshot was **never prepared** (`409 SOURCE_DOCUMENT_DELETED`) must fail (see [`DATABASE_DESIGN.md`](../database/DATABASE_DESIGN.md) §6.1). **Feedback analysis (Workflow B, `feedback_graph`) is strictly independent** from content personalization (Workflow A, `personalization_graph`), with separate triggers, timeouts, and failure boundaries.

#### 2.3.2 Measurable AI Content Quality Acceptance Criteria
The following baseline thresholds apply to automated validation (`FR-GEN-04`, `FR-DOC-08`) and Phase 4/7 golden-set evaluation. Exact target thresholds should be calibrated during Phase 4 benchmarking and remain explicitly subject to the limitation that **automated validation does not guarantee factual correctness**. **Strict rule:** A `failed` validation result (any blocking `error`-severity failure) must **never** be converted automatically into `passed_with_warnings` after retries are exhausted.

| Quality Dimension | Metric / Field | Measurement Method | Pass Threshold (Draft Baseline) | Failure / Warning Handling |
| --- | --- | --- | --- | --- |
| **Output Validity** | Schema, non-empty sections, length tolerance, safety scan | Deterministic Pydantic validation, word-count check against `content_length` target (`±25%`), HTML/script/prompt-canary scan | `100%` schema-valid & safety-clean; `>= 90%` golden-set length within `±25%` of target band | Schema failure: max `1` retry, persistent → **`failed`** (no version published). Safety/canary leak → immediate **`failed`** (no retry). Length drift within safe min/max bounds → `passed_with_warnings` |
| **Learning Objectives** | `objective_coverage_score` (`0.0`–`1.0`) | Deterministic mapping check (each specified objective linked to ≥1 non-empty section) + calibrated AI rubric check | `100%` explicit objectives mapped; golden-set mean `>= 0.90` (min `>= 0.75`) | Unmapped required objective after max `1` retry → **`failed`**. Minor rubric gap with all required objectives mapped → `passed_with_warnings` |
| **Source Consistency (Mode B)** | `source_consistency_score` (`0.0`–`1.0`) & reference integrity | Deterministic check that every `source_section_indices` entry exists in owner's document + AI-assisted grounding evaluation + human spot audit | `100%` valid section indices; golden-set mean `>= 0.90` | Invalid index or score `< 0.75` after max `1` retry → **`failed`** (no auto-warning). Score `0.75–0.89` with valid indices → `passed_with_warnings` |
| **Unsupported Claims** | `unsupported_claims[]` count & flagged-claim ratio | AI-assisted claim-vs-baseline/source comparison (`section_index`, `excerpt`, `reason`, `severity`) + human spot audit | `0` high-severity unsupported factual claims; `< 5%` flagged claims across golden set | Any high-severity unsupported claim after max `1` retry → **`failed`**. Low-severity flagged claims surfaced visibly in UI with disclaimer (`passed_with_warnings`) |
| **Difficulty Alignment** | `difficulty_alignment_score` (`0.0`–`1.0`) | Optional AI rubric + deterministic heuristic checks (vocabulary/jargon delta across `beginner`/`intermediate`/`advanced`) | Golden-set mean `>= 0.80` | Score `< 0.80` triggers max `1` revision retry; persistent non-blocking mismatch records `passed_with_warnings` only if all blocking checks pass |

#### 2.3.3 Asynchronous Job Processing Requirements
Because document extraction and multi-agent personalization can exceed typical HTTP request timeouts, execution must follow durable asynchronous semantics returning the canonical `AsyncJobResponse` (`202 Accepted`; exact queue/worker technology remains pending `DEC-06`, recommended: PostgreSQL-backed durable runner):

1. **Persistence, Atomic Claiming & Idempotency Expiry:** Accepting an async request persists a durable job record (`queued`) with `Idempotency-Key` deduplication (`(owner_user_id, job_type, idempotency_key)`, 24h window via `idempotency_expires_at`). Unexpired matches return the existing job (or `422 IDEMPOTENCY_KEY_CONFLICT` on payload mismatch); expired matches are cleared atomically before inserting a new row (retrying once on concurrent `23505` race), plus a periodic cleanup job nulls expired keys. Workers claim due jobs atomically via `SELECT ... FOR UPDATE SKIP LOCKED`, immediately setting `running`, `locked_by`, unique `lease_token`, and `lease_expires_at` (`150s`). State survives process restarts.
2. **Worker Leases, Heartbeat & Recovery:** Active workers renew `lease_expires_at` every `30s` and perform compare-and-swap updates on `lease_token`. A sweeper recovers jobs whose lease expired: re-queuing as `retry_scheduled` (with backoff) if `attempt_count < max_attempts`, or marking `timed_out`/`failed` (`WORKER_LEASE_EXPIRED`). Atomic transactions and unique indexes (`(lesson_id, version_number)` and partial active-job index per `(resource_type, resource_id, job_type)`) prevent duplicate execution or partial versions.
3. **Retries:** Separate **transient infrastructure retries** (`max_attempts = 3`, i.e., `1` initial + `2` retries, exponential backoff + jitter) from **validation-triggered content revision retries** (`max 1` revision per attempt). Non-retryable errors (`VALIDATION_FAILED`, `INVALID_DOCUMENT`, `QUOTA_EXCEEDED`, `CANCELLED`) never retry. Infinite loops are prohibited.
4. **Cancellation & Failure Handling:** Owner cancellation (`POST /api/v1/jobs/{job_id}/cancel`) cancels queued jobs immediately or sets `cancel_requested_at` checked by running workers between nodes and before commit (zero partial versions). Terminal states (`completed`, `failed`, `timed_out`, `cancelled`) persist safe error codes/messages (no stack traces, prompts, or raw provider payloads) and preserve any prior valid lesson versions.

### 2.4 Document Processing (`FR-DOC`)
| ID | Requirement | Priority | Notes |
| --- | --- | --- | --- |
| `FR-DOC-01` | Provide secure authenticated multipart file upload storing binaries in private cloud object storage using server-generated safe identifiers. | Must | No binaries in PostgreSQL |
| `FR-DOC-02` | Validate file size, allowed extension, and actual file format (magic bytes / parser inspection). Reject mismatches, macros/executables, and encrypted PDFs safely. | Must | Default proposed caps: 10 MB PDF/DOCX, 2 MB TXT (`DEC-07`) |
| `FR-DOC-03` | Extract text from PDF files using PyMuPDF (`fitz`) inside an isolated subprocess with page (`50`), char (`200k`), memory, and wall-clock (`15s`) limits and no DB/LLM secrets. | Must | OCR for scanned PDFs out of scope for MVP |
| `FR-DOC-04` | Extract text from DOCX files using `python-docx` inside an isolated subprocess with zip-bomb limits (`500` entries, `25 MB` total / `10 MB` entry, `50:1` ratio), XXE disabled, and macro rejection (`.docm`/`vbaProject.bin`). | Must | Paragraphs/headings/lists |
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
| `NFR-SEC-05` | Security | Distributed/cross-worker rate limiting on auth/OTP, uploads, and AI generation endpoints (`DEC-16`). | Configurable per-route quotas; no multi-worker bypass |
| `NFR-SEC-06` | Security | Layered prompt-injection defense-in-depth (input hygiene, untrusted-data framing, zero privileged tools, strict schema/canary output enforcement, human-in-the-loop). Explicitly acknowledge no probabilistic LLM guarantees 100% immunity. | Tested with adversarial corpus; see [`AGENT_WORKFLOW.md`](../architecture/AGENT_WORKFLOW.md) |
| `NFR-SEC-07` | Security | Dependency vulnerability scanning, SAST, and lockfile enforcement in CI. | 0 unaddressed Critical CVEs in prod |
| `NFR-SEC-08` | Security | Never expose internal system prompts, API keys, stack traces, or raw provider errors to clients. | Verified in error-handling tests |
| `NFR-REL-01` | Reliability | Bounded AI workflow execution with explicit timeouts, max retry limits (max `1` validation revision, bounded transient retries), and durable terminal states. | No infinite loops; see Section 2.3.3 |
| `NFR-REL-02` | Reliability | Atomic DB transactions for state transitions (lesson/version persistence, OTP consumption, recommendation acceptance). | Verified by integration tests |
| `NFR-REL-03` | Reliability | Durable async job persistence, stale-job lease recovery, and idempotency keys preventing duplicate lesson/feedback/generation submissions. | Documented per endpoint; `DEC-06` |
| `NFR-REL-04` | Reliability | Health checks separate liveness (`/health/live`), DB readiness (`/health/ready`), and admin component health (`/admin/health`) using one canonical JSON envelope. | Returns `503` when critical dependency unavailable |
| `NFR-PERF-01` | Performance | Standard CRUD API p95 latency (excluding AI calls and large uploads). | < 300 ms (target under dev/staging baseline) |
| `NFR-PERF-02` | Performance | Frontend initial route load and accessible interactive state. | Keep bundle lean; lazy-load Diff Viewer |
| `NFR-PERF-03` | Performance | Non-blocking async job handling for AI personalization and heavy document extraction with canonical `AsyncJobResponse` status polling and cancellation. | API returns `202` + `job_id` promptly (`DEC-06`) |
| `NFR-PERF-04` | Performance | Standardized opaque cursor pagination (`?limit=1..100&cursor=...`) returning `{items, next_cursor, has_more, limit}`. | No unbounded `SELECT *` |
| `NFR-MAINT-01` | Maintainability | Modular monolith with clear layer boundaries, zero circular imports, and type checking (`mypy`/strict TS). | Enforced in CI |
| `NFR-MAINT-02` | Maintainability | Contract-first development (`contracts/openapi.yaml` and `contracts/agent-schemas/`). | Changes require approval |
| `NFR-MAINT-03` | Maintainability | Structured JSON logging with correlation/request IDs and PII/secret redaction. | Standard across backend |
| `NFR-MAINT-04` | Maintainability | Schema changes exclusively via versioned Alembic migrations with downgrade review. | Never ad-hoc prod DDL |
| `NFR-A11Y-01` | Accessibility | Frontend targets WCAG 2.1 Level AA (keyboard nav, focus management, labels, contrast, ARIA status updates). | Verified by automated + manual checks |
| `NFR-A11Y-02` | Accessibility | Diff Viewer conveys additions, removals, and modifications via text/markers as well as color. | Tested in component tests |
| `NFR-COST-01` | Cost Control | Track input tokens, output tokens, latency, model ID, and estimated cost per `agent_run`. | Stored in DB |
| `NFR-COST-02` | Cost Control | Enforce per-request token limits and per-user daily/hourly generation quotas. | Exact caps pending (`DEC-09`) |
| `NFR-COST-03` | Cost Control | Prefer deterministic checks in Validation and Delivery agents to minimize LLM invocations. | Documented in [`AGENT_WORKFLOW.md`](../architecture/AGENT_WORKFLOW.md) |
| `NFR-PRIV-01` | Privacy | Uploaded documents reside exclusively in private cloud object storage (no public ACLs, encrypted in transit and at rest) under opaque server-generated keys. | Enforced by storage adapter; verified in tests |
| `NFR-PRIV-02` | Privacy | User-initiated deletion of documents, lessons, or accounts removes active access immediately, cascades/anonymizes linked DB records, revokes sessions, and purges object storage binaries within retention SLA; backup and append-only audit exceptions must be documented. | Purge SLA pending (`DEC-10`) |
| `NFR-PRIV-03` | Privacy | External AI providers must satisfy data-privacy criteria (no model training on API payloads, contractual data-retention limits/DPA review) and receive only minimal content required for the task (strip unnecessary direct PII such as email addresses, account IDs, and filenames). | Evaluated in `DEC-02` |
| `NFR-PRIV-04` | Privacy | Application logs, telemetry, and `agent_runs` summaries must never record raw uploaded document bodies, full system/user prompts, raw OTPs, session cookies, API keys, or unredacted emails/PII; use hashed/pseudonymized identifiers where correlation is needed. | Verified via log-redaction & error-handling tests |
| `NFR-PRIV-05` | Privacy | Inform users clearly and obtain recorded consent/acknowledgment before sending topic inputs or uploaded document text to external AI providers, and before applying AI-recommended preference changes to `learner_profiles` (explicit accept/dismiss). | Versioned consent notice; no silent mutation |
| `NFR-PRIV-06` | Privacy | Uploaded documents and extracted `document_sections` remain strictly isolated per owner (`owner_user_id`), are never reused for cross-user retrieval, shared caching, or model fine-tuning, and admins have no default access to document contents. | Verified via IDOR & RBAC tests; `DEC-11` |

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
| GitHub & GitHub Actions | SCM & CI/CD | Private GitHub repo initialized (`VARDHAN2254/ai-content-personalization`); branch protection & CI workflows pending Phase 2 |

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
| `GAP-14` | Process / Infra | Private GitHub repo (`VARDHAN2254/ai-content-personalization`) is now initialized, but branch protection rules, `CODEOWNERS`, secret scanning, and Dependabot alerts remain pending. | Feature-branch PR governance is not yet enforced automatically. | Enable GitHub protection & CI checks in Phase 2 (`BACK-01`, `BACK-07`). |

---

## 8. Unresolved Decisions Requiring Human Approval

All decisions referenced above (`DEC-01` through `DEC-15`, plus `DEC-16` added for cross-worker distributed rate limiting)—including the pending authentication architecture decision (`DEC-03`, pending review of [`ARCHITECTURE.md`](../architecture/ARCHITECTURE.md)) and asynchronous job processing model (`DEC-06`)—are consolidated with recommended options, alternatives, and risks in [`DEVELOPMENT_ROADMAP.md`](./DEVELOPMENT_ROADMAP.md#3-unresolved-decisions-register-approval-required-before-relevant-phase) and remain **pending explicit human approval**.
