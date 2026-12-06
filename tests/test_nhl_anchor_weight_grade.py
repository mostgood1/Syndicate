"""NHL anchor-weight grader (read-only): refusals, the exact endpoints, and the held-out choice."""
from __future__ import annotations

import pytest

from scripts import nhl_anchor_weight_grade as G

ROW = {"anchor_state": "anchored", "p_home_ml": "0.55", "p_home_ml_raw": "0.65", "anchor_weight": "0.35",
       "home_ml_odds": "-110", "away_ml_odds": "-110", "frozen_at": "2026-12-09T15:00:00Z"}
START = "2026-12-10T00:00:00Z"


def test_refusals():
    r = {}
    assert G.observation({**ROW, "anchor_state": "no_market"}, START, (3, 2), r) is None
    assert G.observation({**ROW, "frozen_at": "2026-12-10T00:05:00Z"}, START, (3, 2), r) is None
    assert G.observation(ROW, START, None, r) is None
    assert G.observation(ROW, START, (2, 2), r) is None
    assert r == {"not_anchored": 1, "frozen_after_puck_drop": 1, "no_final": 1, "tie": 1}


def test_endpoints_are_exact_and_market_is_devigged():
    o = G.observation(ROW, START, (3, 2), {})
    assert o["market"] == pytest.approx(0.5) and o["y"] == 1
    assert G.p_at(o, 0.0) == pytest.approx(0.65)
    assert G.p_at(o, 0.35) == pytest.approx(0.55)


def test_held_out_choice_uses_fit_dates_only():
    good = {**G.observation(ROW, START, (3, 2), {}), "date": "2026-12-10"}   # raw (a=0) closest to the win
    bad = {**G.observation(ROW, START, (1, 2), {}), "date": "2026-12-12"}    # home lost
    rep = G.report([good, bad], "2026-12-11")
    assert rep["held_out"]["chosen_a"] == 0.0
    assert rep["held_out"]["chosen"]["games"] == 1
    assert rep["all"][0]["exact"] is True
