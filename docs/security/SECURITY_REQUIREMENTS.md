# Security Requirements & Threat Model
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.3.0-draft |
| Owner | Agent 4 (QA, Security & DevOps) + Human Approval |
| Status | Awaiting Human Approval (`DEC-02`, `DEC-03`, `DEC-06`, `DEC-14`, `DEC-16` Pending — recommendations are not approved) |
| Important Note | Security controls must be **tested and verified**, never merely claimed. |

---

## 1. Security Objectives & Trust Boundaries

1. **Confidentiality:** Protect user profiles, private uploaded documents, lessons, session tokens, OTPs, and provider credentials from cross-user or external disclosure.
2. **Integrity:** Prevent unauthorized modification of lessons, profiles, audit logs, and workflow execution; prevent stored XSS and injection attacks.
3. **Availability & Cost Protection:** Defend against DoS via oversized uploads, decompression bombs, abusive OTP/AI endpoints, and infinite agent loops.
4. **Accountability:** Maintain append-only, secret-free audit logs of authentication, authorization failures, and admin actions.

### Trust Boundaries
- **TB-1 (Browser ↔ FastAPI):** All cookies, headers, query params, JSON bodies, and multipart uploads are **untrusted**.
- **TB-2 (FastAPI ↔ External IdP / Email / Object Storage / LLM):** External responses are validated before persistence or rendering.
- **TB-3 (AI Prompts ↔ User/Document Text):** Extracted PDF/DOCX/TXT text, topic prompts, objectives, and written feedback are **untrusted data**, strictly isolated from system instructions.
- **TB-4 (Learner ↔ Admin / Cross-User):** Strict tenant/owner isolation by `owner_user_id` and role isolation by `role == 'admin'`.

---

## 2. STRIDE Threat Model Summary

| Threat | Category | Attack Vector | Mitigation Control | Verification Test |
| --- | --- | --- | --- | --- |
| `TH-01` Account Takeover via Email Spoofing / Auto-Link | Spoofing | Attacker creates OIDC/OTP identity matching victim's email to hijack account | Never auto-link by email alone; require explicit authenticated linking + verified ownership proof (`AC-AUTH-08`) | Auth linking negative test |
| `TH-02` OTP Brute-Force / Enumeration / Replay | Spoofing / Info Disclosure | Automated guessing of 6-digit OTPs, resend flooding, or probing valid emails | CSPRNG OTP, versioned `HMAC-SHA256` (`hmac_key_id` rotation), `10m` TTL, per-email/per-IP limits, `60s` resend cooldown, max `1` active challenge/email/purpose, atomic attempt count (`5`), single-use consume, supersede prior challenge, generic `202` response | OTP abuse & rotation suite |
| `TH-03` Session Theft / CSRF | Spoofing / Tampering | XSS stealing `localStorage` tokens or cross-site POST abusing cookie | `HttpOnly`, `Secure`, `SameSite=Lax` cookies; zero `localStorage` tokens; CSRF header validation + `Origin` check; CSP | Session/CSRF test + header check |
| `TH-04` Broken Object-Level Auth (IDOR) | Info Disclosure / Tampering | User B guesses User A's `lesson_id`, `document_id`, `feedback_id`, or `session_id` | UUID PKs + mandatory `owner_user_id == current_user.id` predicate in repositories; return `404` on mismatch | Cross-user IDOR test matrix |
| `TH-05` Admin Privilege Escalation / Audit Tampering | Elevation of Privilege / Repudiation | Learner calls `/admin/*` or admin suspends self/last admin or edits logs | Server-side `require_admin` dependency; append-only `auth_audit_logs`; self/last-admin guardrails | RBAC & audit test suite |
| `TH-06` Malicious File Upload (Polyglot, Macro, Zip-Bomb, Path Traversal) | Tampering / DoS | Disguised EXE as `.pdf`, `.docm`, nested huge DOCX zip, `../../etc/passwd` filename | Size caps, extension allowlist, magic-byte + parser checks, zip decompression ratio cap, UUID `storage_key`, private bucket, no execution | Malicious upload test corpus |
| `TH-07` Prompt Injection & Data Exfiltration | Tampering / Info Disclosure | Embedded instructions inside PDF/topic/feedback trying to leak prompts or alter workflow | Untrusted-data delimiters, zero tool permissions, output Pydantic validation, prompt-canary check, no secrets in prompt context | Adversarial prompt-injection suite |
| `TH-08` Stored XSS via AI Output or Diff Viewer | Tampering | Malicious HTML/JS inside uploaded doc, topic, or generated Markdown rendered raw | Escape all text nodes; strict safe Markdown renderer (no raw HTML, block `javascript:` URLs); CSP headers; no `dangerouslySetInnerHTML` | XSS payload rendering test |
| `TH-09` Runaway LLM Cost / Infinite Loop | DoS | Crafted inputs causing endless validation retries or mass generation | Max `1` revision retry, strict timeouts (`45s`/`120s`), token caps, per-user daily quota, rate limiting | Retry-limit & quota tests |
| `TH-10` Secret Leakage (Git, Logs, API Errors) | Info Disclosure | Committing `.env`, printing OTP/API keys in logs, exposing stack traces | `.gitignore`, `.env.example` placeholders only, CI secret scanning, structured log redaction filter, safe error envelope | Secret scan + error-handling test |
| `TH-11` Vulnerable Dependencies | Elevation / Tampering | Known CVE in npm or Python package | Lockfiles committed, Dependabot, `pip-audit`/`npm audit`, SAST (Bandit/Semgrep/ESLint security), human upgrade review | CI dependency & SAST gates |

