"""Soccer live whole and Asian quarter lines, push-aware (lane soccer-asian-line-pricing).

Off (the switch absent) must be byte-identical to the strict-threshold pricer; on, a whole line is priced on a
no-push basis and a quarter line as its two half-stakes, so the number compares with a de-vigged two-way quote.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import live_gameline_join as lgj

# Total goals: P(0)=.10 P(1)=.20 P(2)=.30 P(3)=.25 P(4)=.15, 1,000 sims.
TOTALS = {"0": 100, "1": 200, "2": 300, "3": 250, "4": 150}
# Home margin: P(-1)=.30 P(0)=.30 P(+1)=.40.
MARGIN = {"-1": 300, "0": 300, "1": 400}


def _price(monkeypatch, on, *, dist, line, side, market, sport="soccer", market_prob=0.5):
    if on:
        monkeypatch.setenv(lgj.SOCCER_ASIAN_LINES_ENV, "on")
    else:
        monkeypatch.delenv(lgj.SOCCER_ASIAN_LINES_ENV, raising=False)
    return lgj.price_distribution_market(dist=dist, line=line, side=side, market=market,
                                         market_prob=market_prob, sims=1000, sport=sport)


def test_line_legs():
    assert lgj.line_legs(2.25) == (2.0, 2.5)
    assert lgj.line_legs(2.75) == (2.5, 3.0)
    assert lgj.line_legs(-0.25) == (-0.5, 0.0)
    assert lgj.line_legs(2.5) == (2.5,)
    assert lgj.line_legs(3.0) == (3.0,)


@pytest.mark.parametrize("raw", ["", "off", "0", "false", "garbage"])
def test_switch_reads_absent_and_malformed_as_off(raw):
    assert lgj.soccer_asian_lines_on({lgj.SOCCER_ASIAN_LINES_ENV: raw}) is False
    assert lgj.soccer_asian_lines_on({}) is False
    assert lgj.soccer_asian_lines_on({lgj.SOCCER_ASIAN_LINES_ENV: "on"}) is True


@pytest.mark.parametrize("line,side,market,dist", [
    (3.0, "over", "totals", TOTALS), (2.25, "under", "totals", TOTALS), (2.5, "over", "totals", TOTALS),
    (0.0, "home", "spreads", MARGIN), (0.25, "away", "spreads", MARGIN),
])
def test_off_is_the_strict_threshold_pricer(monkeypatch, line, side, market, dist):
    off = _price(monkeypatch, False, dist=dist, line=line, side=side, market=market)
    assert "line_pricing" not in off and "decisive_sims" not in off
    # Reachability: on differs from off at whole and quarter lines (and only there).
    on = _price(monkeypatch, True, dist=dist, line=line, side=side, market=market)
    if line in (2.5,):
        assert on["model_prob_raw"] == off["model_prob_raw"]
    else:
        assert on["model_prob_raw"] != off["model_prob_raw"]


def test_whole_line_excludes_the_push(monkeypatch):
    # Over 3.0: win P(4)=.15, push P(3)=.25, lose .60 -> q = .15 / .75 = 0.2.
    on = _price(monkeypatch, True, dist=TOTALS, line=3.0, side="over", market="totals")
    assert on["model_prob_raw"] == pytest.approx(0.2)
    assert on["line_pricing"] == "whole"
    assert on["decisive_sims"] == 750
    under = _price(monkeypatch, True, dist=TOTALS, line=3.0, side="under", market="totals")
    assert under["model_prob_raw"] == pytest.approx(0.8)


def test_quarter_line_is_two_half_stakes(monkeypatch):
    # Over 2.25 = half on over 2.0 (win .40, push .30, lose .30) + half on over 2.5 (win .40, lose .60):
    # win .40, lose .45 -> q = .40 / .85.
    on = _price(monkeypatch, True, dist=TOTALS, line=2.25, side="over", market="totals")
    assert on["model_prob_raw"] == pytest.approx(round(0.40 / 0.85, 4))
    assert on["line_pricing"] == "quarter"
    # Over 2.75 = half on 2.5 (win .40, lose .60) + half on 3.0 (win .15, push .25, lose .60): q = .275 / .875.
    on = _price(monkeypatch, True, dist=TOTALS, line=2.75, side="over", market="totals")
    assert on["model_prob_raw"] == pytest.approx(round(0.275 / 0.875, 4))


def test_sides_are_complements_on_a_no_push_basis(monkeypatch):
    for line in (2.0, 2.25, 2.75, 3.0):
        o = lgj.push_aware_line_prob(TOTALS, line, over_side=True)
        u = lgj.push_aware_line_prob(TOTALS, line, over_side=False)
        assert o[0] + u[0] == pytest.approx(1.0, abs=2e-4)


def test_draw_no_bet_spread(monkeypatch):
    # Spread 0.0 home: margin > 0 wins (.40), draw pushes, away wins lose (.30) -> 4/7.
    on = _price(monkeypatch, True, dist=MARGIN, line=0.0, side="home", market="spreads")
    assert on["model_prob_raw"] == pytest.approx(round(0.4 / 0.7, 4))


def test_other_sports_unchanged_with_the_switch_on(monkeypatch):
    off = _price(monkeypatch, False, dist=TOTALS, line=3.0, side="over", market="totals", sport="nba")
    on = _price(monkeypatch, True, dist=TOTALS, line=3.0, side="over", market="totals", sport="nba")
    assert on == off


def test_half_line_unchanged_with_the_switch_on(monkeypatch):
    off = _price(monkeypatch, False, dist=TOTALS, line=2.5, side="over", market="totals")
    on = _price(monkeypatch, True, dist=TOTALS, line=2.5, side="over", market="totals")
    assert {k: v for k, v in on.items() if k not in {"line_pricing", "decisive_sims"}} == off


def test_certainty_is_refused():
    assert lgj.push_aware_line_prob({"3": 10, "4": 5}, 2.25, over_side=True) is None
