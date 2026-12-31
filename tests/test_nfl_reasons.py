"""NFL game-line reasons: ratings in standard deviations, no spread counted as a reason, who-is-out and weather always missing."""
from __future__ import annotations

from syndicate.features.shared import nfl_reasons as nr


def _ctx(h=(0.0, 0.0), a=(0.0, 0.0)):
    c = nr.Context.__new__(nr.Context)
    c.root, c.date, c.file, c.as_of = None, "2026-12-31", "nfl_source/smartsim2_ratings_2026_wk17.json", "2026-12-31"
    c.teams = {nr._canon("Cincinnati Bengals"): {"off": h[0], "def": h[1]}, nr._canon("Baltimore Ravens"): {"off": a[0], "def": a[1]}}
    c.league = {"net_sd": 0.28, "score_sd": 0.23}
    c.ranks = {"off": {nr._canon("Cincinnati Bengals"): 3, nr._canon("Baltimore Ravens"): 9}, "def": {nr._canon("Cincinnati Bengals"): 27, nr._canon("Baltimore Ravens"): 30},
               "net": {nr._canon("Cincinnati Bengals"): 5, nr._canon("Baltimore Ravens"): 20}}
    c.qb, c.qb_file, c.qb_as_of = {}, None, None
    return c


def _m(**kw):
    return {"sport": "nfl", "ht": "Cincinnati Bengals", "at": "Baltimore Ravens", "market": "totals", "side": "over", "line": 51.5, "phase": "pregame", **kw}


def test_a_clearly_high_scoring_matchup_is_for_the_over_and_against_the_under_with_the_line():
    c = _ctx(h=(0.3, -0.2), a=(0.3, -0.2))                  # strong offences, poor defences: matchup well above typical
    over, under = nr.reason_for(c, _m()), nr.reason_for(c, _m(side="under"))
    assert over["real"] and "offense ranks 3rd" in over["text"] and "30th-ranked defense" in over["text"] and "high-scoring game" in over["text"]
    assert "standard deviation" not in over["text"] and over["for"][0]["detail"]["matchup_sds_from_typical"] > 1.0
    assert over["about"] == "game" and "whether 51.5 already covers it" in over["text"] and over["scope_key"] == "pregame|totals|over"
    assert not under["real"] and under["against"]


def test_an_average_matchup_is_context():
    r = nr.reason_for(_ctx(h=(0.05, 0.0), a=(0.0, 0.05)), _m())
    assert not r["real"] and any(f["kind"] == "scoring" for f in r["context"])


def test_moneyline_strength_counts_but_a_spread_never_does():
    c = _ctx(h=(0.3, 0.2), a=(-0.2, -0.2))                  # home 0.5 vs away -0.4: 3.2 team sds apart
    ml = nr.reason_for(c, _m(market="h2h", side="home", line=None))
    assert ml["real"] and "rank 5th in net rating" in ml["text"] and "price is worth taking" in ml["text"] and ml["about"] == "game"
    assert nr.reason_for(c, _m(market="h2h", side="away", line=None))["against"]
    sp = nr.reason_for(c, _m(market="spreads", side="home", line=-7.5))
    assert not sp["real"] and not sp["against"] and any(f["kind"] == "strength" and "no points scale" in f["text"] for f in sp["context"])


def test_missing_is_always_listed_and_only_fresh_current_season_ratings_are_used():
    r = nr.reason_for(_ctx(), _m())
    kinds = [m["what"] for m in r["missing"]]
    assert "who is out" in kinds and "weather, roof and surface" in kinds
    c = _ctx()
    c.teams.pop(nr._canon("Baltimore Ravens"))
    r2 = nr.reason_for(c, _m())
    assert not r2["real"] and r2["missing"][0]["what"] == "team ratings"
    assert nr.reason_for(_ctx(), _m(sport="nba")) is None and nr.reason_for(_ctx(), _m(phase="live")) is None


def test_the_qb_line_appears_only_when_the_announced_starter_is_not_the_usual_one():
    c = _ctx()
    c.qb = {nr._canon("Baltimore Ravens"): {"announced": {"name": "Tyler Huntley"}, "usual": {"name": "L.Jackson"}, "flag": True},
            nr._canon("Cincinnati Bengals"): {"announced": {"name": "Joe Burrow"}, "usual": {"name": "J.Burrow"}, "flag": False}}
    c.qb_file, c.qb_as_of = "nfl_source/qb_status_2026-12-31.json", "2026-12-31"
    r = nr.reason_for(c, _m())
    qb = [f for f in r["context"] if f["kind"] == "qb"]
    assert len(qb) == 1 and "Tyler Huntley" in qb[0]["text"]