---

## 3. Authentication, Session Lifecycle, CSRF & Deployment Controls

- **Auth Architecture (`DEC-03` Pending):** Use maintained OIDC library (`Authlib` if Option A approved) with Authorization Code + PKCE (`S256`), cryptographic `state`, and `nonce`.
- **Public Session Handle vs. Secret Session Token:** `sessions.id` (UUID) is non-secret metadata only for listing/revoking own sessions (`session_handle_id`); it never authenticates requests. Secret session tokens (256-bit CSPRNG, `secrets.token_urlsafe(32)`) travel strictly via `HttpOnly` cookie, never in JSON bodies, URLs, or `localStorage`. Stored strictly as SHA-256 hex digest in `sessions.token_hash`.

### 3.1 Session Rotation, Expiration & Revocation
- **Mandatory Rotation (Prevents Session Fixation):** Issue a fresh 256-bit session token **and immediately revoke the superseded `sessions` row** on:
  1. Initial authentication (`google_oidc` or `email_otp`).
  2. Email verification elevation (`pending_verification` → `active`).
  3. Explicit account linking (`intent=link`).
  4. Role or privilege change.
  5. Account recovery completion.
  6. Periodic active-session rotation window (proposed: `12 hours` during active use).
- **Expiration:** Idle timeout `24 hours` (sliding `last_seen_at`); absolute lifetime `7 days` (hard non-extendable cap).
- **Revocation:** Immediate DB revocation (`revoked_at = now()`) and cookie clear on logout, individual session delete, `revoke-all`, admin suspension, account recovery, or account deletion.

### 3.2 CSRF Token Lifecycle (by Session Event & Context)
| Lifecycle Event | CSRF Token Behavior | Enforcement |
| --- | --- | --- |
| **Pre-Auth (OTP Request/Verify)** | Issue short-lived (`15–30 min`) random pre-auth token via `GET /api/v1/auth/csrf` in cookie (`__Host-csrf` in prod) | Require matching `X-CSRF-Token` header + strict `Origin` allowlist + `application/json` + strict rate limits |
| **Google OIDC Redirects** | Separate flow: single-use CSPRNG `state` + `nonce` + PKCE (`S256`) in short-lived (`10 min`) `HttpOnly` flow cookie (`__Host-oidc_flow`) | Constant-time validation on callback + exact redirect URI allowlist (`intent=link` also requires active session + `Origin`) |
| **Session Creation (Login)** | **Discard/replace** pre-auth CSRF token; generate fresh session-bound CSRF token hashed in `sessions.csrf_token_hash` | All authenticated mutating routes (`POST`/`PUT`/`PATCH`/`DELETE`, incl. `logout`) require constant-time match against `sessions.csrf_token_hash` + `Origin` |
| **Session Rotation / Privilege Change** | **Rotate** CSRF token alongside session token; old `csrf_token_hash` belongs to revoked session and immediately fails | Return `403 CSRF_INVALID` on stale token (no silent fallback to cookie-only comparison) |
| **Logout / Revocation / Suspension** | Clear CSRF cookie alongside session cookie; mark session revoked so stored `csrf_token_hash` is unusable | Any replay returns `401` (revoked session) or `403 CSRF_INVALID`; zero exemptions |

