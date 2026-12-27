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

- [ ] **`DEC-02` Live LLM Provider:** Select provider, verify zero-retention DPA, set cost caps, implement adapter behind `LLMClient`, and inject `AI_API_KEY` via managed secret store.
- [ ] **`DEC-04` Cloud Object Storage:** Provision private S3-compatible bucket (block public ACLs), implement S3 adapter behind `ObjectStorageAdapter`, configure lifecycle rules, and verify `24h` deletion SLA.
- [ ] **`DEC-05` Transactional Email Provider:** Select provider for Email OTP delivery and verify SPF/DKIM/DMARC deliverability (staging/prod forbid `EMAIL_PROVIDER=memory`).
- [ ] **`DEC-08` Languages & Live Evaluation Thresholds:** Run dual human-reviewed Golden-Set evaluation against the live LLM provider (difficulty alignment, style fidelity, factual grounding).
- [ ] **`DEC-10` Legal / Retention / DPA Sign-Off:** Approve retention schedule and backup purge policy.
- [ ] **`DEC-14` Hosting & Proxy Topology:** Confirm HTTPS domain, same-origin `/api/v1` proxy, and exact `TRUSTED_PROXY_CIDRS`.
- [ ] **Production Parser Container Isolation:** Deploy untrusted PDF/DOCX extraction inside a dedicated unprivileged container / network namespace (no outbound egress, read-only root FS).
- [ ] **Manual Keyboard & Screen-Reader Audit:** Perform live NVDA/VoiceOver walkthrough across Login, Dashboard, Documents, `DiffViewer`, and `FeedbackPanel`.
- [ ] **Live Red-Team Prompt-Injection Check:** Re-run adversarial corpus against the live LLM selected under `DEC-02`.
- [ ] **Staging Backup/Restore & Tombstone Replay Drill:** Execute procedure in [ROLLBACK_AND_RECOVERY.md](./operations/ROLLBACK_AND_RECOVERY.md) and attach evidence.
- [ ] **Secret Rotation Drill:** Rotate `OTP_ACTIVE_HMAC_KEY_ID` (`k1` -> `k2`) on staging and verify zero-downtime rollover.
- [ ] **Dependency Watch (`May 31, 2027`):** Review `meteorjson==3.13.0` maintenance status & `langgraph-sdk` upgrade path.
- [ ] **Final Go-Live Approval:** Explicit human Project Owner sign-off before opening traffic on production.
