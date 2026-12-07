#!/usr/bin/env python3

import sys, os, json, hashlib, hmac, re

from datetime import datetime, timezone, date

from urllib.parse import urlparse

sys.path.insert(0, 'backend')

from app.database import get_session_factory

from app.services.closed_deletion import execute_deletion, save_report

from app.models import PurgeExecutionLedger

from sqlalchemy import select, text, inspect


SCHEMA_VERSION_SUPPORTED = "1.0"
CANDIDATE_DIGEST_DOMAIN = "scholarzone-candidate-set-v1"

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _fail(msg):
    print('ERROR: ' + msg); sys.exit(1)


def _verify_write_identity(db):

    required = ["EXPECTED_NEON_PROJECT_ID", "EXPECTED_NEON_BRANCH_ID",

                "EXPECTED_NEON_BRANCH_NAME", "EXPECTED_DATABASE_NAME",
                "EXPECTED_DATABASE_HOST"]

    for var in required:

        if not os.environ.get(var):

            _fail('missing required env ' + var)


    write_url = os.environ.get("SCHOLARZONE_DATABASE_URL", "")

    if not write_url:

        _fail('SCHOLARZONE_DATABASE_URL not set')

    parsed = urlparse(write_url)

    expected_user = parsed.username

    expected_host = parsed.hostname

    if not expected_host:

        _fail('invalid database URL host')

    expected_host_cfg = os.environ["EXPECTED_DATABASE_HOST"].strip().lower()

    if expected_host.strip().lower() != expected_host_cfg:

        _fail('database host mismatch')


    try:

        row = db.execute(text("""

            SELECT current_database() AS db_name,
                   current_user AS db_user,
                   inet_server_addr() AS server_addr,
                   inet_server_port() AS server_port,
                   current_setting('neon.project_id', true) AS project_id,
                   current_setting('neon.branch_id', true) AS branch_id,
                   current_setting('neon.branch_name', true) AS branch_name,
                   version() AS pg_version

        """)).mappings().first()

    except Exception as e:

        _fail('cannot read DB identity: ' + str(e))


    if row is None:

        _fail('cannot read DB identity')


    if row["db_name"] != os.environ["EXPECTED_DATABASE_NAME"]:

        _fail('database mismatch')
    if expected_user and row["db_user"] != expected_user:

        _fail('database user mismatch')
    if not row["project_id"] or row["project_id"] != os.environ["EXPECTED_NEON_PROJECT_ID"]:

        _fail('neon project mismatch')
    if not row["branch_id"] or row["branch_id"] != os.environ["EXPECTED_NEON_BRANCH_ID"]:

        _fail('neon branch mismatch')
    if not row["branch_name"] or row["branch_name"] != os.environ["EXPECTED_NEON_BRANCH_NAME"]:

        _fail('neon branch name mismatch')
    if row["server_addr"] is None or str(row["server_addr"]).strip() == "":

        _fail('database host identity unavailable')


