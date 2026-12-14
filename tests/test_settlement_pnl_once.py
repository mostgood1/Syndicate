"""`SYNDICATE_SETTLEMENT_PNL_ONCE`: settle several dates, then report the P&L once.

Reachability first (off != on): the off path must keep printing the report from
every `settle_orders` call, and the on path must load the full history ONCE for
all the dates, printing a per-date block for each and the all-time block once.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import execution_ledger as ledger
from syndicate.features.shared import paper_settlement as settle
from syndicate.features.shared.execution_ledger import OrderRequest, place_order

D1, D2 = "2026-10-03", "2026-10-04"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_REFRESH_STATE_BACKEND", "file")
    monkeypatch.setenv("SYNDICATE_EXECUTION_MODE", "paper")
    monkeypatch.delenv(settle.SETTLEMENT_PNL_ONCE_ENV, raising=False)
    (tmp_path / "intelligence").mkdir(parents=True, exist_ok=True)
    yield


def _place(date, key):
    place_order(OrderRequest(position_key=key, selected_date=date, venue="paper", sport="mlb",
                             event_id=f"evt-{key}", market="totals", side="over", requested_price=-110.0,
                             requested_stake_dollars=10.0, line=8.5, book="draftkings", game_pk="777"))


def _resolver(_order):
    return {"current_value": 10.0, "is_final": True, "started": True}


def _no_close(_orders, _date):
    return {}


@pytest.fixture
def loads(monkeypatch):
    calls = []
    real = ledger.full_history_orders

    def counting(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(ledger, "full_history_orders", counting)
    return calls


def test_switch_is_off_when_absent(monkeypatch):
    assert settle.settlement_pnl_once_enabled() is False
    for value, want in (("on", True), ("1", True), ("off", False), ("", False)):
        monkeypatch.setenv(settle.SETTLEMENT_PNL_ONCE_ENV, value)
        assert settle.settlement_pnl_once_enabled() is want


def test_off_each_settle_reports_and_reloads_history(loads, capsys):
    _place(D1, "a")
    _place(D2, "b")
    settle.settle_orders(D1, resolver=_resolver, closer=_no_close)
    settle.settle_orders(D2, resolver=_resolver, closer=_no_close)
    out = capsys.readouterr().out
    assert len(loads) == 2
    assert out.count("PNL all_time book=portfolio") == 2
    assert f"PNL date={D1} book=portfolio" in out and f"PNL date={D2} book=portfolio" in out


def test_on_settles_quietly_then_reports_every_date_once(loads, capsys):
    _place(D1, "a")
    _place(D2, "b")
    r1 = settle.settle_orders(D1, resolver=_resolver, closer=_no_close, report_pnl=False)
    r2 = settle.settle_orders(D2, resolver=_resolver, closer=_no_close, report_pnl=False)
    assert r1["graded"] == 1 and r2["graded"] == 1          # grading is unchanged
    quiet = capsys.readouterr().out
    assert "PNL " not in quiet and len(loads) == 0
    settle.report_settlement_pnl([D1, D2, ""])
    out = capsys.readouterr().out
    assert len(loads) == 1
    assert out.count("PNL all_time book=portfolio") == 1
    assert out.count("PNL all_time book=venue_comparison") == 1
    # Each date's line carries the same numbers the per-date report would: graded after both settles.
    assert f"PNL date={D1} book=portfolio settled=1" in out and f"PNL date={D2} book=portfolio settled=1" in out
    assert "PNL all_time book=portfolio settled=2" in out


def test_report_never_raises(monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(ledger, "full_history_orders", boom)
    settle.report_settlement_pnl([D1, D2])
    assert f"PNL_FAILED date={D1},{D2}" in capsys.readouterr().out
    settle.report_settlement_pnl([])  # nothing to report: no load, no line


def test_the_worker_tick_reports_once_after_the_date_loop():
    """The call site, pinned (off != on): the build passes the switch into every settle and reports after the loop."""
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "pipeline" / "intelligence_state.py").read_text(encoding="utf-8")
    switch_at = source.index("_pnl_once = settlement_pnl_once_enabled()")
    settle_at = source.index("settle_orders(_settle_date, report_pnl=not _pnl_once)", switch_at)
    report_at = source.index("report_settlement_pnl([d for d in _dates if d])", settle_at)
    assert source.index("maybe_settle_archived(", report_at) > report_at
