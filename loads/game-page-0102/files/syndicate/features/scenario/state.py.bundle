"""Live game state for a scenario: from the worker-written record the board already reads (no fetch in a
request), with anything the user typed taking precedence."""
from __future__ import annotations

from typing import Any

from syndicate.features.scenario.teams import NFL, nfl_abbr_for


def clock_to_seconds(text: Any) -> int | None:
    try:
        m, s = str(text).strip().split(":")[:2]
        return int(m) * 60 + int(float(s))
    except Exception:  # noqa: BLE001
        return None


def nfl_elapsed(period: int, clock_left: int) -> int:
    return min(3600, (int(period) - 1) * 900 + (900 - int(clock_left)))


def nfl_game_state(home_full: str, away_full: str) -> dict | None:
    """Worker-written ESPN state for this game, or None. Never fetches inside a web request."""
    try:
        from syndicate.features.nfl.live_game_state import nfl_game_state_index
        from syndicate.features.nfl.sources import default_week, latest_season
        season = int(latest_season())
        wk = int(default_week(season))
    except Exception:  # noqa: BLE001
        return None
    h, a = nfl_abbr_for(home_full), nfl_abbr_for(away_full)
    if not h or not a:
        return None
    for seasontype in (2, 3):
        for week in (wk, wk - 1, wk + 1):
            if week < 1:
                continue
            try:
                idx = nfl_game_state_index(season, week, seasontype=seasontype)
            except Exception:  # noqa: BLE001
                continue
            st = idx.get(f"{a}@{h}") or idx.get(f"{a.replace('WSH','WAS')}@{h.replace('WSH','WAS')}")
            if st:
                return dict(st)
    return None


def summarize(state: dict | None) -> dict:
    """Normalised view: period, clock seconds, home/away points, per-period points, possession."""
    if not state:
        return {}
    ls_h = state.get("home_linescores") or []
    ls_a = state.get("away_linescores") or []

    def _pts(v):
        try:
            return int(v.get("value") if isinstance(v, dict) else v)
        except Exception:  # noqa: BLE001
            return None
    sit = state.get("situation") or {}
    return {
        "event_id": state.get("event_id"), "period": state.get("period"), "clock_seconds": clock_to_seconds(state.get("clock")),
        "home_pts": state.get("home_pts"), "away_pts": state.get("away_pts"),
        "home_by_period": [_pts(x) for x in ls_h], "away_by_period": [_pts(x) for x in ls_a],
        "in_progress": bool(state.get("in_progress")), "final": bool(state.get("final")),
        "status": state.get("status"), "down_distance": sit.get("downDistanceText") or sit.get("shortDownDistanceText"),
        "possession_text": sit.get("possessionText"), "yard_line": sit.get("yardLine"),
        "is_red_zone": sit.get("isRedZone"),
    }
