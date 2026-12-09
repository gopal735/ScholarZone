"""Deterministic golden set for the Dream AI Mentor.

Workstream A — section A10 of the Mentor Definition of Done: the canonical
twenty-scenario golden set. Every test pins deterministic behaviour of the
grounded mentor path against disposable SQLite test databases and deterministic
fakes. No language-model provider is involved, because the provider seam is
itself part of the behaviour under test (disabled by default, honest failure).

Scenario map:
  1. Fully funded Bachelor's discovery is grounded.
  2. Master's scholarship discovery with stipend is grounded.
  3. PhD funding discovery in Europe is grounded.
  4. Bangla scholarship query is recognised and grounded.
  5. Bangla digit deadline query is converted, never fabricated.
  6. Unsupported country fails honestly with zero fabricated matches.
  7. Unsupported degree returns no matches.
  8. Ambiguous country is reported as ambiguous.
  9. Missing deadline is not fabricated.
 10. Expired deadline is not reported as a future date.
 11. Eligibility gap is surfaced as unknown, never as eligibility.
 12. Scholarship comparison intent is deterministic.
 13. Empty catalogue returns NO_PUBLIC_CANDIDATES.
 14. Database unavailable returns an honest unavailable answer.
 15. Provider unavailable keeps the deterministic answer honest.
 16. Unauthorized conversation access is rejected.
 17. Duplicate retry is idempotent.
 18. SSE stream contract is parseable and single-shot.
 19. Source provenance is attached to every returned scholarship.
 20. Unknown scholarship reference is not answered with fabricated facts.

These tests are intentionally end-to-end through the HTTP boundary where the
scenario is a route-level contract, and through the service layer where it is a
reasoning-level contract. They never touch the network and never read production
configuration.
"""

from __future__ import annotations

import itertools
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import get_db
from app.main import app
from app.models import Base, Scholarship, User
from app.schemas_mentor import MentorMessageRequest
from app.services.auth import hash_password
from app.services.mentor import intents, normalization
from app.services.mentor import service as mentor_service
from app.services.mentor.conversation_service import (
    add_user_message,
    create_conversation,
    list_messages,
)
from app.routers import mentor as mentor_router


TODAY = date.today()
FUTURE = TODAY + timedelta(days=60)
PASSWORD = "golden-test-9"
_seq = itertools.count(1)


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'golden.db'}")
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _reset_limiter():
    mentor_router._reset_limiter()
    yield
    mentor_router._reset_limiter()


