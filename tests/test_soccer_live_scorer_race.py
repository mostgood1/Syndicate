"""Soccer live first/last goal scorer from the live lens (lane soccer-live-scorer-race).

`SYNDICATE_SOCCER_LIVE_SCORER_RACE`: absent = off = no key on any prop row or game, nothing indexed under the
scorer families, and the join leaves those rows `miss_no_line` exactly as before."""
from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest

from scripts import poll_soccer_live_state as P
from syndicate.features.shared import live_projection_join as J
from syndicate.features.shared import soccer_live_gameline_source as S
from syndicate.features.soccer.features import live_scorer_race as R
from syndicate.features.soccer.features.lineups import _norm_player_name
from syndicate.features.soccer.features.live_lens import LivePlayerPropProjection
from syndicate.features.soccer.ingestion.espn_match_events import counts_toward_score

SWITCH = R.SWITCH


def _switch(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)


@pytest.mark.parametrize("value,on", [(None, False), ("", False), ("off", False), ("0", False),
                                      ("on", True), ("1", True), ("TRUE", True), ("yes", True)])
def test_switch_values(monkeypatch, value, on):
    _switch(monkeypatch, value)
    assert R.enabled() is on
    assert J._scorer_race_on() is on            # the join reads the same switch


# --------------------------------------------------------------------------- goal state

def _key(type_, team="Arsenal"):
    return {"type": type_, "team": team, "clock_seconds": 0.0}


def _shot(name, team, period, clock, outcome="goal"):
    return {"player_name": name, "team": team, "period": period, "clock_seconds": clock, "outcome": outcome}


def test_goal_state_no_goal_is_known_and_open():
    got = R.goal_state([_key("yellow-card")], [_shot("Saka", "Arsenal", 1, 600, "shot-off-target")],
                       counts_toward_score=counts_toward_score)
    assert got == {"qualifying_goals": 0, "last_scorer": None, "last_known": True}


def test_goal_state_orders_by_period_then_clock_and_skips_own_goals():
    keys = [_key("goal"), _key("penalty---scored", "Chelsea"), _key("own-goal", "Chelsea")]
    shots = [_shot("Palmer", "Chelsea", 2, 2800), _shot("Saka", "Arsenal", 1, 2820)]   # 45+2' before 47'
    got = R.goal_state(keys, shots, counts_toward_score=counts_toward_score)
    assert got["qualifying_goals"] == 2 and got["last_known"] is True
    assert got["last_scorer"] == {"player_name": "Palmer", "team": "Chelsea"}


def test_goal_state_commentary_lagging_the_score_is_unknown():
    got = R.goal_state([_key("goal"), _key("goal")], [_shot("Saka", "Arsenal", 1, 600)],
                       counts_toward_score=counts_toward_score)
    assert got == {"qualifying_goals": 2, "last_scorer": None, "last_known": False}


# --------------------------------------------------------------------------- the race

def _props():
    return [
        {"player_name": "Bukayo Saka", "side": "home", "goals_so_far": 0, "projected_final_goals": 0.3},
        {"player_name": "Cole Palmer", "side": "away", "goals_so_far": 1, "projected_final_goals": 1.2},
        {"player_name": "Off Pitch", "side": "home", "goals_so_far": 0, "projected_final_goals": 0.0},
    ]


STATE = {"home_team": "Arsenal", "away_team": "Chelsea"}


def test_race_at_no_goal_prices_first_and_last_alike():
    props = _props()
    audit = R.attach_scorer_race(props, live_state=STATE, lambda_remaining=1.0,
                                 goals={"qualifying_goals": 0, "last_scorer": None, "last_known": True},
                                 norm_name=_norm_player_name)
    any_goal = 1.0 - math.exp(-1.0)
    assert props[0][R.FIRST_FIELD] == pytest.approx(0.3 * any_goal, abs=1e-6)
    assert props[1][R.FIRST_FIELD] == pytest.approx(0.2 * any_goal, abs=1e-6)   # remainder 1.2 - 1 banked
    assert props[2][R.FIRST_FIELD] == 0.0
    assert all(p[R.LAST_FIELD] == p[R.FIRST_FIELD] for p in props)
    assert audit["priced_first"] == 3 and audit["lambda_remaining"] == 1.0


