"""Live-team fallback for /nba/props, built from the real 2026-12-25 payloads (SAS at NYK, live; web cards said Scheduled)."""
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from syndicate.features.nba import props

FIX = json.loads((Path(__file__).parent / "fixtures" / "nba_props_live_teams" / "2026-12-25_live_payloads.json").read_text())
EXPECT = {"SAS": {"event_id": "401909097", "opponent_tri": "NYK"}, "NYK": {"event_id": "401909097", "opponent_tri": "SAS"}}


@contextmanager
def _ro():
    yield


@pytest.fixture
def patched(monkeypatch):
    monkeypatch.delenv(props.LIVE_TEAMS_FALLBACK_ENV, raising=False)
    monkeypatch.setattr(props, "cards_context_read_only", _ro)
    monkeypatch.setattr(props, "build_cards_page_context", lambda *a, **k: {"games": FIX["cards_games"]})
    monkeypatch.setattr(props, "read_latest_live_lens_api_payload", lambda d, **k: FIX["live_lens"])


def test_cards_say_scheduled_but_live_lens_says_live(patched):
    assert props._live_team_context("2026-12-25") == EXPECT


def test_off_key_restores_old_behaviour(patched, monkeypatch):
    monkeypatch.setenv(props.LIVE_TEAMS_FALLBACK_ENV, "off")
    assert props._live_team_context("2026-12-25") == {}


def test_other_date_snapshot_is_ignored(patched):
    assert props._live_team_context("2026-12-26") == {}


def test_cards_live_game_wins_and_lens_unused(patched, monkeypatch):
    games = [dict(g) for g in FIX["cards_games"]]
    games[0].update(status="Live", event_id="1")
    monkeypatch.setattr(props, "build_cards_page_context", lambda *a, **k: {"games": games})
    monkeypatch.setattr(props, "read_latest_live_lens_api_payload", lambda *a, **k: pytest.fail("fallback used"))
    out = props._live_team_context("2026-12-25")
    assert out and all(v["event_id"] == "1" for v in out.values())


def test_cards_error_and_lens_error_fail_safe(patched, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(props, "build_cards_page_context", boom)
    assert props._live_team_context("2026-12-25") == EXPECT
    monkeypatch.setattr(props, "read_latest_live_lens_api_payload", boom)
    assert props._live_team_context("2026-12-25") == {}


def test_real_player_lens_rows_get_labels(patched, monkeypatch):
    monkeypatch.setattr(props, "build_live_player_lens_payload", lambda *a, **k: FIX["player_lens"])
    cards = props._live_prop_cards("2026-12-25", EXPECT, 100)
    assert cards
    badges = {c.get("badge") or c.get("trust_label") for c in cards}
    assert badges & {"Not a bet", "Not proven yet"}
