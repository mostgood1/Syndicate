"""Pacing and 429 handling for kalshi_combo_capture (pause between pages, Retry-After, `rate_limited` status)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import kalshi_combo_capture as kcc  # noqa: E402
from syndicate.features.shared import kalshi_maker_shadow as ms  # noqa: E402


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_failure():
    ms.LAST_FAILURE.clear()
    yield
    ms.LAST_FAILURE.clear()


def _transport(script):
    calls = []

    def get(path, params=None):
        calls.append(path)
        kind = script[min(len(calls) - 1, len(script) - 1)]
        if kind == "429":
            ms.LAST_FAILURE.clear()
            ms.LAST_FAILURE.update({"path": path, "reason": "http_429", "attempts": 4})
            ms.LAST_RETRY_AFTER_S[0] = 7.0
            return None
        return {"markets": []}

    return get, calls


def test_a_429_is_retried_after_the_retry_after_and_then_succeeds():
    sleeps = []
    get, calls = _transport(["429", "429", "ok"])
    paced = kcc.PacedGet(get, sleep=sleeps.append)
    assert paced("/markets", {}) == {"markets": []}
    assert paced.rate_limited == 2 and len(calls) == 3
    assert 7.0 in sleeps and max(sleeps) <= kcc.RATE_LIMIT_SLEEP_CAP_S  # honours Retry-After (7 > 5*2^0)


def test_a_persistent_429_gives_up_after_the_retry_budget_and_says_so():
    get, calls = _transport(["429"])
    paced = kcc.PacedGet(get, sleep=lambda s: None)
    assert paced("/markets", {}) is None
    assert len(calls) == kcc.DEFAULT_RATE_LIMIT_RETRIES + 1 and paced.last_rate_limited


def test_pause_between_requests_and_off_switch(monkeypatch):
    sleeps = []
    get, _ = _transport(["ok"])
    paced = kcc.PacedGet(get, sleep=sleeps.append)
    paced("/markets", {}); paced("/markets", {})
    assert sleeps == [kcc.DEFAULT_PAGE_PAUSE_S] * 2
    monkeypatch.setenv(kcc.PAGE_PAUSE_ENV, "0")
    sleeps.clear()
    kcc.PacedGet(get, sleep=sleeps.append)("/markets", {})
    assert sleeps == []


def test_slice_unreadable_with_http_429_is_rate_limited_not_an_error():
    exc = kcc.SliceUnreadable("KXMVECROSSCATEGORY0 [1,2] page 1: NoneType (http_429 on /markets after 4 tries)")
    assert "http_429" in str(exc)
