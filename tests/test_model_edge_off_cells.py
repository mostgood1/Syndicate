"""Per-cell switch that stops a model edge from sizing a stake (default off).

Lane decision-engine, 2026-12-24: graded reads found no information beyond the close for NFL, NHL, NBA and
NCAAF game lines. A listed cell sizes on market fair (price difference), never on the model edge.
"""
from __future__ import annotations

import pytest

from syndicate.features.shared.portfolio_commit import (
    _refuses_in_play_market_fair,
    _sizing_model_edge,
    sizing_basis_of,
    sizing_inputs_from_row,
)

ENV = "SYNDICATE_PORTFOLIO_MODEL_EDGE_OFF_CELLS"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_FAIR_NOISE_PP", "0")
    monkeypatch.delenv("SYNDICATE_PORTFOLIO_MARKET_FAIR_SPORTS", raising=False)


def _row(sport="nfl", market="totals", **kw):
    row = {"sport": sport, "market": market, "quote": {"price": -110}, "ev_pct": 4.5,
           "model_edge_pct": 3.0, "score": {"price_reliability": 1.0}}
    row.update(kw)
    return row


def test_absent_is_byte_identical(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert _sizing_model_edge(_row()) is not None
    assert sizing_basis_of(_row()) == "model_edge"


def test_listed_cell_sizes_on_market_fair_and_is_reachable(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    off_inputs, off_reason = sizing_inputs_from_row(_row())
    monkeypatch.setenv(ENV, "nfl:totals")
    inputs, reason = sizing_inputs_from_row(_row())
    assert reason is None and inputs is not None  # price-difference row still admitted
    assert sizing_basis_of(_row()) == "market_fair"
    assert _sizing_model_edge(_row()) is None
    assert inputs != off_inputs  # off != on


def test_only_the_listed_cell_changes(monkeypatch):
    monkeypatch.setenv(ENV, "nfl:totals")
    assert sizing_basis_of(_row(market="spreads")) == "model_edge"
    assert sizing_basis_of(_row(sport="nba")) == "model_edge"
    assert sizing_basis_of(_row(player_name="X Y")) == "model_edge"


def test_garbage_entries_admit_nothing(monkeypatch):
    monkeypatch.setenv(ENV, "nfl,:totals,nfl:bogus")
    assert sizing_basis_of(_row()) == "model_edge"


def test_listed_cell_is_refused_in_play(monkeypatch):
    monkeypatch.setenv(ENV, "nfl:totals")
    assert _refuses_in_play_market_fair(_row(is_live=True)) is True
    assert _refuses_in_play_market_fair(_row()) is False


# --- ranking and the Bet slip read the same switch ---------------------------


def test_board_score_drops_the_sim_term_for_a_listed_cell(monkeypatch):
    from syndicate.features.shared.quote_enrichment import _attach_board_score

    def score(row):
        _attach_board_score(row, {"ev_pct": 3.0, "books_quoting": 6, "book_age_seconds": 5})
        return row["board_score_components"]["sim_component"]

    monkeypatch.delenv(ENV, raising=False)
    assert score({"sport": "nfl", "market": "totals", "model_edge_pct": 8.0}) not in (None, 0.0)
    monkeypatch.setenv(ENV, "nfl:totals")
    assert score({"sport": "nfl", "market": "totals", "model_edge_pct": 8.0}) is None
    assert score({"sport": "nfl", "market": "spreads", "model_edge_pct": 8.0}) not in (None, 0.0)  # other cell untouched


def test_bet_slip_model_rule_shows_nothing_for_a_listed_cell(monkeypatch):
    from datetime import datetime, timezone

    from syndicate.features.shared import bet_slip

    rule = next(r for r in bet_slip.RULES if r.rule_id == "P_ncaaf_ev5_8") if hasattr(bet_slip.RULES[0], "rule_id") \
        else next(r for r in bet_slip.RULES if r.id == "P_ncaaf_ev5_8")
    cand = bet_slip.Candidate(rule=rule, sport="ncaaf", event_id="e", market="totals", segment="full", side="under",
                              line=46.5, p_model=0.56, p_fair=0.5, row={})
    monkeypatch.setenv(ENV, "ncaaf:totals")
    counts: dict = {}
    out = bet_slip.evaluate(cand, date_str="2026-12-24", now=datetime.now(timezone.utc), unit=10.0, counts=counts)
    assert out is None and counts.get("model_edge_off_cell") == 1
    monkeypatch.delenv(ENV, raising=False)
    counts = {}
    bet_slip.evaluate(cand, date_str="2026-12-24", now=datetime.now(timezone.utc), unit=10.0, counts=counts)
    assert "model_edge_off_cell" not in counts  # off != on
