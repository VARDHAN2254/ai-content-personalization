# API Contracts Specification
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.2.0-draft |
| Base Path | `/api/v1` |
| Canonical Machine Spec | `contracts/openapi.yaml` (to be generated in Phase 2 after approval — `BACK-02A`) |
| Status | Awaiting Human Approval (`DEC-03`, `DEC-06`, `DEC-16` Pending — recommendations are not approved) |

---

## 1. Global Conventions

- **Transport:** HTTPS in staging/production (`http://localhost` permitted in local development only).
- **Serialization:** JSON (`application/json`), UTF-8, ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`), UUID v4 identifiers.
- **Authentication & Secret vs. Public Session Identifiers:** Secret session tokens (256-bit CSPRNG) are transmitted **exclusively** inside a host-only `HttpOnly`, `Secure` (staging/prod), `SameSite=Lax`, `Path=/` cookie (`__Host-session` in HTTPS prod; `dev_session` in local HTTP dev; no `Domain` attribute). **Never** return secret session tokens, raw OTP codes, or hashed credentials in API JSON responses, query strings, or `localStorage`. Public session UUIDs (`sessions.id`, exposed in `SessionSummary.session_handle_id` for listing/revocation) are **non-secret metadata identifiers** only and can never authenticate a request. Sessions and CSRF tokens rotate on login, verification elevation, linking, privilege changes, recovery completion, and periodic active rotation (`12h`).
- **Trusted Proxies & Cross-Origin Rules:** Parse `X-Forwarded-*` headers only from configured `TRUSTED_PROXY_CIDRS`. CORS uses an exact origin allowlist with `allow_credentials=True` (never `*`). Prefer same-registrable-site hosting (`DEC-14`) so `SameSite=Lax` applies without `SameSite=None`.
- **CSRF Protection (by Context):**
  - **Google OIDC redirects (`GET /auth/google/start`, `GET /auth/google/callback`):** Single-use `state` + `nonce` + PKCE (`S256`) bound to a short-lived (`10 min`) `HttpOnly`, `Secure`, `SameSite=Lax` pre-auth cookie; exact registered redirect URI allowlist; `intent=link` also requires an active session + `Origin` check.
  - **Pre-auth OTP endpoints (`POST /auth/otp/request`, `POST /auth/otp/verify`):** Pre-auth double-submit CSRF cookie + `X-CSRF-Token` header (`GET /api/v1/auth/csrf`), strict `Origin` allowlist check, `application/json` content-type check, and strict IP + email rate limits.
  - **Authenticated state-changing APIs (`POST`, `PUT`, `PATCH`, `DELETE`, including `logout`):** Session-bound CSRF token (hashed in `sessions.csrf_token_hash`, rotated at login/privilege change) validated in constant time via `X-CSRF-Token` header + strict `Origin` check + content-type validation. Zero exemptions.
- **Pagination (Standardized Cursor-Only):** All paginated list endpoints accept `?limit=<1..100>&cursor=<opaque_base64url>` (default `limit=20`; `admin/audit-logs` default `50`, max `100`) with deterministic ordering (e.g., `created_at DESC, id DESC`) and return:
  ```json
  { "items": [], "next_cursor": null, "has_more": false, "limit": 20 }
  ```
  Tampered/invalid cursors return `422 INVALID_CURSOR`. Bounded dashboard previews are capped (e.g., max 5 items) and not paginated.
- **Correlation:** Server attaches `X-Request-ID` to every response.

### 1.1 Standard Error Response Envelope
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "One or more fields are invalid.",
    "request_id": "req_01JXYZ...",
    "details": [
      { "field": "learning_level", "issue": "must be one of beginner, intermediate, advanced" }
    ]
  }
}
```
| HTTP Status | Canonical `error.code` Examples |
| --- | --- |
| `400` | `BAD_REQUEST`, `INVALID_FILE_CONTENT`, `INVALID_OTP_PURPOSE` |
| `401` | `UNAUTHENTICATED`, `INVALID_OTP`, `SESSION_EXPIRED`, `OIDC_STATE_INVALID` |
| `403` | `FORBIDDEN`, `CSRF_INVALID`, `EMAIL_NOT_VERIFIED`, `ACCOUNT_SUSPENDED` |
| `404` | `NOT_FOUND` (used for both missing & non-owned resources to prevent ID probing) |
| `409` | `CONFLICT`, `ACCOUNT_LINK_REQUIRED`, `LAST_ADMIN_PROTECTED`, `RECOMMENDATION_ALREADY_RESOLVED`, `SOURCE_DOCUMENT_DELETED` |
| `413` | `FILE_TOO_LARGE` |
| `415` | `UNSUPPORTED_MEDIA_TYPE` |
| `422` | `VALIDATION_ERROR`, `VALIDATION_FAILED` (async job safe error code), `INVALID_CURSOR`, `IDEMPOTENCY_KEY_CONFLICT` |
| `429` | `RATE_LIMITED`, `QUOTA_EXCEEDED` |
| `500` | `INTERNAL_ERROR` (safe generic message only) |
| `503` | `SERVICE_UNAVAILABLE`, `DEPENDENCY_NOT_READY` |

