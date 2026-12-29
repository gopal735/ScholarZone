"""Mentor structured restoration / PostgreSQL persistence evidence tests.

Covers V17 closure item: Mentor PostgreSQL/structured restoration.

SQLite/API tests always run. PG test is opt-in and requires a disposable
TEST_POSTGRESQL_URL guarded by app.test_db_safety (never SCHOLARZONE_DATABASE_URL).
"""

from __future__ import annotations

import itertools
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, MentorMessage, User  # noqa: E402
from app.services.auth import hash_password  # noqa: E402
from app.test_db_safety import (  # noqa: E402
    validate_disposable_postgres_url,
    verify_disposable_db_identity,
)

PASSWORD = "restore-test-9"
_seq = itertools.count(5000)


def _make_user(db, prefix="restore"):
    u = User(
        email=f"{prefix}{next(_seq)}@example.com",
        password_hash=hash_password(PASSWORD),
        is_active=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _snapshot_payload(total=25):
    items = []
    for i in range(total):
        items.append(
            {
                "scholarship_id": 1000 + i,
                "title": f"Scholarship {i}",
                "country": "Germany",
                "degree": "PhD",
                "funding_classification": "partial",
                "funding_text": "Monthly stipend + insurance",
                "official_source_url": f"https://example.org/s/{i}",
                "verification": "active",
                "knowledge_state": "potential",
                "supporting_fields": ["funding", "degree"],
                "warnings": [],
            }
        )
    return {
        "search_status": "POTENTIAL_MATCHES_FOUND",
        "query_summary": "PhD scholarships in Germany",
        "result_count": total,
        "returned_count": min(20, total),
        "verified_matches": [],
        "potential_matches": items[:20],
        "diagnostics": {"region_candidates": total},
        "pagination": {
            "page": 1,
            "page_size": 20,
            "total": total,
            "total_pages": 2,
            "has_more": True,
            "returned": 20,
        },
        "snapshot_items": items,
        "snapshot_version": 1,
        "answer_schema_version": 1,
    }


def _seed_discovery_message(db, *, user_id: int, conversation_id: int, payload):
    msg = MentorMessage(
        conversation_id=conversation_id,
        user_id=user_id,
        role="assistant",
        content="Found 25 potential scholarship matches (status: POTENTIAL_MATCHES_FOUND).",
        status="completed",
        sequence_number=2,
        request_id=f"req-{uuid.uuid4().hex[:8]}",
        provider="disabled",
        model=None,
        attempt_id=str(uuid.uuid4()),
        discovery_payload=payload,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def _api_client(tmp_path, name="restore.db"):
    engine = create_engine(f"sqlite:///{tmp_path / name}")
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()

    def override_get_db():
        yield session

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return engine, session, previous_override, client


def _teardown(engine, session, previous_override, client):
    client.close()
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    session.close()
    engine.dispose()


def test_structured_restoration_messages_strip_snapshot_and_discovery_pages_restore(tmp_path):
    engine, session, prev, client = _api_client(tmp_path)
    user = _make_user(session)
    other = _make_user(session, prefix="other")
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        login = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert login.status_code == 200, login.text

        conv = client.post("/mentor/conversations", json={"title": "restoration"})
        assert conv.status_code == 201, conv.text
        cid = conv.json()["id"]

        payload = _snapshot_payload(25)
        msg = _seed_discovery_message(session, user_id=user.id, conversation_id=cid, payload=payload)

        listed = client.get(f"/mentor/conversations/{cid}/messages")
        assert listed.status_code == 200, listed.text
        rows = listed.json()
        assert len(rows) == 1
        public = rows[0]["discovery_payload"]
        assert isinstance(public, dict)
        assert public["search_status"] == "POTENTIAL_MATCHES_FOUND"
        assert public["result_count"] == 25
        assert "snapshot_items" not in public
        assert "snapshot_version" not in public
        # Public payload keeps first-page potential matches for UI rendering.
        assert len(public["potential_matches"]) == 20
        assert public["pagination"]["page"] == 1

        page2 = client.get(
            f"/mentor/conversations/{cid}/messages/{msg.id}/discovery",
            params={"page": 2, "page_size": 10},
        )
        assert page2.status_code == 200, page2.text
        body = page2.json()
        assert body["result_count"] == 25
        assert body["returned_count"] == 10
        assert body["pagination"]["page"] == 2
        assert body["pagination"]["page_size"] == 10
        assert body["pagination"]["total"] == 25
        assert body["pagination"]["total_pages"] == 3
        assert body["pagination"]["has_more"] is True
        ids = [m["scholarship_id"] for m in body["potential_matches"]]
        assert ids == list(range(1010, 1020))
        assert "snapshot_items" not in body
        assert "snapshot_version" not in body

        # Ownership enforced on discovery endpoint.
        client.post("/auth/logout")
        client.cookies.clear()
        client.headers.update({"Origin": "http://localhost:5173"})
        login2 = client.post("/auth/login", json={"email": other.email, "password": PASSWORD})
        assert login2.status_code == 200, login2.text
        denied = client.get(f"/mentor/conversations/{cid}/messages/{msg.id}/discovery")
        assert denied.status_code == 404
        assert denied.json()["detail"] == "conversation_not_found"
    finally:
        _teardown(engine, session, prev, client)


def test_historical_discovery_unavailable_for_legacy_or_malformed_payloads(tmp_path):
    engine, session, prev, client = _api_client(tmp_path, name="restore-legacy.db")
    user = _make_user(session, prefix="legacy")
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        assert client.post("/auth/login", json={"email": user.email, "password": PASSWORD}).status_code == 200
        cid = client.post("/mentor/conversations", json={"title": "legacy"}).json()["id"]

        bad_payloads = [
            None,
            {"search_status": "POTENTIAL_MATCHES_FOUND", "potential_matches": [{"scholarship_id": 1}]},
            {"snapshot_version": 1, "snapshot_items": "not-a-list", "result_count": 0},
            {"snapshot_version": 1, "snapshot_items": [{"title": "missing id"}], "result_count": 1},
            {"snapshot_version": 1, "snapshot_items": [{"scholarship_id": 1}, {"scholarship_id": 1}], "result_count": 2},
            {"snapshot_version": 1, "snapshot_items": [{"scholarship_id": 1}], "result_count": 99},
            {"snapshot_version": 2, "snapshot_items": [{"scholarship_id": 1}], "result_count": 1},
        ]
        for payload in bad_payloads:
            msg = _seed_discovery_message(session, user_id=user.id, conversation_id=cid, payload=payload)
            resp = client.get(f"/mentor/conversations/{cid}/messages/{msg.id}/discovery")
            assert resp.status_code == 404, (payload, resp.text)
            assert resp.json()["detail"] == "historical_discovery_unavailable"
    finally:
        _teardown(engine, session, prev, client)


def test_discovery_endpoint_enforces_message_ownership(tmp_path):
    engine, session, prev, client = _api_client(tmp_path, name="restore-owner.db")
    owner = _make_user(session, prefix="owner")
    intruder = _make_user(session, prefix="intruder")
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        assert client.post("/auth/login", json={"email": owner.email, "password": PASSWORD}).status_code == 200
        owner_cid = client.post("/mentor/conversations", json={"title": "owner"}).json()["id"]
        msg = _seed_discovery_message(session, user_id=owner.id, conversation_id=owner_cid, payload=_snapshot_payload(3))

        client.post("/auth/logout")
        client.cookies.clear()
        client.headers.update({"Origin": "http://localhost:5173"})
        assert client.post("/auth/login", json={"email": intruder.email, "password": PASSWORD}).status_code == 200
        intruder_cid = client.post("/mentor/conversations", json={"title": "intruder"}).json()["id"]

        # Wrong conversation owner.
        r1 = client.get(f"/mentor/conversations/{owner_cid}/messages/{msg.id}/discovery")
        assert r1.status_code == 404

        # Correct conversation but wrong message id for that conversation/user.
        r2 = client.get(f"/mentor/conversations/{intruder_cid}/messages/{msg.id}/discovery")
        assert r2.status_code == 404
        assert r2.json()["detail"] == "message_not_found"
    finally:
        _teardown(engine, session, prev, client)


def test_conversation_listing_and_message_access_enforce_ownership(tmp_path):
    engine, session, prev, client = _api_client(tmp_path, name="restore-list-owner.db")
    owner = _make_user(session, prefix="owner")
    intruder = _make_user(session, prefix="intruder")
    try:
        client.headers.update({"Origin": "http://localhost:5173"})
        assert client.post("/auth/login", json={"email": owner.email, "password": PASSWORD}).status_code == 200
        owner_cid = client.post("/mentor/conversations", json={"title": "owner"}).json()["id"]
        owner_msg = _seed_discovery_message(
            session, user_id=owner.id, conversation_id=owner_cid, payload=_snapshot_payload(2)
        )
        owner_messages = client.get(f"/mentor/conversations/{owner_cid}/messages")
        assert owner_messages.status_code == 200
        assert [row["id"] for row in owner_messages.json()] == [owner_msg.id]

        client.post("/auth/logout")
        client.cookies.clear()
        client.headers.update({"Origin": "http://localhost:5173"})
        assert client.post("/auth/login", json={"email": intruder.email, "password": PASSWORD}).status_code == 200
        intruder_cid = client.post("/mentor/conversations", json={"title": "intruder"}).json()["id"]

        listing = client.get("/mentor/conversations")
        assert listing.status_code == 200, listing.text
        assert [row["id"] for row in listing.json()] == [intruder_cid]

        get_conv = client.get(f"/mentor/conversations/{owner_cid}")
        assert get_conv.status_code == 404
        assert get_conv.json()["detail"] == "conversation_not_found"

        get_messages = client.get(f"/mentor/conversations/{owner_cid}/messages")
        assert get_messages.status_code == 404
        assert get_messages.json()["detail"] == "conversation_not_found"

        own_messages = client.get(f"/mentor/conversations/{intruder_cid}/messages")
        assert own_messages.status_code == 200
        assert own_messages.json() == []
    finally:
        _teardown(engine, session, prev, client)


def _require_psql():
    if not shutil.which("psql"):
        pytest.skip("psql not on PATH")


def _admin_url(test_url: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, "/postgres", parts.query, parts.fragment))


def _db_url(test_url: str, dbname: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{dbname}", parts.query, parts.fragment))


def _psql(url: str, sql: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["psql", url, "-At", "-v", "ON_ERROR_STOP=1", "-c", sql],
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.mark.integration
def test_disposable_postgres_mentor_discovery_payload_round_trip(tmp_path):
    """Opt-in: prove JSONB discovery snapshot round-trips on disposable PostgreSQL."""
    _require_psql()
    test_url = os.environ.get("TEST_POSTGRESQL_URL")
    if not test_url:
        pytest.skip("TEST_POSTGRESQL_URL not set")

    allow_flag = os.environ.get("SCHOLARZONE_ALLOW_DESTRUCTIVE_TEST_DB")
    expected_port = int(os.environ.get("TEST_POSTGRESQL_EXPECTED_PORT", "5432"))
    validate_disposable_postgres_url(test_url, allow_flag, expected_port)

    # Never touch app-configured DB.
    app_url = os.environ.get("SCHOLARZONE_DATABASE_URL")
    assert not app_url or test_url != app_url

    admin = _admin_url(test_url)
    suffix = uuid.uuid4().hex[:10]
    dbname = f"sz_mentor_{suffix}"
    db_url = _db_url(test_url, dbname)
    created = False
    engine = None
    try:
        _psql(admin, f'CREATE DATABASE "{dbname}"')
        created = True

        engine = create_engine(db_url)
        with engine.connect() as conn:
            verify_disposable_db_identity(conn, dbname)
        Base.metadata.create_all(bind=engine)

        Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        session = Session()
        try:
            user = User(
                email=f"pgmentor{suffix}@example.com",
                password_hash=hash_password(PASSWORD),
                is_active=True,
            )
            session.add(user)
            session.commit()
            session.refresh(user)

            # Create conversation/message directly to exercise JSONB round-trip.
            from app.services.mentor.conversation_service import create_conversation

            conv = create_conversation(session, user.id, "pg-restore")
            payload = _snapshot_payload(25)
            msg = MentorMessage(
                conversation_id=conv.id,
                user_id=user.id,
                role="assistant",
                content="Found 25 potential scholarship matches (status: POTENTIAL_MATCHES_FOUND).",
                status="completed",
                sequence_number=1,
                request_id="pg-req-1",
                attempt_id=str(uuid.uuid4()),
                discovery_payload=payload,
            )
            session.add(msg)
            session.commit()
            msg_id = msg.id
            conv_id = conv.id
            session.close()

            # New session simulates reload.
            session2 = Session()
            try:
                reloaded = session2.execute(
                    select(MentorMessage).where(MentorMessage.id == msg_id)
                ).scalar_one()
                assert isinstance(reloaded.discovery_payload, dict)
                assert reloaded.discovery_payload["snapshot_version"] == 1
                assert len(reloaded.discovery_payload["snapshot_items"]) == 25
                assert reloaded.discovery_payload["snapshot_items"][10]["scholarship_id"] == 1010

                # Exercise the real restoration endpoint on PG-backed storage.
                def override_get_db():
                    yield session2

                previous_override = app.dependency_overrides.get(get_db)
                app.dependency_overrides[get_db] = override_get_db
                client = TestClient(app)
                try:
                    client.headers.update({"Origin": "http://localhost:5173"})
                    login = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
                    assert login.status_code == 200, login.text

                    listed = client.get(f"/mentor/conversations/{conv_id}/messages")
                    assert listed.status_code == 200
                    public = listed.json()[0]["discovery_payload"]
                    assert "snapshot_items" not in public
                    assert "snapshot_version" not in public

                    page2 = client.get(
                        f"/mentor/conversations/{conv_id}/messages/{msg_id}/discovery",
                        params={"page": 2, "page_size": 10},
                    )
                    assert page2.status_code == 200, page2.text
                    body = page2.json()
                    assert [m["scholarship_id"] for m in body["potential_matches"]] == list(range(1010, 1020))
                    assert body["pagination"]["total_pages"] == 3
                finally:
                    client.close()
                    if previous_override is None:
                        app.dependency_overrides.pop(get_db, None)
                    else:
                        app.dependency_overrides[get_db] = previous_override
            finally:
                session2.close()
        finally:
            pass
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            subprocess.run(
                ["psql", admin, "-v", "ON_ERROR_STOP=1", "-c", f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'],
                capture_output=True,
                text=True,
            )
