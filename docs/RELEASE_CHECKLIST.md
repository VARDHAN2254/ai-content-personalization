# Final Release Checklist
## Multi-Agent AI Content Personalization Engine

> [!IMPORTANT]
> Automated CI checks passing does **NOT** authorize production go-live. All pending vendor decisions and manual/live verification drills below must be signed off by the Project Owner before deploying to production.

---

## 1. Completed Automated Gates (Verified on `main` @ `5e66deb`)

- [x] **Phase 1–7 Docs & Contracts:** OpenAPI 3.1 (`contracts/openapi.yaml`) + 6 Agent JSON Schemas (`contracts/agent-schemas/*.json`) validated (`TEST-CONTRACT-01`).
- [x] **Backend Static & Security Checks:** `ruff`, `mypy --strict` (79 files, 0 errors), `bandit` (0 issues, 2 targeted `# nosec B404/B603` on isolated subprocess), `pip-audit` (0 CVEs).
- [x] **Database Migrations:** Single Alembic head (`0001` -> `0002`), `upgrade head -> downgrade base -> upgrade head` verified against ephemeral `postgres:16`.
- [x] **Backend Test Suite:** `65/65` pytest tests passing on Ubuntu CI (auth/OTP/OIDC/CSRF/RBAC, `TEST-JOB-01` durable job runner, Mode A, Mode B malicious upload corpus & subprocess sandbox, Workflow B non-mutation & failure isolation, deterministic diff, full IDOR matrix, adversarial prompt-injection corpus, contract compatibility, offline Golden-Set eval). Measured coverage: **`74%`** across `app/auth`, `app/document_processing`, `app/agents`, `app/workflows`.
- [x] **Frontend Checks:** ESLint (0 errors/warnings), TypeScript strict (`tsc --noEmit`), Vitest (`6` files, `15` tests), production `vite build`, `npm audit --audit-level=high` (`0` vulnerabilities).
- [x] **Playwright E2E & Automated A11y:** Smoke test + full journey (Login -> Dashboard -> Documents -> Lesson Detail + Diff Viewer -> Feedback Accept -> Mark Complete + zero `localStorage`) with `@axe-core/playwright` WCAG 2 AA (`0` critical/serious violations).
- [x] **Secret Scanning:** `gitleaks` CI check + staged diff scans (`0` secrets committed).
- [x] **Packaging & Runbooks (Phase 8):** Multi-stage non-root Dockerfiles, unprivileged nginx config with security headers, local `docker-compose.yml`, deployment/rollback/monitoring runbooks, User Guide, and Risk Acceptance register.

---

## 2. Pending Pre-Production / Human Sign-Off Gates (Not Yet Executed)

- [ ] **`DEC-02` Live LLM Provider (Staging Pick Recorded — Live Verification Pending):** Staging approved: **Google Gemini API (AI Studio free tier, no card, hard HTTP `429` cap)**. Opt-in `GeminiLLMClient` implemented behind `LLMClient` (`LLM_PROVIDER=gemini`); `MockLLMClient` remains the offline default. **Pending:** verify zero-retention DPA, run live smoke/eval against current non-deprecated Flash/Flash-Lite models, set production cost caps, and inject `GEMINI_API_KEY` via managed secret store.
- [ ] **`DEC-04` Cloud Object Storage (Staging Pick Recorded — Provisioning Pending):** Staging approved: **Neon Object Storage** (5 GB included on Neon Free, no card, S3-compatible, private buckets, path-style + SigV4; regions `aws-us-east-2`, `aws-us-east-1`, `aws-eu-central-1`, `aws-ap-southeast-1`; Backblaze B2 noted as 10 GB no-card fallback). Opt-in `S3ObjectStorageAdapter` implemented (`OBJECT_STORAGE_PROVIDER=s3`). **Pending:** provision private bucket (block public ACLs), configure lifecycle rules, and verify `24h` deletion SLA.
- [ ] **`DEC-05` Transactional Email Provider (Staging Pick Recorded — Domain Verification Pending):** Staging approved: **Resend** (3,000 emails/mo, 100/day free, no card; Brevo noted as SMTP fallback). Opt-in `ResendEmailSender` implemented (`EMAIL_PROVIDER=resend`). **Pending:** verify custom domain SPF/DKIM/DMARC records for arbitrary recipient OTP delivery and live deliverability (staging/prod forbid `EMAIL_PROVIDER=memory`/`stub`).
- [ ] **`DEC-08` Languages & Live Evaluation Thresholds:** Run dual human-reviewed Golden-Set evaluation against the live LLM provider (difficulty alignment, style fidelity, factual grounding).
- [ ] **`DEC-10` Legal / Retention / DPA Sign-Off:** Approve retention schedule and backup purge policy.
- [ ] **`DEC-14` Hosting & Proxy Topology (Staging Pick Recorded — Deployment Verification Pending):** Staging approved: **Render Free Web Service** (FastAPI API from `backend/Dockerfile`, background `workflow_jobs` runner inside API process for staging) **+ Render Static Site** (frontend SPA) **+ Neon Postgres**. **Pending:** confirm HTTPS domain, same-parent-domain or `/api` proxy for HTTP-only `SameSite` cookies, exact `TRUSTED_PROXY_CIDRS`, and production rollout topology.
- [ ] **Production Parser Container Isolation:** Deploy untrusted PDF/DOCX extraction inside a dedicated unprivileged container / network namespace (no outbound egress, read-only root FS).
- [ ] **Manual Keyboard & Screen-Reader Audit:** Perform live NVDA/VoiceOver walkthrough across Login, Dashboard, Documents, `DiffViewer`, and `FeedbackPanel`.
- [ ] **Live Red-Team Prompt-Injection Check:** Re-run adversarial corpus against the live LLM selected under `DEC-02`.
- [ ] **Staging Backup/Restore & Tombstone Replay Drill:** Execute procedure in [ROLLBACK_AND_RECOVERY.md](./operations/ROLLBACK_AND_RECOVERY.md) and attach evidence.
- [ ] **Secret Rotation Drill:** Rotate `OTP_ACTIVE_HMAC_KEY_ID` (`k1` -> `k2`) on staging and verify zero-downtime rollover.
- [ ] **Dependency Watch (`May 31, 2027`):** Review `meteorjson==3.13.0` maintenance status & `langgraph-sdk` upgrade path.
- [ ] **Final Go-Live Approval:** Explicit human Project Owner sign-off before opening traffic on production.