---

## 2. Health Endpoints (Standardized Contract)

All health endpoints share the canonical `{ "status": "ok"|"degraded"|"unavailable", "timestamp": "ISO-8601Z", ... }` envelope. Zero secrets, versions, hostnames, or connection strings are returned.

| Method | Path | Auth | HTTP Status | Response Body |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/health/live` | Public | `200` | `{ "status": "ok", "timestamp": "..." }` (process only, no dependency probes) |
| `GET` | `/api/v1/health/ready` | Public | `200` / `503` | `{ "status": "ok"|"unavailable", "timestamp": "...", "checks": { "database": "ok"|"unavailable" } }` |
| `GET` | `/api/v1/admin/health` | Admin | `200` / `503` | See Section 8 (`status`, `timestamp`, `checks`, `metrics`) |

---

## 3. Authentication & Session Endpoints

> **Pending Decision (`DEC-03`):** Endpoint implementation assumes Option (A) (server-managed sessions + Authlib/OTP). If a managed IdP is approved instead, Section 3 contracts will be revised prior to Phase 3.

| Method | Path | Auth / CSRF | Rate Limit | Request Body / Params | Success Response |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/auth/csrf` | Public / Session | Standard | — | `200 { "csrf_token": "..." }` (sets pre-auth `__Host-csrf`/`csrf_token` cookie; returns session-bound CSRF token when authenticated) |
| `GET` | `/api/v1/auth/google/start` | Public (`intent=login`) / Session (`intent=link`) | Strict | `?intent=login\|link` | `302` redirect to Google OIDC (sets short-lived `HttpOnly` `state`/`nonce`/PKCE flow cookie) |
| `GET` | `/api/v1/auth/google/callback` | OIDC Flow Cookie (+ Session if `link`) | Strict | `?code=...&state=...` | `302` redirect to dashboard (rotates & sets `HttpOnly` session cookie + new session-bound CSRF cookie) or `?error=account_link_required` |
| `POST` | `/api/v1/auth/otp/request` | Public + Pre-Auth CSRF + `Origin` | Very Strict | `{ "email": "u@ex.com", "purpose": "login\|email_verification\|account_recovery" }` | `202 { "message": "If eligible, a verification code has been sent." }` (no enumeration) |
| `POST` | `/api/v1/auth/otp/verify` | Public + Pre-Auth CSRF + `Origin` | Strict | `{ "email": "u@ex.com", "code": "123456", "purpose": "..." }` | `200 { "user": UserSummary, "linked_providers": ["email_otp"] }` (**no session token or session ID in JSON**; sets rotated `HttpOnly` session cookie + session-bound CSRF cookie) |
| `GET` | `/api/v1/auth/me` | Session | Standard | — | `200 { "user": UserSummary, "linked_providers": ["email_otp"] }` |
| `POST` | `/api/v1/auth/logout` | Session + Session CSRF | Standard | — | `204` (revokes session, clears session & CSRF cookies) |
| `GET` | `/api/v1/auth/sessions` | Session | Standard | `?limit=20&cursor=...` | `200 { "items": [SessionSummary], "next_cursor": null, "has_more": false, "limit": 20 }` |
| `DELETE` | `/api/v1/auth/sessions/{session_handle_id}` | Session + Session CSRF | Standard | Path `session_handle_id` (own session metadata UUID only) | `204` |
| `POST` | `/api/v1/auth/sessions/revoke-all` | Session + Session CSRF | Strict | `{ "keep_current": true }` | `200 { "revoked_count": 3 }` |

