# Database Design Document
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.3.0-draft |
| Target DBMS | Neon PostgreSQL (PostgreSQL 16+) |
| ORM / Migrations | SQLAlchemy 2.x + Alembic |
| Status | Phase 1 Approved; `DEC-01`, `DEC-03`, `DEC-06` (Exclusive-Arc FKs), `DEC-07`, `DEC-11`, `DEC-13`, `DEC-15`, `DEC-16` (Option A) Approved |

---

## 1. Design Principles

1. **Normalized Relational Schema:** 3NF core entities with explicit foreign keys, `NOT NULL` defaults where appropriate, and `CHECK` constraints / PostgreSQL enums.
2. **UUID Primary Keys:** `UUID` (`gen_random_uuid()`) prevents sequential ID enumeration attacks (defense-in-depth alongside ownership checks).
3. **UTC Timestamps:** All timestamps use `TIMESTAMPTZ` stored in UTC (`created_at`, `updated_at` where mutable).
4. **No Binaries in Postgres:** Uploaded document files live in private cloud object storage; `documents` stores metadata and a server-generated `storage_key` only.
5. **Hashed Secrets Only:** Session tokens and OTP codes are stored strictly as cryptographic hashes (`SHA-256` for high-entropy session tokens; versioned `HMAC-SHA256` with server key-ring pepper for OTPs).
6. **Single Canonical Email Strategy:** All emails use **`VARCHAR(320)`** (no `CITEXT` extension dependency) with application-layer canonicalization (`btrim` + Unicode NFKC + lowercase) enforced by DB constraint **`CHECK (email = lower(btrim(email)))`** and **`UNIQUE (email)`**. Applied identically to `users.email`, `email_otp_challenges.email`, and `auth_accounts.provider_subject` when `provider = 'email_otp'`.
7. **Database-Enforced Ownership Consistency (PG 15+/16):** Composite unique keys and composite foreign keys (`MATCH SIMPLE`, column-list `ON DELETE SET NULL (<col>)`) enforce tenant/lesson ownership integrity directly in PostgreSQL, backing up repository-layer checks.
8. **Row-Level Acyclic FK Graph & Explicit DDL Ordering:** No direct `feedback ↔ agent_runs` cycle exists (`feedback_agent_run_id` removed). One indirect 3-table DDL cycle exists (`personalized_versions.created_by_agent_run_id → agent_runs.id`, `agent_runs.feedback_id → feedback.id`, `feedback.personalized_version_id → personalized_versions.id`), which is **acyclic at the row level** (`feedback_agent` runs never create `personalized_versions`) and handled cleanly via a deferred `ALTER TABLE` constraint in migrations (§8).
9. **Controlled Migrations:** Every schema change passes through an approved Alembic migration. Zero manual production DDL.

### 1.1 Record Mutability Classification

| Classification | Tables | Allowed DB Operations (App Role) | Notes |
| --- | --- | --- | --- |
| **Strictly Immutable (Append-Only)** | `personalized_versions`, `validation_results`, `auth_audit_logs` | `INSERT`, `SELECT` only (`DELETE` restricted to retention/deletion job role) | Never updated in place; corrections create new versions or entries |
| **Write-Once + Terminal Completion** | `agent_runs` | `INSERT` (`started`), single terminal `UPDATE` (`succeeded`/`failed`/`timed_out`/`skipped`) | Token/cost/output fields immutable after `completed_at` is set |
| **Write-Once Snapshot + Mutable Lifecycle** | `lessons`, `documents`, `document_sections`, `feedback` | Controlled updates on lifecycle columns only | `lessons.baseline_content`/`baseline_sections_json` immutable once set; `document_sections` write-once per upload; `feedback` ratings/text immutable after insert (only `recommendation_status`/`recommendation_responded_at` transition once from `pending_review`) |
| **Mutable Lifecycle Records** | `users`, `auth_accounts`, `sessions`, `learner_profiles`, `learning_progress`, `email_otp_challenges`, `workflow_jobs` | Bounded state-machine `UPDATE`s with `updated_at` / audit logging | `sessions`, `email_otp_challenges`, `workflow_jobs` enforce atomic transition predicates |

---

## 2. Entity-Relationship Diagram

> Dashed conceptual links (`email_otp_challenges` matched by normalized `email`) are intentionally **not** enforced by single-column FKs; all solid lines represent DB-enforced foreign keys (including `workflow_jobs` exclusive-arc composite ownership FKs; see §8 for DDL creation order handling the deferred `created_by_agent_run_id` FK).

```mermaid
erDiagram
    users ||--o{ auth_accounts : "has"
    users ||--o{ sessions : "owns"
    users ||--o| learner_profiles : "configures"
    users ||--o{ documents : "uploads"
    users ||--o{ lessons : "owns"
    users ||--o{ feedback : "submits (owner FK)"
    users ||--o{ learning_progress : "tracks"
    users ||--o{ workflow_jobs : "requests"
    users ||--o{ auth_audit_logs : "actor/target (SET NULL)"

    documents ||--o{ document_sections : "contains"
    documents ||--o{ lessons : "source_for (composite owner FK)"

    lessons ||--o{ personalized_versions : "versions"
    lessons ||--o{ agent_runs : "executes"
    lessons ||--o{ validation_results : "validated_by"
    lessons ||--o{ feedback : "receives (composite owner FK)"
    lessons ||--o{ learning_progress : "tracked_by (composite owner FK)"

    personalized_versions ||--o{ validation_results : "targets (composite lesson FK)"
    personalized_versions ||--o{ feedback : "rated_on (composite lesson FK)"
    personalized_versions ||--o{ learning_progress : "last_viewed (composite lesson FK)"
    personalized_versions ||--o{ workflow_jobs : "result_version (SET NULL)"

    feedback ||--o{ agent_runs : "analyzed_by (acyclic composite FK)"
    agent_runs ||--o{ personalized_versions : "created_by (SET NULL)"
    agent_runs ||--o{ validation_results : "produced_by (SET NULL)"

    email_otp_challenges {
        uuid id PK
        varchar email "normalized match"
        otp_purpose purpose
        varchar hmac_key_id
    }
```

