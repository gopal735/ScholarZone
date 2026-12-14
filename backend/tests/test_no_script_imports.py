#!/usr/bin/env python3
"""
Test: No script imports in test files.

Guards against unsafe maintenance script execution being introduced in tests.
Tests should only import from app.*, not from scripts.*.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest


BACKEND_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = BACKEND_ROOT / "tests"


def test_no_script_imports_in_tests():
    """Assert no test file imports from scripts.* modules."""
    violations = []
    
    for test_file in TESTS_DIR.rglob("*.py"):
        if test_file.name == "conftest.py":
            continue
        if test_file.name.startswith("test_") and "script" in test_file.name:
            # Allow tests that are specifically testing scripts
            continue
            
        content = test_file.read_text(encoding="utf-8")
        try:
            tree = ast.parse(content)
        except SyntaxError:
            # Skip files with syntax errors
            continue
            
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("scripts."):
                        violations.append(f"{test_file.relative_to(BACKEND_ROOT)} imports {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.startswith("scripts."):
                    violations.append(f"{test_file.relative_to(BACKEND_ROOT)} imports from {node.module}")
    
    if violations:
        pytest.fail(
            "Tests must not import from scripts.* modules:\n" +
            "\n".join(violations) +
            "\n\nUse app.* imports instead. Scripts are for CLI/admin use only."
        )


def test_no_direct_script_execution_in_tests():
    """Assert no test file executes scripts via subprocess or similar."""
    violations = []
    
    for test_file in TESTS_DIR.rglob("*.py"):
        if test_file.name == "conftest.py":
            continue
            
        content = test_file.read_text(encoding="utf-8")
        
        # Check for subprocess calls to scripts
        forbidden_patterns = [
            'subprocess.run(["python", "-m", "scripts.',
            'subprocess.run(["python", "scripts/',
            'subprocess.run(["scripts/',
            "scripts.__main__",
            "import scripts",
            "from scripts.",
        ]
        
        lines = content.splitlines()
        for i, line in enumerate(lines):
            for pattern in forbidden_patterns:
                if pattern in line and not line.strip().startswith("#"):
                    violations.append(f"{test_file.relative_to(BACKEND_ROOT)}:{i+1}: {line.strip()}")
    
    if violations:
        pytest.fail(
            "Tests must not execute scripts directly:\n" +
            "\n".join(violations) +
            "\n\nUse app.* module imports and test the underlying functions directly."
        )


def test_scripts_not_in_testpaths():
    """Verify pytest.ini testpaths excludes scripts directory."""
    pytest_ini = BACKEND_ROOT / "pytest.ini"
    content = pytest_ini.read_text(encoding="utf-8")
    
    assert "testpaths = tests" in content, (
        "pytest.ini must scope testpaths to 'tests' only to exclude scripts/"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
