"""Soccer live lens side strength from the pregame market (lane soccer-live-side-anchor).

`SYNDICATE_SOCCER_LIVE_SIDE_ANCHOR`: absent = off = nothing solved, nothing published, the live game lines
simulated from the history ratings exactly as before."""
from __future__ import annotations

import json

import pytest

from scripts import poll_soccer_live_state as P
from syndicate.features.soccer.features import live_side_anchor as A

SWITCH = A.SWITCH
HOME = {"attack_rating": 0.05, "defense_rating": 0.02}
AWAY = {"attack_rating": 0.01, "defense_rating": -0.03}


@pytest.mark.parametrize("value,on", [(None, False), ("", False), ("off", False), ("0", False), ("shadow", False),
                                      ("on", True), ("1", True), ("TRUE", True), ("yes", True)])
def test_switch_values(monkeypatch, value, on):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)
    assert A.enabled() is on


def test_shift_moves_attack_only_and_respects_the_cap():
    home, away = A.apply_side_shift(HOME, AWAY, 0.1)
    assert home == {"attack_rating": 0.15, "defense_rating": 0.02}
    assert away == {"attack_rating": -0.09, "defense_rating": -0.03}
    home, away = A.apply_side_shift({"attack_rating": 0.3}, {"attack_rating": -0.3}, 0.2)
    assert home["attack_rating"] == 0.35 and away["attack_rating"] == -0.35


def test_solved_shift_points_toward_the_market_side():
    fav = A.solve_side_anchor(HOME, AWAY, 0.75, simulations=20)
    dog = A.solve_side_anchor(HOME, AWAY, 0.15, simulations=20)
    assert fav["shift"] > 0 > dog["shift"]
    assert fav["market_home_win_probability"] == 0.75 and fav["method"] == A.METHOD


def test_attach_counts_and_skips(monkeypatch):
    monkeypatch.setattr(A, "solve_market_rating_shift", lambda **kw: 0.123)
    matches = [
        {"match_id": "1", "status_state": "pre", "matchup": {"home_team": "Arsenal", "away_team": "Chelsea"}},
        {"match_id": "2", "status_state": "pre", "matchup": {"home_team": "Leeds", "away_team": "Everton"}},
        {"match_id": "3", "status_state": "in", "matchup": {"home_team": "Fulham", "away_team": "Spurs"}},
    ]
    fixtures = [{"match_id": "1", "market_odds": {"home_win_probability": 0.55}}, {"match_id": "2"},
                {"match_id": "3", "market_odds": {"home_win_probability": 0.4}}]
    audit = A.attach_side_anchors(matches, fixtures, {"Arsenal": HOME, "Chelsea": AWAY})
    assert audit == {"matches": 3, "anchored": 1, "no_market": 1, "not_pre": 1, "method": A.METHOD}
    assert matches[0][A.FIELD]["shift"] == 0.123 and A.FIELD not in matches[1] and A.FIELD not in matches[2]


def test_only_a_frozen_entry_gives_a_shift():
    freeze = {"matches": {"9": {"frozen_at": "2026-12-04T14:00:00+00:00", "match": {A.FIELD: {"shift": -0.07}}}}}
    assert A.frozen_side_shift(freeze, "9") == -0.07
    assert A.frozen_side_shift(freeze, "8") is None
    assert A.frozen_side_shift({"matches": {"9": {"match": {A.FIELD: {"shift": 0.1}}}}}, "9") is None  # not frozen
    assert A.frozen_side_shift({"matches": [{"match_id": "9", A.FIELD: {"shift": 0.1}}]}, "9") is None  # live artifact
    assert A.frozen_side_shift({}, "9") is None


# --------------------------------------------------------------------------- reachability: the real poll_league

LIVE_STATE = {
    "home_team": "Arsenal", "away_team": "Chelsea", "half": 2, "clock_remaining": 1800.0,
    "score_home": 0, "score_away": 0, "home_red_cards": 0, "away_red_cards": 0,
    "home_shots_so_far": 5, "away_shots_so_far": 4, "home_shots_on_target_so_far": 2,
    "away_shots_on_target_so_far": 1, "home_corners_so_far": 3, "away_corners_so_far": 2, "corners_source": "espn",
}


def _poll(monkeypatch, tmp_path, switch, shift=0.25):
    if switch is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, switch)
    freeze = {"matches": {"77": {"frozen_at": "2026-12-04T14:00:00+00:00", "match": {A.FIELD: {"shift": shift}}}}}
    monkeypatch.setattr(P, "fetch_events", lambda league, **kw: [
        {"event_id": "77", "home_team": "Arsenal", "away_team": "Chelsea", "status_state": "in"}])
    monkeypatch.setattr(P, "fetch_match_summary", lambda league, event_id: {})
    monkeypatch.setattr(P, "build_live_state", lambda summary, **kw: dict(LIVE_STATE))
    monkeypatch.setattr(P, "league_has_sim", lambda league: True)
    monkeypatch.setattr(P, "_load_team_ratings", lambda league, root, d: {"Arsenal": dict(HOME), "Chelsea": dict(AWAY)})
    monkeypatch.setattr(P, "_fill_promoted", lambda ratings, names, league: [])
    monkeypatch.setattr(P, "_load_player_rows", lambda league, root: [])
    monkeypatch.setattr(P, "load_pregame_payload", lambda root, league, d: freeze)
    monkeypatch.setattr(P, "fotmob_momentum_block", lambda **kw: None)
    monkeypatch.setattr(P, "_build_match_boxes", lambda league, d, **kw: {})
    monkeypatch.setattr(P, "_linescore_fields", lambda summary: {})
    payload = P.poll_league("epl", "2026-12-04", source_root=tmp_path, out_root=tmp_path, simulations=40)
    return json.loads(json.dumps(payload["games"]["77"]))


def test_off_is_the_unshifted_projection_and_publishes_no_key(monkeypatch, tmp_path):
    off = _poll(monkeypatch, tmp_path, None)
    zero = _poll(monkeypatch, tmp_path, "on", shift=0.0)
    assert "side_anchor_shift" not in off
    assert zero["side_anchor_shift"] == 0.0
    assert off["projection"] == zero["projection"]                      # a zero shift reproduces the off lines


def test_on_moves_the_game_lines_and_leaves_props_and_windows(monkeypatch, tmp_path):
    off = _poll(monkeypatch, tmp_path, None)
    on = _poll(monkeypatch, tmp_path, "on", shift=0.25)
    assert on["side_anchor_shift"] == 0.25
    assert on["projection"]["home_win_probability"] > off["projection"]["home_win_probability"]   # off != on
    assert on["goal_windows"] == off["goal_windows"]
    assert on["live_player_props"] == off["live_player_props"]
