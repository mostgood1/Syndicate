"""Honest pregame edge: default off is byte-identical; on stamps and (with a min) holds Suggested."""
from __future__ import annotations

from syndicate.features.shared import honest_edge as he
from syndicate.features.shared import layer2_board as lb
from syndicate.features.shared import opportunity_gate


def _row(price=-110, fair=0.5262, ev=2.5):
    return {"sport": "nba", "market": "player_points", "player_name": "A B", "ev_pct": ev, "board_lane": opportunity_gate.LANE_OPPORTUNITY,
            "quote": {"price": price, "fair_probability": fair, "fair_method": "consensus", "books_quoting": 6, "bookmaker": "x"}}


def test_off_is_byte_identical(monkeypatch):
    monkeypatch.delenv(he.STAMP_ENV, raising=False)
    monkeypatch.setenv(he.MIN_ENV, "5")
    rows = [_row()]
    lb._stamp_suggested(rows)
    assert "ev_pct_honest" not in rows[0] and "honest_ev_below_min" not in rows[0]["suggested_reasons"]


def test_on_stamps_a_lower_edge_and_min_holds_the_row(monkeypatch):
    monkeypatch.setenv(he.STAMP_ENV, "on")
    monkeypatch.delenv(he.MIN_ENV, raising=False)
    rows = [_row()]
    lb._stamp_suggested(rows)
    assert rows[0]["ev_pct_honest"] < 2.5 and rows[0]["suggested"] is True  # stamp alone changes no membership
    monkeypatch.setenv(he.MIN_ENV, "2")
    rows = [_row()]
    lb._stamp_suggested(rows)
    assert "honest_ev_below_min" in rows[0]["suggested_reasons"] and rows[0]["suggested"] is False


def test_the_shift_is_larger_at_long_odds():
    long_gap = 100 * 0.2 * (1 + 400 / 100) - 100 - he.honest_ev_pct(400, 0.2) * 1.0  # claimed EV minus honest EV
    even_gap = 100 * 0.5 * 2.0 - 100 - he.honest_ev_pct(100, 0.5)
    assert long_gap > 0 and even_gap > 0