def test_after_a_goal_first_closes_and_last_banks_the_last_scorer():
    props = _props()
    R.attach_scorer_race(props, live_state=STATE, lambda_remaining=0.5,
                         goals={"qualifying_goals": 1, "last_known": True,
                                "last_scorer": {"player_name": "Cole Palmer", "team": "Chelsea"}},
                         norm_name=_norm_player_name)
    assert all(p[R.FIRST_FIELD] is None for p in props)
    race = 0.2 / 0.5 * (1.0 - math.exp(-0.5))
    assert props[1][R.LAST_FIELD] == pytest.approx(race + math.exp(-0.5), abs=1e-6)
    assert props[0][R.LAST_FIELD] == pytest.approx(0.3 / 0.5 * (1.0 - math.exp(-0.5)), abs=1e-6)


def test_last_is_refused_when_the_last_scorer_is_unknown_and_lambda_never_below_the_listed_rates():
    props = _props()
    audit = R.attach_scorer_race(props, live_state=STATE, lambda_remaining=0.1,
                                 goals={"qualifying_goals": 2, "last_scorer": None, "last_known": False},
                                 norm_name=_norm_player_name)
    assert all(p[R.LAST_FIELD] is None for p in props) and audit["priced_last"] == 0
    assert audit["lambda_remaining"] == 0.5                       # max(match mean, sum of listed rates)


def test_remaining_goal_mean_reads_the_paths_then_the_projection():
    out = lambda h, a: SimpleNamespace(final_score={"home": h, "away": a})          # noqa: E731
    paths = SimpleNamespace(outputs=[out(1, 0), out(2, 1), out(1, 1)])
    assert R.remaining_goal_mean(paths, {"score_home": 1, "score_away": 0}) == pytest.approx(1.0)
    proj = SimpleNamespace(projected_final_total=2.6)
    assert R.remaining_goal_mean(None, {"score_home": 1, "score_away": 0}, proj) == pytest.approx(1.6)
    assert R.remaining_goal_mean(None, {}, None) is None


# --------------------------------------------------------------------------- index and join

def _index(monkeypatch, prop):
    monkeypatch.setattr(S, "soccer_live_games", lambda d, data_root=None: [{"live_player_props": [prop]}])
    return S.soccer_live_prop_index("2026-12-05")


def test_index_adds_scorer_keys_only_when_the_fields_are_present(monkeypatch):
    base = {"player_name": "Bukayo Saka", "shots_over_probabilities": {"0.5": 0.7}, "projected_final_shots": 1.9}
    off = _index(monkeypatch, dict(base))
    assert not [k for k in off["index"] if k[1] in S.SOCCER_LIVE_SCORER_RACE_MARKETS]
    on = _index(monkeypatch, dict(base, first_scorer_probability=0.12, last_scorer_probability=None))
    keys = {k for k in on["index"] if k[1] in S.SOCCER_LIVE_SCORER_RACE_MARKETS}
    assert keys == {("bukayo saka", "player_first_goal_scorer", 0.5)}       # a None is not indexed
    assert on["index"][("bukayo saka", "player_first_goal_scorer", 0.5)]["live_prob_over"] == 0.12
    assert on["rows_indexed"] == off["rows_indexed"] + 1


def test_join_keys_scorer_rows_only_with_the_switch_on(monkeypatch):
    _switch(monkeypatch, None)
    assert J._lookup_key_parts("player_first_goal_scorer", None) is None              # stays miss_no_line
    assert J._lookup_key_parts("player_goal_scorer_anytime", None) == (("player_goals",), 0.5)
    _switch(monkeypatch, "on")
    assert J._lookup_key_parts("player_first_goal_scorer", None) == (("player_first_goal_scorer",), 0.5)
    assert J._lookup_key_parts("player_last_goal_scorer", None) == (("player_last_goal_scorer",), 0.5)
    index = {"index": {("bukayo saka", "player_last_goal_scorer", 0.5): {"live_prob_over": 0.2}}}
    assert J.live_prop_hit(index, "Bukayo Saka", "player_last_goal_scorer", None) == {"live_prob_over": 0.2}


