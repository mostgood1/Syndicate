"""The scorecard's proven prop grades, as one sentence for a sport page's prop card. Display only.

2026-12-08 (surfaces owner; Amyn 12-07 "unify the app, stop siloing"): the board shows PRICE EDGE / PREGAME EDGE on
prop rows whose scorecard group has returned above zero at the shown price (95% CI above 0,
`/api/intelligence/prop-price-edges`). The sport pages where those props are browsed (NHL's prop cards first) showed
nothing. This carries the SAME grade there, read from the same scorecard, nothing recomputed.

DEFAULT OFF: `SYNDICATE_SPORT_PAGE_PRICE_EDGE` (absent = off; "1"/"on"/"true" = on). Never raises; any failure is no
note. The scorecard read is cached for 300 s per process (one ~MB JSON, written once a day).
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any

_CACHE_TTL_S = 300.0
_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "edges": None}


def sport_page_price_edge_enabled() -> bool:
    return str(os.environ.get("SYNDICATE_SPORT_PAGE_PRICE_EDGE") or "").strip().lower() in {"1", "on", "true", "yes"}


def _edges() -> dict[str, Any] | None:
    now = time.time()
    with _lock:
        if _cache["edges"] is not None and now - _cache["at"] < _CACHE_TTL_S:
            return _cache["edges"]
    try:
        from syndicate.blueprints.intelligence import prop_price_edges
        from syndicate.blueprints.model_scorecard import LATEST, _read_json

        payload, status = _read_json(LATEST)
        edges = prop_price_edges(payload) if status == 200 else None
    except Exception:  # noqa: BLE001 -- a grade note must never break a page
        edges = None
    if not (isinstance(edges, dict) and edges.get("ok")):
        edges = None
    with _lock:
        _cache["at"], _cache["edges"] = now, edges
    return edges


def prop_grade_note(sport: str, market: Any, phase: str = "pregame") -> str:
    """'' unless the switch is on and the scorecard grades this sport's market as holding at the shown price."""
    if not sport_page_price_edge_enabled():
        return ""
    edges = _edges()
    if not edges:
        return ""
    cells = edges.get("pregame_cells" if phase == "pregame" else "cells") or {}
    cell = cells.get(f"{str(sport or '').strip().lower()}|{str(market or '').strip().lower()}|full")
    if not isinstance(cell, dict):
        return ""
    try:
        roi = float(cell.get("realised_roi"))
        lo, hi = (float(v) for v in cell.get("roi_ci95"))
        games = int(cell.get("games"))
    except (TypeError, ValueError):
        return ""
    label = "PREGAME EDGE" if phase == "pregame" else "PRICE EDGE"
    pct = lambda v: f"{'+' if v >= 0 else '-'}{abs(v) * 100:.0f}%"  # noqa: E731
    return (f"{label}: {phase} {str(sport).upper()} {str(market).lower()} props have returned {pct(roi)} at the shown "
            f"price over {games} games, last 28 days (95% range {pct(lo)} to {pct(hi)}). The best book's price against "
            "the fair line, not the sim's lean.")