---

## 3. Enumerated Types

| Enum Name | Allowed Values |
| --- | --- |
| `user_role` | `learner`, `admin` |
| `user_status` | `active`, `pending_verification`, `suspended`, `deleted` |
| `auth_provider` | `google_oidc`, `email_otp` |
| `otp_purpose` | `login`, `email_verification`, `account_recovery` |
| `learning_level` | `beginner`, `intermediate`, `advanced` |
| `explanation_style` | `concise`, `step_by_step`, `analogy_rich`, `socratic`, `example_driven` |
| `content_length` | `short`, `medium`, `long` |
| `lesson_source_type` | `topic`, `document` |
| `document_format` | `pdf`, `docx`, `txt` |
| `document_status` | `uploaded`, `processing`, `ready`, `failed`, `deleted` |
| `workflow_status` | `pending`, `analyzing_preferences`, `preparing_baseline`, `adapting`, `validating`, `revising`, `delivering`, `completed`, `failed`, `timed_out`, `cancelled` |
| `job_status` *(proposed, `DEC-06`)* | `queued`, `running`, `retry_scheduled`, `completed`, `failed`, `timed_out`, `cancelled` |
| `job_resource_type` *(proposed, `DEC-06`)* | `lesson`, `document`, `feedback` |
| `job_type` *(proposed, `DEC-06`)* | `topic_personalization`, `document_personalization`, `re_personalization`, `document_extraction`, `feedback_analysis` |
| `agent_name` | `preference_agent`, `adaptation_agent`, `validation_agent`, `delivery_agent`, `feedback_agent` |
| `agent_run_status` | `started`, `succeeded`, `failed`, `timed_out`, `skipped` |
| `validation_overall_status` | `passed`, `passed_with_warnings`, `failed` |
| `recommendation_status` | `none`, `pending_review`, `accepted`, `dismissed` |
| `progress_status` | `not_started`, `in_progress`, `completed` |

---

## 4. Core Tables (12 Required Entities)

### 4.1 `users`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `email` | `VARCHAR(320)` | `NOT NULL UNIQUE CHECK (email = lower(btrim(email)))` (canonical strategy; no `CITEXT`) |
| `email_verified_at` | `TIMESTAMPTZ` | Nullable |
| `display_name` | `VARCHAR(120)` | `NOT NULL` |
| `role` | `user_role` | `NOT NULL DEFAULT 'learner'` |
| `status` | `user_status` | `NOT NULL DEFAULT 'pending_verification'` |
| `status_reason` | `VARCHAR(500)` | Nullable (set on admin suspension) |
| `deleted_at` | `TIMESTAMPTZ` | Nullable (soft-delete timestamp) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Indexes & Constraints:** `UNIQUE (email)` with `CHECK (email = lower(btrim(email)))`; index on `(role, status)`.

### 4.2 `auth_accounts`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `provider` | `auth_provider` | `NOT NULL` |
| `provider_subject` | `VARCHAR(255)` | `NOT NULL` (OIDC `sub` claim or normalized email for `email_otp`) |
| `linked_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `last_used_at` | `TIMESTAMPTZ` | Nullable |

**Constraints:** `UNIQUE (provider, provider_subject)`; `UNIQUE (user_id, provider)`; `CHECK (provider <> 'email_otp' OR provider_subject = lower(btrim(provider_subject)))`.
**Security Note:** Never auto-link a new `provider_subject` solely because an email string matches; explicit authenticated linking or verified ownership proof is required.

### 4.3 `sessions`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK (**non-secret public metadata handle**, exposed as `session_handle_id` for listing/revocation; **never** authenticates requests) |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `token_hash` | `CHAR(64)` | `NOT NULL UNIQUE` (SHA-256 hex digest of secret cookie token; raw token never stored or returned in JSON) |
| `csrf_token_hash` | `CHAR(64)` | `NOT NULL` (SHA-256 hex digest of session-bound CSRF token; rotated on login/privilege change) |
| `user_agent` | `VARCHAR(512)` | Nullable (truncated) |
| `ip_hash` | `CHAR(64)` | Nullable (salted hash to minimize PII) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `last_seen_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `idle_expires_at` | `TIMESTAMPTZ` | `NOT NULL` |
| `absolute_expires_at` | `TIMESTAMPTZ` | `NOT NULL` |
| `revoked_at` | `TIMESTAMPTZ` | Nullable |

**Indexes:** `UNIQUE (token_hash)`; index on `(user_id, revoked_at, absolute_expires_at)`.

