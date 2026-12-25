"""Re-price a cheat sheet's prop rows from the FRESH book grid, without a rebuild (default-off, additive).

WHY. A sheet's rows are priced only at a full build (8:30 / 12:30 / 4:30 CT); the picks refresh adds picks but does
not re-price rows. Measured 2026-12-24 for Texans @ Eagles (7:15 PM CT kickoff): the last full build was 21:30Z, 3h45m
before kickoff, while the book grid was built at 01:13Z, 2 minutes before it, and 163 of the sheet's 192 rows still had
the same player / line in the grid.

WHAT. For each prop row of a sheet, read the grid cell of every listed book on the row's (event, market, player, line,
side) and write ONE new key, `fresh`, on the row:
    {"at", "grid_generated_at", "book_prices", "price", "book", "ev_market", "seen_age_seconds", "status"}
`status` is "ok" (a fresh cell at a listed book), "no_listed_book" (the grid has the line but no listed book quotes it
fresh), "line_gone" (the grid has no such line: the books moved off it) or "started" (the game has kicked off; never
re-priced). NOTHING ELSE on the row changes: not `book_prices`, not `check`, not the verdict, not a section. The fair
(`check.p_market`) is the build's, so `ev_market` here is the build's fair against the fresh price, labelled as such.

SAFE BY CONSTRUCTION. Every existing key is untouched, so a reader that does not know `fresh` sees the same sheet it saw
before (`decision_record` reads only `check.form5` / `form10`; `bet_slip` reads `check` and `quote`). Nothing here runs
unless `build_cheat_sheets.py --reprice` is launched; no timer or env key is added by this module.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from syndicate.features.shared import cheat_sheets as cs


def grid_path(data_root: Path, sport: str, day: str) -> Path:
    return data_root / f"{sport}_source" / "data" / "book_grid" / f"book_grid_{day}.json"


def _parse(value: Any) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def grid_index(grid: Mapping[str, Any]) -> dict[tuple[Any, ...], Mapping[str, Any]]:
    """Prop rows of a book grid by (event_id, market, player_name, line)."""
    return {(r.get("event_id"), r.get("market"), r.get("player_name"), r.get("line")): r
            for r in grid.get("rows") or [] if r.get("kind") == "prop"}


def fresh_annotation(row: Mapping[str, Any], index: Mapping[tuple[Any, ...], Mapping[str, Any]], books: Iterable[str],
                     *, now: datetime, grid_generated_at: str | None) -> dict[str, Any] | None:
    """The `fresh` block for one sheet row, or None for a row that is not a player prop line."""
    if not row.get("player") or row.get("line") is None or not row.get("side"):
        return None
    base = {"at": now.isoformat(timespec="seconds"), "grid_generated_at": grid_generated_at}
    start = _parse(row.get("commence_time"))
    if start is None or start <= now:
        return {**base, "status": "started"}
    grid_row = index.get((row.get("event_id"), row.get("market"), row.get("player"), row.get("line")))
    if grid_row is None:
        return {**base, "status": "line_gone"}
    side = str(row.get("side")).lower()
    prices: dict[str, int] = {}
    ages: dict[str, float] = {}
    for book in books:
        cell = ((grid_row.get("cells") or {}).get(book) or {}).get(side)
        if not isinstance(cell, Mapping) or cell.get("stale") or cell.get("price") is None:
            continue
        if cs.decimal_odds(cell["price"]) is None:
            continue
        prices[book] = cell["price"]
        age = cell.get("seen_age_seconds")
        if isinstance(age, (int, float)):
            ages[book] = round(float(age), 1)
    if not prices:
        return {**base, "status": "no_listed_book"}
    best = max(prices, key=lambda b: cs.decimal_odds(prices[b]) or 0.0)
    p_market = (row.get("check") or {}).get("p_market")
    p_market = float(p_market) if isinstance(p_market, (int, float)) and not isinstance(p_market, bool) else None
    ev = cs.ev_pct(p_market, prices[best], cs.taker_fee(row, best, prices[best]))
    return {**base, "status": "ok", "book_prices": prices, "price": prices[best], "book": best, "ev_market": ev,
            "seen_age_seconds": ages.get(best)}


def reprice_sheet(sheet: dict[str, Any], grid: Mapping[str, Any], books: Iterable[str], *, now: datetime) -> dict[str, int]:
    """Writes `fresh` on `sheet`'s prop rows in place. Returns a count by status."""
    books = tuple(books) or tuple(sorted({b for r in sheet.get("rows") or [] for b in (r.get("book_prices") or {})}))
    index = grid_index(grid)
    counts: dict[str, int] = {}
    for row in sheet.get("rows") or []:
        block = fresh_annotation(row, index, books, now=now, grid_generated_at=grid.get("generated_at"))
        if block is None:
            continue
        row["fresh"] = block
        counts[block["status"]] = counts.get(block["status"], 0) + 1
    if counts:
        sheet["repriced_at"] = now.isoformat(timespec="seconds")
        sheet["repriced_grid_at"] = grid.get("generated_at")
    return counts


def load_grid(data_root: Path, sport: str, day: str) -> dict[str, Any] | None:
    try:
        doc = json.loads(grid_path(data_root, sport, day).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None
