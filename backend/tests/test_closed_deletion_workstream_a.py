import os

os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")
os.environ.setdefault("SCHOLARZONE_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED", "false")
os.environ.setdefault("SCHOLARZONE_PUBLIC_REQUIRE_VERIFIED_IMAGE", "false")

from datetime import date, datetime, timezone
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.database import get_session_factory, init_database, reset_database_connections
from app.models import (
    ApplicationRecord,
    DeletedClosedScholarship,
    SavedScholarship,
    Scholarship,
    StudyPlan,
    StudyPlanTask,
    User,
)
from app.models_supervisor import ScholarshipSupervisorApplicability
from app.services import closed_deletion
from app.services.closed_deletion import (
    build_deletion_manifest,
    execute_deletion,
    get_effective_lifecycle_status,
)
from app.services.lifecycle_classification import compute_lifecycle

REF = date(2026, 11, 19)


@pytest.fixture(autouse=True)
def _db():
    os.environ["SCHOLARZONE_DATABASE_URL"] = "sqlite:///:memory:"
    reset_database_connections()
    init_database()
    yield
    reset_database_connections()


def _session():
    return get_session_factory()()


def _allow_sqlite_live(monkeypatch):
    monkeypatch.setattr(closed_deletion, "_target_environment", lambda db: "postgresql")
    monkeypatch.setattr(closed_deletion, "_unknown_fks_after_lock", lambda db: [])


def _closed_scholarship(**overrides):
    values = dict(
        title="Closed Workstream A",
        country="Testland",
        degree="Master",
        funding="Fully Funded",
        status="closed",
        deadline_date=date(2020, 1, 1),
        official_source="Test Org",
        official_source_url="https://example.edu/ws-a",
        application_link="https://apply.example.edu/ws-a",
    )
    values.update(overrides)
    return Scholarship(**values)


def test_canonical_classifier_parity_including_future_cycle():
    cases = [
        (dict(status="closed", deadline_date=date(2020, 1, 1)), "CLOSED"),
        (
            dict(
                status="closed",
                deadline_date=date(2020, 1, 1),
                application_period="opens 2027-12-01",
            ),
            "UPCOMING",
        ),
        (dict(status="open", deadline_date=date(2027, 6, 1)), "OPEN"),
        (dict(status="upcoming", deadline_date=date(2027, 6, 1)), "UPCOMING"),
        (
            dict(
                status="closed",
                deadline_date=date(2020, 1, 1),
                application_period="annually in March",
            ),
            "UPCOMING",
        ),
    ]
    for kwargs, expected in cases:
        obj = _closed_scholarship(**kwargs)
        assert compute_lifecycle(obj, REF).upper() == expected
        assert get_effective_lifecycle_status(obj, REF) == compute_lifecycle(obj, REF).upper()
        assert get_effective_lifecycle_status(obj, REF) == expected

    with _session() as db:
        closed = _closed_scholarship(
            title="Closed", official_source_url="https://example.edu/closed"
        )
        future_closed = _closed_scholarship(
            title="Future cycle",
            official_source_url="https://example.edu/future",
            application_period="opens 2027-12-01",
        )
        open_row = _closed_scholarship(
            title="Open row",
            status="open",
            deadline_date=date(2027, 6, 1),
            official_source_url="https://example.edu/open",
        )
        upcoming_row = _closed_scholarship(
            title="Upcoming row",
            status="upcoming",
            deadline_date=date(2027, 6, 1),
            official_source_url="https://example.edu/upcoming",
        )
        db.add_all([closed, future_closed, open_row, upcoming_row])
        db.commit()
        manifest = build_deletion_manifest(db, reference_date=REF)
        ids = {m.scholarship_id for m in manifest}
        assert ids == {closed.id}


