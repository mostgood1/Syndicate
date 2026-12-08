"""Basketball live whole lines, push-aware (basketball owner, lane nba-live-projection, 2026-12-08).

SYNDICATE_LIVE_BASKETBALL_WHOLE_LINES absent = off = the strict-threshold pricer, byte for byte. On, a WHOLE basketball
spread or total is priced P(win | no push), the basis of a de-vigged two-way quote. Half lines never move.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import live_gameline_join as lgj

# Home margin: P(-6)=.20 P(-5)=.10 P(-4)=.20 P(+3)=.50, 1,000 sims (away-frame line L: home covers when margin > L).
MARGIN = {"-6": 200, "-5": 100, "-4": 200, "3": 500}
# Total: P(220)=.30 P(221)=.10 P(222)=.60.
TOTALS = {"220": 300, "221": 100, "222": 600}


def _price(monkeypatch, on, *, dist, line, side, market, sport="nba", env=lgj.BASKETBALL_WHOLE_LINES_ENV):
    monkeypatch.delenv(lgj.BASKETBALL_WHOLE_LINES_ENV, raising=False)
    monkeypatch.delenv(lgj.SOCCER_ASIAN_LINES_ENV, raising=False)
    if on:
        monkeypatch.setenv(env, "on")
    return lgj.price_distribution_market(dist=dist, line=line, side=side, market=market, market_prob=0.5,
                                         sims=1000, sport=sport)


@pytest.mark.parametrize("raw", ["", "off", "0", "false", "garbage"])
def test_switch_reads_absent_and_malformed_as_off(raw):
    assert lgj.basketball_whole_lines_on({lgj.BASKETBALL_WHOLE_LINES_ENV: raw}) is False
    assert lgj.basketball_whole_lines_on({}) is False
    assert lgj.basketball_whole_lines_on({lgj.BASKETBALL_WHOLE_LINES_ENV: "on"}) is True


@pytest.mark.parametrize("line,side,market,dist", [
    (-5.0, "home", "spreads", MARGIN), (-5.0, "away", "spreads", MARGIN), (221.0, "over", "totals", TOTALS),
    (221.0, "under", "totals", TOTALS), (-4.5, "home", "spreads", MARGIN), (220.5, "over", "totals", TOTALS),
])
def test_off_is_the_strict_pricer_and_on_moves_only_whole_lines(monkeypatch, line, side, market, dist):
    off = _price(monkeypatch, False, dist=dist, line=line, side=side, market=market)
    assert "line_pricing" not in off and "decisive_sims" not in off
    on = _price(monkeypatch, True, dist=dist, line=line, side=side, market=market)
    if float(line).is_integer():
        assert on["model_prob_raw"] != off["model_prob_raw"]  # reachability: off != on
        assert on["line_pricing"] == "whole"
    else:
        assert on == off


def test_whole_spread_excludes_the_push(monkeypatch):
    # Home at L=-5: wins margin > -5 (.70), pushes at -5 (.10), loses .20 -> q = .70 / .90.
    on = _price(monkeypatch, True, dist=MARGIN, line=-5.0, side="home", market="spreads")
    assert on["model_prob_raw"] == pytest.approx(round(0.70 / 0.90, 4))
    assert on["decisive_sims"] == 900
    away = _price(monkeypatch, True, dist=MARGIN, line=-5.0, side="away", market="spreads")
    assert away["model_prob_raw"] == pytest.approx(round(0.20 / 0.90, 4))
    # Off read both sides low: .70 and .20, summing to .90.
    off = _price(monkeypatch, False, dist=MARGIN, line=-5.0, side="home", market="spreads")
    assert off["model_prob_raw"] == pytest.approx(0.70)


def test_whole_total_excludes_the_push(monkeypatch):
    on = _price(monkeypatch, True, dist=TOTALS, line=221.0, side="over", market="totals")
    assert on["model_prob_raw"] == pytest.approx(round(0.60 / 0.90, 4))


@pytest.mark.parametrize("sport", ["ncaab", "wnba", "wncaab", "NBA"])
def test_every_basketball_league(monkeypatch, sport):
    off = _price(monkeypatch, False, dist=MARGIN, line=-5.0, side="home", market="spreads", sport=sport)
    on = _price(monkeypatch, True, dist=MARGIN, line=-5.0, side="home", market="spreads", sport=sport)
    assert on["model_prob_raw"] != off["model_prob_raw"]


@pytest.mark.parametrize("sport", ["nfl", "ncaaf", "nhl", "mlb", None])
def test_other_sports_untouched(monkeypatch, sport):
    off = _price(monkeypatch, False, dist=MARGIN, line=-5.0, side="home", market="spreads", sport=sport)
    on = _price(monkeypatch, True, dist=MARGIN, line=-5.0, side="home", market="spreads", sport=sport)
    assert on == off


def test_soccer_switch_does_not_turn_on_basketball(monkeypatch):
    off = _price(monkeypatch, False, dist=MARGIN, line=-5.0, side="home", market="spreads")
    soccer_on = _price(monkeypatch, True, dist=MARGIN, line=-5.0, side="home", market="spreads",
                       env=lgj.SOCCER_ASIAN_LINES_ENV)
    assert soccer_on == off