# --------------------------------------------------------------------------- reachability: the real poll_league

LIVE_STATE = {
    "home_team": "Arsenal", "away_team": "Chelsea", "half": 2, "clock_remaining": 1800.0,
    "score_home": 0, "score_away": 0, "home_red_cards": 0, "away_red_cards": 0,
    "home_shots_so_far": 5, "away_shots_so_far": 4, "home_shots_on_target_so_far": 2,
    "away_shots_on_target_so_far": 1, "home_corners_so_far": 3, "away_corners_so_far": 2, "corners_source": "espn",
}


def _poll(monkeypatch, tmp_path, switch):
    _switch(monkeypatch, switch)
    monkeypatch.delenv("SYNDICATE_SOCCER_LIVE_SIDE_ANCHOR", raising=False)
    monkeypatch.setattr(P, "fetch_events", lambda league, **kw: [
        {"event_id": "77", "home_team": "Arsenal", "away_team": "Chelsea", "status_state": "in"}])
    monkeypatch.setattr(P, "fetch_match_summary", lambda league, event_id: {})
    monkeypatch.setattr(P, "build_live_state", lambda summary, **kw: dict(LIVE_STATE))
    monkeypatch.setattr(P, "league_has_sim", lambda league: True)
    monkeypatch.setattr(P, "_load_team_ratings", lambda league, root, d: {
        "Arsenal": {"attack_rating": 0.05, "defense_rating": 0.02}, "Chelsea": {"attack_rating": 0.01, "defense_rating": -0.03}})
    monkeypatch.setattr(P, "_fill_promoted", lambda ratings, names, league: [])
    monkeypatch.setattr(P, "_load_player_rows", lambda league, root: [])
    monkeypatch.setattr(P, "load_pregame_payload", lambda root, league, d: {})
    monkeypatch.setattr(P, "fotmob_momentum_block", lambda **kw: None)
    monkeypatch.setattr(P, "_build_match_boxes", lambda league, d, **kw: {})
    monkeypatch.setattr(P, "_linescore_fields", lambda summary: {})
    monkeypatch.setattr(P, "project_live_player_props", lambda live_state, **kw: [
        LivePlayerPropProjection(player_id="1", player_name="Bukayo Saka", side="home", shots_so_far=2,
                                 projected_remainder_shots=1.0, projected_final_shots=3.0,
                                 goals_so_far=0, projected_final_goals=0.25, lineup_basis="on_pitch", on_pitch=True)])
    payload = P.poll_league("epl", "2026-12-05", source_root=tmp_path, out_root=tmp_path, simulations=40)
    return json.loads(json.dumps(payload["games"]["77"]))


def test_off_adds_nothing_to_the_snapshot(monkeypatch, tmp_path):
    off = _poll(monkeypatch, tmp_path, None)
    assert R.GAME_FIELD not in off
    assert all(R.FIRST_FIELD not in p and R.LAST_FIELD not in p for p in off["live_player_props"])


def test_on_prices_the_published_rows_and_leaves_everything_else(monkeypatch, tmp_path):
    off = _poll(monkeypatch, tmp_path, None)
    on = _poll(monkeypatch, tmp_path, "on")
    audit = on.pop(R.GAME_FIELD)
    assert audit["priced_first"] == 1 and audit["priced_last"] == 1 and audit["lambda_remaining"] > 0.25
    prop = on["live_player_props"][0]
    assert 0.0 < prop.pop(R.FIRST_FIELD) == prop.pop(R.LAST_FIELD) < 0.25                     # off != on
    assert on == off                                                                           # nothing else moved