### 4.4 `learner_profiles`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL UNIQUE` |
| `learning_level` | `learning_level` | `NOT NULL DEFAULT 'beginner'` |
| `explanation_style` | `explanation_style` | `NOT NULL DEFAULT 'step_by_step'` |
| `preferred_language` | `VARCHAR(16)` | `NOT NULL DEFAULT 'en'` (validated allowlist) |
| `content_length` | `content_length` | `NOT NULL DEFAULT 'medium'` |
| `learning_objectives` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` (validated string array, max 10 items, 200 chars each) |
| `onboarding_completed` | `BOOLEAN` | `NOT NULL DEFAULT false` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

### 4.5 `documents`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `owner_user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `original_filename` | `VARCHAR(255)` | `NOT NULL` (sanitized display name only; never used in storage path) |
| `storage_key` | `VARCHAR(512)` | `NOT NULL UNIQUE` (server-generated opaque key: `docs/<user_uuid>/<doc_uuid>.<ext>`) |
| `file_format` | `document_format` | `NOT NULL` |
| `mime_type` | `VARCHAR(120)` | `NOT NULL` |
| `file_size_bytes` | `BIGINT` | `NOT NULL CHECK (file_size_bytes > 0)` |
| `sha256_checksum` | `CHAR(64)` | `NOT NULL` |
| `page_count` | `INTEGER` | Nullable (`CHECK (page_count >= 0)`) |
| `section_count` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `char_count` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `status` | `document_status` | `NOT NULL DEFAULT 'uploaded'` |
| `error_code` | `VARCHAR(64)` | Nullable (safe error enum, never stack trace) |
| `deleted_at` | `TIMESTAMPTZ` | Nullable |
| `storage_purged_at` | `TIMESTAMPTZ` | Nullable (tracks physical deletion completion) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints & Indexes:** `UNIQUE (id, owner_user_id)` (supports composite ownership FK from `lessons`); `(owner_user_id, status, created_at DESC, id DESC)`; partial index on `(deleted_at) WHERE storage_purged_at IS NULL`.

### 4.6 `document_sections`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `document_id` | `UUID` | FK → `documents.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `section_index` | `INTEGER` | `NOT NULL CHECK (section_index >= 0)` |
| `heading` | `VARCHAR(500)` | Nullable |
| `heading_level` | `SMALLINT` | Nullable (`CHECK (heading_level BETWEEN 1 AND 6)`) |
| `source_page_start` | `INTEGER` | Nullable |
| `source_page_end` | `INTEGER` | Nullable |
| `raw_text` | `TEXT` | `NOT NULL` (extracted normalized baseline text, untrusted data) |
| `char_count` | `INTEGER` | `NOT NULL CHECK (char_count >= 0)` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints:** `UNIQUE (document_id, section_index)`.

### 4.7 `lessons`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `owner_user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `source_type` | `lesson_source_type` | `NOT NULL` |
| `document_id` | `UUID` | Nullable; composite FK `(document_id, owner_user_id) REFERENCES documents(id, owner_user_id) ON DELETE SET NULL (document_id)` (PG 15+/16 column-list set-null preserves `NOT NULL owner_user_id`) |
| `title` | `VARCHAR(300)` | `NOT NULL` |
| `topic_input` | `TEXT` | Nullable (Mode A user prompt, length-bounded) |
| `baseline_content` | `TEXT` | Nullable until prepared; **write-once immutable** once populated (Mode A generated baseline or Mode B copied normalized snapshot) |
| `baseline_sections_json` | `JSONB` | Nullable; **write-once immutable** once populated (retains Diff Viewer comparison baseline even if source document is later deleted) |
| `source_document_deleted_at` | `TIMESTAMPTZ` | Nullable (set when Mode B source document is deleted while lesson snapshot is kept) |
| `workflow_status` | `workflow_status` | `NOT NULL DEFAULT 'pending'` |
| `workflow_error_code` | `VARCHAR(64)` | Nullable (safe error code) |
| `workflow_error_message` | `VARCHAR(300)` | Nullable (sanitized user-safe message) |
| `current_version_number` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (current_version_number >= 0)` |
| `deleted_at` | `TIMESTAMPTZ` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints & Indexes:**
- `UNIQUE (id, owner_user_id)` (supports composite ownership FKs from `feedback` and `learning_progress`).
- `CHECK (source_type <> 'topic' OR topic_input IS NOT NULL)`.
- Mode B invariant: `document_id IS NOT NULL` at creation time (later `NULL` only after source document deletion while `baseline_content IS NOT NULL` and `source_document_deleted_at IS NOT NULL`).
- Indexes: `(owner_user_id, created_at DESC, id DESC)`; `(workflow_status, updated_at)`.

### 4.8 `personalized_versions`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `version_number` | `INTEGER` | `NOT NULL CHECK (version_number >= 1)` |
| `preference_snapshot` | `JSONB` | `NOT NULL` (exact preferences used to produce this version) |
| `content_markdown` | `TEXT` | `NOT NULL` (validated, delivery-ready content) |
| `structured_sections` | `JSONB` | `NOT NULL` (ordered sections with headings, source refs, takeaways) |
| `revision_count` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (revision_count BETWEEN 0 AND 1)` (`0` = passed initial draft; `1` = revised once after retryable validation failure — matches max `1` revision cap in `AGENT_WORKFLOW.md`) |
| `created_by_agent_run_id` | `UUID` | FK → `agent_runs.id` (`ON DELETE SET NULL`), nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints:** `UNIQUE (lesson_id, version_number)`; `UNIQUE (id, lesson_id)` (supports composite lesson FKs from `validation_results`, `feedback`, and `learning_progress`). **Strictly immutable / append-only.**

