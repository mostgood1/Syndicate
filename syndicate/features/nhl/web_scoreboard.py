"""The NHL scoreboard the web pages read WITHOUT calling the NHL API (todo #881, lane nhl-web-api-offload).

WHY. Three NHL web paths fetched `api-web.nhle.com` inside the request for today's date, against the
web-does-no-heavy-work rule:
- `/nhl/api/scoreboard` (`blueprints/nhl.py _load_scoreboard_rows`), which the cards page polls;
- the live lens's scoreboard (`nhl/live_lens.py _load_scoreboard_index`);
- one `/gamecenter/<id>/boxscore` per game in the live lens's API (`_live_game_payload`). That id is
  the cards' row counter (`/gamecenter/1/boxscore`), so the call never returns data.
Measured on the fleet's web log 11-25..11-30: today-dated `/nhl/api/live-lens` averaged 2.0 s on a
2-game slate against 108 ms for a past date, and `/nhl/api/scoreboard` p50 was 573 ms. Each call
sleeps 1/3 s first (`NhlWebClient`'s rate limit) and holds a web thread for the round trip.

TWO SWITCHES, both ABSENT = TODAY:
- `SYNDICATE_NHL_WEB_SCOREBOARD_WRITE` (the live-odds-worker): the NHL live-lens tick
  (`live_resim.build_live_lens_snapshot`) already fetches `/v1/score/<date>` about every 60 s. With
  this on it also writes those games, as scoreboard rows, to `live/nhl_scoreboard.json` through
  `refresh_state_store.write_json_file` (the fleet's keyvalue store, which every role reads). No
  extra API call.
- `SYNDICATE_NHL_WEB_DISK_ONLY` (web): the scoreboard readers call `load_disk_scoreboard_rows`
  instead of `NhlWebClient`, and the live lens drops the boxscore call. NOTHING on this path fetches.

THE ROW SHAPE is `local_nhl_odds.NhlWebClient.scoreboard_day`'s, key for key, so every consumer reads
the worker's rows exactly as it read the in-request fetch's. `/v1/score` names each team by its SHORT
name ('Wild'); the board spells the full name ('Minnesota Wild'). The worker writes the slate
features' full names (`live_resim._published_team_names`), and the reader takes `home`/`away` and
the tri-codes from the sweep's `scoreboard.csv` by `gamePk` when the CSV has the game, so a name join
behaves exactly as it did on the fetched `/v1/schedule` rows.

FRESHNESS. The worker file is used only while its `date` is the requested date and its
`generatedAt` is at most `FRESH_SECONDS` old; otherwise the reader returns the sweep's
`scoreboard.csv` (written every live sweep, median ~5.5 min apart on 11-17), which is what today's
code already falls back to when the fetch fails.
"""
from __future__ import annotations

import csv
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

WRITE_ENV = "SYNDICATE_NHL_WEB_SCOREBOARD_WRITE"
DISK_ONLY_ENV = "SYNDICATE_NHL_WEB_DISK_ONLY"
_ON_VALUES = frozenset({"1", "true", "yes", "on"})

# The tick runs about every 60 s; five missed ticks and the reader falls back to the sweep's CSV.
FRESH_SECONDS = 300.0

# `NhlWebClient.scoreboard_day`'s keys, in its order. A test holds the converter to exactly these.
SCOREBOARD_ROW_KEYS: tuple[str, ...] = (
    "gamePk", "gameDate", "home", "away", "home_abbr", "away_abbr",
    "home_goals", "away_goals", "gameState", "period", "clock",
)
# The keys the reader takes from the sweep's CSV row when it has the same game: the spellings the
# board and the cards join on. Everything else (state, score, period, clock, start) is the tick's.
_CSV_NAME_KEYS: tuple[str, ...] = ("home", "away", "home_abbr", "away_abbr")


def _switch_on(name: str, env: Optional[Mapping[str, str]] = None) -> bool:
    source = os.environ if env is None else env
    return str(source.get(name) or "").strip().lower() in _ON_VALUES


def web_scoreboard_write_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """The live-odds-worker writes the tick's score rows for web. Absent = off."""
    return _switch_on(WRITE_ENV, env)


