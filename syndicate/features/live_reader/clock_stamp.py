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
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCOREBOARD = {"nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
              "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
              "ncaaf": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard",
              "nhl": "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
              # `groups=50` = all Division I games; without it ESPN returns only the featured ones.
              "ncaab": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?groups=50&limit=400",
              "wncaab": "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard?groups=50&limit=400"}
# Soccer is one tree (`soccer_source`) over many leagues: one scoreboard per ESPN league slug, stamped with `league`.
SOCCER_LEAGUES = ("eng.1", "eng.2", "esp.1", "ita.1", "ger.1", "fra.1", "ned.1", "por.1", "usa.1", "mex.1")


def scoreboard_url(sport: str, league: str | None = None) -> str | None:
    """The free ESPN scoreboard for `sport` (`soccer` needs a league slug); None when the sport is not covered."""
    if sport == "soccer":
        return f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard" if league else None
    return SCOREBOARD.get(sport)


def soccer_minute(display_clock: str | None) -> int | None:
    """Match minute from ESPN's displayClock ("67'" -> 67, "45'+3'" -> 48, "90'+6'" -> 96); None when unreadable."""
    if not display_clock:
        return None
    parts = [int(x) for x in re.findall(r"\d+", str(display_clock))]
    if not parts:
        return None
    return sum(parts[:2]) if len(parts) > 1 else parts[0]


def enabled() -> bool:
    return os.environ.get("SYNDICATE_QUOTE_CLOCK_STAMP", "").strip().lower() in ("1", "true", "on", "yes")


def rows_from_scoreboard(sport: str, board: dict[str, Any], polled_at: str, league: str | None = None) -> list[dict]:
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
        if sport == "soccer":
            out[-1]["league"] = league
            out[-1]["minute"] = soccer_minute(st.get("displayClock"))
    return out


def stamp(sport: str, board: dict[str, Any], root: Path, now: datetime | None = None, league: str | None = None) -> int:
    """Append the live games in `board` (an ESPN scoreboard payload) to <root>/<sport>_source/tracking/book_quotes_clock/<date>.jsonl. Returns rows written."""
    if not enabled():
        return 0
    now = now or datetime.now(timezone.utc)
    rows = rows_from_scoreboard(sport, board, now.isoformat(), league)
    if not rows:
        return 0
    path = Path(root) / f"{sport}_source" / "tracking" / "book_quotes_clock" / f"{now.date().isoformat()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    return len(rows)