### 4.9 `agent_runs`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `feedback_id` | `UUID` | Nullable; composite FK `(feedback_id, lesson_id) REFERENCES feedback(id, lesson_id) ON DELETE CASCADE` (**acyclic** — no reverse FK on `feedback`!) |
| `workflow_run_id` | `UUID` | `NOT NULL` (groups all agent calls in one execution run; matches `workflow_jobs.workflow_run_id` & `validation_results.workflow_run_id`) |
| `agent_name` | `agent_name` | `NOT NULL` |
| `status` | `agent_run_status` | `NOT NULL` |
| `attempt_number` | `SMALLINT` | `NOT NULL DEFAULT 1 CHECK (attempt_number BETWEEN 1 AND 5)` |
| `model_provider` | `VARCHAR(64)` | Nullable (`deterministic` / `mock` / vendor) |
| `model_id` | `VARCHAR(128)` | Nullable |
| `input_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (input_tokens >= 0)` |
| `output_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (output_tokens >= 0)` |
| `estimated_cost_usd` | `NUMERIC(12,6)` | `NOT NULL DEFAULT 0 CHECK (estimated_cost_usd >= 0)` |
| `latency_ms` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (latency_ms >= 0)` |
| `output_summary` | `JSONB` | Nullable (validated non-secret structured summary; **never stores system prompts, raw document bodies, or API keys**) |
| `error_code` | `VARCHAR(64)` | Nullable |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `completed_at` | `TIMESTAMPTZ` | Nullable (write-once upon terminal transition) |

**Constraints & Indexes:**
- `CHECK ((agent_name = 'feedback_agent') = (feedback_id IS NOT NULL))` — guarantees every Feedback Agent run traces to exactly one feedback submission and non-feedback agents never attach to feedback rows.
- Indexes: `(lesson_id, workflow_run_id, started_at)`; `(feedback_id, started_at) WHERE feedback_id IS NOT NULL`; `(agent_name, started_at)` for admin telemetry.

### 4.10 `validation_results`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `workflow_run_id` | `UUID` | `NOT NULL` (links directly to `agent_runs.workflow_run_id` and `workflow_jobs.workflow_run_id`, including failed runs with no published version) |
| `attempt_number` | `SMALLINT` | `NOT NULL DEFAULT 1 CHECK (attempt_number BETWEEN 1 AND 2)` (tracks initial draft vs. single revision retry) |
| `personalized_version_id` | `UUID` | Nullable; composite FK `(personalized_version_id, lesson_id) REFERENCES personalized_versions(id, lesson_id) ON DELETE SET NULL (personalized_version_id)` (remains `NULL` when `overall_status = 'failed'`; **never** auto-converted to `passed_with_warnings`) |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `agent_run_id` | `UUID` | FK → `agent_runs.id` (`ON DELETE SET NULL`), nullable |
| `overall_status` | `validation_overall_status` | `NOT NULL` |
| `objective_coverage_score` | `NUMERIC(4,3)` | Nullable (`CHECK (objective_coverage_score BETWEEN 0 AND 1)`) |
| `source_consistency_score` | `NUMERIC(4,3)` | Nullable (`CHECK (source_consistency_score BETWEEN 0 AND 1)`) |
| `difficulty_alignment_score` | `NUMERIC(4,3)` | Nullable (`CHECK (difficulty_alignment_score BETWEEN 0 AND 1)`) |
| `checks` | `JSONB` | `NOT NULL` (sanitized array of deterministic & AI-assisted check outcomes; **never stores raw rejected draft bodies, executable HTML/scripts, or prompt-canary text**) |
| `unsupported_claims` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` (sanitized short excerpts/reasons only; zero unsafe HTML or secrets) |
| `disclaimer` | `VARCHAR(300)` | `NOT NULL` (explicit note that validation does not guarantee factual correctness) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints & Indexes:** `UNIQUE (workflow_run_id, attempt_number)`; `CHECK (overall_status <> 'failed' OR personalized_version_id IS NULL)`; indexes on `(lesson_id, created_at DESC)`, `(workflow_run_id, attempt_number)`, `(personalized_version_id) WHERE personalized_version_id IS NOT NULL`. **Strictly immutable / append-only.**

