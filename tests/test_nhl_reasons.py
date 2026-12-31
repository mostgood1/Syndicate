"""NHL game-line reasons: same rules as the NBA and college ones, in goals."""
from __future__ import annotations

from syndicate.features.shared import nhl_reasons as nr


def _ctx(h=(3.0, 3.0, 1500.0), a=(3.0, 3.0, 1500.0)):
    c = nr.Context.__new__(nr.Context)
    c.root, c.date = None, "2026-12-31"
    c.files = {"xg": "nhl_source/data/processed/team_xg_2026-2027.csv", "elo": "e", "goalie": "g"}
    c.as_of = {"xg": "2026-12-31", "elo": "2026-12-31", "goalie": "2026-12-31"}
    mk = lambda x: {"xgf": x[0], "xga": x[1], "elo": x[2], "games": 40.0}
    c.teams = {nr._canon("Detroit Red Wings"): mk(h), nr._canon("Carolina Hurricanes"): mk(a)}
    c.goalies = {}
    c.league = {"goals": 3.0, "xgf_sd": 0.28, "xga_sd": 0.22, "net_sd": 0.47, "elo_sd": 67.0}
    return c


def _m(**kw):
    return {"sport": "nhl", "ht": "Detroit Red Wings", "at": "Carolina Hurricanes", "market": "totals", "side": "over", "line": 6.5, "phase": "pregame", **kw}


def test_high_expected_goals_are_for_the_over_and_against_the_under_with_the_line():
    c = _ctx(h=(3.5, 3.4, 1500.0), a=(3.5, 3.4, 1500.0))
    over, under = nr.reason_for(c, _m()), nr.reason_for(c, _m(side="under"))
    assert over["real"] and "high" in over["text"] and "whether 6.5 already covers it" in over["text"] and over["about"] == "game"
    assert not under["real"] and under["against"]


def test_near_average_goals_are_context():
    r = nr.reason_for(_ctx(h=(3.05, 3.05, 1500.0), a=(3.05, 3.05, 1500.0)), _m())
    assert not r["real"] and any(f["kind"] == "goals" for f in r["context"])


def test_strength_needs_both_expected_goals_and_elo_and_the_puck_line_needs_room():
    c = _ctx(a=(3.6, 2.6, 1600.0), h=(2.9, 3.2, 1480.0))                              # away net +1.0 vs home -0.3: gap 1.3 goals, elo agrees
    assert nr.reason_for(c, _m(market="h2h", side="away", line=None))["real"]
    assert nr.reason_for(c, _m(market="spreads", side="away", line=1.5))["real"]                     # wins by 1.3 on average: clears +1.5 by 2.8
    assert nr.reason_for(c, _m(market="spreads", side="home", line=-1.5))["against"]
    disagree = _ctx(a=(3.6, 2.6, 1400.0), h=(2.9, 3.2, 1560.0))                      # xG says away, Elo says home
    r = nr.reason_for(disagree, _m(market="h2h", side="away", line=None))
    assert not r["real"] and not r["against"] and any(f["kind"] == "strength" for f in r["context"])


def test_only_nhl_pregame_game_lines_and_a_missing_team_says_so():
    assert nr.reason_for(_ctx(), _m(sport="nba")) is None and nr.reason_for(_ctx(), _m(phase="live")) is None
    c = _ctx()
    c.teams.pop(nr._canon("Detroit Red Wings"))
    r = nr.reason_for(c, _m())
    assert not r["real"] and r["missing"][0]["what"] == "team ratings"
