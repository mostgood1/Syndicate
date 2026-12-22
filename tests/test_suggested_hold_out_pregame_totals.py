"""Held-out pregame totals stay off the board's Suggested set (lane college-basketball-owner, 2026-12-22).

Reachability first (off != on), then what the switch must NOT touch: in-play rows, other sports, other markets.
"""
from __future__ import annotations

from syndicate.features.shared import layer2_board as lb
from syndicate.features.shared import opportunity_gate

ENV = "SYNDICATE_SUGGESTED_HOLD_OUT_PREGAME_TOTALS"


def _row(sport="ncaab", market="totals", live=False, line=142.5, segment="full"):
    row = {
        "sport": sport, "event_id": "e1", "market": market, "segment": segment, "side": "over", "line": line,
        "board_lane": opportunity_gate.LANE_OPPORTUNITY, "ev_pct": 4.0,
        "quote": {"price": -105, "bookmaker": "fanduel", "fair_method": "shin", "books_quoting": 5},
    }
    if live:
        row["is_live"] = True
    return row


def test_off_by_default_and_on_holds_out_an_ncaab_pregame_total(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    off = [_row()]
    lb._stamp_suggested(off)
    assert off[0]["suggested"] is True

    monkeypatch.setenv(ENV, "ncaab")
    on = [_row()]
    lb._stamp_suggested(on)
    assert on[0]["suggested"] is False
    assert on[0]["suggested_reasons"] == ["held_out_pregame_total"]


def test_on_leaves_live_rows_other_sports_and_other_markets_alone(monkeypatch):
    monkeypatch.setenv(ENV, "ncaab")
    rows = [_row(live=True), _row(sport="nba"), _row(market="spreads", line=-3.5), _row(market="h2h", line=None)]
    for i, r in enumerate(rows):
        r["event_id"] = f"e{i}"
    lb._stamp_suggested(rows)
    assert [r["suggested"] for r in rows] == [True, True, True, True]


def test_on_covers_segment_and_alt_totals_and_a_list(monkeypatch):
    monkeypatch.setenv(ENV, "nba, ncaab")
    rows = [_row(segment="h1", line=70.5), _row(market="totals_alt", line=150.5), _row(sport="nba", line=220.5)]
    for i, r in enumerate(rows):
        r["event_id"] = f"e{i}"
    lb._stamp_suggested(rows)
    assert [r["suggested"] for r in rows] == [False, False, False]
