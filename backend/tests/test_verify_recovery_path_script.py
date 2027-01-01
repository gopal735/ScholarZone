from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _load_source() -> str:
    return (BACKEND_DIR / "scripts" / "verify_recovery_path.py").read_text(encoding="utf-8")


def test_verify_recovery_path_uses_expected_relationships_name_consistently():
    source = _load_source()
    assert "EXPECTED_RELATIONSHIPS" in source
    assert "EXPECTED_RELATIONSHINGS" not in source

    from scripts import verify_recovery_path

    assert hasattr(verify_recovery_path, "EXPECTED_RELATIONSHIPS")
    assert not hasattr(verify_recovery_path, "EXPECTED_RELATIONSHINGS")


def test_verify_recovery_path_archived_sample_query_orders_after_where():
    source = _load_source()
    normalized = " ".join(source.split())

    # Regression: invalid SQL had ORDER BY before WHERE.
    assert "ORDER BY id WHERE is_archived IS TRUE LIMIT :n" not in normalized
    assert "WHERE is_archived IS TRUE ORDER BY id LIMIT :n" in normalized
