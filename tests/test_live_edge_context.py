"""scripts/live_edge_context.py: play parsing, state at a flag, bonus / foul trouble, side orientation."""
from __future__ import annotations

import pytest

from scripts import live_edge_context as ctx


def _play(period, clock, team, text, *, home=0, away=0, shooting=False, pts=0, scoring=False, athlete="p1"):
    return {"period": {"number": period}, "clock": {"displayValue": clock}, "team": {"id": team},
            "type": {"text": text}, "homeScore": home, "awayScore": away, "shootingPlay": shooting,
            "pointsAttempted": pts, "scoringPlay": scoring, "participants": [{"athlete": {"id": athlete}}]}


def test_elapsed_and_rules():
    assert ctx.elapsed_seconds("nba", 1, 720) == 0
    assert ctx.elapsed_seconds("nba", 4, 0) == 2880
    assert ctx.elapsed_seconds("nba", 5, 200) == 2880 + 100
    assert ctx.elapsed_seconds("ncaab", 2, 600) == 1800
    assert ctx.bonus_threshold("ncaab") == 7 and ctx.bonus_threshold("nba") == 5
    assert ctx.foul_period_key("ncaab", 3) == 2 and ctx.foul_period_key("nba", 3) == 3
    assert ctx.trouble_threshold("nba", 2) == 3 and ctx.trouble_threshold("nba", 4) == 5
    assert ctx.trouble_threshold("ncaab", 1) == 2 and ctx.trouble_threshold("ncaab", 2) == 4


def _game():
    plays = [
        _play(1, "11:30", "H", "Jump Shot", home=2, shooting=True, pts=2, scoring=True, athlete="h1"),
        _play(1, "11:00", "A", "Jump Shot", home=2, away=3, shooting=True, pts=3, scoring=True, athlete="a1"),
        _play(1, "10:30", "H", "Jump Shot", home=2, away=3, shooting=True, pts=2, athlete="h1"),
        _play(1, "10:20", "A", "Offensive Rebound", home=2, away=3, athlete="a1"),
        _play(1, "10:00", "A", "Lost Ball Turnover", home=2, away=3, athlete="a1"),
    ]
    # five away fouls in Q1 -> home in the bonus; away player a2 with 3 fouls
    for i, who in enumerate(["a2", "a2", "a2", "a3", "a4"]):
        plays.append(_play(1, f"9:{50 - i:02d}", "A", "Personal Foul", home=2, away=3, athlete=who))
    plays.append(_play(1, "9:00", "A", "Technical Foul", home=2, away=3, athlete="a5"))
    plays.append(_play(1, "8:00", "H", "Free Throw - 1 of 2", home=3, away=3, shooting=True, pts=1, scoring=True))
    plays.append(_play(2, "11:00", "H", "Layup", home=7, away=3, shooting=True, pts=2, scoring=True))
    return {"plays": plays}


def test_state_at_a_flag_counts_only_earlier_plays():
    plays = ctx.parse_plays("nba", _game(), "H", "A")
    gs = ctx.GameState("nba", plays)
    early = gs.features(ctx.elapsed_seconds("nba", 1, 10.75 * 60), 1)
    assert early["home"].get("fga") == 1 and early["away"].get("fga") == 1
    assert early["away"].get("three_m") == 1
    assert not early["home_in_bonus"]
    q1 = gs.features(ctx.elapsed_seconds("nba", 1, 8 * 60 + 30), 1)
    assert q1["away"].get("oreb") == 1 and q1["away"].get("tov") == 1
    assert q1["home_in_bonus"] and not q1["away_in_bonus"]  # technical not counted toward the 5
    assert q1["away_trouble"] == 1  # a2 has 3 fouls in the first half
    assert q1["lead_changes"] == 1  # home led 2-0, away led 3-2
    q2 = gs.features(ctx.elapsed_seconds("nba", 2, 10 * 60), 2)
    assert not q2["home_in_bonus"]  # NBA team fouls reset each quarter
    assert q2["home_pts"] == 7 and q2["away_pts"] == 3
    assert q2["away_trouble"] == 1


def test_flag_features_are_oriented_to_the_flag():
    plays = ctx.parse_plays("nba", _game(), "H", "A")
    state = ctx.GameState("nba", plays).features(ctx.elapsed_seconds("nba", 1, 8 * 60 + 30), 1)
    means = {"efg": 0.5, "poss_per_game": 100.0}
    away_flag = {"sport": "nba", "family": "spread", "side": "away", "line": 1.5}
    home_flag = dict(away_flag, side="home")
    a, h = ctx.flag_features(away_flag, state, means), ctx.flag_features(home_flag, state, means)
    assert a["margin_for_flag"] == -h["margin_for_flag"]
    assert a["in_bonus"] == -1 and h["in_bonus"] == 1  # home shoots bonus free throws
    assert h["foul_trouble_diff"] == 1  # the opponent (away) has a player in trouble
    over = {"sport": "nba", "family": "total", "side": "over", "line": 200.0}
    under = dict(over, side="under")
    o, u = ctx.flag_features(over, state, means), ctx.flag_features(under, state, means)
    assert o["scoring_pace_vs_line"] == pytest.approx(-u["scoring_pace_vs_line"])
    assert o["in_bonus"] == "over 1" and u["in_bonus"] == "under 1"


def test_bucketise_small_integers_by_value_and_continuous_by_tertile():
    rows = [{"x": v} for v in (0, 0, 1, 1, 2)]
    assert set(ctx.bucketise(rows, "x")) == {"=0", "=1", "=2"}
    rows = [{"x": float(v)} for v in range(30)]
    groups = ctx.bucketise(rows, "x")
    assert len(groups) == 3 and sum(len(g) for g in groups.values()) == 30
    assert set(ctx.bucketise([{"x": "over 0"}, {"x": "under 2"}], "x")) == {"over 0", "under 2"}
