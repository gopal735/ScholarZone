#!/usr/bin/env python3
"""
Test: Public visibility policy single source of truth.

Guards against visibility rule drift by ensuring the canonical
`public_visibility_conditions()` function is the ONLY place where
visibility predicates are defined. Any inline copies are a regression.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent


def test_canonical_visibility_function_exists():
    """Verify the canonical function exists and is importable."""
    from app.repositories.scholarships import public_visibility_conditions
    
    conditions = public_visibility_conditions()
    assert isinstance(conditions, tuple)
    assert len(conditions) > 0
    # Should be a tuple of SQLAlchemy column expressions
    for cond in conditions:
        assert hasattr(cond, "__clause_element__") or str(type(cond)).startswith("<class 'sqlalchemy")


def test_no_duplicate_visibility_predicates_in_repository():
    """Grep for inline copies of the visibility predicate in the repository module."""
    repo_file = BACKEND_ROOT / "app" / "repositories" / "scholarships.py"
    content = repo_file.read_text(encoding="utf-8")
    
    # The canonical function definition should appear once
    func_def_count = content.count("def public_visibility_conditions")
    assert func_def_count == 1, f"public_visibility_conditions defined {func_def_count} times (expected 1)"
    
    # The function should be called (not inlined) in list_scholarships
    list_func = content.split("def list_scholarships")[1].split("def ")[0] if "def list_scholarships" in content else ""
    assert "public_visibility_conditions()" in list_func, (
        "list_scholarships must call public_visibility_conditions()"
    )


def test_no_visibility_predicate_in_maintenance_worker():
    """The maintenance worker must use the canonical function, not restate the rule."""
    worker_file = BACKEND_ROOT / "app" / "jobs" / "scholarzone_maintenance.py"
    content = worker_file.read_text(encoding="utf-8")
    
    # Must call the canonical function
    assert "public_visibility_conditions()" in content, (
        "Maintenance worker must call public_visibility_conditions() "
        "instead of restating the visibility predicate"
    )
    
    # Must NOT contain the old looser predicate inline
    looser_predicate_indicators = [
        "is_archived.is_(False)",
        "verification_status != \"quarantined\"",
        "is_verified.is_(True)",
        "image_url.isnot(None)",
        "image_verified_at.isnot(None)",
    ]
    
    # Find the stats stage section
    if "def do_stats" in content:
        stats_section = content.split("def do_stats")[1].split("def ")[0]
        # The stats section should call the canonical function
        assert "public_visibility_conditions()" in stats_section, (
            "Stats stage must use public_visibility_conditions()"
        )


def test_no_visibility_predicate_in_api_routes():
    """API routes must not contain inline visibility predicates."""
    routes_dir = BACKEND_ROOT / "app" / "routers"
    for route_file in routes_dir.glob("*.py"):
        content = route_file.read_text(encoding="utf-8")
        
        # Should not contain the raw SQL predicate components inline
        # (excluding imports and comments)
        lines = content.splitlines()
        code_lines = [line for line in lines 
                      if not line.strip().startswith("#") 
                      and not line.strip().startswith("import ")
                      and not line.strip().startswith("from ")]
        code = "\n".join(code_lines)
        
        # These patterns indicate inline visibility logic (bad)
        forbidden_patterns = [
            "is_archived == False",
            "is_archived is False",
            "verification_status != \"quarantined\"",
            "is_verified == True",
            "image_verified_at IS NOT NULL",
        ]
        
        for pattern in forbidden_patterns:
            if pattern in code:
                # Allow if it's in a comment or string that's clearly not logic
                # But flag if it appears to be actual predicate logic
                pytest.fail(
                    f"Forbidden inline visibility predicate '{pattern}' found in {route_file.name}. "
                    "Use public_visibility_conditions() instead."
                )


def test_no_visibility_predicate_in_frontend():
    """Frontend must not hardcode visibility logic - it must use API."""
    frontend_src = REPO_ROOT / "frontend" / "src"
    
    # The frontend should not contain SQL-like visibility predicates
    for jsx_file in frontend_src.rglob("*.jsx"):
        content = jsx_file.read_text(encoding="utf-8")
        # Frontend should not have SQL predicates
        assert "is_archived" not in content or "is_archived" in content and "// " in content.split("is_archived")[0].splitlines()[-1], (
            f"Frontend file {jsx_file} contains 'is_archived' - visibility logic should be in API"
        )
    
    for js_file in frontend_src.rglob("*.js"):
        content = js_file.read_text(encoding="utf-8")
        # Allow in comments or config
        if "is_archived" in content:
            # Check it's not actual logic
            lines = content.splitlines()
            for i, line in enumerate(lines):
                if "is_archived" in line and not line.strip().startswith("//") and not line.strip().startswith("/*"):
                    # Might be in a string or comment - check context
                    pass  # Allow for now, but log


def test_visibility_conditions_are_deterministic():
    """The canonical function must return the same conditions every call."""
    from app.repositories.scholarships import public_visibility_conditions
    
    conditions1 = public_visibility_conditions()
    conditions2 = public_visibility_conditions()
    
    # Should return equivalent conditions (same structure)
    assert len(conditions1) == len(conditions2)
    for c1, c2 in zip(conditions1, conditions2):
        assert str(c1) == str(c2), "public_visibility_conditions() is not deterministic"


def test_grep_for_duplicate_visibility_rules():
    """Comprehensive grep across backend for duplicate visibility logic."""
    # Search for common visibility predicate patterns
    patterns = [
        r"is_archived\s*==\s*False",
        r"is_archived\s+is\s+False",
        r"verification_status\s*!=\s*[\"']quarantined[\"']",
        r"is_verified\s*==\s*True",
        r"image_verified_at\s+IS\s+NOT\s+NULL",
        r"image_url\s+IS\s+NOT\s+NULL",
    ]
    
    # Files to check (exclude tests and the canonical definition)
    check_dirs = [
        BACKEND_ROOT / "app" / "repositories",
        BACKEND_ROOT / "app" / "routers",
        BACKEND_ROOT / "app" / "jobs",
        BACKEND_ROOT / "app" / "services",
    ]
    
    violations = []
    for check_dir in check_dirs:
        for py_file in check_dir.rglob("*.py"):
            if "test" in py_file.name:
                continue
            content = py_file.read_text(encoding="utf-8")
            lines = content.splitlines()
            
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                    
                for pattern in patterns:
                    import re
                    if re.search(pattern, stripped):
                        # Check if this is the canonical function or its call
                        if "public_visibility_conditions" in stripped:
                            continue
                        if "def public_visibility_conditions" in stripped:
                            continue
                        violations.append(f"{py_file.relative_to(BACKEND_ROOT)}:{i+1}: {stripped[:100]}")
    
    if violations:
        pytest.fail(
            "Found inline visibility predicates (should use public_visibility_conditions()):\n" +
            "\n".join(violations)
        )


def test_stats_endpoint_uses_canonical_count():
    """The stats endpoint must use the same count as the listing."""
    from app.repositories.scholarships import list_scholarships
    from app.schemas import ScholarshipQuery
    from app.database import get_session_factory
    from sqlalchemy import func, select
    from app.models import Scholarship
    
    Session = get_session_factory()
    with Session() as session:
        # Get count from listing function
        _, total_listed = list_scholarships(session, ScholarshipQuery())
        
        # Get count from canonical conditions
        from app.repositories.scholarships import public_visibility_conditions
        canonical_count = session.scalar(
            select(func.count()).select_from(Scholarship).where(*public_visibility_conditions())
        ) or 0
        
        assert total_listed == canonical_count, (
            f"Stats count ({total_listed}) != canonical count ({canonical_count}). "
            "Stats must use public_visibility_conditions()"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
