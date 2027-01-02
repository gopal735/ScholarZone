"""Regression tests for the read-only Production data-quality monitor."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from sqlalchemy import MetaData, UniqueConstraint, create_engine, select
from sqlalchemy.orm import sessionmaker

from app import database_readonly
from app.models import (
    Base,
    Scholarship,
    ScholarshipReview,
    ScholarshipVerificationHistory,
)
from app.repositories.scholarships import list_scholarships
from app.schemas import FullyFundedFilter, ScholarshipQuery
from app.services.counting.catalogue import catalogue_counts, catalogue_summary
from scripts import production_data_quality_monitor as monitor

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "production-data-quality-monitor.yml"
UTC = timezone.utc


def _future(days: int = 180):
    return datetime.now(UTC).date() + timedelta(days=days)


def _past(days: int = 30):
    return datetime.now(UTC).date() - timedelta(days=days)


def _scholarship(sid: int, **overrides) -> Scholarship:
    values = dict(
        id=sid,
        title=f"Programme {sid}",
        country="Canada",
        degree="Master",
        funding="Fully Funded",
        deadline_precision="day",
        status="open",
        deadline_date=_future(),
        is_archived=False,
        is_verified=True,
        verification_status="active",
        official_source="Official Provider",
        official_source_url=f"https://official.example.org/programme-{sid}",
        fully_funded=None,
        tuition_coverage=None,
        eligibility=["Eligible"],
        benefits=["Benefit"],
        coverage=["Tuition"],
        requirements=["Requirement"],
        documents=["Document"],
        application_method=["Online"],
        departments=["Department"],
        eligible_fields=["Field"],
        eligible_programmes=["Programme"],
        image_url=None,
        image_source_url=None,
        image_source_type=None,
        image_kind=None,
        image_verified_at=None,
    )
    values.update(overrides)
    return Scholarship(**values)


def _review(scholarship_id: int) -> ScholarshipReview:
    return ScholarshipReview(
        scholarship_id=scholarship_id,
        field_name="title",
        current_value="a",
        proposed_value="b",
        conflict_reason="",
        verification_state="active",
        decision="approved",
        source_urls=[],
    )


def _history(scholarship_id: int) -> ScholarshipVerificationHistory:
    return ScholarshipVerificationHistory(
        scholarship_id=scholarship_id,
        field_name="title",
        old_value="a",
        new_value="b",
        change_type="updated",
        verification_status="active",
        evidence_text="verified",
    )


def _seed_clean(session) -> None:
    session.add_all(
        [
            _scholarship(101, fully_funded=True, tuition_coverage=True),
            _scholarship(102, fully_funded=False, tuition_coverage=False),
            _scholarship(103, fully_funded=None, tuition_coverage=None),
            _scholarship(
                104,
                is_archived=True,
                status="closed",
                deadline_date=_past(),
                fully_funded=True,
                tuition_coverage=True,
            ),
            _scholarship(
                105,
                verification_status="quarantined",
                is_verified=False,
                fully_funded=True,
                tuition_coverage=True,
            ),
        ]
    )
    session.add(_review(101))
    session.add(_history(101))
    session.commit()


def _seed_single(session, overrides) -> None:
    values = dict(fully_funded=True, tuition_coverage=True)
    values.update(overrides)
    session.add(_scholarship(301, **values))
    session.commit()


def _seed_anomalies(session) -> None:
    session.add_all(
        [
            _scholarship(
                201,
                eligibility="A researched sentence in the wrong container",
                fully_funded=True,
                tuition_coverage=None,
            ),
            _scholarship(
                202,
                verification_status="needs_review",
                is_verified=True,
                official_source=None,
                official_source_url=None,
            ),
            _scholarship(
                203,
                official_source_url="https://official.example.org/programme-201",
                image_url="https://images.example.org/203.png",
            ),
            _scholarship(
                204,
                status="retired",
                official_source_url=(
                    "https://official.example.org/session;jsessionid=ABC123"
                ),
            ),
            _scholarship(205, status="open", deadline_date=_past(5)),
        ]
    )
    session.add(_review(9999))
    session.add(_history(9999))
    session.commit()


def _metadata_without_unique_constraints() -> MetaData:
    metadata = MetaData()
    for table in Base.metadata.tables.values():
        table.to_metadata(metadata)
    table = metadata.tables["scholarships"]
    for constraint in list(table.constraints):
        if isinstance(constraint, UniqueConstraint):
            table.constraints.discard(constraint)
    for index in list(table.indexes):
        if index.unique:
            table.indexes.discard(index)
    return metadata


def _seed_database(path: Path, seed_fn, *, allow_duplicate_urls: bool = False) -> None:
    engine = create_engine(f"sqlite:///{path}")
    if allow_duplicate_urls:
        _metadata_without_unique_constraints().create_all(engine)
    else:
        Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        seed_fn(session)
    engine.dispose()


def _point_monitor_at(monkeypatch, path: Path) -> None:
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL_RO", f"sqlite:///{path}")
    database_readonly.get_readonly_engine.cache_clear()
    database_readonly.get_readonly_session_factory.cache_clear()


def _clear_readonly_caches() -> None:
    database_readonly.get_readonly_engine.cache_clear()
    database_readonly.get_readonly_session_factory.cache_clear()


@pytest.fixture()
def clean_database(tmp_path, monkeypatch):
    path = tmp_path / "clean.db"
    _seed_database(path, _seed_clean)
    _point_monitor_at(monkeypatch, path)
    try:
        yield path, tmp_path
    finally:
        _clear_readonly_caches()


@pytest.fixture()
def anomaly_database(tmp_path, monkeypatch):
    path = tmp_path / "anomalies.db"
    _seed_database(path, _seed_anomalies, allow_duplicate_urls=True)
    _point_monitor_at(monkeypatch, path)
    try:
        yield path, tmp_path
    finally:
        _clear_readonly_caches()


def _run_monitor(tmp_path: Path) -> tuple[int, dict, Path]:
    report_path = tmp_path / "report.json"
    code = monitor.main(["--report", str(report_path)])
    return code, json.loads(report_path.read_text(encoding="utf-8")), report_path


def _checks_by_name(report: dict) -> dict:
    return {check["name"]: check for check in report["checks"]}


def _row_snapshot(path: Path) -> list[tuple]:
    engine = create_engine(f"sqlite:///{path}")
    factory = sessionmaker(bind=engine)
    try:
        with factory() as session:
            rows = session.execute(
                select(
                    Scholarship.id,
                    Scholarship.status,
                    Scholarship.verification_status,
                    Scholarship.is_verified,
                    Scholarship.official_source_url,
                    Scholarship.fully_funded,
                    Scholarship.tuition_coverage,
                    Scholarship.eligibility,
                    Scholarship.image_url,
                ).order_by(Scholarship.id)
            ).all()
            return [tuple(row) for row in rows]
    finally:
        engine.dispose()


class TestMonitorExitAndReport:
    def test_monitor_exits_zero_on_clean_fixture(self, clean_database):
        path, tmp_path = clean_database
        before = _row_snapshot(path)
        code, report, report_path = _run_monitor(tmp_path)
        assert code == 0
        assert report["passed"] is True
        assert report["severity"] == "info"
        assert report["failed_checks"] == []
        assert report["total_checks"] == len(report["checks"])
        assert all(check["passed"] is True for check in report["checks"])
        assert all(check["count"] == 0 for check in report["checks"])
        assert all(check["sample_ids"] == [] for check in report["checks"])
        assert _row_snapshot(path) == before
        text = report_path.read_text(encoding="utf-8")
        assert "Programme " not in text
        assert "https://" not in text

    def test_monitor_exits_nonzero_on_anomalies_and_names_checks(
        self, anomaly_database
    ):
        path, tmp_path = anomaly_database
        before = _row_snapshot(path)
        code, report, report_path = _run_monitor(tmp_path)
        assert code == 1
        assert report["passed"] is False
        assert report["severity"] == "critical"
        expected = {
            "duplicate_official_source_urls",
            "orphan_scholarship_reviews",
            "orphan_verification_history",
            "invalid_lifecycle_states",
            "verification_status_flag_contradiction",
            "public_missing_official_source",
            "malformed_list_columns",
            "lifecycle_status_contradiction",
            "funding_flag_invariant",
            "session_id_source_urls",
            "image_provenance_contract",
        }
        assert expected.issubset(set(report["failed_checks"]))
        checks = _checks_by_name(report)
        assert 201 in checks["malformed_list_columns"]["sample_ids"]
        assert 201 in checks["funding_flag_invariant"]["sample_ids"]
        assert 202 in checks["verification_status_flag_contradiction"]["sample_ids"]
        assert 202 in checks["public_missing_official_source"]["sample_ids"]
        assert 204 in checks["invalid_lifecycle_states"]["sample_ids"]
        assert 204 in checks["session_id_source_urls"]["sample_ids"]
        assert 205 in checks["lifecycle_status_contradiction"]["sample_ids"]
        assert 203 in checks["image_provenance_contract"]["sample_ids"]
        assert _row_snapshot(path) == before
        text = report_path.read_text(encoding="utf-8")
        assert "Programme 201" not in text
        assert "official.example.org" not in text
        assert "researched sentence" not in text

    def test_monitor_only_uses_readonly_session_and_has_no_mutation_calls(self):
        source = Path(monitor.__file__).read_text(encoding="utf-8")
        assert "get_readonly_session" in source
        assert "os.getenv" not in source
        assert "os.environ" not in source
        for forbidden in (
            "session.commit(",
            "session.add(",
            "session.delete(",
            "bulk_save_objects",
        ):
            assert forbidden not in source


class TestMalformedListColumnsNullRegression:
    def _malformed_check(self, tmp_path, monkeypatch, overrides):
        path = tmp_path / "list-shapes.db"
        _seed_database(path, lambda session: _seed_single(session, overrides))
        _point_monitor_at(monkeypatch, path)
        engine = create_engine(f"sqlite:///{path}")
        factory = sessionmaker(bind=engine)
        try:
            with factory() as session:
                return monitor._malformed_list_columns(
                    session, monitor._public_ids(session)
                )
        finally:
            engine.dispose()
            _clear_readonly_caches()

    def test_null_list_columns_are_valid_empty_state(self, tmp_path, monkeypatch):
        overrides = {column: None for column in monitor.LIST_COLUMNS}
        check = self._malformed_check(tmp_path, monkeypatch, overrides)
        assert check["passed"] is True
        assert check["count"] == 0
        assert check["sample_ids"] == []

    def test_string_list_column_is_still_malformed(self, tmp_path, monkeypatch):
        check = self._malformed_check(
            tmp_path,
            monkeypatch,
            {"eligibility": "A researched sentence in the wrong container"},
        )
        assert check["passed"] is False
        assert check["count"] == 1
        assert check["sample_ids"] == [301]

    def test_other_malformed_list_shape_is_still_malformed(self, tmp_path, monkeypatch):
        check = self._malformed_check(
            tmp_path,
            monkeypatch,
            {"benefits": {"unexpected": "object"}},
        )
        assert check["passed"] is False
        assert check["count"] == 1
        assert check["sample_ids"] == [301]


class TestFullyFundedConsistencyRegression:
    def test_fully_funded_stats_and_filters_stay_consistent(self, clean_database):
        path, _ = clean_database
        engine = create_engine(f"sqlite:///{path}")
        factory = sessionmaker(bind=engine)
        try:
            with factory() as session:
                counts = catalogue_counts(session)
                summary = catalogue_summary(counts)
                totals = {
                    filter_value.value: list_scholarships(
                        session,
                        ScholarshipQuery(
                            fully_funded=filter_value, page=1, limit=1
                        ),
                    )[1]
                    for filter_value in (
                        FullyFundedFilter.TRUE,
                        FullyFundedFilter.FALSE,
                        FullyFundedFilter.UNKNOWN,
                    )
                }
                assert counts["public_total"] == 3
                assert counts["fully_funded"] == 1
                assert summary["fully_funded"] == 1
                assert totals == {"true": 1, "false": 1, "unknown": 1}
                assert sum(totals.values()) == counts["public_total"]
        finally:
            engine.dispose()

    def test_monitor_detects_fully_funded_stats_filter_drift(
        self, clean_database, monkeypatch
    ):
        path, _ = clean_database
        engine = create_engine(f"sqlite:///{path}")
        factory = sessionmaker(bind=engine)
        original_counts = monitor.catalogue_counts

        def drifted_counts(session):
            counts = original_counts(session)
            counts["fully_funded"] = counts.get("fully_funded", 0) + 1
            return counts

        monkeypatch.setattr(monitor, "catalogue_counts", drifted_counts)
        try:
            with factory() as session:
                report = monitor.run_checks(session)
        finally:
            engine.dispose()
        check = _checks_by_name(report)["fully_funded_stats_filter_consistency"]
        assert check["passed"] is False
        assert check["count"] >= 1
        assert report["passed"] is False


class TestWorkflowContract:
    def _workflow(self) -> dict:
        data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        triggers = data.get("on") or data.get(True)
        return data, triggers

    def test_workflow_schedule_dispatch_environment_and_budget(self):
        data, triggers = self._workflow()
        assert "workflow_dispatch" in triggers
        schedule = triggers.get("schedule") or []
        assert schedule and all("cron" in entry for entry in schedule)
        job = data["jobs"]["monitor"]
        assert job["environment"] == "production-readonly"
        assert int(job["timeout-minutes"]) > 0
        assert data["concurrency"]["group"]
        assert data["concurrency"]["cancel-in-progress"] is False

    def test_workflow_uses_only_readonly_secret_and_fixed_command(self):
        data, triggers = self._workflow()
        text = WORKFLOW.read_text(encoding="utf-8")
        assert "secrets.SCHOLARZONE_DATABASE_URL_RO" in text
        assert re.search(
            r"secrets\.SCHOLARZONE_DATABASE_URL(?![A-Za-z0-9_])", text
        ) is None
        assert "inputs." not in text
        assert triggers["workflow_dispatch"] in (None, {})
        job = data["jobs"]["monitor"]
        commands = [
            str(step.get("run", ""))
            for step in job["steps"]
            if isinstance(step, dict)
        ]
        assert any(
            "python -m scripts.production_data_quality_monitor "
            "--report production_data_quality_report.json" in command
            for command in commands
        )
        assert any(
            isinstance(step, dict)
            and str(step.get("uses", "")).startswith("actions/upload-artifact@")
            and "production_data_quality_report.json" in str(step.get("with", {}).get("path"))
            for step in job["steps"]
        )
