"""A live line may be GREEN only on a price that saw the game state the sim used (lane `product-optimization-program`,
evaluation owner; Amyn 2026-12-08 1:38 PM CST "yes to both" to `docs/ai_context/unify_greens_design.md` Part 1).

WHY. A live green compares the sim's number with a book's quote. When the sim's game state is NEWER than the quote,
the sim knows a score the quote had not seen, and the "edge" is against a price that was already gone. Measured on
the fleet's live game-line ledgers 11-19..12-07, full-game rows with a quote <= 120 s: the state led the quote on 25%
of NBA rows, 19% NCAAB, 19% WNCAAB, 24% NCAAF, 14% NFL, 28% NHL (median lead 13-31 s). On those rows the sim
"beats" the stale fair by more than it beats a fresh one (NCAAB totals at 10+ pp: Brier -0.039 vs -0.022), which is
the artifact. The shared grade already counts only the other rows (the STRICT read, `cell_grades.apply_strict`); this
makes the display count the same ones. Findings: `.syndicate/findings_2026-11-18_product_optimization_program.md`
§22b.

THE RULE. `lead_seconds = live_state_as_of - quote_updated_at`. Green needs `lead_seconds <= 0`: no grace, as the
grade has none. Absent or unparseable times give None, and None is NOT green (`unknown must not default permissive`).

ONE DEFINITION, THREE READERS. The game-line join stamps `quote_state_lead_s` on every full-game live row it resolves
(`STAMP_KEY`); the rail (`intelligence.html` `liveRailFreshQuoteOk`) and the Bet slip's live rules
(`bet_slip._live_rule_passes`) test it with `green_ok`.

SWITCH `SYNDICATE_LIVE_GREEN_FRESH_QUOTE`: ABSENT / `off` = nothing stamped, nothing changes (today exactly);
`shadow` = stamp and count (the join's `LIVE_GREEN_FRESH_QUOTE` log line; the Bet slip's `fresh_quote_would_drop`
count), nothing removed; `on` = a stale-price line is not green on the rail and not a Bet slip live pick. Anything
unrecognised reads as `shadow`: a typo must not remove greens nor silently skip the count. DISPLAY ONLY: the rail and
the Bet slip place nothing, so this is not a betting change.

Pure: no I/O, no clock read.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Mapping

FLAG = "SYNDICATE_LIVE_GREEN_FRESH_QUOTE"
MODE_OFF, MODE_SHADOW, MODE_ON = "off", "shadow", "on"
STAMP_KEY = "quote_state_lead_s"
REASON = "price_older_than_game_state"


def mode(env: Mapping[str, str] | None = None) -> str:
    raw = str((os.environ if env is None else env).get(FLAG) or "").strip().lower()
    if raw in ("", "off", "0", "false", "no"):
        return MODE_OFF
    if raw in ("on", "1", "true", "yes"):
        return MODE_ON
    return MODE_SHADOW


def _utc(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def lead_seconds(state_as_of: Any, quote_at: Any) -> float | None:
    """Seconds the game state the sim used leads the quote (> 0: the quote had not seen it); None if unknown."""
    state, quote = _utc(state_as_of), _utc(quote_at)
    if state is None or quote is None:
        return None
    return round((state - quote).total_seconds(), 1)


def green_ok(lead: Any) -> bool:
    """True only for a known lead <= 0. None, NaN or anything unreadable is not green."""
    try:
        value = float(lead)
    except (TypeError, ValueError):
        return False
    return value == value and value <= 0.0


def tally(coverage: dict[str, Any], sport: Any, lead: float | None, score_lead: float | None = None) -> None:
    """Per-build counts for the shadow read: rows judged, rows a stale price would lose, rows with no times.

    `score_lead` (record-only, 2026-12-14): the quote against the last SCORE CHANGE the re-sim saw, where the lane
    publishes one (`liveScoreChangedAt`, NCAAB today). `lead` is against the state FETCH time, which advances on every
    fetch whether or not anything happened, so a build that re-shows an unchanged quote counts it stale: 67-82% of
    judged rows a night on 12-11..12-13 against 14-28% of the deduplicated ledger rows. `score_judged` / `score_stale`
    count the score basis beside it; nothing here changes the stamp or what `green_ok` decides."""
    key = str(sport or "").strip().lower() or "-"
    counts = coverage.setdefault("fresh_quote", {}).setdefault(key, {"judged": 0, "stale": 0, "unknown": 0})
    counts["judged"] += 1
    if lead is None:
        counts["unknown"] += 1
    elif lead > 0:
        counts["stale"] += 1
    if score_lead is not None:
        counts["score_judged"] = counts.get("score_judged", 0) + 1
        if score_lead > 0:
            counts["score_stale"] = counts.get("score_stale", 0) + 1
