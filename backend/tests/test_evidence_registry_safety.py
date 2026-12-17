"""Safety tests for the evidence-registry operator workflow.

Guarantees: UNVERIFIED is rejected, dry-run writes nothing, writes require an
explicit opt-in, validation happens before any write, and creation is
idempotent (no duplicates, no partial verification states).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import _install_sqlite_begin_immediate  # noqa: E402
from app.models import Base, ScholarshipEvidence  # noqa: E402
import scripts.populate_evidence_registry as registry  # noqa: E402


def _valid_entry(**overrides):
    entry = {
        "scholarship_id": 2,
        "application_cycle": "2026",
        "official_domain": "example.org",
        "official_url": "https://example.org/programs/2026-cycle",
        "source_title": "Official 2026 programme page",
        "deadline": "2020-01-01",
        "deadline_precision": "day",
        "supporting_excerpt": "The 2026 application cycle closed on 1 January 2020.",
        "retrieval_date": "2026-01-01",
        "reviewer": "operator-a",
        "decision": "EXPIRED_VERIFIED",
        "provenance": None,
    }
    entry.update(overrides)
    return entry


def _template(*entries):
    return {"version": "1.0", "targets": list(entries)}


def _install(tmp_path, monkeypatch):
    eng = create_engine(
        f"sqlite:///{tmp_path / 'evidence.db'}",
        isolation_level=None,
        connect_args={"check_same_thread": False, "timeout": 5.0},
    )
    _install_sqlite_begin_immediate(eng)
    Base.metadata.create_all(eng)
    SF = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(registry, "get_session_factory", lambda: SF)

    # Tests validate operator workflow behavior; seed the referenced target row
    # so evidence population does not depend on unrelated catalogue state.
    from app.models import Scholarship

    s = SF()
    try:
        s.add(
            Scholarship(
                id=2,
                title="Test Scholarship",
                country="Testland",
                degree="Master",
                funding="Full",
                deadline_display="2020-01-01",
                official_source_url="https://example.org/programs/2026-cycle",
                status="closed",
                is_verified=True,
            )
        )
        s.commit()
    finally:
        s.close()
    return eng, SF


def _count(SF):
    s = SF()
    try:
        return s.scalar(select(func.count()).select_from(ScholarshipEvidence))
    finally:
        s.close()


def _write(tmp_path, template, name="template.json"):
    path = tmp_path / name
    path.write_text(json.dumps(template), encoding="utf-8")
    return path


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    eng, SF = _install(tmp_path, monkeypatch)
    try:
        path = _write(tmp_path, _template(_valid_entry()))
        assert registry.populate_evidence(str(path), dry_run=True) is True
        assert _count(SF) == 0
    finally:
        eng.dispose()


def test_execute_without_confirmation_writes_nothing(tmp_path, monkeypatch):
    eng, SF = _install(tmp_path, monkeypatch)
    try:
        path = _write(tmp_path, _template(_valid_entry()))
        assert registry.populate_evidence(str(path), dry_run=False, confirm_production_safety=False) is False
        assert _count(SF) == 0
    finally:
        eng.dispose()


def test_execute_creates_and_is_idempotent(tmp_path, monkeypatch):
    eng, SF = _install(tmp_path, monkeypatch)
    try:
        path = _write(tmp_path, _template(_valid_entry()))
        assert registry.populate_evidence(str(path), dry_run=False, confirm_production_safety=True) is True
        assert _count(SF) == 1
        # Re-running must update, not duplicate.
        assert registry.populate_evidence(str(path), dry_run=False, confirm_production_safety=True) is True
        assert _count(SF) == 1
    finally:
        eng.dispose()


def test_unverified_decision_is_rejected(tmp_path, monkeypatch):
    eng, SF = _install(tmp_path, monkeypatch)
    try:
        path = _write(tmp_path, _template(_valid_entry(decision="UNVERIFIED")))
        assert registry.populate_evidence(str(path), dry_run=False, confirm_production_safety=True) is False
        assert _count(SF) == 0
    finally:
        eng.dispose()


def test_partial_failure_writes_nothing(tmp_path, monkeypatch):
    eng, SF = _install(tmp_path, monkeypatch)
    try:
        path = _write(
            tmp_path,
            _template(
                _valid_entry(),
                _valid_entry(scholarship_id=54, decision="UNVERIFIED"),
            ),
        )
        assert registry.populate_evidence(str(path), dry_run=False, confirm_production_safety=True) is False
        assert _count(SF) == 0
    finally:
        eng.dispose()


def test_whitespace_only_excerpt_is_rejected(tmp_path, monkeypatch):
    eng, SF = _install(tmp_path, monkeypatch)
    try:
        path = _write(tmp_path, _template(_valid_entry(supporting_excerpt="   ")))
        assert registry.populate_evidence(str(path), dry_run=False, confirm_production_safety=True) is False
        assert _count(SF) == 0
    finally:
        eng.dispose()