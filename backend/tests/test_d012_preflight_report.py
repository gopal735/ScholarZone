"""Report-format tests for the read-only D-012 saved shortlist preflight."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _load_preflight_module():
    path = BACKEND_DIR / "scripts" / "d012_saved_shortlist_preflight.py"
    spec = importlib.util.spec_from_file_location(
        "_a3_d012_saved_shortlist_preflight", path
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _clear_runtime_caches():
    try:
        from app.core.config import get_settings
        from app.database import get_engine, get_session_factory
    except Exception:
        return
    for cached in (
        get_settings,
        get_engine,
        get_session_factory,
        getattr(get_settings, "cache_clear", None),
    ):
        if cached is not None and hasattr(cached, "cache_clear"):
            cached.cache_clear()


def _create_db(db_path: Path) -> str:
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(
            """
            CREATE TABLE saved_scholarships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                scholarship_id INTEGER,
                scholarship_title_snapshot VARCHAR(500)
            );
            INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot)
            VALUES (1, NULL, 'detached-a'), (1, NULL, 'detached-b'), (1, 10, 'active');
            """
        )
        connection.commit()
    finally:
        connection.close()
    return f"sqlite:///{db_path.as_posix()}"


def test_preflight_json_report_format_clear(tmp_path, monkeypatch, capsys):
    preflight = _load_preflight_module()
    url = _create_db(tmp_path / "preflight-clear.db")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", url)
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    _clear_runtime_caches()
    try:
        exit_code = preflight.main(["--database-url", url, "--json"])
    finally:
        _clear_runtime_caches()
    captured = capsys.readouterr()
    assert exit_code == 0
    assert url not in captured.out
    assert url not in captured.err
    report = json.loads(captured.out)
    assert report["check"] == "d012_saved_shortlist_preflight"
    assert report["report_schema_version"] == "1.0"
    assert report["read_only"] is True
    assert report["database"] == "sqlite"
    assert report["migration_blocked"] is False
    assert report["totals"]["saved_scholarships_rows"] == 3
    assert report["totals"]["rows_without_scholarship_id_detached_history"] == 2
    assert report["blocking_non_null_duplicates"]["group_count"] == 0
    assert report["blocking_non_null_duplicates"]["excess_rows"] == 0
    assert report["detached_null_history_info_only"]["group_count"] == 1
    assert report["index"]["name"] == "uq_saved_scholarships_user_scholarship_active"
    assert report["index"]["present"] is False
    assert report["evaluation"] == {
        "status": "CLEAR",
        "exit_code": 0,
        "migration_ready": True,
        "blocking_group_count": 0,
        "blocking_excess_rows": 0,
        "detached_history_rows": 2,
        "active_index_ready": False,
    }


def test_preflight_json_report_blocks_on_non_null_duplicates(tmp_path, monkeypatch, capsys):
    preflight = _load_preflight_module()
    url = _create_db(tmp_path / "preflight-blocked.db")
    connection = sqlite3.connect(tmp_path / "preflight-blocked.db")
    try:
        connection.executescript(
            """
            INSERT INTO saved_scholarships (user_id, scholarship_id, scholarship_title_snapshot)
            VALUES (1, 10, 'duplicate-active'),
                   (2, 99, 'duplicate-a'),
                   (2, 99, 'duplicate-b');
            """
        )
        connection.commit()
    finally:
        connection.close()

    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", url)
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    _clear_runtime_caches()
    try:
        exit_code = preflight.main(["--database-url", url, "--json", "--limit", "1"])
    finally:
        _clear_runtime_caches()
    captured = capsys.readouterr()
    assert exit_code == 1
    assert url not in captured.out
    report = json.loads(captured.out)
    assert report["migration_blocked"] is True
    blockers = report["blocking_non_null_duplicates"]
    assert blockers["group_count"] == 2
    assert blockers["excess_rows"] == 2
    assert len(blockers["groups"]) == 1
    assert blockers["groups_truncated"] is True
    assert report["evaluation"]["status"] == "BLOCKED"
    assert report["evaluation"]["exit_code"] == 1
    assert report["evaluation"]["migration_ready"] is False
    assert report["evaluation"]["blocking_group_count"] == 2
    assert report["evaluation"]["blocking_excess_rows"] == 2
    assert report["evaluation"]["detached_history_rows"] == 2


def test_preflight_text_output_remains_compatible(tmp_path, monkeypatch, capsys):
    preflight = _load_preflight_module()
    url = _create_db(tmp_path / "preflight-text.db")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", url)
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    _clear_runtime_caches()
    try:
        exit_code = preflight.main(["--database-url", url])
    finally:
        _clear_runtime_caches()
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "=== D-012 SAVED_SHORTLIST PREFLIGHT (read-only) ===" in captured.out
    assert "evaluation_status: CLEAR" in captured.out
    assert "RESULT: CLEAR" in captured.out
