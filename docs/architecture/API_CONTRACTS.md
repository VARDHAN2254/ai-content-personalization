# API Contracts Specification
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Base Path | `/api/v1` |
| Canonical Machine Spec | `contracts/openapi.yaml` (to be generated in Phase 2 after approval) |
| Status | Awaiting Human Approval |

---

## 1. Global Conventions

- **Transport:** HTTPS in staging/production (`http://localhost` permitted in local development only).
- **Serialization:** JSON (`application/json`), UTF-8, ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`), UUID v4 identifiers.
- **Authentication:** `HttpOnly`, `Secure`, `SameSite=Lax` session cookie (`__Host-session` in prod; `session_id` in dev). **Never** accept session tokens in query strings or `localStorage`.
- **CSRF Protection:** All state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) require header `X-CSRF-Token` matching the CSRF token returned by `GET /api/v1/auth/csrf` and bound to the cookie/session (exceptions: none for authenticated routes; pre-auth `POST /auth/otp/*` protected via `Origin` check + rate limit + CSRF token).
- **Pagination:** List endpoints accept `?limit=20&cursor=<opaque>` (or `page`/`page_size`, `limit` max `100`) and return `{ "items": [...], "next_cursor": null }`.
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
| `409` | `CONFLICT`, `ACCOUNT_LINK_REQUIRED`, `LAST_ADMIN_PROTECTED`, `RECOMMENDATION_ALREADY_RESOLVED` |
| `413` | `FILE_TOO_LARGE` |
| `415` | `UNSUPPORTED_MEDIA_TYPE` |
| `422` | `VALIDATION_ERROR` |
| `429` | `RATE_LIMITED`, `QUOTA_EXCEEDED` |
| `500` | `INTERNAL_ERROR` (safe generic message only) |
| `503` | `SERVICE_UNAVAILABLE`, `DEPENDENCY_NOT_READY` |

---

## 2. Health Endpoints

| Method | Path | Auth | Success | Description |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/health/live` | Public | `200` | Process liveness (`{"status": "ok"}`) |
| `GET` | `/api/v1/health/ready` | Public | `200` / `503` | Checks DB connectivity only (no sensitive config details) |

---

## 3. Authentication & Session Endpoints

| Method | Path | Auth | Rate Limit | Request Body / Params | Success Response |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/auth/csrf` | Public | Standard | — | `200 { "csrf_token": "..." }` (sets CSRF cookie) |
| `GET` | `/api/v1/auth/google/start` | Public | Strict | `?intent=login\|link` | `302` redirect to Google OIDC (sets short-lived `state`/`nonce`/PKCE cookie) |
| `GET` | `/api/v1/auth/google/callback` | Public/Session | Strict | `?code=...&state=...` | `302` redirect to app dashboard (sets session cookie) or `?error=account_link_required` |
| `POST` | `/api/v1/auth/otp/request` | Public | Very Strict | `{ "email": "u@ex.com", "purpose": "login\|email_verification\|account_recovery" }` | `202 { "message": "If eligible, a verification code has been sent." }` (no enumeration) |
| `POST` | `/api/v1/auth/otp/verify` | Public | Strict | `{ "email": "u@ex.com", "code": "123456", "purpose": "..." }` | `200 { "user": UserSummary, "session_id": "uuid" }` (sets session cookie) |
| `GET` | `/api/v1/auth/me` | Session | Standard | — | `200 { "user": UserSummary, "linked_providers": ["email_otp"] }` |
| `POST` | `/api/v1/auth/logout` | Session + CSRF | Standard | — | `204` (revokes session, clears cookie) |
| `GET` | `/api/v1/auth/sessions` | Session | Standard | — | `200 { "items": [SessionSummary] }` |
| `DELETE` | `/api/v1/auth/sessions/{session_id}` | Session + CSRF | Standard | Path `session_id` (own session only) | `204` |
| `POST` | `/api/v1/auth/sessions/revoke-all` | Session + CSRF | Strict | `{ "keep_current": true }` | `200 { "revoked_count": 3 }` |

*Note: `UserSummary` exposes `id`, `email`, `display_name`, `role`, `status`, `email_verified`, `created_at` — never internal hashes.*

---

## 4. Learner Profile, Dashboard & Progress Endpoints

| Method | Path | Auth | Request Body | Success Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/profile` | Verified Learner/Admin | — | `200 LearnerProfile` |
| `PUT` | `/api/v1/profile` | Verified Learner/Admin + CSRF | `{ "display_name"?, "learning_level", "explanation_style", "preferred_language", "content_length", "learning_objectives": [] }` | `200 LearnerProfile` |
| `GET` | `/api/v1/dashboard` | Verified Learner/Admin | — | `200 { "profile": LearnerProfile, "stats": {...}, "recent_lessons": [...], "recent_documents": [...], "pending_recommendations": [...] }` |
| `GET` | `/api/v1/history` | Verified Learner/Admin | `?status=...&limit=20&cursor=...` | `200 { "items": [LearningHistoryItem], "next_cursor": null }` |
| `PUT` | `/api/v1/lessons/{lesson_id}/progress` | Owner + CSRF | `{ "status": "not_started\|in_progress\|completed", "progress_percent": 0..100, "last_viewed_version_id"? }` | `200 ProgressRecord` |

---

## 5. Document Endpoints (Mode B)

| Method | Path | Auth | Request / Constraints | Success Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/documents` | Verified + CSRF | `multipart/form-data`: `file` (PDF/DOCX/TXT, size/format validated) | `201 DocumentSummary` (or `202` if async extraction) |
| `GET` | `/api/v1/documents` | Verified | `?limit=20&cursor=...` (owner-scoped) | `200 { "items": [DocumentSummary], "next_cursor": null }` |
| `GET` | `/api/v1/documents/{document_id}` | Owner | Path `document_id` | `200 DocumentDetail` |
| `GET` | `/api/v1/documents/{document_id}/sections` | Owner | `?limit=50&cursor=...` | `200 { "items": [DocumentSection], "next_cursor": null }` |
| `DELETE` | `/api/v1/documents/{document_id}` | Owner + CSRF | Path `document_id` | `204` (soft-deletes record & deletes/queues storage purge) |

*Note: `DocumentSummary` never returns internal bucket names, raw `storage_key`, or cloud credentials.*

---

## 6. Lesson, Personalization, Version & Diff Endpoints

| Method | Path | Auth | Request Body / Query | Success Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/lessons/topic` | Verified + CSRF + Quota | `{ "topic": "string (3..500)", "title"?, "learning_objectives"?: [], "preference_overrides"?: {} }` | `202 { "lesson_id": "uuid", "workflow_status": "pending", "status_url": "..." }` |
| `POST` | `/api/v1/lessons/from-document` | Verified + Owner of `document_id` + CSRF + Quota | `{ "document_id": "uuid", "title"?, "section_ids"?: [], "preference_overrides"?: {} }` | `202 { "lesson_id": "uuid", "workflow_status": "pending", "status_url": "..." }` |
| `GET` | `/api/v1/lessons` | Verified | `?source_type=topic\|document&limit=20&cursor=...` | `200 { "items": [LessonSummary], "next_cursor": null }` |
| `GET` | `/api/v1/lessons/{lesson_id}` | Owner | — | `200 LessonDetail` (includes `baseline_content`, latest version summary, latest validation) |
| `GET` | `/api/v1/lessons/{lesson_id}/status` | Owner | — | `200 { "lesson_id": "uuid", "workflow_status": "...", "current_step": "...", "updated_at": "...", "error": null }` |
| `POST` | `/api/v1/lessons/{lesson_id}/personalize` | Owner + CSRF + Quota | `{ "preference_overrides"?: {} }` | `202 { "lesson_id": "uuid", "workflow_status": "pending" }` |
| `GET` | `/api/v1/lessons/{lesson_id}/versions` | Owner | `?limit=20&cursor=...` | `200 { "items": [VersionSummary], "next_cursor": null }` |
| `GET` | `/api/v1/lessons/{lesson_id}/versions/{version_id}` | Owner | — | `200 PersonalizedVersionDetail` (includes `validation_result`) |
| `GET` | `/api/v1/lessons/{lesson_id}/diff` | Owner | `?base=baseline\|<version_id>&target=<version_id>` | `200 DiffResponse` |
| `DELETE` | `/api/v1/lessons/{lesson_id}` | Owner + CSRF | — | `204` |

### 6.1 `DiffResponse` Example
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
| `POST` | `/api/v1/lessons/{lesson_id}/versions/{version_id}/feedback` | Owner + CSRF | `{ "difficulty_rating": 1..5, "clarity_rating": 1..5, "usefulness_rating": 1..5, "written_feedback"?: "string (<=2000)" }` | `201 FeedbackDetail` (includes `recommended_changes` & `recommendation_status`) |
| `GET` | `/api/v1/lessons/{lesson_id}/feedback` | Owner | `?limit=20&cursor=...` | `200 { "items": [FeedbackDetail], "next_cursor": null }` |
| `POST` | `/api/v1/feedback/{feedback_id}/recommendation/respond` | Owner + CSRF | `{ "action": "accept\|dismiss" }` | `200 { "feedback_id": "uuid", "recommendation_status": "accepted\|dismissed", "updated_profile"?: LearnerProfile }` |

---

## 8. Admin Endpoints (`role == admin` Strictly Enforced)

| Method | Path | Auth | Query / Body | Success Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/health` | Admin | — | `200 { "api": "ok", "database": "ok", "object_storage": "ok", "ai_provider": { "configured": true, "mode": "..." }, "workflow_failures_24h": 0 }` |
| `GET` | `/api/v1/admin/audit-logs` | Admin | `?event_type=&outcome=&actor_user_id=&from=&to=&limit=50&cursor=` | `200 { "items": [AuditLogEntry], "next_cursor": null }` |
| `GET` | `/api/v1/admin/users` | Admin | `?status=&role=&search=&limit=20&cursor=` | `200 { "items": [AdminUserSummary], "next_cursor": null }` (no private lessons/docs) |
| `PATCH` | `/api/v1/admin/users/{user_id}/status` | Admin + CSRF | `{ "status": "active\|suspended", "reason": "string (5..500)" }` | `200 AdminUserSummary` (revokes sessions on suspend; prevents self/last-admin lockout) |
| `GET` | `/api/v1/admin/ai-usage` | Admin | `?from=&to=` | `200 { "total_runs": 0, "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0, "by_agent": [...] }` |
