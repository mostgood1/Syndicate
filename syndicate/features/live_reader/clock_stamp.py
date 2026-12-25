"""Zero-credit clock stamps for the live quote log (default OFF).

The per-book quote log (`<sport>_source/tracking/book_quotes/<date>.jsonl.gz`) carries no game clock, so every timing study has to join it to play-by-play
afterwards (nflverse `time_of_day`, ESPN play wallclocks) and cannot see suspended markets. This writes, beside each odds poll, one line per live game from the
free ESPN scoreboard: poll time, period, clock, scores. No sportsbook is touched and no odds credit is spent. Wiring it into the poll that writes book_quotes
is a worker change and needs Amyn's yes; nothing here is called by the app.

  SYNDICATE_QUOTE_CLOCK_STAMP=1   turn on (anything else: `stamp()` returns 0 and writes nothing)
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCOREBOARD = {"nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
              "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
              "ncaaf": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"}


def enabled() -> bool:
    return os.environ.get("SYNDICATE_QUOTE_CLOCK_STAMP", "").strip().lower() in ("1", "true", "on", "yes")


def rows_from_scoreboard(sport: str, board: dict[str, Any], polled_at: str) -> list[dict]:
    out = []
    for ev in board.get("events") or []:
        st = (ev.get("status") or {})
        typ = st.get("type") or {}
        if typ.get("state") != "in":
            continue
        comp = ((ev.get("competitions") or [{}])[0])
        teams = {c.get("homeAway"): c for c in comp.get("competitors") or []}
        out.append({"polled_at": polled_at, "sport": sport, "espn_id": ev.get("id"), "home": ((teams.get("home") or {}).get("team") or {}).get("displayName"),
                    "away": ((teams.get("away") or {}).get("team") or {}).get("displayName"), "period": st.get("period"), "clock_seconds": st.get("clock"),
                    "display_clock": st.get("displayClock"), "home_score": (teams.get("home") or {}).get("score"), "away_score": (teams.get("away") or {}).get("score")})
    return out


def stamp(sport: str, board: dict[str, Any], root: Path, now: datetime | None = None) -> int:
    """Append the live games in `board` (an ESPN scoreboard payload) to <root>/<sport>_source/tracking/book_quotes_clock/<date>.jsonl. Returns rows written."""
    if not enabled():
        return 0
    now = now or datetime.now(timezone.utc)
    rows = rows_from_scoreboard(sport, board, now.isoformat())
    if not rows:
        return 0
    path = Path(root) / f"{sport}_source" / "tracking" / "book_quotes_clock" / f"{now.date().isoformat()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    return len(rows)
