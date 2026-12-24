"""How old the score data behind a live row is, shown in plain words and optionally holding a green back
(lane live-rail-state-age, live-rail owner, 2026-12-24). DISPLAY ONLY: the rail places nothing, so this is not a betting change.

WHY. The sim prices from a game state fetched some seconds earlier. On college basketball the median is ~115 s old and
the post-hoc split on 12-08..12-21 (an exploratory lead, NOT a result) read +21.9 pp over fair with state under 120 s old
against +7.6 when older (S2 spreads). Whether old state really costs edge is read forward on or after 01-05
(`scripts/live_edge_prereg_1224_spread_stateage.py`). This module only makes the age visible and gives a switch.

`state_age_s = build time - live_state_as_of`, stamped on every resolved full-game row by the join (`STAMP_KEY`).

SWITCH `SYNDICATE_LIVE_GREEN_STATE_AGE`: ABSENT / `off` = nothing stamped, nothing changes (today exactly);
`shadow` = stamp, the rail SHOWS the age on a green and the build counts what a ceiling would hold back, nothing removed;
`on` = also a green on state older than the ceiling drops to yellow and says why. Unrecognised reads as `shadow`.
CEILING `SYNDICATE_LIVE_GREEN_STATE_AGE_MAX_S` (default 120). Unknown age is NOT permissive: with `on`, no age = no green.

Pure: no I/O, no clock read (the caller passes `now`).
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Any, Mapping

FLAG = "SYNDICATE_LIVE_GREEN_STATE_AGE"
MAX_FLAG = "SYNDICATE_LIVE_GREEN_STATE_AGE_MAX_S"
MODE_OFF, MODE_SHADOW, MODE_ON = "off", "shadow", "on"
STAMP_KEY = "state_age_s"
DEFAULT_MAX_S = 120.0


def mode(env: Mapping[str, str] | None = None) -> str:
    raw = str((os.environ if env is None else env).get(FLAG) or "").strip().lower()
    if raw in ("", "off", "0", "false", "no"):
        return MODE_OFF
    if raw in ("on", "1", "true", "yes"):
        return MODE_ON
    return MODE_SHADOW


def max_age_s(env: Mapping[str, str] | None = None) -> float:
    raw = str((os.environ if env is None else env).get(MAX_FLAG) or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_MAX_S
    return value if math.isfinite(value) and value > 0 else DEFAULT_MAX_S


def _utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def age_seconds(state_as_of: Any, now: Any) -> float | None:
    """Seconds the game state is old at `now`; None if either time is unknown. Never negative (clock skew reads 0)."""
    state, at = _utc(state_as_of), _utc(now)
    if state is None or at is None:
        return None
    return round(max(0.0, (at - state).total_seconds()), 1)


def green_ok(age: Any, ceiling: float = DEFAULT_MAX_S) -> bool:
    """True only for a known age <= ceiling. None, NaN or anything unreadable is not green."""
    try:
        value = float(age)
    except (TypeError, ValueError):
        return False
    return value == value and value <= ceiling


def plain(age: Any) -> str:
    """The age in plain words for the rail."""
    try:
        value = float(age)
    except (TypeError, ValueError):
        return "The age of the score data is unknown"
    if value != value:
        return "The age of the score data is unknown"
    secs = int(round(value))
    if secs < 60:
        return f"The score data is {secs} seconds old"
    mins, rest = divmod(secs, 60)
    return f"The score data is {mins} min {rest} s old" if rest else f"The score data is {mins} min old"


def tally(coverage: dict[str, Any], sport: Any, age: float | None, ceiling: float) -> None:
    key = str(sport or "").strip().lower() or "-"
    counts = coverage.setdefault("state_age", {}).setdefault(key, {"judged": 0, "over_ceiling": 0, "unknown": 0})
    counts["judged"] += 1
    if age is None:
        counts["unknown"] += 1
    elif age > ceiling:
        counts["over_ceiling"] += 1
