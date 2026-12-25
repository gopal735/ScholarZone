import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import get_db
from app.routers.supervisors import router as supervisors_router
from app.routers.supervisors_global import router as supervisors_global_router
from app.services.supervisor_public import SchemaNotReadyError, _missing_schema_error


class FakeUndefinedTable(Exception):
    pass


class FakeUndefinedColumn(Exception):
    pass


def test_missing_schema_error_detects_psycopg3_sqlstate():
    exc = Exception("relation does not exist")
    exc.pgcode = "42P01"
    assert _missing_schema_error(exc) is True


def test_missing_schema_error_detects_missing_column_sqlstate():
    exc = Exception("column does not exist")
    exc.sqlstate = "42703"
    assert _missing_schema_error(exc) is True


def test_missing_schema_error_rejects_unrelated_programming_error():
    exc = Exception("syntax error at or near SELECT")
    exc.pgcode = "42601"
    assert _missing_schema_error(exc) is False


def test_missing_schema_error_unwraps_sqlalchemy():
    class Orig(Exception):
        pgcode = "42P01"

    class Wrapped(Exception):
        pass

    wrapped = Wrapped("wrapped")
    wrapped.orig = Orig("orig")
    assert _missing_schema_error(wrapped) is True

class _DummySession:
    def close(self):
        return None


def _schema_not_ready_client(monkeypatch):
    def _raise_missing(*_args, **_kwargs):
        raise SchemaNotReadyError("official_contacts")

    monkeypatch.setattr("app.routers.supervisors.build_supervisor_list", _raise_missing)

    app = FastAPI()
    app.include_router(supervisors_router)
    app.dependency_overrides[get_db] = lambda: _DummySession()
    return TestClient(app)


def _global_schema_not_ready_client(monkeypatch, target_name: str):
    def _raise_missing(*_args, **_kwargs):
        raise SchemaNotReadyError("scholarship_supervisor_coverage")

    monkeypatch.setattr(f"app.routers.supervisors_global.{target_name}", _raise_missing)
    # The router may resolve the symbol at import time; patch the service too.
    if target_name == "get_coverage_report":
        monkeypatch.setattr("app.services.supervisor_public.get_coverage_report", _raise_missing)

    app = FastAPI()
    app.include_router(supervisors_global_router)
    app.dependency_overrides[get_db] = lambda: _DummySession()
    return TestClient(app)


def test_supervisor_search_route_maps_schema_not_ready_to_503(monkeypatch):
    client = _schema_not_ready_client(monkeypatch)

    response = client.get("/scholarships/1/supervisors?search=prof")

    assert response.status_code == 503
    body = response.json()
    detail = body.get("detail", body)
    assert detail["error_code"] == "schema_not_ready"


def test_supervisor_coverage_report_route_maps_schema_not_ready_to_503(monkeypatch):
    client = _global_schema_not_ready_client(monkeypatch, "get_coverage_report")

    response = client.get("/supervisors/coverage-report")

    assert response.status_code == 503
    body = response.json()
    detail = body.get("detail", body)
    assert detail["error_code"] == "schema_not_ready"


def test_global_supervisor_search_route_maps_schema_not_ready_to_503(monkeypatch):
    client = _global_schema_not_ready_client(monkeypatch, "global_supervisor_search")

    response = client.post("/supervisors/search", json={"query": "machine learning"})

    assert response.status_code == 503
    body = response.json()
    detail = body.get("detail", body)
    assert detail["error_code"] == "schema_not_ready"
