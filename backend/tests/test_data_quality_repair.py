"""Tests for the deterministic Production data-quality repair service and CLI."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, Scholarship
from app.services import data_quality_repair as repair
from app.services.data_quality_repair import (
    CATEGORY_IMAGE_KIND,
    CATEGORY_IMAGE_METADATA_CLEANUP,
    CATEGORY_MOJIBAKE,
    CATEGORY_PROVIDER_LABEL,
    CATEGORY_STATUS_NORMALIZATION,
    CATEGORY_TRACEBACK,
    CATEGORY_URL_SPACES,
    CATEGORY_VERIFICATION_FLAG,
    AUTHORITATIVE_PROVIDER_LABELS,
    apply_plan,
    build_report,
    plan_repairs,
    plan_row_repairs,
    repair_mojibake_text,
    repair_url_spaces,
)
from scripts import repair_production_data_quality as cli

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "production-data-quality-repair.yml"
REFERENCE_DATE = date(2027, 1, 2)


def corrupt(text: str) -> str:
    return text.encode("utf-8").decode("latin-1")


def scholarship(sid: int = 1, **overrides) -> Scholarship:
    values = dict(
        id=sid,
        title="Programme",
        country="Norway",
        degree="Bachelor",
        funding="Scholarship",
        deadline_precision="month",
        status="open",
        is_archived=False,
        is_verified=True,
        verification_status="active",
        official_source="Official Provider",
        official_source_url=f"https://official.example.org/programme-{sid}",
        eligibility=[],
        benefits=[],
        coverage=[],
        requirements=[],
        documents=[],
        application_method=[],
        departments=[],
        eligible_fields=[],
        eligible_programmes=[],
    )
    values.update(overrides)
    return Scholarship(**values)


class TestMojibakeRepair:
    @pytest.mark.parametrize(
        "clean",
        [
            "Grundförderung für Ausländer:innen",
            "Linköping – applications close 30 March",
            "Appel à projets générique",
            "東京大学",
        ],
    )
    def test_repairs_corrupted_text(self, clean):
        broken = corrupt(clean)
        if broken == clean:
            pytest.skip("character set has no latin-1 mojibake form")
        assert repair_mojibake_text(broken) == (clean, True)

    @pytest.mark.parametrize(
        "safe",
        [
            "Grundförderung für Ausländer:innen",
            "Appel à projets générique",
            "Linköping – applications close 30 March",
            "東京大学",
            "Plain ASCII title",
            "£100 stipend",
            "curly “quotes” and — dashes",
            "",
        ],
    )
    def test_safe_text_is_never_changed(self, safe):
        assert repair_mojibake_text(safe) == (safe, False)

    def test_non_string_passes_through(self):
        assert repair_mojibake_text(None) == (None, False)
        assert repair_mojibake_text(42) == (42, False)

    def test_only_named_fields_are_repaired(self):
        clean = "Grundförderung für Ausländer:innen"
        broken = corrupt(clean)
        row = scholarship(
            1,
            title=broken,
            description=broken,
            deadline_display=broken,
            status="open",
            official_source_url="https://official.example.org/safe",
        )
        plan = plan_row_repairs(row)
        assert plan.updates["title"] == clean
        assert plan.updates["description"] == clean
        assert "deadline_display" not in plan.updates
        assert "status" not in plan.updates
        assert "official_source_url" not in plan.updates

    def test_list_column_items_are_repaired_and_safe_items_kept(self):
        clean = "Linköping"
        broken = corrupt(clean)
        row = scholarship(1, documents=[broken, "Safe text"], eligibility=[broken])
        plan = plan_row_repairs(row)
        assert plan.updates["documents"] == [clean, "Safe text"]
        assert plan.updates["eligibility"] == [clean]
        assert CATEGORY_MOJIBAKE in plan.categories

    def test_all_named_columns_are_covered(self):
        expected_strings = {
            "title",
            "country",
            "degree",
            "funding",
            "description",
            "official_source",
            "eligibility_summary",
            "selection_notes",
            "notes",
            "english_requirement",
            "application_period",
            "duration",
            "region",
        }
        expected_lists = {
            "requirements",
            "eligibility",
            "benefits",
            "coverage",
            "documents",
            "application_method",
            "departments",
            "eligible_fields",
            "eligible_programmes",
        }
        assert set(repair.STRING_COLUMNS) == expected_strings
        assert set(repair.LIST_COLUMNS) == expected_lists
        assert set(repair.URL_COLUMNS) == {
            "official_source_url",
            "official_updates_url",
            "application_link",
            "image_url",
            "image_source_url",
        }


class TestUrlSpaceRepair:
    @pytest.mark.parametrize(
        "value,expected",
        [
            ("https://example.org/a b/c?q=x y", "https://example.org/a%20b/c?q=x%20y"),
            ("http://example.org/path with spaces", "http://example.org/path%20with%20spaces"),
            ("https://example.org/no-spaces", "https://example.org/no-spaces"),
            ("https://example.org/already%20encoded", "https://example.org/already%20encoded"),
            ("ftp://example.org/a b", "ftp://example.org/a b"),
            ("not a url", "not a url"),
            ("", ""),
        ],
    )
    def test_repair_url_spaces(self, value, expected):
        repaired, changed = repair_url_spaces(value)
        assert repaired == expected
        assert changed is (value != expected)

    @pytest.mark.parametrize(
        "column",
        [
            "official_source_url",
            "official_updates_url",
            "application_link",
            "image_url",
            "image_source_url",
        ],
    )
    def test_all_url_columns_are_encoded(self, column):
        overrides = {column: "https://example.org/a b"}
        if column == "image_source_url":
            overrides["image_url"] = "https://example.org/current.png"
        row = scholarship(1, **overrides)
        plan = plan_row_repairs(row)
        assert plan.updates[column] == "https://example.org/a%20b"
        assert CATEGORY_URL_SPACES in plan.categories

    def test_invalid_url_is_not_changed(self):
        row = scholarship(1, official_source_url="ftp://example.org/a b")
        plan = plan_row_repairs(row)
        assert "official_source_url" not in plan.updates


class TestTracebackRemoval:
    TRACEBACK = (
        "Traceback (most recent call last):\n"
        '  File "scrape.py", line 12, in <module>\n'
        "ValueError: bad extraction"
    )

    def test_traceback_entry_removed_without_replacement(self):
        row = scholarship(536, documents=["Transcript", self.TRACEBACK, "Passport"])
        plan = plan_row_repairs(row)
        assert plan.updates["documents"] == ["Transcript", "Passport"]
        assert CATEGORY_TRACEBACK in plan.categories

    def test_only_traceback_entry_leaves_empty_list(self):
        row = scholarship(536, documents=[self.TRACEBACK])
        plan = plan_row_repairs(row)
        assert plan.updates["documents"] == []

    def test_traceback_removed_from_every_list_column(self):
        row = scholarship(536, requirements=[self.TRACEBACK], benefits=["Stipend"])
        plan = plan_row_repairs(row)
        assert plan.updates["requirements"] == []
        assert "benefits" not in plan.updates


class TestVerificationFlag:
    def test_needs_review_true_flag_is_reconciled_to_false(self):
        row = scholarship(202, verification_status="needs_review", is_verified=True)
        plan = plan_row_repairs(row)
        assert plan.updates["is_verified"] is False
        assert CATEGORY_VERIFICATION_FLAG in plan.categories

    @pytest.mark.parametrize(
        "status,flag",
        [
            ("active", True),
            ("needs_review", False),
            ("quarantined", True),
            ("active", False),
        ],
    )
    def test_other_states_are_not_changed(self, status, flag):
        row = scholarship(203, verification_status=status, is_verified=flag)
        plan = plan_row_repairs(row)
        assert "is_verified" not in plan.updates


class TestProviderLabelBackfill:
    @pytest.mark.parametrize(
        "sid,label,url",
        [
            (sid, label, url)
            for sid, (label, url) in AUTHORITATIVE_PROVIDER_LABELS.items()
        ],
    )
    def test_authoritative_label_is_filled(self, sid, label, url):
        row = scholarship(
            sid,
            verification_status="active",
            official_source=None,
            official_source_url=url,
        )
        plan = plan_row_repairs(row)
        assert plan.updates["official_source"] == label
        assert CATEGORY_PROVIDER_LABEL in plan.categories

    def test_blank_label_is_filled(self):
        sid = 31
        label, url = AUTHORITATIVE_PROVIDER_LABELS[sid]
        row = scholarship(
            sid,
            verification_status="active",
            official_source="  ",
            official_source_url=url,
        )
        plan = plan_row_repairs(row)
        assert plan.updates["official_source"] == label

    def test_wrong_url_does_not_fill_label(self):
        sid = 31
        _, url = AUTHORITATIVE_PROVIDER_LABELS[sid]
        row = scholarship(
            sid,
            verification_status="active",
            official_source=None,
            official_source_url=url + "-wrong",
        )
        plan = plan_row_repairs(row)
        assert "official_source" not in plan.updates
        assert CATEGORY_PROVIDER_LABEL not in plan.categories

    def test_wrong_record_id_does_not_fill_label(self):
        _, url = AUTHORITATIVE_PROVIDER_LABELS[31]
        row = scholarship(
            32,
            verification_status="active",
            official_source=None,
            official_source_url=url,
        )
        plan = plan_row_repairs(row)
        assert "official_source" not in plan.updates

    def test_existing_label_is_not_overwritten(self):
        sid = 31
        _, url = AUTHORITATIVE_PROVIDER_LABELS[sid]
        row = scholarship(
            sid,
            verification_status="active",
            official_source="Human curated label",
            official_source_url=url,
        )
        plan = plan_row_repairs(row)
        assert "official_source" not in plan.updates

    def test_unverified_record_is_not_filled(self):
        sid = 31
        _, url = AUTHORITATIVE_PROVIDER_LABELS[sid]
        row = scholarship(
            sid,
            verification_status="quarantined",
            is_verified=False,
            official_source=None,
            official_source_url=url,
        )
        plan = plan_row_repairs(row)
        assert "official_source" not in plan.updates


class TestStatusNormalization:
    def test_null_status_is_set_from_canonical_lifecycle(self):
        row = scholarship(301, status=None, is_archived=True)
        plan = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        assert plan.updates["status"] == "closed"
        assert CATEGORY_STATUS_NORMALIZATION in plan.categories

    def test_non_canonical_status_is_set_from_canonical_lifecycle(self):
        row = scholarship(
            302,
            status="retired",
            deadline_date=date(2027, 1, 1),
            deadline_precision="day",
        )
        plan = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        assert plan.updates["status"] == "closed"
        assert CATEGORY_STATUS_NORMALIZATION in plan.categories

    def test_closing_soon_uses_canonical_stored_enum_value(self):
        row = scholarship(
            303,
            status="retired",
            deadline_date=date(2027, 1, 12),
            deadline_precision="day",
        )
        plan = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        assert plan.updates["status"] == "closing-soon"
        assert CATEGORY_STATUS_NORMALIZATION in plan.categories

    def test_legacy_underscore_status_is_canonicalized(self):
        row = scholarship(
            306,
            status="closing_soon",
            deadline_date=date(2027, 1, 12),
            deadline_precision="day",
        )
        plan = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        assert plan.updates["status"] == "closing-soon"
        assert CATEGORY_STATUS_NORMALIZATION in plan.categories

    @pytest.mark.parametrize(
        "status",
        ["opening", "open", "upcoming", "closing-soon", "closed", "unknown"],
    )
    def test_already_valid_statuses_are_never_modified(self, status):
        row = scholarship(
            304,
            status=status,
            deadline_date=date(2000, 1, 1),
            is_archived=True,
        )
        plan = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        assert "status" not in plan.updates

    def test_status_normalization_is_idempotent(self):
        row = scholarship(
            305,
            status="retired",
            deadline_date=date(2027, 1, 12),
            deadline_precision="day",
        )
        first = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        apply_plan(row, first)
        second = plan_row_repairs(row, reference_date=REFERENCE_DATE)
        assert second.changed is False


class TestImageKindBackfill:
    @pytest.mark.parametrize(
        "overrides,expected",
        [
            ({"image_url": "https://example.org/logo.png"}, "official_logo"),
            (
                {
                    "image_url": "https://example.org/campus.jpg",
                    "image_alt_text": "University Icon",
                },
                "official_logo",
            ),
            (
                {
                    "image_url": "https://example.org/campus.jpg",
                    "image_source_url": "https://example.org/favicon.ico",
                },
                "official_logo",
            ),
            ({"image_url": "https://example.org/campus.jpg"}, "official_media"),
        ],
    )
    def test_missing_kind_is_populated(self, overrides, expected):
        row = scholarship(401, image_kind=None, **overrides)
        plan = plan_row_repairs(row)
        assert plan.updates["image_kind"] == expected
        assert CATEGORY_IMAGE_KIND in plan.categories

    @pytest.mark.parametrize(
        "existing", ["official_banner", "program_image", "official_logo"]
    )
    def test_existing_kind_is_never_overwritten(self, existing):
        row = scholarship(
            402,
            image_url="https://example.org/logo.png",
            image_kind=existing,
        )
        plan = plan_row_repairs(row)
        assert "image_kind" not in plan.updates

    @pytest.mark.parametrize("image_url", [None, "", "   "])
    def test_missing_image_url_does_not_get_a_kind(self, image_url):
        row = scholarship(403, image_url=image_url, image_kind=None)
        plan = plan_row_repairs(row)
        assert "image_kind" not in plan.updates

    def test_image_kind_backfill_is_idempotent(self):
        row = scholarship(
            404,
            image_url="https://example.org/logo.svg",
            image_kind=None,
        )
        first = plan_row_repairs(row)
        apply_plan(row, first)
        assert row.image_kind == "official_logo"
        second = plan_row_repairs(row)
        assert second.changed is False


class TestImageMetadataCleanup:
    def test_stale_metadata_is_cleared_when_image_url_is_missing(self):
        row = scholarship(
            501,
            image_url=None,
            image_verified_at="2026-01-01T00:00:00Z",
            image_source_url="https://example.org/old.png",
            image_source_type="official_university",
            image_kind="official_logo",
            image_alt_text="Old image",
            image_evaluation_status="verified",
            image_evaluated_at="2026-01-01T00:00:00Z",
        )
        plan = plan_row_repairs(row)
        for column in repair.IMAGE_METADATA_COLUMNS:
            assert plan.updates[column] is None
        assert CATEGORY_IMAGE_METADATA_CLEANUP in plan.categories
        assert "image_url" not in plan.updates

    @pytest.mark.parametrize("image_url", [None, "", "   "])
    def test_blank_image_url_is_cleared(self, image_url):
        row = scholarship(
            502,
            image_url=image_url,
            image_verified_at="2026-01-01T00:00:00Z",
            image_kind="official_logo",
        )
        plan = plan_row_repairs(row)
        assert plan.updates["image_verified_at"] is None
        assert plan.updates["image_kind"] is None
        assert CATEGORY_IMAGE_METADATA_CLEANUP in plan.categories

    def test_present_image_metadata_is_never_cleared(self):
        row = scholarship(
            503,
            image_url="https://example.org/current.png",
            image_verified_at="2026-01-01T00:00:00Z",
            image_source_url="https://example.org/current.png",
            image_source_type="official_university",
            image_kind="official_logo",
            image_alt_text="Current image",
            image_evaluation_status="verified",
            image_evaluated_at="2026-01-01T00:00:00Z",
        )
        plan = plan_row_repairs(row)
        assert plan.changed is False
        assert CATEGORY_IMAGE_METADATA_CLEANUP not in plan.categories
        for column in repair.IMAGE_METADATA_COLUMNS:
            assert column not in plan.updates

    def test_missing_metadata_columns_are_skipped(self):
        row = SimpleNamespace(
            id=504,
            status="open",
            image_url=None,
            image_verified_at="2026-01-01T00:00:00Z",
            image_kind="official_logo",
        )
        plan = plan_row_repairs(row)
        assert plan.updates["image_verified_at"] is None
        assert plan.updates["image_kind"] is None
        assert "image_evaluation_status" not in plan.updates
        assert CATEGORY_IMAGE_METADATA_CLEANUP in plan.categories

    def test_cleanup_is_idempotent(self):
        row = scholarship(
            505,
            image_url=None,
            image_verified_at="2026-01-01T00:00:00Z",
            image_kind="official_logo",
        )
        first = plan_row_repairs(row)
        apply_plan(row, first)
        assert row.image_verified_at is None
        assert row.image_kind is None
        second = plan_row_repairs(row)
        assert second.changed is False

    def test_report_emits_sanitized_cleanup_count(self):
        row = scholarship(
            506,
            image_url=None,
            image_verified_at="2026-01-01T00:00:00Z",
            image_source_url="https://example.org/secret.png",
            image_kind="official_logo",
        )
        plans = plan_repairs([row])
        report = build_report(plans, mode="dry-run", applied=False, committed=False)
        category = report["categories"][CATEGORY_IMAGE_METADATA_CLEANUP]
        assert category["count"] == 1
        assert category["ids"] == [506]
        text = json.dumps(report)
        assert "secret.png" not in text
        assert "Official Provider" not in text


class TestIdempotencyAndReport:
    def test_plan_apply_replan_is_idempotent(self):
        row = scholarship(
            31,
            title=corrupt("Grundförderung"),
            verification_status="active",
            official_source=None,
            official_source_url=AUTHORITATIVE_PROVIDER_LABELS[31][1],
            documents=[TestTracebackRemoval.TRACEBACK, "Transcript"],
            application_link="https://example.org/a b",
        )
        first = plan_row_repairs(row)
        assert first.changed is True
        apply_plan(row, first)
        second = plan_row_repairs(row)
        assert second.changed is False
        assert second.updates == {}

    def test_report_contains_counts_and_ids_only(self):
        row = scholarship(
            1,
            title=corrupt("Grundförderung"),
            documents=[TestTracebackRemoval.TRACEBACK],
        )
        plans = plan_repairs([row])
        report = build_report(plans, mode="dry-run", applied=False, committed=False)
        assert report["changed_rows"] == 1
        assert report["categories"][CATEGORY_MOJIBAKE]["ids"] == [1]
        assert report["categories"][CATEGORY_TRACEBACK]["ids"] == [1]
        text = json.dumps(report)
        assert "Grundförderung" not in text
        assert "Traceback" not in text
        assert "https://" not in text


def _seed_database(path: Path) -> None:
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    provider_url = AUTHORITATIVE_PROVIDER_LABELS[31][1]
    with Session(engine) as session:
        session.add_all(
            [
                scholarship(
                    1,
                    title=corrupt("Grundförderung für Ausländer:innen"),
                    official_source_url="https://example.org/a b",
                ),
                scholarship(
                    536,
                    documents=["Transcript", TestTracebackRemoval.TRACEBACK],
                ),
                scholarship(
                    202,
                    verification_status="needs_review",
                    is_verified=True,
                ),
                scholarship(
                    31,
                    verification_status="active",
                    official_source=None,
                    official_source_url=provider_url,
                ),
                scholarship(
                    32,
                    verification_status="active",
                    official_source=None,
                    official_source_url="https://example.org/not-authoritative",
                ),
                scholarship(
                    203,
                    status="retired",
                    deadline_date=date(2000, 1, 1),
                    deadline_precision="day",
                ),
                scholarship(
                    204,
                    status="open",
                    image_url="https://example.org/logo.png",
                    image_kind=None,
                ),
                scholarship(
                    205,
                    status="open",
                    image_url="https://example.org/campus.jpg",
                    image_kind=None,
                ),
            ]
        )
        session.commit()
    engine.dispose()


def _snapshot(path: Path) -> dict[int, dict]:
    engine = create_engine(f"sqlite:///{path}")
    columns = (
        "title",
        "documents",
        "is_verified",
        "official_source",
        "official_source_url",
        "status",
        "deadline_date",
        "fully_funded",
        "tuition_coverage",
        "image_url",
        "image_kind",
    )
    try:
        with Session(engine) as session:
            rows = session.scalars(select(Scholarship).order_by(Scholarship.id)).all()
            return {
                row.id: {column: getattr(row, column) for column in columns}
                for row in rows
            }
    finally:
        engine.dispose()


@pytest.fixture()
def database(tmp_path, monkeypatch):
    path = tmp_path / "repair.db"
    _seed_database(path)
    monkeypatch.setenv("SCHOLARZONE_ENVIRONMENT", "test")
    monkeypatch.setenv("SCHOLARZONE_DATABASE_URL", f"sqlite:///{path}")
    return path, tmp_path


def _read_report(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TestCli:
    def test_dry_run_is_default_and_writes_nothing(self, database):
        path, tmp_path = database
        before = _snapshot(path)
        report_path = tmp_path / "report.json"
        code = cli.main(["--report", str(report_path)])
        assert code == 0
        report = _read_report(report_path)
        assert report["mode"] == "dry-run"
        assert report["applied"] is False
        assert report["committed"] is False
        assert report["changed_rows"] == 7
        assert report["categories"][CATEGORY_MOJIBAKE]["ids"] == [1]
        assert report["categories"][CATEGORY_URL_SPACES]["ids"] == [1]
        assert report["categories"][CATEGORY_TRACEBACK]["ids"] == [536]
        assert report["categories"][CATEGORY_VERIFICATION_FLAG]["ids"] == [202]
        assert report["categories"][CATEGORY_PROVIDER_LABEL]["ids"] == [31]
        assert report["categories"][CATEGORY_STATUS_NORMALIZATION]["ids"] == [203]
        assert report["categories"][CATEGORY_IMAGE_KIND]["ids"] == [204, 205]
        assert _snapshot(path) == before
        text = report_path.read_text(encoding="utf-8")
        assert "Grundförderung" not in text
        assert "Traceback" not in text
        assert "example.org" not in text
        assert "Transcript" not in text

    def test_apply_requires_confirm_production(self, database):
        path, tmp_path = database
        before = _snapshot(path)
        report_path = tmp_path / "report.json"
        code = cli.main(["--apply", "--report", str(report_path)])
        assert code != 0
        assert _snapshot(path) == before
        report = _read_report(report_path)
        assert report["failed"] is True
        assert report["error_type"] == "missing_confirmation"

    def test_apply_repairs_and_second_run_is_idempotent(self, database):
        path, tmp_path = database
        first_report = tmp_path / "first.json"
        code = cli.main(
            [
                "--apply",
                "--confirm-production",
                "--report",
                str(first_report),
            ]
        )
        assert code == 0
        data = _read_report(first_report)
        assert data["mode"] == "apply"
        assert data["applied"] is True
        assert data["committed"] is True
        assert data["changed_rows"] == 7
        rows = _snapshot(path)
        assert rows[1]["title"] == "Grundförderung für Ausländer:innen"
        assert rows[1]["official_source_url"] == "https://example.org/a%20b"
        assert rows[536]["documents"] == ["Transcript"]
        assert rows[202]["is_verified"] is False
        assert rows[31]["official_source"] == AUTHORITATIVE_PROVIDER_LABELS[31][0]
        assert rows[32]["official_source"] is None
        assert rows[203]["status"] == "closed"
        assert rows[204]["image_kind"] == "official_logo"
        assert rows[205]["image_kind"] == "official_media"

        second_report = tmp_path / "second.json"
        code = cli.main(["--report", str(second_report)])
        assert code == 0
        data = _read_report(second_report)
        assert data["changed_rows"] == 0
        assert all(
            category["count"] == 0 for category in data["categories"].values()
        )

        third_report = tmp_path / "third.json"
        code = cli.main(
            [
                "--apply",
                "--confirm-production",
                "--report",
                str(third_report),
            ]
        )
        assert code == 0
        data = _read_report(third_report)
        assert data["changed_rows"] == 0

    def test_failure_rolls_back_the_whole_transaction(self, database, monkeypatch):
        path, tmp_path = database
        before = _snapshot(path)
        original = cli.repair_service.apply_plan
        calls = {"count": 0}

        def failing_apply(row, plan):
            calls["count"] += 1
            if calls["count"] == 2:
                raise RuntimeError("simulated sqlite failure")
            return original(row, plan)

        monkeypatch.setattr(cli.repair_service, "apply_plan", failing_apply)
        report_path = tmp_path / "failed.json"
        code = cli.main(
            [
                "--apply",
                "--confirm-production",
                "--report",
                str(report_path),
            ]
        )
        assert code == 1
        assert calls["count"] == 2
        assert _snapshot(path) == before
        report = _read_report(report_path)
        assert report["failed"] is True
        assert report["error_type"] == "RuntimeError"
        assert "simulated sqlite failure" not in report_path.read_text(encoding="utf-8")

    def test_database_url_is_required(self, monkeypatch, tmp_path):
        monkeypatch.delenv("SCHOLARZONE_DATABASE_URL", raising=False)
        report_path = tmp_path / "missing.json"
        code = cli.main(["--report", str(report_path)])
        assert code != 0
        report = _read_report(report_path)
        assert report["error_type"] == "missing_database_url"


class TestWorkflowContract:
    def _workflow(self) -> tuple[dict, dict]:
        data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        triggers = data.get("on") or data.get(True)
        return data, triggers

    def test_manual_workflow_has_mode_and_confirmation(self):
        data, triggers = self._workflow()
        assert set(triggers) == {"workflow_dispatch"}
        inputs = triggers["workflow_dispatch"]["inputs"]
        assert inputs["mode"]["options"] == ["dry-run", "execute"]
        assert inputs["mode"]["default"] == "dry-run"
        assert inputs["confirm_execution"]["type"] == "boolean"
        assert "EXECUTE DATA QUALITY REPAIR" in inputs["confirmation_phrase"]["description"]
        text = WORKFLOW.read_text(encoding="utf-8")
        assert "refs/heads/master" in text
        assert "github.ref" in text
        assert "EXECUTE DATA QUALITY REPAIR" in text

    def test_workflow_uses_protected_environment_and_env_secret(self):
        data, _ = self._workflow()
        job = data["jobs"]["repair"]
        assert job["environment"] == "production"
        text = WORKFLOW.read_text(encoding="utf-8")
        assert "secrets.SCHOLARZONE_DATABASE_URL" in text
        assert "SCHOLARZONE_DATABASE_URL: ${{ secrets.SCHOLARZONE_DATABASE_URL }}" in text
        assert "psql" not in text
        assert "sql" not in text.lower() or "no sql" in text.lower()

    def test_workflow_runs_fixed_cli_and_uploads_sanitized_report(self):
        data, _ = self._workflow()
        job = data["jobs"]["repair"]
        commands = [
            str(step.get("run", ""))
            for step in job["steps"]
            if isinstance(step, dict)
        ]
        assert any(
            "python -m scripts.repair_production_data_quality" in command
            for command in commands
        )
        assert any(
            "--apply --confirm-production" in command for command in commands
        )
        assert any(
            isinstance(step, dict)
            and str(step.get("uses", "")).startswith("actions/upload-artifact@")
            and "backend/data_quality_repair_report.json"
            == str(step.get("with", {}).get("path"))
            for step in job["steps"]
        )
