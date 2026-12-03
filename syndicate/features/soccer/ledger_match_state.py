"""The match state a soccer live gameline hit carries for the ledger (soccer-owner, 2026-12-03).

Before this, every soccer live ledger row carried None for `state_home_score`, `state_away_score`, `state_period`,
`state_clock_seconds` and `progress_fraction` (#824's fields, `live_gameline_ledger.build_records`), because
`soccer_live_gameline_source.soccer_live_gameline_index` never set them. A grade could only phase soccer by joining
ESPN key-event wall clocks afterwards (`scripts/soccer_live_finals.py`, an estimate for leagues without key events).

Record only. Nothing on the soccer path reads these keys: the endgame gates in `live_gameline_join` judge NBA / NCAAF /
NHL and college sports only, and orientation is college only (`live_gameline_orientation.ORIENTATION_JOIN_SPORTS`).

`state_clock_seconds` is the clock REMAINING in the half, like the other sports' `clockSeconds`. Stoppage is folded
into its half (`espn_live_state._current_half_and_clock_remaining`), so the share of 90 minutes holds at 0.5 / 1.0
through stoppage.
"""
from __future__ import annotations

import math
import os
from typing import Any, Mapping

HALF_SECONDS = 2700.0  # = espn_live_state._HALF_SECONDS


def _f(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def ledger_match_state(game: Mapping[str, Any]) -> dict[str, Any]:
    """Score, half, clock remaining in the half and `progress` from the poller's match dict.

    Each value is None when the poller did not supply it. `progress` is `{}` (the join's "no progress") unless both
    the half and the clock are usable; otherwise `{"fraction", "half", "minute"}`, with the fraction of 90 minutes.
    """
    half, remaining = _f(game.get("half")), _f(game.get("clock_remaining"))
    progress: dict[str, Any] = {}
    if half is not None and remaining is not None and half >= 1:
        h = min(int(half), 2)
        elapsed = (h - 1) * HALF_SECONDS + max(0.0, HALF_SECONDS - max(0.0, remaining))
        fraction = 1.0 if int(half) > 2 else min(1.0, max(0.0, elapsed / (2 * HALF_SECONDS)))
        # `espn_live_state` only ever reports half 1 or 2; a later period has no clock this helper can read.
        minute = None if int(half) > 2 else round(elapsed / 60.0, 1)
        progress = {"fraction": round(fraction, 4), "half": int(half), "minute": minute}
    return {
        "state_home_score": _f(game.get("score_home")),
        "state_away_score": _f(game.get("score_away")),
        "state_period": None if half is None else int(half),
        "state_clock_seconds": remaining,
        "progress": progress,
    }


#: Covers the match state AND the pre-kickoff probability (`index_fields`).
#: Absent = off = the index carries none of these keys, byte-identical to before this lane. Default-off so the 12-08
#: window's ff target need not stop short of it (coordinator / fleet-ops 2026-12-03): record only, but runtime code.
SWITCH = "SYNDICATE_SOCCER_LEDGER_MATCH_STATE"


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((os.environ if env is None else env).get(SWITCH) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def pregame_home_win_prob(source_root: Any, league: Any, iso_date: Any, event_id: Any,
                          cache: dict[tuple[str, str], Any] | None = None) -> float | None:
    """The PRE-KICKOFF home win probability for this match, from the freeze the live poller already reads
    (`live_corners.load_pregame_payload`: `recommendations_prekickoff_<date>.*.json`, keyed by the ESPN event id the
    live match carries). None when the freeze, the match or the number is missing. `recommendations_<date>.json` is
    the last candidate there and is rewritten after kickoff, so only a match the freeze holds gets a number here
    (`frozen_at` before kickoff is the freeze's own rule). One read per (league, date) per call through `cache`."""
    if source_root is None or not league or not iso_date or not event_id:
        return None
    key = (str(league), str(iso_date))
    if cache is not None and key in cache:
        payload = cache[key]
    else:
        try:
            from syndicate.features.soccer.features.live_corners import load_pregame_payload

            payload = load_pregame_payload(source_root, str(league), str(iso_date))
        except Exception:  # noqa: BLE001 -- a record-only field must never fail an index build
            payload = {}
        if cache is not None:
            cache[key] = payload
    matches = payload.get("matches") if isinstance(payload, Mapping) else None
    entry = matches.get(str(event_id)) if isinstance(matches, Mapping) else None
    if not isinstance(entry, Mapping) or not entry.get("frozen_at"):
        return None
    match = entry.get("match") if isinstance(entry.get("match"), Mapping) else {}
    wp = match.get("win_probability") if isinstance(match.get("win_probability"), Mapping) else {}
    p = _f(wp.get("home"))
    return p if p is not None and 0.0 <= p <= 1.0 else None


def index_fields(game: Mapping[str, Any], env: Mapping[str, str] | None = None, *, source_root: Any = None,
                 iso_date: Any = None, cache: dict[tuple[str, str], Any] | None = None) -> dict[str, Any]:
    """While the switch is on: `ledger_match_state(game)` plus `pregame_home_win_prob` (the pre-kickoff number the
    live one replaced; None on every soccer ledger row before this). Else `{}` (the index entry unchanged)."""
    if not enabled(env):
        return {}
    out = ledger_match_state(game)
    out["pregame_home_win_prob"] = pregame_home_win_prob(
        source_root, game.get("league"), game.get("date") or iso_date, game.get("event_id"), cache)
    return out