def test_protected_closed_row_is_deleted_with_audited_override_and_idempotent(monkeypatch):
    _allow_sqlite_live(monkeypatch)
    with _session() as db:
        user = User(email="ws-a@example.com", password_hash="x")
        db.add(user)
        db.commit()
        row = _closed_scholarship(deletion_protected=True)
        db.add(row)
        db.commit()
        db.refresh(row)
        sid = row.id

        saved = SavedScholarship(user_id=user.id, scholarship_id=sid)
        app = ApplicationRecord(user_id=user.id, scholarship_id=sid, state="saved")
        plan = StudyPlan(user_id=user.id, title="Plan", scholarship_id=sid)
        db.add_all([saved, app, plan])
        db.commit()
        db.refresh(plan)
        task = StudyPlanTask(
            plan_id=plan.id, title="Task", related_scholarship_id=sid, position=1
        )
        db.add(task)
        db.commit()
        db.refresh(task)

        manifest = build_deletion_manifest(db, reference_date=REF)
        assert len(manifest) == 1
        assert manifest[0].deletion_protected is True
        assert manifest[0].protection_override is True

        report = execute_deletion(db, manifest, dry_run=False, reference_date=REF)
        db.commit()
        assert report.errors == []
        assert report.deleted_scholarships == 1
        assert report.protection_overridden == 1
        assert report.protection_overridden_ids == [sid]
        assert db.get(Scholarship, sid) is None

        db.expire_all()
        assert db.get(SavedScholarship, saved.id).scholarship_id is None
        assert db.get(SavedScholarship, saved.id).scholarship_title_snapshot
        assert db.get(ApplicationRecord, app.id).scholarship_id is None
        assert db.get(ApplicationRecord, app.id).scholarship_name_snapshot
        assert db.get(StudyPlan, plan.id).scholarship_id is None
        assert db.get(StudyPlanTask, task.id).related_scholarship_id is None
        assert db.execute(select(DeletedClosedScholarship)).scalars().all()

        # Idempotent second run: manifest is empty and no extra tombstone.
        second_manifest = build_deletion_manifest(db, reference_date=REF)
        assert second_manifest == []
        second = execute_deletion(db, second_manifest, dry_run=False, reference_date=REF)
        db.commit()
        assert second.deleted_scholarships == 0
        assert len(db.execute(select(DeletedClosedScholarship)).scalars().all()) == 1


def test_dynamic_and_supervisor_dependencies_are_handled(monkeypatch):
    _allow_sqlite_live(monkeypatch)
    with _session() as db:
        db.execute(
            text(
                "CREATE TABLE scholarship_institution_relationships "
                "(id INTEGER PRIMARY KEY, scholarship_id INTEGER NOT NULL)"
            )
        )
        db.execute(
            text(
                "CREATE TABLE faculty_directory_research "
                "(id INTEGER PRIMARY KEY, scholarship_id INTEGER)"
            )
        )
        row = _closed_scholarship()
        db.add(row)
        db.commit()
        db.refresh(row)
        sid = row.id
        db.execute(
            text(
                "INSERT INTO scholarship_institution_relationships (id, scholarship_id) "
                "VALUES (1, :sid)"
            ),
            {"sid": sid},
        )
        db.execute(
            text(
                "INSERT INTO faculty_directory_research (id, scholarship_id) "
                "VALUES (1, :sid)"
            ),
            {"sid": sid},
        )
        db.add(ScholarshipSupervisorApplicability(scholarship_id=sid))
        db.commit()

        manifest = build_deletion_manifest(db, reference_date=REF)
        report = execute_deletion(db, manifest, dry_run=False, reference_date=REF)
        db.commit()
        assert report.errors == []
        assert report.deleted_scholarships == 1
        assert report.deleted_institution_relationships == 1
        assert report.detached_faculty_research == 1
        assert report.deleted_supervisor_applicability == 1
        assert db.execute(
            text("SELECT COUNT(*) FROM scholarship_institution_relationships")
        ).scalar() == 0
        assert db.execute(
            text("SELECT scholarship_id FROM faculty_directory_research WHERE id = 1")
        ).scalar() is None
        assert db.get(Scholarship, sid) is None


