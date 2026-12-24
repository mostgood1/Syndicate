"""Venue book recorder: off is identical, on writes beside real exits, and a failing recorder never stops an exit."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import execution_exits as ex
from syndicate.features.shared import venue_book_recorder as rec
from tests.test_execution_exits import NOW, TODAY, _market, _order, _pm_book, _pm_order, _quotes


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.delenv("SYNDICATE_REFRESH_STATE_BACKEND", raising=False)
    monkeypatch.delenv(rec.ENV, raising=False)
    monkeypatch.setenv("SYNDICATE_EXIT_TAKE_PROFIT_MARGIN", "0.05")
    rec._capped_days.clear()
    yield


def _raw_book():
    return {"state": "MARKET_STATE_OPEN",
            "bids": [{"px": {"value": f"0.{64 - i}00"}, "qty": str(100 + i)} for i in range(5)],
            "offers": [{"px": {"value": f"0.{65 + i}00"}, "qty": str(50 + i)} for i in range(5)]}


def _tick(monkeypatch):
    # the real fetch path, with the venue reader faked: no venue call
    import syndicate.features.shared.polymarket_us_orders as pmo

    monkeypatch.setattr(pmo, "_read_book", lambda slug: {"marketData": _raw_book()})
    return ex.run_exit_tick(today=TODAY, orders=[_pm_order(), _order(mode="paper", venue="paper:kalshi")],
                            quotes=_quotes([_market(no_bid_dollars="0.9100")]), now=NOW)


def test_levels_takes_the_best_three_per_side_and_skips_unreadable():
    lv = rec.levels(_raw_book())
    assert lv["bids"] == [[0.64, 100.0], [0.63, 101.0], [0.62, 102.0]]
    assert lv["asks"][0] == [0.65, 50.0] and len(lv["asks"]) == 3
    assert rec.levels({"bids": [{"px": "x"}, {"qty": 1}]}) == {"bids": [], "asks": []}
    assert rec.levels(None) == {"bids": [], "asks": []}


def test_off_is_the_same_tick_and_writes_nothing(monkeypatch, tmp_path):
    summary = _tick(monkeypatch)
    assert summary["polymarket_quoted"] == 1
    assert not (tmp_path / "data").exists()
    pm = ex.fetch_polymarket_quotes([]) 
    assert pm["markets"] == {}


def test_on_writes_one_row_per_book_with_levels_and_the_exit_still_books(monkeypatch, tmp_path):
    monkeypatch.setenv(rec.ENV, "on")
    summary = _tick(monkeypatch)
    assert summary["new_paper_exits"] >= 1   # the exit work is unchanged
    (path,) = (tmp_path / "data" / "research" / "venue_books").glob("*.jsonl")
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    pm = [r for r in rows if r["venue"] == "polymarket"]
    kx = [r for r in rows if r["venue"] == "kalshi"]
    assert len(pm) == 1 and pm[0]["bids"][0] == [0.64, 100.0] and len(pm[0]["asks"]) == 3
    assert pm[0]["bid_size"] == 100.0 and len(kx) == 1 and kx[0]["bid"] is not None


def test_a_failing_recorder_does_not_stop_an_exit(monkeypatch, capsys):
    monkeypatch.setenv(rec.ENV, "on")

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(rec, "_rows", boom)               # inside record_tick: swallowed there
    summary = _tick(monkeypatch)
    assert summary["status"] == "ok" and summary["new_paper_exits"] >= 1
    assert "[venue_book_recorder] ERROR OSError" in capsys.readouterr().out
    monkeypatch.setattr(rec, "record_tick", boom)          # and if it somehow escapes: the tick still catches it
    summary = ex.run_exit_tick(today=TODAY, orders=[_order(mode="paper", venue="paper:kalshi")],
                               quotes=_quotes([_market(no_bid_dollars="0.9100")]), now=NOW)
    assert summary["status"] == "ok"
    assert "BOOK_RECORDER_FAILED" in capsys.readouterr().out


def test_day_cap_stops_writing_and_says_so_once(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv(rec.ENV, "on")
    monkeypatch.setattr(rec, "MAX_BYTES_PER_DAY", 200)
    quotes = {"markets": {f"T{i}": _market() for i in range(10)}}
    first = rec.record_tick("2026-10-19T20:00:00Z", quotes, {}, directory=tmp_path)
    assert first == 10
    assert rec.record_tick("2026-10-19T20:12:00Z", quotes, {}, directory=tmp_path) == 0
    assert rec.record_tick("2026-10-19T20:24:00Z", quotes, {}, directory=tmp_path) == 0
    assert capsys.readouterr().out.count("DAY_CAP") == 1
    assert rec.record_tick("2026-10-20T00:01:00Z", quotes, {}, directory=tmp_path) == 10   # a new day starts again


def test_row_cap_per_tick(monkeypatch, tmp_path):
    monkeypatch.setenv(rec.ENV, "on")
    quotes = {"markets": {f"T{i}": _market() for i in range(rec.MAX_ROWS_PER_TICK + 20)}}
    assert rec.record_tick("2026-10-19T20:00:00Z", quotes, {}, directory=tmp_path) == rec.MAX_ROWS_PER_TICK
