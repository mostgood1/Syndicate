"""One joined chain with FAKE venue replies and no venue call: a live Kalshi position is open, a take-profit
exit fires and fills PARTLY, the venue's holdings reconcile against what is left, and the game then settles the
remainder. Each step is unit-tested elsewhere (`test_execution_exits`, `test_paper_settlement_exits`); this is the
join, so the first real position on the laptop is not the first time they run together."""
from __future__ import annotations

import copy
from datetime import datetime, timezone

import pytest

from syndicate.features.shared import execution_exits as ex
from syndicate.features.shared import paper_settlement as ps

KEY = "b" * 24
TICKER = "KXNBATOTAL-26OCT19AAABBB-216"
NOW = datetime(2026, 10, 19, 20, 0, tzinfo=timezone.utc)
TODAY = "2026-10-19"


def _entry():
    return {
        "idempotency_key": KEY, "mode": "live", "venue": "kalshi", "venue_ticker": TICKER, "status": "filled",
        "outcome": None, "selected_date": TODAY, "commence_time": "2026-10-19T23:30:00Z", "sport": "nba",
        "market": "totals", "side": "over", "line": 215.5, "requested_price": 0.54,
        "requested_stake_dollars": 5.4, "fill_price": 0.54, "fill_stake_dollars": 5.40, "fees_dollars": 0.10,
        "submitted_at": "2026-10-18T12:00:00Z",
    }


def _market():
    return {"ticker": TICKER, "status": "active", "yes_bid_dollars": "0.8000", "yes_ask_dollars": "0.8200",
            "no_bid_dollars": "0.1800", "no_ask_dollars": "0.2000", "yes_bid_size_fp": "100.00"}


def test_open_partial_exit_reconcile_settle(monkeypatch):
    monkeypatch.setenv("SYNDICATE_EXIT_MODE", "live")
    monkeypatch.setenv("SYNDICATE_EXIT_LIVE_ARMED", "1")
    monkeypatch.setenv("SYNDICATE_EXECUTION_LIVE_ARMED", "1")
    monkeypatch.setattr("syndicate.features.shared.execution_guard.kill_switch_engaged",
                        lambda: {"engaged": False, "source": "clear"})
    # 1. open: the filled live order is a held position of 10 contracts
    positions, _ = ex.open_positions([_entry()], today=TODAY)
    assert len(positions) == 1 and positions[0].contracts == pytest.approx(10.0)
    # 2. the rule fires on a 0.80 bid
    decision = ex.evaluate_exit(positions[0], _market(), margin=0.05, fair_buffer=0.0, now=NOW)
    assert decision["rule"] == ex.RULE_TAKE_PROFIT and decision["bid"] == 0.80
    # 3. the exit is sent (fake reply) and fills only 4 of 10
    state = ex._empty_state()
    sent = []

    def send(body):
        sent.append(body)
        return {"state": "filled", "filled_count": 4, "fill_cost_dollars": 3.20, "outcome_side": "yes",
                "fees_dollars": 0.05, "order_id": "ord-x", "venue_status": "executed"}

    out = ex.place_exit(state, positions[0], decision, sellable=10.0, send=send, persist=lambda s: None)
    assert out["placed"] is True and len(sent) == 1 and sent[0]["reduce_only"] is True
    # 4. what is left is 6, and the venue's holdings agree
    held, fully_sold = ex.net_of_live_sales(positions, state)
    assert fully_sold == 0 and held[0].contracts == pytest.approx(6.0)
    rec = ex.reconcile_positions(held, {"status": "ok", "positions": {TICKER: 6.0}})
    assert rec["status"] == "ok" and rec["mismatches"] == []
    # 5. the game goes over; settlement books the sale plus the remainder, not the whole stake
    import syndicate.features.shared.execution_ledger as led

    ledger = {"orders": [copy.deepcopy(_entry())]}
    monkeypatch.setattr(led, "_load", lambda: ledger)
    monkeypatch.setattr(led, "_persist", lambda s: None)
    monkeypatch.setattr(ex, "load_state", lambda: copy.deepcopy(state))
    result = ps.settle_orders(TODAY, resolver=lambda order: {"current_value": 230.0, "is_final": True,
                                                              "started": True})
    graded = ledger["orders"][0]
    assert result["graded"] == 1 and graded["outcome"] == "won"
    assert graded["exit_applied"]["contracts_sold"] == 4
    # 4 sold: 3.20 - 0.05; 6 held to a win: 6.00; cost 5.40 + entry fee 0.10
    assert graded["pnl_dollars"] == pytest.approx(3.20 - 0.05 + 6.0 - 5.40 - 0.10, abs=0.02)