### 3.3 Email OTP Abuse Protections
- **Per-Email Request Limits:** Proposed default max `5` requests/hour and `10` requests/24h per normalized `(email, purpose)`.
- **Per-IP Request Limits & Distributed Enforcement (`DEC-16`):** Proposed default max `10` OTP requests / `15 min` / IP and max `20` verify attempts / `15 min` / IP (resolved strictly from trusted proxy config, §3.4). Across >1 API replica, rate limits **must** use a shared backing store (PostgreSQL counters or approved managed cache) — never per-process memory alone.
- **Resend Cooldown:** Minimum `60 seconds` between sends for the same `(email, purpose)`.
- **Active Challenge Limit:** At most `1` active challenge per `(email, purpose)` enforced in DB via partial unique index (`WHERE consumed_at IS NULL AND invalidated_at IS NULL`).
- **Previous Challenge Invalidation:** Issuing a new OTP atomically marks prior active challenges `invalidated_at = now()`, `invalidation_reason = 'superseded'`.
- **Atomic Attempt Counting & Single-Use Consumption:** Conditional SQL `UPDATE` increments `attempts` atomically (invalidating at `5` with `max_attempts`) and consumes via `consumed_at = now()` only when active, unexpired, and matching constant-time `hmac.compare_digest` (resolving pepper via `hmac_key_id` key-ring).
- **Anti-Enumeration:** Always return identical `202` generic response regardless of email existence, cooldown, or per-email throttling.

### 3.4 Production Cookie Rules, Trusted Proxies & Cross-Origin Behavior
- **Production Cookies (HTTPS mandatory):**
  - `__Host-session`: `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, **no `Domain` attribute** (host-only).
  - `__Host-csrf`: `Secure`, `SameSite=Lax`, `Path=/`, no `Domain` attribute (non-session CSRF token for double-submit header pairing).
  - `__Host-oidc_flow`: `HttpOnly`, `Secure`, `SameSite=Lax`, **`Path=/`**, no `Domain` attribute, `Max-Age=600` (RFC 6265bis requires `Path=/` for `__Host-` prefix; server validates exact OIDC callback path and clears cookie immediately upon callback).
  - Local HTTP dev (`APP_ENV=development` on `localhost` only) uses `dev_session` / `csrf_token` without `Secure`; CI asserts staging/prod configs reject insecure cookie flags or missing `__Host-` prefix.
- **Trusted Proxies:** Configure explicit `TRUSTED_PROXY_CIDRS` / proxy hop count. Parse `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Forwarded-Host` **only** when the immediate connecting peer belongs to `TRUSTED_PROXY_CIDRS`. Never trust raw client-supplied forwarding headers for rate limiting, audit IP hashing, or HTTPS checks.
- **Cross-Origin Behavior & Cookie Topology:** Strict CORS allowlist matching exact frontend origin(s) with `allow_credentials=True` (never `*`). Reject missing/disallowed `Origin` on mutating requests (`Referer` fallback only if `Origin` absent). **Preferred deployment (`DEC-14`):** serve frontend and API under the **same registrable site** (e.g., `app.example.com` + `api.example.com`, or reverse-proxied `/api`) so `SameSite=Lax` works reliably; cross-site separate domains requiring `SameSite=None; Secure` increase CSRF exposure and require explicit human approval before adoption.

### 3.5 Admin vs. Learner Boundaries & Integrity
- **Admin vs. Learner Boundary (`DEC-11` Option A):** Admins access operational/security metadata only (`admin/health`, redacted `auth_audit_logs`, aggregated `ai-usage`, `AdminUserSummary`, suspend/reactivate). Admins have **no default access** to other users' private documents, lessons, diffs, feedback bodies, or profiles (`404` on cross-user routes), cannot delete audit logs, and cannot promote/demote roles via API.
- **Canonical Email Normalization & Ownership Integrity:** Emails use `VARCHAR(320)` (no `CITEXT`) with `btrim` + NFKC + lowercase canonicalization enforced by `CHECK (email = lower(btrim(email)))` and `UNIQUE (email)`. Composite DB foreign keys enforce tenant/lesson ownership consistency across `lessons`, `documents`, `personalized_versions`, `validation_results`, `feedback`, `learning_progress`, and `agent_runs` (acyclic FK graph).
- **Backup & Deletion Transparency:** Encrypted Neon automated backups/WAL history may retain deleted records or snapshots until backup retention expires (`7–30d`); post-restore replay of deletion tombstones is required before reopening traffic.
- Security response headers enforced in middleware:
  - `Content-Security-Policy` (restrict scripts/frames/objects; no `unsafe-eval`)
  - `Strict-Transport-Security` (staging/prod HTTPS)
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy` (minimal)
- Strict CORS allowlist matching exact frontend origin(s) with `allow_credentials=True` (never `*`).

