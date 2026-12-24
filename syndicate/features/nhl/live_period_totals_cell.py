"""NHL live period-totals remainder price, the cell the 12-24 strict read passed (default OFF, display only).

Cell (pre-registered 12-11, `.syndicate/findings_2026-12-04_nhl_period_lines.md`): P1-P3 totals, the CURRENT period, at most
half the period left, and NO goal in the 180 s before the quote (a quote just after a goal is a stale book, not an edge).
Price: P(over L) = P(goals so far in the period + Poisson(lam_rem) > L) with lam_rem = the FROZEN pregame period lambda
(both clubs, `predictions_<date>.period_freeze.csv`, first write, never the rewritten file) x seconds_left / 1200.
Pure functions, no I/O: the rail owner wires state and lambdas in. Absent env = off; nothing here changes a number that is
served today. Betting change: no (nothing reads it by default); wiring it into a priced row would be one.
"""
from __future__ import annotations

import math
import os
from typing import Any, Mapping, Optional

ENV = "SYNDICATE_NHL_LIVE_PERIOD_REMAINDER"
PERIOD_SECONDS = 1200
MAX_FRACTION_LEFT = 0.5
QUIET_SECONDS = 180
STATE_MAX_AGE_SECONDS = 90


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((os.environ if env is None else env).get(ENV, "")).strip().lower()
    return raw in {"1", "on", "true", "yes"}


def p_over(line: float, goals_so_far: int, lam_period: float, seconds_left: float, *, whole_period: bool = False) -> float:
    """P(period goals > line). `whole_period` prices a later period from its full lambda."""
    frac = 1.0 if whole_period else max(0.0, min(1.0, float(seconds_left) / PERIOD_SECONDS))
    lam = max(0.0, float(lam_period)) * frac
    need = math.floor(float(line)) - int(goals_so_far)
    if need < 0:
        return 1.0
    return 1.0 - sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(need + 1))


def in_cell(*, state_period: int, quote_period: int, seconds_left: float, seconds_since_last_goal: Optional[float],
            state_age_seconds: float) -> bool:
    """True only for the registered cell; anything unknown is out."""
    if state_period != quote_period or state_period not in (1, 2, 3):
        return False
    if state_age_seconds is None or state_age_seconds > STATE_MAX_AGE_SECONDS:
        return False
    if seconds_left is None or seconds_left > PERIOD_SECONDS * MAX_FRACTION_LEFT or seconds_left < 0:
        return False
    return seconds_since_last_goal is not None and seconds_since_last_goal >= QUIET_SECONDS


def row_note(row: Mapping[str, Any]) -> Optional[dict]:
    """Display payload for a rail row (fields the rail owner supplies), or None when off / out of cell. Never a pick."""
    if not enabled():
        return None
    if not in_cell(state_period=int(row["state_period"]), quote_period=int(row["quote_period"]),
                   seconds_left=float(row["seconds_left"]),
                   seconds_since_last_goal=row.get("seconds_since_last_goal"),
                   state_age_seconds=float(row.get("state_age_seconds", 1e9))):
        return None
    p = p_over(float(row["line"]), int(row["goals_so_far"]), float(row["lam_period"]), float(row["seconds_left"]))
    return {"p_over": round(p, 4), "basis": "nhl_live_period_remainder", "display_only": True,
            "label": "Exploratory: passed one read, not yet proven forward."}
