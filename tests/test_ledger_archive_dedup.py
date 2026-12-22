"""Archive-aware paper dedup + day cap (SYNDICATE_LEDGER_ARCHIVE_DEDUP), default off.

Lane ledger-paper-dedup-archive, 2026-12-22. A paper row that rolled off the capped
document used to be re-placed under the same key, and left the paper day cap's sum.
Reachability first: off != on, then shadow == off, then incremental reading.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndicate.features.shared import execution_guard as guard  # noqa: E402
from syndicate.features.shared import execution_ledger as ledger  # noqa: E402
from syndicate.features.shared.execution_ledger import PAPER, LIVE, OrderRequest, STATUS_FILLED  # noqa: E402

SLATE = "2026-12-22"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_REFRESH_STATE_BACKEND", raising=False)
    monkeypatch.delenv(ledger._ARCHIVE_DEDUP_ENV, raising=False)
    ledger._ARCHIVE_PARSE_CACHE.clear()
    ledger._SLATE_ROWS.clear()
    ledger._SHADOW_COUNTS.update(would_refuse=0, spent_gap_calls=0)
    yield
    ledger._SLATE_ROWS.clear()


def _req(**kw) -> OrderRequest:
    base = dict(position_key="pk1", selected_date=SLATE, venue="paper", sport="nfl", event_id="e1",
                market="Receiving Yards", side="over", requested_price=-110.0, requested_stake_dollars=10.0)
    base.update(kw)
    return OrderRequest(**base)


def _archive(req: OrderRequest, *, status=STATUS_FILLED, mode=PAPER, stake=10.0):
    ledger._archive_rows([{"idempotency_key": ledger.idempotency_key(req), "mode": mode, "status": status,
                           "selected_date": req.selected_date, "venue": req.venue, "fill_stake_dollars": stake}])


def _place(req):
    state = {"orders": []}
    rec, created = ledger._record_into_state(state, req, mode=PAPER)
    return rec, created


def test_off_replaces_an_archived_bet(monkeypatch):
    req = _req(); _archive(req)
    assert _place(req)[1] is True


def test_on_refuses_an_archived_bet(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "on")
    req = _req(); _archive(req)
    rec, created = _place(req)
    assert created is False and rec["idempotency_key"] == ledger.idempotency_key(req)


def test_on_still_places_a_different_bet_and_a_rejected_one(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "on")
    _archive(_req())
    assert _place(_req(position_key="pk2"))[1] is True
    rej = _req(position_key="pk3"); _archive(rej, status=ledger.STATUS_REJECTED)
    assert _place(rej)[1] is True


def test_shadow_behaves_as_off_and_counts(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "shadow")
    req = _req(); _archive(req)
    assert _place(req)[1] is True
    assert ledger._SHADOW_COUNTS["would_refuse"] == 1


def test_live_mode_and_other_slates_are_untouched(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "on")
    req = _req(); _archive(req)
    state = {"orders": []}
    assert ledger._record_into_state(state, req, mode=LIVE)[1] is True
    assert _place(_req(selected_date="2026-12-23"))[1] is True


def test_incremental_read_sees_rows_appended_later(monkeypatch):
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "on")
    a = _req(); _archive(a)
    assert _place(a)[1] is False
    b = _req(position_key="pk9")
    assert _place(b)[1] is True
    _archive(b)
    assert _place(b)[1] is False
    entry = next(iter(ledger._SLATE_ROWS.values()))
    assert entry["offset"] == (ledger._archive_dir() / "orders_2026-12.jsonl").stat().st_size


def test_spent_today_counts_archived_paper_rows_only_when_on(monkeypatch):
    req = _req(); _archive(req, stake=25.0)
    assert guard.spent_today(SLATE, mode=PAPER)["orders"] == 0  # off: today's behaviour
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "shadow")
    assert guard.spent_today(SLATE, mode=PAPER)["orders"] == 0
    assert ledger._SHADOW_COUNTS["spent_gap_calls"] == 1
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "on")
    got = guard.spent_today(SLATE, mode=PAPER)
    assert got["orders"] == 1 and got["dollars"] == 25.0
    assert guard.spent_today(SLATE, mode=LIVE)["orders"] == 0


def test_alt_ladder_cap_held_orders_see_archived_rows_only_when_on(monkeypatch):
    from pipeline import portfolio_commit as pc

    req = _req(venue="paper"); _archive(req)
    assert pc.archived_held_orders(SLATE, []) == []
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "shadow")
    assert pc.archived_held_orders(SLATE, []) == []
    monkeypatch.setenv(ledger._ARCHIVE_DEDUP_ENV, "on")
    got = pc.archived_held_orders(SLATE, [])
    assert [r["idempotency_key"] for r in got] == [ledger.idempotency_key(req)]
    assert pc.archived_held_orders(SLATE, got) == []  # already held in the document
    rej = _req(position_key="pk5"); _archive(rej, status=ledger.STATUS_REJECTED)
    assert len(pc.archived_held_orders(SLATE, [])) == 1