def test_failed_transaction_rolls_back_everything(monkeypatch):
    _allow_sqlite_live(monkeypatch)
    with _session() as db:
        row = _closed_scholarship()
        db.add(row)
        db.commit()
        db.refresh(row)
        sid = row.id
        manifest = build_deletion_manifest(db, reference_date=REF)

        def _boom(db_session, scholarship_id):
            raise RuntimeError("forced failure mid-delete")

        monkeypatch.setattr(closed_deletion, "_delete_gate6_evidence", _boom)
        report = execute_deletion(db, manifest, dry_run=False, reference_date=REF)
        assert report.errors
        assert report.deleted_scholarships == 0
        assert report.protection_overridden == 0
        db.expire_all()
        assert db.get(Scholarship, sid) is not None
        assert db.execute(select(DeletedClosedScholarship)).scalars().all() == []


def test_no_archive_path_in_maintenance_and_archive_is_minimal(monkeypatch, tmp_path):
    import inspect
    from app.jobs import scholarzone_maintenance as worker
    from app.services import auto_delete_collector

    worker_source = inspect.getsource(worker)
    assert "delete_exact" not in worker_source
    assert "purged_records_archive" not in worker_source
    assert "build_deletion_manifest" in worker_source
    assert "execute_deletion" in worker_source
    ast_source = __import__("ast").parse(worker_source)
    nested = {
        node.name: __import__("ast").get_source_segment(worker_source, node) or ""
        for node in __import__("ast").walk(ast_source)
        if isinstance(node, __import__("ast").FunctionDef)
        and node.name in ("do_purge_closed", "do_auto_delete_candidate")
    }
    assert "_snapshot_row_payload" not in nested["do_purge_closed"]
    assert "purged_records_archive" not in nested["do_auto_delete_candidate"]
    assert "delete_exact" not in nested["do_auto_delete_candidate"]

    # Even the legacy collector archive writer only emits IDs/counts, never content.
    with _session() as db:
        row = _closed_scholarship(
            title="SECRET_FULL_CONTENT_TITLE",
            is_archived=True,
            archived_at=datetime.now(timezone.utc),
            auto_delete_candidate_since=datetime.now(timezone.utc) - timedelta(days=1),
            verification_status="verified",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        sid = row.id
        archive = tmp_path / "archive.json"
        from app.services.auto_delete_collector import delete_exact
        report = delete_exact(db, [sid], archive_path=archive)
        assert report["deleted"] == [sid]
        raw = archive.read_text(encoding="utf-8")
        assert "SECRET_FULL_CONTENT_TITLE" not in raw
        assert '"parents"' not in raw
        assert '"children"' not in raw
        assert '"records"' not in raw


def test_production_deletion_workflow_is_executable_and_sanitized():
    import yaml

    repo = Path(__file__).resolve().parents[2]
    path = repo / ".github" / "workflows" / "closed-scholarship-purge-execute.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    jobs = data["jobs"]
    for job in jobs.values():
        condition = job.get("if")
        assert condition is not False
        assert str(condition or "").replace(" ", "") not in {"${{false}}", "false"}

    execute = jobs["execute-deletion"]
    assert execute["environment"] == "production"
    steps = execute["steps"]
    for step in steps:
        run = str(step.get("run", ""))
        assert "secrets." not in run
    assert any(
        step.get("env", {}).get("SCHOLARZONE_DATABASE_URL")
        == "${{ secrets.SCHOLARZONE_DATABASE_URL }}"
        for step in steps
    )
    assert any(
        str(step.get("uses", "")).startswith("actions/upload-artifact@")
        and "closed_deletion_report.json" in str(step.get("with", {}))
        for step in steps
    )


def test_worker_classifier_uses_canonical_future_cycle():
    from app.jobs import scholarzone_maintenance as worker

    rows = [
        {
            "id": 1,
            "status": "closed",
            "deadline_date": date(2020, 1, 1),
            "application_period": "opens 2027-12-01",
        },
        {
            "id": 2,
            "status": "open",
            "deadline_date": date(2027, 6, 1),
        },
    ]
    result = worker._classify_lifecycle(rows)
    assert result[1] == compute_lifecycle(rows[0], date.today())
    assert result[2] == compute_lifecycle(rows[1], date.today())
    assert result[1] != "closed" or compute_lifecycle(rows[0], date.today()) == "closed"
