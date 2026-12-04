#!/usr/bin/env python3
"""
Generate Aggregate Deletion Metadata (No-Backup Compliant)

Replaces generate_manifest.py. Emits ONLY aggregate metadata and a deterministic
digest of the candidate set. No per-record payload, no scholarship IDs list,
no titles, countries, URLs, or dependency details.

Outputs:
- total_closed: count of CLOSED candidates
- candidate_digest: SHA-256 of sorted canonical candidate IDs + dependency fingerprints
- schema_version: metadata schema version
- reference_date: ISO date used for lifecycle classification
- database_identity: verified DB identity (project, branch, name)
- lifecycle_counts: aggregate counts by effective status
- metadata_hash: SHA-256 of the metadata JSON for integrity
"""

import sys
import os
import json
import hashlib
import hmac
from datetime import datetime, timezone

sys.path.insert(0, 'backend')

from app.database_readonly import get_readonly_session_factory, init_readonly_database
from app.services.closed_deletion import build_deletion_manifest, get_database_identity
from app.services.purge_preflight.manifest import CANONICAL_TARGET_IDS

SCHEMA_VERSION = "1.0"
CANDIDATE_DIGEST_DOMAIN = "scholarzone-candidate-set-v1"


def compute_candidate_digest(manifest, hmac_key: str) -> str:
    """
    Compute a deterministic HMAC-SHA256 digest of the candidate set.

    Uses sorted scholarship IDs + their dependency fingerprints to create
    a content-addressable digest that can be compared between Stage 1 and Stage 2
    without persisting the raw ID list.
    
    Uses HMAC-SHA256 with a mandatory key and domain separation.
    """
    if not hmac_key:
        raise RuntimeError("HMAC key not provided; candidate digest requires mandatory HMAC key")
    
    # Create a deterministic string representation
    # Each entry: "scholarship_id:dependency_fingerprint"
    parts = []
    for m in manifest:
        dep_fp = m.dependency_fingerprint if m.dependency_fingerprint else "none"
        parts.append(f"{m.scholarship_id}:{dep_fp}")

    # Sort for determinism
    parts.sort()
    canonical = "|".join(parts)

    # HMAC-SHA256 with domain separation
    domain_separated = f"{CANDIDATE_DIGEST_DOMAIN}:{canonical}"
    return hmac.new(hmac_key.encode(), domain_separated.encode("utf-8"), hashlib.sha256).hexdigest()


def main():
    os.makedirs('artifacts', exist_ok=True)
    init_readonly_database()
    sf = get_readonly_session_factory()

    # Get reference date (MANDATORY from workflow dispatch)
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

    with sf() as db:
        # Build the canonical deletion manifest (in-memory only)
        manifest = build_deletion_manifest(db, reference_date=reference_date)
        total = len(manifest)

        # Get HMAC key for candidate digest (mandatory)
        hmac_key = os.environ.get("SCHOLARZONE_CANDIDATE_DIGEST_HMAC_KEY")
        if not hmac_key:
            print("ERROR: SCHOLARZONE_CANDIDATE_DIGEST_HMAC_KEY environment variable not set", file=sys.stderr)
            sys.exit(1)

        # Compute candidate digest (in-memory only) using HMAC
        candidate_digest = compute_candidate_digest(manifest, hmac_key)

        # Get database identity
        db_identity = get_database_identity(db)

        # Compute aggregate lifecycle counts for the whole table
        # (This is a separate query, not from the manifest which only has CLOSED)
        from app.models import Scholarship
        from app.services.closed_deletion import get_effective_lifecycle_status

        lifecycle_counts = {}
        for s in db.query(Scholarship).all():
            eff = get_effective_lifecycle_status(s, reference_date)
            lifecycle_counts[eff] = lifecycle_counts.get(eff, 0) + 1

        # Build metadata object (NO per-record data)
        metadata = {
            "schema_version": SCHEMA_VERSION,
            "reference_date": reference_date.isoformat(),
            "timezone": "UTC",
            "lifecycle_policy_version": "canonical_v1",
            "database_identity": {
                "neon_project_id": db_identity.neon_project_id,
                "neon_branch_id": db_identity.neon_branch_id,
                "neon_branch_name": db_identity.neon_branch_name,
                "database_name": db_identity.database_name,
            },
            "total_scholarships": db.query(Scholarship).count(),
            "lifecycle_counts": lifecycle_counts,
            "closed_candidate_count": total,
            "candidate_digest": candidate_digest,
            "canonical_target_ids_verified": len(CANONICAL_TARGET_IDS),
        }

        # Compute metadata hash for integrity
        metadata_json = json.dumps(metadata, sort_keys=True, separators=(',', ':'))
        metadata_hash = hashlib.sha256(metadata_json.encode("utf-8")).hexdigest()
        metadata["metadata_hash"] = metadata_hash

        # Write metadata artifact
        output_path = 'artifacts/deletion_metadata.json'
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)

        # Output for GitHub Actions
        gh_out = os.environ.get('GITHUB_OUTPUT')
        if gh_out:
            with open(gh_out, 'a') as f:
                f.write(f'metadata_hash={metadata_hash}\n')
                f.write(f'total_closed={total}\n')
                f.write(f'schema_version={SCHEMA_VERSION}\n')
                f.write(f'reference_date={reference_date.isoformat()}\n')
                f.write(f'candidate_digest={candidate_digest}\n')

        print(f"total_closed={total}")
        print(f"candidate_digest={candidate_digest}")
        print(f"metadata_hash={metadata_hash}")
        print(f"reference_date={reference_date.isoformat()}")


if __name__ == '__main__':
    main()