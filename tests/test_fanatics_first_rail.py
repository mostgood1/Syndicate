"""Fanatics first on the rail (Amyn 2026-12-29). Display only: the live-rail row carries Fanatics's price at the row's own line, lifted out of
`book_prices` before the wire drops it; `None` says "no Fanatics line at this number", an absent key says nothing."""
from __future__ import annotations

import pathlib

from syndicate.features.shared import live_rail_rows as lrr

_TPL = (pathlib.Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")


def _card(prices):
    q = {"price": 105, "bookmaker": "betmgm", "book_age_seconds": 12.0}
    if prices is not None:
        q["book_prices"] = prices
    return {"kind": "game", "market_state": "live", "market": "totals", "line": 141.5, "quote": q}


def test_fanatics_price_is_carried_when_quoted():
    assert lrr.trim_row(_card({"draftkings": -115, "fanatics": -110}))["quote"]["fanatics_price"] == -110


def test_no_fanatics_in_book_prices_is_none_and_no_book_prices_is_absent():
    assert lrr.trim_row(_card({"draftkings": -115}))["quote"]["fanatics_price"] is None
    assert "fanatics_price" not in lrr.trim_row(_card(None))["quote"]


def test_book_prices_itself_is_still_not_on_the_wire_and_other_fields_unchanged():
    row = lrr.trim_row(_card({"draftkings": -115, "fanatics": -110}))
    assert "book_prices" not in row["quote"] and row["quote"]["bookmaker"] == "betmgm" and row["quote"]["book_age_seconds"] == 12.0


def test_page_says_no_fanatics_line_at_this_number_and_says_nothing_when_unknown():
    assert "no Fanatics line at this number" in _TPL and "m.fanatics !== undefined" in _TPL
