"""College basketball end game: no live price on a stale game state (lane college-basketball-owner, 2026-11-29).

WHY. The user's NCAAB end-game report, 2026-11-29 ("These are risks and need immediate solves vs waiting"). In the last
four minutes of regulation and in overtime the live re-sim's state is routinely minutes old (fleet ledgers 11-28/11-29:
state age at record median 100-160 s), while the book quote it is compared against has seen the newer score, so a
stale state shows a large gap that is mostly the score the model has not seen yet. Graded on ESPN finals 11-21..11-28,
priced full-game rows in the last 10% of regulation (findings in `.syndicate/lanes.md`, block college-basketball-owner,
READING 2026-11-29; scripts `C:/tmp/cbb_owner_endgame_grade3.py`):

    h2h,     state age <= 30 s   Brier model 0.049 vs market 0.060   (83 states / 51 games)
             30-60 s             0.087 vs 0.094                      (189 / 98)
             60-120 s            0.098 vs 0.098                      (181 / 100)  -- no better than the market
             > 120 s             0.129 vs 0.118                      (62 / 52)    -- worse
    spreads  <= 120 s            model ahead in every bin
             > 120 s             0.250 vs 0.257                      (701 / 207)  -- about the market
    OT spreads, every age bin    model WORSE (0.277-0.348 vs 0.249-0.275; 5-10 games per bin)

THE RULE (`verdict`). Full-game h2h and spreads rows of NCAAB / WNCAAB whose state is in the last `ENDGAME_SHARE` of
regulation (NCAAB: the last 4:00 of the second half; WNCAAB: the last 4:00 of the fourth quarter) or in overtime are
not priced when the state was read more than `MAX_STATE_AGE_SECONDS` (60 s) before the build; in overtime a spread is
not priced at all. The live number is still shown (the caller keeps `live_display`); only the edge, and so the green
box and any order, is withheld.

NOT TOTALS, ON PURPOSE. #824's measurement (`live_gameline_join`, the model-behind-score section) found late totals
flags priced on a state behind the board's score hit ABOVE their price (+11.5 +- 1.8 pp, 285 games, 11-08..11-16), and
the NCAAB live-totals outcomes after 11-13 are held out for the pre-registered #780 grade, so they cannot be re-read
here. Totals keep #824's contradiction guard and the 600 s lane ceiling.

SWITCH `SYNDICATE_COLLEGE_ENDGAME_FRESHNESS`: ABSENT = `on` (the user called it a risk reduction to load now, not a
window item; a code default is what a role restart can load, since env is built only at `up`), `shadow` = price as
before and count what it would refuse, `off` / `0` / `false` / `no` = not even judged. Anything unrecognised is `on`.
`SYNDICATE_COLLEGE_ENDGAME_MAX_STATE_AGE_SECONDS` overrides 60 s (a positive finite value; else the default).

Pure: no I/O, no clock read (the caller passes `now`).
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

MODE_ENV = "SYNDICATE_COLLEGE_ENDGAME_FRESHNESS"
MAX_AGE_ENV = "SYNDICATE_COLLEGE_ENDGAME_MAX_STATE_AGE_SECONDS"
MODE_ON, MODE_SHADOW, MODE_OFF = "on", "shadow", "off"

ENDGAME_SHARE = 0.90
MAX_STATE_AGE_SECONDS = 60.0

REASON_STALE = "college_endgame_state_stale"
REASON_TIME_ABSENT = "college_endgame_state_time_absent"
REASON_OT_SPREAD = "college_overtime_spread_not_priced"

# (regulation periods, seconds per period): `engine_experts.SPORT_CLOCK`'s values for the same leagues.
SPORT_CLOCK: dict[str, tuple[int, int]] = {
    "ncaab": (2, 1200),
    "wncaab": (4, 600),
}
GATED_MARKETS = frozenset({"h2h", "spreads"})
FULL_GAME_SEGMENTS = frozenset({"full", "game", "full_game", ""})


def mode(env: Optional[Mapping[str, str]] = None) -> str:
    raw = str((env if env is not None else os.environ).get(MODE_ENV) or "").strip().lower()
    if raw == MODE_SHADOW:
        return MODE_SHADOW
    if raw in (MODE_OFF, "0", "false", "no"):
        return MODE_OFF
    return MODE_ON


def max_state_age_seconds(env: Optional[Mapping[str, str]] = None) -> float:
    raw = str((env if env is not None else os.environ).get(MAX_AGE_ENV) or "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            value = 0.0
        if value > 0.0 and math.isfinite(value):
            return value
    return MAX_STATE_AGE_SECONDS


def _f(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def phase(sport: Any, period: Any, clock_seconds: Any) -> Optional[str]:
    """`overtime`, `endgame` (the last ENDGAME_SHARE of regulation), or None (earlier, unreadable, or not college)."""
    spec = SPORT_CLOCK.get(str(sport or "").strip().lower())
    p, c = _f(period), _f(clock_seconds)
    if spec is None or p is None or c is None or p < 1:
        return None
    periods, length = spec
    if p > periods:
        return "overtime"
    c = min(max(c, 0.0), float(length))
    share = ((p - 1.0) * length + (length - c)) / float(periods * length)
    return "endgame" if share >= ENDGAME_SHARE else None


def _instant(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    else:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def verdict(sport: Any, market: Any, segment: Any, period: Any, clock_seconds: Any, as_of: Any, now: datetime, *,
            env: Optional[Mapping[str, str]] = None) -> Optional[dict[str, Any]]:
    """None = may be priced. Otherwise a refusal shaped like `live_gameline_join`'s verdicts. The MODE is the caller's."""
    if str(market or "").strip().lower() not in GATED_MARKETS:
        return None
    if str(segment or "").strip().lower() not in FULL_GAME_SEGMENTS:
        return None
    where = phase(sport, period, clock_seconds)
    if where is None:
        return None
    base: dict[str, Any] = {"priceable": False, "model_prob": None, "market_prob": None, "edge_pp": None,
                            "college_endgame_phase": where}
    if where == "overtime" and str(market).strip().lower() == "spreads":
        return {**base, "withheld_reason": REASON_OT_SPREAD}
    stamped = _instant(as_of)
    if stamped is None:
        return {**base, "withheld_reason": REASON_TIME_ABSENT}
    current = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    age = max(0.0, (current - stamped).total_seconds())
    limit = max_state_age_seconds(env)
    if age > limit:
        return {**base, "withheld_reason": REASON_STALE, "state_age_s": round(age, 1), "max_state_age_s": limit}
    return None
