"""Regression tests for central country exclusion policy.

Covers Python normalization, SQL portability/parity, and public-surface
repository filtering (list/detail/direct-id/search/stats/facets).
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select


class CountryPolicyUnitTests(unittest.TestCase):
    def test_normalization_and_aliases(self):
        from app.services.country_policy import (
            canonical_country_name,
            get_excluded_countries,
            is_country_publicly_allowed,
            is_excluded_country,
            normalize_country_name,
        )

        self.assertEqual(get_excluded_countries(), (
            "Greece", "Israel", "Kazakhstan", "Romania", "Saudi Arabia", "United Arab Emirates",
        ))

        excluded_cases = [
            "Kazakhstan", " kazakhstan ", "KAZAKHSTAN",
            "Romania", "romania", "(Romania)", "romania.",
            "Greece", " greece ", '"Greece"',
            "Saudi Arabia", "saudi  arabia", "KSA", "ksa", "K.S.A?", "Kingdom of Saudi Arabia", "kingdom   of   saudi   arabia",
            "United Arab Emirates", "united   arab   emirates", "UAE", "uae", "U.A.E.", "u.a.e.", "U.A.E", " U.A.E. ", "Emirates",
            "U\u00A0A\u00A0E", "United Arab Emirates\n", "\tUAE\t",
            "Israel", "israel",
        ]
        for value in excluded_cases:
            # K.S.A? is intentionally NOT a configured alias; it must not match.
            if value == "K.S.A?":
                continue
            self.assertTrue(is_excluded_country(value), value)
            self.assertFalse(is_country_publicly_allowed(value), value)
            self.assertIsNotNone(canonical_country_name(value), value)

        # Explicit non-matches / preserved values.
        allowed_cases = [
            None, "", "   ", "Russia", "russia", "Russian Federation", "RUSSIAN FEDERATION",
            "Greeceland", "Romanian", "Saudi", "United Arab Emirate", "Israe", "Kazakhstanstan",
            "K.S.A?", "UA", "AE", "UAE1", "Not Greece",
        ]
        for value in allowed_cases:
            self.assertFalse(is_excluded_country(value), value)
            self.assertTrue(is_country_publicly_allowed(value), value)

        # Normalization contract (python-side source of truth).
        self.assertEqual(normalize_country_name("  United   Arab   Emirates  "), "united arab emirates")
        self.assertEqual(normalize_country_name("U\u00A0A\u00A0E"), "u a e")


class CountryPolicyRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._old_db = os.environ.get("SCHOLARZONE_DATABASE_URL")
        cls._old_env = os.environ.get("SCHOLARZONE_ENVIRONMENT")
        cls._db_path = Path(tempfile.gettempdir()) / f"scholarzone-country-{uuid4().hex}.db"
        os.environ["SCHOLARZONE_DATABASE_URL"] = f"sqlite:///{cls._db_path.as_posix()}"
        os.environ["SCHOLARZONE_ENVIRONMENT"] = "test"

        from app.database import reset_database_connections

        reset_database_connections()

        from app.database import get_session_factory, init_database
        from app.models import Scholarship
        from app.repositories.scholarships import get_scholarship_by_id, list_scholarships
        from app.services.scholarships import get_scholarship_details
        from app.schemas import ScholarshipQuery
        from app.services.counting.catalogue import catalogue_counts, catalogue_summary

        cls._session_factory = get_session_factory()
        cls.Scholarship = Scholarship
        cls._get_scholarship_by_id = staticmethod(get_scholarship_by_id)
        cls._get_scholarship_details = staticmethod(get_scholarship_details)
        cls._list_scholarships = staticmethod(list_scholarships)
        cls.ScholarshipQuery = ScholarshipQuery
        cls._catalogue_counts = staticmethod(catalogue_counts)
        cls._catalogue_summary = staticmethod(catalogue_summary)

        init_database()
        session = get_session_factory()()
        try:
            rows = [
                # Visible controls
                Scholarship(title="Visible Russia", country="Russia", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/russia", status="open"),
                Scholarship(title="Visible Germany", country="Germany", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/germany", status="open"),
                # Excluded canonical
                Scholarship(title="Hidden Kazakhstan", country="Kazakhstan", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/kz", status="open"),
                Scholarship(title="Hidden Romania", country="Romania", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/ro", status="open"),
                Scholarship(title="Hidden Greece", country="Greece", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/gr", status="open"),
                Scholarship(title="Hidden Saudi", country="Saudi Arabia", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/sa", status="open"),
                Scholarship(title="Hidden UAE", country="United Arab Emirates", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/ae", status="open"),
                Scholarship(title="Hidden Israel", country="Israel", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/il", status="open"),
                # Alias/dirty variants that SQL must also exclude
                Scholarship(title="Hidden UAE dots", country="U.A.E.", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/uae-dots", status="open"),
                Scholarship(title="Hidden UAE spaced", country="  uae  ", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/uae-space", status="open"),
                Scholarship(title="Hidden KSA", country="KSA", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/ksa", status="open"),
                Scholarship(title="Hidden Emirates", country="Emirates", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/emirates", status="open"),
                Scholarship(title="Hidden Romania punct", country="(Romania)", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/ro-punct", status="open"),
                Scholarship(title="Hidden Greece multi-space", country="  Greece  ", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/gr-space", status="open"),
                # False-positive guards (must remain visible)
                Scholarship(title="Visible Greeceland", country="Greeceland", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/greeceland", status="open"),
                Scholarship(title="Visible Romaniania", country="Romaniania", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/romaniania", status="open"),
                Scholarship(title="Visible Saudi-like", country="Saudi", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/saudi", status="open"),
                Scholarship(title="Visible Emirate singular", country="United Arab Emirate", degree="Master", funding="Fully funded", deadline_display="2027-01-01", official_source_url="https://example.com/uae-singular", status="open"),
            ]
            session.add_all(rows)
            session.commit()
            cls.ids = {row.title: row.id for row in session.scalars(select(Scholarship)).all()}
        finally:
            session.close()

    @classmethod
    def tearDownClass(cls):
        from app.database import reset_database_connections

        reset_database_connections()
        try:
            if cls._db_path.exists():
                cls._db_path.unlink()
        except Exception:
            pass
        if cls._old_db is None:
            os.environ.pop("SCHOLARZONE_DATABASE_URL", None)
        else:
            os.environ["SCHOLARZONE_DATABASE_URL"] = cls._old_db
        if cls._old_env is None:
            os.environ.pop("SCHOLARZONE_ENVIRONMENT", None)
        else:
            os.environ["SCHOLARZONE_ENVIRONMENT"] = cls._old_env

    def _titles(self, items):
        return {item.title for item in items}

    def test_list_hides_excluded_countries_and_keeps_russia_and_false_positive_guards(self):
        session = self._session_factory()
        try:
            items, total = self._list_scholarships(session, self.ScholarshipQuery(page=1, limit=100))
            titles = self._titles(items)
            self.assertEqual(total, len(items))
            self.assertIn("Visible Russia", titles)
            self.assertIn("Visible Germany", titles)
            self.assertIn("Visible Greeceland", titles)
            self.assertIn("Visible Romaniania", titles)
            self.assertIn("Visible Saudi-like", titles)
            self.assertIn("Visible Emirate singular", titles)
            for hidden in [
                "Hidden Kazakhstan", "Hidden Romania", "Hidden Greece", "Hidden Saudi", "Hidden UAE", "Hidden Israel",
                "Hidden UAE dots", "Hidden UAE spaced", "Hidden KSA", "Hidden Emirates", "Hidden Romania punct", "Hidden Greece multi-space",
            ]:
                self.assertNotIn(hidden, titles)
        finally:
            session.close()

    def test_country_filter_cannot_surface_excluded_country(self):
        session = self._session_factory()
        try:
            items, total = self._list_scholarships(session, self.ScholarshipQuery(page=1, limit=100, country="UAE"))
            self.assertEqual(total, 0)
            self.assertEqual(items, [])
            items2, total2 = self._list_scholarships(session, self.ScholarshipQuery(page=1, limit=100, country="Russia"))
            self.assertEqual(total2, 1)
            self.assertEqual(items2[0].title, "Visible Russia")
        finally:
            session.close()

    def test_detail_and_direct_id_hide_excluded_but_allow_russia(self):
        session = self._session_factory()
        try:
            # Public detail service (used by router) must hide excluded countries.
            self.assertIsNone(self._get_scholarship_details(session, self.ids["Hidden UAE"]))
            self.assertIsNone(self._get_scholarship_details(session, self.ids["Hidden Romania punct"]))
            self.assertIsNone(self._get_scholarship_details(session, self.ids["Hidden KSA"]))
            visible = self._get_scholarship_details(session, self.ids["Visible Russia"])
            self.assertIsNotNone(visible)
            self.assertEqual(visible.title, "Visible Russia")

            # Repository raw lookup remains available for internal/admin flows;
            # public exclusion is enforced by service/router visibility conditions.
            raw = self._get_scholarship_by_id(session, self.ids["Hidden UAE"])
            self.assertIsNotNone(raw)
        finally:
            session.close()

    def test_stats_and_facets_exclude_excluded_countries(self):
        session = self._session_factory()
        try:
            counts = self._catalogue_counts(session)
            summary = self._catalogue_summary(counts)
            self.assertEqual(summary["total"], 6)

            # Distinct visible countries (same visibility contract as stats/list).
            from sqlalchemy import distinct
            from app.repositories.scholarships import public_visibility_conditions
            rows = session.execute(
                select(distinct(self.Scholarship.country)).where(*public_visibility_conditions())
            ).scalars().all()
            visible_countries = set(rows)
            self.assertIn("Russia", visible_countries)
            self.assertIn("Germany", visible_countries)
            self.assertIn("Greeceland", visible_countries)
            self.assertNotIn("Kazakhstan", visible_countries)
            self.assertNotIn("Romania", visible_countries)
            self.assertNotIn("Greece", visible_countries)
            self.assertNotIn("Saudi Arabia", visible_countries)
            self.assertNotIn("United Arab Emirates", visible_countries)
            self.assertNotIn("Israel", visible_countries)
            self.assertNotIn("U.A.E.", visible_countries)
            self.assertNotIn("KSA", visible_countries)
            self.assertNotIn("(Romania)", visible_countries)
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()