*Notes:*
- `UserSummary` exposes `id`, `email`, `display_name`, `role`, `status`, `email_verified`, `created_at` — never hashes, OTPs, or session credentials.
- `SessionSummary` exposes `session_handle_id` (public UUID handle = `sessions.id`, non-secret), `is_current`, `user_agent_summary`, `created_at`, `last_seen_at`, `idle_expires_at`, `absolute_expires_at` — **never** `token_hash` or secret cookie token.

---

## 4. Learner Profile, Dashboard & Progress Endpoints

| Method | Path | Auth | Request Body | Success Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/profile` | Verified Learner/Admin | — | `200 LearnerProfile` |
| `PUT` | `/api/v1/profile` | Verified Learner/Admin + CSRF | `{ "display_name"?, "learning_level", "explanation_style", "preferred_language", "content_length", "learning_objectives": [] }` | `200 LearnerProfile` |
| `GET` | `/api/v1/dashboard` | Verified Learner/Admin | — | `200 { "profile": LearnerProfile, "stats": {...}, "recent_lessons": [...], "recent_documents": [...], "pending_recommendations": [...] }` |
| `GET` | `/api/v1/history` | Verified Learner/Admin (own only) | `?status=...&limit=20&cursor=...` | `200 { "items": [LearningHistoryItem], "next_cursor": null, "has_more": false, "limit": 20 }` |
| `PUT` | `/api/v1/lessons/{lesson_id}/progress` | Owner + CSRF | `{ "status": "not_started\|in_progress\|completed", "progress_percent": 0..100, "last_viewed_version_id"? }` | `200 ProgressRecord` |

---

## 5. Document Endpoints (Mode B)

| Method | Path | Auth | Request / Constraints | Success Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/documents` | Verified + CSRF | `multipart/form-data`: `file` (PDF/DOCX/TXT, size/format validated); optional `Idempotency-Key` | **`201 Created`** (`DocumentSummary`, `status: "ready"`) **only for small `TXT <= 256 KB`** processed synchronously; **`202 Accepted`** (`AsyncJobResponse`, `job_type: "document_extraction"`) for **all `PDF`, `DOCX`, and `TXT > 256 KB`** (isolated subprocess; `256 KB` threshold pending `DEC-07`) |
| `GET` | `/api/v1/documents` | Verified | `?limit=20&cursor=...` (owner-scoped) | `200 { "items": [DocumentSummary], "next_cursor": null, "has_more": false, "limit": 20 }` |
| `GET` | `/api/v1/documents/{document_id}` | Owner | Path `document_id` | `200 DocumentDetail` |
| `GET` | `/api/v1/documents/{document_id}/sections` | Owner | `?limit=50&cursor=...` | `200 { "items": [DocumentSection], "next_cursor": null, "has_more": false, "limit": 50 }` |
| `DELETE` | `/api/v1/documents/{document_id}` | Owner + CSRF | Path `document_id` | `204` (soft-deletes record immediately, cancels queued extraction, purges binary & `document_sections` within `24h`; existing derived lessons with populated snapshots remain re-personalizable with `source_document_deleted: true`; new lessons from deleted doc return `404`; re-personalizing lessons lacking a snapshot returns `409 SOURCE_DOCUMENT_DELETED`) |

*Note: `DocumentSummary` never returns internal bucket names, raw `storage_key`, or cloud credentials.*

---

## 6. Asynchronous Job, Lesson, Personalization, Version & Diff Endpoints

