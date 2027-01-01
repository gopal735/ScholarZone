"""Safety contract for the restore drill workflow and its script.

The drill decrypts the backup to a temporary plaintext file to prove
``pg_restore`` accepts it. That plaintext must be deleted even when a later
assertion fails, and the workflow artifact must never upload plaintext files.
"""

from __future__ import annotations

import ast
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "restore-drill.yml"
SCRIPT = REPO / "scripts" / "restore_drill.py"


def _unlink_targets(finalbody: list[ast.stmt]) -> set[str]:
    targets = set()
    for node in ast.walk(ast.Module(body=finalbody, type_ignores=[])):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "unlink"
            and isinstance(node.func.value, ast.Name)
        ):
            targets.add(node.func.value.id)
    return targets


def test_plaintext_is_removed_in_finally_block():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    try_nodes = [node for node in ast.walk(tree) if isinstance(node, ast.Try)]
    assert try_nodes, "restore_drill.py must guard plaintext cleanup with try/finally"
    cleaned = set()
    for node in try_nodes:
        if node.finalbody:
            cleaned |= _unlink_targets(node.finalbody)
    assert "plain" in cleaned, "decrypted plaintext must be unlinked in a finally block"
    assert "wrapped_path" in cleaned
    assert "corrupt" in cleaned


def test_upload_artifact_only_selects_encrypted_artifact_and_manifest():
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = data["jobs"]["drill"]["steps"]
    upload = next(
        step
        for step in steps
        if isinstance(step, dict)
        and "upload-artifact" in str(step.get("uses", ""))
    )
    assert str(upload.get("if", "")).lower() == "always()"
    path = str(upload["with"]["path"])
    lines = [line.strip() for line in path.splitlines() if line.strip()]
    assert "backups/*.szbak" in lines
    assert "backups/*.manifest.json" in lines
    assert "backups/" not in lines, "upload must not glob the whole backups directory"
    assert "!backups/drill-plain.dump" in lines
    assert "!backups/wrapped.dump.gz" in lines
    assert "!backups/corrupt.szbak" in lines
