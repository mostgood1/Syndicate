"""Pregame LINES-ONLY pass: fresh winner / spread / total prices on a ladder before each game. DEFAULT OFF.

WHY. Pregame sportsbook quotes go stale between the full pulls. For NBA the full pull is the props job: about
49-55 credits PER GAME, and the runner reuses the day's snapshot until it is older than
`SYNDICATE_NBA_PREGAME_REUSE_MAX_AGE_SECONDS` (4500 s), so a real pull lands every 75-105 minutes. Making the full
pull faster would cost thousands of credits a day. Game lines are one bulk call per sport (3 credits at one region's
price, ALL games in one response), so this pass buys fresh lines alone and leaves the props on their clock.
(The in-play lane already does the same thing: `fetch_basketball_oddsapi_props_local`, #811.)

LADDER, PER GAME, FROM ITS OWN START TIME. A game that has not started and is
  * inside `NEAR_WINDOW` (default 1800 s) of its start wants a pass every `NEAR_INTERVAL` (default 300 s);
  * inside `FAR_WINDOW` (default 10800 s) wants one every `FAR_INTERVAL` (default 900 s);
  * further out wants none.
A sport is due when ANY of its not-started games is due, so a late game keeps its ladder while an earlier game of the
same sport is already live (the starting-soon phase flag stops at the first tip; this does not read it). The schedule
comes from the free `/events` call (0 credits).

SPEND CONTROLS (all read per pass).
  * a HARD daily cap in credits (`DAILY_CREDIT_CAP`, default 2000; replay: all sports average ~1,000 a day, the busiest day ~1,600), counted from the API's own `x-requests-last`
    header in a per-day ledger; a pass that could not fit under it does not run;
  * a BALANCE CHECK before spending: the free `/sports` call returns `x-requests-remaining`; below `MIN_REMAINING`
    (default 50000: about 8 hours of the fleet's own burn; the cycle runs to the 1st of the month and the balance normally ends it near 100-250k) or an unreadable balance, nothing is spent (fail closed);
  * PRIORITY near the cap: sports are served soonest-game first, and once the day's spend passes `SOFT_CAP_FRACTION`
    (default 0.8) of the cap only sports with a game inside the NEAR window (last 30 min) still run, so what is left
    goes to the games about to start;
  * every call logs `PREGAME_LINES_PASS ... credits= day_spent= cap= remaining=`.

WHAT IT WRITES. Quote rows into the shared book-quote log (`append_book_quotes`, change-only) with each price's own
`snapshot_ts` = the book's own update time, never the poll time. For NBA, optionally also merges the line rows over
the day's props snapshot (`merge_game_lines`): the fetched games' line rows are replaced, props / quarter / half rows
are not touched, so an old prop keeps its old `snapshot_ts` and never looks freshly checked. Other sports write the
quote log only.

SOCCER is a separate switch (`..._SOCCER`, default off): the starting-soon phase excludes it by decision 2026-09-27.

OFF unless `SYNDICATE_PREGAME_LINES_PASS=on`. Off, `run_tick` returns without a request. NOT a betting change by
itself only while nothing reads the quotes; the fresher quotes DO feed the board and the slip, so loading it is a
betting change (Amyn's LOAD YES, betting-change window).
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

API_BASE = "https://api.the-odds-api.com/v4"
LINE_MARKETS = ("h2h", "spreads", "totals")
USER_AGENT = "research-collector/1.0"

SPORT_KEYS: dict[str, tuple[str, ...]] = {
    "nba": ("basketball_nba",),
    "wnba": ("basketball_wnba",),
    "ncaab": ("basketball_ncaab",),
    "wncaab": ("basketball_wncaab",),
    "nhl": ("icehockey_nhl",),
    "nfl": ("americanfootball_nfl",),
    "ncaaf": ("americanfootball_ncaaf",),
    "mlb": ("baseball_mlb",),
}
SOCCER_KEYS: tuple[str, ...] = (
    "soccer_epl", "soccer_spain_la_liga", "soccer_germany_bundesliga", "soccer_italy_serie_a",
    "soccer_france_ligue_one", "soccer_usa_mls", "soccer_netherlands_eredivisie",
    "soccer_portugal_primeira_liga", "soccer_efl_champ", "soccer_belgium_first_div",
    "soccer_uefa_champs_league", "soccer_uefa_europa_league", "soccer_uefa_europa_conference_league",
)

MODE_ENV = "SYNDICATE_PREGAME_LINES_PASS"


def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _flag(name: str, env: Mapping[str, str] | None = None) -> bool:
    return str(_env(env).get(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _num(name: str, default: float, env: Mapping[str, str] | None = None) -> float:
    raw = str(_env(env).get(name) or "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def enabled(env: Mapping[str, str] | None = None) -> bool:
    return _flag(MODE_ENV, env)


@dataclass(frozen=True)
class Config:
    far_window: float = 10800.0
    near_window: float = 1800.0
    far_interval: float = 900.0
    near_interval: float = 300.0
    daily_cap: float = 2000.0
    soft_fraction: float = 0.8
    min_remaining: float = 50000.0
    soccer: bool = False
    merge_nba_snapshot: bool = True
    sports: tuple[str, ...] = tuple(SPORT_KEYS)

    @staticmethod
    def from_env(env: Mapping[str, str] | None = None) -> "Config":
        sports_raw = str(_env(env).get("SYNDICATE_PREGAME_LINES_PASS_SPORTS") or "").strip()
        sports = tuple(s.strip().lower() for s in sports_raw.split(",") if s.strip() in SPORT_KEYS) if sports_raw else tuple(SPORT_KEYS)
        return Config(
            far_window=_num("SYNDICATE_PREGAME_LINES_PASS_FAR_WINDOW_SECONDS", 10800.0, env),
            near_window=_num("SYNDICATE_PREGAME_LINES_PASS_NEAR_WINDOW_SECONDS", 1800.0, env),
            far_interval=max(60.0, _num("SYNDICATE_PREGAME_LINES_PASS_FAR_INTERVAL_SECONDS", 900.0, env)),
            near_interval=max(60.0, _num("SYNDICATE_PREGAME_LINES_PASS_NEAR_INTERVAL_SECONDS", 300.0, env)),
            daily_cap=max(0.0, _num("SYNDICATE_PREGAME_LINES_PASS_DAILY_CREDIT_CAP", 2000.0, env)),
            soft_fraction=min(1.0, max(0.0, _num("SYNDICATE_PREGAME_LINES_PASS_SOFT_CAP_FRACTION", 0.8, env))),
            min_remaining=max(0.0, _num("SYNDICATE_PREGAME_LINES_PASS_MIN_REMAINING", 50000.0, env)),
            soccer=_flag("SYNDICATE_PREGAME_LINES_PASS_SOCCER", env),
            merge_nba_snapshot=not str(_env(env).get("SYNDICATE_PREGAME_LINES_PASS_MERGE_NBA_SNAPSHOT") or "").strip().lower() in {"0", "off", "false", "no"},
            sports=sports,
        )


# ---------------------------------------------------------------------------
# Schedule ladder (pure)
# ---------------------------------------------------------------------------

def _parse_epoch(value: Any) -> float | None:
    try:
        text = str(value or "").strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def wanted_interval(lead_seconds: float, cfg: Config) -> float | None:
    """The pass interval a game `lead_seconds` from its start asks for; None = none yet / already started."""
    if lead_seconds <= 0:
        return None
    if lead_seconds <= cfg.near_window:
        return cfg.near_interval
    if lead_seconds <= cfg.far_window:
        return cfg.far_interval
    return None


def soonest_lead(events: Iterable[Mapping[str, Any]], now_epoch: float, cfg: Config) -> float | None:
    """Seconds to the soonest not-started game inside the far window; None if there is none."""
    best: float | None = None
    for event in events:
        start = _parse_epoch(event.get("commence_time"))
        if start is None:
            continue
        lead = start - now_epoch
        if wanted_interval(lead, cfg) is not None and (best is None or lead < best):
            best = lead
    return best


def is_due(events: Iterable[Mapping[str, Any]], now_epoch: float, last_pass_epoch: float | None, cfg: Config) -> tuple[bool, str]:
    """Due when ANY not-started game's ladder interval has elapsed since the sport's last pass. Independent of
    whether an earlier game of the sport is live."""
    best: float | None = None
    soonest_lead: float | None = None
    for event in events:
        start = _parse_epoch(event.get("commence_time"))
        if start is None:
            continue
        interval = wanted_interval(start - now_epoch, cfg)
        if interval is None:
            continue
        if best is None or interval < best:
            best = interval
            soonest_lead = start - now_epoch
    if best is None:
        return False, "no_game_in_window"
    since = None if not last_pass_epoch else now_epoch - last_pass_epoch
    # 20 s slack so a 300 s tick that lands 295 s after the last pass still counts.
    if since is None or since >= best - 20.0:
        return True, f"interval={int(best)} lead={int(soonest_lead or 0)} since={'never' if since is None else int(since)}"
    return False, f"waiting interval={int(best)} since={int(since)}"


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------

def flatten_event(event_obj: Mapping[str, Any], snapshot_ts: str) -> list[dict[str, Any]]:
    """The API's event object -> one flat row per outcome (same columns as the props snapshot)."""
    out: list[dict[str, Any]] = []
    home = str(event_obj.get("home_team") or "").strip()
    away = str(event_obj.get("away_team") or "").strip()
    for book in event_obj.get("bookmakers") or []:
        for market in book.get("markets") or []:
            last_update = market.get("last_update") or book.get("last_update")
            for outcome in market.get("outcomes") or []:
                out.append({
                    "snapshot_ts": snapshot_ts,
                    "event_id": event_obj.get("id"),
                    "commence_time": event_obj.get("commence_time"),
                    "bookmaker": book.get("key"),
                    "bookmaker_title": book.get("title"),
                    "market": market.get("key"),
                    "outcome_name": str(outcome.get("name") or "").strip(),
                    "player_name": None,
                    "point": outcome.get("point"),
                    "price": outcome.get("price"),
                    "last_update": last_update,
                    "home_team": home,
                    "away_team": away,
                })
    return out


