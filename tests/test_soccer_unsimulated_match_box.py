"""Unsimulated fixtures (UCL/UEL/UECL) read the poller's match_box for state and score.

Lane board-memory-owner, 2026-12-09: Como @ Betis and Shakhtar @ Benfica were 31' in
on ESPN while every chip publish 17:45-18:15Z read `pregame` with no score. They have
no recommendations, so `_unsimulated_game` cards them, and it read only the schedule
artifact's `status_state`. Behind `SYNDICATE_SOCCER_UNSIMULATED_MATCH_BOX` (default
off): with it off nothing changes; with it on, the same rule the simulated path uses.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import game_chip_scoreboard as gcs
from syndicate.features.soccer import cards

ENV = cards.UNSIMULATED_MATCH_BOX_ENV


def _fixture(kickoff_offset_min=-31, state="pre"):
    kickoff = (datetime.now(timezone.utc) + timedelta(minutes=kickoff_offset_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "event_id": "401999001",
        "home_team": "Real Betis",
        "away_team": "Como",
        "date": kickoff,
        "status_state": state,
        "home_score": "0",
        "away_score": "0",
    }


@pytest.fixture
def box(monkeypatch):
    holder = {"value": None}
    monkeypatch.setattr(cards, "_match_box_state", lambda league, date_str, event_id: holder["value"])
    return holder


def _game(fixture):
    return cards._unsimulated_game(fixture, league="ucl", week=6, season=2026)


def _flags(game):
    return gcs._game_flags(game)


def test_off_is_unchanged_and_reads_no_box(monkeypatch, box):
    monkeypatch.delenv(ENV, raising=False)
    box["value"] = {"status_state": "in", "score_home": 1, "score_away": 0, "event_id": "401999001"}
    game = _game(_fixture())
    assert _flags(game) == (False, False)
    assert game["home"]["score"] == "0" and game["away"]["score"] == "0"


def test_on_a_live_box_makes_the_chip_live_with_the_score(monkeypatch, box):
    monkeypatch.setenv(ENV, "1")
    box["value"] = {"status_state": "in", "score_home": 1, "score_away": 0, "event_id": "401999001"}
    game = _game(_fixture())
    assert _flags(game) == (True, False)
    assert game["status"] == "Live"
    assert game["home"]["score"] == 1 and game["away"]["score"] == 0


def test_reachability_off_differs_from_on(monkeypatch, box):
    box["value"] = {"status_state": "in", "score_home": 2, "score_away": 1, "event_id": "401999001"}
    monkeypatch.delenv(ENV, raising=False)
    off = json.dumps(_game(_fixture()), sort_keys=True, default=str)
    monkeypatch.setenv(ENV, "1")
    on = json.dumps(_game(_fixture()), sort_keys=True, default=str)
    assert off != on


def test_on_a_final_box_makes_the_chip_final(monkeypatch, box):
    monkeypatch.setenv(ENV, "1")
    box["value"] = {"status_state": "post", "score_home": 2, "score_away": 2, "event_id": "401999001"}
    game = _game(_fixture(kickoff_offset_min=-130))
    assert _flags(game) == (False, True)
    assert game["home"]["score"] == 2


def test_on_no_box_stays_pregame(monkeypatch, box):
    monkeypatch.setenv(ENV, "1")
    box["value"] = None
    game = _game(_fixture())
    assert _flags(game) == (False, False)
    assert game["home"]["score"] == "0"


def test_on_a_box_cannot_start_a_match_days_away(monkeypatch, box):
    monkeypatch.setenv(ENV, "1")
    box["value"] = {"status_state": "in", "score_home": 1, "score_away": 0, "event_id": "401999001"}
    game = _game(_fixture(kickoff_offset_min=3 * 24 * 60))
    assert _flags(game) == (False, False)
    assert game["home"]["score"] == "0"

