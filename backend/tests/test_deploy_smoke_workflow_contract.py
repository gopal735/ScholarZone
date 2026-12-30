"""Contract tests for the production deploy read-only smoke workflow.

The production deploy verification in ``.github/workflows/deploy.yml`` must
prove the running build matches the exact commit, exercise only read-only
unauthenticated probes, record exact expected/actual HTTP statuses, and upload
all evidence. These tests pin that contract so a future edit cannot quietly
drop a check, add a mutating probe, or turn the missing log-scan credential
into a misleading pass.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
DEPLOY_WORKFLOW = REPO / ".github" / "workflows" / "deploy.yml"
JOB_ID = "verify-native-github-deployment"

REQUIRED_PUBLIC_CHECKS = [
    'record_result "GET /scholarships/stats" "200" "$HTTP_CODE" "$VALIDATION"',
    'record_result "GET /scholarships?limit=1&page=1&sort=recently-updated" "200" "$HTTP_CODE" "$VALIDATION"',
    'record_result "GET /scholarships/$FIRST_ID" "200" "$HTTP_CODE" "$VALIDATION"',
    'record_result "GET /v2/countries" "200" "$HTTP_CODE" "$VALIDATION"',
    'record_result "GET /scholarships/$FIRST_ID/supervisor-summary" "200" "$HTTP_CODE" "$VALIDATION"',
    'record_result "GET /auth/session" "200" "$HTTP_CODE" "$VALIDATION"',
]

REQUIRED_ARTIFACTS = [
    "/tmp/health.json",
    "/tmp/public_check.json",
    "/tmp/scholarships_list.json",
    "/tmp/scholarship_detail.json",
    "/tmp/countries.json",
    "/tmp/supervisor_summary.json",
    "/tmp/auth_session.json",
    "/tmp/mentor_overview.json",
    "/tmp/study_plans_unauth.json",
    "/tmp/frontend_scholarships.html",
    "/tmp/frontend_scholarship_detail.html",
    "/tmp/smoke_results.tsv",
    "/tmp/smoke_summary.json",
]


def _workflow():
    return yaml.safe_load(DEPLOY_WORKFLOW.read_text(encoding="utf-8"))


def _steps():
    return [
        step
        for step in _workflow()["jobs"][JOB_ID].get("steps", [])
        if isinstance(step, dict)
    ]


def _run_text():
    return "\n".join(str(step.get("run", "")) for step in _steps())


def _smoke_step():
    for step in _steps():
        if "read-only smoke" in str(step.get("name", "")).lower():
            return step
    raise AssertionError("read-only smoke step not found in deploy workflow")


def _smoke_script():
    return str(_smoke_step().get("run", ""))


def test_deploy_workflow_preserves_exact_sha_verification():
    text = DEPLOY_WORKFLOW.read_text(encoding="utf-8")
    assert (
        "EXPECTED_REVISION: ${{ github.event.workflow_run.head_sha || github.sha }}"
        in text
    )
    assert '"$SCHOLARZONE_API_URL/health"' in text
    assert '"revision"' in text
    assert 'if [ "$CURRENT" = "$EXPECTED_REVISION" ]' in text
    assert "^[0-9a-f]{40}$" in text


def test_existing_public_smoke_checks_are_preserved():
    script = _smoke_script()
    for endpoint in [
        "/scholarships/stats",
        "/scholarships?limit=1&page=1&sort=recently-updated",
        "/scholarships/$FIRST_ID",
        "/v2/countries",
        "/scholarships/$FIRST_ID/supervisor-summary",
        "/auth/session",
    ]:
        assert endpoint in script, f"missing existing smoke endpoint: {endpoint}"
    for assertion in REQUIRED_PUBLIC_CHECKS:
        assert assertion in script, f"missing expected/actual record: {assertion}"


def test_mentor_overview_read_only_check_expects_200_with_structure():
    script = _smoke_script()
    assert "/mentor/overview" in script
    assert 'record_result "GET /mentor/overview" "200" "$HTTP_CODE" "$VALIDATION"' in script
    for key in (
        "supported_intents",
        "intents",
        "redirects",
        "max_message_length",
        "assistance_available",
    ):
        assert key in script, f"mentor overview contract missing key check: {key}"
    assert "expected 200" in script


def test_study_plans_unauthenticated_check_expects_401_not_503_or_500():
    script = _smoke_script()
    assert "/study-plans" in script
    assert 'record_result "GET /study-plans (unauthenticated)" "401" "$HTTP_CODE" "$VALIDATION"' in script
    assert "expected 401" in script
    assert "503" in script and "500" in script
    assert 'if [ "$HTTP_CODE" != "401" ]' in script


def test_frontend_pages_are_checked_with_expected_200():
    script = _smoke_script()
    assert "SCHOLARZONE_FRONTEND_URL" in script
    assert 'FRONTEND_URL="${API_BASE%/api}"' in script
    assert "$FRONTEND_URL/scholarships" in script
    assert "$FRONTEND_URL/scholarships/$FIRST_ID" in script
    assert 'record_result "GET /scholarships (frontend)" "200" "$HTTP_CODE" "$VALIDATION"' in script
    assert (
        'record_result "GET /scholarships/$FIRST_ID (frontend)" "200" "$HTTP_CODE" "$VALIDATION"'
        in script
    )
    assert "expected 200" in script


def test_job_accepts_optional_frontend_url_variable():
    env = _workflow()["jobs"][JOB_ID].get("env", {})
    assert env.get("SCHOLARZONE_API_URL") == "${{ vars.SCHOLARZONE_API_URL }}"
    assert (
        env.get("SCHOLARZONE_FRONTEND_URL")
        == "${{ vars.SCHOLARZONE_FRONTEND_URL }}"
    )


def test_all_smoke_probes_are_get_only_and_unauthenticated():
    script = _smoke_script()
    for line in script.splitlines():
        if "curl" not in line:
            continue
        assert not re.search(r"-X\s*(POST|PUT|PATCH|DELETE)", line, re.I), line
        assert "--request" not in line, line
        assert "--data" not in line, line
        assert not re.search(r"(^|\s)-d(\s|$)", line), line
    assert "Authorization" not in script
    assert "X-Verification-Secret" not in script


def test_smoke_reports_include_exact_expected_and_actual_statuses():
    script = _run_text()
    assert "record_result()" in script
    assert "SMOKE_CHECK name=" in script
    assert "expected=${expected} actual=${actual}" in script
    assert "SMOKE_SUMMARY name=" in script
    assert "smoke_summary.json" in script
    assert "expected" in script and "actual" in script


def test_http_200_invalid_shape_probe_is_recorded_as_fail(tmp_path):
    script = _smoke_script()
    assert 'local validation="${4:-FAIL}"' in script
    assert 'if [ "$expected" = "$actual" ] && [ "$validation" = "PASS" ]' in script
    assert 'VALIDATION="FAIL"' in script
    for line in script.splitlines():
        if "record_result " in line and ' "200" "$HTTP_CODE"' in line:
            assert '"$VALIDATION"' in line, (
                f"record_result ignores content validation: {line.strip()}"
            )

    summary_step = next(
        step
        for step in _steps()
        if step.get("name") == "Write smoke check summary"
    )
    summary_run = str(summary_step.get("run", ""))
    python_script = summary_run.split("python3 - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    results_path = tmp_path / "smoke_results.tsv"
    summary_path = tmp_path / "smoke_summary.json"
    results_path.write_text(
        "GET /scholarships/stats\texpected=200\tactual=200\tFAIL\n",
        encoding="utf-8",
    )
    python_script = python_script.replace(
        "/tmp/smoke_results.tsv", results_path.as_posix()
    )
    python_script = python_script.replace(
        "/tmp/smoke_summary.json", summary_path.as_posix()
    )
    subprocess.run([sys.executable, "-c", python_script], check=True)

    report = json.loads(summary_path.read_text(encoding="utf-8"))
    assert report["checks"] == [
        {
            "name": "GET /scholarships/stats",
            "expected": "200",
            "actual": "200",
            "result": "FAIL",
        }
    ]


def test_all_smoke_artifacts_are_uploaded_even_on_failure():
    uploads = [
        step
        for step in _steps()
        if "upload-artifact" in str(step.get("uses", ""))
    ]
    assert uploads, "no artifact upload step found"
    upload = uploads[0]
    assert str(upload.get("if", "")).lower() == "always()"
    path_text = str(upload.get("with", {}).get("path", ""))
    for artifact in REQUIRED_ARTIFACTS:
        assert artifact in path_text, f"missing uploaded artifact: {artifact}"


def test_health_check_retries_transient_non_200_until_attempts_exhausted():
    health_step = next(
        step
        for step in _steps()
        if "Wait for deployment to become healthy" in str(step.get("name", ""))
    )
    script = str(health_step.get("run", ""))
    non_200_block = script.split('if [ "$HTTP_CODE" != "200" ]; then', 1)[1].split(
        "\n            fi", 1
    )[0]
    assert 'if [ "$i" -eq "$MAX_ATTEMPTS" ]' in non_200_block
    assert "exit 1" in non_200_block
    assert 'sleep "$DELAY"' in non_200_block
    assert "continue" in non_200_block
    # Exact-SHA enforcement must remain untouched in the same loop.
    assert 'if [ "$CURRENT" = "$EXPECTED_REVISION" ]' in script
    assert "^[0-9a-f]{40}$" in script


def test_runtime_log_scan_gap_is_documented_not_reported_as_pass():
    raw = DEPLOY_WORKFLOW.read_text(encoding="utf-8")
    assert "Runtime log scan: NOT PERFORMED" in raw
    assert "documented gap" in raw
    assert "'performed': False" in raw
    assert "no log-read credential" in raw.lower()
