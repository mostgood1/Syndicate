"""NCAAF neutral-site orientation in the game-state join (2026-12-14).

Army-Navy 2026-12-12 was "Army @ Navy" on the book and "Navy at Army" on ESPN, so
no row matched a chip, none reached state=live, and the NCAAF live ledger wrote
nothing that day. `SYNDICATE_NCAAF_GAME_STATE_SWAP` retries the swapped sides.
"""
from __future__ import annotations

import pytest

from syndicate.features.shared import board_enrichment, game_chip_scoreboard, ncaaf_team_registry

IDS = {"Army Black Knights": "349", "Army": "349", "ARMY": "349",
       "Navy Midshipmen": "2426", "Navy": "2426", "NAVY": "2426"}


def _chip():
    # ESPN: Army listed home
    return {"home": {"name": "Army", "abbr": "ARMY", "score": "10"},
            "away": {"name": "Navy", "abbr": "NAVY", "score": "17"},
            "state": "live", "start_time_utc": "2026-12-12T20:00:00+00:00",
            "status_token": "Q3", "matchup": "NAVY @ ARMY", "game_key": "401",
            "linescore": {"kind": "periods", "home": [3, 7], "away": [7, 10]}}


def _row():
    # book: Navy listed home
    return {"sport": "ncaaf", "kind": "game", "home_team": "Navy Midshipmen", "away_team": "Army Black Knights",
            "commence_time": "2026-12-12T20:00:00Z", "segment": "full"}


@pytest.fixture
def chips(monkeypatch):
    monkeypatch.setattr(game_chip_scoreboard, "build_game_chips", lambda *_a, **_k: [_chip()])
    monkeypatch.setattr(ncaaf_team_registry, "resolve_ncaaf_team_id", lambda name: IDS.get(str(name)))
    monkeypatch.setattr(board_enrichment, "_read_ncaaf_capture", lambda _d: ([], None), raising=False)


def test_switch_parsing():
    assert not board_enrichment.ncaaf_game_state_swap_enabled({})
    assert board_enrichment.ncaaf_game_state_swap_enabled({"SYNDICATE_NCAAF_GAME_STATE_SWAP": "on"})
    assert not board_enrichment.ncaaf_game_state_swap_enabled({"SYNDICATE_NCAAF_GAME_STATE_SWAP": "0"})


def test_off_the_reversed_pair_stays_unmatched(chips, monkeypatch):
    monkeypatch.delenv("SYNDICATE_NCAAF_GAME_STATE_SWAP", raising=False)
    grid = [_row()]
    cov = board_enrichment.attach_game_state(grid, sport="ncaaf", selected_date="2026-12-12")
    assert cov["rows_matched"] == 0
    assert "game" not in grid[0]
    assert "pairs_matched_swapped" not in cov


def test_on_the_reversed_pair_matches_with_scores_oriented_to_the_row(chips, monkeypatch):
    monkeypatch.setenv("SYNDICATE_NCAAF_GAME_STATE_SWAP", "on")
    grid = [_row()]
    cov = board_enrichment.attach_game_state(grid, sport="ncaaf", selected_date="2026-12-12")
    assert cov["rows_matched"] == 1 and cov["pairs_matched_swapped"] == 1
    g = grid[0]["game"]
    assert g["state"] == "live" and g["orientation"] == "swapped"
    # row home = Navy, whose score on the chip is the AWAY score (17)
    assert g["home_score"] == "17" and g["away_score"] == "10"


def test_on_does_not_touch_a_correctly_oriented_pair(chips, monkeypatch):
    monkeypatch.setenv("SYNDICATE_NCAAF_GAME_STATE_SWAP", "on")
    row = _row()
    row["home_team"], row["away_team"] = "Army Black Knights", "Navy Midshipmen"
    grid = [row]
    cov = board_enrichment.attach_game_state(grid, sport="ncaaf", selected_date="2026-12-12")
    assert cov["rows_matched"] == 1 and cov["pairs_matched_swapped"] == 0
    assert grid[0]["game"]["home_score"] == "10" and "orientation" not in grid[0]["game"]


def test_other_sports_never_swap(monkeypatch):
    monkeypatch.setenv("SYNDICATE_NCAAF_GAME_STATE_SWAP", "on")
    monkeypatch.setattr(game_chip_scoreboard, "build_game_chips", lambda *_a, **_k: [_chip()])
    row = _row(); row["sport"] = "nfl"
    grid = [row]
    cov = board_enrichment.attach_game_state(grid, sport="nfl", selected_date="2026-12-12")
    assert cov["rows_matched"] == 0 and "pairs_matched_swapped" not in cov
