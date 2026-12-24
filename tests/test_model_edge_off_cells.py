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