### 4.11 `feedback`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL` (enforced equal to lesson owner via composite FK below) |
| `lesson_id` | `UUID` | `NOT NULL` |
| `personalized_version_id` | `UUID` | `NOT NULL` |
| `difficulty_rating` | `SMALLINT` | `NOT NULL CHECK (difficulty_rating BETWEEN 1 AND 5)` |
| `clarity_rating` | `SMALLINT` | `NOT NULL CHECK (clarity_rating BETWEEN 1 AND 5)` |
| `usefulness_rating` | `SMALLINT` | `NOT NULL CHECK (usefulness_rating BETWEEN 1 AND 5)` |
| `written_feedback` | `TEXT` | Nullable (bounded max 2000 chars) |
| `recommended_changes` | `JSONB` | Nullable (structured preference recommendation payload from Feedback Agent) |
| `recommendation_status` | `recommendation_status` | `NOT NULL DEFAULT 'none'` |
| `recommendation_responded_at` | `TIMESTAMPTZ` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints & Indexes (No Circular FK to `agent_runs`!):**
- `UNIQUE (id, lesson_id)` (referenced by `agent_runs(feedback_id, lesson_id)` — no direct reverse FK on `feedback`).
- `UNIQUE (id, user_id)` (referenced by `workflow_jobs(feedback_id, owner_user_id)` exclusive-arc composite ownership FK).
- Ownership composite FK: `FOREIGN KEY (lesson_id, user_id) REFERENCES lessons(id, owner_user_id) ON DELETE CASCADE` (guarantees user can only submit feedback on their own lesson).
- Version consistency composite FK: `FOREIGN KEY (personalized_version_id, lesson_id) REFERENCES personalized_versions(id, lesson_id) ON DELETE CASCADE` (guarantees version belongs to that exact lesson).
- `CHECK ((recommendation_status IN ('accepted', 'dismissed')) = (recommendation_responded_at IS NOT NULL))`.
- Indexes: `(user_id, created_at DESC, id DESC)`; `(lesson_id, personalized_version_id)`; partial index `(user_id) WHERE recommendation_status = 'pending_review'`.
- **Traceability Note:** To find the Feedback Agent execution(s) for a feedback row, query `SELECT * FROM agent_runs WHERE feedback_id = :id ORDER BY started_at` — zero circular FK required.
- **Alternative Noted:** Splitting recommendations into a dedicated `preference_recommendations` table is possible if multi-item partial acceptance is later requested.

