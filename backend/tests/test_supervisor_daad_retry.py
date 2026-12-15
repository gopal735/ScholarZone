"""DAAD bounded retry validation tests (mocked transport)."""

import os

os.environ.setdefault("SCHOLARZONE_ENVIRONMENT", "test")

from unittest.mock import patch

from app.services.official_source_fetcher import OfficialSourceFetchResult
from app.services import supervisor_discovery as worker


def _ok(url):
    return OfficialSourceFetchResult(success=True, status_code=200, final_url=url, content="<html></html>", content_type="text/html")


def _transient(kind="timeout"):
    return OfficialSourceFetchResult(success=False, error_type=kind, error_reason=kind)


def _permanent(kind="not_found", code=404):
    return OfficialSourceFetchResult(success=False, status_code=code, error_type=kind, error_reason=kind)


def test_transient_timeout_retries_and_succeeds(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    calls = {"n": 0}

    def fake_fetch(url):
        calls["n"] += 1
        if calls["n"] == 1:
            return _transient("timeout")
        return _ok(url)

    monkeypatch.setattr(worker, "fetch_official_source", fake_fetch)
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert res is not None and res.success is True
    assert calls["n"] == 2


def test_transient_retries_exhausted_returns_none(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    monkeypatch.setattr(worker, "fetch_official_source", lambda url: _transient("timeout"))
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert res is None


def test_http_429_is_transient_and_retried(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    calls = {"n": 0}

    def fake_fetch(url):
        calls["n"] += 1
        if calls["n"] == 1:
            return OfficialSourceFetchResult(success=False, status_code=429, error_type="rate_limited", error_reason="429")
        return _ok(url)

    monkeypatch.setattr(worker, "fetch_official_source", fake_fetch)
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert res is not None and res.success is True
    assert calls["n"] == 2


def test_http_500_502_503_504_are_transient(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    for code in (500, 502, 503, 504):
        calls = {"n": 0}

        def fake_fetch(url, code=code):
            calls["n"] += 1
            if calls["n"] == 1:
                return OfficialSourceFetchResult(success=False, status_code=code, error_type="server_error", error_reason=str(code))
            return _ok(url)

        monkeypatch.setattr(worker, "fetch_official_source", fake_fetch)
        res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
        assert res is not None and res.success is True, f"code {code}"


def test_http_403_is_permanent_not_retried(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    calls = {"n": 0}

    def fake_fetch(url):
        calls["n"] += 1
        return OfficialSourceFetchResult(success=False, status_code=403, error_type="forbidden", error_reason="403")

    monkeypatch.setattr(worker, "fetch_official_source", fake_fetch)
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert res is None
    assert calls["n"] == 1


def test_http_404_is_permanent_not_retried(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    calls = {"n": 0}

    def fake_fetch(url):
        calls["n"] += 1
        return OfficialSourceFetchResult(success=False, status_code=404, error_type="not_found", error_reason="404")

    monkeypatch.setattr(worker, "fetch_official_source", fake_fetch)
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert res is None
    assert calls["n"] == 1


def test_max_attempts_one_disables_retry(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", lambda host: None)
    calls = {"n": 0}

    def fake_fetch(url):
        calls["n"] += 1
        return _transient("timeout")

    monkeypatch.setattr(worker, "fetch_official_source", fake_fetch)
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=1)
    assert res is None
    assert calls["n"] == 1


def test_rate_limiter_consulted_each_attempt(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: True)
    wait_calls = {"n": 0}

    def wait(host):
        wait_calls["n"] += 1

    monkeypatch.setattr(worker._RATE_LIMITER, "wait_if_needed", wait)
    monkeypatch.setattr(worker, "fetch_official_source", lambda url: _transient("timeout"))
    worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert wait_calls["n"] == 2


def test_robots_disallow_returns_none_without_fetch(monkeypatch):
    monkeypatch.setattr(worker, "_robots_allows", lambda url: False)
    calls = {"n": 0}
    monkeypatch.setattr(worker, "fetch_official_source", lambda url: (_ for _ in ()).throw(Exception("should not fetch")))
    res = worker.polite_fetch("https://www.daad.de/x", max_attempts=2)
    assert res is None