def web_disk_only_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Web reads the NHL scoreboard from disk only and never calls the NHL API. Absent = off."""
    return _switch_on(DISK_ONLY_ENV, env)


def web_scoreboard_path() -> Path:
    """One always-overwritten file; its `date` field says which slate it covers (the live-lens convention)."""
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "live" / "nhl_scoreboard.json"


def _as_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _short_name(team: Any) -> str:
    block = team if isinstance(team, Mapping) else {}
    name = block.get("name")
    value = name.get("default") if isinstance(name, Mapping) else name
    return str(value or "").strip()


def scoreboard_row_from_score_game(
    game: Mapping[str, Any], date_str: str, names: Optional[tuple[str, str]] = None
) -> dict[str, Any]:
    """One `/v1/score/<date>` game as a `scoreboard_day` row. `names` is `(away, home)`; default the short names."""
    home = game.get("homeTeam") if isinstance(game.get("homeTeam"), Mapping) else {}
    away = game.get("awayTeam") if isinstance(game.get("awayTeam"), Mapping) else {}
    away_name, home_name = names if names else (_short_name(away), _short_name(home))
    clock = game.get("clock")
    clock_value = None
    if isinstance(clock, Mapping):
        clock_value = clock.get("timeRemaining") or clock.get("timeRemainingInPeriod") or clock.get("displayValue")
    elif isinstance(clock, str):
        clock_value = clock
    period_descriptor = game.get("periodDescriptor") if isinstance(game.get("periodDescriptor"), Mapping) else {}
    return {
        "gamePk": _as_int(game.get("id")),
        "gameDate": game.get("startTimeUTC") or f"{str(date_str)[:10]}T00:00:00Z",
        "home": home_name,
        "away": away_name,
        "home_abbr": home.get("abbrev"),
        "away_abbr": away.get("abbrev"),
        "home_goals": home.get("score"),
        "away_goals": away.get("score"),
        "gameState": game.get("gameState"),
        "period": period_descriptor.get("number") or period_descriptor.get("period") or game.get("period"),
        "clock": clock_value,
    }


def write_web_scoreboard(
    date_str: str,
    games: Iterable[Mapping[str, Any]],
    *,
    names_for: Optional[Callable[[Mapping[str, Any]], tuple[str, str]]] = None,
    now: Optional[datetime] = None,
) -> int:
    """Write the tick's `/v1/score` games for web. Returns the row count. Raises on a write failure (the caller logs it)."""
    from syndicate.features.shared.refresh_state_store import write_json_file

    date_key = str(date_str or "")[:10]
    rows: list[dict[str, Any]] = []
    for game in games:
        if not isinstance(game, Mapping):
            continue
        names = None
        if names_for is not None:
            away, home = names_for(game)
            if away and home:
                names = (away, home)
        rows.append(scoreboard_row_from_score_game(game, date_key, names))
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    write_json_file(
        web_scoreboard_path(),
        {
            "sport": "nhl",
            "date": date_key,
            "generatedAt": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "nhl_score_api_live_tick",
            "rows": rows,
        },
    )
    return len(rows)


def _parse_utc(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_web_scoreboard(
    date_str: str, *, now: Optional[datetime] = None, max_age_seconds: float = FRESH_SECONDS
) -> Optional[list[dict[str, Any]]]:
    """The worker's rows for `date_str`, or None when absent, unreadable, for another date, or stale."""
    from syndicate.features.shared.refresh_state_store import read_json_file

    try:
        payload = read_json_file(web_scoreboard_path())
    except Exception:
        return None
    if not isinstance(payload, Mapping) or str(payload.get("date") or "")[:10] != str(date_str or "")[:10]:
        return None
    generated = _parse_utc(payload.get("generatedAt"))
    if generated is None:
        return None
    age = ((now or datetime.now(timezone.utc)).astimezone(timezone.utc) - generated).total_seconds()
    if age > float(max_age_seconds):
        return None
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return None
    return [dict(row) for row in rows if isinstance(row, Mapping)]


def _read_snapshot_csv(selected_date: str) -> list[dict[str, Any]]:
    from syndicate.features.nhl.sources import scoreboard_snapshot_path

    path = scoreboard_snapshot_path(selected_date)
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except Exception:
        return []


def _pk_key(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    return text[:-2] if text.endswith(".0") else text


def load_disk_scoreboard_rows(selected_date: str, *, now: Optional[datetime] = None) -> list[dict[str, Any]]:
    """Today's scoreboard without the network: the worker's fresh rows (names from the CSV), else the CSV.

    For a past date the worker file is for another date, so this is exactly the CSV the old code read.
    """
    csv_rows = _read_snapshot_csv(selected_date)
    live_rows = read_web_scoreboard(selected_date, now=now)
    if not live_rows:
        return csv_rows
    csv_by_pk = {_pk_key(row.get("gamePk")): row for row in csv_rows if _pk_key(row.get("gamePk"))}
    out: list[dict[str, Any]] = []
    for row in live_rows:
        merged = {key: row.get(key) for key in SCOREBOARD_ROW_KEYS}
        csv_row = csv_by_pk.get(_pk_key(row.get("gamePk")))
        if csv_row is not None:
            for key in _CSV_NAME_KEYS:
                if str(csv_row.get(key) or "").strip():
                    merged[key] = csv_row.get(key)
        out.append(merged)
    return out


__all__ = [
    "DISK_ONLY_ENV",
    "FRESH_SECONDS",
    "SCOREBOARD_ROW_KEYS",
    "WRITE_ENV",
    "load_disk_scoreboard_rows",
    "read_web_scoreboard",
    "scoreboard_row_from_score_game",
    "web_disk_only_enabled",
    "web_scoreboard_path",
    "web_scoreboard_write_enabled",
    "write_web_scoreboard",
]
