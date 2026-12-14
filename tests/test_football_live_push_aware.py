"""NFL / NCAAF live whole lines, push-aware (`SYNDICATE_LIVE_FOOTBALL_WHOLE_LINES`, default OFF).

Off (absent) is the strict-threshold pricer byte for byte; on, a whole line is priced on a no-push basis so it
compares with a de-vigged two-way quote. Half lines never move. Soccer's own switch is untouched.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import live_gameline_join as lgj

# Home margin around a key number: P(3) = .20 of the mass.
MARGIN = {"-3": 150, "0": 50, "1": 100, "3": 200, "4": 100, "7": 250, "10": 150}
TOTALS = {"40": 200, "44": 150, "45": 300, "47": 200, "51": 150}


def _price(monkeypatch, sports, *, dist, line, side, market, sport, market_prob=0.5):
    monkeypatch.delenv(lgj.SOCCER_ASIAN_LINES_ENV, raising=False)
    if sports is None:
        monkeypatch.delenv(lgj.FOOTBALL_WHOLE_LINES_ENV, raising=False)
    else:
        monkeypatch.setenv(lgj.FOOTBALL_WHOLE_LINES_ENV, sports)
    return lgj.price_distribution_market(dist=dist, line=line, side=side, market=market,
                                         market_prob=market_prob, sims=1000, sport=sport)


@pytest.mark.parametrize("raw,expected", [(None, set()), ("", set()), ("off", set()), ("garbage", set()),
                                          ("nba", set()), ("on", {"nfl", "ncaaf"}), ("1", {"nfl", "ncaaf"}),
                                          ("ncaaf", {"ncaaf"}), ("NFL, ncaaf ,", {"nfl", "ncaaf"})])
def test_switch_parsing(raw, expected):
    env = {} if raw is None else {lgj.FOOTBALL_WHOLE_LINES_ENV: raw}
    assert lgj.football_whole_line_sports(env) == frozenset(expected)


@pytest.mark.parametrize("sport", ["nfl", "ncaaf"])
@pytest.mark.parametrize("line,side,market,dist", [
    (3.0, "home", "spreads", MARGIN), (3.0, "away", "spreads", MARGIN), (7.0, "away", "spreads", MARGIN),
    (45.0, "over", "totals", TOTALS), (45.0, "under", "totals", TOTALS),
])
def test_OFF_is_byte_identical_and_ON_reaches_whole_lines(monkeypatch, sport, line, side, market, dist):
    off = _price(monkeypatch, None, dist=dist, line=line, side=side, market=market, sport=sport)
    assert "line_pricing" not in off and "decisive_sims" not in off
    on = _price(monkeypatch, sport, dist=dist, line=line, side=side, market=market, sport=sport)
    assert on["model_prob_raw"] != off["model_prob_raw"]  # reachability
    assert on["model_prob_raw"] > off["model_prob_raw"]  # the push was counted as a loss for BOTH sides
    assert on["line_pricing"] == "whole"


def test_whole_spread_excludes_the_push(monkeypatch):
    # Home covers 3.0 (away frame): win P(4,7,10)=.50, push P(3)=.20, lose .30 -> q = .5/.8 = .625.
    on = _price(monkeypatch, "ncaaf", dist=MARGIN, line=3.0, side="home", market="spreads", sport="ncaaf")
    assert on["model_prob_raw"] == pytest.approx(0.625)
    assert on["decisive_sims"] == 800


def test_half_lines_do_not_move(monkeypatch):
    off = _price(monkeypatch, None, dist=MARGIN, line=3.5, side="home", market="spreads", sport="nfl")
    on = _price(monkeypatch, "nfl", dist=MARGIN, line=3.5, side="home", market="spreads", sport="nfl")
    assert on["model_prob_raw"] == off["model_prob_raw"]
    assert on["model_prob"] == off["model_prob"]


def test_a_sport_not_listed_is_untouched(monkeypatch):
    off = _price(monkeypatch, None, dist=MARGIN, line=3.0, side="home", market="spreads", sport="nfl")
    other = _price(monkeypatch, "ncaaf", dist=MARGIN, line=3.0, side="home", market="spreads", sport="nfl")
    assert other == off


def test_basketball_is_not_switched_by_the_football_switch(monkeypatch):
    monkeypatch.delenv(lgj.BASKETBALL_WHOLE_LINES_ENV, raising=False)
    off = _price(monkeypatch, None, dist=MARGIN, line=3.0, side="home", market="spreads", sport="nba")
    on = _price(monkeypatch, "on", dist=MARGIN, line=3.0, side="home", market="spreads", sport="nba")
    assert on == off


def test_soccer_is_not_switched_by_the_football_list(monkeypatch):
    off = _price(monkeypatch, None, dist=MARGIN, line=3.0, side="home", market="spreads", sport="soccer")
    on = _price(monkeypatch, "nfl,ncaaf", dist=MARGIN, line=3.0, side="home", market="spreads", sport="soccer")
    assert on == off