---

## 4. Document Upload Security Controls

1. Authenticate and verify user email prior to accepting upload bytes.
2. Stream/bound incoming payload size (`<= 10 MB` PDF/DOCX, `<= 2 MB` TXT; reject `413` early).
3. Restrict extension allowlist strictly to `.pdf`, `.docx`, `.txt`.
4. Verify actual format and extract text **inside an isolated worker subprocess/sandbox** with minimal environment (**zero DB/LLM/storage-write secrets**) and strict OS/container controls:
   - **CPU limits:** Bounded CPU time (`10s` max CPU seconds / 1 vCPU quota via `RLIMIT_CPU` or cgroups in Linux containers).
   - **Memory limits:** Bounded RSS memory (`256–512 MB` via cgroups / `RLIMIT_AS`; note Windows local dev may lack strict `rlimit`, so container enforcement is mandatory in staging/prod).
   - **Timeouts & concurrency:** Hard `15s` wall-clock timeout (force-kill `SIGKILL` on breach), max `2` concurrent parse jobs per user, plus global concurrency cap.
   - **Restricted filesystem:** Dedicated per-job ephemeral temp directory (`noexec` mount in prod where supported), read-only input handle, zero access to app source, `.env`, or other users' temp paths.
   - **Restricted network access:** Zero inbound or outbound network access inside parser sandbox (disabled network namespace in prod container where supported).
   - **Temporary file cleanup:** Guaranteed deletion of per-job temp directory in `finally`, plus periodic/startup orphan-temp sweeper for crashed subprocesses.
   - **PDF:** Magic bytes `%PDF-` + safe open via PyMuPDF; reject encrypted/password-protected PDFs and enforce max page count (`50`) and `200,000` extracted chars.
   - **DOCX:** ZIP header + valid OpenXML structure (`word/document.xml`) without macro parts (`vbaProject.bin`); enforce max `500` entries, max `25 MB` total / `10 MB` single entry uncompressed, max `50:1` compression ratio, reject nested archives, and disable DTD/external entity resolution (XXE).
   - **TXT:** Strict UTF-8 decoding (or controlled safe fallback) and reject null bytes / binary signatures.
5. Discard original path components; keep sanitized display name only (max 255 chars). Generate opaque `storage_key = docs/<user_uuid>/<doc_uuid>.<ext>`.
6. Store in private bucket (`Block Public Access`), encrypted at rest. Never serve uploaded files directly inline from API origin without `Content-Disposition: attachment` and `nosniff`.
7. Wrap extracted text as untrusted input in all AI steps.

---

## 5. AI Security, Privacy & Background Worker Controls

### 5.1 AI Security, Provider Privacy & Data Minimization
- **Zero privileged tool access** for all 5 agents; no secrets or cross-user records ever injected into LLM prompts.
- **Explicit instruction/data separation** (`system` vs delimited untrusted `user` data) combined with input hygiene and least-privilege isolation — recognizing delimiters alone are **not** a complete security boundary.
- **Schema-enforced structured outputs** with hard failure on blocking violations (**never** auto-converting `failed` validation to `passed_with_warnings`). Unsafe/rejected draft bodies, raw HTML/script snippets, and prompt-canary text are **never** returned to learners; only sanitized diagnostic metadata is persisted in `validation_results`.
- **Deterministic post-checks** for length, objective coverage, source index integrity, HTML/script tags, and prompt-canary leakage.
- **Human-in-the-loop** for preference mutations recommended by the Feedback Agent (`pending_review` → explicit user `accept`/`dismiss`) in an independent workflow (`feedback_graph`).
- **AI Provider Privacy & DPA Gate (`DEC-02`):** Selected vendor must commit contractually to **zero model training on API payloads**, minimal/zero prompt retention (opt out of vendor prompt-logging/shared caching where available), acceptable data-residency region, and DPA coverage.
- **Strict Data Minimization:** Strip direct PII (`email`, `user_id`, `display_name`, `original_filename`, IP, session metadata) before constructing LLM prompts; send only required topic text, selected `document_sections`, and preference enums. Record versioned user consent/notice acknowledgment (`NFR-PRIV-05`) before sending content to external AI providers.
- **Telemetry without sensitive content leakage:** `agent_runs` logs token counts, model ID, latency, cost, and non-secret summary — never full system prompts, raw document bodies, or user secrets.
- **Limitation:** No probabilistic LLM guarantees 100% immunity to novel/indirect/encoded prompt injection, nor does automated validation guarantee factual correctness. Risk is bounded by removing tools, secrets, and write privileges from agents.

