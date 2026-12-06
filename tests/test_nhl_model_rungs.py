"""NHL model-only rungs (`nhl/model_rungs.py`): default off, anchored to the main line, edge withheld, home frame."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.nhl import model_rungs as R
from syndicate.features.nhl.game_projections import NhlGameProjectionEntry, NhlGameProjectionIndex, _norm_team

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
START = "2026-12-07T00:00:00Z"
TOTAL = {4: 0.15, 5: 0.2, 6: 0.25, 7: 0.2, 8: 0.12, 9: 0.08}
# Home-positive margin, no zero (overtime decides).
MARGIN = {-3: 0.08, -2: 0.12, -1: 0.2, 1: 0.25, 2: 0.18, 3: 0.12, 4: 0.05}


def _index(home="Pittsburgh Penguins", away="San Jose Sharks", anchored=True):
    idx = NhlGameProjectionIndex(date="2026-12-06")
    idx.by_pair[(_norm_team(home), _norm_team(away))] = NhlGameProjectionEntry(
        home=home, away=away, p_home_ml=0.57, model_total=6.4, model_spread=0.4, p_home_pl_minus_1_5=0.35,
        p_over=0.5, totals_line_used=6.5, anchor_state="anchored" if anchored else "no_market",
        total_pmf=dict(TOTAL), margin_pmf=dict(MARGIN))
    return idx


def _main(market, line, over_price=-110, under_price=-110, home="Pittsburgh Penguins", away="San Jose Sharks"):
    # The fleet grid's shape (12-06): sides `over`/`under` or `away`/`home`, consensus = one American price per side.
    over, under = ("over", "under") if market == "totals" else ("home", "away")
    return {"sport": "nhl", "kind": "game", "event_id": "e1", "market": market, "segment": "full", "line": line,
            "home_team": home, "away_team": away, "commence_time": START, "books_quoting": 5,
            "sides": [over, under] if market == "totals" else [under, over],
            "consensus": {over: over_price, under: under_price}}


def test_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(R.RUNG_ROWS_ENV, raising=False)
    assert R.enabled() is False
    monkeypatch.setenv(R.RUNG_ROWS_ENV, "on")
    assert R.enabled() is True


def test_rows_are_anchored_to_the_main_line_and_withhold_edge():
    grid = [_main("totals", 6.5)]
    out = R.add_nhl_rung_rows(grid, _index(), now=NOW)
    rungs = [r for r in grid if r.get("synthetic") == R.BOARD_SOURCE]
    assert out["rows_added"]["totals_alt"] == len(rungs) > 0
    assert 6.5 not in {r["line"] for r in rungs}  # the main line is the book's row, never duplicated
    by_line = {r["line"]: r["projection"]["model_prob_over"] for r in rungs}
    assert by_line[5.5] > by_line[7.5]  # monotone
    for r in rungs:
        assert r["market"] == "totals_alt"
        assert r["projection"]["edge_vs_market_pct"] is None
        assert r["projection"]["edge_unavailable_reason"] == R.RUNG_EDGE_REASON
        assert r["books_quoting"] == 0
    anchor = rungs[0]["rung_anchor"]
    assert anchor["main_line"] == 6.5 and anchor["main_fair"] == pytest.approx(0.5)


def test_spread_rows_price_the_home_margin_in_the_board_frame():
    grid = [_main("spreads", 1.5, over_price=204, under_price=-276)]
    R.add_nhl_rung_rows(grid, _index(), now=NOW)
    anchor = next(r for r in grid if r.get("synthetic"))["rung_anchor"]
    assert anchor["main_fair"] == pytest.approx((100 / 304) / (100 / 304 + 276 / 376), abs=1e-4)
    p = {r["line"]: r["projection"]["model_prob_over"] for r in grid if r.get("synthetic")}
    # P(home margin > L) falls as L rises.
    assert p[-0.5] > p[0.5] > p[2.5] > p[3.5]
    # Board home is hockeysim's AWAY: the margin is restated, so the same line prices the other tail.
    flipped = [_main("spreads", 1.5, over_price=204, under_price=-276, home="San Jose Sharks",
                     away="Pittsburgh Penguins")]
    R.add_nhl_rung_rows(flipped, _index(), now=NOW)
    q = {r["line"]: r["projection"]["model_prob_over"] for r in flipped if r.get("synthetic")}
    assert q[-0.5] < p[-0.5]


def test_refusals():
    grid = [{**_main("totals", 6.5), "commence_time": "2026-12-06T17:00:00Z"}]
    assert R.add_nhl_rung_rows(grid, _index(), now=NOW)["refused"] == {"started": 1}
    grid = [_main("totals", 6.5)]
    assert R.add_nhl_rung_rows(grid, _index(anchored=False), now=NOW)["refused"] == {"sim_not_anchored": 1}
    grid = [_main("totals", 6.5, home="Boston Bruins", away="Carolina Hurricanes")]
    assert R.add_nhl_rung_rows(grid, _index(), now=NOW)["refused"] == {"no_sim_game": 1}
    assert len(grid) == 1


def test_polymarket_admits_nhl_alt_rows_only_by_name(monkeypatch):
    from syndicate.features.shared import polymarket_board_join as j

    monkeypatch.delenv(j.ALT_LINE_LEAGUES_ENV, raising=False)
    assert j._alt_game_line_base("totals_alt", "nhl") is None
    monkeypatch.setenv(j.ALT_LINE_LEAGUES_ENV, "nhl")
    assert j._alt_game_line_base("totals_alt", "nhl") == "totals"
    assert j._alt_game_line_base("spreads_alt", "nhl") == "spreads"
