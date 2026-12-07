"""NBA team-total price (lane nba-live-projection, 2026-12-06).

Pins: off unless exactly `on` (absent = off, returns None); the team means split the game's market total and margin;
the two teams' probabilities agree with the game they come from; the sd matches the fitted pregame width; a row whose
team is neither side is not priced."""

from __future__ import annotations

from statistics import NormalDist

import pytest

from syndicate.features.nba import live_projection as lp
from syndicate.features.nba import team_total_price as ttp

ON = {ttp.ENV: "on"}
AWAY, HOME = "Denver Nuggets", "Philadelphia 76ers"


def _row(team, line):
    return {"market": "team_totals", "team": team, "line": line, "home_team": HOME, "away_team": AWAY,
            "sides": ["over", "under"]}


def _kw(**extra):
    base = {"total_line": 230.0, "total_fair": 0.5, "spread_line": 6.0, "spread_fair": 0.5}
    base.update(extra)
    return base


def test_switch_absent_is_off():
    assert ttp.enabled({}) is False
    assert ttp.enabled({ttp.ENV: "1"}) is False
    assert ttp.enabled({ttp.ENV: " On "}) is True
    assert ttp.price_row(_row(HOME, 118.0), env={}, **_kw()) is None


def test_on_prices_the_row_and_off_does_not():
    on = ttp.price_row(_row(HOME, 118.0), env=ON, **_kw())
    assert on is not None and 0.0 < on["model_prob_over"] < 1.0
    assert on["basis"] == "market_implied"


def test_means_split_total_and_margin():
    m = ttp.team_means(**_kw())
    assert m["home"] == pytest.approx(118.0)
    assert m["away"] == pytest.approx(112.0)
    assert ttp.price_row(_row(HOME, 118.0), env=ON, **_kw())["model_prob_over"] == pytest.approx(0.5)
    assert ttp.price_row(_row(AWAY, 112.0), env=ON, **_kw())["model_prob_over"] == pytest.approx(0.5)


def test_fair_off_fifty_moves_the_mean_by_the_table_sd():
    m = ttp.team_means(**_kw(total_fair=0.6))
    shift = lp.sd_for("total", 0.0) * NormalDist().inv_cdf(0.6)
    assert m["total"] == pytest.approx(230.0 + shift)
    assert m["home"] - m["away"] == pytest.approx(6.0)


def test_pregame_sd_matches_the_fit():
    assert ttp.team_sd(0.0) == pytest.approx(11.5, abs=0.15)
    assert ttp.team_sd(0.95) < ttp.team_sd(0.0)


def test_sim_weight_follows_the_live_table():
    # pregame: total w = 0, so a sim total changes nothing; margin w = 0.05
    m0 = ttp.team_means(**_kw())
    m1 = ttp.team_means(**_kw(sim_total=260.0, sim_margin=16.0))
    assert m1["total"] == pytest.approx(m0["total"])
    assert m1["margin"] == pytest.approx(6.0 + 0.05 * 10.0)
    late = ttp.team_means(**_kw(sim_total=240.0, prog=0.95))
    assert late["total"] == pytest.approx(230.0 + 0.20 * 10.0)


def test_unknown_team_or_market_is_not_priced():
    assert ttp.price_row(_row("Boston Celtics", 118.0), env=ON, **_kw()) is None
    bad = dict(_row(HOME, 118.0), market="totals")
    assert ttp.price_row(bad, env=ON, **_kw()) is None
    assert ttp.price_row(_row(HOME, 118.0), env=ON, **_kw(total_fair=None)) is None


def test_h1_prices_from_h1_lines():
    row = _row(HOME, 59.0)
    out = ttp.price_h1_row(row, env=ON, h1_total_line=114.0, h1_total_fair=0.5, h1_spread_line=4.0, h1_spread_fair=0.5)
    assert out["model_prob_over"] == pytest.approx(0.5)
    assert out["team_sd"] == ttp.H1_TEAM_SD and out["lines_source"] == "h1_lines" and out["segment"] == "h1"
    away = ttp.price_h1_row(_row(AWAY, 52.0), env=ON, h1_total_line=114.0, h1_total_fair=0.5, h1_spread_line=4.0)
    assert away["model_prob_over"] > 0.5  # away mean 55 > 52


def test_h1_falls_back_to_full_game_share():
    m = ttp.h1_team_means(total_line=230.0, total_fair=0.5, spread_line=6.0, spread_fair=0.5)
    assert m["source"] == "full_game_share"
    assert m["total"] == pytest.approx(ttp.H1_TOTAL_SHARE * 230.0)
    assert m["margin"] == pytest.approx(ttp.H1_MARGIN_SHARE * 6.0)
    assert ttp.h1_team_means(h1_total_line=114.0) is None  # no h1 spread and no full-game lines


def test_h1_off_and_unknown_team():
    kw = {"h1_total_line": 114.0, "h1_spread_line": 4.0}
    assert ttp.price_h1_row(_row(HOME, 59.0), env={}, **kw) is None
    assert ttp.price_h1_row(_row("Boston Celtics", 59.0), env=ON, **kw) is None
