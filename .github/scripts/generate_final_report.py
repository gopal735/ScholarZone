#!/usr/bin/env python3
"""Generate final execution report for PR #107 automatic purge.

This script generates an aggregate-only report from the new metadata-only
artifacts. No per-record payload is included.
"""

import json
import os
from datetime import datetime


def main():
    print('='*60)
    print('PR #107 AUTOMATIC PRODUCTION PURGE - FINAL REPORT')
    print('='*60)
    print('Workflow run: ' + os.environ.get('GITHUB_RUN_ID', 'N/A'))
    print('Run number: ' + os.environ.get('GITHUB_RUN_NUMBER', 'N/A'))
    print('Triggered by PR #107 merge')
    print('Timestamp: ' + datetime.utcnow().isoformat() + 'Z')
    print()

    # Read the new metadata-only artifact
    metadata_path = 'artifacts/deletion_metadata.json'
    if os.path.exists(metadata_path):
        with open(metadata_path, 'r') as f:
            metadata = json.load(f)
        print('METADATA: ' + str(metadata.get('closed_candidate_count', 0)) + ' CLOSED candidates identified')
        print('Candidate digest: ' + metadata.get('candidate_digest', 'N/A'))
        print('Reference date: ' + metadata.get('reference_date', 'N/A'))
        print('Lifecycle counts: ' + str(metadata.get('lifecycle_counts', {})))
    else:
        print('METADATA: Not found')

    # Read the new aggregate-only deletion report
    report_path = 'artifacts/deletion_report.json'
    if os.path.exists(report_path):
        with open(report_path, 'r') as f:
            report = json.load(f)
        print()
        print('DELETION REPORT:')
        print('  Total closed candidates: ' + str(report.get('total_closed', 0)))
        print('  Deleted scholarships: ' + str(report.get('deleted_scholarships', 0)))
        print('  Deleted professor links: ' + str(report.get('deleted_professor_links', 0)))
        print('  Deleted coverage rows: ' + str(report.get('deleted_coverage_rows', 0)))
        print('  Deleted source evidence: ' + str(report.get('deleted_source_evidence', 0)))
        print('  Deleted official contacts: ' + str(report.get('deleted_official_contacts', 0)))
        print('  Tombstones created: ' + str(report.get('tombstones_created', 0)))
        print('  Preserved application records: ' + str(report.get('preserved_application_records', 0)))
        print('  Preserved evidence count: ' + str(report.get('preserved_gate6_evidence', 0)))
        print('  Error classes: ' + str(report.get('error_classes', [])))
        print('  Merge commit SHA: ' + str(report.get('merge_commit_sha', 'N/A')))
        print('  Executed at: ' + str(report.get('executed_at', 'N/A')))
    else:
        print()
        print('DELETION REPORT: Not found')

    # Read the new metadata artifact
    meta_path = 'artifacts/deletion_metadata.json'
    if os.path.exists(meta_path):
        with open(meta_path, 'r') as f:
            meta = json.load(f)
        print()
        print('Metadata hash: ' + meta.get('metadata_hash', 'N/A'))
        print('Generated at: ' + meta.get('generated_at', 'N/A'))

    print()
    print('='*60)
    print('PURGE EXECUTION COMPLETE')
    print('='*60)


if __name__ == '__main__':
    main()
