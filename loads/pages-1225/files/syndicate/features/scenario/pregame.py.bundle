"""Pregame spread and total from the nflverse schedule file the fleet already holds."""
from __future__ import annotations

import csv
import threading
from pathlib import Path

from syndicate.features.scenario.teams import nfl_abbr_for

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, list[dict]]] = {}
_TO_NFLVERSE = {"LAR": "LA", "WSH": "WAS"}
MAX_BYTES = 8_000_000


def _path() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root
    return Path(data_root()) / "nfl_source" / "tracking" / "nflverse" / "schedules_games.csv"


def _rows() -> list[dict]:
    p = _path()
    try:
        st = p.stat()
    except OSError:
        return []
    if st.st_size > MAX_BYTES:
        return []
    with _LOCK:
        hit = _CACHE.get(str(p))
        if hit and hit[0] == st.st_mtime:
            return hit[1]
    with open(p, newline="", encoding="utf-8") as fh:
        rows = [{k: r.get(k) for k in ("season", "week", "gameday", "away_team", "home_team", "spread_line", "total_line")}
                for r in csv.DictReader(fh)]
    with _LOCK:
        _CACHE.clear()
        _CACHE[str(p)] = (st.st_mtime, rows)
    return rows


def lookup(home_full: str, away_full: str, commence_iso: str | None) -> dict | None:
    """-> {total, spread (home-favoured positive, nflverse sign), gameday} or None. Matches teams, nearest gameday to kickoff."""
    h, a = nfl_abbr_for(home_full), nfl_abbr_for(away_full)
    if not h or not a:
        return None
    h, a = _TO_NFLVERSE.get(h, h), _TO_NFLVERSE.get(a, a)
    day = (commence_iso or "")[:10]
    best = None
    for r in _rows():
        if r["home_team"] != h or r["away_team"] != a:
            continue
        try:
            tot, sp = float(r["total_line"]), float(r["spread_line"])
        except (TypeError, ValueError):
            continue
        gd = r["gameday"] or ""
        gap = abs((_ord(gd) - _ord(day))) if day and gd else 0
        if best is None or gap < best[0]:
            best = (gap, {"total": tot, "spread": sp, "gameday": gd})
    return best[1] if best and best[0] <= 3 else None


def _ord(s: str) -> int:
    from datetime import date
    try:
        y, m, d = (int(x) for x in s[:10].split("-"))
        return date(y, m, d).toordinal()
    except Exception:  # noqa: BLE001
        return 0