def _selection(row: Mapping[str, Any]) -> str:
    outcome = str(row.get("outcome_name") or "").strip()
    lowered = outcome.lower()
    if lowered.startswith("over"):
        return "over"
    if lowered.startswith("under"):
        return "under"
    if lowered == "draw":
        return "draw"
    if outcome and outcome == str(row.get("home_team") or "").strip():
        return "home"
    if outcome and outcome == str(row.get("away_team") or "").strip():
        return "away"
    return outcome


def quote_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Flat rows -> the shared book-quote shape. Each price carries the BOOK's update time as `snapshot_ts`."""
    from syndicate.features.shared.market_segments import full_game_market_keys

    canon = full_game_market_keys()
    out = []
    for row in rows:
        key = str(row.get("market") or "")
        segment, market = canon.get(key, ("full", key))
        out.append({
            "kind": "game",
            "event_id": row.get("event_id"),
            "commence_time": row.get("commence_time"),
            "home_team": row.get("home_team"),
            "away_team": row.get("away_team"),
            "bookmaker": row.get("bookmaker"),
            "market": market,
            "segment": segment,
            "selection": _selection(row),
            "player_name": None,
            "line": row.get("point"),
            "price": row.get("price"),
            "snapshot_ts": row.get("last_update") or row.get("snapshot_ts"),
        })
    return out


