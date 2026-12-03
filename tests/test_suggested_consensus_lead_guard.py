"""Consensus-lead guard on in-play Suggested rows (lane `inplay-fresh-price-loss`, 2026-12-03).

Reachability first (off != on), then the helper's unknown handling, then the recorder field.
"""

from __future__ import annotations

from syndicate.features.shared import layer2_board as lb
from syndicate.features.shared import opportunity_gate
from syndicate.features.shared.opportunity_population_ledger import population_record

ENV = "SYNDICATE_SUGGESTED_CONSENSUS_LEAD_GUARD"


def _row(book_age, consensus_age):
    return {
        "sport": "nba",
        "event_id": "e1",
        "market": "totals",
        "segment": "full",
        "side": "over",
        "line": 225.5,
        "board_lane": opportunity_gate.LANE_OPPORTUNITY,
        "ev_pct": 4.0,
        "quote": {
            "price": -105,
            "bookmaker": "fanduel",
            "fair_method": "shin",
            "books_quoting": 5,
            "book_age_seconds": book_age,
            "consensus_age_seconds": consensus_age,
        },
    }


def test_off_by_default_and_on_refuses_a_book_ahead_of_consensus(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    off = [_row(20.0, 400.0)]
    lb._stamp_suggested(off)
    assert off[0]["suggested"] is True

    monkeypatch.setenv(ENV, "1")
    on = [_row(20.0, 400.0)]
    lb._stamp_suggested(on)
    assert on[0]["suggested"] is False
    assert "priced_book_ahead_of_consensus" in on[0]["suggested_reasons"]


def test_on_keeps_books_that_moved_together_or_lag_the_consensus(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rows = [_row(100.0, 150.0), _row(500.0, 30.0)]
    for r, line in zip(rows, (225.5, 226.5)):
        r["line"] = line
    lb._stamp_suggested(rows)
    assert [r["suggested"] for r in rows] == [True, True]


def test_unknown_clock_is_not_refused(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    for book_age, consensus in ((None, 400.0), (20.0, None)):
        rows = [_row(book_age, consensus)]
        lb._stamp_suggested(rows)
        assert rows[0]["suggested"] is True


def _grid_row(state):
    return {
        "game": {"state": state},
        "cells": {
            "fanduel": {"over": {"price": -105, "age_seconds": 10.0}},
            "draftkings": {"over": {"price": -110, "age_seconds": 300.0}},
            "betmgm": {"over": {"price": -112, "age_seconds": 500.0}},
            "bovada": {"over": {"price": -110, "age_seconds": 100.0, "stale": True}},
            "caesars": {"over": {"price": -110, "age_seconds": 5000.0}},
        },
    }


def test_consensus_age_is_median_of_other_fresh_books_in_play_only():
    # fanduel priced (excluded); bovada stale and caesars past the live book-clock ceiling excluded.
    assert lb._consensus_book_age(_grid_row("live"), "over", "fanduel") == 400.0
    assert lb._consensus_book_age(_grid_row("scheduled"), "over", "fanduel") is None
    assert lb._consensus_book_age({"game": {"state": "live"}, "cells": {}}, "over", "fanduel") is None


def test_recorder_carries_the_consensus_clock():
    rec = population_record(_row(20.0, 400.0), "k", "2026-12-03T00:00:00Z", sport="nba")
    assert rec["ca"] == 400.0
    assert population_record(_row(20.0, None), "k", "t", sport="nba")["ca"] is None
