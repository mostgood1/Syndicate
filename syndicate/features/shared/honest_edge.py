"""A more honest pregame edge for the board (default off, lane decision-engine, 2026-12-24).

`.syndicate/findings_2026-12-24_suggested_claimed_vs_realized.md`: over 24,492 graded pregame Suggested picks (10-14..12-23)
the claimed EV averaged +3.2%, the same price against the CLOSING consensus +2.2%, and the picks won 1.2 points less often than
their fair said (cluster CI -2.0..-0.5), more at long odds. Fitting `win - fair` on the fair at sighting (train 10-14..11-30)
and applying it to 12-01..12-23 turned a claimed +3.2% into +0.3% (bucketed fit +0.9%); realized was -2.0% [+-2.8].

    shift(p) = SHIFT_A + SHIFT_B * p        (probability units, p = the fair at sighting; full-sample fit)

`SYNDICATE_BOARD_HONEST_EDGE=on` stamps `ev_pct_honest` on a PREGAME row. `SYNDICATE_SUGGESTED_HONEST_MIN_EV_PCT=<x>` (needs the
first key) also makes a pregame row not Suggested when its honest EV is below x (a BETTING change: it changes which rows are
Suggested). Both ABSENT = OFF = byte-identical.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

SHIFT_A = -0.0319
SHIFT_B = 0.0418
STAMP_ENV = "SYNDICATE_BOARD_HONEST_EDGE"
MIN_ENV = "SYNDICATE_SUGGESTED_HONEST_MIN_EV_PCT"


def _on(name: str) -> bool:
    return str(os.environ.get(name) or "").strip().lower() in {"1", "true", "on", "yes"}


def stamp_enabled() -> bool:
    return _on(STAMP_ENV)


def min_honest_ev_pct() -> float | None:
    if not stamp_enabled():
        return None
    raw = str(os.environ.get(MIN_ENV) or "").strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def _decimal(american: float) -> float | None:
    if american == 0:
        return None
    return 1.0 + american / 100.0 if american > 0 else 1.0 + 100.0 / abs(american)


def honest_ev_pct(price: Any, fair: Any) -> float | None:
    """EV percent at `price` with the fair shifted by the fitted overstatement; None when an input is missing."""
    try:
        p = float(fair)
        dec = _decimal(float(price))
    except (TypeError, ValueError):
        return None
    if dec is None or not (0.0 < p < 1.0):
        return None
    adj = min(0.995, max(0.005, p + SHIFT_A + SHIFT_B * p))
    return round(100.0 * (adj * dec - 1.0), 4)


def honest_ev_for_row(row: Mapping[str, Any], pregame: bool) -> float | None:
    if not pregame:
        return None
    quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
    value = honest_ev_pct(quote.get("price"), quote.get("fair_probability"))
    if value is None:
        return None
    # An exchange row pays its fee on top: subtract the gap between gross and net EV the board carries.
    v2 = row.get("score_v2") if isinstance(row.get("score_v2"), Mapping) else {}
    try:
        if str(v2.get("fee_basis") or "none") != "none" and v2.get("ev_net_pct") is not None:
            gross = quote.get("ev_pct")
            if gross is None:
                gross = row.get("ev_vs_fair_pct")
            if gross is not None:
                value -= max(0.0, float(gross) - float(v2["ev_net_pct"]))
    except (TypeError, ValueError):
        pass
    return value
