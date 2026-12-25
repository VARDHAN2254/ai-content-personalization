# Security Requirements & Threat Model
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Owner | Agent 4 (QA, Security & DevOps) + Human Approval |
| Status | Awaiting Human Approval |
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
| `TH-02` OTP Brute-Force / Enumeration / Replay | Spoofing / Info Disclosure | Automated guessing of 6-digit OTPs or probing valid emails | CSPRNG OTP, HMAC-SHA256 hash, 10m TTL, max 5 attempts, strict IP+email rate limit, generic `202` response, single-use consumption | OTP security suite |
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

## 3. Authentication & Session Security Controls

- Use maintained OIDC library (`Authlib` if `DEC-03` Option A approved) with Authorization Code + PKCE, cryptographic `state`, and `nonce`.
- Session tokens: 256 bits entropy (`secrets.token_urlsafe(32)`), stored strictly as SHA-256 hex digest in `sessions.token_hash`.
- Session expiration defaults (proposed): idle timeout `24 hours`, absolute lifetime `7 days` (re-verify for sensitive actions).
- Immediate revocation on logout, passwordless recovery/reset, or admin suspension.
- Never trust `X-Forwarded-For` blindly unless behind a configured trusted reverse proxy.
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
4. Verify actual format:
   - **PDF:** Magic bytes `%PDF-` + safe open via PyMuPDF; reject encrypted/password-protected PDFs and enforce max page count (`50`).
   - **DOCX:** ZIP header + valid OpenXML structure (`word/document.xml`) without macro parts (`vbaProject.bin`); enforce max uncompressed entry size and total decompression ratio to prevent zip bombs.
   - **TXT:** Strict UTF-8 decoding (or controlled safe fallback) and reject null bytes / binary signatures.
5. Discard original path components; keep sanitized display name only (max 255 chars). Generate opaque `storage_key = docs/<user_uuid>/<doc_uuid>.<ext>`.
6. Store in private bucket (`Block Public Access`), encrypted at rest. Never serve uploaded files directly inline from API origin without `Content-Disposition: attachment` and `nosniff`.
7. Wrap extracted text as untrusted input in all AI steps.

---

## 5. AI Security Controls

- **Zero privileged tool access** for all 5 agents.
- **No secrets or cross-user records** ever injected into LLM prompts.
- **Explicit instruction/data separation** (`system` vs delimited untrusted `user` data).
- **Schema-enforced structured outputs** with safe rejection on malformed output.
- **Deterministic post-checks** for length, objective coverage, source index integrity, HTML/script tags, and prompt-canary leakage.
- **Human-in-the-loop** for preference mutations recommended by the Feedback Agent (`pending_review` → explicit user `accept`/`dismiss`).
- **Telemetry without sensitive content leakage:** `agent_runs` logs token counts, model ID, latency, cost, and non-secret summary — never full system prompts or user secrets.

---

## 6. Secret Management & Incident Response

- Local development uses `.env` (strictly git-ignored). Only `.env.example` with dummy placeholders is committed.
- Production uses the hosting platform's managed secret store (never committed files or CI plain-text logs).
- **If a secret is accidentally exposed:**
  1. Immediately stop using the credential.
  2. Revoke or rotate it at the provider.
  3. Investigate git history, artifacts, and CI logs for exposure scope.
  4. Remove it from accessible locations (history rewrite only with explicit human approval).
  5. Review access/audit logs for unauthorized usage.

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
