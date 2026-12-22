"""Archiving settled live rows (SYNDICATE_LEDGER_ARCHIVE_SETTLED_LIVE_DAYS), default off.

The whole-book readers must see identical totals before and after rows move to the archive."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from syndicate.features.shared import execution_ledger as ledger  # noqa: E402
from syndicate.features.shared.execution_ledger import LIVE, PAPER, STATUS_FILLED, STATUS_SUBMITTED  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_REFRESH_STATE_BACKEND", raising=False)
    monkeypatch.delenv(ledger._ARCHIVE_LIVE_DAYS_ENV, raising=False)
    ledger._ARCHIVE_PARSE_CACHE.clear()
    yield
    ledger._ARCHIVE_PARSE_CACHE.clear()


def _day(back: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=back)).strftime("%Y-%m-%d")


def _live(key, back, *, outcome="won", pnl=4.0, status=STATUS_FILLED, **extra):
    row = {"idempotency_key": key, "mode": LIVE, "status": status, "selected_date": _day(back), "venue": "kalshi",
           "sport": "nfl", "event_id": f"e{key}", "fill_stake_dollars": 10.0, "fill_price": 0.5, "market": "h2h", "side": "home", "outcome": outcome, "pnl_dollars": pnl,
           "submitted_at": _day(back) + "T12:00:00Z"}
    row.update(extra)
    return row


def _paper(key, back=0):
    return {"idempotency_key": key, "mode": PAPER, "status": STATUS_FILLED, "selected_date": _day(back), "venue": "paper"}


def test_off_never_drops_a_live_row():
    rows = [_live(f"l{i}", 60) for i in range(5)] + [_paper("p1"), _paper("p2")]
    kept, n, by_mode, over, dropped = ledger._trim_to_cap(rows, 5)
    assert {r["mode"] for r in dropped} == {PAPER} and over == 0


def test_on_archives_only_old_graded_filled_unresting_live_rows(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_LIVE_DAYS_ENV, "30")
    old_ok = _live("old_ok", 60)
    keep = [
        _live("recent", 5),                                   # too recent
        _live("open", 60, outcome=None, pnl=None),            # ungraded
        _live("submitted", 60, status=STATUS_SUBMITTED),      # unreconciled submit
        _live("resting", 60, venue_open=True),                # still resting at the venue
        _live("nopnl", 60, pnl=None),                         # graded outcome but no pnl
        _live("void", 60, outcome="void", pnl=0.0),           # a void can be superseded later
    ]
    rows = [old_ok] + keep
    kept, n, by_mode, over, dropped = ledger._trim_to_cap(rows, 5)
    assert [r["idempotency_key"] for r in dropped] == ["old_ok"]
    assert {r["idempotency_key"] for r in kept} == {r["idempotency_key"] for r in keep}
    # asked to drop more than exists: nothing else live is touched, the tripwire count says so
    kept2, n2, _, over2, dropped2 = ledger._trim_to_cap(rows, 3)
    assert {r["idempotency_key"] for r in dropped2} == {"old_ok"} and over2 == 2


def test_live_pass_runs_after_settled_paper_and_before_ungraded_paper(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_LIVE_DAYS_ENV, "30")
    settled_paper = dict(_paper("sp"), outcome="won")
    rows = [settled_paper, _live("old", 60), _paper("ungraded")]
    _, _, _, _, dropped = ledger._trim_to_cap(rows, 1)
    assert [r["idempotency_key"] for r in dropped] == ["sp", "old"]


def test_whole_book_readers_see_identical_totals_after_archiving(monkeypatch):
    import live_book_edge_readout as rd

    live = [_live(f"l{i}", 60 + i, pnl=3.0 if i % 2 else -10.0, outcome="won" if i % 2 else "lost") for i in range(6)]
    live += [_live("recent", 3)]
    before = rd.summarize(rd.bets_from_orders([dict(o) for o in live]))
    assert before is not None and before["bets"] == 7  # the readout really counts them
    monkeypatch.setenv(ledger._ARCHIVE_LIVE_DAYS_ENV, "30")
    kept, _, _, _, dropped = ledger._trim_to_cap([dict(o) for o in live], 1)
    assert len(dropped) == 6 and len(kept) == 1
    ledger._archive_rows(dropped)
    monkeypatch.setattr(ledger, "_load", lambda: {"orders": kept})
    after_orders = ledger.live_orders_full()
    assert {o["idempotency_key"] for o in after_orders} == {o["idempotency_key"] for o in live}
    after = rd.summarize(rd.bets_from_orders(after_orders))
    assert after == before
    # the document alone (the pre-change reader) would have lost them
    assert rd.summarize(rd.bets_from_orders(list(kept))) != before


def test_live_orders_full_is_only_live_rows(monkeypatch):
    monkeypatch.setattr(ledger, "_load", lambda: {"orders": [_paper("p"), _live("l", 1)]})
    assert [o["idempotency_key"] for o in ledger.live_orders_full()] == ["l"]