### 6.1 Canonical Asynchronous Job Response (`AsyncJobResponse`)
Returned by all async submission (`202 Accepted`), polling, and cancel endpoints:
```json
{
  "job_id": "uuid",
  "resource_type": "lesson",
  "resource_id": "uuid",
  "job_type": "topic_personalization",
  "status": "queued",
  "workflow_step": "pending",
  "attempt_count": 0,
  "max_attempts": 3,
  "result_version_id": null,
  "created_at": "2026-12-25T10:00:00Z",
  "updated_at": "2026-12-25T10:00:00Z",
  "status_url": "/api/v1/jobs/{job_id}",
  "cancel_url": "/api/v1/jobs/{job_id}/cancel",
  "error": null
}
```
- `status`: `queued` | `running` | `retry_scheduled` | `completed` | `failed` | `timed_out` | `cancelled`.
- `workflow_step` (aligned to `lessons.workflow_status`): `pending` | `analyzing_preferences` | `preparing_baseline` | `adapting` | `validating` | `revising` | `delivering` | `completed` | `failed` | `timed_out` | `cancelled`.
- `job_type`: `topic_personalization` | `document_personalization` | `re_personalization` | `document_extraction` | `feedback_analysis`.
- `resource_type`: `lesson` | `document` | `feedback`.
- **Failed Validation Diagnostics Contract:** When `validation_overall_status == 'failed'`, `result_version_id` remains `null`, `error` carries `{ "code": "VALIDATION_FAILED", "message": "Content did not pass automated safety or quality validation." }`, and `GET /api/v1/lessons/{lesson_id}` exposes `latest_validation_summary` containing **sanitized diagnostic metadata only** (`overall_status`, `attempt_number`, `workflow_run_id`, scores, sanitized `checks[]`, disclaimer). **Unsafe or invalid rejected draft bodies, raw HTML/script snippets, and prompt-canary text are never returned to learners.**
- `Idempotency-Key` expiration & conflicts: Unexpired keys (`idempotency_expires_at > now()`, 24h window) return the existing `AsyncJobResponse` on matching `request_payload_hash`, or `422 IDEMPOTENCY_KEY_CONFLICT` on mismatch. Expired keys are atomically cleared inside the enqueue transaction (retrying once on concurrent `23505` race) and periodically purged by cleanup job.
- `POST /api/v1/auth/otp/request` enforces per-email limits (`5/hour`, `10/24h`), per-IP limits (`10/15min`; verify `20/15min`), `60s` resend cooldown, max `1` active challenge per `(email, purpose)`, and atomic invalidation of prior active challenges (`superseded`), while always returning the same generic `202` response (no enumeration). Emails are canonicalized (`btrim` + NFKC + lowercase `VARCHAR(320)`).
- `error`: `null` or `{ "code": "SAFE_CODE", "message": "Sanitized user-facing message" }`.

| Method | Path | Auth / Headers | Request Body / Query | Success Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/jobs/{job_id}` | Owner | — | `200 AsyncJobResponse` |
| `POST` | `/api/v1/jobs/{job_id}/cancel` | Owner + CSRF | — | `202 AsyncJobResponse` (or `200` if already terminal/cancelled) |
| `POST` | `/api/v1/lessons/topic` | Verified + CSRF + Quota + `Idempotency-Key` | `{ "topic": "string (3..500)", "title"?, "learning_objectives"?: [], "preference_overrides"?: {} }` | `202 AsyncJobResponse` |
| `POST` | `/api/v1/lessons/from-document` | Verified + Owner of `document_id` + CSRF + Quota + `Idempotency-Key` | `{ "document_id": "uuid", "title"?, "section_ids"?: [], "preference_overrides"?: {} }` | `202 AsyncJobResponse` |
| `GET` | `/api/v1/lessons` | Verified | `?source_type=topic\|document&limit=20&cursor=...` | `200 { "items": [LessonSummary], "next_cursor": null, "has_more": false, "limit": 20 }` |
| `GET` | `/api/v1/lessons/{lesson_id}` | Owner | — | `200 LessonDetail` (includes `baseline_content`, latest version summary, latest validation) |
| `GET` | `/api/v1/lessons/{lesson_id}/status` | Owner | — | `200 AsyncJobResponse` (latest job for lesson; same canonical shape) |
| `POST` | `/api/v1/lessons/{lesson_id}/personalize` | Owner + CSRF + Quota + `Idempotency-Key` | `{ "preference_overrides"?: {} }` | `202 AsyncJobResponse` |
| `GET` | `/api/v1/lessons/{lesson_id}/versions` | Owner | `?limit=20&cursor=...` | `200 { "items": [VersionSummary], "next_cursor": null, "has_more": false, "limit": 20 }` |
| `GET` | `/api/v1/lessons/{lesson_id}/versions/{version_id}` | Owner | — | `200 PersonalizedVersionDetail` (includes `validation_result`) |
| `GET` | `/api/v1/lessons/{lesson_id}/diff` | Owner | `?base=baseline\|<version_id>&target=<version_id>` | `200 DiffResponse` |
| `DELETE` | `/api/v1/lessons/{lesson_id}` | Owner + CSRF | — | `204` |

### 6.2 `DiffResponse` Example
```json
{
  "lesson_id": "uuid",
  "base": { "kind": "baseline", "label": "Original Content" },
  "target": { "kind": "version", "version_id": "uuid", "version_number": 1, "created_at": "2026-12-25T10:00:00Z" },
  "summary": { "added_blocks": 3, "removed_blocks": 1, "modified_blocks": 2 },
  "blocks": [
    {
      "change_type": "modified",
      "base_text": "Entropy measures disorder.",
      "target_text": "Think of entropy like a bedroom that gets messier over time unless you tidy it up.",
      "segments": [
        { "op": "equal", "text": "Entropy " },
        { "op": "delete", "text": "measures disorder." },
        { "op": "insert", "text": "is like a bedroom that gets messier over time." }
      ]
    }
  ],
  "preference_snapshot": { "learning_level": "beginner", "explanation_style": "analogy_rich" },
  "validation_status": "passed"
}
```

---

## 7. Feedback Endpoints

| Method | Path | Auth | Request Body | Success Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/lessons/{lesson_id}/versions/{version_id}/feedback` | Owner + CSRF | `{ "difficulty_rating": 1..5, "clarity_rating": 1..5, "usefulness_rating": 1..5, "written_feedback"?: "string (<=2000)" }`; optional `Idempotency-Key` | **`202 Accepted`** `{ "feedback": FeedbackDetail, "analysis_job": AsyncJobResponse }` (`recommendation_status: "none"` and `recommended_changes: null` initially while independent `feedback_graph` job runs) |
| `GET` | `/api/v1/lessons/{lesson_id}/feedback` | Owner | `?limit=20&cursor=...` | `200 { "items": [FeedbackDetail], "next_cursor": null, "has_more": false, "limit": 20 }` |
| `POST` | `/api/v1/feedback/{feedback_id}/recommendation/respond` | Owner + CSRF | `{ "action": "accept\|dismiss" }` | `200 { "feedback_id": "uuid", "recommendation_status": "accepted\|dismissed", "updated_profile"?: LearnerProfile }` |

