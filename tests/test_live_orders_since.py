"""scripts/live_orders_since.py: aggregates only, refuses on an absent live document, writes nothing."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "live_orders_since.py"
spec = importlib.util.spec_from_file_location("live_orders_since", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _o(**kw):
    base = {"venue": "kalshi", "status": "filled", "submitted_at": "2026-12-09T10:00:00Z", "sport": "nfl",
            "market": "totals", "fill_stake_dollars": 5.0, "pnl_dollars": -5.0}
    base.update(kw)
    return base


def test_summarise_groups_by_cell_and_style_and_skips_paper_and_old():
    rows = mod.summarise([
        _o(), _o(execution_style="maker_pilot", pnl_dollars=2.0), _o(pnl_dollars=None),
        _o(venue="paper:kalshi"), _o(submitted_at="2026-12-01T00:00:00Z"), _o(status="rejected"),
        _o(player_name="X Y", sport="nba"),
    ], "2026-12-08")
    cells = {(r[0], r[1], r[2]): r for r in rows}
    assert cells[("nfl", "totals", "taker")][3:] == (2, 10.0, 1, 0, -5.0, 1)
    assert cells[("nfl", "totals", "maker_pilot")][5:8] == (1, 1, 2.0)
    assert ("nba", "prop", "taker") in cells and len(cells) == 3


def test_refuses_when_the_live_document_is_absent_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SYNDICATE_REFRESH_STATE_BACKEND", "filesystem")
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    before = sorted(p.name for p in tmp_path.rglob("*"))
    assert mod.main(["--since", "2026-12-08"]) == 2
    assert "REFUSED" in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def test_reads_the_document_and_prints_only_aggregates(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SYNDICATE_REFRESH_STATE_BACKEND", "filesystem")
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    (tmp_path / "intelligence").mkdir()
    secret_like = _o(venue_order_id="ORDER-123", venue_ticker="KXTICKER-1", idempotency_key="abc")
    (tmp_path / "intelligence" / "execution_ledger.json").write_text(json.dumps({"orders": [secret_like]}))
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()}
    assert mod.main(["--since", "2026-12-08"]) == 0
    out = capsys.readouterr().out
    assert "nfl totals taker | 1 5.00 | 1 0 -5.00 | 0" in out
    assert "ORDER-123" not in out and "KXTICKER" not in out and "abc" not in out
    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()} == before
