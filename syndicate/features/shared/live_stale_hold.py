"""The Games rail's stale-state hold: which live games must not get a MODEL != LINE green box right now.

Lane `live-state-freshness-guard`. User 2026-11-29 5:24 PM CST: "we have to find a way to solve the staleness issue
across all areas - the NCAAB endgame problem, and the NBA problem. These are risks and need immediate solves vs
waiting".

DISPLAY ONLY, WEB-SIDE. It reads the live re-sim snapshots the board's game-line join reads (keyvalue-aware), and it
never touches a price, the board build, a paper book or an order: the join's own gates (quote age, quote behind score,
the lane-age ceiling, #836's end-game gate) still decide what is PRICED. The hold decides only whether the rail may
draw its green box for a game, judged against the clock NOW, not at the board's build.

WHAT WAS MEASURED BEFORE THIS WAS BUILT (fleet, 2026-11-29 23:19-23:29Z, read-only):
  - 4 of the 6 rail rows that met the green-box rule were rows the join had NOT priced. The box reads
    `live_model_probability`, which a refused row keeps for display (`live_gameline_join.live_display_block`), so a
    row the join refused as stale could still be drawn green.
  - NBA's model states were 382-572 s old with 7 games live: `NBA_LIVE_RESIM_TICK` took 236-244 s a tick (19-45 s a
    tick for 4-5 games on 11-28), then waits 120 s. BOS @ SAS showed Q4 1:51 on a state 413 s old.
  - #836's end-game gate is in shadow (`LIVE_ENDGAME_FRESHNESS ... mode=shadow`), so priced rows it would refuse
    (3-6 a build for NBA at 23:04-23:24Z) stay priced.

THE RULE, per live game in a listed sport, on the game's `live` lane:
  1. `end_game_state_stale`: the state says the game is in its end game (#836's window for NBA; the last 4 minutes
     and OT for NCAAB / WNCAAB, the college owner's 11-29 reading) and the state is too old now: 60 s for college (the
     owner's pricing gate's age), 30 s elsewhere (`live_endgame_freshness.rail_hold_reason`). An absent state time in the end game holds as well.
  2. `lane_older_than_ceiling`: the state is older now than the sport's pricing ceiling (the join's
     `_MAX_LANE_AGE_SECONDS_BY_SPORT`: basketball 600 s), so the rail never flags a number the join would no longer
     price.
NHL and NCAAF lenses publish no period / clock on the projection and are not judged by rule 1; NHL's lane age is not
measured (the join leaves it ungated), so NHL is not listed. NFL takes rule 2 only.

SWITCH `SYNDICATE_LIVE_RAIL_STALE_HOLD`: ABSENT = ON (display only, and the rail's own switch, the fast poll, is
absent-is-on the same way); `off` / `0` / `false` / `no` = no hold, today's behaviour exactly.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

FLAG = "SYNDICATE_LIVE_RAIL_STALE_HOLD"
HOLD_KEY = "live_stale_hold"
HOLD_AGE_KEY = "live_state_age_s"

REASON_END_GAME = "end_game_state_stale"
REASON_END_GAME_TIME_ABSENT = "end_game_state_time_absent"
REASON_LANE_CEILING = "lane_older_than_ceiling"

# sport -> (snapshot name, judge the end game?, lane-age ceiling in s). The snapshot names are the join's
# (`board_enrichment._LIVE_GAMELINE_SNAPSHOT_PATHS`); the ceilings are the join's (`_MAX_LANE_AGE_SECONDS_BY_SPORT`).
HOLD_SPORTS: dict[str, tuple[str, bool, float]] = {
    "nba": ("nba_live_resim.json", True, 600.0),
    "ncaab": ("ncaab_live_resim.json", True, 600.0),
    "wncaab": ("wncaab_live_resim.json", True, 600.0),
    "nfl": ("nfl_live_resim.json", False, 1800.0),
}

# The snapshots change every 1-6 min; a 10 s per-process memo keeps the rail's ~15 s poll at one read per sport.
_CACHE_TTL_SECONDS = 10.0
_CACHE: dict[str, tuple[float, Any]] = {}
_LOCK = threading.Lock()


def stale_hold_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(FLAG) or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _read_snapshot(name: str) -> Any:
    clock = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(name)
        if hit is not None and clock - hit[0] < _CACHE_TTL_SECONDS:
            return hit[1]
    try:
        from syndicate.features.shared.refresh_state_store import data_root, read_json_file

        payload = read_json_file(data_root() / "live" / name)
    except Exception:  # noqa: BLE001 -- no snapshot means no hold, never an error on the rail
        payload = None
    with _LOCK:
        _CACHE[name] = (clock, payload)
    return payload


def _join_key(sport: str, name: Any) -> str:
    text = str(name or "").strip()
    try:
        from syndicate.features.shared.team_aliases import chip_join_key

        key = chip_join_key(sport, text)
    except Exception:  # noqa: BLE001
        key = None
    return str(key or text).strip().lower()


def _game_names(game: Mapping[str, Any]) -> tuple[Any, Any]:
    away = game.get("away_name") or game.get("away") or game.get("awayTeam")
    home = game.get("home_name") or game.get("home") or game.get("homeTeam")
    return away, home


def _live_lane(game: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    for lane in game.get("gameLens") or []:
        if isinstance(lane, Mapping) and str(lane.get("key") or "").strip().lower() == "live":
            return lane
    for lane in game.get("gameLens") or []:
        if isinstance(lane, Mapping) and lane.get("liveStateAsOf"):
            return lane
    return None


def game_hold(sport: str, lane: Mapping[str, Any], now: datetime, *,
              env: Optional[Mapping[str, str]] = None) -> Optional[tuple[str, Optional[float]]]:
    """(reason, state age now in s) when this lane's game must not be flagged, else None. A lane that is not a live
    re-sim (`source` other than `live_resim`, e.g. `pregame_only`) carries no live number to hold."""
    from syndicate.features.shared import live_endgame_freshness as endgame

    spec = HOLD_SPORTS.get(sport)
    if spec is None or str(lane.get("source") or "").strip().lower() != "live_resim":
        return None
    _, judge_end_game, ceiling = spec
    as_of = lane.get("liveStateAsOf")
    age = endgame.state_age_seconds(as_of, now)
    rounded = None if age is None else round(age, 1)
    if judge_end_game:
        projection = lane.get("projection") if isinstance(lane.get("projection"), Mapping) else {}
        reason = endgame.rail_hold_reason(sport, projection.get("period"), projection.get("clockSeconds"), as_of,
                                          now, env=env)
        if reason == endgame.REASON_STALE:
            return REASON_END_GAME, rounded
        if reason == endgame.REASON_TIME_ABSENT:
            return REASON_END_GAME_TIME_ABSENT, rounded
    if age is not None and age > ceiling:
        return REASON_LANE_CEILING, rounded
    return None


def holds_by_game(sports: Any, now: Optional[datetime] = None, *,
                  env: Optional[Mapping[str, str]] = None,
                  snapshots: Optional[Mapping[str, Any]] = None) -> dict[tuple[str, str, str], tuple[str, Optional[float]]]:
    """{(sport, away key, home key): (reason, state age s)} for every held live game in `sports`. `snapshots`
    ({sport: payload}) replaces the store read, for tests and replays."""
    moment = now or datetime.now(timezone.utc)
    out: dict[tuple[str, str, str], tuple[str, Optional[float]]] = {}
    for raw in sorted({str(s or "").strip().lower() for s in (sports or [])}):
        spec = HOLD_SPORTS.get(raw)
        if spec is None:
            continue
        payload = snapshots.get(raw) if snapshots is not None else _read_snapshot(spec[0])
        if not isinstance(payload, Mapping):
            continue
        for game in payload.get("games") or []:
            if not isinstance(game, Mapping):
                continue
            lane = _live_lane(game)
            if lane is None:
                continue
            verdict = game_hold(raw, lane, moment, env=env)
            if verdict is None:
                continue
            away, home = _game_names(game)
            out[(raw, _join_key(raw, away), _join_key(raw, home))] = verdict
    return out


def state_ages_by_game(sports: Any, now: Optional[datetime] = None, *,
                       snapshots: Optional[Mapping[str, Any]] = None) -> dict[tuple[str, str, str], float]:
    """{(sport, away key, home key): state age now in s} for every live re-sim game in `sports` with a known state time."""
    from syndicate.features.shared import live_endgame_freshness as endgame

    moment = now or datetime.now(timezone.utc)
    out: dict[tuple[str, str, str], float] = {}
    for raw in sorted({str(s or "").strip().lower() for s in (sports or [])}):
        spec = HOLD_SPORTS.get(raw)
        if spec is None:
            continue
        payload = snapshots.get(raw) if snapshots is not None else _read_snapshot(spec[0])
        if not isinstance(payload, Mapping):
            continue
        for game in payload.get("games") or []:
            lane = _live_lane(game) if isinstance(game, Mapping) else None
            if lane is None or str(lane.get("source") or "").strip().lower() != "live_resim":
                continue
            age = endgame.state_age_seconds(lane.get("liveStateAsOf"), moment)
            if age is None:
                continue
            away, home = _game_names(game)
            out[(raw, _join_key(raw, away), _join_key(raw, home))] = round(float(age), 1)
    return out


def apply_state_age(rows: list[dict[str, Any]], *, now: Optional[datetime] = None,
                    env: Optional[Mapping[str, str]] = None,
                    snapshots: Optional[Mapping[str, Any]] = None) -> dict[str, int]:
    """Lane live-rail-state-age (2026-12-24). Stamp `live_state_age_s` on every row of a live re-sim game (and
    `live_state_age_old` = True past the ceiling) so the rail can SAY how old the score data is. With
    SYNDICATE_LIVE_GREEN_STATE_AGE absent / off: stamps nothing and returns {}. A game with no known state time gets
    `live_state_age_unknown`, never a permissive default. Display only; the page decides what `on` removes."""
    from syndicate.features.shared import live_green_state_age as state_age

    if state_age.mode(env) == state_age.MODE_OFF or not rows:
        return {}
    sports = {str(row.get("sport") or row.get("sport_slug") or "").strip().lower() for row in rows}
    ages = state_ages_by_game(sports, now, snapshots=snapshots)
    ceiling = state_age.max_age_s(env)
    counts: dict[str, int] = {}
    for row in rows:
        sport = str(row.get("sport") or row.get("sport_slug") or "").strip().lower()
        if sport not in HOLD_SPORTS:
            continue
        away, home = _join_key(sport, row.get("away_team")), _join_key(sport, row.get("home_team"))
        age = ages.get((sport, away, home))
        if age is None:
            age = ages.get((sport, home, away))
        if age is None:
            row["live_state_age_unknown"] = True
            if state_age.mode(env) == state_age.MODE_ON:
                row["live_state_age_hold"] = True  # unknown is not permissive
            key = f"{sport}:state_age_unknown"
        else:
            row["live_state_age_s"] = age
            row["live_state_age_old"] = not state_age.green_ok(age, ceiling)
            if row["live_state_age_old"] and state_age.mode(env) == state_age.MODE_ON:
                row["live_state_age_hold"] = True  # the page takes a green on this row down to yellow
            key = f"{sport}:state_age_over_ceiling" if row["live_state_age_old"] else f"{sport}:state_age_ok"
        counts[key] = counts.get(key, 0) + 1
    return counts


def apply_holds(rows: list[dict[str, Any]], *, now: Optional[datetime] = None,
                env: Optional[Mapping[str, str]] = None,
                snapshots: Optional[Mapping[str, Any]] = None) -> dict[str, int]:
    """Stamp `live_stale_hold` / `live_state_age_s` on every row of a held game, in place. Returns
    {"<sport>:<reason>": rows stamped}. With the switch off, stamps nothing and returns {}."""
    counts: dict[str, int] = {}
    try:
        age_counts = apply_state_age(rows, now=now, env=env, snapshots=snapshots)
    except Exception:  # noqa: BLE001 -- a display label never breaks the rail
        age_counts = {}
    counts.update(age_counts)
    if not stale_hold_enabled(env) or not rows:
        return counts
    sports = {str(row.get("sport") or row.get("sport_slug") or "").strip().lower() for row in rows}
    holds = holds_by_game(sports, now, env=env, snapshots=snapshots)
    if not holds:
        return counts
    for row in rows:
        sport = str(row.get("sport") or row.get("sport_slug") or "").strip().lower()
        away, home = _join_key(sport, row.get("away_team")), _join_key(sport, row.get("home_team"))
        # Either orientation: a book can list a game's sides the other way round from the producer.
        verdict = holds.get((sport, away, home)) or holds.get((sport, home, away))
        if verdict is None:
            continue
        row[HOLD_KEY], row[HOLD_AGE_KEY] = verdict
        tally = f"{sport}:{verdict[0]}"
        counts[tally] = counts.get(tally, 0) + 1
    return counts
