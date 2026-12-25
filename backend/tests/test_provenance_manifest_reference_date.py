import io
import json
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / ".github" / "scripts"))

import verify_preflight_provenance as vpp


def _make_zip(meta):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest_metadata.json", json.dumps(meta))
    return buf.getvalue()


class _Resp:
    def __init__(self, data):
        self._data = data

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _artifact():
    return {
        "name": "deletion-manifest",
        "workflow_run": {"id": 123, "repository": {"full_name": "gopal735/ScholarZone"}},
        "expired": False,
        "id": 1,
        "archive_download_url": "http://example.com/x",
    }


def _patch(monkeypatch, meta):
    monkeypatch.setattr(vpp, "fetch_artifacts", lambda *a, **k: {"artifacts": [_artifact()]})
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=60: _Resp(_make_zip(meta)))


def test_manifest_reference_date_correct_passes(monkeypatch):
    meta = {
        "manifest_hash": "a" * 64,
        "total_closed": 5,
        "schema_version": "1.0",
        "reference_date": "2026-01-01",
    }
    _patch(monkeypatch, meta)
    vpp.verify_manifest_artifact(
        "https://api.github.com",
        "gopal735/ScholarZone",
        "123",
        "token",
        "a" * 64,
        5,
        "1.0",
        "2026-01-01",
    )


def test_manifest_reference_date_wrong_fails(monkeypatch):
    meta = {
        "manifest_hash": "a" * 64,
        "total_closed": 5,
        "schema_version": "1.0",
        "reference_date": "2026-01-02",
    }
    _patch(monkeypatch, meta)
    try:
        vpp.verify_manifest_artifact(
            "https://api.github.com",
            "gopal735/ScholarZone",
            "123",
            "token",
            "a" * 64,
            5,
            "1.0",
            "2026-01-01",
        )
    except vpp.ProvenanceVerificationError:
        return
    raise AssertionError("expected failure on wrong reference date")


def test_manifest_reference_date_missing_in_manifest_fails(monkeypatch):
    meta = {
        "manifest_hash": "a" * 64,
        "total_closed": 5,
        "schema_version": "1.0",
    }
    _patch(monkeypatch, meta)
    try:
        vpp.verify_manifest_artifact(
            "https://api.github.com",
            "gopal735/ScholarZone",
            "123",
            "token",
            "a" * 64,
            5,
            "1.0",
            "2026-01-01",
        )
    except vpp.ProvenanceVerificationError:
        return
    raise AssertionError("expected failure on missing manifest reference date")


def test_manifest_reference_date_wrong_hash_fails(monkeypatch):
    meta = {
        "manifest_hash": "b" * 64,
        "total_closed": 5,
        "schema_version": "1.0",
        "reference_date": "2026-01-01",
    }
    _patch(monkeypatch, meta)
    try:
        vpp.verify_manifest_artifact(
            "https://api.github.com",
            "gopal735/ScholarZone",
            "123",
            "token",
            "a" * 64,
            5,
            "1.0",
            "2026-01-01",
        )
    except vpp.ProvenanceVerificationError:
        return
    raise AssertionError("expected failure on wrong hash")


def test_manifest_reference_date_wrong_count_fails(monkeypatch):
    meta = {
        "manifest_hash": "a" * 64,
        "total_closed": 99,
        "schema_version": "1.0",
        "reference_date": "2026-01-01",
    }
    _patch(monkeypatch, meta)
    try:
        vpp.verify_manifest_artifact(
            "https://api.github.com",
            "gopal735/ScholarZone",
            "123",
            "token",
            "a" * 64,
            5,
            "1.0",
            "2026-01-01",
        )
    except vpp.ProvenanceVerificationError:
        return
    raise AssertionError("expected failure on wrong count")


def test_manifest_reference_date_wrong_schema_fails(monkeypatch):
    meta = {
        "manifest_hash": "a" * 64,
        "total_closed": 5,
        "schema_version": "9.9",
        "reference_date": "2026-01-01",
    }
    _patch(monkeypatch, meta)
    try:
        vpp.verify_manifest_artifact(
            "https://api.github.com",
            "gopal735/ScholarZone",
            "123",
            "token",
            "a" * 64,
            5,
            "1.0",
            "2026-01-01",
        )
    except vpp.ProvenanceVerificationError:
        return
    raise AssertionError("expected failure on wrong schema version")
