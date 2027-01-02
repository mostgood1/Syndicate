"""One clock and one game-status vocabulary for DISPLAY (the "one brain" audit, step 2; nothing here places, sizes, gates or grades a bet).

WHY (audit `onebrain/01_time_and_status.md`, 2026-12-31): the app has ~36 helpers that decide what "today" is, ~32 that decide whether a game is live, and
the same game read "7:30 PM", "7:30 PM CT" or "7:30 PM CDT" depending on the page. This module is the ONE place a page should ask. It is pure (no I/O) and
adopted page by page; until a page is moved it keeps its own version, and a ratchet test (tests/test_game_time.py) stops new copies from growing.

RULES (coordinator proposal, Amyn thumbs-up 2026-12-31):
  * A game belongs to the CENTRAL calendar date of its own start. A late West Coast game stays on its own day.
  * The only rollback hour is a DISPLAY one (`slate_today(rollback_hour=...)`, default none) and the server hands it to the client.
  * A start time reads "7:30 PM CT": never the server zone, never CDT/CST.
  * Status words map to ONE of: pregame, starting, live, final, not_played. The feed decides; the clock never does unless a caller asks for
    `use_clock=True`, and then the answer says `started_by: "clock"`.

NOT HERE ON PURPOSE: whether a game has started for the opportunity gate or for execution. Those rules (`opportunity_gate.game_state_of`, the
`SYNDICATE_GATE_STARTED_GAME_CLOCK` switch, `portfolio_commit`) are betting rules and stay where they are; wiring them to this module is a betting
change that needs Amyn's own yes. Venue dates (Kalshi, Polymarket) stay Eastern: use `venue_date_of`.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from syndicate.features.shared.timezone import CENTRAL_TIMEZONE, central_date_from_iso

EASTERN_TIMEZONE = ZoneInfo("America/New_York")

PREGAME, STARTING, LIVE, FINAL, NOT_PLAYED = "pregame", "starting", "live", "final", "not_played"
STATES = (PREGAME, STARTING, LIVE, FINAL, NOT_PLAYED)

_NOT_PLAYED = frozenset({"postponed", "cancelled", "canceled", "suspended", "ppd", "abandoned", "forfeit", "no contest"})
_FINAL = frozenset({"final", "post", "off", "completed", "complete", "game over", "finished", "ended", "full time", "ft", "closed", "f"})
_STARTING = frozenset({"warmup", "warm-up", "warm up", "pre-game warmup", "delayed start", "starting", "starting soon"})
_LIVE = frozenset({"live", "in_progress", "inprogress", "in progress", "in play", "inplay", "in_play", "in", "crit", "halftime", "half time", "half",
                   "intermission", "end of period", "end of quarter", "between periods", "overtime", "shootout", "extra time"})
_PREGAME = frozenset({"", "pre", "pregame", "pre-game", "scheduled", "upcoming", "not started", "fut", "ns", "tbd", "tba", "status_scheduled"})
# "Q1 10:06", "P2 3:15", "OT", "2nd 5:00", "Top 3rd", "Bot 9th", "H2 12'", "45'+2'"
_PERIOD_TEXT = re.compile(r"^(q[1-4]|p[1-3]|ot\d?|so|h[12]|[1-9](st|nd|rd|th)|top\b|bot\b|bottom\b|mid\b|end\b|\d{1,3}'|\d{1,3}\s*\+\s*\d)", re.I)
_CLOCK_TEXT = re.compile(r"^\d{1,2}:\d{2}\s*(am|pm|a|p)?\b", re.I)


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower().replace("status_", ""))


def _parse(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=CENTRAL_TIMEZONE)


def slate_date_of(commence_time: Any) -> date | None:
    """The slate day a game belongs to: the Central date of its own start."""
    return central_date_from_iso(commence_time)


def venue_date_of(commence_time: Any) -> date | None:
    """The Eastern date of a start. Only for venue contracts (Kalshi, Polymarket tickers) and the history lookups that key on it."""
    stamp = _parse(commence_time)
    return stamp.astimezone(EASTERN_TIMEZONE).date() if stamp else None


def slate_today(now: datetime | None = None, *, rollback_hour: int = 0) -> date:
    """Today's slate date in Central. `rollback_hour` (display only, e.g. 6) keeps last night's slate up until that hour; 0 means plain Central today."""
    stamp = (now or datetime.now(CENTRAL_TIMEZONE)).astimezone(CENTRAL_TIMEZONE)
    if rollback_hour:
        stamp = stamp - timedelta(hours=int(rollback_hour))
    return stamp.date()


def format_start(commence_time: Any, style: str = "short") -> str:
    """"7:30 PM CT" (short) or "Sat Jul 25 · 7:30 PM CT" (long). Always Central, always the literal "CT". Empty text when the time cannot be read."""
    stamp = _parse(commence_time)
    if stamp is None:
        return ""
    local = stamp.astimezone(CENTRAL_TIMEZONE)
    hour = local.strftime("%I").lstrip("0") or "12"
    clock = f"{hour}:{local:%M} {local:%p} CT"
    if style == "long":
        return f"{local:%a} {local:%b} {local.day} · {clock}"
    return clock


def classify_status(status: Any, *, has_score: bool = False) -> tuple[str, str]:
    """(state, reason) from the FEED's status words alone. Not-played beats final beats starting beats live beats pregame.

    "Delayed" on its own is a game already under way when it has a score (a rain delay) and a late start when it has none.
    """
    text = _norm(status)
    if not text:
        return PREGAME, "no status"
    head = text.split("/")[0].strip()
    if text in _NOT_PLAYED or head in _NOT_PLAYED or text.startswith(("postponed", "cancel", "suspended")):
        return NOT_PLAYED, text
    if text in _FINAL or head in _FINAL or text.startswith(("final", "full time", "game over")):
        return FINAL, text
    if text in _STARTING or text.startswith(("warmup", "warm-up", "warm up", "delayed start")):
        return STARTING, text
    if text.startswith(("delay", "rain delay")) or "delay" in text:
        return (LIVE, text) if has_score else (STARTING, text)
    if text in _LIVE or _PERIOD_TEXT.match(text):
        return LIVE, text
    if text in _PREGAME or _CLOCK_TEXT.match(text):
        return PREGAME, text
    return PREGAME, f"unknown status {text!r}"


def classify_game(row: Mapping[str, Any] | str | None, *, now: datetime | None = None, use_clock: bool = False) -> dict[str, Any]:
    """One answer for "what state is this game in" for DISPLAY.

    Returns {"state", "reason", "started_by", "past_start"}. `started_by` is "feed" when the status words say so, "clock" only when the caller passed
    `use_clock=True` and the feed still says pregame after the scheduled start, else "none". `past_start` is always reported so a page can say
    "start time passed, waiting on the feed" without that being a betting rule.
    """
    if isinstance(row, str) or row is None:
        row = {"status": row}
    status = row.get("status") or row.get("game_state") or row.get("state") or row.get("status_token") or row.get("market_state")
    has_score = row.get("away_score") not in (None, "") or row.get("home_score") not in (None, "")
    state, reason = classify_status(status, has_score=bool(has_score))
    start = _parse(row.get("commence_time") or row.get("start_utc") or row.get("scheduled_start_utc") or row.get("start_time_utc"))
    clock_now = (now or datetime.now(CENTRAL_TIMEZONE))
    past_start = bool(start and clock_now >= start)
    started_by = "feed" if state in (LIVE, FINAL, NOT_PLAYED) else "none"
    if use_clock and state in (PREGAME, STARTING) and past_start and not reason.startswith("unknown"):
        state, started_by, reason = LIVE, "clock", "start time passed, feed has not caught up"
    return {"state": state, "reason": reason, "started_by": started_by, "past_start": past_start}


def slate_counts(rows: Any, *, slate_date: date | None = None) -> dict[str, int]:
    """One games count for every page: {games, live, pregame, starting, final, not_played}. Rows are games (one per game id), never bet rows.

    With `slate_date`, only games whose own start falls on that Central date count; a row with no readable start counts when no date is asked for.
    """
    out = {"games": 0, "live": 0, "pregame": 0, "starting": 0, "final": 0, "not_played": 0}
    seen: set[str] = set()
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        key = str(row.get("game_id") or row.get("id") or row.get("event_id") or "").strip()
        if key and key in seen:
            continue
        if slate_date is not None:
            day = slate_date_of(row.get("commence_time") or row.get("start_utc") or row.get("scheduled_start_utc"))
            if day != slate_date:
                continue
        if key:
            seen.add(key)
        out["games"] += 1
        out[classify_game(row)["state"]] += 1
    return out