def merge_game_lines(existing: Any, fresh: Any, markets: tuple[str, ...] = LINE_MARKETS) -> Any:
    """The day's snapshot with the fetched games' FULL-GAME LINE rows replaced by `fresh`.

    Props, quarter/half and alternate rows, and every game NOT fetched, are kept byte-for-byte, so an old prop keeps
    its old `snapshot_ts` / `last_update`. A game that came back with no rows keeps its old lines."""
    import pandas as pd

    if existing is None or existing.empty or "event_id" not in existing.columns:
        return fresh
    if fresh is None or fresh.empty or "event_id" not in fresh.columns:
        return existing
    fetched = set(fresh["event_id"].astype(str))
    market = existing["market"].astype(str) if "market" in existing.columns else pd.Series("", index=existing.index)
    replaced = existing["event_id"].astype(str).isin(fetched) & market.isin(set(markets))
    return pd.concat([existing[~replaced], fresh], ignore_index=True, sort=False)


# ---------------------------------------------------------------------------
# Spend ledger, balance, cap
# ---------------------------------------------------------------------------

def _state_dir() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    path = data_root() / "pregame_lines_pass"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def central_date(epoch: float) -> str:
    from syndicate.features.shared.timezone import central_datetime_from_epoch

    return central_datetime_from_epoch(epoch).date().isoformat()