### 4.12 `learning_progress`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL` (enforced equal to lesson owner via composite FK below) |
| `lesson_id` | `UUID` | `NOT NULL` |
| `status` | `progress_status` | `NOT NULL DEFAULT 'not_started'` |
| `progress_percent` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (progress_percent BETWEEN 0 AND 100)` |
| `last_viewed_version_id` | `UUID` | Nullable; composite FK `(last_viewed_version_id, lesson_id) REFERENCES personalized_versions(id, lesson_id) ON DELETE SET NULL (last_viewed_version_id)` |
| `started_at` | `TIMESTAMPTZ` | Nullable |
| `completed_at` | `TIMESTAMPTZ` | Nullable |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints:** `UNIQUE (user_id, lesson_id)`; ownership composite FK `FOREIGN KEY (lesson_id, user_id) REFERENCES lessons(id, owner_user_id) ON DELETE CASCADE`; `CHECK (status <> 'completed' OR (completed_at IS NOT NULL AND progress_percent = 100))`.

---

## 5. Proposed Additional Security & Durable Job Tables (Requires Approval — `DEC-01`, `DEC-06`)

> These 3 tables are **not** in Section 10's initial 12-table list, but are required to implement mandatory Email OTP/verification/recovery, authentication audit logging (`DEC-01`), and durable PostgreSQL-backed async workflow execution (`DEC-06` Option B).

### 5.1 `email_otp_challenges` *(Proposed — `DEC-01`)*
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `email` | `VARCHAR(320)` | `NOT NULL CHECK (email = lower(btrim(email)))` (matches canonical email strategy) |
| `purpose` | `otp_purpose` | `NOT NULL` |
| `hmac_key_id` | `VARCHAR(32)` | `NOT NULL` (identifies active/retiring server pepper key in secret manager key-ring for rotation) |
| `hmac_algorithm` | `VARCHAR(32)` | `NOT NULL DEFAULT 'hmac-sha256'` |
| `code_hmac` | `CHAR(64)` | `NOT NULL` (`HMAC-SHA256(pepper[hmac_key_id], email || ':' || purpose || ':' || code)`; never raw OTP) |
| `attempts` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (attempts >= 0)` |
| `max_attempts` | `SMALLINT` | `NOT NULL DEFAULT 5 CHECK (max_attempts BETWEEN 1 AND 10)` |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` (default `+10 min`) |
| `last_attempt_at` | `TIMESTAMPTZ` | Nullable |
| `consumed_at` | `TIMESTAMPTZ` | Nullable |
| `invalidated_at` | `TIMESTAMPTZ` | Nullable |
| `invalidation_reason` | `VARCHAR(32)` | Nullable (`superseded`, `max_attempts`, `expired`, `manual`) |
| `request_ip_hash` | `CHAR(64)` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints, Lifecycle & Rotation Rules:**
- `CHECK (attempts <= max_attempts)`, `CHECK (expires_at > created_at)`, `CHECK (NOT (consumed_at IS NOT NULL AND invalidated_at IS NOT NULL))`.
- **Atomic consumption:** Single transactional update (`UPDATE ... SET consumed_at = now() WHERE id = :id AND consumed_at IS NULL AND invalidated_at IS NULL AND expires_at > now() AND attempts < max_attempts RETURNING id`) paired with constant-time `hmac.compare_digest`. Wrong guesses atomically increment `attempts` and set `invalidated_at = now(), invalidation_reason = 'max_attempts'` upon reaching `max_attempts`.
- **Resend behavior:** Enforce `60s` cooldown and rolling cap (e.g., `5/hour/email/purpose`). Issuing a new OTP **atomically invalidates** all prior active challenges for the same `(email, purpose)` (`invalidated_at = now(), invalidation_reason = 'superseded'`). API always returns generic `202` (no enumeration).
- **HMAC key rotation:** New OTPs sign with the active `hmac_key_id`. Verification resolves the key by `hmac_key_id` from a key-ring keeping retiring verify-only keys active for at least `24h` (`>> 10 min` TTL) before removal.
- **Indexes:** Partial active index `UNIQUE (email, purpose) WHERE consumed_at IS NULL AND invalidated_at IS NULL` (at most one active challenge per email+purpose!); `(email, purpose, created_at DESC)`; `(expires_at)` for retention cleanup.

### 5.2 `auth_audit_logs` *(Proposed — `DEC-01`)*
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `occurred_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `actor_user_id` | `UUID` | FK → `users.id` (`ON DELETE SET NULL`), nullable |
| `target_user_id` | `UUID` | FK → `users.id` (`ON DELETE SET NULL`), nullable |
| `event_type` | `VARCHAR(80)` | `NOT NULL` (e.g., `auth.oidc.login_success`, `auth.otp.verify_failed`, `authz.denied`, `admin.user_suspended`) |
| `outcome` | `VARCHAR(20)` | `NOT NULL CHECK (outcome IN ('success', 'failure', 'denied'))` |
| `request_id` | `VARCHAR(64)` | Nullable |
| `ip_hash` | `CHAR(64)` | Nullable |
| `user_agent` | `VARCHAR(256)` | Nullable |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` (strictly allowlisted non-secret, non-PII fields) |

**Indexes:** `(occurred_at DESC)`; `(event_type, occurred_at DESC)`; `(actor_user_id, occurred_at DESC)`; `(target_user_id, occurred_at DESC)`.
**Append-only policy:** Application role has `INSERT`/`SELECT` only on `auth_audit_logs` (no `UPDATE`/`DELETE` outside retention job).

### 5.3 `workflow_jobs` *(Approved — `DEC-06` Option B, Exclusive-Arc Nullable FKs)*
> PostgreSQL-backed durable job runner approved under `DEC-06`. Supports atomic claiming, worker leases, retries, crash recovery, cancellation, idempotency, DB-enforced composite ownership FKs, and duplicate prevention without adding Redis.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK (`job_id` in `AsyncJobResponse`) |
| `workflow_run_id` | `UUID` | `NOT NULL UNIQUE` (links directly to `agent_runs.workflow_run_id` & `validation_results.workflow_run_id`) |
| `owner_user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `lesson_id` | `UUID` | Nullable; composite FK `(lesson_id, owner_user_id) REFERENCES lessons(id, owner_user_id) ON DELETE CASCADE` |
| `document_id` | `UUID` | Nullable; composite FK `(document_id, owner_user_id) REFERENCES documents(id, owner_user_id) ON DELETE CASCADE` |
| `feedback_id` | `UUID` | Nullable; composite FK `(feedback_id, owner_user_id) REFERENCES feedback(id, user_id) ON DELETE CASCADE` |
| `job_type` | `job_type` | `NOT NULL` |
| `status` | `job_status` | `NOT NULL DEFAULT 'queued'` |
| `workflow_step` | `VARCHAR(48)` | `NOT NULL DEFAULT 'pending'` |
| `idempotency_key` | `VARCHAR(128)` | Nullable (client-supplied key; 24h dedup window) |
| `request_payload_hash` | `CHAR(64)` | Nullable (SHA-256 of canonical request params; detects reusing same `Idempotency-Key` with different payload → `422 IDEMPOTENCY_KEY_CONFLICT`) |
| `idempotency_expires_at` | `TIMESTAMPTZ` | Nullable (`created_at + 24h`) |
| `attempt_count` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (attempt_count >= 0)` |
| `max_attempts` | `SMALLINT` | `NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 5)` |
| `recovered_count` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (recovered_count >= 0)` (tracks stale-lease crash recoveries) |
| `run_after` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `locked_by` | `VARCHAR(128)` | Nullable (worker instance ID) |
| `lease_token` | `UUID` | Nullable (CAS token preventing stale zombie worker writes) |
| `lease_expires_at` | `TIMESTAMPTZ` | Nullable (`+150s`, renewed every `30s`) |
| `heartbeat_at` | `TIMESTAMPTZ` | Nullable |
| `cancel_requested_at` | `TIMESTAMPTZ` | Nullable |
| `cancelled_at` | `TIMESTAMPTZ` | Nullable |
| `result_version_id` | `UUID` | FK → `personalized_versions.id` (`ON DELETE SET NULL`), nullable |
| `error_code` | `VARCHAR(64)` | Nullable (safe code only) |
| `error_message` | `VARCHAR(300)` | Nullable (sanitized user-safe message) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `completed_at` | `TIMESTAMPTZ` | Nullable |

**Constraints, Indexes & Atomic Protocol:**
- **Exclusive-arc target constraint:** `CHECK (num_nonnulls(lesson_id, document_id, feedback_id) = 1)`.
- **`job_type` consistency constraint:**
  ```sql
  CHECK (
    (job_type IN ('topic_personalization', 'document_personalization', 're_personalization') AND lesson_id IS NOT NULL)
    OR (job_type = 'document_extraction' AND document_id IS NOT NULL)
    OR (job_type = 'feedback_analysis' AND feedback_id IS NOT NULL)
  )
  ```
