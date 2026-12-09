"""`public_get_json` names why it gave up (2026-12-09): kalshi_combo_capture could log only `NoneType`."""
import urllib.error

from syndicate.features.shared import kalshi_maker_shadow as ms


def test_a_failed_get_records_status_path_and_attempts(monkeypatch):
    def boom(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(ms.urllib.request, "urlopen", boom)
    monkeypatch.setattr(ms.time, "sleep", lambda s: None)
    assert ms.public_get_json("/markets", {"cursor": "secret-ish", "limit": 1}) is None
    assert ms.LAST_FAILURE == {"path": "/markets", "reason": "http_429", "attempts": 4}


def test_a_404_is_recorded_once_and_not_retried(monkeypatch):
    calls = []

    def missing(request, timeout=None):
        calls.append(1)
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(ms.urllib.request, "urlopen", missing)
    assert ms.public_get_json("/series/X") is None
    assert len(calls) == 1 and ms.LAST_FAILURE["reason"] == "http_404"
