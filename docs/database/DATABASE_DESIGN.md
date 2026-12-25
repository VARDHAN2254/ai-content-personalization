# Database Design Document
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Target DBMS | Neon PostgreSQL (PostgreSQL 16+) |
| ORM / Migrations | SQLAlchemy 2.x + Alembic |
| Status | Awaiting Human Approval (`DEC-01` for 2 proposed tables) |

---

## 1. Design Principles

1. **Normalized Relational Schema:** 3NF core entities with explicit foreign keys, `NOT NULL` defaults where appropriate, and `CHECK` constraints / PostgreSQL enums.
2. **UUID Primary Keys:** `UUID` (`gen_random_uuid()`) prevents sequential ID enumeration attacks (defense-in-depth alongside ownership checks).
3. **UTC Timestamps:** All timestamps use `TIMESTAMPTZ` stored in UTC (`created_at`, `updated_at` where mutable).
4. **No Binaries in Postgres:** Uploaded document files live in private cloud object storage; `documents` stores metadata and a server-generated `storage_key` only.
5. **Hashed Secrets Only:** Session tokens and OTP codes are stored strictly as cryptographic hashes (`SHA-256` with server pepper/HMAC for OTPs).
6. **Immutability for Audit & History:** `personalized_versions`, `agent_runs`, `validation_results`, and `auth_audit_logs` are append-only historical records.
7. **Controlled Migrations:** Every schema change passes through an approved Alembic migration. Zero manual production DDL.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ auth_accounts : "has"
    users ||--o{ sessions : "owns"
    users ||--o| learner_profiles : "configures"
    users ||--o{ documents : "uploads"
    users ||--o{ lessons : "owns"
    users ||--o{ feedback : "submits"
    users ||--o{ learning_progress : "tracks"
    users ||--o{ auth_audit_logs : "actor/target"

    documents ||--o{ document_sections : "contains"
    documents ||--o{ lessons : "source_for"

    lessons ||--o{ personalized_versions : "versions"
    lessons ||--o{ agent_runs : "executes"
    lessons ||--o{ learning_progress : "tracked_by"

    personalized_versions ||--o{ validation_results : "validated_by"
    personalized_versions ||--o{ feedback : "receives"
    agent_runs ||--o{ validation_results : "produces"
    agent_runs ||--o{ feedback : "analyzed_by"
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
| `email` | `CITEXT` or lowercased `VARCHAR(320)` | `NOT NULL UNIQUE` (normalized lowercase) |
| `email_verified_at` | `TIMESTAMPTZ` | Nullable |
| `display_name` | `VARCHAR(120)` | `NOT NULL` |
| `role` | `user_role` | `NOT NULL DEFAULT 'learner'` |
| `status` | `user_status` | `NOT NULL DEFAULT 'pending_verification'` |
| `status_reason` | `VARCHAR(500)` | Nullable (set on admin suspension) |
| `deleted_at` | `TIMESTAMPTZ` | Nullable (soft-delete timestamp) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Indexes:** Unique index on `lower(email)`; index on `(role, status)`.

### 4.2 `auth_accounts`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `provider` | `auth_provider` | `NOT NULL` |
| `provider_subject` | `VARCHAR(255)` | `NOT NULL` (OIDC `sub` claim or normalized email for `email_otp`) |
| `linked_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `last_used_at` | `TIMESTAMPTZ` | Nullable |

**Constraints:** `UNIQUE (provider, provider_subject)`; `UNIQUE (user_id, provider)`.
**Security Note:** Never auto-link a new `provider_subject` solely because an email string matches; explicit authenticated linking or verified ownership proof is required.

### 4.3 `sessions`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK (safe public handle for session management UI) |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `token_hash` | `CHAR(64)` | `NOT NULL UNIQUE` (SHA-256 hex digest of raw cookie token) |
| `csrf_token_hash` | `CHAR(64)` | `NOT NULL` |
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

**Indexes:** `(owner_user_id, status, created_at DESC)`; partial index on `(deleted_at) WHERE storage_purged_at IS NULL`.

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
| `document_id` | `UUID` | FK → `documents.id` (`ON DELETE SET NULL`), nullable |
| `title` | `VARCHAR(300)` | `NOT NULL` |
| `topic_input` | `TEXT` | Nullable (Mode A user prompt, length-bounded) |
| `baseline_content` | `TEXT` | Nullable until prepared (Mode A generated baseline or Mode B assembled source reference) |
| `baseline_sections_json` | `JSONB` | Nullable (structured baseline sections for Diff Viewer) |
| `workflow_status` | `workflow_status` | `NOT NULL DEFAULT 'pending'` |
| `workflow_error_code` | `VARCHAR(64)` | Nullable (safe error code) |
| `workflow_error_message` | `VARCHAR(300)` | Nullable (sanitized user-safe message) |
| `current_version_number` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `deleted_at` | `TIMESTAMPTZ` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints:** Check that Mode A (`source_type = 'topic'`) has non-null `topic_input` and Mode B (`source_type = 'document'`) links to `document_id` (or preserves snapshot if source doc deleted).
**Indexes:** `(owner_user_id, created_at DESC)`; `(workflow_status, updated_at)` for durable job polling.

### 4.8 `personalized_versions`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `version_number` | `INTEGER` | `NOT NULL CHECK (version_number >= 1)` |
| `preference_snapshot` | `JSONB` | `NOT NULL` (exact preferences used to produce this version) |
| `content_markdown` | `TEXT` | `NOT NULL` (validated, delivery-ready content) |
| `structured_sections` | `JSONB` | `NOT NULL` (ordered sections with headings, source refs, takeaways) |
| `revision_count` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (revision_count BETWEEN 0 AND 2)` |
| `created_by_agent_run_id` | `UUID` | FK → `agent_runs.id` (`ON DELETE SET NULL`), nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints:** `UNIQUE (lesson_id, version_number)`. Append-only / immutable.

### 4.9 `agent_runs`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `workflow_run_id` | `UUID` | `NOT NULL` (groups all agent calls in one execution) |
| `agent_name` | `agent_name` | `NOT NULL` |
| `status` | `agent_run_status` | `NOT NULL` |
| `attempt_number` | `SMALLINT` | `NOT NULL DEFAULT 1` |
| `model_provider` | `VARCHAR(64)` | Nullable (`deterministic` / `mock` / vendor) |
| `model_id` | `VARCHAR(128)` | Nullable |
| `input_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (input_tokens >= 0)` |
| `output_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (output_tokens >= 0)` |
| `estimated_cost_usd` | `NUMERIC(12,6)` | `NOT NULL DEFAULT 0` |
| `latency_ms` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (latency_ms >= 0)` |
| `output_summary` | `JSONB` | Nullable (validated non-secret structured summary; **never stores system prompts or raw API keys**) |
| `error_code` | `VARCHAR(64)` | Nullable |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `completed_at` | `TIMESTAMPTZ` | Nullable |

**Indexes:** `(lesson_id, workflow_run_id, started_at)`; `(agent_name, started_at)` for admin telemetry.

### 4.10 `validation_results`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `personalized_version_id` | `UUID` | FK → `personalized_versions.id` (`ON DELETE CASCADE`), nullable (nullable if failed before final version creation) |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `agent_run_id` | `UUID` | FK → `agent_runs.id` (`ON DELETE SET NULL`), nullable |
| `overall_status` | `validation_overall_status` | `NOT NULL` |
| `objective_coverage_score` | `NUMERIC(4,3)` | Nullable (`CHECK (objective_coverage_score BETWEEN 0 AND 1)`) |
| `source_consistency_score` | `NUMERIC(4,3)` | Nullable (`CHECK (source_consistency_score BETWEEN 0 AND 1)`) |
| `difficulty_alignment_score` | `NUMERIC(4,3)` | Nullable (`CHECK (difficulty_alignment_score BETWEEN 0 AND 1)`) |
| `checks` | `JSONB` | `NOT NULL` (array of deterministic & AI-assisted check outcomes) |
| `unsupported_claims` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` |
| `disclaimer` | `VARCHAR(300)` | `NOT NULL` (explicit note that validation does not guarantee factual correctness) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Indexes:** `(lesson_id, created_at DESC)`; `(personalized_version_id)`.

### 4.11 `feedback`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `personalized_version_id` | `UUID` | FK → `personalized_versions.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `difficulty_rating` | `SMALLINT` | `NOT NULL CHECK (difficulty_rating BETWEEN 1 AND 5)` |
| `clarity_rating` | `SMALLINT` | `NOT NULL CHECK (clarity_rating BETWEEN 1 AND 5)` |
| `usefulness_rating` | `SMALLINT` | `NOT NULL CHECK (usefulness_rating BETWEEN 1 AND 5)` |
| `written_feedback` | `TEXT` | Nullable (bounded max 2000 chars) |
| `feedback_agent_run_id` | `UUID` | FK → `agent_runs.id` (`ON DELETE SET NULL`), nullable |
| `recommended_changes` | `JSONB` | Nullable (structured preference recommendation payload from Feedback Agent) |
| `recommendation_status` | `recommendation_status` | `NOT NULL DEFAULT 'none'` |
| `recommendation_responded_at` | `TIMESTAMPTZ` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Indexes:** `(user_id, created_at DESC)`; `(lesson_id, personalized_version_id)`; partial index `(user_id) WHERE recommendation_status = 'pending_review'`.
**Alternative Noted:** Splitting recommendations into a dedicated `preference_recommendations` table is possible if multi-item partial acceptance is later requested.

### 4.12 `learning_progress`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `lesson_id` | `UUID` | FK → `lessons.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `status` | `progress_status` | `NOT NULL DEFAULT 'not_started'` |
| `progress_percent` | `SMALLINT` | `NOT NULL DEFAULT 0 CHECK (progress_percent BETWEEN 0 AND 100)` |
| `last_viewed_version_id` | `UUID` | FK → `personalized_versions.id` (`ON DELETE SET NULL`), nullable |
| `started_at` | `TIMESTAMPTZ` | Nullable |
| `completed_at` | `TIMESTAMPTZ` | Nullable |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Constraints:** `UNIQUE (user_id, lesson_id)`.

---

## 5. Proposed Additional Security Tables (Requires Approval — `DEC-01`)

> These 2 tables are **not** in Section 10's initial 12-table list, but are **required** to implement Section 2 & 11's mandatory Email OTP, verification, recovery, and authentication audit logging securely.

### 5.1 `email_otp_challenges` *(Proposed)*
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `email` | `VARCHAR(320)` | `NOT NULL` (lowercased normalized) |
| `purpose` | `otp_purpose` | `NOT NULL` |
| `code_hmac` | `CHAR(64)` | `NOT NULL` (HMAC-SHA256 using server secret pepper; never raw OTP) |
| `attempts` | `SMALLINT` | `NOT NULL DEFAULT 0` |
| `max_attempts` | `SMALLINT` | `NOT NULL DEFAULT 5` |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` (default +10 min) |
| `consumed_at` | `TIMESTAMPTZ` | Nullable |
| `invalidated_at` | `TIMESTAMPTZ` | Nullable |
| `request_ip_hash` | `CHAR(64)` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |

**Indexes:** `(email, purpose, created_at DESC)`; `(expires_at)` for retention cleanup.

### 5.2 `auth_audit_logs` *(Proposed)*
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `occurred_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` |
| `actor_user_id` | `UUID` | FK → `users.id` (`ON DELETE SET NULL`), nullable |
| `target_user_id` | `UUID` | FK → `users.id` (`ON DELETE SET NULL`), nullable |
| `event_type` | `VARCHAR(80)` | `NOT NULL` (e.g., `auth.oidc.login_success`, `auth.otp.verify_failed`, `authz.denied`, `admin.user_suspended`) |
| `outcome` | `VARCHAR(20)` | `NOT NULL` (`success`, `failure`, `denied`) |
| `request_id` | `VARCHAR(64)` | Nullable |
| `ip_hash` | `CHAR(64)` | Nullable |
| `user_agent` | `VARCHAR(256)` | Nullable |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` (strictly allowlisted non-secret fields) |

**Indexes:** `(occurred_at DESC)`; `(event_type, occurred_at DESC)`; `(actor_user_id, occurred_at DESC)`; `(target_user_id, occurred_at DESC)`.
**Append-only policy:** Application role has `INSERT`/`SELECT` only on `auth_audit_logs` (no `UPDATE`/`DELETE` outside retention job).

---

## 6. Data Retention & Secure Deletion Strategy (`DEC-10` Defaults Proposed)

| Data Type | Default Proposed Retention | Deletion / Purge Mechanism |
| --- | --- | --- |
| `email_otp_challenges` | 24 hours after expiry/consumption | Scheduled cleanup job hard-deletes expired rows |
| `sessions` (expired/revoked) | 30 days | Scheduled cleanup job hard-deletes old rows |
| `auth_audit_logs` | 365 days | Append-only; archived or purged after policy window |
| `documents` (user-deleted) | Metadata soft-deleted immediately; binary purged within 24h | Storage adapter deletes `storage_key`, sets `storage_purged_at` |
| `users` (account deletion) | 30-day recovery window or immediate anonymization (per final policy) | Cascade delete/anonymize user PII, revoke all sessions, purge all storage objects |
