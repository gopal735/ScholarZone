#!/usr/bin/env python3
"""
Validate Metadata Stability (No-Backup Compliant)

Replaces validate_manifest.py. Validates that the aggregate metadata
has not drifted between generation and validation, without ever
persisting or accessing per-record payload.
"""

import sys
import os
import json
import hashlib
import hmac

sys.path.insert(0, 'backend')

from app.database_readonly import get_readonly_session_factory, init_readonly_database
from app.services.closed_deletion import build_deletion_manifest, get_database_identity

SCHEMA_VERSION = "1.0"
CANDIDATE_DIGEST_DOMAIN = "scholarzone-candidate-set-v1"


def compute_candidate_digest(manifest, hmac_key: str) -> str:
    """Compute deterministic HMAC-SHA256 digest of candidate set (same as generate_metadata)."""
    if not hmac_key:
        raise RuntimeError("HMAC key not provided; candidate digest requires mandatory HMAC key")
    
    parts = []
    for m in manifest:
        dep_fp = m.dependency_fingerprint if m.dependency_fingerprint else "none"
        parts.append(f"{m.scholarship_id}:{dep_fp}")
    parts.sort()
    canonical = "|".join(parts)

    # HMAC-SHA256 with domain separation
    domain_separated = f"{CANDIDATE_DIGEST_DOMAIN}:{canonical}"
    return hmac.new(hmac_key.encode(), domain_separated.encode("utf-8"), hashlib.sha256).hexdigest()


def main():
    init_readonly_database()
    sf = get_readonly_session_factory()

    # Get reference date from environment (must match generation)
    ref_env = os.environ.get("REFERENCE_DATE")
    if not ref_env:
        print("ERROR: REFERENCE_DATE environment variable not set", file=sys.stderr)
        sys.exit(1)

    try:
        from datetime import date as _date
        reference_date = _date.fromisoformat(ref_env)
    except ValueError:
        print("ERROR: REFERENCE_DATE must be ISO YYYY-MM-DD", file=sys.stderr)
        sys.exit(1)

    # Get HMAC key for candidate digest (mandatory)
    hmac_key = os.environ.get("SCHOLARZONE_CANDIDATE_DIGEST_HMAC_KEY")
    if not hmac_key:
        print("ERROR: SCHOLARZONE_CANDIDATE_DIGEST_HMAC_KEY environment variable not set", file=sys.stderr)
        sys.exit(1)

    # Load the generated metadata artifact
    metadata_path = 'artifacts/deletion_metadata.json'
    if not os.path.exists(metadata_path):
        print(f"ERROR: Metadata artifact not found at {metadata_path}", file=sys.stderr)
        sys.exit(1)

    with open(metadata_path, 'r', encoding='utf-8') as f:
        try:
            metadata = json.load(f)
        except Exception as e:
            print(f"ERROR: Invalid metadata JSON: {e}", file=sys.stderr)
            sys.exit(1)

    # Verify metadata hash
    metadata_hash = metadata.get("metadata_hash")
    if not metadata_hash:
        print("ERROR: Missing metadata_hash in artifact", file=sys.stderr)
        sys.exit(1)

    # Recompute hash from metadata (excluding the hash field itself)
    metadata_copy = {k: v for k, v in metadata.items() if k != "metadata_hash"}
    recomputed_json = json.dumps(metadata_copy, sort_keys=True, separators=(',', ':'))
    recomputed_hash = hashlib.sha256(recomputed_json.encode("utf-8")).hexdigest()

    if recomputed_hash != metadata_hash:
        print(f"ERROR: Metadata hash mismatch. Expected {metadata_hash}, got {recomputed_hash}", file=sys.stderr)
        sys.exit(1)

    # Verify schema version
    schema_version = metadata.get("schema_version")
    if schema_version != "1.0":
        print(f"ERROR: Unsupported schema version: {schema_version}", file=sys.stderr)
        sys.exit(1)

    # Verify reference date matches
    metadata_ref = metadata.get("reference_date")
    if metadata_ref != reference_date.isoformat():
        print(f"ERROR: Reference date mismatch. Metadata: {metadata_ref}, Current: {reference_date.isoformat()}", file=sys.stderr)
        sys.exit(1)

    # Recompute candidate digest from live database
    from app.database_readonly import get_readonly_session_factory, init_readonly_database
    from app.services.closed_deletion import build_deletion_manifest

    init_readonly_database()
    sf = get_readonly_session_factory()

    with sf() as db:
        manifest = build_deletion_manifest(db, reference_date=reference_date)
        live_digest = compute_candidate_digest(manifest, hmac_key)

        stored_digest = metadata.get("candidate_digest")
        if live_digest != stored_digest:
            print(f"ERROR: Candidate digest drift! Stored: {stored_digest}, Live: {live_digest}", file=sys.stderr)
            print(f"  Stored count: {metadata.get('closed_candidate_count')}, Live count: {len(manifest)}", file=sys.stderr)
            sys.exit(1)

        # Verify database identity matches
        from app.services.closed_deletion import get_database_identity
        db_identity = get_database_identity(db)

        stored_db = metadata.get("database_identity", {})
        if stored_db.get("neon_project_id") != db_identity.neon_project_id:
            print(f"ERROR: Neon project ID mismatch", file=sys.stderr)
            sys.exit(1)
        if stored_db.get("neon_branch_id") != db_identity.neon_branch_id:
            print(f"ERROR: Neon branch ID mismatch", file=sys.stderr)
            sys.exit(1)
        if stored_db.get("neon_branch_name") != db_identity.neon_branch_name:
            print(f"ERROR: Neon branch name mismatch", file=sys.stderr)
            sys.exit(1)
        if stored_db.get("database_name") != db_identity.database_name:
            print(f"ERROR: Database name mismatch", file=sys.stderr)
            sys.exit(1)

        # Verify lifecycle counts haven't drifted significantly
        from app.models import Scholarship
        from app.services.closed_deletion import get_effective_lifecycle_status

        live_counts = {}
        for s in db.query(Scholarship).all():
            eff = get_effective_lifecycle_status(s, reference_date)
            live_counts[eff] = live_counts.get(eff, 0) + 1

        stored_counts = metadata.get("lifecycle_counts", {})
        for status, count in live_counts.items():
            stored = stored_counts.get(status, 0)
            if count != stored:
                print(f"WARNING: Lifecycle count drift for {status}: stored={stored}, live={count}")

    print("Metadata validation PASSED")
    print(f"  candidate_digest: {live_digest}")
    print(f"  closed_candidate_count: {len(manifest)}")
    print(f"  reference_date: {reference_date.isoformat()}")


if __name__ == '__main__':
    main()