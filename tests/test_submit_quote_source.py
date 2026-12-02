"""A live order's `venue_quote_at_submit` comes only from a read its OWN build made (lane kalshi-submit-quote-source,
2026-11-29).

Measured 2026-11-29 on the fleet's live Kalshi orders submitted from 2026-11-24T13:00Z: taker rows' quote was read
0.1-1.4 s before submit, maker-pilot rows' 8.9-13.6 s before. `maker_price` saved no quote, so `place_order` took the
one the every-cycle dry run (`verify_order_paths` -> `_kalshi_price_for`) had left under the same idempotency key
(stake and `execution_style` are not in it). Ledger-only: nothing reads the quote to place, size, hold or exit.
"""
from __future__ import annotations

import dataclasses

import pytest

from syndicate.features.shared import execution_ledger as ledger
from syndicate.features.shared import kalshi_maker_pilot as mp
from syndicate.features.shared.execution_ledger import (
    LIVE,
    STATUS_FILLED,
    OrderRequest,
    idempotency_key,
    place_order,
)

# What the dry run leaves behind, ~10 s before the real build reads the market again.
DRY_RUN_QUOTE = {"source": "kalshi_live_market", "fetched_at": "2026-11-28T20:00:00Z", "contract_side": "yes",
                 "price_used": 0.47, "yes_bid": 0.43, "yes_ask": 0.47}
BUILD_QUOTE = {"source": "kalshi_live_market", "fetched_at": "2026-11-28T20:00:10Z", "contract_side": "yes",
               "price_used": 0.46, "yes_bid": 0.44, "yes_ask": 0.46}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    for key in ("SYNDICATE_EXECUTION_MODE", "SYNDICATE_EXECUTION_LIVE_ARMED", "SYNDICATE_REFRESH_STATE_BACKEND"):
        monkeypatch.delenv(key, raising=False)
    ledger._SUBMIT_QUOTES.clear()
    mp._routed_here.clear()
    yield
    ledger._SUBMIT_QUOTES.clear()
    mp._routed_here.clear()


def _armed(monkeypatch):
    monkeypatch.setenv("SYNDICATE_EXECUTION_MODE", "live")
    monkeypatch.setenv("SYNDICATE_EXECUTION_LIVE_ARMED", "1")


def _request(**overrides) -> OrderRequest:
    base = {"position_key": "qs-1", "selected_date": "2026-11-28", "venue": "kalshi", "sport": "nba",
            "event_id": "evt-1", "market": "totals", "side": "over", "line": 215.5, "requested_price": 0.46,
            "requested_stake_dollars": 4.6, "venue_ticker": "KXNBATOTAL-26NOV28AAABBB-216",
            "commence_time": "2026-11-29T01:00:00Z"}
    base.update(overrides)
    return OrderRequest(**base)


class _Build:
    """A two-phase adapter. `quote=None` saves nothing at build, as in-play's `LivePrice` and the old
    `maker_price` did; otherwise it saves `quote`, as `_kalshi_price_for` does inside the real build."""

    def __init__(self, quote=None):
        self.quote = quote

    def build(self, request):
        if self.quote is not None:
            ledger.note_submit_quote(request, self.quote)
        return lambda: {"status": STATUS_FILLED, "fill_price": 0.46, "fill_stake_dollars": 4.6}

    def __call__(self, request):
        return self.build(request)()


def test_a_quote_saved_before_the_build_never_reaches_the_row(monkeypatch):
    _armed(monkeypatch)
    request = _request()
    ledger.note_submit_quote(request, DRY_RUN_QUOTE)  # the dry run, one cycle step earlier
    record = place_order(request, submit=_Build(quote=None), mode=LIVE)
    row = ledger.find_order(record["idempotency_key"])
    assert row["status"] == STATUS_FILLED
    assert not row.get("venue_quote_at_submit")
    assert ledger._SUBMIT_QUOTES == {}


def test_the_builds_own_read_is_the_one_kept(monkeypatch):
    _armed(monkeypatch)
    request = _request()
    ledger.note_submit_quote(request, DRY_RUN_QUOTE)
    record = place_order(request, submit=_Build(quote=BUILD_QUOTE), mode=LIVE)
    assert ledger.find_order(record["idempotency_key"])["venue_quote_at_submit"] == BUILD_QUOTE
    assert ledger._SUBMIT_QUOTES == {}


