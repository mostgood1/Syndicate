"""NCAAF postseason (bowls + CFP) as one extra pipeline week -- DEFAULT OFF.

WHY THIS EXISTS. The NCAAF pipeline is regular-season only, at every hop:
`load_cfbd_games` asks CFBD for `seasonType=regular`, `build_week_state` drops
any other season type, and the games cache is fetched regular-only. Measured
2026-12-09 on the fleet: the last slate is week 15 (Army-Navy, 12-12), and CFBD
lists 40 FBS-v-FBS 2026 bowls from 12-15 to 01-03, none of which would get a sim.

THE SHAPE. CFBD numbers every postseason game `week: 1`, which COLLIDES with
regular week 1 (the generator's PPA loader documents the leak that collision
already caused once). So postseason games never travel under their own week
number. They travel under a VIRTUAL week, one past the last regular week the
schedule holds (2026: 16), and every artifact keyed on `wk<week>` -- projections,
segment distributions, prop projections, week_state -- follows with no new
reader. Ratings for that week are as-of every regular week before it, which is
exactly the full regular season.

THE SWITCH, `SYNDICATE_NCAAF_POSTSEASON`:
  * absent / `off` -- nothing here runs; every artifact is byte-identical to
    before this module existed (the reachability test pins that).
  * `display` -- postseason games are simulated and served, and the board
    withholds their model edges (`apply_postseason_display_guard`), so no
    pregame pick or bet prices off a bowl sim that has not been backtested.
  * `on` -- postseason games are simulated and priced like any regular game.
    A BETTING change: a window plus the user's LOAD YES.

THE CACHE. `games_<season>_postseason.json.gz` beside the regular games cache,
fetched through the loader's quota latch, throttled like the regular refresh,
never clobbered by an empty or shorter payload (a CFP row's teams fill in, the
row count does not shrink).
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any
from typing import Iterable
from typing import Mapping

MODE_ENV = "SYNDICATE_NCAAF_POSTSEASON"
MODES = ("off", "display", "on")
SEASON_TYPE = "postseason"
REASON = "ncaaf_postseason_display_only"

_REFRESH_RETRY_SECONDS = 6 * 3600
_REFRESH_MAX_AGE_SECONDS = 12 * 3600


def postseason_mode(env: Mapping[str, str] | None = None) -> str:
    """`off` unless the switch names a known mode. Unknown values are OFF, not a guess."""
    raw = str((os.environ if env is None else env).get(MODE_ENV) or "").strip().lower()
    return raw if raw in MODES else "off"


def postseason_enabled(env: Mapping[str, str] | None = None) -> bool:
    return postseason_mode(env) != "off"


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def virtual_week(regular_games: Iterable[Any]) -> int | None:
    """One past the highest REGULAR week in the schedule; None when there is none."""
    weeks = [
        _int(g.get("week"))
        for g in regular_games or ()
        if isinstance(g, Mapping) and str(g.get("seasonType") or "regular").strip().lower() == "regular"
    ]
    weeks = [w for w in weeks if w is not None]
    return (max(weeks) + 1) if weeks else None


def is_postseason_row(row: Any) -> bool:
    return isinstance(row, Mapping) and str(row.get("seasonType") or "").strip().lower() == SEASON_TYPE


def fbs_on_both_sides(row: Mapping[str, Any]) -> bool:
    return (str(row.get("homeClassification") or "").lower() == "fbs"
            and str(row.get("awayClassification") or "").lower() == "fbs")


def as_virtual_week(rows: Iterable[Any], week: int) -> list[dict[str, Any]]:
    """Postseason FBS-v-FBS rows, COPIED, with `week` set to the virtual week.

    `seasonType` stays `postseason` (it is how every guard recognises them) and
    the CFBD week is kept as `postseasonWeek`. Rows whose teams are not both FBS
    -- an FCS bowl, or a CFP slot whose teams CFBD has not filled in -- are left
    out: the sim has no rating for them.
    """
    out: list[dict[str, Any]] = []
    for row in rows or ():
        if not is_postseason_row(row) or not fbs_on_both_sides(row):
            continue
        copy = dict(row)
        copy["postseasonWeek"] = row.get("week")
        copy["week"] = int(week)
        out.append(copy)
    return out


# --- the cache (worker only: web never calls CFBD) ---------------------------------------------


def _loader():
    from syndicate.features.football.sim_engine.smartsim2.historical_truth import ncaaf_historical_loader

    return ncaaf_historical_loader


def cache_path(season: int, cache_dir: Path | None = None) -> Path:
    base = Path(cache_dir) if cache_dir is not None else Path(_loader().DEFAULT_CACHE_DIR)
    return base / f"games_{int(season)}_postseason.json.gz"


def load_postseason_games(season: int, *, cache_dir: Path | None = None) -> list[dict[str, Any]]:
    """The cached CFBD postseason rows (raw, CFBD week numbers); [] when absent or unreadable."""
    path = cache_path(season, cache_dir)
    if not path.exists():
        return []
    try:
        payload = _loader()._read_json_gz(path)
    except Exception:  # noqa: BLE001 - an unreadable cache reads as no games, never a crash
        return []
    return [row for row in payload if is_postseason_row(row)] if isinstance(payload, list) else []


def refresh_postseason_cache(
    season: int,
    *,
    cache_dir: Path | None = None,
    api_key: str | None = None,
    now: float | None = None,
    fetch=None,
) -> dict[str, Any]:
    """Fetch CFBD `/games?seasonType=postseason` into the cache. Never raises; returns a status dict."""
    now = time.time() if now is None else float(now)
    path = cache_path(season, cache_dir)
    marker = path.with_name(path.name + ".refresh_attempt")
    existing = load_postseason_games(season, cache_dir=cache_dir)
    try:
        age = now - path.stat().st_mtime
    except OSError:
        age = None
    if age is not None and age < _REFRESH_MAX_AGE_SECONDS:
        return {"status": "fresh", "refreshed": False, "rows": len(existing)}
    try:
        last = float(marker.read_text(encoding="utf-8").strip())
    except Exception:  # noqa: BLE001 - absent or unparseable = never attempted
        last = None
    if last is not None and (now - last) < _REFRESH_RETRY_SECONDS:
        return {"status": "throttled", "refreshed": False, "rows": len(existing)}
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(now), encoding="utf-8")
    except Exception:  # noqa: BLE001 - an unwritable marker must not block the refresh
        pass
    try:
        getter = fetch or (lambda p, q: _loader()._cfbd_get_latched(p, q, api_key=api_key))
        payload = getter("/games", {"year": int(season), "seasonType": SEASON_TYPE})
    except Exception as exc:  # noqa: BLE001 - includes the quota latch; stale beats blank
        return {"status": "fetch_failed", "refreshed": False, "rows": len(existing),
                "error": f"{type(exc).__name__}: {exc}"}
    rows = [row for row in payload if is_postseason_row(row)] if isinstance(payload, list) else []
    if not rows:
        return {"status": "empty_payload_refused", "refreshed": False, "rows": len(existing)}
    if len(rows) < len(existing):
        return {"status": "short_payload_refused", "refreshed": False, "rows": len(existing),
                "incoming_rows": len(rows)}
    path.parent.mkdir(parents=True, exist_ok=True)
    _loader()._write_json_gz(rows, path)
    return {"status": "refreshed", "refreshed": True, "rows": len(rows)}


# --- the schedule hook (every reader of the season's games) -----------------------------------


def with_postseason(regular_rows: list[Any], season: int, *, cache_dir: Path | None = None,
                    env: Mapping[str, str] | None = None) -> list[Any]:
    """`regular_rows` plus the cached postseason games at the virtual week -- only when the switch is on.

    Off returns `regular_rows` itself (the same object), so every caller is
    unchanged byte for byte. A row already marked postseason in `regular_rows`
    (a cache that someday carries both) is never added twice.
    """
    if not postseason_enabled(env):
        return regular_rows
    week = virtual_week(regular_rows)
    if week is None:
        return regular_rows
    have = {str(r.get("id")) for r in regular_rows if isinstance(r, Mapping)}
    extra = [r for r in as_virtual_week(load_postseason_games(season, cache_dir=cache_dir), week)
             if str(r.get("id")) not in have]
    return list(regular_rows) + extra if extra else regular_rows


def postseason_pairs(rows: Iterable[Any], norm) -> set[frozenset[str]]:
    """Unordered normalised team pairs of every postseason row (both orientations match)."""
    out: set[frozenset[str]] = set()
    for row in rows or ():
        if not is_postseason_row(row):
            continue
        home, away = str(row.get("homeTeam") or "").strip(), str(row.get("awayTeam") or "").strip()
        if home and away:
            out.add(frozenset((norm(home), norm(away))))
    return out


# --- the display guard (board) ------------------------------------------------------------------


def apply_postseason_display_guard(grid: Any, pairs: set[frozenset[str]], pair_of) -> dict[str, Any]:
    """In `display` mode, withhold the model edge on every board row of a postseason game.

    `pair_of(row)` returns the row's normalised unordered team pair, on the same
    team resolution the projection joins use. The sim's numbers stay on the row
    for display; only `edge_vs_market_pct` moves to `withheld_edge_pct`, which is
    the field picks, the rank board and every bet path read (the QB-change
    guard's precedent, `syndicate/features/nfl/qb_change_guard.py`).
    """
    counts = {"postseason_games": len(pairs), "postseason_rows": 0, "postseason_edges_withheld": 0}
    if not isinstance(grid, list) or not pairs:
        return counts
    for row in grid:
        if not isinstance(row, dict):
            continue
        try:
            pair = pair_of(row)
        except Exception:  # noqa: BLE001 - an unresolvable row is not a postseason match
            continue
        if pair not in pairs:
            continue
        counts["postseason_rows"] += 1
        projection = row.get("projection")
        if isinstance(projection, dict) and projection.get("edge_vs_market_pct") is not None:
            projection["withheld_edge_pct"] = projection.get("edge_vs_market_pct")
            projection["edge_vs_market_pct"] = None
            projection["edge_unavailable_reason"] = REASON
            counts["postseason_edges_withheld"] += 1
    return counts


__all__ = [
    "MODE_ENV",
    "REASON",
    "apply_postseason_display_guard",
    "as_virtual_week",
    "cache_path",
    "is_postseason_row",
    "load_postseason_games",
    "postseason_pairs",
    "postseason_enabled",
    "postseason_mode",
    "refresh_postseason_cache",
    "virtual_week",
    "with_postseason",
]
