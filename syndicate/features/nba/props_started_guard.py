"""Page-only stopgap: hide a prop card's edge and EV once its game has started (area nba-props).

WHY. `props_edges` is computed from quote snapshots that include ones taken AFTER tip-off, priced against a PREGAME
projection, so the stored `props_recommendations_top_by_game_<D>.json` can hold "edges" that are only the live game
moving the line (measured 2026-12-23: 19 of 25 top plays on 12-21 came from in-play quotes; Avdija points OVER 11.5,
"EV 39.8%"). `SYNDICATE_BASKETBALL_PROPS_DROP_STARTED` (PR 375) fixes the source and is a betting change that waits for a
window. This guard changes NOTHING in any file, pick, recommendation or order: it only stops the page from showing the
number. On by default (a web reload carries code but not a new env key); `SYNDICATE_NBA_PROPS_STARTED_GUARD=off` turns it
off.

A team has started when any `props_edges_<date>.csv` row for it carries a `commence_time` at or before now. The top plays
file has no snapshot time (`top_play.snapshot_ts` is null), so "the game has started" is the test.
"""
from __future__ import annotations

import csv
import os
from datetime import datetime, timezone
from typing import Any

GUARD_ENV = "SYNDICATE_NBA_PROPS_STARTED_GUARD"
STARTED_NOTE = "Game started: pregame numbers no longer apply"


def guard_enabled() -> bool:
    return str(os.environ.get(GUARD_ENV) or "").strip().lower() not in {"0", "off", "false", "no"}


def _parse_utc(raw: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(raw or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def started_teams(selected_date: str, *, now: datetime | None = None) -> frozenset[str]:
    """Tricodes whose game tipped at or before `now`, read from the date's `props_edges` file. Empty when off or unreadable."""
    if not guard_enabled():
        return frozenset()
    try:
        from syndicate.features.nba.sources import processed_path

        path = processed_path(f"props_edges_{selected_date}.csv")
        if not path.exists():
            return frozenset()
        current = now or datetime.now(timezone.utc)
        out: set[str] = set()
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                team = str(row.get("team") or "").strip().upper()
                tip = _parse_utc(row.get("commence_time"))
                if team and tip is not None and tip <= current:
                    out.add(team)
        return frozenset(out)
    except Exception:
        return frozenset()
