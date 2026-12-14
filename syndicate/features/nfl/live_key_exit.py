"""NFL live re-sim with a quarterback OUT: adjust the team's offense instead of refusing the game.

Lane `nfl-key-exit-resim` (user 12-06, the per-line rule: "every game, every line its own entity"). Today a
starting quarterback leaving a live game (WSH @ TEN after Jayden Daniels, DET @ ATL with Michael Penix Jr.)
refuses the WHOLE game `key_player_out` for the rest of the afternoon (`live_player_status.gameline_refusal`,
wired in `live_resim.build_live_lens_snapshot`). The re-sim reads four team ratings and nothing about
players, so refusing was right while nothing modelled the exit. This module models it: the exiting team's
offense rating moves by the starter-to-backup difference, and the re-sim runs on the adjusted ratings.

ABSENT IS OFF (`SYNDICATE_NFL_KEY_EXIT_RESIM`), and off runs none of it: the refusal stands exactly as before.

WHERE THE NUMBER COMES FROM. `scripts/build_nfl_key_exit_table.py` writes, once a day, one small table
(`nfl_source/live_key_exit_qb.json`) with each team's depth-chart starter and backup QB and the offense
delta in ENGINE units:

    delta = share * (backup_rate - starter_rate) * plays_per_game / NFL_RATING_SCALE

`share` is the starter's share of the team's offensive plays (passer or rusher), the rates are EPA per
play from real play-by-play, and the division by `NFL_RATING_SCALE` (20, `generate_smartsim2_nfl_projections`)
turns expected points per game into the engine's rating scale -- the same scale the ratings artifact the
tick reads is written in (`current_season_blend`, the per-game path). A backup with too few plays of his own
takes the league's pooled backup-QB rate instead. The delta is clamped to [MAX_DOWNGRADE, 0]: a starter's
exit is a one-sided downgrade, and a backup who looks better on 30 plays is noise.

WHAT STILL REFUSES, by name, exactly as today: a key player who is not his team's listed starter (a backup
who leaves), a team or player the table does not have, a table older than MAX_TABLE_AGE_DAYS, an unreadable
table. Nothing here ever guesses a delta.

The tick never reads play-by-play: the table is built offline, and the tick reads one small JSON, cached
on its mtime.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

ENV_SWITCH = "SYNDICATE_NFL_KEY_EXIT_RESIM"
TABLE_NAME = "live_key_exit_qb.json"
MAX_TABLE_AGE_DAYS = 8.0
MAX_DOWNGRADE = -0.75  # engine units; ~ -8.5 margin points over a full game at ~11.5 points per 1.0
PBP_TEAM_CODE_ALIASES = {"LAR": "LA", "WSH": "WAS"}  # = generate_smartsim2_nfl_projections._PBP_TEAM_CODE_ALIASES


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = (env if env is not None else os.environ).get(ENV_SWITCH)
    return str(raw or "").strip().lower() in {"on", "1", "true", "yes"}


def team_code(code: Any) -> str:
    key = str(code or "").strip().upper()
    return PBP_TEAM_CODE_ALIASES.get(key, key)


def table_path() -> Path:
    from syndicate.features.nfl.sources import nfl_artifact_output_root

    return nfl_artifact_output_root() / TABLE_NAME


_CACHE: dict[str, Any] = {}


def load_table(path: Path | None = None) -> dict[str, Any] | None:
    """The table, or None when absent/unreadable. Cached on (path, mtime)."""
    p = Path(path) if path is not None else table_path()
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    hit = _CACHE.get(str(p))
    if hit is not None and hit[0] == mtime:
        return hit[1]
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("teams"), dict):
        return None
    _CACHE[str(p)] = (mtime, payload)
    return payload


def _age_days(table: Mapping[str, Any], now: datetime | None) -> float | None:
    try:
        made = datetime.fromisoformat(str(table.get("generated_at")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if made.tzinfo is None:
        made = made.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - made).total_seconds() / 86400.0


def _field(p: Any, name: str) -> Any:
    return p.get(name) if isinstance(p, Mapping) else getattr(p, name, None)


def _starter_entry(table: Mapping[str, Any], player: Any) -> tuple[str, Mapping[str, Any]] | None:
    """(team code, entry) whose listed STARTER is this exiting player: ESPN id first, then the name."""
    from syndicate.features.shared.live_player_status import normalize_name

    pid = str(_field(player, "player_id") or "").strip()
    name = normalize_name(_field(player, "player"))
    for code, entry in (table.get("teams") or {}).items():
        starter = entry.get("starter") if isinstance(entry, Mapping) else None
        if not isinstance(starter, Mapping):
            continue
        if pid and str(starter.get("espn_id") or "").strip() == pid:
            return team_code(code), entry
        if name and normalize_name(starter.get("name")) == name:
            return team_code(code), entry
    return None


def adjust(
    key_players: Iterable[Any],
    *,
    home_code: Any,
    away_code: Any,
    ratings: tuple[float, float, float, float],
    table: Mapping[str, Any] | None,
    now: datetime | None = None,
) -> tuple[tuple[float, float, float, float] | None, dict[str, Any]]:
    """(home_off, home_def, away_off, away_def) adjusted for every key exit, or (None, refusal block).

    All-or-nothing: one key exit the table cannot price keeps the whole game refused, as today."""
    if table is None:
        return None, {"refused": "key_exit_table_missing"}
    age = _age_days(table, now)
    if age is None or age > MAX_TABLE_AGE_DAYS:
        return None, {"refused": "key_exit_table_stale", "age_days": None if age is None else round(age, 2)}
    home, away = team_code(home_code), team_code(away_code)
    home_off, home_def, away_off, away_def = (float(v) for v in ratings)
    applied: list[dict[str, Any]] = []
    done: set[str] = set()
    for player in key_players:
        hit = _starter_entry(table, player)
        if hit is None:
            return None, {"refused": "key_exit_not_a_listed_starter", "player": _field(player, "player")}
        code, entry = hit
        if code not in (home, away):
            return None, {"refused": "key_exit_team_not_in_game", "player": _field(player, "player"), "team": code}
        try:
            delta = max(MAX_DOWNGRADE, min(0.0, float(entry["delta_engine"])))
        except (KeyError, TypeError, ValueError):
            return None, {"refused": "key_exit_no_delta", "player": _field(player, "player"), "team": code}
        if code in done:
            continue
        done.add(code)
        if code == home:
            home_off += delta
        else:
            away_off += delta
        applied.append({"team": code, "player": _field(player, "player"), "delta_engine": round(delta, 4),
                        "method": entry.get("method"), "backup": (entry.get("backup") or {}).get("name")})
    if not applied:
        return None, {"refused": "key_exit_nothing_applied"}
    return (home_off, home_def, away_off, away_def), {
        "mode": "on", "applied": applied, "table_generated_at": table.get("generated_at")}
