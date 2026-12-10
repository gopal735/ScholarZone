# Audit Table Retention Policies

This document defines retention policies for audit tables in the ScholarZone database.

## Table Retention Policies

| Table | Retention Period | Policy | Rationale |
|-------|------------------|--------|-----------|
| `scholarship_image_audit` | **Permanent** | Never delete | Immutable audit trail for image changes; required for compliance and forensic analysis |
| `maintenance_runs` | **90 days** | Delete runs older than 90 days | Operational history for debugging; 90 days covers quarterly review cycles |
| `scholarship_verification_history` | **Permanent** | Never delete | Complete verification audit trail; regulatory and trust requirements |
| `source_health` | **1 year** | Keep 1 year of health checks | Trend analysis for source reliability; older data less relevant |
| `scholarship_review` | **Permanent** | Never delete | Quarantine/approval decisions must be permanently traceable |

## Implementation

### Automated Cleanup (Retention Engine)

The `retention_engine.py` should be extended with policies for these tables:

```python
# In backend/app/services/retention_engine.py

RETENTION_POLICIES = {
    "maintenance_runs": RetentionPolicy(
        table="maintenance_runs",
        age_threshold=timedelta(days=90),
        condition="status IN ('completed', 'failed')",
        action="delete",
    ),
    "source_health": RetentionPolicy(
        table="source_health",
        age_threshold=timedelta(days=365),
        action="delete",
    ),
    # scholarship_image_audit - NO POLICY (permanent)
    # scholarship_verification_history - NO POLICY (permanent)
    # scholarship_review - NO POLICY (permanent)
}
```

### Manual Cleanup Procedure

For tables with permanent retention, no automated cleanup runs. Manual intervention requires:

1. **Explicit approval** from data owner
2. **Before/after manifest** generated
3. **Backup** taken before deletion
4. **Audit log entry** recording the deletion

### Monitoring

The daily maintenance freshness check should also verify:
- `maintenance_runs` table has recent entries (not all cleaned up)
- Permanent tables are growing as expected (no accidental truncation)

## Compliance Notes

- **GDPR**: Audit tables contain minimal personal data (user_ids, IP addresses in image_audit). Retention is justified by legitimate interest (security, audit).
- **Data minimization**: `client_addr` in `scholarship_image_audit` could be hashed after 30 days if needed.
- **Right to erasure**: User data in audit tables is indirect (FK to users). If user is deleted, audit rows remain but are de-identified.

## Emergency Procedures

If audit table growth threatens database capacity:

1. **Alert** at 80% capacity
2. **Analyze** growth rate (should be ~100-500 rows/day for image_audit)
3. **Archive** to cold storage (pg_dump partition) if needed
4. **Never** truncate without explicit approval and manifest

## Verification

The `test_backup_restore_roundtrip.py` test verifies that audit tables are included in backups and can be restored.

```bash
# Verify audit tables in backup
pg_restore --list backup.dump | grep -E "image_audit|verification_history|maintenance_runs"
```
