# Risk Acceptance & Phase 7 QA Traceability Register
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0 |
| Review Phase | Phase 7 — Security & Quality Assurance |
| Approval Status | **Pending Human Review** (do not deploy to production until signed off) |

---

## 1. Open Decisions & Residual Risks

| ID | Topic | Status | Owner | Mitigation / Target Trigger |
| --- | --- | --- | --- | --- |
| `DEC-02` | Live LLM provider selection, DPA/zero-retention, and cost cap | **Staging Pick Approved / Live Check Pending** | Project Owner | Staging pick: Google Gemini API (AI Studio free tier). Opt-in `GeminiLLMClient` behind `LLMClient` (`LLM_PROVIDER=gemini`); `MockLLMClient` remains the offline default. DPA & live eval pending. |
| `DEC-04` | Production private S3-compatible object storage & lifecycle IAM | **Staging Pick Approved / Provisioning Pending** | DevOps / Owner | Staging pick: Neon Object Storage (S3-compatible, private buckets, path-style + SigV4; Backblaze B2 fallback). Opt-in `S3ObjectStorageAdapter` (`OBJECT_STORAGE_PROVIDER=s3`); `LocalObjectStorageAdapter` remains offline default. |
| `DEC-05` | Production transactional email provider for OTP | **Staging Pick Approved / Domain Check Pending** | Backend / Owner | Staging pick: Resend (Brevo SMTP fallback). Opt-in `ResendEmailSender` (`EMAIL_PROVIDER=resend`); `MailpitEmailSender`/`InMemoryEmailSender` remain offline defaults. Staging/prod forbid `EMAIL_PROVIDER=memory`/`stub`. |
| `DEC-08` | Supported language list expansion & Golden-Set qualitative thresholds | **Pending** | AI Lead / Owner | Offline deterministic Golden-Set runner implemented (`backend/scripts/eval_golden_set.py`). Qualitative human dual-review scores are **not fabricated** and remain gated on `DEC-02`. |
| `DEC-10` | Data retention windows, backup purge replay, and legal/DPA sign-off | **Pending** | Legal / Owner | Soft-delete + binary purge + section deletion implemented (`DELETE /documents/{id}`). Legal review and backup-restore tombstone replay drill required in Phase 8. |
| `DEC-14` | Hosting topology, TLS termination, trusted-proxy CIDRs & cookie domain | **Staging Pick Approved / Deploy Check Pending** | DevOps / Owner | Staging pick: Render Free Web Service + Render Static Site + Neon Postgres. `__Host-` prefix (`Path=/`, `Secure`, `HttpOnly`, `SameSite=Lax`, no `Domain`) enforced in staging/production settings validation. Confirm proxy CIDRs and `/api` proxy on staging. |
| `DEP-METEOR-01` | `meteorjson==3.13.0` (transitive dependency of `langgraph-sdk`) | **Monitoring** | QA / Security | Trail of Bits `orjson` fork verified legitimate with `0` CVEs in `pip-audit`. **Review/migration trigger: May 31, 2027** (check upstream maintenance & `langgraph-sdk` upgrade path). |
| `SEC-SANDBOX-01` | Document-parser OS isolation depth | **Accepted for Dev/CI** | Security / DevOps | Subprocess parser enforces `shell=False`, scrubbed env (no DB/API secrets), outbound socket monkeypatch, `15s` timeout, and Unix `RLIMIT_CPU`/`RLIMIT_AS`. For production hardening, run the parser worker inside a separate unprivileged container / network namespace (no outbound egress, read-only root FS). |
| `ENV-WIN-01` | Local Windows Application Control blocks unsigned `.pyd` DLLs (`mypy`, `meteorjson`) | **Accepted (Local Only)** | QA / DevOps | Never bypassed. Authoritative `mypy --strict`, Alembic `postgres:16`, full `pytest`, coverage, and `pip-audit` gates execute on Ubuntu Linux GitHub Actions CI. |
| `UX-ADMIN-01` | Admin UI views | **Deferred / API-Only** | Frontend / Owner | Least-privilege metadata-only `/admin/*` APIs are implemented and RBAC/audit tested (`403` learners, `409` self/last-admin protection). Dedicated Admin dashboard UI can be added if requested. |
| `QA-COV-01` | Tracked backend module coverage (`74%` on CI #30 vs. `≥80%` target) | **Tracking** | QA / Backend | Real Ubuntu CI #30 measured `74%` across `app/auth`, `app/document_processing`, `app/agents`, and `app/workflows` (note: subprocess `parser_worker.py` executes in a child Python process and is excluded from parent-process line coverage; remaining branches are mainly live Google OIDC network paths in `app/auth/oidc.py` and SMTP in `MailpitEmailSender`). Track high-value branch tests before production go-live rather than padding coverage artificially. |

---

## 2. Pre-Production Manual & Human-Reviewed Gates (Not Yet Executed)

The following gates **cannot** be satisfied by offline CI automation and **must NOT be claimed passed** until executed with evidence:

1. **Manual Keyboard & Screen-Reader Accessibility Audit:** Test Login, Dashboard, Documents upload, Lesson Detail, `DiffViewer`, and `FeedbackPanel` with real keyboard navigation and NVDA/VoiceOver (supplements automated `@axe-core/playwright` WCAG 2.0 A/AA checks).
2. **Live LLM Golden-Set Dual-Review (`DEC-02` / `DEC-08`):** After selecting a live LLM provider, evaluate qualitative difficulty alignment, explanation style fidelity, and factual grounding on a human-reviewed dataset.
3. **Production Red-Team Prompt-Injection Review:** Repeat adversarial corpus against the live model and review false-negative rates.
4. **Staging Backup-Restore & Tombstone Replay Drill (Phase 8):** Restore a Neon branch snapshot and verify deleted document/account tombstones are re-applied.
5. **Secret Rotation Drill (Phase 8):** Rotate `OTP_ACTIVE_HMAC_KEY_ID` (`k1` -> `k2`) and verify retiring-key validation window + revocation.
6. **Object Storage Deletion SLA Verification (Phase 8):** Confirm cloud bucket purge completes within `24h` after `DELETE /api/v1/documents/{id}`.

---

## 3. Verification Classification Matrix

| Area | Automated Check | Manual / Human-Reviewed Gate |
| --- | --- | --- |
| Contracts (`TEST-CONTRACT-01`) | `backend/tests/integration/test_contract_compatibility.py` (OpenAPI routes, 6 Agent JSON schemas, DB enums, error envelopes) | Human approval before any breaking API/schema change |
| Auth, Sessions, OTP & RBAC | `backend/tests/unit/test_auth_security_helpers.py` + `backend/tests/security/test_auth_and_rbac.py` (Postgres 16) | Staging TLS / HSTS / trusted-proxy verification |
| Durable Jobs (`TEST-JOB-01`) | `backend/tests/integration/test_job_runner_and_mode_a.py` (Postgres 16) | Production worker monitoring alert tuning |
| Document Upload & Sandbox | `backend/tests/unit/test_document_validation_and_parser.py` + `backend/tests/integration/test_documents_and_mode_b.py` | Container/seccomp egress isolation review on prod |
| AI Safety & Prompt Injection | `backend/tests/unit/test_ai_safety_and_agents.py` + `backend/tests/security/test_adversarial_regression.py` | Live-model red-team review post-`DEC-02` |
| Golden-Set Evaluation | `backend/scripts/eval_golden_set.py` + `backend/tests/ai/test_golden_set_eval.py` (deterministic offline checks) | Dual human rubric scoring post-`DEC-02` |
| Feedback & Diff Viewer | `backend/tests/integration/test_feedback_and_diff.py` + `frontend/tests/unit/FeedbackAndDiff.test.tsx` | Manual screen-reader & keyboard walkthrough |
| E2E & Accessibility | `frontend/tests/e2e/smoke.spec.ts` + `frontend/tests/e2e/full-journey-and-a11y.spec.ts` (`@axe-core/playwright`) | Manual WCAG 2.1 AA audit on live staging |
| SAST, Secrets & Dependencies | `ruff`, `mypy --strict`, `bandit`, `pip-audit`, `npm audit`, `gitleaks` (Ubuntu CI) | Periodic human review of `RISK_ACCEPTANCE.md` & Dependabot PRs |