@dataclass
class Ledger:
    path: Path
    data: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def open(now_epoch: float, state_dir: Path | None = None) -> "Ledger":
        base = state_dir or _state_dir()
        path = base / f"ledger_{central_date(now_epoch)}.json"
        return Ledger(path, _read_json(path))

    @property
    def spent(self) -> float:
        return float(self.data.get("credits") or 0.0)

    def last_pass(self, sport: str) -> float | None:
        value = (self.data.get("last_pass") or {}).get(sport)
        return float(value) if value else None

    def record(self, sport: str, credits: float, now_epoch: float) -> None:
        self.data["credits"] = self.spent + float(credits)
        self.data["calls"] = int(self.data.get("calls") or 0) + 1
        by = self.data.setdefault("by_sport", {})
        by[sport] = float(by.get(sport) or 0.0) + float(credits)
        self.data.setdefault("last_pass", {})[sport] = now_epoch
        _write_json(self.path, self.data)

    def stamp_pass(self, sport: str, now_epoch: float) -> None:
        self.data.setdefault("last_pass", {})[sport] = now_epoch
        _write_json(self.path, self.data)


def game_line_request(sport: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The books/regions the sport's FULL game-line pull asks for, resolved through the SAME helpers it calls.

    Books left out of a pass would keep their old (90-minute) quotes beside 5-minute-old ones, and the relative-lag
    stale rule (`book_grid._STALE_BEST_LAG_SECONDS`, 900 s) and the consensus guard would then drop them. So no list
    of our own: per sport, the pull's own call.
      nba     per-event call, `prop_bookmakers("nba")` (10 books incl. Fanatics and Pinnacle)
      wnba    `wnba_regions("us")`
      nfl     `sport_game_line_regions("nfl", ODDS_API_REGION)`
      ncaaf   `game_line_regions(ODDS_API_REGION)`
      mlb     `game_line_regions("us")`
      soccer  `sport_game_line_regions("soccer", ODDS_API_REGION)`
      nhl, ncaab, wncaab   plain `us`
    Returns `{"bookmakers": ...}` or `{"regions": ...}`."""
    from syndicate.features.shared import odds_regions as orr

    environ = os.environ if env is None else env
    region = str(environ.get("ODDS_API_REGION") or "us").strip() or "us"
    key = str(sport or "").strip().lower()
    if key == "nba":
        books = orr.prop_bookmakers("nba", env=dict(environ))
        if books:
            return {"bookmakers": books}
        return {"regions": "us"}
    if key == "wnba":
        return {"regions": orr.wnba_regions("us", env=dict(environ))}
    if key == "nfl":
        return {"regions": orr.sport_game_line_regions("nfl", region, env=dict(environ))}
    if key == "ncaaf":
        return {"regions": orr.game_line_regions(region, env=dict(environ))}
    if key == "mlb":
        return {"regions": orr.game_line_regions("us", env=dict(environ))}
    if key == "soccer":
        return {"regions": orr.sport_game_line_regions("soccer", region, env=dict(environ))}
    return {"regions": "us"}


def estimated_call_cost(request: Mapping[str, str] | str | None, regions: str = "us") -> int:
    """3 markets x units. A `bookmakers` list bills one unit per 10 books; `regions` one per region.
    (A bare bookmakers string or None is accepted for older callers.)"""
    if isinstance(request, str) or request is None:
        request = {"bookmakers": request} if request else {"regions": regions}
    if request.get("bookmakers"):
        books = [b for b in str(request["bookmakers"]).split(",") if b.strip()]
        units = max(1, math.ceil(len(books) / 10))
    else:
        units = max(1, len([r for r in str(request.get("regions") or "us").split(",") if r.strip()]))
    return len(LINE_MARKETS) * units


def _header_number(headers: Mapping[str, Any], name: str) -> float | None:
    for key, value in headers.items():
        if str(key).lower() == name:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
    return None


HttpGet = Callable[[str, Mapping[str, Any]], tuple[Any, Mapping[str, Any]]]


def default_http_get(url: str, params: Mapping[str, Any]) -> tuple[Any, Mapping[str, Any]]:
    import requests

    response = requests.get(url, params=dict(params), headers={"Accept": "application/json", "User-Agent": USER_AGENT}, timeout=30)
    try:
        from syndicate.features.shared.oddsapi_quota import record_oddsapi_quota

        record_oddsapi_quota(response.headers, sport=None, endpoint=response.url, job="pregame_lines_pass")
    except Exception:
        pass
    response.raise_for_status()
    return response.json(), response.headers


def read_balance(api_key: str, http_get: HttpGet) -> float | None:
    """`x-requests-remaining` from the FREE /sports call. None = unreadable."""
    try:
        _, headers = http_get(f"{API_BASE}/sports", {"apiKey": api_key})
    except Exception as exc:  # status only: an HTTPError's text carries the key
        print(f"PREGAME_LINES_BALANCE_FAILED {type(exc).__name__}", flush=True)
        return None
    return _header_number(headers, "x-requests-remaining")


# ---------------------------------------------------------------------------
# The tick
# ---------------------------------------------------------------------------

def _nba_snapshot_path(event_date: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "nba_source" / "data" / "raw" / f"odds_nba_player_props_{event_date}.csv"


def _merge_nba_snapshot(rows: list[dict[str, Any]], event_date: str) -> str:
    import pandas as pd

    path = _nba_snapshot_path(event_date)
    if not path.exists():
        return "no_snapshot"
    try:
        before = path.stat().st_mtime_ns
        existing = pd.read_csv(path)
        merged = merge_game_lines(existing, pd.DataFrame(rows))
        if path.stat().st_mtime_ns != before:
            return "skipped_file_changed"  # a full pull wrote meanwhile: do not clobber its props
        from syndicate.features.shared.atomic_artifact_write import atomic_write_csv

        atomic_write_csv(path, merged)
        return "merged"
    except Exception as exc:
        return f"failed_{type(exc).__name__}"


_EVENTS_CACHE: dict[str, tuple[float, list[Any]]] = {}
EVENTS_TTL_SECONDS = 600.0


def _sport_events(api_key: str, sport_keys: Iterable[str], http_get: HttpGet, now: float = 0.0, ttl: float = EVENTS_TTL_SECONDS) -> list[dict[str, Any]]:
    """Not-started games from the FREE /events call (0 credits), cached `ttl` seconds per sport key."""
    out: list[dict[str, Any]] = []
    for key in sport_keys:
        cached = _EVENTS_CACHE.get(key)
        if cached is not None and ttl > 0 and now - cached[0] < ttl:
            events = cached[1]
        else:
            try:
                events, _ = http_get(f"{API_BASE}/sports/{key}/events", {"apiKey": api_key})
            except Exception as exc:
                print(f"PREGAME_LINES_EVENTS_FAILED sport_key={key} {type(exc).__name__}", flush=True)
                continue
            _EVENTS_CACHE[key] = (now, events if isinstance(events, list) else [])
        for event in events if isinstance(events, list) else []:
            if isinstance(event, dict):
                out.append({**event, "_sport_key": key})
    return out


def run_tick(
    *,
    api_key: str,
    now_epoch: float | None = None,
    cfg: Config | None = None,
    http_get: HttpGet | None = None,
    append_quotes: Callable[..., Any] | None = None,
    state_dir: Path | None = None,
    merge_nba: Callable[[list[dict[str, Any]], str], str] | None = None,
    env: Mapping[str, str] | None = None,
    events_ttl: float = EVENTS_TTL_SECONDS,
) -> dict[str, Any]:
    """One pass over every enabled sport. Returns a summary; never raises."""
    summary: dict[str, Any] = {"ran": [], "skipped": {}, "credits": 0.0}
    if not enabled(env):
        summary["skipped"]["_all"] = "off"
        return summary
    if not api_key:
        summary["skipped"]["_all"] = "no_key"
        return summary
    try:
        now = float(now_epoch if now_epoch is not None else time.time())
        cfg = cfg or Config.from_env(env)
        http_get = http_get or default_http_get
        if append_quotes is None:
            from syndicate.features.shared.odds_book_quotes import append_book_quotes as append_quotes  # type: ignore
        ledger = Ledger.open(now, state_dir)

        plan: list[tuple[str, tuple[str, ...]]] = [(s, SPORT_KEYS[s]) for s in cfg.sports]
        if cfg.soccer:
            plan.append(("soccer", SOCCER_KEYS))

        due: list[tuple[str, tuple[str, ...], list[dict[str, Any]], str]] = []
        for sport, keys in plan:
            events = _sport_events(api_key, keys, http_get, now, events_ttl)
            ok, why = is_due(events, now, ledger.last_pass(sport), cfg)
            if ok:
                due.append((sport, keys, events, why))
            else:
                summary["skipped"][sport] = why
        if not due:
            return summary
        # Soonest game first, so whatever the cap leaves goes to the games about to start.
        due.sort(key=lambda item: soonest_lead(item[2], now, cfg) or 1e12)

        remaining = read_balance(api_key, http_get)
        if remaining is None or remaining < cfg.min_remaining:
            reason = "balance_unreadable" if remaining is None else f"balance_low remaining={int(remaining)} floor={int(cfg.min_remaining)}"
            print(f"PREGAME_LINES_PASS_REFUSED reason={reason}", flush=True)
            for sport, *_ in due:
                summary["skipped"][sport] = reason
            return summary

        for sport, keys, events, why in due:
            request = game_line_request(sport, env)
            wanted_keys = sorted({str(e.get("_sport_key")) for e in events if wanted_interval((_parse_epoch(e.get("commence_time")) or 0) - now, cfg)})
            for key in wanted_keys:
                cost_est = estimated_call_cost(request)
                lead = soonest_lead(events, now, cfg)
                if ledger.spent + cost_est > cfg.daily_cap * cfg.soft_fraction and not (lead is not None and lead <= cfg.near_window):
                    if ledger.spent + cost_est <= cfg.daily_cap:
                        print(f"PREGAME_LINES_SOFT_CAP sport={sport} day_spent={int(ledger.spent)} cap={int(cfg.daily_cap)} lead={int(lead or 0)} -- near-window games only", flush=True)
                        summary["skipped"][sport] = "soft_cap_near_only"
                        break
                if ledger.spent + cost_est > cfg.daily_cap:
                    print(f"PREGAME_LINES_CAP sport={sport} day_spent={int(ledger.spent)} cap={int(cfg.daily_cap)} next_cost={cost_est}", flush=True)
                    summary["skipped"][sport] = "daily_cap"
                    break
                params: dict[str, Any] = {"apiKey": api_key, "markets": ",".join(LINE_MARKETS), "oddsFormat": "american"}
                params.update(request)
                try:
                    listed, headers = http_get(f"{API_BASE}/sports/{key}/odds", params)
                except Exception as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    print(f"PREGAME_LINES_PASS_FAILED sport={sport} sport_key={key} {type(exc).__name__} status={status}", flush=True)
                    summary["skipped"][sport] = "fetch_failed"
                    continue
                spent = _header_number(headers, "x-requests-last")
                spent = float(cost_est if spent is None else spent)
                left = _header_number(headers, "x-requests-remaining")
                ledger.record(sport, spent, now)
                summary["credits"] += spent
                stamp = datetime.fromtimestamp(now, tz=timezone.utc).isoformat()
                flat: list[dict[str, Any]] = []
                for event_obj in listed if isinstance(listed, list) else []:
                    if isinstance(event_obj, dict):
                        flat.extend(flatten_event(event_obj, stamp))
                by_date: dict[str, list[dict[str, Any]]] = {}
                for row in flat:
                    start = _parse_epoch(row.get("commence_time"))
                    by_date.setdefault(central_date(start if start is not None else now), []).append(row)
                merge_state = "n/a"
                for event_date, rows in sorted(by_date.items()):
                    append_quotes(sport=sport, date_str=event_date, rows=quote_rows(rows), captured_at=stamp)
                    if sport == "nba" and cfg.merge_nba_snapshot:
                        merge_state = (merge_nba or _merge_nba_snapshot)(rows, event_date)
                print(
                    f"PREGAME_LINES_PASS sport={sport} sport_key={key} {why} rows={len(flat)} credits={int(spent)} "
                    f"day_spent={int(ledger.spent)} cap={int(cfg.daily_cap)} remaining={'na' if left is None else int(left)} merge={merge_state}",
                    flush=True,
                )
            else:
                summary["ran"].append(sport)
    except Exception as exc:  # the pass must never take the worker tick down
        print(f"PREGAME_LINES_PASS_ERROR {type(exc).__name__}: {str(exc)[:160]}", flush=True)
        summary["skipped"]["_error"] = type(exc).__name__
    return summary


# ---------------------------------------------------------------------------
# Worker loop (its own thread, its own clock, like the in-play capture loop)
# ---------------------------------------------------------------------------

LOOP_TICK_SECONDS = 60.0
_LOOP_STARTED = False


def start_pregame_lines_pass_loop(env: Mapping[str, str] | None = None) -> bool:
    """Start the daemon loop once. False (and NO thread, NO request) while the switch is off."""
    global _LOOP_STARTED
    if not enabled(env) or _LOOP_STARTED:
        return False
    import threading

    def _loop() -> None:
        while True:
            try:
                if enabled():
                    run_tick(api_key=str(os.environ.get("ODDS_API_KEY") or "").strip())
            except Exception as exc:  # noqa: BLE001
                print(f"PREGAME_LINES_PASS_LOOP_ERROR {type(exc).__name__}", flush=True)
            time.sleep(LOOP_TICK_SECONDS)

    threading.Thread(target=_loop, name="pregame-lines-pass", daemon=True).start()
    _LOOP_STARTED = True
    print("[pregame_lines_pass] LOOP_STARTED", flush=True)
    return True
