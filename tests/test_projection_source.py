"""projection_source.py: a market number never prints as ours, an empty sim never prints Sim/Model, and the real stamps the producers write classify right."""
from __future__ import annotations

import pytest

from syndicate.features.shared import projection_source as ps


@pytest.mark.parametrize("meta,has_sim,expected", [
    # the NCAAB/WNCAAB board today: blend applied with weight 0.0 -> the served number IS the market
    ({"book_blend": "applied", "book_blend_w": 0.0, "p_book": 0.7303, "p_model_raw": 0.625}, True, ps.MARKET),
    ({"book_blend": "applied", "book_blend_w": 0.5, "p_book": 0.7, "p_model_raw": 0.6}, True, ps.ANCHORED),
    ({"book_blend": "applied", "book_blend_w": 1.0, "p_model_raw": 0.6}, True, ps.SIM),
    ({"book_blend": "period_totals_market", "p_book": 0.5}, True, ps.MARKET),
    ({"book_blend": "not applied: totals served raw", "p_model_raw": 0.55}, True, ps.SIM),
    ({"book_blend": "no two-sided book price for this line", "p_model_raw": 0.55}, True, ps.SIM),
    ({"synthetic": True, "source": "market_implied"}, True, ps.MARKET),
    ({"market_anchor": {"state": "applied", "w_total": 0.7}}, True, ps.ANCHORED),
    ({}, True, ps.SIM),
    ({}, False, ps.NONE),
    (None, False, ps.NONE),
])
def test_classify_real_producer_stamps(meta, has_sim, expected):
    assert ps.classify(meta, has_sim=has_sim) == expected


@pytest.mark.parametrize("sport", ["nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "mlb", "soccer"])
def test_an_empty_sim_never_prints_sim_or_model_text_for_any_sport(sport):
    source = ps.classify({}, has_sim=False)
    assert source == ps.NONE
    for kind in ("Sim score", "Model total", "Model margin", "Sim win", "Cover"):
        assert ps.model_text(kind, source, 108.8) is None, (sport, kind)
    assert not ps.edge_allowed(source)


def test_market_number_has_its_own_label_and_no_edge():
    assert ps.model_text("Win %", ps.MARKET, 0.7303) is None
    assert ps.label(ps.MARKET) == "Market" and not ps.edge_allowed(ps.MARKET)


def test_anchored_says_leaning_on_the_market_once_in_the_text():
    text = ps.model_text("Model total", ps.ANCHORED, 209.1)
    assert text.count("leaning on the market") == 1 and ps.label(ps.ANCHORED) == "Ours, leaning on the market"
    assert ps.model_text("Model total", ps.SIM, 209.1) == "Model total: 209.1"


def test_the_college_producer_stamp_classifies_as_market_at_the_default_weight(monkeypatch):
    """The real producer, default weight (0.0): the served probability is the consensus fair, and the stamp it writes classifies as market."""
    from syndicate.features.shared import college_game_projections as cgp

    monkeypatch.delenv("SYNDICATE_COLLEGE_MARGIN_MODEL_WEIGHT", raising=False)
    row = {"sides": ["home", "away"], "consensus": {"home": -320, "away": 250}}
    p, meta = cgp._served(0.625, row, "h2h", league="ncaab", game_date="2026-12-31")
    assert meta.get("book_blend") == "applied" and meta.get("book_blend_w") == 0.0
    assert abs(p - meta["p_book"]) < 1e-3                      # served == the market's number
    assert ps.classify(meta, has_sim=True) == ps.MARKET
    monkeypatch.setenv("SYNDICATE_COLLEGE_MARGIN_MODEL_WEIGHT", "0.5")
    _p2, meta2 = cgp._served(0.625, row, "h2h", league="ncaab", game_date="2026-12-31")
    assert ps.classify(meta2, has_sim=True) == ps.ANCHORED
