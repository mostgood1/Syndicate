"""`sheet_reprice` adds a `fresh` block to prop rows and changes nothing else (default-off, additive)."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone

from syndicate.features.shared import sheet_reprice as sr

NOW = datetime(2026, 12, 25, 0, 30, tzinfo=timezone.utc)


def _row(**kw):
    base = {"event_id": "e1", "player": "A B", "market": "Receiving Yards", "line": 50.5, "side": "over",
            "commence_time": "2026-12-25T01:15:00Z", "book_prices": {"draftkings": -110},
            "check": {"p_market": 0.55, "price": -110, "book": "draftkings", "ev_market": 3.0, "verdict": "value"}}
    base.update(kw)
    return base


def _grid(cells):
    return {"generated_at": "2026-12-25T00:29:00Z",
            "rows": [{"kind": "prop", "event_id": "e1", "market": "Receiving Yards", "player_name": "A B", "line": 50.5,
                      "cells": cells}]}


def _cell(price, stale=False):
    return {"price": price, "stale": stale, "seen_age_seconds": 12.0}


def test_fresh_price_at_the_best_listed_book():
    sheet = {"rows": [_row()]}
    grid = _grid({"draftkings": {"over": _cell(-105)}, "fanatics": {"over": _cell(-102)}, "pinnacle": {"over": _cell(100)}})
    assert sr.reprice_sheet(sheet, grid, ["draftkings", "fanatics"], now=NOW) == {"ok": 1}
    fresh = sheet["rows"][0]["fresh"]
    assert fresh["book"] == "fanatics" and fresh["price"] == -102, "an unlisted book (pinnacle) never wins"
    assert fresh["ev_market"] == round(100 * (0.55 * (1 + 100 / 102) - 1), 2)
    assert fresh["seen_age_seconds"] == 12.0


def test_nothing_else_on_the_sheet_changes():
    sheet = {"rows": [_row()], "picks": [1]}
    before = copy.deepcopy(sheet)
    sr.reprice_sheet(sheet, _grid({"draftkings": {"over": _cell(-105)}}), ["draftkings"], now=NOW)
    sheet["rows"][0].pop("fresh")
    sheet.pop("repriced_at"), sheet.pop("repriced_grid_at")
    assert sheet == before


def test_statuses():
    sheet = {"rows": [_row(), _row(line=99.5), _row(event_id="e2", commence_time="2026-12-25T00:00:00Z")]}
    grid = _grid({"draftkings": {"over": _cell(-105, stale=True)}})
    counts = sr.reprice_sheet(sheet, grid, ["draftkings"], now=NOW)
    assert counts == {"no_listed_book": 1, "line_gone": 1, "started": 1}


def test_game_lines_are_skipped():
    sheet = {"rows": [_row(player=None)]}
    assert sr.reprice_sheet(sheet, _grid({}), ["draftkings"], now=NOW) == {}
    assert "fresh" not in sheet["rows"][0]


def test_script_writes_only_when_not_dry_run(tmp_path, monkeypatch):
    import sys

    sys.path.insert(0, "scripts")
    import reprice_cheat_sheets as rcs

    (tmp_path / "cheatsheets" / "nfl").mkdir(parents=True)
    (tmp_path / "nfl_source" / "data" / "book_grid").mkdir(parents=True)
    sheet_path = tmp_path / "cheatsheets" / "nfl" / "2026-12-24.json"
    sheet_path.write_text(json.dumps({"rows": [_row()]}))
    (tmp_path / "nfl_source" / "data" / "book_grid" / "book_grid_2026-12-24.json").write_text(
        json.dumps(_grid({"draftkings": {"over": _cell(-105)}})))
    monkeypatch.setenv("SYNDICATE_SHEETS_PRICE_BOOKS", "draftkings")
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    argv = ["--data-root", str(tmp_path), "--sports", "nfl", "--date", "2026-12-24", "--now", "2026-12-25T00:30:00Z"]
    assert rcs.main(argv + ["--dry-run"]) == 0
    assert "fresh" not in json.loads(sheet_path.read_text())["rows"][0]
    assert rcs.main(argv) == 0
    assert json.loads(sheet_path.read_text())["rows"][0]["fresh"]["price"] == -105