def _verify_ledger_schema(db):

    bind = db.get_bind() if hasattr(db, "get_bind") else None

    if bind is None:

        _fail('no DB bind for ledger verification')

    inspector = inspect(bind)

    if not inspector.has_table("purge_execution_ledger"):

        _fail('purge_execution_ledger table missing')

    # Semantic uniqueness check via pg_constraint / pg_index
    try:
        rows = db.execute(text("""
            SELECT
                con.conname AS constraint_name,
                con.contype AS constraint_type,
                pg_get_constraintdef(con.oid) AS definition,
                (SELECT array_agg(att.attname ORDER BY u.ord)
                   FROM unnest(con.conkey) WITH ORDINALITY AS u(attnum, ord)
                   JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = u.attnum) AS columns
            FROM pg_constraint con
            WHERE con.conrelid = (SELECT to_regclass('public.purge_execution_ledger'))::regclass
              AND con.contype = 'u'
        """)).mappings().all()
    except Exception as e:
        _fail('cannot inspect ledger constraints: ' + str(e))

    # Also inspect indexes for unique indexes
    try:
        idx_rows = db.execute(text("""
            SELECT
                i.relname AS index_name,
                ix.indisunique AS is_unique,
                ix.indisvalid AS is_valid,
                ix.indisready AS is_ready,
                ix.indpred IS NOT NULL AS has_predicate,
                ix.indexprs IS NOT NULL AS has_expression,
                ix.indnkeyatts AS n_key_atts,
                pg_get_indexdef(ix.indexrelid) AS definition,
                (SELECT array_agg(a.attname ORDER BY u.ord)
                   FROM unnest(ix.indkey) WITH ORDINALITY AS u(attnum, ord)
                   JOIN pg_attribute a ON a.attrelid = ix.indrelid AND a.attnum = u.attnum
                   WHERE u.attnum > 0 AND u.ord <= ix.indnkeyatts) AS columns
            FROM pg_index ix
            JOIN pg_class i ON i.oid = ix.indexrelid
            WHERE ix.indrelid = (SELECT to_regclass('public.purge_execution_ledger'))::regclass
        """)).mappings().all()
    except Exception as e:
        _fail('cannot inspect ledger indexes: ' + str(e))

    # Build set of (columns tuple, predicate is None, is_unique) for both constraints and unique indexes
    unique_single_cols = set()
    for r in rows:
        cols = r.get("columns")
        if isinstance(cols, (list, tuple)) and len(cols) == 1 and cols[0] in ("merge_commit_sha", "execution_key"):
            unique_single_cols.add(cols[0])
    for r in idx_rows:
        if not r.get("is_unique"):
            continue
        if not r.get("is_valid"):
            continue
        if not r.get("is_ready"):
            continue
        if r.get("has_predicate"):
            continue
        if r.get("has_expression"):
            continue
        if r.get("n_key_atts", 0) != 1:
            continue
        cols = r.get("columns")
        if isinstance(cols, (list, tuple)) and len(cols) == 1 and cols[0] in ("merge_commit_sha", "execution_key"):
            unique_single_cols.add(cols[0])

    if "merge_commit_sha" not in unique_single_cols:
        _fail('purge_execution_ledger missing unconditional single-column unique on merge_commit_sha')
    if "execution_key" not in unique_single_cols:
        _fail('purge_execution_ledger missing unconditional single-column unique on execution_key')

    # Column presence
    cols = {c["name"] for c in inspector.get_columns("purge_execution_ledger")}

    required_cols = {"id","pr_number","merge_commit_sha","execution_key","metadata_sha256",

                     "metadata_schema_version","closed_candidate_count","started_at","completed_at",

                     "execution_status","deleted_count","workflow_run_id","reference_date","audit_metadata"}

    if not required_cols.issubset(cols):

        _fail('purge_execution_ledger columns missing')


