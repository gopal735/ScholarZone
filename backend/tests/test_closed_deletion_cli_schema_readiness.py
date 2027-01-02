"""Focused schema-readiness tests for the closed-deletion CLI.

The canonical deletion service does not use ``purge_execution_ledger``; the
readiness gate must not block on that unused table. It must still fail closed
when schema the deletion path genuinely requires is absent.
"""

from scripts import closed_deletion_cli


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeConnection:
    def __init__(self, tables):
        self._tables = tables

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, statement):
        return _FakeResult([(table,) for table in self._tables])


class _FakeEngine:
    def __init__(self, tables):
        self._tables = tables

    def connect(self):
        return _FakeConnection(self._tables)


def test_missing_unused_ledger_does_not_block_readiness():
    engine = _FakeEngine({"scholarships", "deleted_closed_scholarships"})

    assert closed_deletion_cli.check_schema_ready(engine) is True


def test_missing_scholarships_fails_closed(capsys):
    engine = _FakeEngine({"deleted_closed_scholarships"})

    assert closed_deletion_cli.check_schema_ready(engine) is False
    assert "scholarships" in capsys.readouterr().out


def test_missing_tombstone_table_fails_closed(capsys):
    engine = _FakeEngine({"scholarships"})

    assert closed_deletion_cli.check_schema_ready(engine) is False
    assert "deleted_closed_scholarships" in capsys.readouterr().out