*Async Feedback Behavior:* Clients poll `analysis_job.status_url` (`GET /api/v1/jobs/{job_id}`, `job_type: "feedback_analysis"`, `resource_type: "feedback"`). Once `completed`, reload `GET /api/v1/lessons/{lesson_id}/feedback` to view `recommended_changes` and `recommendation_status` (`"pending_review"` or `"none"`). If the analysis job fails, the saved feedback row remains intact with `recommendation_status: "none"` and safe job error code (`FEEDBACK_ANALYSIS_FAILED`).

---

## 8. Admin Endpoints (`role == admin` Strictly Enforced)

> **Authorization Boundary (`DEC-11` Option A):** `admin` role grants operational/security metadata access only. Admins **cannot** read other users' private documents, extracted sections, lessons, diffs, feedback bodies, or learner preferences, cannot delete audit logs, and cannot promote/demote roles via API. Learners receive `403 FORBIDDEN` (audited) on all `/api/v1/admin/*` endpoints.

| Method | Path | Auth | Query / Body | Success Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/health` | Admin | — | `200`/`503` `{ "status": "ok"|"degraded"|"unavailable", "timestamp": "...", "checks": { "api": "ok", "database": "ok", "object_storage": "ok", "job_worker": "ok", "ai_provider": { "status": "ok", "configured": true, "mode": "mock|live" } }, "metrics": { "workflow_failures_24h": 0, "queued_jobs": 0, "stale_recovered_24h": 0 } }` |
| `GET` | `/api/v1/admin/audit-logs` | Admin | `?event_type=&outcome=&actor_user_id=&from=&to=&limit=50&cursor=` | `200 { "items": [AuditLogEntry], "next_cursor": null, "has_more": false, "limit": 50 }` |
| `GET` | `/api/v1/admin/users` | Admin | `?status=&role=&search=&limit=20&cursor=` | `200 { "items": [AdminUserSummary], "next_cursor": null, "has_more": false, "limit": 20 }` (metadata only; no private lessons/docs/feedback) |
| `PATCH` | `/api/v1/admin/users/{user_id}/status` | Admin + CSRF | `{ "status": "active\|suspended", "reason": "string (5..500)" }` | `200 AdminUserSummary` (revokes sessions on suspend; prevents self/last-admin lockout) |
| `GET` | `/api/v1/admin/ai-usage` | Admin | `?from=&to=` | `200 { "total_runs": 0, "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0, "by_agent": [...] }` |