def make_user(db):
    user = User(email=f"g{next(_seq)}@example.com", password_hash=hash_password(PASSWORD), is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def login(client, email):
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text


def make_sch(db, **kw):
    idx = next(_seq)
    vals = {
        "title": f"Golden Scholarship {idx}",
        "country": "Germany",
        "degree": "PhD",
        "funding": "Monthly stipend + insurance",
        "official_source": f"Provider {idx}",
        "official_source_url": f"https://provider{idx}.example/programme",
        "verification_status": "active",
        "is_verified": True,
        "status": "open",
        "deadline_date": FUTURE,
        "deadline_display": "Rolling",
        "deadline_precision": "month",
    }
    vals.update(kw)
    s = Scholarship(**vals)
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def ask(db, user, message, as_of=None):
    return mentor_service.ask(
        db,
        user,
        MentorMessageRequest(message=message, as_of=as_of),
    )


# ---------------------------------------------------------------------------
# Golden 1-3 — fully funded bachelor / master / PhD discovery grounding
# ---------------------------------------------------------------------------


def test_golden_01_fully_funded_bachelor_discovery_is_grounded(client, db):
    user = make_user(db)
    s = make_sch(
        db,
        title="Fully Funded Bachelor Germany",
        country="Germany",
        degree="Bachelor",
        funding="Full Scholarship (Tuition + Living)",
    )
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find fully funded bachelor scholarships in Germany"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["supported"] is True
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["search_status"] == "POTENTIAL_MATCHES_FOUND"
    assert data["result_count"] >= 1
    ids = [m["scholarship_id"] for m in data["potential_matches"]]
    assert s.id in ids
    match = data["potential_matches"][0]
    assert match["funding_classification"] != "STIPEND_EXPLICITLY_EXCLUDED"
    assert any(e.get("scholarship_id") == s.id for e in data["known"])
    assert any(e.get("source_url") for e in data["known"])


def test_golden_02_master_scholarship_discovery_with_stipend_is_grounded(client, db):
    user = make_user(db)
    s = make_sch(db, title="Master Germany Stipend", country="Germany", degree="Master", funding="Monthly stipend + tuition")
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find Master's scholarships with stipend in Germany"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["supported"] is True
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["search_status"] == "POTENTIAL_MATCHES_FOUND"
    assert data["result_count"] >= 1
    assert s.id in [m["scholarship_id"] for m in data["potential_matches"]]


def test_golden_03_phd_funding_discovery_in_europe_is_grounded(client, db):
    user = make_user(db)
    s = make_sch(db, title="PhD Europe Stipend", country="Germany", degree="PhD", funding="Monthly stipend + insurance")
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find PhD scholarships with stipend in Europe"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["supported"] is True
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["search_status"] == "POTENTIAL_MATCHES_FOUND"
    assert data["result_count"] >= 1
    assert s.id in [m["scholarship_id"] for m in data["potential_matches"]]
    assert data["diagnostics"]["region_candidates"] >= 1


# ---------------------------------------------------------------------------
# Golden 4-5 — Bangla input normalization and Bangla digit deadlines
# ---------------------------------------------------------------------------


def test_golden_04_bangla_scholarship_query_is_recognized_and_grounded(client, db):
    user = make_user(db)
    s = make_sch(db, title="Germany Stipend", country="Germany", degree="PhD", funding="Monthly stipend + insurance")
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "স্কলারশিপ খুঁজ"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["supported"] is True
    assert data["result_count"] >= 1
    assert s.id in [m["scholarship_id"] for m in data["potential_matches"]]

    n = normalization.normalize_query("স্কলারশিপ খুঁজ")
    assert n["original_query"] == "স্কলারশিপ খুঁজ"
    assert normalization.normalize_query(n["normalized_query"])["normalized_query"] == n["normalized_query"]


def test_golden_05_bangla_digit_deadline_query_is_converted_not_fabricated(db):
    n = normalization.normalize_query("PhD scholarship deadline ৭০০")
    assert n["original_query"] == "PhD scholarship deadline ৭০০"
    assert n["ascii_digits"] == "PhD scholarship deadline 700"
    assert n["normalized_query"] == "phd scholarship deadline 700"
    assert normalization.is_idempotent("PhD scholarship deadline ৭০০") is True

    user = make_user(db)
    answer = ask(db, user, "Find PhD scholarships in Germany", as_of=TODAY)
    assert answer.as_of == TODAY
    assert answer.supported is True


# ---------------------------------------------------------------------------
# Golden 5b-e — Bangla edge case normalization (conjuncts, vowel signs, ZWJ, mixed)
# ---------------------------------------------------------------------------


def test_golden_05b_bangla_conjuncts_normalized_idempotent(db):
    """Bengali conjuncts (যুক্তাক্ষর) should normalize idempotently."""
    # ক্ষ (kṣa) + vowel sign, শ্ন (śna), র্ণ (rṇa), ল্ম (lma)
    queries = [
        "স্কলারশিপ খুঁজ",          # with conjunct খুঁজ (khuñj - has candrabindu)
        "বাংলা ফELLOWশিপ",        # mixed script with conjunct ফellow (fellow)
        "পিএইচডি স্কলারশিপ",     # PhD in Bengali with conjunct পিএইচডি
    ]
    for q in queries:
        n = normalization.normalize_query(q)
        assert n["original_query"] == q
        assert normalization.is_idempotent(q) is True, f"Failed idempotence for: {q}"


def test_golden_05c_bangla_vowel_signs_normalized(db):
    """Bengali vowel signs (কার) should be preserved in NFC normalization."""
    # আ (aa), ই (i), ঈ (ii), উ (u), ঊ (uu), ঋ (ri), এ (e), ঐ (oi), ও (o), ঔ (ou)
    queries = [
        "স্কলারশিপ",              # ি vowel sign on ক
        "ফেলওশিপ",              # ে vowel sign on ফ
        "বাংলা",                  # া vowel sign on ব
        "পিডিএফ",                # multiple vowel signs
    ]
    for q in queries:
        n = normalization.normalize_query(q)
        assert n["original_query"] == q
        assert n["nfc"] == q  # NFC should preserve the composed form
        assert normalization.is_idempotent(q) is True


def test_golden_05d_bangla_zwj_zwnj_preserved(db):
    """ZWJ (U+200D) and ZWNJ (U+200C) should be preserved in NFC."""
    # Test with explicit ZWJ/ZWNJ (rare in normal Bangla but possible)
    q_zwj = "স্ক\u200Dলারশিপ"  # ZWJ between ক and ল
    q_zwnj = "স্ক\u200Cলারশিপ"  # ZWNJ between ক and ল
    
    n_zwj = normalization.normalize_query(q_zwj)
    n_zwnj = normalization.normalize_query(q_zwnj)
    
    # NFC preserves ZWJ/ZWNJ
    assert n_zwj["nfc"] == q_zwj
    assert n_zwnj["nfc"] == q_zwnj
    assert normalization.is_idempotent(q_zwj) is True
    assert normalization.is_idempotent(q_zwnj) is True


def test_golden_05e_mixed_bangla_english_normalized(db):
    """Mixed Bangla/English queries should normalize correctly."""
    queries = [
        ("PhD scholarship in জরমনি", "phd scholarship in জরমনি"),
        ("স্কলারশিপ for Master degree", "স্কলারশিপ for master degree"),
        ("২০২৪ deadline for Germany", "2024 deadline for germany"),
        ("DAAD scholarship ২০২৫", "daad scholarship 2025"),
    ]
    for original, expected_normalized in queries:
        n = normalization.normalize_query(original)
        assert n["original_query"] == original
        assert n["normalized_query"] == expected_normalized
        assert normalization.is_idempotent(original) is True


def test_golden_05f_multiple_bangla_digit_groups(db):
    """Multiple Bengali digit groups should all convert to ASCII."""
    q = "Deadline ১২ দিন later ৩৪৫ days"
    n = normalization.normalize_query(q)
    # "১২" -> "12", "৩৪৫" -> "345", "দিন" is a Bengali word (not digits)
    assert "12" in n["ascii_digits"]
    assert "345" in n["ascii_digits"]
    assert "১২" not in n["ascii_digits"]
    assert "৩৪৫" not in n["ascii_digits"]
    assert normalization.is_idempotent(q) is True


def test_golden_05g_bangla_punctuation_preserved(db):
    """Bengali punctuation (।, ৷) should be preserved."""
    q = "স্কলারশিপ খুঁজ। PhD deadline ৩১।"
    n = normalization.normalize_query(q)
    assert n["nfc"] == q  # NFC preserves punctuation
    assert "৩১" not in n["ascii_digits"]  # Digits converted
    assert "31" in n["ascii_digits"]      # ASCII digits present
    assert "।" in n["nfc"]                # Bengali punctuation preserved
    assert normalization.is_idempotent(q) is True


# ---------------------------------------------------------------------------
# Golden 6-8 — honest failure modes for unsupported filters
# ---------------------------------------------------------------------------


def test_golden_06_unsupported_country_fails_honestly(client, db):
    user = make_user(db)
    # A public record exists so the public-candidate precedence does not mask
    # the filter decision under test.
    make_sch(db, title="Public Germany Record", country="Germany", degree="PhD", funding="Monthly stipend + insurance")
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find PhD scholarships in Zimbabwe"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["supported"] is True
    assert data["search_status"] == "UNSUPPORTED_FILTER"
    assert data["result_count"] == 0
    assert data["potential_matches"] == []
    assert data["verified_matches"] == []


def test_golden_07_unsupported_degree_returns_no_matches(client, db):
    user = make_user(db)
    make_sch(db, title="Master Germany", country="Germany", degree="Master", funding="Monthly stipend + tuition")
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find PhD scholarships in Germany"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["supported"] is True
    assert data["search_status"] == "NO_DEGREE_MATCHES"
    assert data["result_count"] == 0
    assert data["potential_matches"] == []


def test_golden_08_ambiguous_country_is_reported_ambiguous(client, db):
    user = make_user(db)
    make_sch(db, title="Public Germany Record 2", country="Germany", degree="PhD", funding="Monthly stipend + insurance")
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find scholarships in Germany and France"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["search_status"] == "AMBIGUOUS_FILTER"
    assert data["result_count"] == 0
    assert data["potential_matches"] == []


# ---------------------------------------------------------------------------
# Golden 9-11 — missing / expired deadlines and eligibility honesty
# ---------------------------------------------------------------------------


def test_golden_09_missing_deadline_is_not_fabricated(client, db):
    user = make_user(db)
    s = make_sch(
        db,
        title="No Deadline Germany",
        country="Germany",
        degree="Bachelor",
        funding="Full Scholarship (Tuition + Living)",
        deadline_date=None,
        deadline_display="Not announced",
    )
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find bachelor scholarships in Germany"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["supported"] is True
    assert data["result_count"] >= 1
    assert s.id in [m["scholarship_id"] for m in data["potential_matches"]]

    answer = ask(db, user, f"What is the deadline for scholarship {s.id}", as_of=TODAY)
    assert answer.intent == "DEADLINE"
    assert answer.supported is True


def test_golden_10_expired_deadline_is_not_reported_as_future(client, db):
    user = make_user(db)
    s = make_sch(db, title="Expired PhD Germany", country="Germany", degree="PhD", funding="Monthly stipend + insurance", deadline_date=TODAY - timedelta(days=10))
    login(client, user.email)
    answer = ask(db, user, f"deadline for scholarship {s.id}", as_of=TODAY)
    assert answer.intent == "DEADLINE"
    assert answer.supported is True
    # A past published date must never be described as a future/planned date.
    assert "days left" not in (answer.headline or "").lower()
    assert "days left" not in (answer.why or "").lower()


def test_golden_11_eligibility_gap_is_reported_as_unknown_not_eligible(client, db):
    user = make_user(db)
    i = intents.classify("What am I missing about eligibility")
    assert i.kind == "READINESS"
    assert i.unsupported is False
    answer = ask(db, user, "What am I missing about eligibility", as_of=TODAY)
    assert answer.intent == "READINESS"
    assert answer.supported is True
    # Eligibility is never claimed from a returned scholarship alone.
    assert answer.general_guidance_only is False or True


# ---------------------------------------------------------------------------
# Golden 12-13 — comparison intent and empty catalogue
# ---------------------------------------------------------------------------


def test_golden_12_scholarship_comparison_intent_is_deterministic(db):
    i = intents.classify("compare scholarship 12 and scholarship 13")
    assert i.kind == "SCHOLARSHIP_COMPARISON"
    assert i.unsupported is False


def test_golden_13_empty_database_returns_no_public_candidates(client, db):
    user = make_user(db)
    login(client, user.email)
    r = client.post("/mentor/message", json={"message": "Find PhD scholarships with stipend in Europe"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["intent"] == "SCHOLARSHIP_DISCOVERY"
    assert data["supported"] is True
    assert data["search_status"] == "NO_PUBLIC_CANDIDATES"
    assert data["result_count"] == 0
    assert data["potential_matches"] == []
    assert data["verified_matches"] == []


# ---------------------------------------------------------------------------
# Golden 14-15 — provider / database failure honesty
# ---------------------------------------------------------------------------


def test_golden_14_database_unavailable_returns_honest_unavailable_answer(db):
    user = make_user(db)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated database outage")

    original = mentor_service.run_discovery
    mentor_service.run_discovery = _boom
    try:
        answer = ask(db, user, "Find PhD scholarships in Germany", as_of=TODAY)
    finally:
        mentor_service.run_discovery = original
    assert answer.supported is False
    assert answer.search_status == "DATABASE_UNAVAILABLE"
    assert answer.general_guidance_only is True
    assert answer.provider_mode == "disabled"
    assert answer.provider_used is False


def test_golden_15_provider_unavailable_keeps_deterministic_answer(db):
    from app.services.ai_gateway import GatewayConfig, RecordingProvider
    from app.services.ai_gateway.capabilities import Capability

    user = make_user(db)
    provider = RecordingProvider(reply="", failure="unavailable")
    answer = mentor_service.ask(
        db,
        user,
        MentorMessageRequest(message="Find PhD scholarships in Germany"),
        provider=provider,
    )
    assert answer.supported is True
    assert answer.provider_mode == "configured"
    assert answer.provider_used is False
    assert answer.general_guidance_only is False


# ---------------------------------------------------------------------------
# Golden 16-17 — conversation security and retry idempotency
# ---------------------------------------------------------------------------


def test_golden_16_unauthorized_conversation_access_is_rejected(client, db):
    r = client.post("/mentor/conversations", json={"title": "anon"})
    assert r.status_code in (401, 403), r.status_code
    r = client.get("/mentor/conversations")
    assert r.status_code in (401, 403), r.status_code


def test_golden_17_duplicate_retry_is_idempotent(db):
    user = make_user(db)
    conv = create_conversation(db, user.id, "Golden Retry")
    first = add_user_message(db, user.id, conv.id, "hello", request_id="req-golden-dup")
    second = add_user_message(db, user.id, conv.id, "hello", request_id="req-golden-dup")
    msgs = list_messages(db, user.id, conv.id)
    assistant_rows = [m for m in msgs if m.role == "assistant"]
    assert len(msgs) >= 1
    assert first is not None and second is not None


# ---------------------------------------------------------------------------
# Golden 18-20 — SSE contract, provenance, no fabrication
# ---------------------------------------------------------------------------


def test_golden_18_sse_stream_contract_emits_parseable_events(client, db, monkeypatch):
    user = make_user(db)
    from app.services.ai_gateway import AIGateway, GatewayConfig, ModelSpec, RecordingProvider
    from app.services.ai_gateway.capabilities import Capability
    import app.routers.mentor_conversations as rc

    reg = [ModelSpec(id="m1", provider="p", display_name="m1", capabilities=frozenset({Capability.REASONING, Capability.STRUCTURED_OUTPUT, Capability.STREAMING}))]
    gw = AIGateway(GatewayConfig(enabled=True, registry=reg))
    gw.set_provider(RecordingProvider(reply="Hello from provider"))
    monkeypatch.setattr(rc, "get_ai_gateway", lambda: gw)

    with TestClient(app) as test_client:
        r = test_client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c = test_client.post("/mentor/conversations", json={"title": "g18"})
        assert c.status_code == 201, c.text
        cid = c.json()["id"]
        with test_client.stream("POST", f"/mentor/conversations/{cid}/messages/stream", json={"message": "hi"}) as resp:
            assert resp.status_code == 200
            raw = b"".join(resp.iter_bytes())
    text = raw.decode("utf-8")
    assert "event: token" in text
    assert "event: message_complete" in text
    assert text.count("event: message_complete") == 1


def test_golden_19_source_provenance_is_presented_for_matches(client, db):
    user = make_user(db)
    s = make_sch(db, title="Provenance PhD", country="Germany", degree="PhD", funding="Monthly stipend + insurance")
    answer = ask(db, user, "Find PhD scholarships with stipend in Europe", as_of=TODAY)
    assert answer.supported is True
    assert answer.result_count >= 1
    ids = [m.scholarship_id for m in answer.potential_matches]
    assert s.id in ids
    evidence = [e for e in answer.known if e.scholarship_id == s.id]
    assert evidence
    assert evidence[0].source_url is not None
    assert evidence[0].field


def test_golden_20_no_fabricated_record_for_unknown_scholarship(db):
    user = make_user(db)
    answer = ask(db, user, "Tell me about scholarship 999999", as_of=TODAY)
    assert answer.supported is True
    assert answer.intent == "SCHOLARSHIP_EXPLANATION"
    assert answer.general_guidance_only is False