### 5.2 Least-Privilege Background Worker Security
- **Scoped Credentials & DB Role Separation:** Background workers must run without OAuth client secrets, email/OTP-pepper secrets, or admin privileges. Use least-privilege DB access restricted to job execution tables (`workflow_jobs`, `lessons`, `documents`, `document_sections`, `personalized_versions`, `agent_runs`, `validation_results`, `feedback`, and read-only `learner_profiles`); **no write access** to `users`, `auth_accounts`, `sessions`, `email_otp_challenges`, or `learner_profiles`, and no `UPDATE`/`DELETE` on `auth_audit_logs`.
- **Parser vs. AI Worker Separation:** Document extraction subprocesses hold **zero** DB, LLM, or storage-write credentials; LLM workers receive scoped object-storage read-only access (when needed) and LLM API credentials only.
- **Lease & Cancellation Safety:** Verify `owner_user_id`, `cancel_requested_at IS NULL`, and compare-and-swap `lease_token` before executing side effects and before final commit so stale/zombie workers cannot overwrite state.
- **No Dynamic Execution & Safe Logging:** Never execute code/shell commands from job payloads or extracted content; log only structured safe error codes and job/workflow IDs (never raw document text or prompts).

---

## 6. Secret Management & Incident Response

- Local development uses `.env` (strictly git-ignored). Only `.env.example` with dummy placeholders is committed.
- Production uses the hosting platform's managed secret store (never committed files or CI plain-text logs).

| Incident Scenario | Immediate Containment & Remediation Playbook |
| --- | --- |
| **Secret / Credential Exposure** | 1. Stop using credential immediately. 2. Revoke/rotate at provider (incl. `hmac_key_id` key-ring if OTP pepper affected). 3. Inspect git history, CI logs, and artifacts for scope. 4. Remove from accessible locations (history rewrite only with human approval). 5. Audit access logs for unauthorized use. |
| **Account Compromise** | 1. Revoke all active sessions for the user immediately. 2. Suspend account if abuse is active; invalidate active OTP challenges. 3. Audit linked `auth_accounts` and recent `auth_audit_logs` (logins, links, status changes). 4. Require re-verification / approved recovery before reactivation and notify the user. |
| **Unauthorized Access / IDOR / Cross-User Exposure** | 1. Disable or gate the affected endpoint immediately. 2. Preserve request IDs and `auth_audit_logs` to determine impacted user IDs/resources. 3. Rotate keys if credential-related; execute privacy notification obligations. 4. Patch ownership predicate / DB FK and add regression test to IDOR matrix before re-enabling. |
| **Vulnerable Dependencies** | 1. Triage CVE severity, reachability, and exploitability (`pip-audit`/`npm audit`/Dependabot). 2. Patch/upgrade on a reviewed PR (or apply compensating WAF/config control). 3. Never suppress CI findings to force green; document any temporary accepted risk with owner and expiry in `docs/security/RISK_ACCEPTANCE.md`. 4. Re-scan and run regression tests. |
| **AI Data Leakage / Prompt-Injection Incident** | 1. Disable affected agent route, model, or prompt template immediately. 2. Capture redacted evidence (avoid duplicating leaked PII into tickets/logs). 3. Determine blast radius (single output, logs, telemetry, cross-user cache, or external provider). 4. Rotate canary/API keys if exposed; tighten deterministic validation/sanitization and add the payload to the adversarial regression corpus (`TEST_STRATEGY.md` §3.3). |

---

## 7. Security Scanning & CI Enforcement

| Control | Tool Candidate | Blocking Gate |
| --- | --- | --- |
| Secret scanning | `gitleaks` (or GitHub secret scanning) | Fail PR on detected secret |
| Python dependency audit | `pip-audit` (with committed lockfile) | Fail on unreviewed Critical/High |
| JS dependency audit | `npm audit` / lockfile scan | Fail on unreviewed Critical/High |
| Python SAST | `ruff` + `bandit` (and/or `semgrep`) | Fail on High severity findings |
| Frontend static/XSS checks | `eslint` + TypeScript strict mode | Fail on errors |
| Automated dependency PRs | GitHub `dependabot.yml` | Weekly grouped review (human-approved) |

*Rule:* Never suppress a security finding simply to make CI pass. Any accepted risk must be documented in `docs/security/RISK_ACCEPTANCE.md` with justification, owner, mitigation, and expiry date.