- `CHECK (attempt_count <= max_attempts)`.
- `CHECK (status <> 'running' OR (locked_by IS NOT NULL AND lease_token IS NOT NULL AND lease_expires_at IS NOT NULL))`.
- `CHECK (status <> 'cancelled' OR cancelled_at IS NOT NULL)`.
- Atomic claim index: `(status, run_after)` `WHERE status IN ('queued', 'retry_scheduled')` (queried with `SELECT ... FOR UPDATE SKIP LOCKED`).
- Crash-recovery sweeper index: `(lease_expires_at)` `WHERE status = 'running'`.
- **Three per-target active-job partial unique indexes (duplicate prevention):**
  - `UNIQUE (lesson_id, job_type) WHERE lesson_id IS NOT NULL AND status IN ('queued', 'running', 'retry_scheduled')`
  - `UNIQUE (document_id, job_type) WHERE document_id IS NOT NULL AND status IN ('queued', 'running', 'retry_scheduled')`
  - `UNIQUE (feedback_id, job_type) WHERE feedback_id IS NOT NULL AND status IN ('queued', 'running', 'retry_scheduled')`
- Idempotency uniqueness: `UNIQUE (owner_user_id, job_type, idempotency_key) WHERE idempotency_key IS NOT NULL`.
- **API Mapping Note:** API `AsyncJobResponse` continues to expose `resource_type` (`lesson|document|feedback`) and `resource_id` derived directly from whichever exclusive-arc FK column is non-null.
- **Idempotency Expiration, Cleanup & Concurrent Reuse Protocol:**
  1. A partial unique index cannot reference `now()` directly; therefore, **24-hour expiration is enforced cooperatively** by the enqueue transaction and a periodic cleanup job.
  2. **On submit with `Idempotency-Key`:** Look up `(owner_user_id, job_type, idempotency_key)` inside a transaction:
     - If found and `idempotency_expires_at > now()`: matching `request_payload_hash` returns the existing `AsyncJobResponse`; mismatched hash returns `422 IDEMPOTENCY_KEY_CONFLICT`.
     - If found and `idempotency_expires_at <= now()`: atomically clear expired key (`UPDATE workflow_jobs SET idempotency_key = NULL, request_payload_hash = NULL WHERE id = :old_id AND idempotency_expires_at <= now()`), then insert the new job row.
  3. **Concurrent reuse race:** If two requests simultaneously pass expiry or race on insert and hit PostgreSQL `23505` (unique violation), retry step 2 once (max `1` retry) so the second caller either observes the newly inserted unexpired row or resolves the conflict cleanly.
  4. **Periodic cleanup:** A scheduled maintenance job nulls `idempotency_key` and `request_payload_hash` on all rows where `idempotency_expires_at <= now()` (decoupled from terminal job row deletion at `30d`/`90d`), keeping the partial index compact.
- **Transactional Persistence & Partial-Failure Recovery:** Final completion runs in **one atomic DB transaction** guarded by `WHERE id = :job_id AND lease_token = :tok AND cancel_requested_at IS NULL`: insert `personalized_versions`, insert `validation_results`, bump `lessons.current_version_number`/`workflow_status = 'completed'`, and set `workflow_jobs.status = 'completed'`, `result_version_id`, `completed_at`. If any earlier node crashes before commit, transaction rollback leaves `lessons.current_version_number` unchanged, prior versions intact, and earlier `agent_runs` traceable via `workflow_run_id`.
- *(Note on `NFR-PRIV-05`: Consent notice version & acceptance timestamp storage—either columns on `users` or a dedicated consent table—requires separate human approval prior to Phase 3/4.)*

---

## 6. Document Deletion, Source Snapshots, Retention & Backup Policy (`DEC-10` Defaults Proposed)

### 6.1 Document Deletion & Source Snapshot Retention Policy
- **Mode B Snapshot Copy:** When a Mode B lesson is created, normalized source text is copied into `lessons.baseline_content` and `lessons.baseline_sections_json` (write-once immutable).
- **Delete Document Only (`DELETE /api/v1/documents/{id}`):**
  1. Immediately marks `documents.status = 'deleted'`, `deleted_at = now()` (blocks all API reads and new Mode B lessons).
  2. Cancels any queued/running `document_extraction` job for that document.
  3. Purges the binary from private object storage within `24h` and records `storage_purged_at`.
  4. Hard-deletes `document_sections` once active in-flight Mode B personalization jobs stop (`<= 24h`).
  5. **Existing derived lessons & re-personalization rules:**
     - **Can re-personalize:** Any existing Mode B lesson whose immutable snapshot (`baseline_content` and `baseline_sections_json`) was **already populated before deletion** remains readable and **can be re-personalized** (`source_document_deleted_at` set, `document_id = NULL`, UI displays *"Source document deleted"* badge).
     - **Must fail:** Creating a **new** Mode B lesson from a deleted document (`POST /api/v1/lessons/from-document` → `404 NOT_FOUND`); re-personalizing a Mode B lesson whose snapshot was **never populated** before source deletion (`409 CONFLICT` / `SOURCE_DOCUMENT_DELETED`); re-personalizing a deleted lesson (`lessons.deleted_at IS NOT NULL` → `404 NOT_FOUND`); or re-personalizing while another active job exists for that lesson (`409 CONFLICT`).
