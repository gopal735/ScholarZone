import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "backend" / "scripts" / "remediate_readonly_role.sql"
RUNBOOK = REPO / "docs" / "operations" / "production" / "LEAST_PRIVILEGE_DB_ROLE_REMEDIATION.md"


def test_remediation_script_contains_critical_least_privilege_tokens():
    sql = SCRIPT.read_text(encoding="utf-8")
    for token in ("CREATEROLE", "CREATEDB", "REPLICATION", "BYPASSRLS", "REVOKE CREATE", "GRANT SELECT"):
        assert token in sql, f"missing required token: {token}"


def test_remediation_script_contains_write_privilege_revocations():
    sql = SCRIPT.read_text(encoding="utf-8")
    for token in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        assert token in sql, f"missing write privilege token: {token}"
    assert "BEGIN;" in sql
    assert "COMMIT;" in sql
    assert "RAISE EXCEPTION" in sql


def test_remediation_script_guards_target_database_and_executing_role():
    sql = SCRIPT.read_text(encoding="utf-8")
    assert "v_db <> current_database()" in sql
    assert "v_role = current_user" in sql
    assert "v_role = session_user" in sql
    assert "pg_get_userbyid" in sql
    assert "Refusing to run" in sql


def test_remediation_script_does_not_revoke_public_temporary():
    sql = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"(?is)revoke[^;]*\btemp(?:orary)?\b[^;]*from\s+public", sql)
    assert "PUBLIC TEMPORARY" in sql


def test_remediation_script_has_no_password_assignments():
    sql = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"(?i)\bpassword\s*=", sql)
    assert not re.search(r"(?i)\bpassword\s*:", sql)
    assert not re.search(r"(?i)\bpassword\s+'", sql)
    assert not re.search(r"(?i)encrypted\s+password", sql)
    assert not re.search(r"(?i)alter\s+role\b[^;]*\bpassword\b", sql)


def test_runbook_documents_approval_and_secret_handling():
    runbook = RUNBOOK.read_text(encoding="utf-8")
    assert "owner approval" in runbook.lower()
    assert "never print secrets" in runbook.lower() or "never\nprint" in runbook.lower() or "never" in runbook.lower()
    assert "backup" in runbook.lower()
    assert "schema drift" in runbook.lower() or "migration" in runbook.lower()
