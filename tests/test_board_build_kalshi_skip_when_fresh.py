"""Board-build child skips the inline Kalshi refresh when the venue loop's artifact is fresh
(lane portfolio-monitor, 2026-12-08). `SYNDICATE_BOARD_BUILD_KALSHI_SKIP_WHEN_FRESH`, absent = off."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipeline import venue_odds_loop as vol
from pipeline.intelligence_state import _board_build_kalshi_inline
from syndicate.features.shared import refresh_state_store

ENV = "SYNDICATE_BOARD_BUILD_KALSHI_SKIP_WHEN_FRESH"


def _stamp(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for key in (ENV, "SYNDICATE_BOARD_BUILD_KALSHI_INLINE", "SYNDICATE_BOARD_BUILD_KALSHI_FRESH_SECONDS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(vol, "_thread", None, raising=False)


def _artifact(monkeypatch, state):
    monkeypatch.setattr(refresh_state_store, "read_json_file", lambda *_a, **_k: state)


def test_off_a_fresh_artifact_still_runs_inline(monkeypatch):
    _artifact(monkeypatch, {"fetched_at": _stamp(30), "markets": [{"ticker": "X"}]})
    assert _board_build_kalshi_inline() is True


def test_on_fresh_artifact_skips_inline(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    _artifact(monkeypatch, {"fetched_at": _stamp(30), "markets": [{"ticker": "X"}]})
    assert _board_build_kalshi_inline() is False


def test_on_stale_empty_or_unreadable_artifact_falls_back_to_inline(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    for state in ({"fetched_at": _stamp(900), "markets": [{"ticker": "X"}]},
                  {"fetched_at": _stamp(30), "markets": []},
                  {"markets": [{"ticker": "X"}]},
                  None):
        _artifact(monkeypatch, state)
        assert _board_build_kalshi_inline() is True

    def boom(*_a, **_k):
        raise OSError("keyvalue down")

    monkeypatch.setattr(refresh_state_store, "read_json_file", boom)
    assert _board_build_kalshi_inline() is True


def test_on_window_is_env_tunable(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("SYNDICATE_BOARD_BUILD_KALSHI_FRESH_SECONDS", "1200")
    _artifact(monkeypatch, {"fetched_at": _stamp(900), "markets": [{"ticker": "X"}]})
    assert _board_build_kalshi_inline() is False


def test_explicit_inline_one_still_wins(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("SYNDICATE_BOARD_BUILD_KALSHI_INLINE", "1")
    _artifact(monkeypatch, {"fetched_at": _stamp(30), "markets": [{"ticker": "X"}]})
    assert _board_build_kalshi_inline() is True
