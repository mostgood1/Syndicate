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


# ---- every NHL display-only row type, behind SYNDICATE_LAYER2_MODEL_ONLY_ROW_REFUSAL --------------------------------
from tests import test_nhl_model_rungs as MR  # noqa: E402


def _all_display_only_rows():
    """One grid holding every NHL display-only row type the 01-05 window would load, built by the real builders."""
    grid = [MR._main("totals", 6.5), MR._main("spreads", -1.5, over_price=150, under_price=-180),
            MR._pmain("totals", 1.5)]
    MR.R.add_nhl_rung_rows(grid, MR._period_index(), now=MR.NOW, segments={"full", "p1"})   # game + period rungs
    idx = MR._team_index()
    entry = next(iter(idx.by_pair.values()))
    entry.period_pmfs = {seg: {"total": {0: 0.3, 1: 0.4, 2: 0.3}, "margin": {-1: 0.3, 0: 0.4, 1: 0.3}}
                         for seg in ("p1", "p2", "p3")}
    MR.R.add_nhl_team_rows(grid, idx, now=MR.NOW)                                            # team totals, 3-way, period 3-way
    pgrid = [_game()]
    P.add_nhl_prop_rung_rows(pgrid, _index(), now=NOW)                                       # skater rungs + club saves
    grid += [r for r in pgrid if r.get("synthetic")]
    return [r for r in grid if r.get("synthetic")]


def _quote_both_sides(row):
    sides = [s for s in (row.get("sides") or ["over", "under"])]
    row["game"] = {"state": "pregame", "status_token": "7:00P"}
    row["commence_time"] = START
    row["best"] = {s: _quote("kalshi", 600 if i == 0 else -900) for i, s in enumerate(sides)}


def test_every_display_only_row_type_carries_a_withheld_reason_the_refusal_knows():
    rows = _all_display_only_rows()
    kinds = {(r["synthetic"], r["market"], r.get("segment")) for r in rows}
    assert {k[0] for k in kinds} == {"nhl_rung_ladder", "nhl_team_goal_pmf", "nhl_prop_rung"}
    assert any(k[1] == "team_total_saves" for k in kinds) and any(k[1] == "h2h_3_way" for k in kinds)
    assert any(k[2] == "p1" for k in kinds)
    reasons = L._model_only_edge_reasons()
    assert all(r["projection"]["edge_unavailable_reason"] in reasons for r in rows)


def test_model_only_refusal_is_off_by_default_and_names_every_display_only_row_when_on(monkeypatch):
    rows = _all_display_only_rows()
    for r in rows:
        _quote_both_sides(r)
    monkeypatch.delenv(L.MODEL_ONLY_ROW_REFUSAL_ENV, raising=False)
    off = L.build_layer2_rows(rows)
    assert "model_only_rung_row" not in off["dead_by_reason"]
    monkeypatch.setenv(L.MODEL_ONLY_ROW_REFUSAL_ENV, "on")
    on = L.build_layer2_rows(rows)
    assert on["dead_by_reason"]["model_only_rung_row"] == len(rows) and on["rows_in"] == len(rows)
    assert on["candidates"] == 0
    sel = L.select_shortlist(on.get("opportunities") or [], collect_order_candidates=True, min_value_pct=0.0, now=NOW)
    assert sel["order_candidates"] == [] and sel["rows"] == []


def test_a_bettable_row_is_never_refused_by_the_model_only_rule(monkeypatch):
    monkeypatch.setenv(L.MODEL_ONLY_ROW_REFUSAL_ENV, "on")
    row = {**MR._main("totals", 6.5), "game": {"state": "pregame", "status_token": "7:00P"}, "best": {
        "over": _quote("draftkings", -110), "under": _quote("draftkings", -105)},
        "projection": {"model_prob_over": 0.6, "edge_vs_market_pct": 4.0, "edge_unavailable_reason": "one-sided market"}}
    out = L.build_layer2_rows([row])
    assert "model_only_rung_row" not in out["dead_by_reason"] and out["candidates"] == 2