- **Delete Lesson (`DELETE /api/v1/lessons/{id}`):** Immediately removes user access and cascades deletion of **all derived data** for that lesson (`personalized_versions`, `validation_results`, `feedback`, `learning_progress`, `agent_runs`, and related `workflow_jobs`).
- **Delete Account:** Immediately revokes all sessions, cancels active jobs, blocks login, and after optional recovery window (default `30d`, or immediate upon explicit request per final legal policy) hard-deletes/purges **all** user data: `documents` + object binaries, `document_sections`, **and all derived content** (`lessons`, snapshots, versions, validation results, feedback, progress, agent runs, workflow jobs).

### 6.2 Complete Retention & Purge Matrix

| Data Store / Table | Default Proposed Retention | Deletion / Purge Mechanism |
| --- | --- | --- |
| `email_otp_challenges` | `24h` after expiry, consumption, or invalidation | Scheduled cleanup job hard-deletes expired rows |
| `sessions` (expired/revoked) | `30d` | Scheduled cleanup job hard-deletes old rows |
| `workflow_jobs` | `30d` (terminal `completed`/`cancelled`); `90d` (`failed`/`timed_out` for ops) | Hard-delete past window; null `idempotency_key` after `24h` expiry |
| `documents` (binary) & `document_sections` | Active until user deletes; purged within `24h` after deletion | Storage adapter deletes `storage_key`, sets `storage_purged_at`; hard-deletes `document_sections` |
| Derived content (`lessons` snapshots, `personalized_versions`, `validation_results`, `feedback`, `learning_progress`, `agent_runs`) | Retained while lesson/account active; cascaded immediately on lesson deletion; purged with account deletion | Cascade delete removes active rows; active-mode snapshots persist if only source doc is deleted (§6.1) |
| `auth_audit_logs` | `365d` (append-only) | On account deletion, FKs `ON DELETE SET NULL` anonymize links; no raw email/PII stored in `metadata` |
| **Database Backups & WAL/PITR (Neon)** | `7–30d` (per Neon plan/tier, encrypted at rest) | Deleted/expired records may persist in encrypted backups until retention expires; backups are inaccessible to app users and never queried operationally. **Any full DB restore requires re-running a deletion-tombstone purge checklist before reopening traffic.** |
| **External AI Provider Payloads** | Minimal / zero-training API policy (`DEC-02`) | Direct PII stripped prior to send; vendor-side retention bounded by selected DPA |

---

## 7. Decisions Requiring Human Approval
- **`DEC-01`:** Approve `email_otp_challenges` (with `hmac_key_id` rotation) and `auth_audit_logs` (append-only).
- **`DEC-06`:** Approve `workflow_jobs` table (and confirm polymorphic `resource_id` vs. exclusive-arc nullable FK columns).
- **`DEC-10`:** Approve exact retention/purge windows, account deletion grace period (`0d` immediate vs `30d` recovery), Neon backup/PITR retention window, and `source_document_deleted_at` snapshot-preservation behavior.
- **Consent Tracking (`NFR-PRIV-05`):** Approve storage design for versioned AI-processing consent timestamps prior to Phase 3/4.

---

## 8. Foreign-Key Dependency Ordering in Database Migrations

Alembic migrations **must** create tables and deferred constraints in topological dependency order (and drop in **exact reverse order** on `downgrade()`):

| Tier | Tables / Constraints (`upgrade()` Order) | Dependencies Satisfied |
| --- | --- | --- |
| **0. Enums** | All PostgreSQL enum types (`user_role`, `user_status`, ..., `job_type`) | Independent |
| **1. Root** | `users`, `email_otp_challenges` *(if `DEC-01` approved)* | None (`email_otp_challenges` matches by normalized `email`, no FK) |
| **2. User-Scoped** | `auth_accounts`, `sessions`, `auth_audit_logs` *(if `DEC-01`)*, `learner_profiles`, `documents` | Reference `users` only *(note: auth tables in `BACK-04B` gated on `DEC-03`)* |
| **3. Source & Lesson** | `document_sections`, `lessons` | Reference `documents` / `users` (composite FK `(document_id, owner_user_id)`) |
| **4. Versions & Feedback** | `personalized_versions` (**without** `created_by_agent_run_id` FK initially), `feedback`, `learning_progress` | Reference `lessons` / `personalized_versions` |
| **5. Telemetry, Validation & Jobs** | `agent_runs`, `validation_results`, `workflow_jobs` *(if `DEC-06` approved)* | Reference `lessons`, `feedback`, `personalized_versions`, `agent_runs`, `users` |
| **6. Deferred FK (`ALTER TABLE`)** | `ALTER TABLE personalized_versions ADD CONSTRAINT fk_pv_created_by_agent_run FOREIGN KEY (created_by_agent_run_id) REFERENCES agent_runs(id) ON DELETE SET NULL` | Resolves the 3-table DDL cycle (`personalized_versions → agent_runs → feedback → personalized_versions`) cleanly |

- **`downgrade()` Order:** Drop `fk_pv_created_by_agent_run` first → Tier 5 → Tier 4 → Tier 3 → Tier 2 → Tier 1 → Tier 0 enums.
- **Note:** `DEC-03` gates finalizing auth-table migrations (`BACK-04B`); `DEC-06` gates `workflow_jobs` (`BACK-04A`). Row-level cycle safety holds because `feedback_agent` rows (`feedback_id IS NOT NULL`) never create `personalized_versions`.
