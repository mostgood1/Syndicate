"""Kickoff fallback for the live-edge sweep (lane board-memory-owner, 2026-12-11).

A football prop row priced after kickoff whose game state reads unknown or pregame
kept the pregame sim's probability and edge. With the switch on it is withheld.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from syndicate.features.shared import board_enrichment as be

ENV = be.KICKOFF_FALLBACK_ENV


def _row(*, state=None, minutes_ago=30, sport="nfl", live_aware=False):
    start = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "sport": sport,
        "market": "player_rush_yds",
        "commence_time": start,
        "game": {"state": state} if state else None,
        "projection": {"model_prob_over": 0.7, "edge_vs_market_pct": 5.0, "live_aware": live_aware},
    }


def test_off_keeps_the_edge_on_an_unknown_state_started_row(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    grid = [_row()]
    out = be._enforce_live_edge_policy(grid)
    assert grid[0]["projection"]["edge_vs_market_pct"] == 5.0
    assert grid[0]["projection"]["model_prob_over"] == 0.7
    assert "live_edge_kickoff_fallback_rows" not in out


def test_on_withholds_started_rows_with_unknown_or_pregame_state(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    grid = [_row(), _row(state="pregame"), _row(state="scheduled", sport="ncaaf")]
    out = be._enforce_live_edge_policy(grid)
    for row in grid:
        p = row["projection"]
        assert p["edge_vs_market_pct"] is None and p["model_prob_over"] is None
        assert p["sim_model_prob_over"] == 0.7
        assert p["edge_unavailable_reason"].startswith("kickoff passed")
    assert out["live_edge_kickoff_fallback_rows"] == 3


def test_on_leaves_future_grace_live_aware_and_out_of_scope_rows(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    grid = [_row(minutes_ago=-60), _row(minutes_ago=1), _row(live_aware=True), _row(sport="nba"), _row(sport="mlb")]
    out = be._enforce_live_edge_policy(grid)
    for row in grid:
        assert row["projection"]["edge_vs_market_pct"] == 5.0
    assert out["live_edge_kickoff_fallback_rows"] == 0


def test_live_state_rows_keep_the_original_reason(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    grid = [_row(state="live")]
    out = be._enforce_live_edge_policy(grid)
    assert grid[0]["projection"]["edge_unavailable_reason"].startswith("game is live")
    assert out["live_edge_kickoff_fallback_rows"] == 0


def test_latest_start_wins_when_kickoff_moved(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    row = _row(minutes_ago=60)
    later = (datetime.now(timezone.utc) + timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    row["game"] = {"state": "pregame", "start_time_utc": later}
    grid = [row]
    be._enforce_live_edge_policy(grid)
    assert grid[0]["projection"]["edge_vs_market_pct"] == 5.0


def test_reachability_off_differs_from_on(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    off = [_row()]
    be._enforce_live_edge_policy(off)
    monkeypatch.setenv(ENV, "1")
    on = [_row()]
    be._enforce_live_edge_policy(on)
    assert off[0]["projection"] != on[0]["projection"]


# --- 2026-12-23: edge-only extension to other sports (SYNDICATE_LIVE_EDGE_KICKOFF_FALLBACK_SPORTS) -----------------
SPORTS_ENV = be.KICKOFF_FALLBACK_SPORTS_ENV


def test_extra_sports_absent_keeps_nba_untouched_even_with_the_fallback_on(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.delenv(SPORTS_ENV, raising=False)
    grid = [_row(sport="nba", state="pregame")]
    be._enforce_live_edge_policy(grid)
    assert grid[0]["projection"]["edge_vs_market_pct"] == 5.0           # off != on: nothing changes without the list


def test_extra_sports_listed_clears_the_edge_but_keeps_the_probability(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv(SPORTS_ENV, "nba")
    grid = [_row(sport="nba", state="pregame"), _row(sport="nba"), _row(sport="nba", minutes_ago=1),
            _row(sport="nba", live_aware=True), _row(sport="nba", minutes_ago=-60), _row(sport="mlb")]
    out = be._enforce_live_edge_policy(grid)
    started = grid[:2]
    for row in started:
        p = row["projection"]
        assert p["edge_vs_market_pct"] is None and p["edge_unavailable_reason"].startswith("kickoff passed")
        assert p["model_prob_over"] == 0.7                                # edge only: the probability is not withheld
    for row in grid[2:]:                                                  # grace, live-aware, future, other sport
        assert row["projection"]["edge_vs_market_pct"] == 5.0
    assert out["live_edge_kickoff_fallback_rows"] == 2


def test_extra_sports_needs_the_main_switch(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setenv(SPORTS_ENV, "nba")
    grid = [_row(sport="nba", state="pregame")]
    be._enforce_live_edge_policy(grid)
    assert grid[0]["projection"]["edge_vs_market_pct"] == 5.0


def test_extra_sports_adds_to_the_four_and_never_replaces_them(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv(SPORTS_ENV, "nba")
    sports = ["nfl", "ncaaf", "ncaab", "wncaab", "nba"]
    grid = [_row(sport=s, state="pregame") for s in sports]
    out = be._enforce_live_edge_policy(grid)
    for s, row in zip(sports, grid):
        p = row["projection"]
        assert p["edge_vs_market_pct"] is None, s                       # all five lose the edge
        assert p["edge_unavailable_reason"].startswith("kickoff passed"), s
    in_scope = grid[:4]
    for row in in_scope:                                                 # the four still withhold the probability
        assert row["projection"]["model_prob_over"] is None
    assert grid[4]["projection"]["model_prob_over"] == 0.7              # nba: edge only
    assert out["live_edge_kickoff_fallback_rows"] == 5