def _market(**m):
    return lambda ticker: {"status": "ok", "market": m}


BOOK = {"yes_bid_dollars": "0.4400", "yes_ask_dollars": "0.4700", "no_bid_dollars": "0.5300",
        "no_ask_dollars": "0.5600", "yes_bid_size_fp": "120", "yes_ask_size_fp": "80"}


def test_a_maker_pilot_build_keeps_its_own_read_at_the_posted_price(monkeypatch):
    from syndicate.features.shared import kalshi_orders as ko

    _armed(monkeypatch)
    sent = []
    monkeypatch.setattr(ko, "build_order_body", lambda request, price_dollars: {"price": price_dollars})
    monkeypatch.setattr(ko, "submit_order", lambda request, price_dollars: sent.append(price_dollars) or {
        "status": "submitted", "venue_order_id": "v-1", "venue_status": "resting"})
    request = dataclasses.replace(_request(requested_stake_dollars=5.0), execution_style="maker_pilot")
    ledger.note_submit_quote(request, DRY_RUN_QUOTE)
    submit = mp.maker_submitter(lambda r: mp.maker_price(r, fetch=_market(**BOOK)))
    record = place_order(request, submit=submit, mode=LIVE)
    quote = ledger.find_order(record["idempotency_key"])["venue_quote_at_submit"]
    assert sent == [0.45]  # min(bid + 1c, ask - 1c)
    assert quote["source"] == "kalshi_live_market"
    assert quote["price_used"] == 0.45  # the posted price, not the dry run's taker ask
    assert quote["contract_side"] == "yes"
    assert (quote["yes_bid"], quote["yes_ask"], quote["no_bid"], quote["no_ask"]) == (0.44, 0.47, 0.53, 0.56)
    assert quote["fetched_at"] != DRY_RUN_QUOTE["fetched_at"]
    assert ledger._SUBMIT_QUOTES == {}


def test_a_maker_price_that_refuses_keeps_no_quote():
    request = _request()
    assert mp.maker_price(request, fetch=_market(yes_bid_dollars=None, yes_ask_dollars="0.4700")) is None
    assert mp.maker_price(request, fetch=lambda t: {"status": "error", "reason": "x"}) is None
    assert idempotency_key(request) not in ledger._SUBMIT_QUOTES


def test_an_inplay_build_keeps_its_own_read(monkeypatch):
    # 2026-12-02: `LivePrice` saved no quote, so 0 of 18 in-game Kalshi orders from 2026-11-24T13:00Z had one.
    from syndicate.features.shared import inplay_entries_live as live
    from syndicate.features.shared import kalshi_client
    from syndicate.features.shared import kalshi_orders as ko

    _armed(monkeypatch)
    monkeypatch.setattr(kalshi_client, "fetch_market", _market(**BOOK))
    monkeypatch.setattr(ko, "build_order_body", lambda request, price_dollars: {"price": price_dollars})
    monkeypatch.setattr(ko, "submit_order", lambda request, price_dollars: {
        "status": "submitted", "venue_order_id": "v-2", "venue_status": "executed"})
    request = _request(position_key="ingame:qs-2")
    ledger.note_submit_quote(request, DRY_RUN_QUOTE)
    submit = live.ioc_submitter(ko.kalshi_submitter(live.LivePrice(0.47, "yes")))
    record = place_order(request, submit=submit, mode=LIVE)
    quote = ledger.find_order(record["idempotency_key"])["venue_quote_at_submit"]
    assert quote["source"] == "kalshi_live_market"
    assert quote["price_used"] == 0.47 and quote["contract_side"] == "yes"
    assert (quote["yes_bid"], quote["yes_ask"]) == (0.44, 0.47)
    assert quote["fetched_at"] != DRY_RUN_QUOTE["fetched_at"]
    assert ledger._SUBMIT_QUOTES == {}


def test_an_inplay_quote_failure_never_stops_the_price(monkeypatch):
    from syndicate.features.shared import inplay_entries_live as live
    from syndicate.features.shared import kalshi_client
    import pipeline.execute_portfolio as ep

    monkeypatch.setattr(kalshi_client, "fetch_market", _market(**BOOK))
    monkeypatch.setattr(ep, "_kalshi_submit_quote", lambda *a, **k: 1 / 0)
    assert live.LivePrice(0.47, "yes")(_request()) == 0.47
