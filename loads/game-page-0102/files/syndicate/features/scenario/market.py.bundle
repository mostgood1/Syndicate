"""Reads the in-play price grid the live-odds worker already writes. Never calls a book or an odds API.

The web page must not parse big files per request, so the parsed grid is cached on (path, mtime), and a
file above MAX_BYTES is refused with a named reason rather than parsed.
"""
from __future__ import annotations

import glob
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

MAX_BYTES = 12_000_000
_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}


def _data_root() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root
    return Path(data_root())


def latest_inplay_grid(sport: str) -> tuple[dict | None, dict]:
    """-> (grid or None, meta {path, age_seconds, reason})."""
    meta: dict[str, Any] = {"path": None, "age_seconds": None, "reason": None}
    base = _data_root() / f"{sport}_source" / "data" / "book_grid"
    files = glob.glob(str(base / "book_grid_inplay_*.json"))
    if not files:
        meta["reason"] = "no_inplay_grid"
        return None, meta
    path = max(files, key=os.path.getmtime)
    st = os.stat(path)
    meta.update(path=os.path.basename(path), age_seconds=round(time.time() - st.st_mtime, 1))
    if st.st_size > MAX_BYTES:
        meta["reason"] = "grid_too_large"
        return None, meta
    with _LOCK:
        hit = _CACHE.get(path)
        if hit and hit[0] == st.st_mtime:
            return hit[1], meta
    try:
        grid = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        meta["reason"] = f"grid_unreadable:{type(exc).__name__}"
        return None, meta
    with _LOCK:
        _CACHE.clear()
        _CACHE[path] = (st.st_mtime, grid)
    return grid, meta


def events(grid: dict | None) -> list[dict]:
    seen: dict[str, dict] = {}
    for c in (grid or {}).get("cards") or []:
        eid = c.get("event_id")
        if eid and eid not in seen:
            seen[eid] = {"event_id": eid, "home": c.get("home_team"), "away": c.get("away_team"),
                         "commence": c.get("commence_time")}
    return list(seen.values())


def ladder(grid: dict | None, event_id: str, market: str, segment: str) -> list[dict]:
    """Every priced line for one (event, market, segment), best price per side, with its age."""
    rows: dict[tuple, dict] = {}
    for c in (grid or {}).get("cards") or []:
        if c.get("event_id") != event_id or c.get("kind") != "game":
            continue
        if c.get("market") != market or c.get("segment") != segment:
            continue
        q = c.get("quote") or {}
        side = c.get("side")
        line = c.get("line")
        key = (line if market != "h2h" else None,)
        row = rows.setdefault(key, {"line": line if market != "h2h" else None, "sides": {}})
        row["sides"][side] = {
            "price": c.get("odds"), "book": q.get("bookmaker"), "age_seconds": q.get("book_age_seconds"),
            "fair_probability": q.get("fair_probability"), "books_quoting": q.get("books_quoting"),
            "book_prices": q.get("book_prices"), "selection": c.get("selection"),
        }
    out = sorted(rows.values(), key=lambda r: (r["line"] is None, r["line"] or 0))
    return out


def segments_with_line(grid: dict | None, event_id: str, market: str, line: float) -> list[str]:
    segs = set()
    for c in (grid or {}).get("cards") or []:
        if c.get("event_id") == event_id and c.get("kind") == "game" and c.get("market") == market:
            if c.get("line") is not None and abs(float(c["line"]) - float(line)) < 1e-9:
                segs.add(c.get("segment"))
    return sorted(s for s in segs if s)