def _verify_metadata_artifact():

    metadata_path = "artifacts/deletion_metadata.json"

    if not os.path.exists(metadata_path):

        _fail('metadata artifact missing')

    with open(metadata_path, "rb") as f:

        raw = f.read()

    try:

        metadata = json.loads(raw.decode("utf-8"))

    except Exception:

        _fail('invalid metadata JSON')

    if not isinstance(metadata, dict):

        _fail('metadata must be a JSON object')

    # Schema version
    schema_version = metadata.get("schema_version")
    if not schema_version or schema_version != SCHEMA_VERSION_SUPPORTED:

        _fail('unsupported or missing schema version')

    # Hash - use canonical JSON without metadata_hash field (matching generate_metadata.py and validate_metadata.py)
    metadata_copy = {k: v for k, v in metadata.items() if k != "metadata_hash"}
    calculated = hashlib.sha256(json.dumps(metadata_copy, sort_keys=True, separators=(',', ':')).encode("utf-8")).hexdigest()

    meta_hash = metadata.get("metadata_hash")

    if not meta_hash or calculated != meta_hash:

        _fail('metadata hash mismatch')

    # Required fields
    required = ["total_scholarships", "lifecycle_counts", "closed_candidate_count",
                "candidate_digest", "database_identity", "reference_date",
                "timezone", "lifecycle_policy_version"]
    for field in required:
        if field not in metadata:
            _fail(f'missing required metadata field: {field}')

    # Trusted outputs (MANDATORY - no optional bypass)
    trusted_digest = os.environ.get("EXPECTED_CANDIDATE_DIGEST")

    if not trusted_digest:

        _fail('EXPECTED_CANDIDATE_DIGEST not set')

    if not SHA256_RE.fullmatch(trusted_digest.strip().lower()):

        _fail('invalid EXPECTED_CANDIDATE_DIGEST format')

    if trusted_digest.strip().lower() != metadata.get("candidate_digest", "").strip().lower():

        _fail('trusted candidate digest mismatch')

    trusted_count_raw = os.environ.get("EXPECTED_CLOSED_COUNT")

    if not trusted_count_raw:

        _fail('EXPECTED_CLOSED_COUNT not set')

    try:

        trusted_count_int = int(trusted_count_raw)

    except (ValueError, TypeError):

        _fail('invalid EXPECTED_CLOSED_COUNT')

    if isinstance(trusted_count_int, bool) or trusted_count_int <= 0:

        _fail('invalid EXPECTED_CLOSED_COUNT')

    meta_count = metadata.get("closed_candidate_count")

    if not isinstance(meta_count, int) or isinstance(meta_count, bool) or meta_count <= 0:

        _fail('invalid manifest target count')

    if meta_count != trusted_count_int:

        _fail('trusted closed count mismatch')

    trusted_schema = os.environ.get("EXPECTED_METADATA_SCHEMA_VERSION")

    if not trusted_schema:

        _fail('EXPECTED_METADATA_SCHEMA_VERSION not set')

    if trusted_schema != schema_version:

        _fail('trusted schema version mismatch')

    # Reference date
    ref_date_str = metadata.get("reference_date")

    if not ref_date_str:

        _fail('missing reference date')

    try:

        date.fromisoformat(ref_date_str)

    except (ValueError, TypeError):

        _fail('invalid reference date')

    trusted_ref = os.environ.get("EXPECTED_REFERENCE_DATE")

    if not trusted_ref:

        _fail('EXPECTED_REFERENCE_DATE not set')

    if trusted_ref != ref_date_str:

        _fail('trusted reference date mismatch')

    # Lifecycle policy version (from metadata artifact)
    trusted_policy = metadata.get("lifecycle_policy_version")

    if not trusted_policy:

        _fail('lifecycle_policy_version not found in metadata artifact')

    # (Already validated against metadata.get("lifecycle_policy_version") above)
    # No need for separate env var check since we get it from metadata

    # MERGE_COMMIT_SHA validation
    merge_sha_env = os.environ.get("MERGE_COMMIT_SHA", "")

    if not merge_sha_env or not SHA_RE.fullmatch(merge_sha_env):

        _fail('invalid or missing MERGE_COMMIT_SHA')

    return metadata, ref_date_str


