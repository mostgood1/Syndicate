"""NBA game-line reasons: same rules as the college ones (facts that point at the side, clear thresholds, spread cushion, every claim matches its numbers)."""
from __future__ import annotations

import re

from syndicate.features.shared import nba_reasons as nr


def _ctx(h=(101.0, 112.0, 112.0), a=(101.0, 112.0, 112.0)):
    c = nr.Context.__new__(nr.Context)
    c.root, c.date, c.file, c.as_of = None, "2026-12-31", "nba_source/data/processed/team_advanced_stats_2027_asof_20261231.csv", "2026-12-31"
    mk = lambda p, o, d: {"pace": p, "off_rtg": o, "def_rtg": d, "net": o - d}
    c.teams = {nr._canon("Charlotte Hornets"): mk(*h), nr._canon("San Antonio Spurs"): mk(*a)}
    c.league = {"pace": 100.0, "pace_sd": 1.4, "rtg": 112.0, "off_sd": 2.3, "def_sd": 2.6, "net_sd": 4.5}
    return c


def _m(**kw):
    return {"sport": "nba", "ht": "Charlotte Hornets", "at": "San Antonio Spurs", "market": "totals", "side": "over", "line": 225.5, "phase": "pregame", **kw}


def test_fast_teams_are_for_the_over_and_against_the_under_with_the_line_named():
    c = _ctx(h=(103.5, 112.0, 112.0), a=(103.5, 112.0, 112.0))
    over, under = nr.reason_for(c, _m()), nr.reason_for(c, _m(side="under"))
    assert over["real"] and "Both teams play fast" in over["text"] and "for the over 225.5" in over["text"]
    assert not under["real"] and under["against"] and under["title"] == "Why we're looking"
    nums = [float(x) for x in re.findall(r"about (\d+) possessions .*? against (\d+)", over["for"][0]["text"])[0]]
    assert nums[0] > nums[1]                                   # the claim "fast" matches the two numbers it quotes


def test_slightly_above_average_tempo_is_context():
    r = nr.reason_for(_ctx(h=(100.6, 112, 112), a=(100.6, 112, 112)), _m())
    assert not r["real"] and any(f["kind"] == "tempo" for f in r["context"])


def test_spread_strength_counts_only_when_it_clearly_beats_the_number():
    c = _ctx(a=(100.0, 118.0, 108.0), h=(100.0, 110.0, 112.0))                          # away net +10 vs home -2: about 12 points
    assert nr.reason_for(c, _m(market="spreads", side="away", line=-6.5))["real"]
    near = nr.reason_for(c, _m(market="spreads", side="away", line=-10.5))
    assert not near["real"] and not near["against"] and any(f["kind"] == "strength" for f in near["context"])
    assert nr.reason_for(c, _m(market="spreads", side="home", line=3.5))["against"]
    assert nr.reason_for(c, _m(market="h2h", side="away", line=None))["real"]


def test_only_nba_pregame_game_lines_and_a_missing_team_says_so():
    assert nr.reason_for(_ctx(), _m(sport="nhl")) is None and nr.reason_for(_ctx(), _m(phase="live")) is None
    c = _ctx()
    c.teams.pop(nr._canon("Charlotte Hornets"))
    r = nr.reason_for(c, _m())
    assert not r["real"] and r["missing"][0]["what"] == "team ratings" and any(m["what"] == "injuries" for m in r["missing"])
