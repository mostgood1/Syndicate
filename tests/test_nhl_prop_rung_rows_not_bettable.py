"""A withheld-edge NHL skater rung row (`nhl/prop_rungs.py`) must never become an order candidate.

Trace (2026-12-22, lane portfolio-monitor, coordinator ask about `SYNDICATE_NHL_PROP_RUNG_ROWS` loading): the rows carry a
model probability and NO edge. This test lands venue quotes on them the way the Kalshi / Polymarket joins do (a
`best` / `cells` entry on the board row, priced so the model probability would look like a huge edge) and runs the real
margin model, the modelled-fair sweep, the Layer 2 fan-out and the shortlist's order-candidate collection.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.nhl import prop_rungs as P
from syndicate.features.shared import board_enrichment as be
from syndicate.features.shared import book_margin_model as bmm
from syndicate.features.shared import layer2_board as L
from tests.test_nhl_prop_rungs import NOW, _game, _index

START = "2026-12-07T00:00:00Z"


def _rung():
    grid = [_game()]
    P.add_nhl_prop_rung_rows(grid, _index(), now=NOW)
    row = next(r for r in grid if r.get("synthetic") == P.BOARD_SOURCE and r["market"] == "POINTS" and r["line"] == 1.5)
    row["game"] = {"state": "pregame", "status_token": "7:00P"}
    row["commence_time"] = START
    return grid, row


def _quote(bookmaker, price):
    return {"price": price, "bookmaker": bookmaker, "age_seconds": 20.0, "books_quoting": 1}


def _cells(bookmaker, over, under):
    return {bookmaker: {"over": {"price": over, "bookmaker": bookmaker}, "under": {"price": under, "bookmaker": bookmaker}}}


def _shape_both_sides_best(row):
    row["best"] = {"over": _quote("kalshi", 600), "under": _quote("kalshi", -900)}


def _shape_both_sides_one_book_cells(row):
    row["best"] = {"over": _quote("polymarket", 600), "under": _quote("polymarket", -900)}
    row["cells"] = _cells("polymarket", 600, -900)
    row["books_quoting"] = 1


def _shape_one_sided_over(row):
    row["sides"] = ["over", "under"]
    row["best"] = {"over": _quote("polymarket", 600)}


@pytest.mark.parametrize("shape", [_shape_both_sides_best, _shape_both_sides_one_book_cells, _shape_one_sided_over])
def test_a_venue_quoted_withheld_rung_row_prices_no_model_edge_and_yields_no_order_candidate(shape):
    grid, row = _rung()
    shape(row)
    assert row["projection"]["edge_vs_market_pct"] is None and row["projection"]["model_prob_over"] is not None
    # the board's own sweeps: neither may price the model probability against a venue quote on this row
    profile = bmm.build_margin_profile(grid)
    bmm.apply_margin_model(grid, profile)
    be.attach_modelled_fair_edges(grid)
    assert not row.get("modelled_fair")
    assert row["projection"]["edge_vs_market_pct"] is None
    assert not any(k.startswith("edge_vs_modelled") and v is not None for k, v in row["projection"].items())

    out = L.build_layer2_rows([row])
    for cand in out.get("opportunities") or []:
        assert cand.get("model_edge_pct") is None and cand.get("model_edge_basis") is None
        assert cand.get("ev") is None or cand["ev"] <= 0
    sel = L.select_shortlist(out.get("opportunities") or [], collect_order_candidates=True, min_value_pct=0.0, now=NOW)
    assert sel["order_candidates"] == [] and sel["rows"] == []
