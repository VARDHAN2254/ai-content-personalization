# Monitoring, Alerting & Maintenance Guide
## Multi-Agent AI Content Personalization Engine

---

## 1. Health & Readiness Probes

| Endpoint | Auth | Purpose | Failure Behavior |
| --- | --- | --- | --- |
| `GET /api/v1/health/live` | Public | Liveness probe (process responsive) | `5xx` / timeout -> restart container |
| `GET /api/v1/health/ready` | Public | Readiness probe (`SELECT 1` DB check; no secrets/hostnames) | `503` -> remove instance from load balancer |
| `GET /api/v1/admin/health` | Admin (`403` learners) | Operational summary + `workflow_jobs` queue/failure/recovery metrics | Page on persistent `unavailable` / `degraded` |

---

## 2. Structured JSON Logging Contract (Secret-Free)

Backend logs emit single-line structured JSON with correlation IDs:
- `timestamp`, `level`, `logger`, `message`
- `request_id` (echoed via `X-Request-ID` header)
- **Never log:** raw session tokens, CSRF tokens, live OTP codes, `Authorization`/`Cookie` headers, `DATABASE_URL`, OAuth secrets, raw API keys, or uploaded document contents.

---

## 3. Recommended Alert Thresholds

| Signal | Source | Warning Threshold | Critical Threshold | Runbook Action |
| --- | --- | --- | --- | --- |
| Auth / OTP failures & rate limits | `auth_audit_logs` (`outcome='denied'` / `auth.otp.verify_failed`) | > 20 / 5 min per IP or sudden 5× baseline | > 100 / 5 min | Inspect IP distribution & rule out credential/OTP stuffing |
| Queued `workflow_jobs` lag | `workflow_jobs` (`status IN ('queued','retry_scheduled')`) | Oldest queued job > 2 min | Oldest queued job > 10 min | Scale/restart worker replicas; check provider outage |
| Stale lease recoveries | `GET /api/v1/admin/health` (`stale_recovered_24h`) | > 5 / 24h | > 20 / 24h | Check worker OOMs, CPU throttling, or DB disconnects |
| Workflow failure rate | `workflow_jobs` (`status IN ('failed','timed_out')`) | > 5% / 1h | > 15% / 1h | Inspect `error_code` (`VALIDATION_FAILED`, `AI_PROVIDER_ERROR`, `WORKER_LEASE_EXPIRED`) |
| LLM latency / cost budget | `agent_runs` (`latency_ms`, `estimated_cost_usd`) | p95 > 25s or daily spend > 70% cap | p95 > 40s or daily spend > 90% cap | Review token usage via `GET /api/v1/admin/ai-usage`; enforce quota/circuit breaker |
| Document parser timeouts | `workflow_jobs` (`error_code='EXTRACTION_TIMEOUT'`) | > 3 / 1h | > 10 / 1h | Inspect malicious/corrupt uploads (never disable sandbox limits) |
| Pending document purge backlog | `documents` (`deleted_at < now() - 24h AND storage_purged_at IS NULL`) | Any row > 12h old | Any row > 24h old | Check object storage IAM & purge job health |

---

## 4. Scheduled Maintenance & Dependency Review Reminders

- **`meteorjson==3.13.0` Review Trigger — May 31, 2027:** Transitive dependency of `langgraph-sdk` (Trail of Bits `orjson` fork). Re-verify upstream maintenance status, CVEs via `pip-audit`, and `langgraph-sdk` upgrade path before **May 31, 2027**.
- **Weekly CI Schedule:** `.github/workflows/ci.yml` runs every Monday at `06:00 UTC` covering `pip-audit`, `npm audit`, `gitleaks`, `bandit`, `mypy`, and full tests.
- **Dependabot PRs:** Review dependency updates individually; never blindly merge major upgrades without passing CI.
- **Quarterly Security Review:** Re-audit `docs/security/RISK_ACCEPTANCE.md`, rotate staging/prod secrets on schedule, and verify least-privilege DB & storage IAM policies.
