# Rollback, Recovery & Incident Response Runbook
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Scope | App rollback, Alembic safety, Neon PITR restore drill, object purge SLA, secret rotation |
| Status | Procedure documented; live staging drills **pending Phase 8 execution** |

---

## 1. Application Rollback

1. Redeploy the previous immutable container image digest for `backend` and `frontend`.
2. Confirm `GET /api/v1/health/live` and `GET /api/v1/health/ready` return `200`.
3. Inspect structured logs and `GET /api/v1/admin/health` (`workflow_failures_24h`, `queued_jobs`, `stale_recovered_24h`).
4. If the issue involves an active queue loop or bad worker build, pause worker replicas cleanly; in-flight leases expire after `150s` and are safely swept with `WORKER_LEASE_EXPIRED` via `sweep_expired_leases()`.

---

## 2. Database Migration Rollback Notes

- Prefer **expand-and-contract** forward-compatible migrations over destructive rollbacks in production.
- Single-head verification (`alembic heads`) and full `upgrade head -> downgrade base -> upgrade head` are verified on ephemeral `postgres:16` in CI.
- **Never** run `alembic downgrade` against production without:
  1. Explicit human owner approval.
  2. A verified Neon snapshot/branch backup taken immediately beforehand.
  3. Confirming no live data would be permanently dropped.

---

## 3. Neon PostgreSQL Backup / PITR Restoration Drill (Pending Live Execution)

1. Select a target recovery timestamp or pre-release Neon branch snapshot.
2. Restore into an **isolated staging/recovery branch** (never overwrite production directly).
3. Run `alembic current` and verify schema integrity + row counts on core tables (`users`, `lessons`, `personalized_versions`, `workflow_jobs`, `auth_audit_logs`).
4. **Tombstone replay:** Re-apply any document deletion (`deleted_at IS NOT NULL`) or account deletion tombstones recorded after the snapshot timestamp so purged user data is not silently resurrected.
5. Verify derived `object_storage` deletion SLA (next section) against restored rows.
6. Record drill date, recovery time (RTO), data loss window (RPO), and operator sign-off in an ops ticket.

---

## 4. `24h` Object-Storage Deletion SLA Verification (Pending `DEC-04`)

When `DELETE /api/v1/documents/{document_id}` executes:
- Soft-delete sets `documents.deleted_at` & `status='deleted'` immediately.
- Active `document_extraction` jobs are cancelled.
- `document_sections` rows are deleted immediately.
- Binary object is purged via `ObjectStorageAdapter.delete_object()` and `documents.storage_purged_at` is timestamped.
- Existing derived lessons retain their immutable `baseline_content` snapshot with `document_id = NULL` and `source_document_deleted_at` set.

**Scheduled audit query:**
```sql
SELECT id, deleted_at, storage_purged_at
FROM documents
WHERE deleted_at IS NOT NULL
  AND storage_purged_at IS NULL
  AND deleted_at < now() - interval '24 hours';
```
Target count: **`0` rows**.

---

## 5. Secret Rotation & Incident Response

### Zero-Downtime OTP HMAC Key Rotation (`otp_k1` -> `otp_k2`)
1. Generate a new 64-hex CSPRNG pepper in your secret manager.
2. Add the new key to `OTP_HMAC_KEYS_JSON` **while retaining the previous key**: `{"otp_k1":"<old>","otp_k2":"<new>"}`.
3. Update `OTP_ACTIVE_HMAC_KEY_ID=otp_k2` and perform a rolling restart.
4. New OTP challenges are signed with `otp_k2`; active challenges issued under `otp_k1` remain verifiable until their 10-minute TTL expires.
5. Remove `otp_k1` after `>= 1` hour (well past max OTP TTL) and redeploy.

### Incident Severity Matrix
| Severity | Example | Target Initial Response | Immediate Action |
| --- | --- | --- | --- |
| **SEV-1 (Critical)** | Committed/leaked DB password, OAuth secret, or cross-user data leak | Immediate | Revoke/rotate credential immediately, freeze affected sessions (`UPDATE sessions SET revoked_at = now()`), notify owner, preserve `auth_audit_logs` |
| **SEV-2 (High)** | Sustained auth/OTP spike, parser DoS, or AI data-leakage alert | < 30 min | Throttle/block abusive IP ranges, pause affected worker pool, inspect sanitized audit/validation logs |
| **SEV-3 (Medium)** | Elevated `WORKER_LEASE_EXPIRED`, degraded provider latency, or High CVE in dependency | Same business day | Triage root cause, open fix/Dependabot PR, record interim mitigation in [RISK_ACCEPTANCE.md](../security/RISK_ACCEPTANCE.md) |

> [!CAUTION]
> Deleting a committed secret from Git **never** makes it safe again. Always stop using, revoke, and rotate the exposed credential immediately, then review access logs.