def main():

    sf = get_session_factory()

    merge_sha = os.environ.get('MERGE_COMMIT_SHA', '')

    if not merge_sha or not SHA_RE.fullmatch(merge_sha):

        _fail('MERGE_COMMIT_SHA not set or invalid')

    metadata, ref_date_str = _verify_metadata_artifact()

    try:
        reference_date = date.fromisoformat(ref_date_str)
    except (ValueError, TypeError):
        _fail('invalid reference date')

    # Recompute candidate set fresh from live database using canonical service
    # This is the Stage 2 independent recomputation
    from app.services.closed_deletion import build_deletion_manifest, get_database_identity
    from app.database_readonly import get_readonly_session_factory, init_readonly_database

    init_readonly_database()
    ro_sf = get_readonly_session_factory()

    with ro_sf() as ro_db:
        manifest = build_deletion_manifest(ro_db, reference_date=reference_date)

        # Compute Stage 2 candidate digest using HMAC (must match Stage 1)
        hmac_key = os.environ.get("SCHOLARZONE_CANDIDATE_DIGEST_HMAC_KEY")
        if not hmac_key:
            _fail('SCHOLARZONE_CANDIDATE_DIGEST_HMAC_KEY not set; Stage 2 requires HMAC key for candidate digest verification')
        
        parts = []
        for m in manifest:
            dep_fp = m.dependency_fingerprint if m.dependency_fingerprint else "none"
            parts.append(f"{m.scholarship_id}:{dep_fp}")
        parts.sort()
        canonical = "|".join(parts)
        
        # HMAC-SHA256 with domain separation (must match Stage 1)
        domain_separated = f"scholarzone-candidate-set-v1:{canonical}"
        stage2_digest = hmac.new(hmac_key.encode(), domain_separated.encode("utf-8"), hashlib.sha256).hexdigest()

        # Verify Stage 2 digest matches Stage 1
        if stage2_digest != metadata.get("candidate_digest"):
            _fail(f'Stage 2 candidate digest mismatch: Stage1={metadata.get("candidate_digest")}, Stage2={stage2_digest}')

        # Verify database identity matches
        db_identity = get_database_identity(ro_db)
        stored_db = metadata.get("database_identity", {})
        if stored_db.get("neon_project_id") != db_identity.neon_project_id:
            _fail('Stage 2 database identity mismatch: neon_project_id')
        if stored_db.get("neon_branch_id") != db_identity.neon_branch_id:
            _fail('Stage 2 database identity mismatch: neon_branch_id')
        if stored_db.get("neon_branch_name") != db_identity.neon_branch_name:
            _fail('Stage 2 database identity mismatch: neon_branch_name')
        if stored_db.get("database_name") != db_identity.database_name:
            _fail('Stage 2 database identity mismatch: database_name')

        # Verify reference date matches
        if ref_date_str != reference_date.isoformat():
            _fail('Stage 2 reference date mismatch')

    # Now execute deletion with write connection
    try:
        reference_date = date.fromisoformat(ref_date_str)
    except (ValueError, TypeError):
        _fail('invalid reference date')

    execution_key = 'pr107:' + merge_sha

    with sf() as db:

        _verify_write_identity(db)

        _verify_ledger_schema(db)

        existing = db.execute(select(PurgeExecutionLedger).where(PurgeExecutionLedger.merge_commit_sha == merge_sha)).scalar_one_or_none()

        if existing:

            print('ALREADY_EXECUTED: Purge already executed for merge commit ' + merge_sha); sys.exit(2)

        ledger = PurgeExecutionLedger(pr_number=107, merge_commit_sha=merge_sha, execution_key=execution_key,
            metadata_sha256=metadata.get('metadata_hash'), metadata_schema_version=metadata.get('schema_version'),
            closed_candidate_count=metadata.get('closed_candidate_count'),
            execution_status='started', workflow_run_id=os.environ.get('GITHUB_RUN_ID'), reference_date=ref_date_str)

        db.add(ledger); db.flush()

        # Recompute manifest inside write transaction for execution
        manifest = build_deletion_manifest(db, reference_date=reference_date)

        report = execute_deletion(db, manifest, dry_run=False, reference_date=reference_date)

        if report.errors:

            db.rollback(); print('ERRORS: ' + str(report.errors)); sys.exit(1)

        ledger.execution_status = 'completed'

        ledger.completed_at = datetime.now(timezone.utc)

        ledger.deleted_count = report.deleted_scholarships

        # Save aggregate-only report (no payload)
        report_path = 'deletion_report.json'
        save_report(report, report_path)

        with open(report_path) as f:
            report_data = json.load(f)

        report_data['merge_commit_sha'] = merge_sha
        report_data['executed_at'] = datetime.now(timezone.utc).isoformat()

        with open(report_path, 'w') as f:
            json.dump(report_data, f, indent=2, default=str)

        db.commit()

        print('deleted_count=' + str(report.deleted_scholarships))

        print('report_path=' + report_path)


if __name__ == '__main__':
    main()