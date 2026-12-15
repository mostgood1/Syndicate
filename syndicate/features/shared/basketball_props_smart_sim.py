from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
import importlib
import inspect
import json
import math
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from syndicate.features.shared.memory_observability import log_list_memory
from syndicate.features.shared.memory_observability import log_runtime_memory
from syndicate.features.shared.source_roots import repo_root_from


_SMARTSIM_WORKER_STATE: dict[str, object] | None = None
_QUARTERS_CALIBRATION_CACHE_LOCAL: dict[str, dict[str, Any] | None] = {}
_DEFAULT_BLEND_WEIGHTS_CACHE_LOCAL: dict[str, tuple[float, float]] = {}
_TOTALS_CALIBRATION_INDEX_LOCAL: dict[str, list[tuple[object, Path]]] = {}
_TOTALS_CALIBRATION_CACHE_LOCAL: dict[tuple[str, str], dict[str, Any] | None] = {}
_TEAM_ADVANCED_STATS_CACHE_LOCAL: dict[tuple[str, int, str, bool], object] = {}
_PREGAME_EXPECTED_MINUTES_CACHE_LOCAL: dict[tuple[str, str, bool], object] = {}
_MARKET_PLAYER_NAMES_CACHE_LOCAL: dict[tuple[str, str], dict[tuple[str, str], set[str]]] = {}
_ADVANCED_STATS_BUILDER_MODULE_CACHE_LOCAL: dict[tuple[str, str], tuple[Any, Any]] = {}

# --- Pre-simulation market anchoring (pricing plane v1, step 2 / P3) -------------
#
# The quarter model's team means are blended TOWARD the market before a single
# sample is drawn: total -> 0.7*market + 0.3*model, margin -> 0.95*(-spread) +
# 0.05*model (vendor `quarters.py` defaults; the wrapper's local port below is
# what production actually executes, see `_simulate_quarters_local`). With that
# on, any downstream spread/total "edge" measured against the same market is
# noise by construction. This flag makes the mechanism explicit and removable:
#
#   SYNDICATE_BASKETBALL_SIM_MARKET_ANCHOR = on                 (default; bit-identical to before)
#                                          | off                (no pre-sim blend at all)
#                                          | weights:<tw>,<mw>  (explicit total/margin weights)
#
# Whatever the state, the raw model means are recorded in
# `QuarterSummaryLocal.market_anchor` and written to the smart_sim artifact so a
# row can be de-anchored post hoc. An unparseable value falls back to `on` and
# says so on stdout (the conservative branch is the one production already runs).
_MARKET_ANCHOR_ENV_LOCAL = "SYNDICATE_BASKETBALL_SIM_MARKET_ANCHOR"
_MARKET_ANCHOR_STATES_LOCAL = ("on", "off", "weights")


@dataclass(frozen=True)
class MarketAnchorPolicyLocal:
    state: str = "on"
    total_w: float | None = None
    margin_w: float | None = None
    raw: str | None = None

    @property
    def enabled(self) -> bool:
        return self.state != "off"


def _market_anchor_policy_local(raw: str | None = None) -> MarketAnchorPolicyLocal:
    """Parse the anchor flag. `raw=None` reads the environment."""
    text = raw if raw is not None else os.environ.get(_MARKET_ANCHOR_ENV_LOCAL)
    text_s = str(text or "").strip()
    lowered = text_s.lower()
    if not lowered or lowered == "on":
        return MarketAnchorPolicyLocal(state="on", raw=text_s or None)
    if lowered == "off":
        return MarketAnchorPolicyLocal(state="off", raw=text_s)
    if lowered.startswith("weights:"):
        body = text_s.split(":", 1)[1]
        parts = [part.strip() for part in body.split(",")]
        try:
            if len(parts) != 2:
                raise ValueError("expected exactly two weights")
            total_w = _clamp01_local(float(parts[0]))
            margin_w = _clamp01_local(float(parts[1]))
        except Exception as exc:
            print(
                f"[market_anchor] {_MARKET_ANCHOR_ENV_LOCAL}={text_s!r} is malformed ({exc}); falling back to 'on'",
                flush=True,
            )
            return MarketAnchorPolicyLocal(state="on", raw=text_s)
        return MarketAnchorPolicyLocal(state="weights", total_w=float(total_w), margin_w=float(margin_w), raw=text_s)
    print(
        f"[market_anchor] {_MARKET_ANCHOR_ENV_LOCAL}={text_s!r} is not one of {_MARKET_ANCHOR_STATES_LOCAL}; falling back to 'on'",
        flush=True,
    )
    return MarketAnchorPolicyLocal(state="on", raw=text_s)


def _apply_market_anchor_local(
    *,
    home_mu: float,
    away_mu: float,
    market_total: float | None,
    market_home_spread: float | None,
    w_total: float,
    w_margin: float,
    min_team_pts: float,
) -> tuple[float, float]:
    """The pre-sim market blend, verbatim from the pre-flag `_simulate_quarters_local`.

    Kept as its own function so a test can assert it is NEVER REACHED under
    `off` (reachability, not just output). Do not restructure the arithmetic:
    the `on` state is required to stay bit-identical to the pre-flag code.
    """
    if market_total is not None:
        market_total_f = float(market_total)
        cur_total_mu = home_mu + away_mu
        blend_total = w_total * market_total_f + (1.0 - w_total) * cur_total_mu
        scale = blend_total / max(1e-6, cur_total_mu)
        home_mu *= scale
        away_mu *= scale
    cur_total_mu = home_mu + away_mu
    margin_mu = home_mu - away_mu
    if market_home_spread is not None:
        market_spread = float(market_home_spread)
        target_margin_mu = w_margin * (-market_spread) + (1.0 - w_margin) * margin_mu
        home_mu = 0.5 * (cur_total_mu + target_margin_mu)
        away_mu = 0.5 * (cur_total_mu - target_margin_mu)
        min_team_pts = float(min_team_pts)
        if home_mu < min_team_pts:
            home_mu = min_team_pts
            away_mu = cur_total_mu - home_mu
        if away_mu < min_team_pts:
            away_mu = min_team_pts
            home_mu = cur_total_mu - away_mu
    return home_mu, away_mu


def _json_default_local(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, set):
        return sorted(value)
    value_type = type(value)
    module_name = str(getattr(value_type, "__module__", ""))
    if module_name.startswith("numpy"):
        item_method = getattr(value, "item", None)
        if callable(item_method):
            try:
                return item_method()
            except Exception:
                pass
        tolist_method = getattr(value, "tolist", None)
        if callable(tolist_method):
            try:
                return tolist_method()
            except Exception:
                pass
    if hasattr(value, "__dict__"):
        try:
            return dict(value.__dict__)
        except Exception:
            pass
    return str(value)


def _json_dumps_safe_local(data: Any) -> str:
    return json.dumps(data, indent=2, default=_json_default_local)


def _smart_sim_file_has_players_local(path: Path) -> bool:
    try:
        if not path.exists() or (not path.is_file()) or path.stat().st_size <= 0:
            return False
        payload = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        if not isinstance(payload, dict):
            return False
        players = payload.get("players") if isinstance(payload.get("players"), dict) else {}
        home_rows = players.get("home") if isinstance(players.get("home"), list) else []
        away_rows = players.get("away") if isinstance(players.get("away"), list) else []
        return (len(home_rows) + len(away_rows)) > 0
    except Exception:
        return False

_NBA_TEAM_ALIASES_LOCAL = {
    "la lakers": "Los Angeles Lakers",
    "l.a. lakers": "Los Angeles Lakers",
    "lakers": "Los Angeles Lakers",
    "warriors": "Golden State Warriors",
    "clippers": "Los Angeles Clippers",
    "la clippers": "Los Angeles Clippers",
    "l.a. clippers": "Los Angeles Clippers",
    "boston": "Boston Celtics",
    "celtics": "Boston Celtics",
    "atl": "Atlanta Hawks",
    "bos": "Boston Celtics",
    "bkn": "Brooklyn Nets",
    "cha": "Charlotte Hornets",
    "chi": "Chicago Bulls",
    "cle": "Cleveland Cavaliers",
    "dal": "Dallas Mavericks",
    "den": "Denver Nuggets",
    "det": "Detroit Pistons",
    "gsw": "Golden State Warriors",
    "hou": "Houston Rockets",
    "ind": "Indiana Pacers",
    "lac": "Los Angeles Clippers",
    "lal": "Los Angeles Lakers",
    "mem": "Memphis Grizzlies",
    "mia": "Miami Heat",
    "mil": "Milwaukee Bucks",
    "min": "Minnesota Timberwolves",
    "nop": "New Orleans Pelicans",
    "no": "New Orleans Pelicans",
    "nyk": "New York Knicks",
    "okc": "Oklahoma City Thunder",
    "orl": "Orlando Magic",
    "phi": "Philadelphia 76ers",
    "phx": "Phoenix Suns",
    "por": "Portland Trail Blazers",
    "sac": "Sacramento Kings",
    "sas": "San Antonio Spurs",
    "sa": "San Antonio Spurs",
    "tor": "Toronto Raptors",
    "uta": "Utah Jazz",
    "utah": "Utah Jazz",
    "was": "Washington Wizards",
}
_WNBA_TEAM_ALIASES_LOCAL = {
    "atlanta": "Atlanta Dream",
    "dream": "Atlanta Dream",
    "sky": "Chicago Sky",
    "conn": "Connecticut Sun",
    "con": "Connecticut Sun",
    "connecticut": "Connecticut Sun",
    "sun": "Connecticut Sun",
    "dallas": "Dallas Wings",
    "wings": "Dallas Wings",
    "gs": "Golden State Valkyries",
    "gsv": "Golden State Valkyries",
    "golden state": "Golden State Valkyries",
    "valkyries": "Golden State Valkyries",
    "indiana": "Indiana Fever",
    "fever": "Indiana Fever",
    "las": "Los Angeles Sparks",
    "la": "Los Angeles Sparks",
    "los angeles": "Los Angeles Sparks",
    "sparks": "Los Angeles Sparks",
    "lv": "Las Vegas Aces",
    "lva": "Las Vegas Aces",
    "las vegas": "Las Vegas Aces",
    "aces": "Las Vegas Aces",
    "minnesota": "Minnesota Lynx",
    "lynx": "Minnesota Lynx",
    "ny": "New York Liberty",
    "nyl": "New York Liberty",
    "new york": "New York Liberty",
    "liberty": "New York Liberty",
    "pho": "Phoenix Mercury",
    "phoenix": "Phoenix Mercury",
    "mercury": "Phoenix Mercury",
    "sea": "Seattle Storm",
    "seattle": "Seattle Storm",
    "storm": "Seattle Storm",
    "fire": "Portland Fire",
    "tempo": "Toronto Tempo",
    "wsh": "Washington Mystics",
    "washington": "Washington Mystics",
    "mystics": "Washington Mystics",
}
_TEAM_ALIASES_LOCAL = {**_NBA_TEAM_ALIASES_LOCAL, **_WNBA_TEAM_ALIASES_LOCAL}
_NAME_TO_TRI_LOCAL = {
    "Atlanta Hawks": "ATL",
    "Boston Celtics": "BOS",
    "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI",
    "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL",
    "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW",
    "Houston Rockets": "HOU",
    "Indiana Pacers": "IND",
    "Los Angeles Clippers": "LAC",
    "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC",
    "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA",
    "Washington Wizards": "WAS",
    "Atlanta Dream": "ATL",
    "Chicago Sky": "CHI",
    "Connecticut Sun": "CON",
    "Dallas Wings": "DAL",
    "Golden State Valkyries": "GSV",
    "Indiana Fever": "IND",
    "Las Vegas Aces": "LVA",
    "Los Angeles Sparks": "LAS",
    "Minnesota Lynx": "MIN",
    "New York Liberty": "NYL",
    "Phoenix Mercury": "PHX",
    "Portland Fire": "POR",
    "Seattle Storm": "SEA",
    "Toronto Tempo": "TOR",
    "Washington Mystics": "WSH",
}
_CANONICAL_BY_LOWER_LOCAL = {value.lower(): value for value in _NAME_TO_TRI_LOCAL}


@dataclass(frozen=True)
class LeagueConfigBridgeLocal:
    code: str
    name: str
    season_start_month: int
    regulation_team_minutes: float
    quarter_minutes: float
    baseline_pace: float
    baseline_off_rating: float
    baseline_def_rating: float
    spread_winprob_sigma: float
    min_event_possessions: float
    min_team_points: float


_NBA_LEAGUE_LOCAL = LeagueConfigBridgeLocal(
    code="nba",
    name="NBA",
    season_start_month=10,
    regulation_team_minutes=240.0,
    quarter_minutes=12.0,
    baseline_pace=100.0,
    baseline_off_rating=110.6,
    baseline_def_rating=110.6,
    spread_winprob_sigma=12.0,
    min_event_possessions=84.0,
    min_team_points=70.0,
)
_WNBA_LEAGUE_LOCAL = LeagueConfigBridgeLocal(
    code="wnba",
    name="WNBA",
    season_start_month=5,
    regulation_team_minutes=200.0,
    quarter_minutes=10.0,
    baseline_pace=79.5,
    baseline_off_rating=101.5,
    baseline_def_rating=101.5,
    spread_winprob_sigma=9.75,
    min_event_possessions=67.5,
    min_team_points=55.0,
)


def _normalize_team_local(name: object) -> str:
    raw = str(name or "").strip()
    key = raw.lower()
    if key in _TEAM_ALIASES_LOCAL:
        return _TEAM_ALIASES_LOCAL[key]
    if key in _CANONICAL_BY_LOWER_LOCAL:
        return _CANONICAL_BY_LOWER_LOCAL[key]
    return raw


def _league_for_code_local(league_code: str | None):
    return _WNBA_LEAGUE_LOCAL if str(league_code or "").strip().lower() == "wnba" else _NBA_LEAGUE_LOCAL


def _league_code_from_source_root_local(source_root: Path) -> str:
    return "wnba" if "wnba" in str(source_root).lower() else "nba"


def _tri_to_espn_local(tri: str, *, league_code: str) -> str:
    value = str(tri or "").strip().upper()
    if str(league_code or "nba").strip().lower() == "wnba":
        return {
            "GSV": "GS",
            "LVA": "LV",
            "LAS": "LA",
            "NYL": "NY",
        }.get(value, value)
    return {
        "GSW": "GS",
        "NOP": "NO",
        "NYK": "NY",
        "UTA": "UTAH",
        "WAS": "WSH",
        "SAS": "SA",
        "PHX": "PHO",
    }.get(value, value)


def _espn_to_tri_local(abbr: str, *, league_code: str) -> str:
    value = str(abbr or "").strip().upper()
    if str(league_code or "nba").strip().lower() == "wnba":
        return {
            "GS": "GSV",
            "LV": "LVA",
            "LA": "LAS",
            "NY": "NYL",
        }.get(value, value)
    return {
        "GS": "GSW",
        "NO": "NOP",
        "NY": "NYK",
        "UTAH": "UTA",
        "WSH": "WAS",
        "SA": "SAS",
        "PHO": "PHX",
    }.get(value, value)


def _espn_sport_path_local(*, league_code: str) -> str:
    return "sports/basketball/wnba" if str(league_code or "nba").strip().lower() == "wnba" else "sports/basketball/nba"


def _espn_cache_dir_local(*, processed_root: Path, league_code: str) -> Path:
    cache_dir = processed_root / "_espn_cache" / (str(league_code or "nba").strip().lower() or "nba")
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def _read_json_local(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _write_json_local(path: Path, data: dict[str, Any]) -> None:
    try:
        path.write_text(json.dumps(data), encoding="utf-8")
    except Exception:
        return


def _http_get_json_local(url: str, *, timeout: int = 18) -> dict[str, Any]:
    try:
        import requests

        # `site.web.api.espn.com` is ESPN's undocumented site API. A custom
        # UA ("syndicate/1.0") worked fine from a residential dev IP but is
        # exactly the shape (bot-like UA + datacenter/cloud egress IP) public
        # media APIs commonly soft-block: request "succeeds" at the transport
        # level and comes back empty rather than erroring, which is
        # indistinguishable from "no games that day" downstream. Measured in
        # production: boxscores_history.csv's own bootstrap kept "succeeding"
        # (fresh mtime) while its data stayed frozen for weeks -- consistent
        # with every ESPN call from Render's egress IP coming back empty. A
        # real browser UA is the standard, low-risk mitigation for this exact
        # failure shape.
        response = requests.get(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                ),
            },
            timeout=int(timeout),
        )
        if not response.ok:
            return {}
        payload = response.json()
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _espn_scoreboard_local(*, processed_root: Path, date_str: str, league_code: str, force: bool = False) -> dict[str, Any]:
    ymd = str(date_str or "").replace("-", "")
    if not ymd:
        return {}
    cache_path = _espn_cache_dir_local(processed_root=processed_root, league_code=league_code) / f"scoreboard_{ymd}.json"
    if (not force) and cache_path.exists():
        cached = _read_json_local(cache_path)
        if cached:
            return cached
    url = f"https://site.web.api.espn.com/apis/site/v2/{_espn_sport_path_local(league_code=league_code)}/scoreboard?dates={ymd}"
    payload = _http_get_json_local(url, timeout=18)
    if payload:
        _write_json_local(cache_path, payload)
    return payload


def _espn_summary_local(*, processed_root: Path, event_id: str, league_code: str, force: bool = False) -> dict[str, Any]:
    event_key = str(event_id or "").strip()
    if not event_key:
        return {}
    cache_path = _espn_cache_dir_local(processed_root=processed_root, league_code=league_code) / f"summary_{event_key}.json"
    if (not force) and cache_path.exists():
        cached = _read_json_local(cache_path)
        if cached:
            return cached
    url = f"https://site.web.api.espn.com/apis/site/v2/{_espn_sport_path_local(league_code=league_code)}/summary?event={event_key}"
    payload = _http_get_json_local(url, timeout=18)
    if payload:
        _write_json_local(cache_path, payload)
    return payload


def _espn_event_id_for_matchup_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str, league_code: str, force_scoreboard: bool = False) -> str | None:
    scoreboard = _espn_scoreboard_local(processed_root=processed_root, date_str=date_str, league_code=league_code, force=bool(force_scoreboard))
    events = scoreboard.get("events") if isinstance(scoreboard, dict) else None
    if not isinstance(events, list):
        return None
    home_code = _tri_to_espn_local(home_tri, league_code=league_code)
    away_code = _tri_to_espn_local(away_tri, league_code=league_code)
    for event in events:
        try:
            competitions = (event or {}).get("competitions") or []
            if not competitions:
                continue
            matchup = competitions[0] or {}
            competitors = matchup.get("competitors") or []
            if len(competitors) < 2:
                continue
            home_team = next((item for item in competitors if str((item or {}).get("homeAway") or "") == "home"), None)
            away_team = next((item for item in competitors if str((item or {}).get("homeAway") or "") == "away"), None)
            if not home_team or not away_team:
                continue
            home_abbr = str(((home_team.get("team") or {}).get("abbreviation")) or "").strip().upper()
            away_abbr = str(((away_team.get("team") or {}).get("abbreviation")) or "").strip().upper()
            if home_abbr == home_code and away_abbr == away_code:
                event_id = str((event or {}).get("id") or "").strip()
                return event_id or None
        except Exception:
            continue
    return None


def _team_last_game_dates_local(games_df):
    import pandas as pd

    df = games_df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    df = df.dropna(subset=["date"]).sort_values("date")
    last_dates: dict[str, datetime] = {}
    for _, row in df.iterrows():
        game_date = row["date"]
        last_dates[str(row.get("home_team") or "")] = game_date
        last_dates[str(row.get("visitor_team") or "")] = game_date
    return last_dates


def _compute_rest_for_matchups_local(matchups_df, history_games_df):
    import pandas as pd

    out = matchups_df.copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.normalize()
    last_dates = _team_last_game_dates_local(history_games_df)
    home_rest: list[int | None] = []
    away_rest: list[int | None] = []
    home_b2b: list[int | None] = []
    away_b2b: list[int | None] = []
    for _, row in out.iterrows():
        game_date = row["date"]
        home_team = str(row.get("home_team") or "")
        away_team = str(row.get("visitor_team") or "")
        home_last = last_dates.get(home_team)
        away_last = last_dates.get(away_team)
        home_days = (game_date - home_last).days if home_last is not None and pd.notna(game_date) else None
        away_days = (game_date - away_last).days if away_last is not None and pd.notna(game_date) else None
        home_rest.append(home_days)
        away_rest.append(away_days)
        home_b2b.append(1 if home_days == 1 else 0 if home_days is not None else None)
        away_b2b.append(1 if away_days == 1 else 0 if away_days is not None else None)
    out["home_rest_days"] = home_rest
    out["visitor_rest_days"] = away_rest
    out["home_b2b"] = home_b2b
    out["visitor_b2b"] = away_b2b
    return out


@dataclass
class TeamContextLocal:
    team: str
    pace: float
    off_rating: float
    def_rating: float
    injuries_out: int = 0
    back_to_back: bool = False
    rest_days: int | None = None
    games_last_3d: int | None = None
    # True when off_rating is DERIVED from the game model's predicted points
    # (`_rating_from_mu` in the job builder), which already price the opponent.
    off_rating_from_points: bool = False


@dataclass
class GameInputsLocal:
    date: str
    home: TeamContextLocal
    away: TeamContextLocal
    market_total: float | None = None
    market_home_spread: float | None = None
    blend_total_market_w: float | None = None
    blend_margin_market_w: float | None = None


@dataclass
class SmartSimConfigLocal:
    n_sims: int = 2000
    seed: int | None = None
    priors_days_back: int = 21
    roster_mode: str = "historical"
    use_pbp: bool = True
    event_cfg: object | None = None


@dataclass(frozen=True)
class EventSimConfigLocal:
    possessions_per_game: float = 98.0
    possessions_jitter: float = 0.06
    base_tov_per_poss: float = 0.125
    base_shooting_foul_per_fga: float = 0.095
    base_nonshooting_foul_per_poss: float = 0.05
    base_oreb_rate: float = 0.24
    base_steal_share_of_tov: float = 0.55
    base_block_rate_on_2pa: float = 0.05
    blowout_margin: int = 18
    blowout_q4_margin: int = 15
    garbage_time_pace_scale: float = 0.94
    garbage_time_eff_scale: float = 0.96
    bench_weight_boost: float = 1.35
    reconcile_points: bool = True
    reconcile_max_changes_per_quarter: int = 12
    record_events: bool = False


@dataclass
class QuarterResultLocal:
    q: int
    home_pts_mu: float
    home_pts_sigma: float
    away_pts_mu: float
    away_pts_sigma: float
    corr: float


@dataclass
class QuarterSummaryLocal:
    quarters: list[QuarterResultLocal]
    final_total_mu: float
    final_total_sigma: float
    final_margin_mu: float
    final_margin_sigma: float
    probs: dict[str, float]
    evs: dict[str, float]
    # Pre-sim market anchoring record (P3): state, weights, market inputs, and
    # the RAW model means captured before the blend, so the artifact preserves
    # the un-anchored model even when anchoring is on. None only for callers
    # that construct the summary by hand.
    market_anchor: dict[str, Any] | None = None


def _norm_name_key(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "(" in text:
        text = text.split("(", 1)[0]
    text = text.replace("-", " ")
    try:
        import unicodedata

        text = unicodedata.normalize("NFKD", text)
        text = text.encode("ascii", "ignore").decode("ascii")
    except Exception:
        pass
    text = re.sub(r"\s+", " ", text).strip().upper()
    for suffix in (" JR", " SR", " II", " III", " IV"):
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
    return text


def _resolve_smart_sim_roster_mode_local(*, date_str: str, roster_mode: str | None) -> str:
    mode = str(roster_mode or "historical").strip().lower() or "historical"
    if mode not in {"historical", "pregame", "pregame_safe", "pregame-safe", "safe_pregame", "no_boxscore", "no-boxscore"}:
        return mode
    if mode != "historical":
        return mode
    try:
        import pandas as pd

        target = pd.to_datetime(str(date_str).strip(), errors="coerce")
        today = pd.Timestamp.now().normalize()
        if target is not None and (not pd.isna(target)) and target.normalize() >= today:
            return "pregame"
    except Exception:
        pass
    return mode


def _truthy_mask(values):
    import pandas as pd

    text = values.astype(str).str.strip().str.lower()
    mask = text.isin({"1", "true", "t", "yes", "y", "on"})
    try:
        numeric = pd.to_numeric(values, errors="coerce")
        mask = mask | (numeric.fillna(0.0).astype(float) > 0.5)
    except Exception:
        pass
    return mask


def _build_smart_sim_config_local(*, n_sims: int, seed: int | None, use_pbp: bool, roster_mode: str) -> SmartSimConfigLocal:
    return SmartSimConfigLocal(
        n_sims=int(n_sims),
        seed=seed,
        use_pbp=bool(use_pbp),
        roster_mode=str(roster_mode or "historical"),
        event_cfg=EventSimConfigLocal(),
    )


NBA_ENGINE_CONFIG_FILE_LOCAL = "nba_engine_config.json"


def _nba_engine_config_local(*, processed_root: Path | None) -> dict[str, Any]:
    """NBA engine configuration file (lane basketball-scenario-calibration, Phase 2 production wiring, user decision
    2026-10-15: enable the FINAL Phase 2 config on a passing VALID read). File `nba_engine_config.json` on the NBA
    processed root, re-read per game; ABSENT, unreadable, `"enabled": false` or naming ANY unknown field = today's
    behaviour (a named, printed rejection -- never a partial apply). Shape:
        {"enabled": true,
         "event_sim_config": {<native EventSimConfig field>: value, ...},
         "league_params":    {<LeagueParams field>: value, ...}}
    JSON lists become tuples (e.g. foul_trouble_thresholds). Never raises."""
    try:
        if processed_root is None:
            return {}
        path = Path(processed_root) / NBA_ENGINE_CONFIG_FILE_LOCAL
        if not path.is_file():
            return {}
        body = path.read_bytes()
        raw = json.loads(body.decode("utf-8"))
        if not isinstance(raw, dict) or not bool(raw.get("enabled", True)):
            return {}
        import dataclasses as _dc
        import hashlib as _hl

        from syndicate.features.basketball_engine import engine as native_engine
        from syndicate.features.basketball_engine.league import LeagueParams

        ev = dict(raw.get("event_sim_config") or {})
        lp = dict(raw.get("league_params") or {})
        unknown = sorted(set(ev) - {f.name for f in _dc.fields(native_engine.EventSimConfig)}) +             sorted(set(lp) - {f.name for f in _dc.fields(LeagueParams)})
        if unknown:
            print(f"NBA_ENGINE_CONFIG_REJECTED unknown fields {unknown} in {path}", flush=True)
            return {}
        tup = lambda v: tuple(v) if isinstance(v, list) else v  # noqa: E731
        return {"event_sim_config": {k: tup(v) for k, v in ev.items()},
                "league_params": tuple(sorted((k, tup(v)) for k, v in lp.items())),
                "sha": _hl.sha256(body).hexdigest()}
    except Exception as exc:  # noqa: BLE001
        print(f"NBA_ENGINE_CONFIG_UNREADABLE {type(exc).__name__}: {str(exc)[:200]}", flush=True)
        return {}


_NBA_CONFIGURED_CFG_CLASSES: dict[tuple, type] = {}


def _apply_nba_engine_config_local(cfg: SmartSimConfigLocal, *, processed_root: Path | None, league_code: str) -> SmartSimConfigLocal:
    """The configured NBA event cfg: today's EventSimConfigLocal with the file's fields set, plus
    `league_params_overrides` (read by `_call_native_engine_local` to pick the engine). Unchanged when the file is
    absent or rejected, so production without the file is byte-identical."""
    import dataclasses as _dc

    if str(league_code or "").strip().lower() != "nba":
        return cfg
    conf = _nba_engine_config_local(processed_root=processed_root)
    if not conf:
        return cfg
    base = cfg.event_cfg if cfg.event_cfg is not None else EventSimConfigLocal()
    have = {f.name for f in _dc.fields(base)}
    values = {f.name: getattr(base, f.name) for f in _dc.fields(base)}
    values.update(conf["event_sim_config"])
    values["league_params_overrides"] = conf["league_params"]
    values["config_sha"] = conf["sha"]  # sha256 of the file bytes: the audit names the whole file (P3's live label)
    return _dc.replace(cfg, event_cfg=_rebuild_nba_configured_cfg_local(type(base), values))


def _rebuild_nba_configured_cfg_local(base_cls: type, values: dict[str, Any]) -> Any:
    """Instantiate the configured cfg: `base_cls` plus the fields it lacks. Module-level, so the runtime class can be
    pickled and deep-copied by VALUE (its `__reduce__` points here) -- P3 measured that the bare make_dataclass class
    failed to pickle, which would have cost every NBA game its persisted live inputs."""
    import dataclasses as _dc

    have = {f.name for f in _dc.fields(base_cls)}
    extra = tuple(sorted(k for k in values if k not in have))
    key = (base_cls, extra)
    cls = _NBA_CONFIGURED_CFG_CLASSES.get(key)
    if cls is None:
        cls = _dc.make_dataclass(f"{base_cls.__name__}NbaConfigured", [(k, Any, None) for k in extra],
                                 bases=(base_cls,), frozen=True)
        cls.__reduce__ = lambda self: (_rebuild_nba_configured_cfg_local,
                                       (base_cls, {f.name: getattr(self, f.name) for f in _dc.fields(self)}))
        _NBA_CONFIGURED_CFG_CLASSES[key] = cls
    return cls(**values)


def _clean_id_str_local(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return re.sub(r"[^0-9A-Za-z_-]", "", text)


def _first_present_float_local(row, *columns: str, default: float = 0.0) -> float:
    for column in columns:
        try:
            if hasattr(row, "get"):
                value = row.get(column)
            else:
                value = row[column]
            numeric = float(value)
            if math.isfinite(numeric):
                return numeric
        except Exception:
            continue
    return float(default)


def _build_local_smart_sim_module(*, processed_root: Path, league_code: str):
    """What the ports below read as ``smart_sim_module``: the native orchestrator's read-only VIEW (plan P6).

    Until P6 this returned the VENDORED ``<package>.sim.smart_sim`` module (``sys.path`` insert +
    ``importlib``), with its ``paths`` global pinned to ``processed_root``, or -- when that import
    failed -- a flat stub (``_simulate_smart_game_local``, sums of means, no score block: the #440
    fallback). Both are gone. The orchestrator is ``syndicate/features/basketball_engine/orchestrator``;
    ``module_view`` hands the ports the same helper names, bound to this root, and mutates nothing.
    """
    from syndicate.features.basketball_engine.orchestrator import OrchestratorEnv, module_view

    return module_view(OrchestratorEnv.for_processed_root(processed_root, league_code))


def _clamp_local(value: Any, lo: float, hi: float) -> float:
    try:
        numeric = float(value)
        if numeric < lo:
            return float(lo)
        if numeric > hi:
            return float(hi)
        return float(numeric)
    except Exception:
        return 0.0


def _clamp01_local(value: float) -> float:
    try:
        return float(max(0.0, min(1.0, float(value))))
    except Exception:
        return 0.7


def _high_pace_corr_threshold_local(*, league) -> float:
    return float(getattr(league, "baseline_pace") + 6.0)


def _quarter_duration_scale_local(*, league) -> float:
    try:
        quarter_minutes = float(getattr(league, "quarter_minutes", 12.0))
        return max(0.75, min(1.0, quarter_minutes / 12.0))
    except Exception:
        return 1.0


def _safe_float_local(value, default=None):
    try:
        import numpy as np

        numeric = float(value)
        if np.isfinite(numeric):
            return numeric
        return default
    except Exception:
        return default


def _adjustments_local(ctx: TeamContextLocal) -> float:
    adj = 0.0
    try:
        adj -= 0.5 * max(0, int(ctx.injuries_out or 0))
        if ctx.back_to_back:
            adj -= 0.8
    except Exception:
        pass
    return adj


def _quarter_splits_local(*, league: Any | None = None) -> list[float]:
    try:
        code = str(getattr(league, "code", "") or "").strip().lower()
        if code == "wnba":
            return [0.2425, 0.2475, 0.2525, 0.2575]
    except Exception:
        pass
    return [0.245, 0.245, 0.255, 0.255]


def _load_default_blend_weights_local(*, processed_root: Path) -> tuple[float, float]:
    cache_key = str(processed_root)
    if cache_key in _DEFAULT_BLEND_WEIGHTS_CACHE_LOCAL:
        return _DEFAULT_BLEND_WEIGHTS_CACHE_LOCAL[cache_key]
    total_w = 0.7
    margin_w = 0.95
    try:
        file_path = processed_root / "quarters_blend_weights.json"
        if file_path.exists():
            obj = json.loads(file_path.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                if obj.get("total_w") is not None:
                    total_w = _clamp01_local(float(obj.get("total_w")))
                if obj.get("margin_w") is not None:
                    margin_w = _clamp01_local(float(obj.get("margin_w")))
    except Exception:
        pass
    _DEFAULT_BLEND_WEIGHTS_CACHE_LOCAL[cache_key] = (float(total_w), float(margin_w))
    return _DEFAULT_BLEND_WEIGHTS_CACHE_LOCAL[cache_key]


def _blend_weights_local(*, processed_root: Path, inp: GameInputsLocal) -> tuple[float, float]:
    total_w, margin_w = _load_default_blend_weights_local(processed_root=processed_root)
    if inp.blend_total_market_w is not None:
        total_w = _clamp01_local(float(inp.blend_total_market_w))
    if inp.blend_margin_market_w is not None:
        margin_w = _clamp01_local(float(inp.blend_margin_market_w))
    return float(total_w), float(margin_w)


def _load_quarters_calibration_local(*, processed_root: Path) -> dict[str, Any] | None:
    cache_key = str(processed_root)
    if cache_key in _QUARTERS_CALIBRATION_CACHE_LOCAL:
        return _QUARTERS_CALIBRATION_CACHE_LOCAL[cache_key]
    try:
        file_path = processed_root / "quarters_calibration.json"
        if not file_path.exists():
            _QUARTERS_CALIBRATION_CACHE_LOCAL[cache_key] = None
            return None
        obj = json.loads(file_path.read_text(encoding="utf-8"))
        _QUARTERS_CALIBRATION_CACHE_LOCAL[cache_key] = obj if isinstance(obj, dict) else None
        return _QUARTERS_CALIBRATION_CACHE_LOCAL[cache_key]
    except Exception:
        _QUARTERS_CALIBRATION_CACHE_LOCAL[cache_key] = None
        return None


def _norm_split_local(value: Any) -> list[float] | None:
    try:
        import numpy as np

        arr = np.asarray(list(value), dtype=float)
        arr = np.where(np.isfinite(arr) & (arr > 0), arr, 0.0)
        total = float(arr.sum())
        if total <= 0 or len(arr.tolist()) != 4:
            return None
        arr = arr / total
        return [float(v) for v in arr.tolist()]
    except Exception:
        return None


def _quarter_splits_for_team_local(*, processed_root: Path, team_tri: str, is_home: bool | None = None, league: Any | None = None) -> list[float]:
    cal = _load_quarters_calibration_local(processed_root=processed_root) or {}
    team = str(team_tri or "").strip().upper()
    league_obj = league or _league_for_code_local("nba")
    try:
        if is_home is not None and isinstance(cal, dict):
            if bool(is_home):
                team_map = cal.get("team_split_home_by_tri")
                league_split = cal.get("league_split_home")
            else:
                team_map = cal.get("team_split_away_by_tri")
                league_split = cal.get("league_split_away")
            if isinstance(team_map, dict) and team in team_map:
                split = _norm_split_local(team_map.get(team))
                if split is not None:
                    return split
            split = _norm_split_local(league_split)
            if split is not None:
                return split
    except Exception:
        pass
    try:
        team_map = cal.get("team_split_by_tri") if isinstance(cal, dict) else None
        if isinstance(team_map, dict) and team in team_map:
            split = _norm_split_local(team_map.get(team))
            if split is not None:
                return split
    except Exception:
        pass
    try:
        split = _norm_split_local(cal.get("league_split") if isinstance(cal, dict) else None)
        if split is not None:
            return split
    except Exception:
        pass
    return _quarter_splits_local(league=league_obj)


def _target_quarter_total_sd_local(*, processed_root: Path, quarter: int) -> float | None:
    try:
        import numpy as np

        cal = _load_quarters_calibration_local(processed_root=processed_root) or {}
        quarter_sd = cal.get("quarter_total_sd") if isinstance(cal, dict) else None
        if not isinstance(quarter_sd, dict):
            return None
        value = float(quarter_sd.get(f"q{int(quarter)}"))
        return value if np.isfinite(value) and value > 0 else None
    except Exception:
        return None


def _sigma_for_quarter_local(mu: float) -> float:
    return max(6.0, min(10.0, 0.9 * math.sqrt(max(1.0, mu))))


def _load_totals_calibration_for_date_local(*, processed_root: Path, date_str: str) -> dict[str, Any] | None:
    import pandas as pd

    try:
        target = pd.to_datetime(date_str).normalize()
    except Exception:
        return None
    key = (str(processed_root), str(target.date()))
    if key in _TOTALS_CALIBRATION_CACHE_LOCAL:
        return _TOTALS_CALIBRATION_CACHE_LOCAL[key]
    cutoff = target - pd.Timedelta(days=1)
    index_key = str(processed_root)
    if index_key not in _TOTALS_CALIBRATION_INDEX_LOCAL:
        idx: list[tuple[object, Path]] = []
        try:
            for file_path in processed_root.glob("calibration_totals_*.json"):
                ds = file_path.name.replace("calibration_totals_", "").replace(".json", "")
                try:
                    dt = pd.to_datetime(ds).normalize()
                except Exception:
                    continue
                idx.append((dt, file_path))
        except Exception:
            idx = []
        _TOTALS_CALIBRATION_INDEX_LOCAL[index_key] = sorted(idx, key=lambda item: item[0])
    best_path = None
    try:
        for dt, file_path in _TOTALS_CALIBRATION_INDEX_LOCAL.get(index_key, []):
            if dt <= cutoff:
                best_path = file_path
            else:
                break
    except Exception:
        best_path = None
    if best_path is None:
        _TOTALS_CALIBRATION_CACHE_LOCAL[key] = None
        return None
    try:
        obj = json.loads(best_path.read_text(encoding="utf-8"))
        _TOTALS_CALIBRATION_CACHE_LOCAL[key] = obj if isinstance(obj, dict) else None
        return _TOTALS_CALIBRATION_CACHE_LOCAL[key]
    except Exception:
        _TOTALS_CALIBRATION_CACHE_LOCAL[key] = None
        return None


def _apply_totals_calibration_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str, home_mu: float, away_mu: float) -> tuple[float, float, dict[str, float]]:
    cal = _load_totals_calibration_for_date_local(processed_root=processed_root, date_str=date_str) or {}
    q_biases: dict[str, float] = {}
    try:
        global_map = cal.get("global") if isinstance(cal, dict) else None
        if isinstance(global_map, dict):
            quarter_biases = global_map.get("quarters")
            if isinstance(quarter_biases, dict):
                for key, value in quarter_biases.items():
                    q_biases[str(key)] = _clamp_local(value, -6.0, 6.0)
            sim_quarter_biases = global_map.get("sim_quarters")
            if isinstance(sim_quarter_biases, dict):
                for key, value in sim_quarter_biases.items():
                    kk = str(key)
                    combined = float(q_biases.get(kk, 0.0)) + _clamp_local(value, -6.0, 6.0)
                    q_biases[kk] = _clamp_local(combined, -6.0, 6.0)
            keys = [f"q{i}" for i in range(1, 5) if f"q{i}" in q_biases]
            if len(keys) == 4:
                mean_bias = float(sum(float(q_biases[key]) for key in keys) / 4.0)
                for key in keys:
                    q_biases[key] = _clamp_local(float(q_biases[key]) - mean_bias, -6.0, 6.0)
    except Exception:
        q_biases = {}
    try:
        team_map = cal.get("team") if isinstance(cal, dict) else None
        if isinstance(team_map, dict):
            if home_tri in team_map:
                home_mu += _clamp_local(team_map.get(home_tri), -4.0, 4.0)
            if away_tri in team_map:
                away_mu += _clamp_local(team_map.get(away_tri), -4.0, 4.0)
    except Exception:
        pass
    try:
        global_map = cal.get("global") if isinstance(cal, dict) else None
        if isinstance(global_map, dict):
            game_bias = _clamp_local(global_map.get("game_total_bias", 0.0), -15.0, 15.0)
            game_bias += _clamp_local(global_map.get("sim_game_total_bias", 0.0), -15.0, 15.0)
            game_bias = _clamp_local(game_bias, -15.0, 15.0)
            home_mu += 0.5 * game_bias
            away_mu += 0.5 * game_bias
    except Exception:
        pass
    return float(home_mu), float(away_mu), q_biases


NBA_TOTAL_INPUTS_FILE_LOCAL = "nba_sim_total_inputs.json"


def _nba_total_inputs_switch_local(*, processed_root: Path, league) -> dict[str, bool]:
    """NBA raw-total input switches (lane basketball-scenario-calibration, Phase 2 #1f; loan from lane
    basketball-injury-exclusion-reinclusion, user-approved 2026-10-09). File `nba_sim_total_inputs.json` on the NBA
    processed root, re-read per call; ABSENT = today's behaviour. Measured on 780 2025-26 FIT games: the raw total ran
    -17.05 vs actual; the opponent-def subtraction on points-derived ratings cost -5.1 and the injury-count penalties
    -8.5 -- with both removed the raw equals the game model's own prediction (-3.35). Never raises."""
    try:
        if str(getattr(league, "code", "") or "").strip().lower() != "nba" or processed_root is None:
            return {}
        path = Path(processed_root) / NBA_TOTAL_INPUTS_FILE_LOCAL
        if not path.is_file():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        return {"skip_def_subtraction": bool(raw.get("skip_def_subtraction", False)),
                "skip_outs_penalties": bool(raw.get("skip_outs_penalties", False))}
    except Exception:
        return {}


def _simulate_quarters_local(*, processed_root: Path, inp: GameInputsLocal, league, n_samples: int = 5000, anchor_policy: MarketAnchorPolicyLocal | None = None) -> QuarterSummaryLocal:
    import numpy as np

    if anchor_policy is None:
        anchor_policy = _market_anchor_policy_local()
    home = inp.home
    away = inp.away
    total_switch = _nba_total_inputs_switch_local(processed_root=processed_root, league=league)
    skip_outs = bool(total_switch.get("skip_outs_penalties"))
    pace = np.mean([
        _safe_float_local(home.pace, getattr(league, "baseline_pace")),
        _safe_float_local(away.pace, getattr(league, "baseline_pace")),
    ])
    try:
        b2b_drag = 0.0
        if bool(home.back_to_back):
            b2b_drag += 1.0
        if bool(away.back_to_back):
            b2b_drag += 1.0
        inj_drag = 0.0 if skip_outs else (0.3 * max(0, int(home.injuries_out or 0)) + 0.3 * max(0, int(away.injuries_out or 0)))
        pace = max(getattr(league, "baseline_pace") - 8.0, pace - b2b_drag - inj_drag)
    except Exception:
        pass
    league_avg_rating = getattr(league, "baseline_off_rating")

    def _clip_rating(value: float, lo: float = 95.0, hi: float = 130.0) -> float:
        try:
            return float(max(lo, min(hi, value)))
        except Exception:
            return float(value)

    home_off = _safe_float_local(home.off_rating, league_avg_rating)
    away_off = _safe_float_local(away.off_rating, league_avg_rating)
    home_def = _safe_float_local(home.def_rating, league_avg_rating)
    away_def = _safe_float_local(away.def_rating, league_avg_rating)
    # Lane `wnba-game-total-level` (G2): an off_rating derived from the game model's
    # predicted points already prices the opponent's defense, so subtracting
    # (opponent def - baseline) counted it twice -- against a constant 101.5 when the
    # 2026 WNBA league def is 104.2, i.e. ~-2.3 pts/team. Walk-forward 2026, 299 games:
    # total MAE -0.46 [CI -0.89, -0.01], margin MAE 11.71 -> 10.64. Real ratings keep it.
    if (bool(getattr(home, "off_rating_from_points", False)) and bool(getattr(away, "off_rating_from_points", False))) or bool(total_switch.get("skip_def_subtraction")):
        home_eff = _clip_rating(home_off)
        away_eff = _clip_rating(away_off)
    else:
        home_eff = _clip_rating(home_off - (away_def - league_avg_rating))
        away_eff = _clip_rating(away_off - (home_def - league_avg_rating))
    home_adj_ctx, away_adj_ctx = home, away
    if skip_outs:
        import dataclasses as _dc
        home_adj_ctx, away_adj_ctx = _dc.replace(home, injuries_out=0), _dc.replace(away, injuries_out=0)
    home_mu = max(getattr(league, "min_team_points"), (home_eff / 100.0) * pace) + _adjustments_local(home_adj_ctx)
    away_mu = max(getattr(league, "min_team_points"), (away_eff / 100.0) * pace) + _adjustments_local(away_adj_ctx)
    try:
        home_mu, away_mu, q_biases = _apply_totals_calibration_local(processed_root=processed_root, date_str=inp.date, home_tri=str(home.team).upper(), away_tri=str(away.team).upper(), home_mu=home_mu, away_mu=away_mu)
    except Exception:
        q_biases = {}
    # --- pre-sim market anchoring (flagged, recorded; see MarketAnchorPolicyLocal) ---
    model_total_raw = float(home_mu + away_mu)
    model_margin_raw = float(home_mu - away_mu)
    if anchor_policy.state == "weights":
        w_total = float(anchor_policy.total_w if anchor_policy.total_w is not None else 0.0)
        w_margin = float(anchor_policy.margin_w if anchor_policy.margin_w is not None else 0.0)
    elif anchor_policy.enabled:
        w_total, w_margin = _blend_weights_local(processed_root=processed_root, inp=inp)
    else:
        w_total, w_margin = None, None
    # NBA pregame anchor weights as SCALAR env keys (self-contained plan row 19, lane nba-self-tune-anchor,
    # 2026-12-15), so the self-tune loop (scripts/self_tune/tunables/basketball.json) can declare them. NBA only and
    # only on the default anchor state "on" (an explicit `weights:` / `off` flag still wins). ABSENT, blank, not a
    # number or outside [0, 1] = today's weights, byte-identical output. A set value moves every NBA pregame mean: a
    # BETTING change, loaded only in a window with Amyn's LOAD YES.
    weight_env: dict[str, float] = {}
    if anchor_policy.state == "on" and str(getattr(league, "code", "") or "").strip().lower() == "nba":
        for _wname, _wkey in (("total_w", "SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W"),
                              ("margin_w", "SYNDICATE_NBA_SIM_MARGIN_ANCHOR_W")):
            _wraw = str(os.environ.get(_wkey) or "").strip()
            if not _wraw:
                continue
            try:
                _wval = float(_wraw)
            except ValueError:
                _wval = float("nan")
            if 0.0 <= _wval <= 1.0:
                weight_env[_wname] = _wval
            else:
                print(f"[market_anchor] {_wkey} is not a number in [0, 1]; ignored", flush=True)
    if "total_w" in weight_env:
        w_total = weight_env["total_w"]
    if "margin_w" in weight_env:
        w_margin = weight_env["margin_w"]
    if anchor_policy.enabled:
        home_mu, away_mu = _apply_market_anchor_local(
            home_mu=home_mu,
            away_mu=away_mu,
            market_total=inp.market_total,
            market_home_spread=inp.market_home_spread,
            w_total=w_total,
            w_margin=w_margin,
            min_team_pts=float(getattr(league, "min_team_points")),
        )
    market_anchor_record: dict[str, Any] = {
        "state": str(anchor_policy.state),
        "flag": _MARKET_ANCHOR_ENV_LOCAL,
        "flag_value": anchor_policy.raw,
        "total_w": (float(w_total) if w_total is not None else None),
        "margin_w": (float(w_margin) if w_margin is not None else None),
        "market_total": (float(inp.market_total) if inp.market_total is not None else None),
        "market_spread": (float(inp.market_home_spread) if inp.market_home_spread is not None else None),
        "model_total_raw": model_total_raw,
        "model_margin_raw": model_margin_raw,
        "anchored_total": float(home_mu + away_mu),
        "anchored_margin": float(home_mu - away_mu),
    }
    if total_switch:
        market_anchor_record["nba_total_inputs"] = dict(total_switch)
    if weight_env:
        market_anchor_record["weight_env"] = dict(weight_env)
    home_splits = _quarter_splits_for_team_local(processed_root=processed_root, team_tri=home.team, is_home=True, league=league)
    away_splits = _quarter_splits_for_team_local(processed_root=processed_root, team_tri=away.team, is_home=False, league=league)
    cur_total_mu = float(home_mu + away_mu)
    q_means: list[tuple[float, float]] = []
    for quarter_idx in range(1, 5):
        h_frac = float(home_splits[quarter_idx - 1])
        a_frac = float(away_splits[quarter_idx - 1])
        h_mu_q = float(h_frac * home_mu)
        a_mu_q = float(a_frac * away_mu)
        try:
            bias = q_biases.get(f"q{quarter_idx}") if isinstance(q_biases, dict) else None
            if bias is not None and np.isfinite(float(bias)):
                total_q = float(h_mu_q + a_mu_q)
                if total_q > 1e-6:
                    share_h = float(h_mu_q / total_q)
                    h_mu_q += float(bias) * share_h
                    a_mu_q += float(bias) * (1.0 - share_h)
        except Exception:
            pass
        q_means.append((h_mu_q, a_mu_q))
    try:
        sum_mu = float(sum((h + a) for (h, a) in q_means))
        if sum_mu > 1e-6:
            scale_factor = float(cur_total_mu / sum_mu)
            scale_factor = float(max(0.95, min(1.05, scale_factor)))
            q_means = [(float(h * scale_factor), float(a * scale_factor)) for (h, a) in q_means]
    except Exception:
        pass
    quarters: list[QuarterResultLocal] = []
    for quarter_idx in range(1, 5):
        h_mu_q, a_mu_q = q_means[quarter_idx - 1]
        h_sig_q = _sigma_for_quarter_local(h_mu_q)
        a_sig_q = _sigma_for_quarter_local(a_mu_q)
        try:
            stress = 0.0
            stress += (0.1 if bool(home.back_to_back) else 0.0) + (0.1 * max(0, int(home.injuries_out or 0)))
            stress += (0.1 if bool(away.back_to_back) else 0.0) + (0.1 * max(0, int(away.injuries_out or 0)))
            scale = 1.0 + min(0.35, stress)
            h_sig_q = float(h_sig_q) * scale
            a_sig_q = float(a_sig_q) * scale
        except Exception:
            pass
        corr_q = 0.25
        try:
            if pace >= _high_pace_corr_threshold_local(league=league):
                corr_q = min(0.40, corr_q + 0.10)
        except Exception:
            pass
        try:
            target_sd = _target_quarter_total_sd_local(processed_root=processed_root, quarter=quarter_idx)
            if target_sd is not None:
                sh = float(h_sig_q)
                sa = float(a_sig_q)
                base_total_sd = float(math.sqrt(max(1e-6, (sh * sh) + (sa * sa) + 2.0 * corr_q * sh * sa)))
                if base_total_sd > 1e-6:
                    scale = float(target_sd / base_total_sd)
                    scale = float(max(0.70, min(1.35, scale)))
                    h_sig_q = float(h_sig_q) * scale
                    a_sig_q = float(a_sig_q) * scale
        except Exception:
            pass
        duration_scale = _quarter_duration_scale_local(league=league)
        if duration_scale < 1.0:
            h_sig_q = float(h_sig_q) * float(duration_scale)
            a_sig_q = float(a_sig_q) * float(duration_scale)
        quarters.append(QuarterResultLocal(q=quarter_idx, home_pts_mu=h_mu_q, home_pts_sigma=h_sig_q, away_pts_mu=a_mu_q, away_pts_sigma=a_sig_q, corr=corr_q))
    # Vectorised over samples (#58). The covariance and its Cholesky factor
    # depend only on the quarter's sigmas and correlation -- nothing inside the
    # sample loop varied them -- so both are computed once per quarter (4x)
    # rather than once per sample per quarter (4 * n_draws, ~20k per game).
    #
    # Hoisting the try/except to per-quarter is equivalent for the same reason:
    # cov is sample-invariant, so cholesky either succeeds for every sample of a
    # quarter or fails for every sample of it. The fallback deliberately keeps
    # the original's behaviour of drawing *independent* normals with no clamping
    # at zero, which differs from the correlated path -- that asymmetry predates
    # this change and is left alone.
    #
    # Draw order changes (per-quarter batches instead of interleaved per-sample
    # draws), so a given global RNG state no longer produces the same numbers.
    # Nothing depended on that: this function takes no cfg and no rng, never
    # seeds, and the only test that touches it patches it out entirely.
    n_draws = int(min(5000, max(1000, n_samples)))
    home_sums = np.zeros(n_draws, dtype=float)
    away_sums = np.zeros(n_draws, dtype=float)
    # These now measure the pre-allocated accumulators rather than empty lists.
    # That is the allocation actually worth watching, and it keeps #59's call
    # sites and their names intact.
    log_list_memory("basketball_props_smart_sim.total_samples_initial", home_sums)
    log_list_memory("basketball_props_smart_sim.margin_samples_initial", away_sums)
    for quarter in quarters:
        h_sigma = float(quarter.home_pts_sigma)
        a_sigma = float(quarter.away_pts_sigma)
        try:
            covariance = float(quarter.corr) * h_sigma * a_sigma
            cov = np.array([
                [h_sigma ** 2, covariance],
                [covariance, a_sigma ** 2],
            ])
            chol = np.linalg.cholesky(cov)
            # Per sample the original computed v = chol @ z for a column z.
            # Batched, with one z per row, that is Z @ chol.T.
            deviations = np.random.normal(size=(n_draws, 2)) @ chol.T
            h_vals = np.maximum(0.0, float(quarter.home_pts_mu) + deviations[:, 0])
            a_vals = np.maximum(0.0, float(quarter.away_pts_mu) + deviations[:, 1])
        except Exception:
            h_vals = np.random.normal(loc=quarter.home_pts_mu, scale=h_sigma, size=n_draws)
            a_vals = np.random.normal(loc=quarter.away_pts_mu, scale=a_sigma, size=n_draws)
        home_sums += h_vals
        away_sums += a_vals
    total_samples_arr = home_sums + away_sums
    margin_samples_arr = home_sums - away_sums
    log_list_memory("basketball_props_smart_sim.total_samples_final", total_samples_arr)
    log_list_memory("basketball_props_smart_sim.margin_samples_final", margin_samples_arr)
    final_total_mu = float(np.mean(total_samples_arr))
    final_total_sigma = float(np.std(total_samples_arr))
    final_margin_mu = float(np.mean(margin_samples_arr))
    final_margin_sigma = float(np.std(margin_samples_arr))
    probs: dict[str, float] = {}
    try:
        probs["p_home_ml"] = float(np.mean(margin_samples_arr > 0.0))
        if inp.market_home_spread is not None:
            hs = float(inp.market_home_spread)
            probs["p_home_cover"] = float(np.mean(margin_samples_arr + hs > 0.0))
            probs["p_away_cover"] = float(np.mean(-margin_samples_arr - hs > 0.0))
        if inp.market_total is not None:
            tot = float(inp.market_total)
            probs["p_total_over"] = float(np.mean(total_samples_arr > tot))
            probs["p_total_under"] = float(np.mean(total_samples_arr < tot))
    except Exception:
        pass

    def _ev(prob: float, amer: float | None) -> float | None:
        try:
            if amer is None:
                dec = 1.909090909
            else:
                a = float(amer)
                dec = (1.0 + a / 100.0) if a > 0 else (1.0 + 100.0 / abs(a))
            return (prob * (dec - 1.0)) - ((1.0 - prob) * 1.0)
        except Exception:
            return None

    evs: dict[str, float] = {}
    try:
        home_ml_ev = _ev(probs.get("p_home_ml", 0.0), None)
        if home_ml_ev is not None:
            evs["ev_home_ml"] = home_ml_ev
        if inp.market_home_spread is not None:
            ph = probs.get("p_home_cover")
            pa = probs.get("p_away_cover")
            if ph is not None:
                ev_home_cover = _ev(ph, -110.0)
                if ev_home_cover is not None:
                    evs["ev_home_cover"] = ev_home_cover
            if pa is not None:
                ev_away_cover = _ev(pa, -110.0)
                if ev_away_cover is not None:
                    evs["ev_away_cover"] = ev_away_cover
        if inp.market_total is not None:
            po = probs.get("p_total_over")
            pu = probs.get("p_total_under")
            if po is not None:
                ev_total_over = _ev(po, -110.0)
                if ev_total_over is not None:
                    evs["ev_total_over"] = ev_total_over
            if pu is not None:
                ev_total_under = _ev(pu, -110.0)
                if ev_total_under is not None:
                    evs["ev_total_under"] = ev_total_under
    except Exception:
        pass
    return QuarterSummaryLocal(quarters=quarters, final_total_mu=final_total_mu, final_total_sigma=final_total_sigma, final_margin_mu=final_margin_mu, final_margin_sigma=final_margin_sigma, probs=probs, evs=evs, market_anchor=market_anchor_record)


def _simulate_quarters_from_vendor_inputs_local(*, processed_root: Path, league_code: str, inp: Any, n_samples: int = 3000) -> QuarterSummaryLocal:
    """Route the vendor's own `simulate_quarters(inp)` through the local port.

    The vendored `simulate_smart_game` only calls `simulate_quarters` when the
    caller passes `quarters=None`; the wrapper always passes the local port's
    quarters, so in production this is a fallback that should never fire. It is
    monkeypatched anyway so the vendor blend (`quarters._blend_weights`) cannot
    re-anchor behind `SYNDICATE_BASKETBALL_SIM_MARKET_ANCHOR=off`: every path
    into a quarter sim now goes through `_simulate_quarters_local`, which is the
    one place the flag is read.
    """
    home_src = getattr(inp, "home")
    away_src = getattr(inp, "away")

    def _team(src: Any) -> TeamContextLocal:
        return TeamContextLocal(
            team=str(getattr(src, "team", "") or ""),
            pace=getattr(src, "pace", None),
            off_rating=getattr(src, "off_rating", None),
            def_rating=getattr(src, "def_rating", None),
            injuries_out=int(getattr(src, "injuries_out", 0) or 0),
            back_to_back=bool(getattr(src, "back_to_back", False) or False),
            rest_days=getattr(src, "rest_days", None),
            games_last_3d=getattr(src, "games_last_3d", None),
        )

    local_inp = GameInputsLocal(
        date=str(getattr(inp, "date", "") or ""),
        home=_team(home_src),
        away=_team(away_src),
        market_total=getattr(inp, "market_total", None),
        market_home_spread=getattr(inp, "market_home_spread", None),
        blend_total_market_w=getattr(inp, "blend_total_market_w", None),
        blend_margin_market_w=getattr(inp, "blend_margin_market_w", None),
    )
    return _simulate_quarters_local(processed_root=processed_root, inp=local_inp, league=_league_for_code_local(league_code), n_samples=int(n_samples))


def _period_lines_from_processed_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str) -> dict[str, Any] | None:
    import pandas as pd

    file_path = processed_root / f"period_lines_{str(date_str).strip()}.csv"
    if not file_path.exists():
        return None
    try:
        import numpy as np

        df = pd.read_csv(file_path)
        if df is None or df.empty:
            return None
        df = df.copy()
        df["home_tri"] = df.get("home_team", "").astype(str).map(_to_tricode_local)
        df["away_tri"] = df.get("visitor_team", "").astype(str).map(_to_tricode_local)
        match = df[(df["home_tri"] == str(home_tri).upper()) & (df["away_tri"] == str(away_tri).upper())].head(1)
        if match.empty:
            return None
        row = match.iloc[0].to_dict()
        out: dict[str, Any] = {}
        for key, value in row.items():
            if key in {"date", "home_team", "visitor_team", "home_tri", "away_tri"}:
                continue
            try:
                numeric = pd.to_numeric(value, errors="coerce")
                out[key] = float(numeric) if np.isfinite(numeric) else None
            except Exception:
                out[key] = None
        return out
    except Exception:
        return None


def _market_lines_from_processed_odds_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str) -> tuple[float | None, float | None]:
    import pandas as pd

    file_path = processed_root / f"game_odds_{str(date_str).strip()}.csv"
    if not file_path.exists():
        return None, None
    try:
        import numpy as np

        df = pd.read_csv(file_path)
        if df is None or df.empty:
            return None, None
        df = df.copy()
        df["home_tri"] = df.get("home_team", "").astype(str).map(_to_tricode_local)
        df["away_tri"] = df.get("visitor_team", "").astype(str).map(_to_tricode_local)
        match = df[(df["home_tri"] == str(home_tri).upper()) & (df["away_tri"] == str(away_tri).upper())].head(1)
        if match.empty:
            return None, None
        row = match.iloc[0]
        total = pd.to_numeric(row.get("total"), errors="coerce")
        spread = pd.to_numeric(row.get("home_spread"), errors="coerce")
        total_v = float(total) if np.isfinite(total) else None
        spread_v = float(spread) if np.isfinite(spread) else None
        return total_v, spread_v
    except Exception:
        return None, None


def _frame_series_local(df, column: str, default: object):
    import pandas as pd

    if df is None:
        return pd.Series(dtype=object)
    if column in getattr(df, "columns", []):
        return df[column]
    return pd.Series([default] * len(df), index=getattr(df, "index", None))


def _normalize_position_local(value: Any) -> str:
    text = str(value or "").strip().upper()
    if not text or text in {"NAN", "NONE"}:
        return ""
    cleaned = text.replace("-", " ").replace("/", " ").replace(",", " ").replace(".", " ")
    parts = [part.strip() for part in cleaned.split() if str(part).strip()]
    for part in parts:
        if part in {"PG", "SG", "G", "GUARD"}:
            return "G"
        if part in {"SF", "PF", "F", "FORWARD"}:
            return "F"
        if part in {"C", "CENTER"}:
            return "C"
    if "PG" in text or "SG" in text or text.startswith("G") or "GUARD" in text:
        return "G"
    if "SF" in text or "PF" in text or text.startswith("F") or "FORWARD" in text:
        return "F"
    if text.endswith("C") or "CENTER" in text:
        return "C"
    return ""


def _to_tricode_local(value: Any) -> str:
    if not value:
        return ""
    normalized = _normalize_team_local(value)
    tricode = _NAME_TO_TRI_LOCAL.get(normalized)
    if tricode:
        return tricode
    raw = str(value).strip().upper()
    if len(raw) == 3:
        return raw
    return raw


def _pick_rosters_file_local(*, processed_root: Path, season: str | None):
    candidates: list[Path] = []
    if season:
        candidates.append(processed_root / f"rosters_{season}.csv")
    candidates.extend(sorted(processed_root.glob("rosters_*.csv"), reverse=True))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _coalesce_team_player_frames_local(*frames):
    import pandas as pd
    import numpy as np

    usable = [frame.copy() for frame in frames if isinstance(frame, pd.DataFrame) and not frame.empty]
    if not usable:
        return pd.DataFrame()
    comb = pd.concat(usable, ignore_index=True, sort=False)
    if comb.empty:
        return pd.DataFrame()
    if "team" in comb.columns:
        comb["team"] = comb["team"].astype(str).str.upper().str.strip()
        comb.loc[comb["team"].isin({"", "NAN", "NONE"}), "team"] = np.nan
    if "opponent" in comb.columns:
        comb["opponent"] = comb["opponent"].astype(str).str.upper().str.strip()
        comb.loc[comb["opponent"].isin({"", "NAN", "NONE"}), "opponent"] = np.nan
    if "player_name" in comb.columns:
        comb["player_name"] = comb["player_name"].astype(str).str.strip()
        comb.loc[comb["player_name"].isin({"", "NAN", "NONE"}), "player_name"] = np.nan
    if "position" in comb.columns:
        comb["position"] = comb["position"].map(_normalize_position_local)
        comb.loc[comb["position"].eq(""), "position"] = np.nan
    if "player_id" in comb.columns:
        comb["player_id"] = pd.to_numeric(comb["player_id"], errors="coerce")
    key_cols = [column for column in ["player_name", "team"] if column in comb.columns]
    if not key_cols:
        return comb
    comb = comb.dropna(subset=key_cols).copy()
    if comb.empty:
        return pd.DataFrame(columns=key_cols)
    out = comb.groupby(key_cols, sort=False, dropna=False, group_keys=False).apply(lambda group: group.ffill().iloc[-1]).reset_index(drop=True)
    if "position" in out.columns:
        out["position"] = out["position"].map(_normalize_position_local)
    return out


def _load_pregame_expected_minutes_local(*, processed_root: Path, date_str: str, league_code: str = ""):
    import pandas as pd
    from syndicate.features.shared import nba_team_inputs

    # `#473`: NBA has no pregame_expected_minutes producer, so its starter flags were never fed. With
    # SYNDICATE_NBA_TEAM_INPUTS on (default) the NBA call builds a STARTER-COLUMNS-ONLY file from P2's ESPN box
    # starters; off, files that producer wrote are ignored so off == the pre-#473 inputs.
    # The native orchestrator's hook passes no league_code (orchestrator/hooks.py); every caller's processed root is
    # `<league>_source/data/processed`, so an absent code is read from that layout. An explicit code always wins.
    code = str(league_code or "").strip().lower() or (Path(processed_root).parent.parent.name.lower().removesuffix("_source") if processed_root else "")
    nba = code == "nba"
    nba_on = nba and nba_team_inputs.enabled()
    cache_key = (str(processed_root), str(date_str).strip(), nba_on)
    cached = _PREGAME_EXPECTED_MINUTES_CACHE_LOCAL.get(cache_key)
    if cached is not None:
        return cached
    if nba_on:
        try:
            nba_team_inputs.ensure_starters(processed_root=processed_root, date_str=str(date_str).strip())
        except Exception as exc:  # noqa: BLE001 -- a producer failure degrades to the minutes ranking, loudly
            print(f"NBA_STARTERS_PRODUCER_FAILED date={date_str} err={type(exc).__name__}: {exc}", flush=True)
    file_csv = processed_root / f"pregame_expected_minutes_{str(date_str).strip()}.csv"
    file_parquet = processed_root / f"pregame_expected_minutes_{str(date_str).strip()}.parquet"
    file_path = file_csv if file_csv.exists() else file_parquet
    if file_path is None or (not file_path.exists()):
        df = pd.DataFrame()
        _PREGAME_EXPECTED_MINUTES_CACHE_LOCAL[cache_key] = df
        return df
    try:
        if file_path.suffix.lower() == ".parquet":
            try:
                df = pd.read_parquet(file_path)
            except Exception:
                if file_csv.exists():
                    df = pd.read_csv(file_csv)
                else:
                    df = pd.DataFrame()
        else:
            df = pd.read_csv(file_path)
    except Exception:
        df = pd.DataFrame()
    if df is None or df.empty or (nba and not nba_on and "exp_min_source" in df.columns and df["exp_min_source"].map(nba_team_inputs.is_ours).all()):
        df = pd.DataFrame()
        _PREGAME_EXPECTED_MINUTES_CACHE_LOCAL[cache_key] = df
        return df
    out = df.copy()
    out.columns = [str(column).strip() for column in out.columns]
    if "team_tri" not in out.columns:
        if "team" in out.columns:
            out = out.rename(columns={"team": "team_tri"})
        elif "team_abbrev" in out.columns:
            out = out.rename(columns={"team_abbrev": "team_tri"})
    if "team_tri" in out.columns:
        out["team_tri"] = out["team_tri"].astype(str).str.upper().str.strip()
    if "player_name" in out.columns:
        out["player_name"] = out["player_name"].astype(str).str.strip()
    if "player_id" in out.columns:
        out["player_id"] = pd.to_numeric(out["player_id"], errors="coerce")
    for column in ["exp_min_mean", "starter_prob", "exp_min_sd", "exp_min_cap"]:
        if column in out.columns:
            out[column] = pd.to_numeric(out[column], errors="coerce")
    if "is_starter" in out.columns:
        try:
            out["is_starter"] = out["is_starter"].astype(bool)
        except Exception:
            out["is_starter"] = out["is_starter"].astype(str).str.strip().str.lower().isin({"true", "1", "yes", "y"})
    keep = [column for column in ["date", "team_tri", "player_id", "player_name", "exp_min_mean", "exp_min_source", "starter_prob", "is_starter", "exp_min_sd", "exp_min_cap", "exp_asof_ts"] if column in out.columns]
    out = out[keep].copy() if keep else pd.DataFrame()
    out = out.dropna(subset=["team_tri"]).copy() if (not out.empty and "team_tri" in out.columns) else out
    _PREGAME_EXPECTED_MINUTES_CACHE_LOCAL[cache_key] = out
    return out


def _merge_pregame_expected_minutes_for_team_local(*, processed_root: Path, team_df, date_str: str, team_tri: str, league_code: str = ""):
    import pandas as pd
    import numpy as np

    diag: dict[str, Any] = {"attempted": True, "applied": False, "date": str(date_str), "team": str(team_tri).upper().strip(), "path": str(processed_root / f"pregame_expected_minutes_{str(date_str).strip()}.csv")}
    if team_df is None or getattr(team_df, "empty", True):
        diag["reason"] = "empty_team_df"
        return (pd.DataFrame() if team_df is None else team_df), diag
    pem = _load_pregame_expected_minutes_local(processed_root=processed_root, date_str=str(date_str), league_code=league_code)
    if pem is None or pem.empty:
        diag["reason"] = "missing_pregame_expected_minutes"
        return team_df, diag
    team = str(team_tri or "").upper().strip()
    if not team:
        diag["reason"] = "missing_team"
        return team_df, diag
    if "team_tri" not in pem.columns:
        diag["reason"] = "bad_schema"
        return team_df, diag
    pem_t = pem[pem["team_tri"].astype(str).str.upper().str.strip() == team].copy()
    if pem_t.empty:
        diag["reason"] = "team_not_found"
        return team_df, diag
    out = team_df.copy()
    if "player_name" in out.columns:
        out["player_name"] = out["player_name"].astype(str).str.strip()
    out["_pkey"] = _frame_series_local(out, "player_name", "").map(_norm_name_key)
    pem_t["player_name"] = _frame_series_local(pem_t, "player_name", "").astype(str).str.strip()
    pem_t["_pkey"] = _frame_series_local(pem_t, "player_name", "").map(_norm_name_key)
    try:
        if "player_id" in pem_t.columns and pem_t["player_id"].notna().any():
            pem_t = pem_t.sort_values(["player_id", "exp_min_mean"], ascending=[True, False], kind="stable")
            pem_t = pem_t.drop_duplicates(subset=["player_id"], keep="first")
        pem_t = pem_t.sort_values(["_pkey", "exp_min_mean"], ascending=[True, False], kind="stable")
        pem_t = pem_t.drop_duplicates(subset=["_pkey"], keep="first")
    except Exception:
        pass
    cols = [column for column in pem_t.columns if column not in {"date", "team_tri", "player_name"}]
    pid_maps: dict[str, dict[int, Any]] = {}
    key_maps: dict[str, dict[str, Any]] = {}
    try:
        pid_ser = pd.to_numeric(pem_t.get("player_id"), errors="coerce").astype("Int64") if "player_id" in pem_t.columns else pd.Series([], dtype="Int64")
        for column in cols:
            if column == "player_id":
                continue
            if len(pid_ser) and pid_ser.notna().any():
                pid_maps[column] = {int(pid): value for pid, value in zip(pid_ser.tolist(), pem_t[column].tolist()) if pid is not None and not (isinstance(pid, float) and (not np.isfinite(pid)))}
            key_maps[column] = dict(zip(pem_t.get("_pkey", pd.Series([], dtype=str)).astype(str).tolist(), pem_t[column].tolist()))
    except Exception:
        pid_maps = {}
        key_maps = {}
    # Last resort after the id and the `_norm_name_key` match: the engine's punctuation- and suffix-blind key (lane
    # nba-roster-filter-name-key). The file has no player_id, and on 2026-11-08 its "Bobby Portis" / "Terrence
    # Shannon Jr." never met the pool's "Bobby Portis Jr." / "Terrence Shannon Jr". It only fills cells still empty.
    canon_maps: dict[str, dict[str, Any]] = {}
    try:
        from syndicate.features.basketball_engine.orchestrator.player_names import normalize_player_name_key

        out_canon = _frame_series_local(out, "player_name", "").map(normalize_player_name_key)
        pem_canon = _frame_series_local(pem_t, "player_name", "").map(normalize_player_name_key)
        for column in cols:
            if column not in {"_pkey", "player_id"}:
                canon_maps[column] = {k: v for k, v in zip(pem_canon.astype(str).tolist(), pem_t[column].tolist()) if k}
    except Exception:
        canon_maps = {}
        out_canon = pd.Series([""] * len(out), index=out.index)
    pid_out = pd.to_numeric(out.get("player_id"), errors="coerce").astype("Int64") if "player_id" in out.columns else pd.Series([pd.NA] * len(out), index=out.index, dtype="Int64")
    for column in cols:
        if column == "_pkey":
            continue
        base = out[column] if column in out.columns else pd.Series([np.nan] * len(out), index=out.index)
        v_pid = pid_out.map(pid_maps[column]) if pid_maps.get(column) else pd.Series([np.nan] * len(out), index=out.index)
        v_key = out["_pkey"].astype(str).map(key_maps[column]) if key_maps.get(column) else pd.Series([np.nan] * len(out), index=out.index)
        filled = base.where(base.notna(), other=v_pid)
        filled = filled.where(filled.notna(), other=v_key)
        if canon_maps.get(column):
            filled = filled.where(filled.notna(), other=out_canon.astype(str).map(canon_maps[column]))
        out[column] = filled
    try:
        if "exp_min_mean" in out.columns:
            exp = pd.to_numeric(out["exp_min_mean"], errors="coerce")
            diag["matched_exp_min"] = int(exp.notna().sum())
            v_pid = pid_out.map(pid_maps["exp_min_mean"]) if pid_maps.get("exp_min_mean") else pd.Series([np.nan] * len(out), index=out.index)
            v_key = out["_pkey"].astype(str).map(key_maps["exp_min_mean"]) if key_maps.get("exp_min_mean") else pd.Series([np.nan] * len(out), index=out.index)
            diag["matched_pid_n"] = int(v_pid.notna().sum())
            diag["matched_key_n"] = int(v_key.notna().sum())
    except Exception:
        pass
    diag.setdefault("matched_pid_n", 0)
    diag.setdefault("matched_key_n", 0)
    diag["applied"] = True
    out = out.drop(columns=["_pkey"], errors="ignore")
    return out, diag


def _prune_pregame_rotation_pool_local(*, team_df, team_tri: str, min_keep: int = 8, max_keep: int | None = None, protected_names: set[str] | None = None, league_code: str | None = None):
    import pandas as pd
    import numpy as np

    diag: dict[str, Any] = {"attempted": True, "team": str(team_tri).upper().strip(), "applied": False}
    if team_df is None or getattr(team_df, "empty", True):
        diag["reason"] = "empty_team_df"
        return (pd.DataFrame() if team_df is None else team_df), diag
    out = team_df.copy().reset_index(drop=True)
    diag["before_n"] = int(len(out))
    if max_keep is None:
        max_keep = 11 if str(league_code or "").strip().lower() == "wnba" else 13
    max_keep = int(max(max_keep, min_keep))
    diag["max_keep"] = int(max_keep)
    if len(out) <= max_keep:
        diag["reason"] = "pool_already_small"
        return out, diag
    exp = pd.to_numeric(out.get("exp_min_mean"), errors="coerce") if "exp_min_mean" in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
    starter_prob = pd.to_numeric(out.get("starter_prob"), errors="coerce") if "starter_prob" in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
    roll5 = pd.to_numeric(out.get("roll5_min"), errors="coerce") if "roll5_min" in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
    roll10 = pd.to_numeric(out.get("roll10_min"), errors="coerce") if "roll10_min" in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
    roll3 = pd.to_numeric(out.get("roll3_min"), errors="coerce") if "roll3_min" in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
    lag1 = pd.to_numeric(out.get("lag1_min"), errors="coerce") if "lag1_min" in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
    signal_mask = exp.fillna(0.0).gt(0.0) | starter_prob.fillna(0.0).gt(0.0) | roll5.fillna(0.0).gt(0.0) | roll10.fillna(0.0).gt(0.0) | roll3.fillna(0.0).gt(0.0) | lag1.fillna(0.0).gt(0.0)
    diag["signal_n"] = int(signal_mask.sum())
    log_list_memory("basketball_props_smart_sim.signal_mask_index", list(signal_mask.index))
    cand = out.loc[signal_mask].copy() if int(signal_mask.sum()) >= int(min_keep) else out.copy()
    log_list_memory("basketball_props_smart_sim.cand_index", cand.index.tolist())
    cand["_starter_prob"] = starter_prob.reindex(cand.index).fillna(0.0).astype(float)
    cand["_exp_min_mean"] = exp.reindex(cand.index).fillna(0.0).astype(float)
    cand["_roll5_min"] = roll5.reindex(cand.index).fillna(0.0).astype(float)
    cand["_roll10_min"] = roll10.reindex(cand.index).fillna(0.0).astype(float)
    cand["_roll3_min"] = roll3.reindex(cand.index).fillna(0.0).astype(float)
    cand["_lag1_min"] = lag1.reindex(cand.index).fillna(0.0).astype(float)
    cand["_name"] = _frame_series_local(cand, "player_name", "").astype(str).str.strip()
    protected_keys = {_norm_name_key(name) for name in (protected_names or set()) if str(name or "").strip()}
    cand["_protected"] = cand["_name"].map(_norm_name_key).isin(protected_keys).astype(int)
    keep = cand.sort_values(["_protected", "_starter_prob", "_exp_min_mean", "_roll5_min", "_roll10_min", "_roll3_min", "_lag1_min", "_name"], ascending=[False, False, False, False, False, False, False, True], kind="stable").head(int(max_keep)).drop(columns=["_protected", "_starter_prob", "_exp_min_mean", "_roll5_min", "_roll10_min", "_roll3_min", "_lag1_min", "_name"], errors="ignore").reset_index(drop=True)
    log_list_memory("basketball_props_smart_sim.keep_index", keep.index.tolist())
    if len(keep) < int(min_keep):
        diag["reason"] = "keep_below_minimum"
        return out, diag
    diag["after_n"] = int(len(keep))
    diag["dropped_n"] = int(max(0, len(out) - len(keep)))
    try:
        keep_names = {str(value).strip() for value in keep.get("player_name", pd.Series(dtype=str)).astype(str).tolist() if str(value).strip()}
        diag["dropped_players"] = [str(value).strip() for value in out.get("player_name", pd.Series(dtype=str)).astype(str).tolist() if str(value).strip() and str(value).strip() not in keep_names][:12]
    except Exception:
        pass
    diag["applied"] = True
    return keep, diag


def _load_market_player_names_by_matchup_local(*, processed_root: Path, raw_root: Path, date_str: str):
    import pandas as pd

    cache_key = (str(processed_root), str(date_str).strip())
    cached = _MARKET_PLAYER_NAMES_CACHE_LOCAL.get(cache_key)
    if cached is not None:
        return cached
    candidates = [raw_root / f"odds_nba_player_props_{str(date_str).strip()}.csv", processed_root / f"oddsapi_player_props_{str(date_str).strip()}.csv"]
    snapshot_path = next((path for path in candidates if path.exists()), None)
    if snapshot_path is None:
        out: dict[tuple[str, str], set[str]] = {}
        _MARKET_PLAYER_NAMES_CACHE_LOCAL[cache_key] = out
        return out
    try:
        odds = pd.read_csv(snapshot_path)
    except Exception:
        out = {}
        _MARKET_PLAYER_NAMES_CACHE_LOCAL[cache_key] = out
        return out
    if odds is None or odds.empty or not {"home_team", "away_team", "player_name"}.issubset(set(odds.columns)):
        out = {}
        _MARKET_PLAYER_NAMES_CACHE_LOCAL[cache_key] = out
        return out
    try:
        tmp = odds.copy()
        tmp["home_tri"] = tmp["home_team"].astype(str).map(lambda value: _to_tricode_local(value) or str(value or "").strip().upper())
        tmp["away_tri"] = tmp["away_team"].astype(str).map(lambda value: _to_tricode_local(value) or str(value or "").strip().upper())
        tmp["player_name"] = tmp["player_name"].astype(str).str.strip()
        tmp = tmp[tmp["home_tri"].astype(str).str.len().gt(0) & tmp["away_tri"].astype(str).str.len().gt(0) & tmp["player_name"].ne("")].copy()
        market_players: dict[tuple[str, str], set[str]] = {}
        for row in tmp[["home_tri", "away_tri", "player_name"]].drop_duplicates().itertuples(index=False):
            key = (str(row.home_tri).upper().strip(), str(row.away_tri).upper().strip())
            market_players.setdefault(key, set()).add(str(row.player_name).strip())
        _MARKET_PLAYER_NAMES_CACHE_LOCAL[cache_key] = market_players
        return market_players
    except Exception:
        out = {}
        _MARKET_PLAYER_NAMES_CACHE_LOCAL[cache_key] = out
        return out


def _market_player_names_for_matchup_local(*, processed_root: Path, raw_root: Path, props_df, date_str: str | None = None, home_tri: str, away_tri: str):
    import pandas as pd

    out: dict[str, set[str]] = {str(home_tri).upper().strip(): set(), str(away_tri).upper().strip(): set()}
    if props_df is None or not isinstance(props_df, pd.DataFrame) or props_df.empty or not {"team", "player_name"}.issubset(set(props_df.columns)):
        return out
    try:
        market_names: set[str] = set()
        ds = str(date_str or "").strip()
        if ds:
            market_names = _load_market_player_names_by_matchup_local(processed_root=processed_root, raw_root=raw_root, date_str=ds).get((str(home_tri).upper().strip(), str(away_tri).upper().strip()), set())
        tmp = props_df.copy()
        tmp["team"] = tmp["team"].astype(str).str.upper().str.strip()
        tmp["player_name"] = tmp["player_name"].astype(str).str.strip()
        tmp = tmp[tmp["player_name"].ne("")].copy()
        if "opponent" in tmp.columns:
            tmp["opponent"] = tmp["opponent"].astype(str).str.upper().str.strip()
            tmp = tmp[((tmp["team"] == str(home_tri).upper().strip()) & (tmp["opponent"] == str(away_tri).upper().strip())) | ((tmp["team"] == str(away_tri).upper().strip()) & (tmp["opponent"] == str(home_tri).upper().strip()))].copy()
        else:
            tmp = tmp[tmp["team"].isin({str(home_tri).upper().strip(), str(away_tri).upper().strip()})].copy()
        if "playing_today" in tmp.columns:
            pt = tmp["playing_today"].astype(str).str.lower().str.strip()
            tmp = tmp[~pt.isin(["false", "0", "no", "n"])].copy()
        if "team_on_slate" in tmp.columns:
            tos = tmp["team_on_slate"].astype(str).str.lower().str.strip()
            tmp = tmp[~tos.isin(["false", "0", "no", "n"])].copy()
        if market_names:
            tmp = tmp[tmp["player_name"].isin(market_names)].copy()
        for team_code, team_rows in tmp.groupby("team"):
            key = str(team_code).upper().strip()
            if key in out:
                out[key].update(str(value).strip() for value in team_rows["player_name"].tolist() if str(value).strip())
    except Exception:
        return out
    return out


def _infer_game_id_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str) -> str | None:
    try:
        import pandas as pd

        file_path = processed_root / f"boxscores_{str(date_str).strip()}.csv"
        if not file_path.exists():
            return None
        df = pd.read_csv(file_path, usecols=lambda column: str(column).strip().upper() in {"GAME_ID", "TEAM_ABBREVIATION"})
        if df is None or df.empty:
            return None
        df.columns = [str(column).strip().upper() for column in df.columns]
        if not {"GAME_ID", "TEAM_ABBREVIATION"}.issubset(set(df.columns)):
            return None
        df["TEAM_ABBREVIATION"] = df["TEAM_ABBREVIATION"].astype(str).str.upper().str.strip()
        grouped = df[df["TEAM_ABBREVIATION"].isin({str(home_tri).upper().strip(), str(away_tri).upper().strip()})].dropna(subset=["GAME_ID"]).groupby("GAME_ID")["TEAM_ABBREVIATION"].nunique()
        candidates = grouped[grouped >= 2].index.tolist()
        if not candidates:
            return None
        candidate = candidates[0]
        return str(int(float(candidate))) if str(candidate).strip() else None
    except Exception:
        return None


def _team_players_from_processed_boxscores_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str, team_tri: str, game_id: str | None = None):
    import pandas as pd

    try:
        file_path = processed_root / f"boxscores_{str(date_str).strip()}.csv"
        if not file_path.exists():
            return pd.DataFrame()
        df = pd.read_csv(file_path)
        if df is None or df.empty:
            return pd.DataFrame()
        df = df.copy()
        df["TEAM_ABBREVIATION"] = df.get("TEAM_ABBREVIATION", "").astype(str).str.upper().str.strip()
        df["PLAYER_NAME"] = df.get("PLAYER_NAME", "").astype(str).str.strip()
        df["game_id"] = pd.to_numeric(df.get("game_id"), errors="coerce")
        home = str(home_tri or "").strip().upper()
        away = str(away_tri or "").strip().upper()
        team = str(team_tri or "").strip().upper()
        opp = str(away if team == home else home)
        gid = None
        try:
            if game_id is not None and str(game_id).strip() and str(game_id).lower() != "nan":
                gid = int(float(game_id))
        except Exception:
            gid = None
        if gid is None:
            g = df[df["TEAM_ABBREVIATION"].isin([home, away])].dropna(subset=["game_id"]).copy()
            if not g.empty:
                by = g.groupby("game_id")["TEAM_ABBREVIATION"].nunique()
                cand = by[by >= 2].index.tolist()
                if cand:
                    gid = int(float(cand[0]))
        if gid is None:
            return pd.DataFrame()
        team_df = df[(df["game_id"] == gid) & (df["TEAM_ABBREVIATION"] == team)].copy()
        if team_df.empty:
            return pd.DataFrame()
        if "MIN" in team_df.columns:
            try:
                team_df["MIN"] = pd.to_numeric(team_df["MIN"], errors="coerce").fillna(0.0)
                team_df = team_df[team_df["MIN"] > 0].copy()
            except Exception:
                pass
        if team_df.empty:
            return pd.DataFrame()
        out = pd.DataFrame({
            "player_id": pd.to_numeric(team_df.get("PLAYER_ID"), errors="coerce"),
            "player_name": team_df["PLAYER_NAME"],
            "team": team,
            "opponent": opp,
            "position": team_df.get("START_POSITION", "").map(_normalize_position_local) if "START_POSITION" in team_df.columns else "",
            "playing_today": True,
        })
        out = out.dropna(subset=["player_name"]).copy()
        out["player_name"] = out["player_name"].astype(str).str.strip()
        return out[out["player_name"].ne("")].drop_duplicates(subset=["player_name", "team"], keep="last")
    except Exception:
        return pd.DataFrame()


def _team_players_from_processed_rosters_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str, team_tri: str):
    import pandas as pd
    import numpy as np

    try:
        team = str(team_tri or "").strip().upper()
        home = str(home_tri or "").strip().upper()
        away = str(away_tri or "").strip().upper()
        if not team:
            return pd.DataFrame()
        opp = str(away if team == home else home)
        season = None
        try:
            date_value = pd.to_datetime(str(date_str), errors="coerce")
            if pd.notna(date_value):
                start_year = int(date_value.year) if int(date_value.month) >= 7 else int(date_value.year) - 1
                season = f"{start_year}-{str(start_year + 1)[-2:]}"
        except Exception:
            season = None
        roster_path = _pick_rosters_file_local(processed_root=processed_root, season=season)
        if roster_path is None or (not roster_path.exists()):
            return pd.DataFrame()
        df = pd.read_csv(roster_path)
        if df is None or df.empty:
            return pd.DataFrame()
        cols = {str(column).upper(): column for column in df.columns}
        pid_col = cols.get("PLAYER_ID")
        name_col = cols.get("PLAYER") or cols.get("PLAYER_NAME")
        tri_col = cols.get("TEAM_ABBREVIATION")
        pos_col = cols.get("POSITION") or cols.get("START_POSITION")
        if not (name_col and tri_col):
            return pd.DataFrame()
        tmp = df[[column for column in [pid_col, name_col, tri_col, pos_col] if column]].copy()
        tmp[tri_col] = tmp[tri_col].astype(str).str.upper().str.strip()
        tmp = tmp[tmp[tri_col] == team].copy()
        if tmp.empty:
            return pd.DataFrame()
        
        # Load active players from league_status if available
        active_players = set()
        try:
            league_status_path = processed_root / f"league_status_{str(date_str).strip()}.csv"
            if league_status_path.exists():
                ldf = pd.read_csv(league_status_path)
                if ldf is not None and not ldf.empty:
                    cols_ls = {str(column).upper(): column for column in ldf.columns}
                    name_col_ls = cols_ls.get("PLAYER_NAME") or cols_ls.get("PLAYER")
                    team_col_ls = cols_ls.get("TEAM_ABBREVIATION") or cols_ls.get("TEAM")
                    playing_col_ls = cols_ls.get("PLAYING_TODAY") or cols_ls.get("PLAYING")
                    if name_col_ls and team_col_ls:
                        tmp_ls = ldf.copy()
                        tmp_ls[team_col_ls] = tmp_ls[team_col_ls].astype(str).str.upper().str.strip()
                        tmp_ls = tmp_ls[tmp_ls[team_col_ls] == team].copy()
                        if playing_col_ls and not tmp_ls.empty:
                            pt = tmp_ls[playing_col_ls].astype(str).str.strip().str.lower()
                            tmp_ls = tmp_ls[pt.isin({"1", "true", "t", "yes", "y"})].copy()
                        active_players = {_norm_name_key(str(value).strip()) for value in tmp_ls[name_col_ls].astype(str).tolist() if str(value).strip()}
        except Exception:
            pass
        
        out = pd.DataFrame({
            "player_id": pd.to_numeric(tmp[pid_col], errors="coerce") if pid_col else np.nan,
            "player_name": tmp[name_col].astype(str).str.strip(),
            "team": team,
            "opponent": opp,
            "position": tmp[pos_col].map(_normalize_position_local) if pos_col else "",
            "playing_today": pd.Series(
                [_norm_name_key(str(pname).strip()) in active_players if active_players else True 
                 for pname in tmp[name_col].astype(str)],
                index=tmp.index
            ),
        })
        out = out.dropna(subset=["player_name"]).copy()
        out = out[out["player_name"].astype(str).str.strip().ne("")].copy()
        return out.drop_duplicates(subset=["player_name", "team"], keep="last")
    except Exception:
        return pd.DataFrame()


def _filter_team_players_against_processed_roster_local(*, processed_root: Path, team_df, date_str: str, home_tri: str, away_tri: str, team_tri: str, min_keep: int = 5):
    import pandas as pd

    if team_df is None or getattr(team_df, "empty", True):
        return pd.DataFrame() if team_df is None else team_df
    try:
        def _league_status_allowed_names() -> set[str]:
            try:
                file_path = processed_root / f"league_status_{str(date_str).strip()}.csv"
                if not file_path.exists():
                    return set()
                ldf = pd.read_csv(file_path, usecols=lambda column: str(column).strip().lower() in {"player_name", "team", "playing_today"})
                if ldf is None or ldf.empty:
                    return set()
                cols = {str(column).strip().lower(): column for column in ldf.columns}
                name_col = cols.get("player_name")
                team_col = cols.get("team")
                if not (name_col and team_col):
                    return set()
                tmp = ldf.copy()
                tmp[team_col] = tmp[team_col].astype(str).str.upper().str.strip()
                tmp[name_col] = tmp[name_col].astype(str).str.strip()
                tmp = tmp[(tmp[team_col] == str(team_tri or "").strip().upper()) & tmp[name_col].ne("")].copy()
                pt_col = cols.get("playing_today")
                if pt_col and not tmp.empty:
                    pt = tmp[pt_col].astype(str).str.strip().str.lower()
                    tmp = tmp[pt.isin({"1", "true", "t", "yes", "y"})].copy()
                return {_norm_name_key(value) for value in tmp[name_col].astype(str).tolist() if str(value).strip()}
            except Exception:
                return set()
        roster = _team_players_from_processed_rosters_local(processed_root=processed_root, date_str=str(date_str), home_tri=str(home_tri), away_tri=str(away_tri), team_tri=str(team_tri))
        if roster is None or roster.empty:
            return team_df
        out = team_df.copy()
        roster_names = [str(value).strip() for value in roster.get("player_name", pd.Series(dtype=str)).astype(str).tolist() if str(value).strip()]
        allowed_names = {_norm_name_key(value) for value in roster_names}
        allowed_names |= _league_status_allowed_names()
        if not allowed_names:
            return team_df
        names = out.get("player_name", pd.Series(["" for _ in range(len(out))], index=out.index)).astype(str)
        keep = names.map(_norm_name_key).isin(allowed_names)
        # ONE PLAYER, ONE ROSTER MATCH (lane nba-roster-filter-name-key). `_norm_name_key` keeps periods, so it strips
        # " JR" but not " JR.". Measured on the fleet, 2026-11-08 MIA @ SAC: the pool row is the 2026-27 player_logs
        # spelling "Bobby Portis Jr." and rosters_2026-27.csv has "Bobby Portis". The PLAYER_ID is 1626171 on both
        # sides. This filter dropped him, the only drop on the slate. He played 20 minutes, had 6-7 served live prop
        # rows and got no Live proj. "Terrence Shannon Jr" (logs) against "Terrence Shannon Jr." (roster) is the same
        # split. So a row is also on the roster when its stats.nba id is on this team's roster, or when its name
        # matches under the engine's punctuation- and suffix-blind `normalize_player_name_key`. Both checks only add
        # rows, so no player this filter kept before is dropped now.
        try:
            from syndicate.features.basketball_engine.orchestrator.player_names import normalize_player_name_key

            allowed_canon = {key for key in (normalize_player_name_key(value) for value in roster_names) if key}
            if allowed_canon:
                keep = keep | names.map(normalize_player_name_key).isin(allowed_canon)
            if "player_id" in roster.columns and "player_id" in out.columns:
                allowed_ids = {float(pid) for pid in pd.to_numeric(roster["player_id"], errors="coerce").dropna().tolist() if float(pid) > 0}
                if allowed_ids:
                    keep = keep | pd.to_numeric(out["player_id"], errors="coerce").isin(allowed_ids)
        except Exception as exc:  # noqa: BLE001 -- the widened match must never take the filter down
            print(f"[basketball_roster_filter] ROSTER_FILTER_WIDEN_FAILED team={str(team_tri).upper()} {type(exc).__name__}: {str(exc)[:160]}", flush=True)
        kept = out[keep].copy()
        if len(kept) >= int(max(1, min_keep)):
            dropped = [str(value) for value in names[~keep].tolist() if str(value).strip()]
            if dropped:
                print(f"[basketball_roster_filter] ROSTER_FILTER_DROPPED date={str(date_str)[:10]} team={str(team_tri).upper()} "
                      f"n={len(dropped)} names={dropped[:8]}", flush=True)
            return kept.reset_index(drop=True)
        return team_df
    except Exception:
        return team_df


def _team_players_from_espn_boxscore_local(*, processed_root: Path, league_code: str, date_str: str, home_tri: str, away_tri: str, team_tri: str, event_id: str | None = None):
    import pandas as pd

    try:
        resolved_event_id = str(event_id or "").strip() or (
            _espn_event_id_for_matchup_local(
                processed_root=processed_root,
                date_str=str(date_str),
                home_tri=str(home_tri),
                away_tri=str(away_tri),
                league_code=league_code,
            )
            or ""
        )
        if not resolved_event_id:
            return pd.DataFrame()
        summary = _espn_summary_local(processed_root=processed_root, event_id=resolved_event_id, league_code=league_code)
        box = (summary or {}).get("boxscore") or {}
        teams = box.get("players") or []
        if not isinstance(teams, list) or not teams:
            return pd.DataFrame()

        target_team = str(team_tri or "").strip().upper()
        rows: list[dict[str, Any]] = []
        for team_payload in teams:
            team = (team_payload or {}).get("team") or {}
            team_abbr = str(team.get("abbreviation") or "").strip().upper()
            resolved_team_tri = _espn_to_tri_local(team_abbr, league_code=league_code) if team_abbr else ""
            if target_team and resolved_team_tri != target_team:
                continue
            stats_groups = (team_payload or {}).get("statistics") or []
            if not isinstance(stats_groups, list):
                continue
            for group in stats_groups:
                athletes = (group or {}).get("athletes") or []
                if not isinstance(athletes, list):
                    continue
                for athlete_payload in athletes:
                    athlete = (athlete_payload or {}).get("athlete") or {}
                    player_name = str(athlete.get("displayName") or "").strip()
                    if not player_name:
                        continue
                    player_id = str(athlete.get("id") or "").strip()
                    rows.append(
                        {
                            "player_name": player_name,
                            "player_id": player_id or None,
                            "team": resolved_team_tri or target_team,
                            "team_tri": resolved_team_tri or target_team,
                        }
                    )
        if not rows:
            return pd.DataFrame()
        out = pd.DataFrame(rows)
        out["player_name"] = out["player_name"].astype(str).str.strip()
        out = out[out["player_name"].ne("")].copy()
        out = out.drop_duplicates(subset=["team_tri", "player_name"], keep="last")
        return out.reset_index(drop=True)
    except Exception:
        return pd.DataFrame()


def _espn_name_to_id_map_for_game_local(*, smart_sim_module, date_str: str, home_tri: str, away_tri: str, event_id: str | None = None) -> dict[tuple[str, str], str]:
    import pandas as pd

    clean_id_str = getattr(smart_sim_module, "_clean_id_str")
    norm_player_key = getattr(smart_sim_module, "_norm_player_key", _norm_name_key)
    source_paths = getattr(smart_sim_module, "paths")

    if not str(event_id or "").strip() and not str(date_str or "").strip():
        return {}

    def _from_native_player_checks(lookback_days: int = 120) -> dict[tuple[str, str], str]:
        """(team, name key) -> ESPN athlete id from the native rotation producer's per-game player checks
        (`rotation_stints/player_checks_<date>.csv`, scripts/build_basketball_rotation_stints.py).

        Lane basketball-native-live-state, 2026-10-09: for a PREGAME game ESPN has no box yet. Measured on
        the fleet: the map came back EMPTY for 2026-10-10 TOR v LAC and ATL v IND, so every pregame
        rotation-history call refused with `no_espn_name_map`. Newest game wins per (team, name).

        Lane nba-pregame-lineup-pools, 2026-10-12: this is now the ONLY fallback. The vendored
        `pbp_espn_history.csv` reader that sat under it was removed: over every game with native player
        checks on the fleet, pregame (D-1) map per game, it added 0 keys for players who played (WNBA
        0/7,399 over 366 games; NBA 0/31,936 over 1,434 -- NBA holds only the .parquet, which it never read).
        """
        try:
            checks_dir = source_paths.data_processed / "rotation_stints"
            if not checks_dir.is_dir():
                return {}
            cutoff = pd.to_datetime(str(date_str), errors="coerce")
            if pd.isna(cutoff):
                return {}
            start = cutoff - pd.Timedelta(days=int(lookback_days))
            teams = {str(t or "").upper().strip() for t in (home_tri, away_tri)} - {""}
            frames = []
            for fp in sorted(checks_dir.glob("player_checks_*.csv")):
                day = pd.to_datetime(fp.stem.rsplit("_", 1)[-1], errors="coerce")
                if pd.isna(day) or day < start or day > cutoff:
                    continue
                df = pd.read_csv(fp, usecols=["date", "team", "player_id", "player_name"], dtype=str)
                df["team"] = df["team"].astype(str).str.upper().str.strip()
                frames.append(df[df["team"].isin(list(teams))] if teams else df)
            if not frames:
                return {}
            combo = pd.concat(frames, ignore_index=True).sort_values(["date"], kind="stable")
            out: dict[tuple[str, str], str] = {}
            for _, row in combo.iterrows():
                key = str(norm_player_key(row.get("player_name")) or "").upper().strip()
                player_id = clean_id_str(row.get("player_id"))
                if row["team"] and key and player_id:
                    out[(row["team"], key)] = player_id
            return out
        except Exception:
            return {}

    def _fallback() -> dict[tuple[str, str], str]:
        return _from_native_player_checks()

    try:
        eid = str(event_id or "").strip() or (
            _espn_event_id_for_matchup_local(
                processed_root=source_paths.data_processed,
                date_str=str(date_str),
                home_tri=str(home_tri),
                away_tri=str(away_tri),
                league_code=_league_code_from_source_root_local(source_paths.root),
            )
            or ""
        )
        if not eid:
            return _fallback()
        summary = _espn_summary_local(
            processed_root=source_paths.data_processed,
            event_id=eid,
            league_code=_league_code_from_source_root_local(source_paths.root),
        )
        box = (summary or {}).get("boxscore") or {}
        teams = box.get("players") or []
        if not isinstance(teams, list) or not teams:
            return _fallback()

        out: dict[tuple[str, str], str] = {}
        for team_payload in teams:
            team = (team_payload or {}).get("team") or {}
            team_abbr = str(team.get("abbreviation") or "").strip().upper()
            team_tri = _espn_to_tri_local(team_abbr, league_code=_league_code_from_source_root_local(source_paths.root)) if team_abbr else ""
            stats_groups = (team_payload or {}).get("statistics") or []
            if not isinstance(stats_groups, list) or not stats_groups:
                continue
            group0 = stats_groups[0] or {}
            athletes = group0.get("athletes") or []
            if not isinstance(athletes, list):
                continue

            for athlete_payload in athletes:
                if not isinstance(athlete_payload, dict):
                    continue
                athlete = athlete_payload.get("athlete") or {}
                player_id = clean_id_str(athlete.get("id"))
                name = str(athlete.get("displayName") or "").strip()
                if not player_id or not name or not team_tri:
                    continue
                key = norm_player_key(name)
                if not key:
                    continue
                out[(str(team_tri).upper().strip(), str(key).upper().strip())] = player_id
        return out or _fallback()
    except Exception:
        return _fallback()


def _rotation_sim_minutes_from_history_local(*, smart_sim_module, league_code: str, team_df, date_str: str, home_tri: str, away_tri: str, team_tri: str, lookback_days: int = 28):
    import numpy as np
    import pandas as pd

    read_hist_any = getattr(smart_sim_module, "_read_hist_any")
    roll_minutes_unscaled = getattr(smart_sim_module, "_roll_minutes_unscaled")
    regularize_rotation_minutes = getattr(smart_sim_module, "_regularize_rotation_minutes")
    minutes_caps_from_team_df = getattr(smart_sim_module, "_minutes_caps_from_team_df")
    cap_and_redistribute_minutes = getattr(smart_sim_module, "_cap_and_redistribute_minutes")
    rotation_minutes_signal_guardrail = getattr(smart_sim_module, "_rotation_minutes_signal_guardrail")
    clean_id_str = getattr(smart_sim_module, "_clean_id_str")
    norm_player_key = getattr(smart_sim_module, "_norm_player_key", _norm_name_key)
    source_paths = getattr(smart_sim_module, "paths")

    league = _league_for_code_local(league_code)
    diag: dict[str, Any] = {
        "attempted": True,
        "applied": False,
        "source": "history",
        "team": str(team_tri).upper().strip(),
        "lookback_days": int(lookback_days),
    }
    if team_df is None or getattr(team_df, "empty", True):
        diag["reason"] = "empty_players"
        return None, None, None, diag

    team_u = str(team_tri or "").strip().upper()
    if not team_u:
        diag["reason"] = "missing_team"
        return None, None, None, diag

    st_hist = read_hist_any(
        source_paths.data_processed / "rotation_stints_history.parquet",
        source_paths.data_processed / "rotation_stints_history.csv",
    )
    if st_hist is None or st_hist.empty:
        diag["reason"] = "no_rotation_stints_history"
        return None, None, None, diag

    need = {"team", "duration_sec", "lineup_player_ids"}
    if not need.issubset(set(st_hist.columns)):
        diag["reason"] = "history_missing_columns"
        diag["missing_cols"] = sorted(list(need - set(st_hist.columns)))
        return None, None, None, diag

    st = st_hist.copy()
    st["team"] = st["team"].astype(str).str.upper().str.strip()
    st = st[st["team"] == team_u].copy()
    if st.empty:
        diag["reason"] = "team_not_in_history"
        return None, None, None, diag

    if "date" in st.columns:
        try:
            cutoff = pd.to_datetime(str(date_str), errors="coerce")
            if pd.notna(cutoff):
                start = cutoff - pd.Timedelta(days=int(lookback_days))
                st["date"] = pd.to_datetime(st["date"], errors="coerce")
                st = st[(st["date"].notna()) & (st["date"] >= start) & (st["date"] < cutoff)].copy()
        except Exception:
            pass

    # NBA season-phase guard (lane nba-season-phase; function loaned by basketball-injury-exclusion-reinclusion,
    # 284a15c8). On opening night the 28-day window above is 100% preseason, where starters play ~20 minutes, so
    # stints from another phase must not shape a regular-season rotation. Same-phase dates only; a preseason or
    # unknown-phase slate keeps nothing; if the phase check itself fails, nothing is kept (never permissive).
    if str(league_code or "").strip().lower() == "nba" and "date" in st.columns and not st.empty:
        try:
            from syndicate.features.shared.nba_season_phase import same_phase_date_filter

            ok = same_phase_date_filter(str(date_str), processed_root=getattr(source_paths, "data_processed", None))
            days = pd.to_datetime(st["date"], errors="coerce").dt.strftime("%Y-%m-%d")
            keep_days = {d for d in days.dropna().unique() if ok(d)}
            before = len(st)
            st = st[days.isin(keep_days)].copy()
            diag["phase_filtered_rows"] = int(before - len(st))
            diag["slate_phase"] = getattr(ok, "slate_phase", None)
        except Exception:
            st = st.iloc[0:0].copy()
            diag["phase_filter_error"] = True

    if st.empty:
        diag["reason"] = "no_recent_history"
        return None, None, None, diag

    name_to_id = _espn_name_to_id_map_for_game_local(
        smart_sim_module=smart_sim_module,
        date_str=str(date_str),
        home_tri=str(home_tri),
        away_tri=str(away_tri),
        event_id=None,
    )
    if not name_to_id:
        diag["reason"] = "no_espn_name_map"
        return None, None, None, diag

    tmp = team_df.copy().reset_index(drop=True)
    tmp["_pkey"] = tmp.get("player_name", pd.Series(["" for _ in range(len(tmp))])).map(norm_player_key)
    tmp["_espn_id"] = tmp["_pkey"].map(lambda key: name_to_id.get((team_u, str(key).upper().strip()), ""))
    tmp["_espn_id"] = tmp["_espn_id"].astype(str).replace({"nan": "", "None": ""}).str.strip()

    st2 = st[["team", "duration_sec", "lineup_player_ids"]].copy()
    st2["duration_sec"] = pd.to_numeric(st2["duration_sec"], errors="coerce").fillna(0.0)
    st2["player_id"] = st2["lineup_player_ids"].astype(str).str.split(";")
    st2 = st2.explode("player_id")
    st2["player_id"] = st2["player_id"].map(clean_id_str)
    st2 = st2[st2["player_id"].astype(str).str.len() > 0]
    if st2.empty:
        diag["reason"] = "no_player_ids_in_history"
        return None, None, None, diag

    mins_df = st2.groupby(["team", "player_id"], as_index=False)["duration_sec"].sum()
    mins_df["minutes"] = mins_df["duration_sec"].astype(float) / 60.0
    mins_df = mins_df[mins_df["team"].astype(str).str.upper().str.strip() == team_u].copy()
    if mins_df.empty:
        diag["reason"] = "no_minutes_from_history"
        return None, None, None, diag

    mins_df["minutes"] = pd.to_numeric(mins_df["minutes"], errors="coerce").fillna(0.0).astype(float)
    total_hist = float(mins_df["minutes"].sum())
    if not np.isfinite(total_hist) or total_hist <= 0:
        diag["reason"] = "bad_history_total_minutes"
        return None, None, None, diag
    mins_df["minutes_scaled"] = mins_df["minutes"] * (float(league.regulation_team_minutes) / total_hist)
    id_to_min = dict(zip(mins_df["player_id"].astype(str), mins_df["minutes_scaled"].astype(float)))

    base_w = roll_minutes_unscaled(tmp, date_str=str(date_str), team_tri=team_u)
    sim_min = pd.Series([0.0] * len(tmp), index=tmp.index, dtype=float)
    espn_ids = tmp["_espn_id"].astype(str)
    have = espn_ids.str.len() > 0

    mapped_players = 0
    mapped_minutes_sum = 0.0
    for pid in sorted(set(espn_ids[have].tolist())):
        minutes = float(id_to_min.get(str(pid), 0.0))
        if minutes <= 0:
            continue
        idx = tmp.index[espn_ids == pid]
        if len(idx) == 0:
            continue
        weights = base_w.loc[idx].astype(float)
        weight_sum = float(weights.sum())
        if not np.isfinite(weight_sum) or weight_sum <= 0:
            alloc = pd.Series([minutes / float(len(idx))] * len(idx), index=idx, dtype=float)
        else:
            alloc = (weights / weight_sum) * minutes
        sim_min.loc[idx] = alloc.astype(float)
        mapped_players += int(len(idx))
        mapped_minutes_sum += float(alloc.sum())

    leftover = float(float(league.regulation_team_minutes) - mapped_minutes_sum)
    if leftover > 1e-6:
        weights = base_w.astype(float).clip(lower=0.0)
        weight_sum = float(weights.sum())
        if (not np.isfinite(weight_sum)) or weight_sum <= 0:
            sim_min = sim_min + (float(leftover) / float(max(1, len(sim_min))))
        else:
            sim_min = sim_min + ((weights / weight_sum) * float(leftover))

    total_sim = float(sim_min.sum())
    if np.isfinite(total_sim) and total_sim > 0:
        sim_min = sim_min * (float(league.regulation_team_minutes) / total_sim)

    mapped_frac = float(mapped_minutes_sum) / float(league.regulation_team_minutes) if np.isfinite(mapped_minutes_sum) else 0.0
    sim_min, reg_diag = regularize_rotation_minutes(
        tmp,
        sim_min,
        date_str=str(date_str),
        team_tri=team_u,
        mapped_minutes_frac=mapped_frac,
    )

    caps = minutes_caps_from_team_df(tmp, base_minutes=sim_min)
    sim_min = cap_and_redistribute_minutes(sim_min, total_target=league.regulation_team_minutes, cap=caps, iters=12)

    signal_guard = rotation_minutes_signal_guardrail(
        tmp,
        sim_min,
        date_str=str(date_str),
        team_tri=team_u,
    )
    if not bool(signal_guard.get("ok", True)):
        diag["applied"] = False
        diag["reason"] = str(signal_guard.get("reason") or "rotation_minutes_conflict_with_current_signals")
        diag["signal_guard"] = signal_guard
        return None, None, None, diag

    lineup_pool: list[list[int]] = []
    lineup_w: list[float] = []
    try:
        if {"lineup_player_ids", "duration_sec"}.issubset(set(st.columns)):
            s2 = st.copy()
            s2["duration_sec"] = pd.to_numeric(s2["duration_sec"], errors="coerce").fillna(0.0).astype(float)
            for _, row in s2.iterrows():
                lineup = str(row.get("lineup_player_ids") or "").strip()
                if not lineup:
                    continue
                pids = [pid.strip() for pid in lineup.split(";") if pid.strip()]
                if len(pids) < 5:
                    continue
                idxs: list[int] = []
                for pid in pids:
                    candidates = tmp.index[tmp["_espn_id"].astype(str) == str(pid)].tolist()
                    if candidates:
                        idxs.append(int(candidates[0]))
                idxs_unique = list(dict.fromkeys(idxs))
                if len(idxs_unique) == 5:
                    weight = float(row.get("duration_sec") or 0.0)
                    if weight > 0:
                        lineup_pool.append([int(value) for value in idxs_unique])
                        lineup_w.append(weight)
    except Exception:
        lineup_pool = []
        lineup_w = []

    diag["history_rows"] = int(len(st))
    diag["mapped_players"] = int(mapped_players)
    diag["mapped_minutes"] = float(mapped_minutes_sum)
    diag["expected_minutes_coverage"] = float(reg_diag.get("exp_cov", 0.0))
    diag["regularization_blend"] = float(reg_diag.get("blend", 0.0))
    diag["leftover_minutes"] = float(max(0.0, leftover))
    diag["lineup_pool_n"] = int(len(lineup_pool))
    diag["minutes_cap_mean"] = float(np.mean(caps.to_numpy(dtype=float))) if len(caps) else None
    diag["minutes_cap_max"] = float(np.max(caps.to_numpy(dtype=float))) if len(caps) else None

    try:
        total_target = float(league.regulation_team_minutes)
        mapped_ids = [pid for pid in sorted(set(espn_ids[have].tolist())) if float(id_to_min.get(str(pid), 0.0)) > 0.0]
        mapped_id_n = int(len(mapped_ids))
        frac = float(mapped_minutes_sum) / float(max(1e-6, total_target))
        diag["mapped_id_n"] = mapped_id_n
        diag["mapped_minutes_frac"] = frac
        if mapped_id_n < 5 or frac < 0.50 or int(len(lineup_pool)) < 5:
            diag["applied"] = False
            diag["reason"] = "rotation_mapping_too_sparse"
            return None, None, None, diag
    except Exception:
        diag["applied"] = False
        diag["reason"] = str(diag.get("reason") or "rotation_mapping_guard_failed")
        return None, None, None, diag

    diag["applied"] = True
    diag["sim_minutes_sum"] = float(sim_min.sum())
    lineup_weights = np.asarray(lineup_w, dtype=float) if lineup_w else None
    return sim_min.astype(float), (lineup_pool if lineup_pool else None), lineup_weights, diag


def _rotation_sim_minutes_for_team_local(*, smart_sim_module, league_code: str, team_df, date_str: str, home_tri: str, away_tri: str, team_tri: str, side: str, game_id: str | None):
    read_rotation_stints = getattr(smart_sim_module, "_read_rotation_stints")
    build_player_minutes_from_stints = getattr(smart_sim_module, "_build_player_minutes_from_stints")
    roll_minutes_unscaled = getattr(smart_sim_module, "_roll_minutes_unscaled")
    regularize_rotation_minutes = getattr(smart_sim_module, "_regularize_rotation_minutes")
    minutes_caps_from_team_df = getattr(smart_sim_module, "_minutes_caps_from_team_df")
    cap_and_redistribute_minutes = getattr(smart_sim_module, "_cap_and_redistribute_minutes")

    import numpy as np
    import pandas as pd

    league = _league_for_code_local(league_code)
    diag: dict[str, Any] = {
        "attempted": True,
        "applied": False,
        "side": str(side).lower().strip(),
        "team": str(team_tri).upper().strip(),
        "game_id": str(game_id or "").strip(),
    }
    if team_df is None or getattr(team_df, "empty", True):
        diag["reason"] = "empty_players"
        return None, None, None, diag

    gid = str(game_id or "").strip()
    if not gid:
        sim_min, lineups, lw, diag2 = _rotation_sim_minutes_from_history_local(
            smart_sim_module=smart_sim_module,
            league_code=league_code,
            team_df=team_df,
            date_str=date_str,
            home_tri=home_tri,
            away_tri=away_tri,
            team_tri=team_tri,
        )
        try:
            diag2["fallback_reason"] = "missing_game_id"
        except Exception:
            pass
        return sim_min, lineups, lw, diag2

    stints = read_rotation_stints(gid, side=side)
    if stints is None or stints.empty:
        sim_min, lineups, lw, diag2 = _rotation_sim_minutes_from_history_local(
            smart_sim_module=smart_sim_module,
            league_code=league_code,
            team_df=team_df,
            date_str=date_str,
            home_tri=home_tri,
            away_tri=away_tri,
            team_tri=team_tri,
            lookback_days=28,
        )
        diag.update({key: value for key, value in (diag2 or {}).items() if key not in {"attempted", "team"}})
        if diag.get("applied"):
            return sim_min, lineups, lw, diag
        diag["reason"] = str(diag.get("reason") or "missing_stints_file")
        return None, None, None, diag

    eid = ""
    try:
        if "event_id" in stints.columns:
            eid = str(stints["event_id"].dropna().astype(str).head(1).iloc[0] or "").strip()
            if eid:
                diag["event_id"] = eid
    except Exception:
        eid = ""

    mins_df = build_player_minutes_from_stints(stints)
    if mins_df is None or mins_df.empty:
        diag["reason"] = "no_minutes_from_stints"
        return None, None, None, diag

    team_u = str(team_tri or "").strip().upper()
    mins_df = mins_df[mins_df["team"].astype(str).str.upper().str.strip() == team_u].copy()
    if mins_df.empty:
        diag["reason"] = "team_not_in_stints"
        return None, None, None, diag

    name_to_id = _espn_name_to_id_map_for_game_local(
        smart_sim_module=smart_sim_module,
        date_str=str(date_str),
        home_tri=str(home_tri),
        away_tri=str(away_tri),
        event_id=eid or None,
    )
    if not name_to_id:
        diag["reason"] = "no_espn_name_map"
        return None, None, None, diag

    tmp = team_df.copy().reset_index(drop=True)
    tmp["_pkey"] = tmp.get("player_name", pd.Series(["" for _ in range(len(tmp))])).map(_norm_name_key)
    tmp["_espn_id"] = tmp["_pkey"].map(lambda value: name_to_id.get((team_u, str(value).upper().strip()), ""))
    tmp["_espn_id"] = tmp["_espn_id"].astype(str).replace({"nan": "", "None": ""}).str.strip()

    mins_df["player_id"] = mins_df["player_id"].astype(str).map(lambda value: str(value or "").strip().removesuffix(".0") if str(value or "").strip().endswith(".0") else str(value or "").strip())
    mins_df["minutes"] = pd.to_numeric(mins_df["minutes"], errors="coerce").fillna(0.0).astype(float)
    total_raw = float(mins_df["minutes"].sum())
    diag["rotation_total_minutes_raw"] = total_raw
    if (not np.isfinite(total_raw)) or total_raw <= 0 or total_raw < (0.8 * float(league.regulation_team_minutes)) or total_raw > (1.42 * float(league.regulation_team_minutes)):
        # Was `rotation_sim_minutes_from_history(` -- an undefined name, so this branch raised NameError (lane
        # nba-pregame-lineup-pools, 2026-10-12). Reached only with a per-game stints file (non-pregame modes).
        sim_min, lineups, lw, diag2 = _rotation_sim_minutes_from_history_local(
            smart_sim_module=smart_sim_module,
            league_code=league_code,
            team_df=team_df,
            date_str=date_str,
            home_tri=home_tri,
            away_tri=away_tri,
            team_tri=team_tri,
            lookback_days=28,
        )
        diag.update({key: value for key, value in (diag2 or {}).items() if key not in {"attempted", "team"}})
        diag["applied"] = bool(diag.get("applied", False))
        diag["fallback_reason"] = "bad_rotation_total_minutes"
        diag["reason"] = str(diag.get("reason") or "bad_rotation_total_minutes")
        return sim_min, lineups, lw, diag

    mins_df["minutes_scaled"] = mins_df["minutes"] * (float(league.regulation_team_minutes) / float(total_raw))
    id_to_min = dict(zip(mins_df["player_id"].astype(str), mins_df["minutes_scaled"].astype(float)))
    total_target = float(league.regulation_team_minutes)
    diag["rotation_total_minutes"] = float(total_target)

    base_w = roll_minutes_unscaled(tmp, date_str=str(date_str), team_tri=team_u)
    sim_min = pd.Series([0.0] * len(tmp), index=tmp.index, dtype=float)
    espn_ids = tmp["_espn_id"].astype(str)
    have = espn_ids.str.len() > 0
    mapped_players = 0
    mapped_minutes_sum = 0.0
    for pid in sorted(set(espn_ids[have].tolist())):
        minutes = float(id_to_min.get(str(pid), 0.0))
        if minutes <= 0:
            continue
        idx = tmp.index[espn_ids == pid]
        if len(idx) == 0:
            continue
        weights = base_w.loc[idx].astype(float)
        weight_sum = float(weights.sum())
        if not np.isfinite(weight_sum) or weight_sum <= 0:
            alloc = pd.Series([minutes / float(len(idx))] * len(idx), index=idx, dtype=float)
        else:
            alloc = (weights / weight_sum) * minutes
        sim_min.loc[idx] = alloc.astype(float)
        mapped_players += int(len(idx))
        mapped_minutes_sum += float(alloc.sum())

    diag["mapped_players"] = int(mapped_players)
    diag["mapped_minutes"] = float(mapped_minutes_sum)
    leftover = float(total_target - mapped_minutes_sum)
    diag["leftover_minutes"] = float(leftover)
    if leftover > 1e-6:
        weights = base_w.astype(float).clip(lower=0.0)
        weight_sum = float(weights.sum())
        if (not np.isfinite(weight_sum)) or weight_sum <= 0:
            sim_min = sim_min + (float(leftover) / float(max(1, len(sim_min))))
        else:
            sim_min = sim_min + ((weights / weight_sum) * float(leftover))

    total_sim = float(sim_min.sum())
    if np.isfinite(total_target) and total_target > 0 and np.isfinite(total_sim) and total_sim > 0:
        sim_min = sim_min * (total_target / total_sim)

    mapped_frac = float(mapped_minutes_sum) / float(max(1e-6, total_target))
    sim_min, reg_diag = regularize_rotation_minutes(
        tmp,
        sim_min,
        date_str=str(date_str),
        team_tri=team_u,
        mapped_minutes_frac=mapped_frac,
    )
    caps = minutes_caps_from_team_df(tmp, base_minutes=sim_min)
    sim_min = cap_and_redistribute_minutes(sim_min, total_target=league.regulation_team_minutes, cap=caps, iters=12)

    lineup_pool: list[list[int]] = []
    lineup_w: list[float] = []
    try:
        if {"lineup_player_ids", "duration_sec"}.issubset(set(stints.columns)):
            s2 = stints.copy()
            s2["team"] = s2.get("team", "").astype(str).str.upper().str.strip()
            s2 = s2[s2["team"] == team_u].copy()
            s2["duration_sec"] = pd.to_numeric(s2["duration_sec"], errors="coerce").fillna(0.0).astype(float)
            for _, row in s2.iterrows():
                lineup = str(row.get("lineup_player_ids") or "").strip()
                if not lineup:
                    continue
                pids = [player_id.strip() for player_id in lineup.split(";") if player_id.strip()]
                if len(pids) < 5:
                    continue
                idxs: list[int] = []
                for pid in pids:
                    candidates = tmp.index[tmp["_espn_id"].astype(str) == str(pid)].tolist()
                    if candidates:
                        idxs.append(int(candidates[0]))
                deduped = list(dict.fromkeys(idxs))
                if len(deduped) == 5:
                    lineup_pool.append([int(value) for value in deduped])
                    lineup_w.append(float(row.get("duration_sec") or 0.0))
    except Exception:
        lineup_pool = []
        lineup_w = []

    diag["lineup_pool_n"] = int(len(lineup_pool))
    diag["expected_minutes_coverage"] = float(reg_diag.get("exp_cov", 0.0))
    diag["regularization_blend"] = float(reg_diag.get("blend", 0.0))
    diag["minutes_cap_mean"] = float(np.mean(caps.to_numpy(dtype=float))) if len(caps) else None
    diag["minutes_cap_max"] = float(np.max(caps.to_numpy(dtype=float))) if len(caps) else None
    try:
        mapped_ids = [pid for pid in sorted(set(espn_ids[have].tolist())) if float(id_to_min.get(str(pid), 0.0)) > 0.0]
        mapped_id_n = int(len(mapped_ids))
        frac = float(mapped_minutes_sum) / float(max(1e-6, total_target))
        diag["mapped_id_n"] = mapped_id_n
        diag["mapped_minutes_frac"] = frac
        if mapped_id_n < 5 or frac < 0.50 or int(len(lineup_pool)) < 5:
            diag["applied"] = False
            diag["reason"] = "rotation_mapping_too_sparse"
            return None, None, None, diag
    except Exception:
        diag["applied"] = False
        diag["reason"] = str(diag.get("reason") or "rotation_mapping_guard_failed")
        return None, None, None, diag

    diag["applied"] = True
    diag["sim_minutes_sum"] = float(sim_min.sum())
    lineup_weights = np.asarray(lineup_w, dtype=float) if lineup_w else None
    return sim_min.astype(float), (lineup_pool if lineup_pool else None), lineup_weights, diag


def _player_split_rate_context_local(*, smart_sim_module, date_str: str, team_tri: str, lookback_days: int = 120):
    import numpy as np
    import pandas as pd

    load_player_logs_processed = getattr(smart_sim_module, "_load_player_logs_processed")
    norm_player_key = getattr(smart_sim_module, "_norm_player_key", _norm_name_key)
    parse_min_to_float = getattr(smart_sim_module, "_parse_min_to_float")
    matchup_opponent = getattr(smart_sim_module, "_matchup_opponent")
    matchup_home_flag = getattr(smart_sim_module, "_matchup_home_flag")

    logs = load_player_logs_processed()
    if logs is None or getattr(logs, "empty", True):
        return pd.DataFrame()

    end = pd.to_datetime(str(date_str or ""), errors="coerce")
    if pd.isna(end):
        return pd.DataFrame()

    team_u = str(team_tri or "").strip().upper()
    if not team_u:
        return pd.DataFrame()

    name_col = "PLAYER_NAME" if "PLAYER_NAME" in logs.columns else ("player_name" if "player_name" in logs.columns else None)
    team_col = "TEAM_ABBREVIATION" if "TEAM_ABBREVIATION" in logs.columns else ("team" if "team" in logs.columns else None)
    date_col = "GAME_DATE" if "GAME_DATE" in logs.columns else None
    min_col = "MIN" if "MIN" in logs.columns else ("min" if "min" in logs.columns else None)
    if not name_col or not team_col or not date_col or not min_col:
        return pd.DataFrame()

    stat_cols = {
        "pts": "PTS",
        "reb": "REB",
        "ast": "AST",
        "threes": "FG3M",
        "stl": "STL",
        "blk": "BLK",
        "tov": "TOV",
    }

    keep_cols = [name_col, team_col, date_col, min_col]
    if "MATCHUP" in logs.columns:
        keep_cols.append("MATCHUP")
    for col in stat_cols.values():
        if col in logs.columns:
            keep_cols.append(col)

    ctx = logs[keep_cols].copy()
    ctx[team_col] = ctx[team_col].astype(str).str.upper().str.strip()
    ctx = ctx[ctx[team_col] == team_u].copy()
    if ctx.empty:
        return pd.DataFrame()

    ctx[date_col] = pd.to_datetime(ctx[date_col], errors="coerce")
    start = end - pd.Timedelta(days=int(max(14, lookback_days)))
    ctx = ctx[(ctx[date_col].notna()) & (ctx[date_col] >= start) & (ctx[date_col] < end)].copy()
    if ctx.empty:
        return pd.DataFrame()

    ctx["_pkey"] = ctx[name_col].map(norm_player_key)
    ctx["_min"] = ctx[min_col].map(parse_min_to_float)
    ctx = ctx[np.isfinite(ctx["_min"]) & (ctx["_min"] > 0.0)].copy()
    if ctx.empty:
        return pd.DataFrame()

    if "MATCHUP" in ctx.columns:
        ctx["_opp"] = ctx["MATCHUP"].map(matchup_opponent)
        ctx["_home"] = ctx["MATCHUP"].map(matchup_home_flag)
    else:
        ctx["_opp"] = ""
        ctx["_home"] = None

    for stat, col in stat_cols.items():
        if col in ctx.columns:
            vals = pd.to_numeric(ctx[col], errors="coerce").fillna(0.0).astype(float)
        else:
            vals = pd.Series([0.0] * len(ctx), index=ctx.index, dtype=float)
        ctx[f"_{stat}_pm"] = vals / ctx["_min"].where(ctx["_min"] > 0.0, other=np.nan)
        ctx[f"_{stat}_pm"] = ctx[f"_{stat}_pm"].replace([np.inf, -np.inf], np.nan)

    keep_out = ["_pkey", "_opp", "_home", "_min"] + [f"_{stat}_pm" for stat in stat_cols]
    return ctx[keep_out].copy()


def _player_career_opponent_rate_context_local(*, smart_sim_module, date_str: str, lookback_days: int = 720):
    import numpy as np
    import pandas as pd

    load_player_logs_processed = getattr(smart_sim_module, "_load_player_logs_processed")
    norm_player_key = getattr(smart_sim_module, "_norm_player_key", _norm_name_key)
    parse_min_to_float = getattr(smart_sim_module, "_parse_min_to_float")
    matchup_opponent = getattr(smart_sim_module, "_matchup_opponent")

    logs = load_player_logs_processed()
    if logs is None or getattr(logs, "empty", True):
        return pd.DataFrame()

    end = pd.to_datetime(str(date_str or ""), errors="coerce")
    if pd.isna(end):
        return pd.DataFrame()

    name_col = "PLAYER_NAME" if "PLAYER_NAME" in logs.columns else ("player_name" if "player_name" in logs.columns else None)
    date_col = "GAME_DATE" if "GAME_DATE" in logs.columns else None
    min_col = "MIN" if "MIN" in logs.columns else ("min" if "min" in logs.columns else None)
    if not name_col or not date_col or not min_col:
        return pd.DataFrame()

    stat_cols = {
        "pts": "PTS",
        "reb": "REB",
        "ast": "AST",
        "threes": "FG3M",
        "stl": "STL",
        "blk": "BLK",
        "tov": "TOV",
    }

    keep_cols = [name_col, date_col, min_col]
    if "MATCHUP" in logs.columns:
        keep_cols.append("MATCHUP")
    for col in stat_cols.values():
        if col in logs.columns:
            keep_cols.append(col)

    ctx = logs[keep_cols].copy()
    ctx[date_col] = pd.to_datetime(ctx[date_col], errors="coerce")
    start = end - pd.Timedelta(days=int(max(120, lookback_days)))
    ctx = ctx[(ctx[date_col].notna()) & (ctx[date_col] >= start) & (ctx[date_col] < end)].copy()
    if ctx.empty:
        return pd.DataFrame()

    ctx["_pkey"] = ctx[name_col].map(norm_player_key)
    ctx["_min"] = ctx[min_col].map(parse_min_to_float)
    ctx = ctx[np.isfinite(ctx["_min"]) & (ctx["_min"] > 0.0)].copy()
    if ctx.empty:
        return pd.DataFrame()

    if "MATCHUP" in ctx.columns:
        ctx["_opp"] = ctx["MATCHUP"].map(matchup_opponent)
    else:
        ctx["_opp"] = ""
    ctx["_opp"] = ctx["_opp"].astype(str).str.upper().str.strip()
    ctx = ctx[ctx["_opp"].ne("")].copy()
    if ctx.empty:
        return pd.DataFrame()

    for stat, col in stat_cols.items():
        if col in ctx.columns:
            vals = pd.to_numeric(ctx[col], errors="coerce").fillna(0.0).astype(float)
        else:
            vals = pd.Series([0.0] * len(ctx), index=ctx.index, dtype=float)
        ctx[f"_{stat}_pm"] = vals / ctx["_min"].where(ctx["_min"] > 0.0, other=np.nan)
        ctx[f"_{stat}_pm"] = ctx[f"_{stat}_pm"].replace([np.inf, -np.inf], np.nan)

    keep_out = ["_pkey", "_opp", "_min"] + [f"_{stat}_pm" for stat in stat_cols]
    return ctx[keep_out].copy()


def _opponent_position_rate_context_local(*, smart_sim_module, date_str: str, lookback_days: int = 120):
    import numpy as np
    import pandas as pd

    load_boxscores_history_processed = getattr(smart_sim_module, "_load_boxscores_history_processed")
    opponent_position_rate_context_from_player_logs = getattr(smart_sim_module, "_opponent_position_rate_context_from_player_logs")
    norm_player_key = getattr(smart_sim_module, "_norm_player_key", _norm_name_key)
    parse_min_to_float = getattr(smart_sim_module, "_parse_min_to_float")
    normalize_position = getattr(smart_sim_module, "_normalize_position")
    season_roster_positions = getattr(smart_sim_module, "_season_roster_positions")

    box = load_boxscores_history_processed()
    if box is None or getattr(box, "empty", True):
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)

    end = pd.to_datetime(str(date_str or ""), errors="coerce")
    if pd.isna(end):
        return pd.DataFrame()

    cols = {str(column).upper(): column for column in box.columns}
    gid_col = cols.get("GAME_ID") or cols.get("GAMEID")
    team_col = cols.get("TEAM_ABBREVIATION") or cols.get("TEAM")
    name_col = cols.get("PLAYER_NAME") or cols.get("PLAYER")
    date_col = cols.get("DATE") or cols.get("GAME_DATE")
    min_col = cols.get("MIN")
    pos_col = cols.get("START_POSITION") or cols.get("POSITION")
    pid_col = cols.get("PLAYER_ID")
    if not gid_col or not team_col or not name_col or not date_col or not min_col:
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)

    stat_cols = {
        "pts": cols.get("PTS"),
        "reb": cols.get("REB"),
        "ast": cols.get("AST"),
        "threes": cols.get("FG3M"),
        "stl": cols.get("STL"),
        "blk": cols.get("BLK"),
        "tov": cols.get("TOV"),
    }

    keep_cols = [column for column in [gid_col, team_col, name_col, date_col, min_col, pos_col, pid_col] if column]
    keep_cols.extend([column for column in stat_cols.values() if column])
    ctx = box[keep_cols].copy()
    ctx[date_col] = pd.to_datetime(ctx[date_col], errors="coerce")
    start = end - pd.Timedelta(days=int(max(21, lookback_days)))
    ctx = ctx[(ctx[date_col].notna()) & (ctx[date_col] >= start) & (ctx[date_col] < end)].copy()
    if ctx.empty:
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)

    ctx[team_col] = ctx[team_col].astype(str).str.upper().str.strip()
    ctx[gid_col] = pd.to_numeric(ctx[gid_col], errors="coerce")
    ctx["_pkey"] = ctx[name_col].map(norm_player_key)
    ctx["_min"] = ctx[min_col].map(parse_min_to_float)
    ctx = ctx[np.isfinite(ctx["_min"]) & (ctx["_min"] > 0.0) & ctx[gid_col].notna()].copy()
    if ctx.empty:
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)

    if pos_col:
        ctx["_pos"] = ctx[pos_col].map(normalize_position)
    else:
        ctx["_pos"] = ""

    roster_pos = season_roster_positions(date_str)
    if roster_pos is not None and not getattr(roster_pos, "empty", True):
        pid_lookup: dict[int, str] = {}
        try:
            for _, row in roster_pos.dropna(subset=["player_id"]).iterrows():
                pid_lookup[int(float(row["player_id"]))] = str(row.get("position") or "")
        except Exception:
            pid_lookup = {}
        team_key_lookup = {
            (str(row.get("team") or "").strip().upper(), str(row.get("_pkey") or "").strip().upper()): str(row.get("position") or "")
            for _, row in roster_pos.iterrows()
            if str(row.get("position") or "").strip()
        }

        missing = ctx["_pos"].eq("")
        if missing.any() and pid_col and pid_col in ctx.columns and pid_lookup:
            pid_vals = pd.to_numeric(ctx.loc[missing, pid_col], errors="coerce")
            mapped = pid_vals.map(lambda value: pid_lookup.get(int(float(value)), "") if pd.notna(value) else "")
            ctx.loc[missing, "_pos"] = mapped.fillna("")

        missing = ctx["_pos"].eq("")
        if missing.any() and team_key_lookup:
            ctx.loc[missing, "_pos"] = [
                team_key_lookup.get((str(team).strip().upper(), str(pkey).strip().upper()), "")
                for team, pkey in zip(ctx.loc[missing, team_col], ctx.loc[missing, "_pkey"])
            ]

    ctx = ctx[ctx["_pos"].isin({"G", "F", "C"})].copy()
    if ctx.empty:
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)

    matchup = ctx[[gid_col, team_col]].drop_duplicates().copy()
    opp_map = matchup.merge(matchup, on=gid_col, suffixes=("_team", "_opp"))
    opp_map = opp_map[opp_map[f"{team_col}_team"] != opp_map[f"{team_col}_opp"]].copy()
    opp_map = opp_map.drop_duplicates(subset=[gid_col, f"{team_col}_team"], keep="last")
    opp_map = opp_map.rename(columns={f"{team_col}_team": team_col, f"{team_col}_opp": "_opp"})[[gid_col, team_col, "_opp"]]
    ctx = ctx.merge(opp_map, on=[gid_col, team_col], how="left")
    ctx["_opp"] = ctx["_opp"].astype(str).str.upper().str.strip()
    ctx = ctx[ctx["_opp"].str.len().between(2, 4)].copy()
    if ctx.empty:
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)

    for stat, column in stat_cols.items():
        if column:
            values = pd.to_numeric(ctx[column], errors="coerce").astype(float)
        else:
            values = pd.Series([np.nan] * len(ctx), index=ctx.index, dtype=float)
        ctx[f"_{stat}_pm"] = values / ctx["_min"].where(ctx["_min"] > 0.0, other=np.nan)
        ctx[f"_{stat}_pm"] = ctx[f"_{stat}_pm"].replace([np.inf, -np.inf], np.nan)

    grouped = ctx.groupby(["_opp", "_pos"], dropna=False)
    agg_dict: dict[str, Any] = {"_min": "count"}
    for stat in stat_cols:
        agg_dict[f"_{stat}_pm"] = "mean"
    out = grouped.agg(agg_dict).reset_index().rename(columns={"_min": "_n"})
    if out is None or out.empty:
        return opponent_position_rate_context_from_player_logs(str(date_str or ""), lookback_days=lookback_days)
    return out


def _local_boxscore_geometry(league_code: str | None = None) -> tuple[int, int, int]:
    """(segment_seconds, minute_buckets_per_quarter, ot_seconds) for a league.

    `#478`. Derived from the league's own quarter length rather than
    hardcoded, because the vendored engine OVERRIDES its correctly-computed
    `seg_seconds` with whatever the box dict reports
    (`smart_sim.py:4174-4176`). A constant here silently becomes the
    engine's geometry.
    """
    league = _league_for_code_local(league_code)
    quarter_minutes = float(getattr(league, "quarter_minutes", 12.0) or 12.0)
    quarter_seconds = int(round(quarter_minutes * 60.0))
    if quarter_seconds <= 0:
        quarter_seconds = 12 * 60
    return max(1, quarter_seconds // 4), max(1, int(quarter_minutes)), 5 * 60


# THE POSSESSION ENGINE IS SYNDICATE'S  [2026-10-09, lane basketball-native-engine, plan P1 of
# docs/ai_context/basketball_live_native_plan.md].
#
# Every per-draw call the vendored `simulate_smart_game` makes reaches
# `syndicate.features.basketball_engine`. It no longer reaches
# `vendor/<pkg>_repo/src/<pkg>/sim/events.py`. Three things were deleted with the
# vendored route, and none of them comes back:
#   * `_import_real_events_module_local` / `_call_real_events_entrypoint_local`, which
#     imported the vendored module and patched its `_sample_lineup` global for the
#     duration of each call. The sampler is now a PARAMETER (`_sample_lineup_local`,
#     below), handed to the engine.
#   * The FLAT FALLBACK (`_local_simulate_pbp_game_boxscore` and its event-level twin).
#     It rounded the quarter means straight to a score, with zero per-sim variance,
#     and ran whenever the vendored import failed. A broken engine now FAILS the game
#     by name. It no longer publishes a degenerate distribution that looks like a sim.
#   * `_LOCAL_EVENTS_MODULE` and the fallback-only usage-weight port, which nothing else read.
#
# NO BEHAVIOUR CHANGE. The parity gate (scripts/basketball_engine_parity.py) replayed a
# corpus of REAL production engine calls, with each call's recorded RNG state, through
# both engines. Every leaf of every output was identical, and so was the RNG state
# after each call. The corpus size and the reading are in .syndicate/deploys.md.
_ENGINES_LOCAL: dict[str, Any] = {}


def _engine_for_league_local(league_code: str | None, league_params_overrides: tuple | None = None):
    """The league's possession engine (a `LeagueEngine`: switches as attributes, sampler bound).

    Code mapping is the vendored route's, unchanged: "wnba" -> WNBA, anything else -> NBA.
    Calibration tooling may set a switch on the returned object (`engine.BLOCK_MODE = ...`).
    That is process-local, exactly as setting the vendored module global was.
    """
    from syndicate.features.basketball_engine import league_params
    from syndicate.features.basketball_engine.league_engine import LeagueEngine

    code = "wnba" if str(league_code or "").strip().lower() == "wnba" else "nba"
    # `#473` (LOAN from basketball-native-engine, this no-stack section only; USER DECISION 2026-10-10, option A):
    # once NBA team ratings are fed, stacking team_adj eff_mult on the 95%-market-anchored points target counts team
    # quality twice, as WNBA found on 2026-10-01. Same-seed scratch A/B, 22 NBA games 10-03..10-10: stacked,
    # |published margin - market| 1.83 -> 4.57; not stacked 1.83 -> 1.67. Coupled to SYNDICATE_NBA_TEAM_INPUTS so off
    # restores the stacking engine; league.py stays the vendored-parity record.
    from syndicate.features.shared import nba_team_inputs

    no_stack = code == "nba" and nba_team_inputs.enabled()
    key = f"{code}:nostack" if no_stack else code
    # `nba_engine_config.json` league_params (basketball-scenario-calibration, production wiring): a sorted tuple of
    # (LeagueParams field, value), applied on top; None/empty = the engine exactly as before.
    overrides = tuple(league_params_overrides or ()) if code == "nba" else ()
    if overrides:
        key = f"{key}:{overrides!r}"
    if key not in _ENGINES_LOCAL:
        params = league_params(code)
        if no_stack:
            import dataclasses

            params = dataclasses.replace(params, team_prior_stacks_on_target=False)
        if overrides:
            import dataclasses

            params = dataclasses.replace(params, **dict(overrides))
        _ENGINES_LOCAL[key] = LeagueEngine(params, sample_lineup=_sample_lineup_local)
    return _ENGINES_LOCAL[key]


def _call_native_engine_local(*, entrypoint_name: str, league_code: str, kwargs: dict[str, Any]):
    """One engine call. The kwargs are filtered to the engine's positional/keyword parameters, as the vendored call
    filtered them to the vendored signature. The engine-only keywords (league, sample_lineup, state) are the
    engine object's to supply, never a caller's.
    """
    from syndicate.features.basketball_engine import engine as native_engine

    params = inspect.signature(getattr(native_engine, entrypoint_name)).parameters
    allowed = {name for name, p in params.items() if p.kind is not inspect.Parameter.KEYWORD_ONLY}
    call_kwargs = {k: v for k, v in kwargs.items() if k in allowed}
    if league_code in ("nba", "wnba") and entrypoint_name == "simulate_pbp_game_boxscore":
        _persist_engine_inputs_once_local(call_kwargs, league=league_code)
    overrides = getattr(call_kwargs.get("cfg"), "league_params_overrides", None)
    return getattr(_engine_for_league_local(league_code, overrides), entrypoint_name)(**call_kwargs)


# P3 (lane nba-native-live-resim, LOAN from basketball-native-engine, user-approved 2026-10-09): the NBA live
# re-sim resumes the engine from the SAME per-game inputs the pregame sim used, without the vendored orchestrator
# on the live path -- so the first engine call of each newly simulated game writes them to disk.
# WRITE-ONLY: the kwargs are pickled (serialised, never mutated), the rng is never touched, and a failure is printed
# and swallowed -- this can never change or stop a pregame sim. A game REUSED from an existing smart_sim file makes
# no engine call, so it has no inputs until re-simulated; the live tick refuses it by name (`no_pregame_inputs`).
# P5 (lane wnba-native-live-cutover, 2026-10-16, user decision "game lens only"): WNBA persists too, under its own
# league stamp and root (`live_resim.persist_engine_inputs(league="wnba")`), so the WNBA live re-sim resumes on the
# same inputs. NBA's path, key and log line are unchanged.
_PERSISTED_ENGINE_INPUT_KEYS: set[tuple] = set()


def _persist_engine_inputs_once_local(call_kwargs: dict[str, Any], *, league: str = "nba") -> None:
    try:
        hp, ap = call_kwargs.get("home_players"), call_kwargs.get("away_players")
        if hp is None or ap is None or len(hp) == 0 or len(ap) == 0:
            return
        date = str(hp["asof_date"].iloc[0])[:10] if "asof_date" in hp.columns else ""
        home, away = str(hp["team"].iloc[0]).upper(), str(ap["team"].iloc[0]).upper()
        if not date or not home or not away:
            return
        # (date, teams) AND the frames' identity: draws of one game share the frame objects; a re-simulation of the
        # same game builds new ones and overwrites, which is what a fresh pregame run should do.
        key = (date, home, away, id(hp), id(ap)) if league == "nba" else (league, date, home, away, id(hp), id(ap))
        if key in _PERSISTED_ENGINE_INPUT_KEYS:
            return
        if len(_PERSISTED_ENGINE_INPUT_KEYS) > 512:
            _PERSISTED_ENGINE_INPUT_KEYS.clear()
        _PERSISTED_ENGINE_INPUT_KEYS.add(key)
        from syndicate.features.nba.live_resim import persist_engine_inputs

        if league == "nba":
            path = persist_engine_inputs(date, home, away, call_kwargs)
        else:
            path = persist_engine_inputs(date, home, away, call_kwargs, league=league)
        print(f"{league.upper()}_ENGINE_INPUTS_PERSISTED date={date} game={home}_{away} bytes={path.stat().st_size}", flush=True)
    except Exception as exc:  # noqa: BLE001 -- never let the persist touch the sim
        print(f"{league.upper()}_ENGINE_INPUTS_PERSIST_FAILED {type(exc).__name__}: {str(exc)[:200]}", flush=True)


def _simulate_pbp_game_boxscore_local(*, league_code: str = "nba", **kwargs):
    return _call_native_engine_local(entrypoint_name="simulate_pbp_game_boxscore", league_code=league_code, kwargs=kwargs)


def _simulate_event_level_boxscore_local(*, league_code: str = "nba", **kwargs):
    # The legacy non-PBP simulator REFUSES (NotImplementedError). In both vendored copies it raised a NameError on its
    # first possession, for every input. See syndicate/features/basketball_engine/engine.py.
    return _call_native_engine_local(entrypoint_name="simulate_event_level_boxscore", league_code=league_code, kwargs=kwargs)


def _water_fill_minutes_local(base, *, total: float, caps):
    """Shrink a rotation to `total` minutes by taking the SAME number of minutes
    off every player (floored at 0, never above their cap) -- so the excess comes
    off the end of the bench, which is how real rotations absorb it, instead of
    scaling everyone down proportionally. Returns None when caps bind so hard
    that even no reduction reaches `total` (caller keeps the vendor path).
    """
    import numpy as np

    b = np.maximum(0.0, np.where(np.isfinite(np.asarray(base, dtype=float)), np.asarray(base, dtype=float), 0.0))
    cap = np.asarray(caps, dtype=float) if caps is not None else np.full(b.size, np.inf)
    cap = np.where(np.isfinite(cap) & (cap > 0.0), cap, np.inf)
    if b.size == 0 or float(np.minimum(b, cap).sum()) < float(total):
        return None
    lo, hi = 0.0, float(b.max())
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if float(np.clip(b - mid, 0.0, cap).sum()) > float(total):
            lo = mid
        else:
            hi = mid
    out = np.clip(b - (lo + hi) / 2.0, 0.0, cap)
    s = float(out.sum())
    return out * (float(total) / s) if s > 0 else None


# PRICED-FIRST SHRINK -- DEFAULT OFF (lane nba-sim-minutes-allocation, todo #723).
# Measured on the 22 pre-tip production sides of 2026-10-21: the NBA pool is every props_predictions row on the team
# (never pruned, unlike WNBA), its minutes are last season's rolling minutes, and the water-fill above takes the same
# number of minutes off every one of ~13 players -- so pool players who then did not play held 37.7 sim min/side and
# starters ran -4.2 min. All 137 pool players with a posted pre-tip prop line played; 60 of the 140 without one did
# not, and none of those 60 had a line. With the switch on, the excess comes off the players the market does not
# price before it comes off the ones it does. Switch SYNDICATE_NBA_SIM_MINUTES_PRICED_FIRST: absent/off = the
# water-fill above, unchanged; shadow = compute and log, return the water-fill; on = return it. NBA only; engages only
# when >= NBA_SIM_MINUTES_PRICED_FIRST_MIN_PRICED pool players are priced (a D-2 build sees few lines).
NBA_SIM_MINUTES_PRICED_FIRST_FLAG = "SYNDICATE_NBA_SIM_MINUTES_PRICED_FIRST"
NBA_SIM_MINUTES_PRICED_FIRST_MIN_PRICED = 5
# WHICH priced players are shrunk last (lane nba-sim-minutes-history-path, variant V-S, pre-registered cdfe3e59 before
# any post-10-21 box). The 10-21 development arms showed the registered set over-protecting PRICED BENCH players (bias
# -0.34 -> +4.71 min: their last-season base is left whole). `priced_starters` protects only the priced players the
# engine's own starter signal calls starters (>= 0.55, the threshold `_roll_minutes_unscaled` and the caps use);
# everyone else takes the excess. Absent / `priced` = the registered design. Read only when the switch above is
# shadow or on, so with it off nothing changes.
NBA_SIM_MINUTES_PRICED_FIRST_SET_FLAG = "SYNDICATE_NBA_SIM_MINUTES_PRICED_FIRST_SET"
NBA_SIM_MINUTES_STARTER_SIGNAL_MIN = 0.55


def _nba_sim_minutes_priced_first_mode_local(env=None) -> str:
    raw = str((env if env is not None else os.environ).get(NBA_SIM_MINUTES_PRICED_FIRST_FLAG) or "").strip().lower()
    if raw in {"on", "1", "true", "yes"}:
        return "on"
    return "shadow" if raw == "shadow" else "off"


def _nba_sim_minutes_priced_first_set_local(env=None) -> str:
    raw = str((env if env is not None else os.environ).get(NBA_SIM_MINUTES_PRICED_FIRST_SET_FLAG) or "").strip().lower()
    return "priced_starters" if raw == "priced_starters" else "priced"


def _priced_first_fill_local(base, *, total: float, caps, priced):
    """`_water_fill_minutes_local` with the market-priced players shrunk LAST: the excess over `total` comes off the
    unpriced players first (the same equal-subtraction fill among them, floored at 0); only once they are all at 0 is
    the rest taken off the priced players. None when there is no excess or the fill cannot reach `total`."""
    import numpy as np

    b = np.maximum(0.0, np.where(np.isfinite(np.asarray(base, dtype=float)), np.asarray(base, dtype=float), 0.0))
    cap = np.asarray(caps, dtype=float) if caps is not None else np.full(b.size, np.inf)
    cap = np.where(np.isfinite(cap) & (cap > 0.0), cap, np.inf)
    b = np.minimum(b, cap)
    p = np.asarray(priced, dtype=bool)
    if b.size == 0 or p.size != b.size or float(b.sum()) <= float(total):
        return None
    excess = float(b.sum()) - float(total)
    out = b.copy()
    un_sum = float(b[~p].sum())
    if un_sum > excess:
        filled = _water_fill_minutes_local(b[~p], total=un_sum - excess, caps=cap[~p])
        if filled is None:
            return None
        out[~p] = filled
    else:
        out[~p] = 0.0
        filled = _water_fill_minutes_local(b[p], total=float(total), caps=cap[p])
        if filled is None:
            return None
        out[p] = filled
    s = float(out.sum())
    return out * (float(total) / s) if s > 0 else None


def _market_priced_keys_for_team_local(*, processed_root, raw_root, date_str, team_tri) -> set[str]:
    """Keys of every player with a posted player-prop line on TEAM's game, from the date's props snapshot (the one the
    WNBA pool prune protects). Empty when the snapshot has no line for that game. The key is the orchestrator's
    punctuation- and suffix-blind `normalize_player_name_key`, not `_norm_name_key`: the books write "Jabari Smith Jr"
    and "DeAnthony Melton" where props_predictions has "Jabari Smith Jr." and "De'Anthony Melton" (10-21: 2 of 6
    priced MIL players and 1 of 6 HOU missed under `_norm_name_key`)."""
    from syndicate.features.basketball_engine.orchestrator.player_names import normalize_player_name_key

    out: set[str] = set()
    if not (processed_root and date_str and team_tri):
        return out
    try:
        by_game = _load_market_player_names_by_matchup_local(processed_root=Path(processed_root), raw_root=Path(raw_root),
                                                              date_str=str(date_str)[:10])
    except Exception:
        return out
    team = str(team_tri).strip().upper()
    for (home, away), names in (by_game or {}).items():
        if team in (str(home).strip().upper(), str(away).strip().upper()):
            out.update(k for k in (normalize_player_name_key(n) for n in names) if k)
    return out


def _nba_priced_first_minutes_local(m, team_df, mins, caps, *, total: float, date_str, team_tri, league_code, off):
    """The switch. Returns the priced-first minutes ONLY in mode `on` when it engages; logs one
    `NBA_SIM_MINUTES_PRICED_FIRST` line in `shadow` and `on`; None otherwise (the caller keeps `off`)."""
    import numpy as np

    if str(league_code or "").strip().lower() != "nba":
        return None
    mode = _nba_sim_minutes_priced_first_mode_local()
    if mode == "off":
        return None
    try:
        # The SLATE date: in pregame mode the orchestrator hands this function the AS-OF date (slate - 1), which would
        # read the previous day's props snapshot. The worker state carries the slate's own date.
        slate = str((_SMARTSIM_WORKER_STATE or {}).get("date_str") or date_str or "")[:10]
        paths = getattr(m, "paths", None)
        processed = getattr(paths, "data_processed", None)
        raw = getattr(paths, "data_raw", None) or (Path(processed).parent / "raw" if processed else None)
        priced_keys = _market_priced_keys_for_team_local(processed_root=processed, raw_root=raw, date_str=slate,
                                                         team_tri=team_tri)
        from syndicate.features.basketball_engine.orchestrator.player_names import normalize_player_name_key

        keys = m._frame_series(team_df, "player_name", "").map(normalize_player_name_key)
        priced = keys.isin(priced_keys).to_numpy(dtype=bool)
        n_priced = int(priced.sum())
        pset = _nba_sim_minutes_priced_first_set_local()
        protected = priced
        if pset == "priced_starters":
            from syndicate.features.basketball_engine.orchestrator.smart_sim import _starter_signal

            starter = _starter_signal(team_df).reindex(team_df.index).fillna(0.0).to_numpy(dtype=float)
            protected = priced & (starter >= NBA_SIM_MINUTES_STARTER_SIGNAL_MIN)
        alt = None
        reason = "ok"
        if n_priced < NBA_SIM_MINUTES_PRICED_FIRST_MIN_PRICED:
            reason = f"priced_below_{NBA_SIM_MINUTES_PRICED_FIRST_MIN_PRICED}"
        elif not protected.any():
            reason = "none_protected"  # the fill would be the water-fill but for cap rounding: report it as off
        else:
            alt = _priced_first_fill_local(mins.to_numpy(dtype=float), total=total, caps=caps, priced=protected)
            if alt is None:
                reason = "fill_failed"
        moved = priced_gain = 0.0
        if alt is not None and off is not None:
            moved = float(np.abs(alt - np.asarray(off, dtype=float)).sum())
            priced_gain = float((alt - np.asarray(off, dtype=float))[priced].sum())
        print(f"[smart_sim] NBA_SIM_MINUTES_PRICED_FIRST mode={mode} date={slate} team={team_tri} "
              f"pool={len(priced)} priced={n_priced} engaged={int(alt is not None)} reason={reason} "
              f"moved={moved:.1f} priced_gain={priced_gain:+.1f} set={pset} protected={int(protected.sum())}", flush=True)
        return alt if mode == "on" else None
    except Exception as exc:  # noqa: BLE001 -- the switch can never break a sim; off is the fallback
        print(f"[smart_sim] NBA_SIM_MINUTES_PRICED_FIRST mode={mode} team={team_tri} error={type(exc).__name__}: {exc}",
              flush=True)
        return None


def _smart_sim_league_local(smart_sim_module, league_code: str | None):
    """The league config for a vendored smart_sim module.

    Only the WNBA fork exports `LEAGUE` (`from ..league import LEAGUE`); the NBA
    vendor has no league.py. Reading it unconditionally failed every NBA SmartSim
    job -- measured 2026-10-02 on the fleet, preseason MIA@TOR:
    `module 'nba_betting.sim.smart_sim' has no attribute 'LEAGUE'`, 0 player rows.
    The module's own config wins when present; otherwise Syndicate's bridge for
    the caller's league. No code and no LEAGUE raises rather than guessing one.
    """
    league = getattr(smart_sim_module, "LEAGUE", None)
    if league is not None:
        return league
    if not str(league_code or "").strip():
        raise AttributeError("smart_sim module has no LEAGUE and no league_code was given")
    return _league_for_code_local(league_code)


def _derive_sim_minutes_local(*, smart_sim_module, team_df, date_str=None, team_tri=None, league_code=None):
    """The sim's minutes when no rotation history applies -- the vendored
    `_derive_sim_minutes` with ONE change: the shrink to regulation minutes.

    The vendor scaled every candidate's rolling minutes by total/sum. With 11
    candidates summing to 232 (LVA, 2026-10-01) that is x0.862 on everyone, so
    A'ja Wilson's 30.5 became 26.3. Real rotations shed the excess at the end of
    the bench. Backtest vs actual box minutes, 36 games / 869 player rows,
    2026-09-17..29: water-fill MAE 5.784 vs 6.019 (-0.233 min, 95% CI
    [-0.338, -0.127], 72% of games better), top-3 bias -1.20 -> -0.12.
    Seeding, the upward-scaling case and the caps are the vendor's own.
    """
    import pandas as pd

    m = smart_sim_module
    if team_df is None or team_df.empty:
        return pd.Series(dtype=float)
    league = _smart_sim_league_local(m, league_code)
    total = float(league.regulation_team_minutes)
    mins = m._roll_minutes_unscaled(team_df, date_str=date_str, team_tri=team_tri)
    seed = m._first_minutes_signal(team_df)
    if len(team_df) >= 8 and int((seed > 0.0).sum()) < 8 and date_str and team_tri:
        pri = m._minutes_priors_from_player_logs(date_str=str(date_str), team_tri=str(team_tri), lookback_days=21)
        if pri:
            try:
                pkeys = m._frame_series(team_df, "player_name", "").map(m._norm_player_key)
                pri_m = pd.to_numeric(pkeys.map(pri), errors="coerce").fillna(0.0).astype(float)
                use = (seed <= 0.0) & (pri_m > 0.0)
                if int(use.sum()) >= 3:
                    mins = mins.where(~use, other=pri_m)
            except Exception:
                pass
    if float(mins.sum()) <= 0.0:
        mins = pd.Series([24.0] * len(team_df), index=team_df.index, dtype=float)
    if float(mins.sum()) > total:
        caps = m._minutes_caps_from_team_df(team_df, base_minutes=mins)
        caps_arr = pd.Series(caps, index=mins.index).to_numpy(dtype=float) if caps is not None else None
        filled = _water_fill_minutes_local(mins.to_numpy(dtype=float), total=total, caps=caps_arr)
        priced_first = _nba_priced_first_minutes_local(m, team_df, mins, caps_arr, total=total, date_str=date_str,
                                                       team_tri=team_tri, league_code=league_code, off=filled)
        if priced_first is not None:
            return pd.Series(priced_first, index=mins.index, dtype=float)
        if filled is not None:
            return pd.Series(filled, index=mins.index, dtype=float)
    mins = m._scale_minutes_to_target(mins, total_target=total)
    caps = m._minutes_caps_from_team_df(team_df, base_minutes=mins)
    return m._cap_and_redistribute_minutes(mins, total_target=total, cap=caps, iters=12).astype(float)


def _pips_inclusion_probabilities_local(weights, k: int):
    """Inclusion probabilities exactly proportional to weight, summing to k.

    pi_i = k * w_i / sum(w), with any pi_i > 1 capped at 1 and the excess
    re-spread over the rest (iterated) -- a starter cannot be on the floor more
    than every possession.
    """
    import numpy as np

    w = np.asarray(weights, dtype=float)
    w = np.where(np.isfinite(w) & (w > 0.0), w, 0.0)
    n = int(w.size)
    k = int(min(max(k, 0), n))
    pi = np.zeros(n, dtype=float)
    if k <= 0:
        return pi
    if float(w.sum()) <= 0.0:
        return np.full(n, k / n)
    fixed = np.zeros(n, dtype=bool)
    for _ in range(n):
        free = ~fixed
        remaining = k - int(fixed.sum())
        free_sum = float(w[free].sum())
        if remaining <= 0 or free_sum <= 0.0:
            break
        pi[free] = remaining * w[free] / free_sum
        over = free & (pi >= 1.0)
        if not over.any():
            break
        pi[over] = 1.0
        fixed |= over
    # Players with zero weight can only fill seats nobody else can (k > positive count).
    short = k - float(pi.sum())
    if short > 1e-9:
        zero = pi <= 0.0
        if zero.any():
            pi[zero] = min(1.0, short / int(zero.sum()))
    return pi


def _sample_lineup_local(rng, players, minutes_weights, k: int = 5, blowout_boost_bench: bool = False, bench_boost: float = 1.35):
    """A 5-player unit whose inclusion probabilities EQUAL the minutes weights.

    Replaces vendored `events._sample_lineup` (injected into the real engine at
    call time). That one drew with numpy `choice(size=5, replace=False, p=w)`:
    sequential draws without replacement do NOT give inclusion proportional to
    w -- they compress it toward uniform. Measured 2026-10-01 in the real PBP
    engine with actual minutes as input: on-court share / minutes share 0.88 for
    28+ minute players, 1.23 for under-18 (a 34-minute star played like 28).
    Systematic pi-ps sampling over a random order gives the exact pi_i and
    exactly k players. The blowout bench boost is kept as the vendor had it.
    """
    import numpy as np

    n = int(len(players))
    if n <= 0:
        return []
    w = np.asarray(minutes_weights, dtype=float)
    if w.size != n:
        w = np.ones(n, dtype=float)
    w = np.maximum(0.0, np.where(np.isfinite(w), w, 0.0))
    if blowout_boost_bench and n >= 8:
        order = np.argsort(-w)
        w[order[:5]] = w[order[:5]] / max(1.0, bench_boost)
        w[order[5:]] = w[order[5:]] * bench_boost
    k_eff = int(min(k, n))
    pi = _pips_inclusion_probabilities_local(w, k_eff)
    perm = rng.permutation(n)
    cum = np.cumsum(pi[perm])
    u = float(rng.random())
    picks: list[int] = []
    for point in (u + j for j in range(k_eff)):
        pos = int(np.searchsorted(cum, point, side="right"))
        if pos < n:
            picks.append(int(perm[pos]))
    picks = list(dict.fromkeys(picks))
    if len(picks) < k_eff:  # float edge: fill from the highest remaining pi
        for i in np.argsort(-pi):
            if int(i) not in picks:
                picks.append(int(i))
            if len(picks) >= k_eff:
                break
    return picks[:k_eff]


def _prior_rates_for_player_local(*, priors, team_tri, pkey, player_name) -> dict[str, float]:
    """The player's per-minute priors, joined on the PRIORS' own name key.

    `priors.rates` is keyed by `basketball_props_onnx.normalize_player_name_key`,
    which strips apostrophes and periods; the sim's `_norm_name_key` keeps them.
    So "A'ja Wilson" (`A'JA WILSON` vs `AJA WILSON`) never found her prior and
    was simulated off generic fallbacks -- measured 2026-10-01: the one prior
    miss on a 22-player LVA/IND slate, and the league's top scorer. The sim's
    own key is tried first so nothing that already joined changes.
    """
    from . import basketball_props_onnx

    rates = getattr(priors, "rates", {}) or {}
    team_u = str(team_tri or "").strip().upper()
    keys = (str(pkey or "").strip().upper(), basketball_props_onnx.normalize_player_name_key(player_name))
    hit = rates.get((team_u, keys[0]))
    if hit is None:
        hit = rates.get((team_u, keys[1]))
    if hit is None:
        # (lane nba-current-rosters) a player the current roster moved has no rates under his NEW team yet: use his
        # own rates from his most recent team instead of the generic fallbacks. Empty map = the old lookup exactly.
        latest = getattr(priors, "latest_team", {}) or {}
        for key in keys:
            if key in latest:
                hit = rates.get((latest[key], key))
                if hit is not None:
                    break
    return hit or {}


# `_weighted_positive_mean` returns 0.0 when every input is missing, and the anchor
# below then counted that 0.0 as a REAL recent rate with weight 0.35 -- so for any stat
# with no rolling features (stl, blk, tov always; others when a player lacks them) the
# anchor was 0.5 x prior + 0.15 x pred, ~65% of the blend. Measured 2026-10-01 (lane
# `wnba-sim-tov-priors`, 126 WNBA team-games): the TOV the engine received was 0.726x
# actual while the players' real as-of rates summed to 1.027x. False restores the old
# behaviour exactly.
PRIOR_BLEND_MISSING_RECENT_IS_ABSENT = True


def _apply_player_priors_local(*, smart_sim_module, team_df, priors, team_tri: str, sim_minutes=None, date_str: str | None = None, league_code: str | None = None):
    import numpy as np
    import pandas as pd

    frame_series = getattr(smart_sim_module, "_frame_series")
    frame_numeric_series = getattr(smart_sim_module, "_frame_numeric_series")
    derive_sim_minutes = getattr(smart_sim_module, "_derive_sim_minutes")
    weighted_positive_mean = getattr(smart_sim_module, "_weighted_positive_mean")
    bounded_split_multiplier = getattr(smart_sim_module, "_bounded_split_multiplier")
    normalize_position = getattr(smart_sim_module, "_normalize_position")
    boolish_series = getattr(smart_sim_module, "_boolish_series")
    safe_float = getattr(smart_sim_module, "_safe_float")
    minutes_caps_from_team_df = getattr(smart_sim_module, "_minutes_caps_from_team_df")
    cap_and_redistribute_minutes = getattr(smart_sim_module, "_cap_and_redistribute_minutes")
    league = _smart_sim_league_local(smart_sim_module, league_code)

    if team_df is None or getattr(team_df, "empty", True):
        return pd.DataFrame()

    out = team_df.copy()
    out["_pkey"] = frame_series(out, "player_name", "").map(_norm_name_key)

    if sim_minutes is not None and len(sim_minutes) == len(out):
        out["_sim_min"] = pd.to_numeric(sim_minutes, errors="coerce").fillna(0.0).astype(float)
    else:
        out["_sim_min"] = derive_sim_minutes(out, date_str=date_str, team_tri=team_tri)

    # Guardrail: some upstream paths (e.g. teams with no rotation-stint history, such as a
    # first-season expansion franchise) can hand back per-player minutes that were never
    # capped/rescaled to a regulation team total, inflating headcount and scoring. Re-cap here
    # so every path into this function ends up with a realistic total regardless of source.
    sim_min_total = float(pd.to_numeric(out["_sim_min"], errors="coerce").fillna(0.0).sum())
    _minutes_cap_triggered = sim_min_total > 0.0 and not np.isclose(sim_min_total, float(league.regulation_team_minutes), atol=1.0)
    print(
        f"APPLY_PLAYER_PRIORS_LOCAL team_tri={team_tri} date_str={date_str} n_players={len(out)} "
        f"raw_total_minutes={round(sim_min_total, 1)} regulation_target={league.regulation_team_minutes} "
        f"cap_guardrail_triggered={_minutes_cap_triggered}",
        flush=True,
    )
    if _minutes_cap_triggered:
        caps = minutes_caps_from_team_df(out, base_minutes=out["_sim_min"])
        out["_sim_min"] = cap_and_redistribute_minutes(
            out["_sim_min"], total_target=league.regulation_team_minutes, cap=caps, iters=12
        ).astype(float)

    pred_cols = {
        "pts": "pred_pts",
        "reb": "pred_reb",
        "ast": "pred_ast",
        "threes": "pred_threes",
        "stl": "pred_stl",
        "blk": "pred_blk",
        "tov": "pred_tov",
    }
    sim_min_local = pd.to_numeric(out["_sim_min"], errors="coerce").fillna(0.0).astype(float)
    sim_min_safe = sim_min_local.where(sim_min_local > 0.0, other=1.0)

    for stat, column in pred_cols.items():
        if column in out.columns:
            per_min = pd.to_numeric(out[column], errors="coerce").fillna(0.0).astype(float) / sim_min_safe
            out[f"_pred_{stat}_pm"] = per_min.clip(lower=0.0)
        else:
            out[f"_pred_{stat}_pm"] = 0.0

    def _rate_row(row: pd.Series) -> dict[str, float]:
        try:
            return _prior_rates_for_player_local(
                priors=priors,
                team_tri=team_tri,
                pkey=row.get("_pkey"),
                player_name=row.get("player_name"),
            )
        except Exception:
            return {}

    pri_map = out.apply(_rate_row, axis=1)

    def _get_rate(index: int, key: str) -> float:
        try:
            rates = pri_map.iloc[int(index)]
            return safe_float(rates.get(key), 0.0)
        except Exception:
            return 0.0

    stat_pm_keys = [
        ("pts", "pts_pm"),
        ("reb", "reb_pm"),
        ("ast", "ast_pm"),
        ("stl", "stl_pm"),
        ("blk", "blk_pm"),
        ("tov", "tov_pm"),
        ("threes", "threes_pm"),
        ("threes_att", "threes_att_pm"),
        ("fga", "fga_pm"),
        ("fgm", "fgm_pm"),
        ("fta", "fta_pm"),
        ("ftm", "ftm_pm"),
        ("pf", "pf_pm"),
    ]
    for out_name, pri_key in stat_pm_keys:
        out[f"_prior_{out_name}_pm"] = [float(_get_rate(index, pri_key)) for index in range(len(out))]

    for stat in ("pts", "reb", "ast", "threes", "stl", "blk", "tov"):
        col = f"_prior_{stat}_pm"
        pred_col = f"_pred_{stat}_pm"
        if col in out.columns and pred_col in out.columns:
            out[col] = np.where(out[col] > 0.0, out[col], out[pred_col])

    roll10_min = frame_numeric_series(out, "roll10_min")
    roll5_min = frame_numeric_series(out, "roll5_min")
    split_ctx = _player_split_rate_context_local(
        smart_sim_module=smart_sim_module,
        date_str=str(date_str or ""),
        team_tri=str(team_tri or ""),
    ) if date_str else pd.DataFrame()
    career_opp_ctx = _player_career_opponent_rate_context_local(
        smart_sim_module=smart_sim_module,
        date_str=str(date_str or ""),
    ) if date_str else pd.DataFrame()
    pos_ctx = _opponent_position_rate_context_local(
        smart_sim_module=smart_sim_module,
        date_str=str(date_str or ""),
    ) if date_str else pd.DataFrame()
    split_by_player: dict[str, pd.DataFrame] = {}
    if split_ctx is not None and not split_ctx.empty and "_pkey" in split_ctx.columns:
        for player_key, group in split_ctx.groupby("_pkey"):
            split_by_player[str(player_key)] = group.copy()
    career_opp_by_player: dict[str, pd.DataFrame] = {}
    if career_opp_ctx is not None and not career_opp_ctx.empty and "_pkey" in career_opp_ctx.columns:
        for player_key, group in career_opp_ctx.groupby("_pkey"):
            career_opp_by_player[str(player_key)] = group.copy()
    pos_lookup: dict[tuple[str, str], dict[str, float]] = {}
    if pos_ctx is not None and not pos_ctx.empty:
        for _, row in pos_ctx.iterrows():
            opp_key = str(row.get("_opp") or "").strip().upper()
            pos_key = normalize_position(row.get("_pos"))
            if opp_key and pos_key:
                pos_lookup[(opp_key, pos_key)] = {
                    "n": safe_float(row.get("_n"), 0.0),
                    **{stat: safe_float(row.get(f"_{stat}_pm"), float("nan")) for stat in ("pts", "reb", "ast", "threes", "stl", "blk", "tov")},
                }

    opp_series = out.get("opponent") if "opponent" in out.columns else pd.Series(["" for _ in range(len(out))], index=out.index, dtype=object)
    opp_series = opp_series.astype(str).str.upper().str.strip()
    home_series = boolish_series(out.get("home") if "home" in out.columns else [False] * len(out), out.index)
    pos_series = out.get("position") if "position" in out.columns else pd.Series(["" for _ in range(len(out))], index=out.index, dtype=object)
    pos_series = pos_series.map(normalize_position)

    stat_roll_cols = {
        "pts": ("roll5_pts", "roll10_pts"),
        "reb": ("roll5_reb", "roll10_reb"),
        "ast": ("roll5_ast", "roll10_ast"),
        "threes": ("roll5_threes", "roll10_threes"),
    }
    stat_bounds = {
        "pts": (0.84, 1.18),
        "reb": (0.86, 1.16),
        "ast": (0.84, 1.18),
        "threes": (0.80, 1.22),
        "stl": (0.78, 1.24),
        "blk": (0.78, 1.24),
        "tov": (0.82, 1.20),
    }
    for stat in ("pts", "reb", "ast", "threes", "stl", "blk", "tov"):
        prior_col = f"_prior_{stat}_pm"
        pred_col = f"_pred_{stat}_pm"
        prior_pm = pd.to_numeric(out.get(prior_col), errors="coerce").fillna(0.0).astype(float)
        pred_pm = pd.to_numeric(out.get(pred_col), errors="coerce").fillna(0.0).astype(float)
        updated = prior_pm.copy()
        roll_cols = stat_roll_cols.get(stat)
        if roll_cols is not None:
            roll5_total = pd.to_numeric(out.get(roll_cols[0]), errors="coerce").astype(float) if roll_cols[0] in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
            roll10_total = pd.to_numeric(out.get(roll_cols[1]), errors="coerce").astype(float) if roll_cols[1] in out.columns else pd.Series([np.nan] * len(out), index=out.index, dtype=float)
            roll5_pm = (roll5_total / roll5_min.where(roll5_min > 0.0, other=np.nan)).replace([np.inf, -np.inf], np.nan)
            roll10_pm = (roll10_total / roll10_min.where(roll10_min > 0.0, other=np.nan)).replace([np.inf, -np.inf], np.nan)
        else:
            roll5_pm = pd.Series([np.nan] * len(out), index=out.index, dtype=float)
            roll10_pm = pd.Series([np.nan] * len(out), index=out.index, dtype=float)

        lo, hi = stat_bounds[stat]
        for idx in out.index:
            base_rate = float(prior_pm.loc[idx]) if np.isfinite(prior_pm.loc[idx]) else 0.0
            pred_rate = float(pred_pm.loc[idx]) if np.isfinite(pred_pm.loc[idx]) else 0.0
            recent_rate = weighted_positive_mean([(roll10_pm.loc[idx], 0.65), (roll5_pm.loc[idx], 0.35)])
            if PRIOR_BLEND_MISSING_RECENT_IS_ABSENT and not (np.isfinite(roll10_pm.loc[idx]) or np.isfinite(roll5_pm.loc[idx])):
                # No rolling input at all (always so for stl/blk/tov): ABSENT, not a measured 0.
                recent_rate = float("nan")
            anchor = weighted_positive_mean([(base_rate, 0.50), (recent_rate, 0.35), (pred_rate, 0.15)])
            if anchor <= 0.0:
                anchor = weighted_positive_mean([(recent_rate, 0.75), (pred_rate, 0.25)])
            if anchor <= 0.0:
                continue

            player_key = str(out.at[idx, "_pkey"] or "").strip().upper()
            player_logs = split_by_player.get(player_key)
            player_career_opp_logs = career_opp_by_player.get(player_key)
            mult = 1.0
            opp_key = str(opp_series.loc[idx] or "").strip().upper()
            if player_logs is not None and not player_logs.empty:
                if opp_key:
                    opp_rows = player_logs[player_logs["_opp"] == opp_key]
                    if not opp_rows.empty:
                        opp_rate = pd.to_numeric(opp_rows.get(f"_{stat}_pm"), errors="coerce").dropna()
                        if not opp_rate.empty:
                            mult *= bounded_split_multiplier(anchor, float(opp_rate.mean()), int(len(opp_rows)), min_games=2, max_games=5, lo=lo, hi=hi)
                if opp_key and player_career_opp_logs is not None and not player_career_opp_logs.empty:
                    career_opp_rows = player_career_opp_logs[player_career_opp_logs["_opp"] == opp_key]
                    if not career_opp_rows.empty:
                        career_opp_rate = pd.to_numeric(career_opp_rows.get(f"_{stat}_pm"), errors="coerce").dropna()
                        if not career_opp_rate.empty:
                            mult *= bounded_split_multiplier(anchor, float(career_opp_rate.mean()), int(len(career_opp_rows)), min_games=3, max_games=12, lo=max(lo, 0.94), hi=min(hi, 1.06))
                venue_rows = player_logs[player_logs["_home"] == bool(home_series.loc[idx])]
                if not venue_rows.empty:
                    venue_rate = pd.to_numeric(venue_rows.get(f"_{stat}_pm"), errors="coerce").dropna()
                    if not venue_rate.empty:
                        mult *= bounded_split_multiplier(anchor, float(venue_rate.mean()), int(len(venue_rows)), min_games=5, max_games=12, lo=max(0.90, lo), hi=min(1.12, hi))
            # `#467`: position-matchup is sourced from `pos_lookup`
            # (`_opponent_position_rate_context_local`, boxscore-derived) --
            # NOT from `player_logs`/`split_ctx` like the three blocks above.
            # It was nested inside `if player_logs is not None and not
            # player_logs.empty:` regardless, so on every checkout where
            # `player_logs.csv` is absent (measured 2026-08-18: BOTH leagues,
            # not WNBA-specific) this real, correctly-populated data (47/64
            # rows measured for WNBA/NBA) never fired -- CONSUMED but never
            # influential, model_engine_standard.md's canonical trap. Un-nested
            # so it runs whenever `pos_lookup` itself has the row, independent
            # of the player_logs gate above.
            pos_key = str(pos_series.loc[idx] or "").strip().upper()
            pos_row = pos_lookup.get((opp_key, pos_key)) if opp_key and pos_key else None
            if pos_row is not None:
                pos_rate = safe_float(pos_row.get(stat), float("nan"))
                pos_n = int(max(0.0, safe_float(pos_row.get("n"), 0.0)))
                if np.isfinite(pos_rate) and pos_rate >= 0.0 and pos_n > 0:
                    mult *= bounded_split_multiplier(anchor, float(pos_rate), int(pos_n), min_games=12, max_games=80, lo=max(lo, 0.90 if stat in {"threes", "stl", "blk"} else 0.92), hi=min(hi, 1.10 if stat in {"threes", "stl", "blk"} else 1.08))
            updated.loc[idx] = float(anchor * np.clip(mult, lo, hi))
        out[prior_col] = updated.astype(float)

    try:
        pts_pm = frame_numeric_series(out, "_prior_pts_pm")
        if float(pts_pm.sum()) <= 0:
            out["_prior_pts_pm"] = np.where(sim_min_local > 0, 0.55, 0.0)
    except Exception:
        pass

    active = sim_min_local > 0.5
    pts_pm = frame_numeric_series(out, "_prior_pts_pm")
    threes_pm = frame_numeric_series(out, "_prior_threes_pm")
    try:
        p3 = 3.0 * threes_pm
        pft = 0.18 * pts_pm
        p2 = np.maximum(0.0, pts_pm - p3 - pft)
        fgm2_pm = p2 / 2.0
        fga2_pm = fgm2_pm / 0.50
        fg3a_fallback = (threes_pm / 0.35).clip(lower=0.0, upper=0.65)
        fga_fallback = (fga2_pm + fg3a_fallback).clip(lower=0.05, upper=0.85)
        fta_fallback = (pft / 0.76).clip(lower=0.0, upper=0.35)
    except Exception:
        fga_fallback = (pts_pm / 1.05).clip(lower=0.05, upper=0.85)
        fg3a_fallback = (threes_pm / 0.35).clip(lower=0.0, upper=0.65)
        fta_fallback = (0.18 * fga_fallback).clip(lower=0.0, upper=0.35)

    fga = frame_numeric_series(out, "_prior_fga_pm")
    out["_prior_fga_pm"] = np.where(active & (fga <= 0.0), fga_fallback, fga)
    fg3a = frame_numeric_series(out, "_prior_threes_att_pm")
    out["_prior_threes_att_pm"] = np.where(active & (fg3a <= 0.0), fg3a_fallback, fg3a)
    try:
        out["_prior_threes_att_pm"] = np.minimum(pd.to_numeric(out["_prior_threes_att_pm"], errors="coerce").fillna(0.0).astype(float), 0.9 * pd.to_numeric(out["_prior_fga_pm"], errors="coerce").fillna(0.0).astype(float))
    except Exception:
        pass
    fgm = frame_numeric_series(out, "_prior_fgm_pm")
    fga_now = frame_numeric_series(out, "_prior_fga_pm")
    out["_prior_fgm_pm"] = np.where(active & (fgm <= 0.0), 0.46 * fga_now, fgm)
    fg3m = frame_numeric_series(out, "_prior_threes_pm")
    fg3a_now = frame_numeric_series(out, "_prior_threes_att_pm")
    out["_prior_threes_pm"] = np.where(active & (fg3m <= 0.0), 0.35 * fg3a_now, fg3m)
    fta = frame_numeric_series(out, "_prior_fta_pm")
    out["_prior_fta_pm"] = np.where(active & (fta <= 0.0), fta_fallback, fta)
    ftm = frame_numeric_series(out, "_prior_ftm_pm")
    fta_now = frame_numeric_series(out, "_prior_fta_pm")
    out["_prior_ftm_pm"] = np.where(active & (ftm <= 0.0), 0.76 * fta_now, ftm)

    fga_final = frame_numeric_series(out, "_prior_fga_pm")
    if float((fga_final * sim_min_local).sum()) <= 0:
        out["_prior_fga_pm"] = np.where(sim_min_local > 0, 0.55, 0.0)
        fga_final = pd.to_numeric(out["_prior_fga_pm"], errors="coerce").fillna(0.0).astype(float)
    fg3a_final = frame_numeric_series(out, "_prior_threes_att_pm")
    if float((fg3a_final * sim_min_local).sum()) <= 0:
        out["_prior_threes_att_pm"] = 0.36 * fga_final
    fgm_final = frame_numeric_series(out, "_prior_fgm_pm")
    if float((fgm_final * sim_min_local).sum()) <= 0:
        out["_prior_fgm_pm"] = 0.46 * fga_final
    fg3m_final = frame_numeric_series(out, "_prior_threes_pm")
    if float((fg3m_final * sim_min_local).sum()) <= 0:
        out["_prior_threes_pm"] = 0.35 * pd.to_numeric(out["_prior_threes_att_pm"], errors="coerce").fillna(0.0).astype(float)
    fta_final = frame_numeric_series(out, "_prior_fta_pm")
    if float((fta_final * sim_min_local).sum()) <= 0:
        out["_prior_fta_pm"] = 0.18 * fga_final
    ftm_final = frame_numeric_series(out, "_prior_ftm_pm")
    if float((ftm_final * sim_min_local).sum()) <= 0:
        out["_prior_ftm_pm"] = 0.76 * pd.to_numeric(out["_prior_fta_pm"], errors="coerce").fillna(0.0).astype(float)
    pf = frame_numeric_series(out, "_prior_pf_pm")
    if float(pf.sum()) <= 0:
        out["_prior_pf_pm"] = 0.085
    return out
    try:
        eid = str(event_id or "").strip() or (espn_event_id_for_matchup(str(date_str), home_tri=str(home_tri), away_tri=str(away_tri)) or "")
        if not eid:
            return pd.DataFrame()
        summary = espn_summary(eid)
        box = (summary or {}).get("boxscore") or {}
        teams = box.get("players") or []
        if not isinstance(teams, list) or not teams:
            return pd.DataFrame()
        team = str(team_tri or "").strip().upper()
        opp = str(away_tri if team == str(home_tri).strip().upper() else home_tri).strip().upper()
        rows: list[dict[str, Any]] = []
        for team_payload in teams:
            team_meta = (team_payload or {}).get("team") or {}
            team_abbrev = str(team_meta.get("abbreviation") or "").strip().upper()
            tri = espn_to_tri(team_abbrev) if team_abbrev else ""
            if str(tri).upper().strip() != team:
                continue
            stats_groups = (team_payload or {}).get("statistics") or []
            if not isinstance(stats_groups, list) or not stats_groups:
                continue
            for group in stats_groups:
                athletes = (group or {}).get("athletes") or []
                if not isinstance(athletes, list):
                    continue
                for athlete_payload in athletes:
                    if not isinstance(athlete_payload, dict):
                        continue
                    athlete = athlete_payload.get("athlete") or {}
                    name = str(athlete.get("displayName") or athlete.get("shortName") or "").strip()
                    if not name:
                        continue
                    pos_raw = ((athlete.get("position") or {}).get("abbreviation")) or ((athlete.get("position") or {}).get("name")) or ""
                    rows.append({"player_name": name, "team": team, "opponent": opp, "position": _normalize_position_local(pos_raw), "playing_today": True})
        out = pd.DataFrame(rows)
        if out is None or out.empty:
            return pd.DataFrame()
        return out.drop_duplicates(subset=["player_name", "team"], keep="last")
    except Exception:
        return pd.DataFrame()


def _season_from_date_str_local(*, date_str: str, league=None) -> int:
    # Season file naming conventions differ per league (confirmed against each
    # vendored repo's own season_year_from_date):
    #   - NBA labels seasons by their *ending* calendar year: July 2026 ->
    #     season 2027 (the upcoming 2026-27 season).
    #   - WNBA plays inside one calendar year and labels by *start* year:
    #     July 2026 -> season 2026 (production files are
    #     team_advanced_stats_2026_asof_*.csv).
    # The old NBA-only formula computed 2027 for in-season WNBA dates, so the
    # as-of advanced-stats lookup never matched for WNBA at all.
    try:
        import pandas as pd

        ts = pd.to_datetime(str(date_str), errors="coerce")
        if ts is None or pd.isna(ts):
            raise ValueError("bad date")
        code = str(getattr(league, "code", "") or "").strip().lower()
        if code == "wnba":
            start_month = int(getattr(league, "season_start_month", 5) or 5)
            return int(ts.year) if int(ts.month) >= start_month else int(ts.year) - 1
        return int(ts.year + 1) if int(ts.month) >= 7 else int(ts.year)
    except Exception:
        try:
            return int(str(date_str)[:4])
        except Exception:
            return 0


def _norm_pct01_local(value: Any) -> float:
    try:
        import numpy as np

        numeric = float(value)
        if not np.isfinite(numeric):
            return float("nan")
        if numeric > 1.5:
            numeric = numeric / 100.0
        return float(numeric)
    except Exception:
        return float("nan")


# `#468`: `#461` fixed the cache-freshness guard around this exact rebuild
# logic in `<package>/cli.py`'s `_ensure_team_advanced_stats_asof` -- but
# that function is unreachable from here. Production's real pipeline
# (`refresh_wnba_oddsapi_props.py` -> this module) imports
# `<package>.sim.smart_sim` directly, in-process, and never subprocesses
# into `<package>.cli`, so the fixed function was never on the executed
# call graph. This is the SAME cache-freshness check, ported onto the path
# that actually runs, calling the SAME builder functions `#461` already
# relies on (`compute_team_advanced_stats_from_boxscores`/`_from_player_logs`)
# rather than re-deriving the aggregation math a second time.
_TEAM_ADV_STATS_REQUIRED_COLUMNS_LOCAL = ("games", "source")


def _team_adv_stats_cache_is_fresh_local(path: Path) -> bool:
    """Port of `_team_adv_stats_cache_is_fresh` (`<package>/cli.py:1893`).
    True only if `path`'s header has the current schema. Header-only read,
    cheap enough to check on every access, not just on first build."""
    import pandas as pd

    try:
        header = pd.read_csv(path, nrows=0)
    except Exception:
        return False
    return all(c in header.columns for c in _TEAM_ADV_STATS_REQUIRED_COLUMNS_LOCAL)


def _import_advanced_stats_builders_local(*, package_name: str, processed_root: Path) -> tuple[Any, Any]:
    """The team-advanced-stats BUILDERS for one data root: Syndicate's port (plan P6, pass 2).

    Until P6 this imported the vendored `<package>.advanced_stats_boxscores` / `_player_logs` (sys.path insert
    into vendor/<pkg>_repo/src + importlib) and pinned their `paths` global to `processed_root`. The forks differ
    in algorithm, so the port keeps each fork's builder verbatim behind a `fork` switch
    (syndicate/features/basketball_engine/orchestrator/advanced_stats_*.py); the fork is chosen exactly as the
    package was. The returned objects expose the vendored function names, so callers are unchanged. Cached per
    (package, processed_root), as before."""
    cache_key = (package_name, str(processed_root))
    cached = _ADVANCED_STATS_BUILDER_MODULE_CACHE_LOCAL.get(cache_key)
    if cached is not None:
        return cached
    from functools import partial

    from syndicate.features.basketball_engine.orchestrator import OrchestratorEnv
    from syndicate.features.basketball_engine.orchestrator import advanced_stats_boxscores, advanced_stats_player_logs

    fork = "nba" if package_name == "nba_betting" else "wnba"
    orch = OrchestratorEnv.for_processed_root(processed_root, fork)
    boxscores_mod = SimpleNamespace(
        compute_team_advanced_stats_from_boxscores=partial(advanced_stats_boxscores.compute_team_advanced_stats_from_boxscores, fork=fork, orch=orch)
    )
    player_logs_mod = SimpleNamespace(
        compute_team_advanced_stats_from_player_logs=partial(advanced_stats_player_logs.compute_team_advanced_stats_from_player_logs, fork=fork, orch=orch)
    )
    result = (boxscores_mod, player_logs_mod)
    _ADVANCED_STATS_BUILDER_MODULE_CACHE_LOCAL[cache_key] = result
    return result


def _ensure_team_advanced_stats_asof_local(*, processed_root: Path, league_code: str, season: int, as_of_date_str: str) -> Path | None:
    """Port of `#461`'s fixed `_ensure_team_advanced_stats_asof`
    (`<package>/cli.py:1903`), on the code path production's real pipeline
    actually executes. Returns the as-of file's path if it's present and
    fresh, or was just (re)built; None if nothing could be built. Callers
    should call this before reading the as-of file, not instead of reading
    it -- this only ensures the file, it doesn't return the data."""
    as_of_s = str(as_of_date_str).strip()
    safe = as_of_s.replace(":", "-")
    out_path = processed_root / f"team_advanced_stats_{int(season)}_asof_{safe}.csv"
    try:
        if out_path.is_file() and out_path.stat().st_size > 0 and _team_adv_stats_cache_is_fresh_local(out_path):
            return out_path
    except OSError:
        pass
    if str(league_code or "").strip().lower() == "nba":
        # `#473`: the vendored NBA builders can only fill season N (END year) from N's REGULAR-season games with
        # min_games=10 -- empty from the preseason to ~week 3, so every NBA sim ran with neutral team quality.
        # Syndicate's producer blends the prior regular season (shrunk) with the current one; see nba_team_inputs.
        from syndicate.features.shared import nba_team_inputs

        if nba_team_inputs.enabled():
            try:
                return nba_team_inputs.ensure_team_ratings_asof(processed_root=processed_root, season=int(season), as_of=as_of_s)
            except Exception as exc:  # noqa: BLE001 -- degrade to neutral team quality, loudly
                print(f"NBA_TEAM_RATINGS_PRODUCER_FAILED season={season} as_of={as_of_s} err={type(exc).__name__}: {exc}", flush=True)
                return None
    package_name = "wnba_betting" if str(league_code or "").strip().lower() != "nba" else "nba_betting"
    boxscores_mod, player_logs_mod = _import_advanced_stats_builders_local(package_name=package_name, processed_root=processed_root)
    if boxscores_mod is None and player_logs_mod is None:
        return None
    local_min_games = 1 if str(league_code or "").strip().lower() != "nba" else 10
    stats = None
    if boxscores_mod is not None:
        try:
            stats = boxscores_mod.compute_team_advanced_stats_from_boxscores(int(season), min_games=local_min_games, as_of=as_of_s)
        except Exception:
            stats = None
    if (stats is None or stats.empty) and player_logs_mod is not None:
        try:
            stats = player_logs_mod.compute_team_advanced_stats_from_player_logs(int(season), min_games=local_min_games, as_of=as_of_s)
        except Exception:
            stats = None
    if stats is None or stats.empty:
        return None
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        stats.to_csv(out_path, index=False)
        return out_path
    except Exception:
        return None


def _load_team_advanced_stats_asof_local(*, processed_root: Path, season: int, as_of_date_str: str, league_code: str = ""):
    import pandas as pd

    # `#468`: ensure the as-of file is fresh (or build it) BEFORE reading --
    # this is the reachability fix. `league_code` defaults to "" for
    # backward compatibility with any caller that hasn't been updated to
    # pass it -- an empty code SKIPS the ensure step entirely (old
    # read-only behavior, unchanged) rather than guessing a league, since
    # guessing wrong would point the builder at the wrong boxscores
    # directory. Every call site in this file has been updated to pass it;
    # this default only protects an external caller this pass didn't find.
    # If the ensure step can't build anything (e.g. no boxscores cached),
    # the read below falls through to whatever's already on disk, exactly
    # as before this fix.
    if league_code:
        _ensure_team_advanced_stats_asof_local(
            processed_root=processed_root,
            league_code=league_code,
            season=int(season),
            as_of_date_str=str(as_of_date_str),
        )

    from syndicate.features.shared import nba_team_inputs

    # `#473`: off must equal the pre-fix inputs even on a disk holding files the NBA producer wrote.
    ignore_ours = str(league_code or "").strip().lower() == "nba" and not nba_team_inputs.enabled()
    cache_key = (str(processed_root), int(season), str(as_of_date_str).strip(), ignore_ours)
    cached = _TEAM_ADVANCED_STATS_CACHE_LOCAL.get(cache_key)
    if cached is not None:
        return cached
    file_asof = processed_root / f"team_advanced_stats_{int(season)}_asof_{str(as_of_date_str).strip()}.csv"
    file_season = processed_root / f"team_advanced_stats_{int(season)}.csv"

    def _has_content(path: Path) -> bool:
        # A 0-byte file (seen in production after a partial/failed write) must
        # not shadow the season fallback -- pd.read_csv raises on it and the
        # whole loader would return empty, flattening every team to baseline.
        try:
            return path.is_file() and path.stat().st_size > 0
        except OSError:
            return False

    file_path = file_asof if _has_content(file_asof) else file_season
    if not _has_content(file_path):
        _TEAM_ADVANCED_STATS_CACHE_LOCAL[cache_key] = pd.DataFrame()
        return _TEAM_ADVANCED_STATS_CACHE_LOCAL[cache_key]
    try:
        import numpy as np

        df = pd.read_csv(file_path)
        if df is None or df.empty or (ignore_ours and "source" in df.columns and df["source"].map(nba_team_inputs.is_ours).all()):
            df = pd.DataFrame()
            _TEAM_ADVANCED_STATS_CACHE_LOCAL[cache_key] = df
            return df
        df = df.copy()
        df.columns = [str(column).strip() for column in df.columns]
        team_col = "team" if "team" in df.columns else ("team_tri" if "team_tri" in df.columns else None)
        if team_col is None:
            df = pd.DataFrame()
            _TEAM_ADVANCED_STATS_CACHE_LOCAL[cache_key] = df
            return df
        df[team_col] = df[team_col].astype(str).str.upper().str.strip()
        if team_col != "team":
            df = df.rename(columns={team_col: "team"})
        for column in ["pace", "off_rtg", "def_rtg", "efg_pct", "tov_pct", "orb_pct", "ft_rate", "fg3a_rate", "fg3_pct", "ts_pct", "ast_per_100", "games"]:
            if column in df.columns:
                df[column] = pd.to_numeric(df[column], errors="coerce")
        for column in ["efg_pct", "tov_pct", "orb_pct", "fg3a_rate", "fg3_pct", "ts_pct"]:
            if column in df.columns:
                df[column] = df[column].map(_norm_pct01_local)
        if "ft_rate" in df.columns:
            df["ft_rate"] = df["ft_rate"].map(_norm_pct01_local)
        df = df.replace([np.inf, -np.inf], np.nan)
        df = df.dropna(subset=["team"]).reset_index(drop=True)
        _TEAM_ADVANCED_STATS_CACHE_LOCAL[cache_key] = df
        return df
    except Exception:
        df = pd.DataFrame()
        _TEAM_ADVANCED_STATS_CACHE_LOCAL[cache_key] = df
        return df


def _team_adv_row_local(df, team_tri: str) -> dict[str, float] | None:
    try:
        import numpy as np
    except Exception:
        np = None
    if df is None or getattr(df, "empty", True):
        return None
    team = str(team_tri or "").upper().strip()
    if not team or "team" not in getattr(df, "columns", []):
        return None
    match = df[df["team"].astype(str).str.upper().str.strip() == team]
    if match.empty:
        return None
    row = match.iloc[0].to_dict()
    out: dict[str, float] = {}
    for key in ["pace", "off_rtg", "def_rtg", "efg_pct", "tov_pct", "orb_pct", "ft_rate", "games"]:
        try:
            value = float(row.get(key))
            out[key] = float(value) if (np is None or np.isfinite(value)) else float("nan")
        except Exception:
            out[key] = float("nan")
    return out


def _league_means_local(df, *, league) -> dict[str, float]:
    if df is None or getattr(df, "empty", True):
        return {
            "pace": getattr(league, "baseline_pace"),
            "off_rtg": getattr(league, "baseline_off_rating"),
            "def_rtg": getattr(league, "baseline_def_rating"),
            "tov_pct": 0.135,
            "orb_pct": 0.240,
            "ft_rate": 0.220,
        }

    def _mean_col(column: str, default: float) -> float:
        try:
            import pandas as pd
            import numpy as np

            if column not in df.columns:
                return float(default)
            arr = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
            mean_val = float(np.nanmean(arr))
            return float(mean_val) if np.isfinite(mean_val) else float(default)
        except Exception:
            return float(default)

    return {
        "pace": _mean_col("pace", getattr(league, "baseline_pace")),
        "off_rtg": _mean_col("off_rtg", getattr(league, "baseline_off_rating")),
        "def_rtg": _mean_col("def_rtg", getattr(league, "baseline_def_rating")),
        "tov_pct": _mean_col("tov_pct", 0.135),
        "orb_pct": _mean_col("orb_pct", 0.240),
        "ft_rate": _mean_col("ft_rate", 0.220),
    }


def _team_adj_from_advanced_stats_local(*, processed_root: Path, date_str: str, home_tri: str, away_tri: str, league) -> tuple[dict[str, float] | None, dict[str, float] | None, float, dict[str, Any]]:
    diag: dict[str, Any] = {"attempted": True, "applied": False, "source": None, "as_of": str(date_str)}
    try:
        import numpy as np

        season = _season_from_date_str_local(date_str=date_str, league=league)
        if season <= 0:
            diag["reason"] = "bad_season"
            return None, None, 1.0, diag
        # The as-of file is written with a compact YYYYMMDD suffix
        # (team_advanced_stats_2026_asof_20260716.csv), not the ISO YYYY-MM-DD
        # date_str used everywhere else -- same conversion _load_adv_map
        # already does. Passing the dashed date here made the as-of lookup
        # miss every time, falling through to the seasonal file (a known
        # stale/empty placeholder in this pipeline), so home/away team
        # adjustments came back None and every sim ran both teams at
        # identical league-baseline efficiencies.
        compact_date_str = str(date_str).strip().replace("-", "")
        df = _load_team_advanced_stats_asof_local(processed_root=processed_root, season=int(season), as_of_date_str=compact_date_str, league_code=str(getattr(league, "code", "") or ""))
        if df is None or df.empty:
            diag["reason"] = "missing_team_advanced_stats"
            return None, None, 1.0, diag
        try:
            diag["source"] = str(df["source"].iloc[0]) if "source" in df.columns and not df["source"].empty else "cache"
        except Exception:
            diag["source"] = "cache"
        home_row = _team_adv_row_local(df, home_tri)
        away_row = _team_adv_row_local(df, away_tri)
        league_means = _league_means_local(df, league=league)
        diag["league"] = league_means
        diag["home"] = home_row
        diag["away"] = away_row
        if not home_row or not away_row:
            diag["reason"] = "team_not_found"
            return None, None, 1.0, diag
        pace_vals = [float(home_row.get("pace", float("nan"))), float(away_row.get("pace", float("nan")))]
        pace_vals = [value for value in pace_vals if np.isfinite(value) and value > 0]
        league_pace = float(league_means.get("pace", getattr(league, "baseline_pace")))
        if pace_vals and np.isfinite(league_pace) and league_pace > 0:
            pace_match = float(np.mean(pace_vals))
            pace_mult = float(np.clip(pace_match / league_pace, 0.92, 1.08))
        else:
            pace_mult = 1.0
        league_off = float(league_means.get("off_rtg", getattr(league, "baseline_off_rating")))
        league_def = float(league_means.get("def_rtg", getattr(league, "baseline_def_rating")))

        def _ratio(value: float, base: float, lo: float, hi: float) -> float:
            try:
                value = float(value)
                base = float(base)
                if (not np.isfinite(value)) or (not np.isfinite(base)) or base <= 0:
                    return 1.0
                return float(np.clip(value / base, lo, hi))
            except Exception:
                return 1.0

        eff_h = _ratio(float(home_row.get("off_rtg", float("nan"))), league_off, 0.85, 1.15) * _ratio(float(away_row.get("def_rtg", float("nan"))), league_def, 0.90, 1.10)
        eff_a = _ratio(float(away_row.get("off_rtg", float("nan"))), league_off, 0.85, 1.15) * _ratio(float(home_row.get("def_rtg", float("nan"))), league_def, 0.90, 1.10)
        eff_h = float(np.clip(eff_h, 0.80, 1.20))
        eff_a = float(np.clip(eff_a, 0.80, 1.20))
        league_tov = float(league_means.get("tov_pct", 0.135))
        league_orb = float(league_means.get("orb_pct", 0.240))
        league_ft = float(league_means.get("ft_rate", 0.220))
        home_adj = {
            "eff_mult": eff_h,
            "tov_mult": _ratio(float(home_row.get("tov_pct", float("nan"))), league_tov, 0.85, 1.15),
            "foul_mult": _ratio(float(home_row.get("ft_rate", float("nan"))), league_ft, 0.80, 1.25),
            "oreb_mult": _ratio(float(home_row.get("orb_pct", float("nan"))), league_orb, 0.75, 1.35),
        }
        away_adj = {
            "eff_mult": eff_a,
            "tov_mult": _ratio(float(away_row.get("tov_pct", float("nan"))), league_tov, 0.85, 1.15),
            "foul_mult": _ratio(float(away_row.get("ft_rate", float("nan"))), league_ft, 0.80, 1.25),
            "oreb_mult": _ratio(float(away_row.get("orb_pct", float("nan"))), league_orb, 0.75, 1.35),
        }
        # `#474`, HOME-COURT ADVANTAGE. Everything above this point describes
        # WHICH TEAMS are playing, never WHERE -- `home_adj`/`away_adj` are
        # each team's own season-long efficiency/four-factor ratios, so two
        # evenly-matched teams simulated identically regardless of venue.
        # This is the only place in the engine that knows both the venue
        # (home_tri vs away_tri) and the multiplier the sim consumes, so it
        # is where the venue effect belongs.
        #
        # Symmetric by construction (+delta home, -delta away): shifts MARGIN
        # by the measured amount while leaving the TOTAL untouched, which is
        # the correct shape for a venue effect. Applied multiplicatively on
        # top of team quality so a strong home team still gets both effects.
        hca = _load_home_court_advantage_local(processed_root=processed_root)
        if isinstance(hca, dict):
            try:
                home_mult = float(hca.get("home_eff_mult", 1.0))
                away_mult = float(hca.get("away_eff_mult", 1.0))
                # Re-clamp on READ, not just on write: the file is disk-backed
                # and rebuildable by anyone, so the engine must not trust its
                # bounds. Same defensive posture as the total-calibration
                # multiplier's own clip in the vendored sim.
                home_mult = float(np.clip(home_mult, 0.97, 1.03))
                away_mult = float(np.clip(away_mult, 0.97, 1.03))
                if np.isfinite(home_mult) and np.isfinite(away_mult):
                    home_adj["eff_mult"] = float(home_adj["eff_mult"]) * home_mult
                    away_adj["eff_mult"] = float(away_adj["eff_mult"]) * away_mult
                    diag["hca_applied"] = True
                    diag["hca_home_mult"] = home_mult
                    diag["hca_away_mult"] = away_mult
                    diag["hca_mean_home_margin"] = (hca.get("measured") or {}).get("mean_home_margin")
                    diag["hca_games"] = (hca.get("measured") or {}).get("games")
            except Exception as exc:
                diag["hca_applied"] = False
                diag["hca_reason"] = str(exc)
        else:
            diag["hca_applied"] = False
            diag["hca_reason"] = "home_court_advantage.json absent or not ok"

        diag["applied"] = True
        diag["pace_mult"] = pace_mult
        diag["home_adj"] = home_adj
        diag["away_adj"] = away_adj
        return home_adj, away_adj, pace_mult, diag
    except Exception as exc:
        diag["reason"] = str(exc)
        return None, None, 1.0, diag


def _compute_player_priors_cached_local(*, processed_root: Path, asof_date_str: str, days_back: int):
    from . import basketball_props_onnx

    cfg = basketball_props_onnx.PlayerPriorsConfig(days_back=int(days_back))
    return basketball_props_onnx.compute_player_priors_local(
        processed_root=processed_root,
        date_str=str(asof_date_str),
        cfg=cfg,
    )


def _load_smartsim_total_calibration_local(*, processed_root: Path) -> dict[str, Any]:
    file_path = processed_root / "smart_sim_total_calibration.json"
    if not file_path.exists():
        return {}
    try:
        obj = json.loads(file_path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _load_home_court_advantage_local(*, processed_root: Path) -> dict[str, Any] | None:
    """`#474`. Optional, same convention as the calibration loaders around it:
    absent file -> None -> no adjustment, which is exactly today's behaviour,
    so this can never make things worse than the no-HCA baseline it replaces.

    Built by `scripts/build_basketball_home_court_advantage.py`, which refuses
    to write below `--min-games` rather than ship a thin-sample constant.
    """
    file_path = processed_root / "home_court_advantage.json"
    if not file_path.exists():
        return None
    try:
        obj = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(obj, dict) or not obj.get("ok"):
        return None
    return obj


def _load_intervals_band_calibration_local(*, processed_root: Path) -> dict[str, Any] | None:
    file_path = processed_root / "intervals_band_calibration.json"
    if not file_path.exists():
        return None
    try:
        obj = json.loads(file_path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_intervals_time_profile_local(*, processed_root: Path, league_code: str | None = None) -> dict[str, Any] | None:
    """Load the interval time profile, REFUSING one fitted for a different
    segment geometry than the engine is currently using.

    `#480`. WHY THIS GUARD EXISTS, and why a comment would not have been
    enough. `#476`'s profile was fitted while `#478`'s bug was live, so it
    was measured against 180s segments on a 600s quarter and its segment-4
    multiplier is 0.819 -- an 18% DOWN-correction whose entire job was to
    cancel a bias that `#478` has now removed at the source. Applied to
    corrected 150s segments it would suppress a segment that no longer needs
    suppressing: a double-correction, silently, in the direction of the
    original bug.

    The profile stamps `measured.segment_seconds`, so the mismatch is
    detectable rather than merely knowable. Refusing on mismatch converts
    "somebody must remember to rebuild this after the deploy" into an
    invariant the code enforces on its own -- the same lesson `#467`/`#468`
    taught about inputs that are CONSUMED but silently wrong: a neutral
    default is indistinguishable from a working feature at every level
    except the data.

    Refusal is fail-SAFE: returning None means the engine applies no time
    profile at all, which is exactly the uncorrected behaviour that was in
    place before `#476` and is correct while awaiting a post-`#478` refit.
    """
    file_path = processed_root / "intervals_time_profile.json"
    if not file_path.exists():
        return None
    try:
        obj = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    fitted_raw = (obj.get("measured") or {}).get("segment_seconds") if isinstance(obj.get("measured"), dict) else None
    if fitted_raw is not None:
        try:
            fitted = int(round(float(fitted_raw)))
            current = int(_local_boxscore_geometry(league_code)[0])
        except Exception:
            return obj
        if fitted != current:
            print(
                f"[basketball_props_smart_sim] INTERVALS_TIME_PROFILE_REFUSED "
                f"league={league_code or 'nba'} fitted_segment_seconds={fitted} "
                f"current_segment_seconds={current} -- profile was fitted for a "
                f"different geometry; ignoring it rather than double-correcting. "
                f"Rebuild with scripts/build_basketball_interval_calibration.py",
                flush=True,
            )
            return None
    return obj


def _load_player_stat_calibration_local(*, processed_root: Path) -> dict[str, Any] | None:
    file_path = processed_root / "player_stat_calibration.json"
    if not file_path.exists():
        return None
    try:
        obj = json.loads(file_path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _team_players_from_props_local(*, props_df, team_tri: str, opp_tri: str, processed_root: Path | None = None, date_str: str | None = None):
    import pandas as pd

    df = props_df.copy() if isinstance(props_df, pd.DataFrame) else pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    if "player_name" not in df.columns:
        return pd.DataFrame()
    if "team" in df.columns:
        df["team"] = df["team"].astype(str).map(lambda value: str(_to_tricode_local(value) or str(value or "").strip().upper()).strip().upper())
    if "opponent" in df.columns:
        df["opponent"] = df["opponent"].astype(str).map(lambda value: str(_to_tricode_local(value) or str(value or "").strip().upper()).strip().upper())
    team_u = str(team_tri or "").upper().strip()
    opp_u = str(opp_tri or "").upper().strip()
    out = pd.DataFrame()
    team_only = pd.DataFrame()
    if "team" in df.columns:
        team_only = df[df["team"] == team_u].copy()
    if ("team" in df.columns) and ("opponent" in df.columns):
        out = df[(df["team"] == team_u) & (df["opponent"] == opp_u)].copy()
    elif {"home_team", "away_team"}.issubset(set(df.columns)):
        tmp = df.copy()
        tmp["home_tri"] = tmp["home_team"].astype(str).map(lambda value: str(_to_tricode_local(value) or str(value or "").strip().upper()).strip().upper())
        tmp["away_tri"] = tmp["away_team"].astype(str).map(lambda value: str(_to_tricode_local(value) or str(value or "").strip().upper()).strip().upper())
        matchup_mask = ((tmp["home_tri"] == team_u) & (tmp["away_tri"] == opp_u)) | ((tmp["home_tri"] == opp_u) & (tmp["away_tri"] == team_u))
        tmp = tmp[matchup_mask].copy()
        if tmp.empty:
            return tmp
        roster_names: set[str] = set()
        roster_position_map: dict[str, str] = {}
        if processed_root is not None and date_str:
            try:
                roster_df = _team_players_from_processed_rosters_local(
                    processed_root=processed_root,
                    date_str=str(date_str),
                    home_tri=team_u,
                    away_tri=opp_u,
                    team_tri=team_u,
                )
                if roster_df is not None and not roster_df.empty and "player_name" in roster_df.columns:
                    roster_names = {
                        _norm_name_key(value)
                        for value in roster_df["player_name"].astype(str).tolist()
                        if str(value or "").strip()
                    }
                    if "position" in roster_df.columns:
                        for _, row in roster_df.iterrows():
                            pname = str(row.get("player_name") or "").strip()
                            pos = str(row.get("position") or "").strip()
                            if pname:
                                roster_position_map[_norm_name_key(pname)] = pos
            except Exception:
                roster_names = set()
                roster_position_map = {}
        if roster_names:
            tmp_unfiltered = tmp.copy()
            player_keys = tmp["player_name"].astype(str).map(_norm_name_key)
            tmp = tmp[player_keys.isin(roster_names)].copy()
            if tmp.empty:
                # Keep market-derived players when roster normalization removes every row.
                tmp = tmp_unfiltered
            if roster_position_map and "player_name" in tmp.columns:
                tmp["position"] = tmp["player_name"].astype(str).map(lambda pname: roster_position_map.get(_norm_name_key(pname), ""))
                tmp.loc[tmp["position"].eq(""), "position"] = None
        tmp["team"] = team_u
        tmp["opponent"] = opp_u
        out = tmp.copy()
    try:
        if (not team_only.empty) and (out is not None) and (len(out) < 8):
            out = team_only
    except Exception:
        pass
    if (out is None or out.empty) and (not team_only.empty):
        out = team_only
    # Merge position data from rosters (applies to all code paths)
    if processed_root is not None and date_str and not out.empty and 'player_name' in out.columns:
        try:
            roster_df = _team_players_from_processed_rosters_local(processed_root=processed_root, date_str=str(date_str), home_tri=team_u, away_tri=opp_u, team_tri=team_u)
            if roster_df is not None and not roster_df.empty and 'position' in roster_df.columns:
                roster_position_map: dict[str, str] = {}
                for idx, row in roster_df.iterrows():
                    pname = str(row.get('player_name', '')).strip()
                    pos = str(row.get('position', '')).strip()
                    if pname:
                        roster_position_map[_norm_name_key(pname)] = pos
                if roster_position_map:
                    out['position'] = out['player_name'].astype(str).map(lambda pname: roster_position_map.get(_norm_name_key(pname), ''))
                    out.loc[out['position'].eq(''), 'position'] = None
        except Exception:
            pass
    if out.empty:
        return out
    if "playing_today" in out.columns:
        try:
            pt = out["playing_today"].astype(str).str.lower().str.strip()
            out = out[~pt.isin(["false", "0", "no", "n"])].copy()
        except Exception:
            pass
    # Filter to only players with significant playing time (predicted minutes >= 10)
    # This excludes bench players with minimal minutes (typically set to 8.0 or 0)
    if "pred_min" in out.columns and len(out) > 12:  # Only apply filter if we have many players (likely full roster)
        try:
            pred_min = pd.to_numeric(out["pred_min"], errors="coerce").fillna(0)
            out = out[pred_min >= 10.0].copy()
            # If filter removed too many players, relax to pred_min > 0
            if len(out) < 5:
                pred_min = pd.to_numeric(out["pred_min"], errors="coerce").fillna(0)
                out = out[pred_min > 0].copy()
        except Exception:
            pass
    if "player_name" in out.columns:
        out["player_name"] = out["player_name"].astype(str).str.strip()
        out = out[out["player_name"].ne("")].copy()
    try:
        if "player_name" in out.columns:
            if "team" in out.columns:
                out = out.drop_duplicates(subset=["player_name", "team"], keep="last")
            else:
                out = out.drop_duplicates(subset=["player_name"], keep="last")
    except Exception:
        pass
    return out


def _excluded_keys_for_source_filter(excluded_map: dict, teams, smart_sim_module) -> dict[str, set[str]]:
    """The excluded-player map for one game, keyed so the vendored sim's pool filter can MATCH it.

    Syndicate builds exclusion keys with `_norm_name_key`, which keeps apostrophes and periods ("NY'CEARA PRYOR",
    "P.J. WASHINGTON"). The vendored `simulate_smart_game` drops excluded players by comparing against
    `_norm_player_key(player_name)`, which strips them ("NYCEARA PRYOR"). Measured 2026-10-05 on the first production
    10-07 WNBA sims: two players excluded by the availability rule (Ny'Ceara Pryor, Ta'Niya Latson) were simulated anyway,
    and any injured player with punctuation in her name (A'ja Wilson) would have been too -- WNBA and NBA alike
    (lane basketball-injury-exclusion-reinclusion). Every key is passed in BOTH forms: as built, and through the sim
    module's own `_norm_player_key` (or a punctuation-stripped fallback when the module has none). A set membership
    test, so an extra form can only match the same name."""
    norm = getattr(smart_sim_module, "_norm_player_key", None)

    def _alt(key: str) -> str:
        if callable(norm):
            try:
                return str(norm(key) or "").strip().upper()
            except Exception:
                pass
        return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", "", key.upper())).strip()

    out: dict[str, set[str]] = {}
    for team in teams:
        keys = {str(k or "").strip().upper() for k in (excluded_map.get(team) or set()) if str(k or "").strip()}
        out[str(team)] = keys | {a for a in (_alt(k) for k in keys) if a}
    return out


def _props_pool_for_teams_local(props_df, teams) -> dict[str, list[str]]:
    """{team: sorted `_norm_name_key`s of the props_df rows on that team} -- the player pool a sim of these teams is
    built from, before the sim's own pruning. Stamped into each sim (`context.props_pool`) and compared on reuse
    (lane nba-current-rosters; `smart_sim_reuse.props_pool_verdict`)."""
    out: dict[str, list[str]] = {str(t).strip().upper(): [] for t in teams}
    try:
        if props_df is None or "player_name" not in props_df.columns or "team" not in props_df.columns:
            return out
        tri = props_df["team"].astype(str).map(lambda v: str(_to_tricode_local(v) or str(v or "").strip().upper()).strip().upper())
        for team in out:
            names = props_df.loc[tri == team, "player_name"]
            out[team] = sorted({k for k in (_norm_name_key(n) for n in names) if k})
    except Exception:
        return out
    return out


def _call_source_simulate_smart_game_local(*, processed_root: Path, league_code: str, kwargs: dict[str, Any]):
    """One game through Syndicate's smart-sim ORCHESTRATOR (plan P6), then the bridge's post-processing.

    Until P6 this ``setattr``-ed 29 replacement lambdas onto the VENDORED ``smart_sim`` module, called
    its ``simulate_smart_game``, and restored the originals in a ``finally``. The orchestrator is now
    ``syndicate/features/basketball_engine/orchestrator`` and calls those 29 ports directly
    (``orchestrator/hooks.py``); nothing is patched. Parity against the vendored orchestrator, every leaf
    of the output on real production games: ``scripts/basketball_orchestrator_parity.py``.
    """
    from syndicate.features.basketball_engine.orchestrator import OrchestratorEnv, simulate_smart_game
    from syndicate.features.basketball_engine.orchestrator.prop_ladders import build_exact_ladder_payload

    # One list per game call; see `_attach_sim_distributions_local`. The orchestrator's per-draw hook fills it.
    recorded_draws: list[dict[str, Any]] = []
    orch = OrchestratorEnv.for_processed_root(processed_root, league_code, draw_sink=recorded_draws)
    # The orchestrator's signature has no processed_root (it reads `orch.paths`) and no **kwargs
    # catch-all: drop what it does not declare, as the vendored call did.
    params = inspect.signature(simulate_smart_game).parameters
    accepts_var_keyword = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    call_kwargs = {k: v for k, v in kwargs.items() if k != "orch" and (accepts_var_keyword or k in params)}
    out = simulate_smart_game(**call_kwargs, orch=orch)
    _attach_sim_distributions_local(
        out,
        recorded_draws,
        build_ladder=build_exact_ladder_payload,
        # (todo #820) h2 + every OT draw, per league; OFF unless SYNDICATE_<LEAGUE>_SIM_H2_INCLUDES_OT is set.
        h2_includes_ot=_sim_h2_includes_ot_local(league_code),
    )
    # Shrink per-minute prop rates toward each player's own as-of rate (lane wnba-sim-rate-shrink): moves the means
    # and SHIFTS the ladders, width untouched; runs BEFORE the widening below. WNBA-only, OFF unless
    # SYNDICATE_WNBA_SIM_RATE_SHRINK is set.
    from syndicate.features.shared.wnba_sim_rate_shrink import apply_rate_shrink

    apply_rate_shrink(
        out,
        league_code=league_code,
        processed_root=processed_root,
        build_ladder=build_exact_ladder_payload,
        name_key=_norm_name_key,
    )
    # Negative-binomial shape for the reb/ast/threes ladders at the (shrunk) mean (lane wnba-prop-shape). WNBA-only,
    # OFF unless SYNDICATE_WNBA_PROP_SHAPE is set; after the rate shrink, before any widening.
    from syndicate.features.shared.wnba_prop_shape import apply_prop_shape

    apply_prop_shape(
        out,
        league_code=league_code,
        processed_root=processed_root,
        build_ladder=build_exact_ladder_payload,
        name_key=_norm_name_key,
    )
    # Widen the prop ladders to their measured width (lane wnba-prop-dispersion). WNBA-only and OFF unless
    # SYNDICATE_WNBA_PROP_DISPERSION is set; runs AFTER the combo ladders above so pr/pa/ra are widened too.
    from syndicate.features.shared.wnba_prop_dispersion import apply_prop_dispersion

    apply_prop_dispersion(
        out,
        league_code=league_code,
        processed_root=processed_root,
        build_ladder=build_exact_ladder_payload,
    )
    # NBA prop calibration (lane nba-prop-calibration, LOANED call site): per-minute rate shrink of the means +
    # NBA-fit sd/ladder scale. NBA-only and OFF unless SYNDICATE_NBA_PROP_CALIBRATION is set; a no-op for WNBA.
    from syndicate.features.shared.nba_prop_calibration import apply_nba_prop_calibration

    apply_nba_prop_calibration(
        out,
        league_code=league_code,
        processed_root=processed_root,
        build_ladder=build_exact_ladder_payload,
        name_key=_norm_name_key,
    )
    # NBA bench-only minutes re-share (basketball owner 2026-12-08): the sim gives role players too few minutes;
    # scales bench minutes, means and ladders by the fitted k. NBA-only, OFF unless SYNDICATE_NBA_SIM_MINUTES_RESHARE.
    from syndicate.features.shared.nba_sim_minutes_reshare import apply_nba_minutes_reshare

    apply_nba_minutes_reshare(out, league_code=league_code, build_ladder=build_exact_ladder_payload)
    return out


# THE DRAWS THE SIM THROWS AWAY, PUBLISHED  [2026-09-18, lane wnba-sim-distributions].
#
# The vendored `simulate_smart_game` keeps every draw's team quarter scores and
# player lines in local arrays, then publishes only p10/p50/p90 plus a
# probability at ONE line (`score.p_total_over` at the market total), and
# ladders for single stats plus `pra`. Measured on Layer 2, 2026-09-18 21:55Z,
# WNBA:
#   - 437 of 562 game rows could not be priced ("sim priced only its own market
#     line; this is an alternate line the sim's 3-point quantile summary cannot
#     answer");
#   - 101 half/quarter rows had no projection at all;
#   - 58 combo props shipped a mean only ("model ships means, not a
#     distribution").
#
# The per-draw helper is Syndicate's own (`_simulate_pbp_game_boxscore_local`,
# reached through orchestrator/hooks.py), so each draw can be recorded there and the distributions
# rebuilt HERE from the same draws. No vendor file changes, so a re-pull
# cannot revert this.
#
# Market anchoring is PRE-sim (`_apply_market_anchor_local` moves the team
# means that drive every draw), so these distributions agree with the sim's own
# `p_total_over` / `p_home_cover` with no further shift. `regulation` is what
# the vendor's own score block uses (quarters only); `full` adds overtime,
# which is what full-game totals and spreads settle on.
_SIM_DIST_SEGMENTS_LOCAL: dict[str, tuple[int, ...]] = {
    "q1": (0,), "q2": (1,), "q3": (2,), "q4": (3,),
    "h1": (0, 1), "h2": (2, 3),
    "regulation": (0, 1, 2, 3),
}
_SIM_COMBO_LADDERS_LOCAL: dict[str, tuple[str, ...]] = {
    "pr": ("pts", "reb"), "pa": ("pts", "ast"), "ra": ("reb", "ast"),
}

# SECOND HALF = Q3 + Q4 + EVERY OVERTIME, the way it settles  [2026-11-16, todo #820, lane nba-pregame-h2-ot].
#
# `h2` above is quarters 3+4 only. Every book settles a second-half line with all its overtime periods (DraftKings,
# FanDuel, BetMGM, Pinnacle: `bet_status_nba._OVERTIME_RULES`; WNBA: `bet_status_wnba._segment_points`), and so do
# the board's own actuals (`segment_actuals._NBA_SEGMENTS["h2"] = (3, 4, None)`) and the live re-sim
# (`nba/live_resim._segments`). So an OT draw's h2 histogram value is short its OT points. Measured on 197
# production NBA sims (10-20..11-15): mean(h2) == mean(q3) + mean(q4) to 1e-14 on every file, and the sims tie
# after regulation in 411 of 20,100 draws (2.0%).
#
# DEFAULT OFF, per league: SYNDICATE_NBA_SIM_H2_INCLUDES_OT / SYNDICATE_WNBA_SIM_H2_INCLUDES_OT (1/true/yes/on).
# Off, the output is byte-identical to before. On, h2 adds each draw's OT points and `score.dist` gains
# `h2_includes_ot: true`; a file WITHOUT that key has the old quarters-only h2. The switch is read when a sim is
# BUILT: an existing sim file is reused as it is (`_smart_sim_run_date_local`'s reuse checks never look at it), so
# flipping it reaches only sims built afterwards, and an existing slate needs a re-sim.
_SIM_H2_OT_SWITCH_ENV_LOCAL: dict[str, str] = {
    "nba": "SYNDICATE_NBA_SIM_H2_INCLUDES_OT",
    "wnba": "SYNDICATE_WNBA_SIM_H2_INCLUDES_OT",
}


def _sim_h2_includes_ot_local(league_code: Any, env: Any = None) -> bool:
    """True when this league's switch is on. Absent, empty, unknown or any other value is OFF."""
    name = _SIM_H2_OT_SWITCH_ENV_LOCAL.get(str(league_code or "nba").strip().lower())
    if not name:
        return False
    raw = str((env if env is not None else os.environ).get(name) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _recording_sim_draws_local(simulate_draw, recorded_draws: list[dict[str, Any]]):
    """Wrap the per-draw boxscore helper: same call, same return, and a compact copy kept."""

    def recording(**inner_kwargs):
        result = simulate_draw(**inner_kwargs)
        try:
            h_box, a_box, hq_i, aq_i = result
            recorded_draws.append({
                "hq": [int(x or 0) for x in list(hq_i or [0, 0, 0, 0])[:4]],
                "aq": [int(x or 0) for x in list(aq_i or [0, 0, 0, 0])[:4]],
                "hot": [int(x or 0) for x in ((h_box or {}).get("ot_pts") or []) if x is not None],
                "aot": [int(x or 0) for x in ((a_box or {}).get("ot_pts") or []) if x is not None],
                "home": {
                    str((p or {}).get("player_name") or "").strip(): tuple(int((p or {}).get(s) or 0) for s in ("pts", "reb", "ast"))
                    for p in ((h_box or {}).get("players") or [])
                },
                "away": {
                    str((p or {}).get("player_name") or "").strip(): tuple(int((p or {}).get(s) or 0) for s in ("pts", "reb", "ast"))
                    for p in ((a_box or {}).get("players") or [])
                },
            })
        except Exception:
            # A draw whose shape this cannot read is simply not recorded. The
            # sim's own result is returned untouched either way.
            pass
        return result

    return recording


def _histogram_local(values: list[int]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[str(int(value))] = counts.get(str(int(value)), 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: int(kv[0])))


def _attach_sim_distributions_local(
    out: Any, recorded_draws: list[dict[str, Any]], *, build_ladder: Any = None, h2_includes_ot: bool = False
) -> None:
    """Add `score.dist` (total and margin histograms per segment) and the
    `pr`/`pa`/`ra` ladders to a smart-sim result, from its own recorded draws.

    `h2_includes_ot` (todo #820, default False): `h2` adds each draw's overtime points, as every book and
    `segment_actuals` settle a second half, and `score.dist` is stamped `h2_includes_ot: true`. False leaves
    the output exactly as before (quarters 3+4, no stamp).

    Adds keys only; never changes one the sim wrote. Never raises. A result
    with no recorded draws (the legacy non-PBP path) is left as it was.
    """
    try:
        if not isinstance(out, dict) or not recorded_draws:
            return
        segments: dict[str, dict[str, Any]] = {}
        for segment, quarters in _SIM_DIST_SEGMENTS_LOCAL.items():
            home = [sum(d["hq"][q] for q in quarters) for d in recorded_draws]
            away = [sum(d["aq"][q] for q in quarters) for d in recorded_draws]
            if segment == "h2" and h2_includes_ot:
                home = [h + sum(d["hot"]) for h, d in zip(home, recorded_draws)]
                away = [a + sum(d["aot"]) for a, d in zip(away, recorded_draws)]
            segments[segment] = {
                "total": _histogram_local([h + a for h, a in zip(home, away)]),
                "margin": _histogram_local([h - a for h, a in zip(home, away)]),
            }
        full_home = [sum(d["hq"]) + sum(d["hot"]) for d in recorded_draws]
        full_away = [sum(d["aq"]) + sum(d["aot"]) for d in recorded_draws]
        segments["full"] = {
            "total": _histogram_local([h + a for h, a in zip(full_home, full_away)]),
            "margin": _histogram_local([h - a for h, a in zip(full_home, full_away)]),
        }
        score = out.get("score")
        if isinstance(score, dict):
            score["dist"] = {
                "n": len(recorded_draws),
                "margin_frame": "home_minus_away",
                "segments": segments,
                "source": "syndicate_recorded_draws",
            }
            if h2_includes_ot:
                score["dist"]["h2_includes_ot"] = True
        if not callable(build_ladder):
            return
        players = out.get("players")
        if not isinstance(players, dict):
            return
        for side in ("home", "away"):
            by_name: dict[str, list[tuple[int, int, int]]] = {}
            for draw in recorded_draws:
                for name, line in (draw.get(side) or {}).items():
                    if name:
                        by_name.setdefault(name, []).append(line)
            for row in players.get(side) or []:
                if not isinstance(row, dict):
                    continue
                lines = by_name.get(str(row.get("player_name") or "").strip())
                if not lines:
                    continue
                ladders = row.get("prop_ladders")
                if not isinstance(ladders, dict):
                    ladders = {}
                    row["prop_ladders"] = ladders
                stat_index = {"pts": 0, "reb": 1, "ast": 2}
                for key, stats in _SIM_COMBO_LADDERS_LOCAL.items():
                    if key in ladders:
                        continue
                    payload = build_ladder([sum(line[stat_index[s]] for s in stats) for line in lines])
                    if payload:
                        ladders[key] = payload
    except Exception as exc:  # noqa: BLE001 -- enrichment must never cost the sim its result
        print(f"[basketball_props_smart_sim] SIM_DISTRIBUTIONS_FAILED {type(exc).__name__}: {exc}", flush=True)


def _prune_stale_smart_sim_outputs_local(*, processed_root: Path, date_str: str, expected_matchups: set[tuple[str, str]], out_prefix: str = "smart_sim", remove_all: bool = False) -> int:
    removed = 0
    try:
        out_prefix_s = str(out_prefix or "smart_sim").strip() or "smart_sim"
        expected = {
            f"{out_prefix_s}_{date_str}_{str(home_tri or '').strip().upper()}_{str(away_tri or '').strip().upper()}.json"
            for home_tri, away_tri in (expected_matchups or set())
            if str(home_tri or "").strip() and str(away_tri or "").strip()
        }
        for file_path in processed_root.glob(f"{out_prefix_s}_{date_str}_*.json"):
            if (not remove_all) and file_path.name in expected:
                continue
            try:
                file_path.unlink()
                removed += 1
            except Exception:
                continue
    except Exception:
        return removed
    return removed


def _smart_sim_injuries_excluded_map_for_date_local(*, processed_root: Path, raw_root: Path, date_str: str, props_df):
    import pandas as pd

    out: dict[str, set[str]] = {}
    ds_s = str(date_str).strip()

    def _norm_player_key(value: object) -> str:
        return _norm_name_key(value)

    def _add(tri: str, name: str) -> None:
        team = str(tri or "").strip().upper()
        if not team:
            return
        player_key = _norm_player_key(name)
        if not player_key:
            return
        out.setdefault(team, set()).add(player_key)

    try:
        cutoff_dt = pd.to_datetime(ds_s, errors="coerce")
        cutoff = cutoff_dt if pd.notna(cutoff_dt) else None
    except Exception:
        cutoff = None
    try:
        fresh_cutoff = (cutoff - pd.Timedelta(days=30)) if cutoff is not None else None
    except Exception:
        fresh_cutoff = None

    roster_name_to_tri: dict[str, str] = {}
    ls_allowed: dict[str, set[str]] = {}
    try:
        ls_path = processed_root / f"league_status_{ds_s}.csv"
        if ls_path.exists():
            lsdf = pd.read_csv(ls_path)
            if lsdf is not None and not lsdf.empty:
                if {"team", "player_name"}.issubset(set(lsdf.columns)):
                    tmp = lsdf.copy()
                    tmp["team"] = tmp["team"].astype(str).map(lambda value: str(_to_tricode_local(value) or value or "").strip().upper())
                    tmp["player_name"] = tmp["player_name"].astype(str)
                    for _, row in tmp.iterrows():
                        team = str(row.get("team") or "").strip().upper()
                        player_key = _norm_player_key(row.get("player_name"))
                        if team and player_key:
                            roster_name_to_tri.setdefault(player_key, team)
                    if "playing_today" in tmp.columns:
                        playing_mask = _truthy_mask(tmp["playing_today"])
                        for _, row in tmp[playing_mask].iterrows():
                            team = str(row.get("team") or "").strip().upper()
                            player_key = _norm_player_key(row.get("player_name"))
                            if team and player_key:
                                ls_allowed.setdefault(team, set()).add(player_key)
                        for _, row in tmp[~playing_mask].iterrows():
                            _add(str(row.get("team") or ""), str(row.get("player_name") or ""))
                    elif "injury_status" in tmp.columns:
                        status = tmp["injury_status"].astype(str).str.upper().str.strip()
                        excluded = status.isin({"OUT", "DOUBTFUL", "SUSPENDED", "INACTIVE", "REST"}) | status.str.contains("SEASON", na=False) | status.str.contains("INDEFINITE", na=False)
                        for _, row in tmp[excluded].iterrows():
                            _add(str(row.get("team") or ""), str(row.get("player_name") or ""))
    except Exception:
        roster_name_to_tri = {}
        ls_allowed = {}

    if not roster_name_to_tri:
        try:
            dts = pd.to_datetime(ds_s, errors="coerce")
            season_label = str(int(dts.year)) if not pd.isna(dts) else None
            candidates: list[Path] = []
            if season_label is not None:
                candidates.append(processed_root / f"rosters_{season_label}.csv")
            candidates.extend(sorted(processed_root.glob("rosters_*.csv")))
            seen: set[str] = set()
            for file_path in candidates:
                key = str(file_path)
                if key in seen or not file_path.exists():
                    continue
                seen.add(key)
                rdf = pd.read_csv(file_path)
                if rdf is None or rdf.empty:
                    continue
                cols = {column.upper(): column for column in rdf.columns}
                team_col = cols.get("TEAM_ABBREVIATION") or cols.get("TEAM") or cols.get("TEAM_TRI")
                name_col = cols.get("PLAYER") or cols.get("PLAYER_NAME")
                if not (team_col and name_col):
                    continue
                tmp = rdf[[team_col, name_col]].dropna().copy()
                tmp[team_col] = tmp[team_col].astype(str).str.strip().str.upper()
                for _, row in tmp.iterrows():
                    player_key = _norm_player_key(row.get(name_col))
                    team = str(row.get(team_col) or "").strip().upper()
                    if len(team) != 3:
                        team = str(_to_tricode_local(team) or "").strip().upper()
                    if player_key and team:
                        roster_name_to_tri.setdefault(player_key, team)
                if roster_name_to_tri:
                    break
        except Exception:
            pass

    try:
        excluded_path = processed_root / f"injuries_excluded_{ds_s}.csv"
        if excluded_path.exists():
            df = pd.read_csv(excluded_path)
            if df is not None and not df.empty:
                if "date" in df.columns:
                    df = df.copy()
                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                    df = df[df["date"].notna()].copy()
                    if cutoff is not None:
                        df = df[df["date"] <= cutoff].copy()
                    if fresh_cutoff is not None and "status" in df.columns:
                        status = df["status"].astype(str).str.upper().str.strip()
                        injury = df.get("injury", "").astype(str).str.upper().str.strip() if "injury" in df.columns else pd.Series([""] * len(df))
                        season_out = status.str.contains("SEASON", na=False) | status.str.contains("INDEFINITE", na=False) | status.str.contains("SEASON-ENDING", na=False)
                        season_out = season_out | injury.str.contains("OUT FOR SEASON", na=False) | injury.str.contains("SEASON-ENDING", na=False) | injury.str.contains("INDEFINITE", na=False)
                        df = df[(df["date"] >= fresh_cutoff) | season_out].copy()
                if "status" in df.columns:
                    status = df["status"].astype(str).str.upper().str.strip()
                    season_out = (status.str.contains("SEASON", na=False) & status.str.contains("OUT", na=False)) | status.str.contains("INDEFINITE", na=False) | status.str.contains("SEASON-ENDING", na=False)
                    df = df[status.isin({"OUT", "DOUBTFUL", "SUSPENDED", "INACTIVE", "REST"}) | season_out].copy()
                team_col = "team_tri" if "team_tri" in df.columns else ("team" if "team" in df.columns else None)
                name_col = "player" if "player" in df.columns else ("player_name" if "player_name" in df.columns else None)
                if team_col and name_col:
                    for _, row in df[[team_col, name_col]].dropna().iterrows():
                        _add(str(row.get(team_col) or ""), str(row.get(name_col) or ""))
    except Exception:
        pass

    try:
        raw_path = raw_root / "injuries.csv"
        if raw_path.exists():
            df = pd.read_csv(raw_path)
            if df is not None and not df.empty:
                if "date" in df.columns:
                    df = df.copy()
                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                    df = df[df["date"].notna()].copy()
                    if cutoff is not None:
                        df = df[df["date"] <= cutoff].copy()
                    # The feed is a stack of DAILY SNAPSHOTS and a returned player simply drops off the next one,
                    # so status comes from the LATEST SNAPSHOT on or before the game date -- never a player's latest
                    # row, which kept a returned player excluded for up to 30 days (measured 2026-10-06: Loyd and
                    # Talbot OUT on 10-04/10-05, absent from 10-06, still left out of both 10-07 sims). Same rule
                    # as basketball_props_availability.out_players_for_date.
                    if not df.empty:
                        day = df["date"].dt.normalize()
                        counts = day.value_counts().sort_index()
                        snapshot_day = counts.index[-1]
                        # A partial fetch would otherwise clear almost every exclusion (the permissive failure):
                        # a latest snapshot under half the previous one's rows is not trusted. EXCEPT the game
                        # date's own NBA report: it lists only the teams playing, so its size follows the slate.
                        # Measured 2026-10-22 (lane nba-injury-snapshot-overwrite): every game-day build of the
                        # 3-game 10-20 and 2-game 10-22 slates dropped it for the previous day's Rotowire/ESPN
                        # rows; on 10-20 that left DET's 4 OUT players in the pool.
                        latest_rows = df[day == snapshot_day]
                        own_official = (
                            cutoff is not None
                            and snapshot_day == cutoff.normalize()
                            and "source" in latest_rows.columns
                            # the NBA scraper's OFFICIAL_INJURY_SOURCE (not imported: it pulls pypdf/bs4 into the sim)
                            and bool((latest_rows["source"].astype(str) == "nba_official").all())
                        )
                        if own_official and len(counts) >= 2 and counts.iloc[-1] < 0.5 * counts.iloc[-2]:
                            print(
                                f"[smart_sim] INJURY_SNAPSHOT_OFFICIAL date={ds_s} rows={int(counts.iloc[-1])} "
                                f"previous={counts.index[-2].date()} rows={int(counts.iloc[-2])} -- the game date's own report, trusted",
                                flush=True,
                            )
                        elif len(counts) >= 2 and counts.iloc[-1] < 0.5 * counts.iloc[-2]:
                            print(
                                f"[smart_sim] INJURY_SNAPSHOT_PARTIAL date={ds_s} latest={snapshot_day.date()} rows={int(counts.iloc[-1])} "
                                f"previous={counts.index[-2].date()} rows={int(counts.iloc[-2])} -- using the previous snapshot",
                                flush=True,
                            )
                            snapshot_day = counts.index[-2]
                        df = df[day == snapshot_day].copy()
                        # A snapshot older than the freshness window counts only for its season-ending rows.
                        if fresh_cutoff is not None and snapshot_day < fresh_cutoff and "status" in df.columns:
                            status0 = df["status"].astype(str).str.upper().str.strip()
                            season_out0 = (status0.str.contains("SEASON", na=False) & status0.str.contains("OUT", na=False)) | status0.str.contains("INDEFINITE", na=False) | status0.str.contains("SEASON-ENDING", na=False)
                            df = df[season_out0].copy()
                status_col = "status" if "status" in df.columns else ("injury_status" if "injury_status" in df.columns else None)
                name_col = "player" if "player" in df.columns else ("player_name" if "player_name" in df.columns else None)
                team_col = "team" if "team" in df.columns else ("team_tri" if "team_tri" in df.columns else None)
                if status_col and name_col and team_col:
                    status = df[status_col].astype(str).str.upper().str.strip()
                    season_out = (status.str.contains("SEASON", na=False) & status.str.contains("OUT", na=False)) | status.str.contains("INDEFINITE", na=False) | status.str.contains("SEASON-ENDING", na=False)
                    df = df[status.isin({"OUT", "DOUBTFUL", "SUSPENDED", "INACTIVE", "REST"}) | season_out].copy()
                    for _, row in df[[team_col, name_col]].dropna().iterrows():
                        name = str(row.get(name_col) or "")
                        player_key = _norm_player_key(name)
                        team = str(row.get(team_col) or "")
                        if player_key and (player_key in roster_name_to_tri):
                            team = roster_name_to_tri.get(player_key) or team
                        _add(str(team or ""), name)
    except Exception:
        pass

    # Re-key every exclusion to the team the SIM will put the player on. The pool is built from props_df, while the
    # injury feed carries stale teams -- measured 2026-10-03: Fudd/A. Smith listed CON (sim DAL), Talbot IND (sim LVA),
    # Sabally MIN (sim NYL), so team-keyed exclusions never landed and OUT players were simulated (lane
    # basketball-injury-exclusion-reinclusion). Guard: re-key only a name that props_df places on exactly ONE team, so a
    # healthy namesake elsewhere is never excluded.
    try:
        if isinstance(props_df, pd.DataFrame) and (not props_df.empty) and {"team", "player_name"} <= set(props_df.columns):
            excluded_keys = {key for keys in out.values() for key in keys}
            teams_by_key: dict[str, set[str]] = {}
            for _, row in props_df[["team", "player_name"]].dropna().iterrows():
                team = str(_to_tricode_local(row.get("team")) or row.get("team") or "").strip().upper()
                player_key = _norm_player_key(row.get("player_name"))
                if team and player_key:
                    teams_by_key.setdefault(player_key, set()).add(team)
            for player_key, teams in teams_by_key.items():
                if player_key in excluded_keys and len(teams) == 1:
                    out.setdefault(next(iter(teams)), set()).add(player_key)
    except Exception:
        pass

    # Re-admit an excluded player ONLY on a positive availability signal (`playing_today` truthy). Having a props row
    # is not one: props_predictions are built for the whole roster and never carry `playing_today` in production, so
    # the old rule re-admitted every injured player with a projection -- measured 2026-10-03, 83 exclusions -> 30, and
    # production sims for 10-04 gave OUT-listed players 11-19 minutes (lane basketball-injury-exclusion-reinclusion).
    try:
        if isinstance(props_df, pd.DataFrame) and (not props_df.empty) and "playing_today" in props_df.columns:
            if "team" in props_df.columns and "player_name" in props_df.columns:
                tmp = props_df[["team", "player_name"] + (["playing_today"] if "playing_today" in props_df.columns else [])].copy()
                tmp["team"] = tmp["team"].astype(str).str.strip().str.upper()
                tmp["player_name"] = tmp["player_name"].astype(str).str.strip()
                if "playing_today" in tmp.columns:
                    tmp = tmp[_truthy_mask(tmp["playing_today"]).reindex(tmp.index, fill_value=False)].copy()
                tmp = tmp[tmp["player_name"].ne("")].copy()
                for _, row in tmp.iterrows():
                    team = str(_to_tricode_local(row.get("team")) or row.get("team") or "").strip().upper()
                    player_key = _norm_player_key(row.get("player_name"))
                    if team and player_key and team in out and player_key in out[team]:
                        out[team].discard(player_key)
    except Exception:
        pass

    try:
        for team, names in ls_allowed.items():
            team_key = str(team or "").strip().upper()
            if not team_key or team_key not in out:
                continue
            out[team_key].difference_update(set(str(value or "").strip().upper() for value in names if str(value or "").strip()))
            if not out[team_key]:
                out.pop(team_key, None)
    except Exception:
        pass
    return out


def _smart_sim_worker_init_local(
    date_str: str,
    n_sims: int,
    seed: int | None,
    pbp: bool,
    props_path: str,
    roster_mode: str,
    league_code: str,
    excluded_map: dict[str, set[str]],
    adv_map: dict[str, dict[str, float]],
    game_id_map: dict[tuple[str, str], int],
    name_to_id: dict[str, int],
    team_name_to_id: dict[tuple[str, str], int],
) -> None:
    import pandas as pd

    global _SMARTSIM_WORKER_STATE
    props_df = pd.DataFrame()
    try:
        props_df = pd.read_csv(props_path) if props_path and Path(props_path).exists() else pd.DataFrame()
    except Exception:
        props_df = pd.DataFrame()
    # (lane nba-no-history-admit) the worker re-reads the pool from disk, so it appends the PARENT's stand-in rows
    # (inherited at fork): the pool it stamps must equal the pool the reuse branch expects. Off returns props_df untouched.
    if props_path and not props_df.empty:
        from syndicate.features.shared.nba_no_history_standins import add_standins as _add_no_history_standins

        props_df = _add_no_history_standins(props_df, processed_root=Path(props_path).parent, date_str=str(date_str),
                                            league_code=str(league_code or "nba"), to_tri=_to_tricode_local,
                                            reuse_built=True)
    _SMARTSIM_WORKER_STATE = {
        "date_str": str(date_str),
        "n_sims": int(n_sims),
        "seed": seed,
        "pbp": bool(pbp),
        "roster_mode": str(roster_mode or "historical"),
        "league_code": str(league_code or "nba"),
        "props_df": props_df,
        "excluded_map": excluded_map or {},
        "adv_map": adv_map or {},
        "game_id_map": game_id_map or {},
        "name_to_id": name_to_id or {},
        "team_name_to_id": team_name_to_id or {},
    }
    log_runtime_memory(
        "smart_sim_worker_init_local",
        date_str=str(date_str),
        league_code=str(league_code or "nba"),
        n_sims=int(n_sims),
        pbp=bool(pbp),
        props_path=str(props_path),
    )


def _smart_sim_worker_run_local(job: dict) -> dict:
    import pandas as pd
    import numpy as np

    global _SMARTSIM_WORKER_STATE
    state = _SMARTSIM_WORKER_STATE or {}
    smart_sim_module = _build_local_smart_sim_module(
        processed_root=Path(str(job.get("out_path") or "")).parent,
        league_code=str(state.get("league_code") or "nba"),
    )
    LEAGUE = _league_for_code_local(state.get("league_code"))
    date_s = str(state.get("date_str") or job.get("date_str") or "")
    home_tri = str(job.get("home_tri") or "").strip().upper()
    away_tri = str(job.get("away_tri") or "").strip().upper()
    out_path_s = str(job.get("out_path") or "")
    out_path = Path(out_path_s)

    try:
        log_runtime_memory(
            "smart_sim_worker_run_local:before_simulation",
            date_str=date_s,
            home_tri=home_tri,
            away_tri=away_tri,
            out_path=out_path_s,
        )
        market_total = job.get("market_total")
        home_spread = job.get("home_spread")
        market_total_for_quarters = market_total
        if market_total_for_quarters is None:
            try:
                period_lines = _period_lines_from_processed_local(processed_root=out_path.parent, date_str=date_s, home_tri=home_tri, away_tri=away_tri) or {}
                h1 = period_lines.get("h1_total") if isinstance(period_lines, dict) else None
                h1f = float(h1) if h1 is not None else float("nan")
                if np.isfinite(h1f) and h1f > 0:
                    market_total_for_quarters = float(2.0 * h1f)
            except Exception:
                pass
        home_pace = float(job.get("home_pace") or getattr(LEAGUE, "baseline_pace"))
        away_pace = float(job.get("away_pace") or getattr(LEAGUE, "baseline_pace"))
        matchup_pace = float(job.get("matchup_pace") or np.mean([home_pace, away_pace]))
        home_def_rtg = float(job.get("home_def_rtg") or getattr(LEAGUE, "baseline_def_rating"))
        away_def_rtg = float(job.get("away_def_rtg") or getattr(LEAGUE, "baseline_def_rating"))
        home_off_rtg = float(job.get("home_off_rtg") or getattr(LEAGUE, "baseline_off_rating"))
        away_off_rtg = float(job.get("away_off_rtg") or getattr(LEAGUE, "baseline_off_rating"))
        home_outs = int(job.get("home_outs") or 0)
        away_outs = int(job.get("away_outs") or 0)
        home_b2b = bool(job.get("home_b2b") or False)
        away_b2b = bool(job.get("away_b2b") or False)
        home_rest_days = job.get("home_rest_days")
        away_rest_days = job.get("away_rest_days")

        from_points = bool(job.get("off_rtg_from_points") or False)
        home_ctx = TeamContextLocal(team=home_tri, pace=home_pace, off_rating=home_off_rtg, def_rating=home_def_rtg, injuries_out=home_outs, back_to_back=home_b2b, rest_days=(int(home_rest_days) if home_rest_days is not None else None), off_rating_from_points=from_points)
        away_ctx = TeamContextLocal(team=away_tri, pace=away_pace, off_rating=away_off_rtg, def_rating=away_def_rtg, injuries_out=away_outs, back_to_back=away_b2b, rest_days=(int(away_rest_days) if away_rest_days is not None else None), off_rating_from_points=from_points)
        qsum = _simulate_quarters_local(processed_root=out_path.parent, inp=GameInputsLocal(date=date_s, home=home_ctx, away=away_ctx, market_total=market_total_for_quarters, market_home_spread=home_spread), league=LEAGUE, n_samples=3000)
        cfg = _build_smart_sim_config_local(n_sims=int(state.get("n_sims") or job.get("n_sims") or 0), seed=state.get("seed"), use_pbp=bool(state.get("pbp")), roster_mode=str(state.get("roster_mode") or job.get("roster_mode") or "historical"))
        cfg = _apply_nba_engine_config_local(cfg, processed_root=out_path.parent, league_code=str(state.get("league_code") or "nba"))
        pre_ctx = {
            "home_injuries_out": home_outs,
            "away_injuries_out": away_outs,
            "home_pace": float(home_pace) if np.isfinite(float(home_pace)) else None,
            "away_pace": float(away_pace) if np.isfinite(float(away_pace)) else None,
            "home_b2b": home_b2b,
            "away_b2b": away_b2b,
        }
        excluded_map_local = state.get("excluded_map") or {}
        excluded_game = _excluded_keys_for_source_filter(excluded_map_local, (home_tri, away_tri), smart_sim_module)
        out = _call_source_simulate_smart_game_local(
            processed_root=out_path.parent,
            league_code=str(state.get("league_code") or "nba"),
            kwargs={
                "date_str": date_s,
                "home_tri": home_tri,
                "away_tri": away_tri,
                "props_df": state.get("props_df"),
                "quarters": qsum.quarters,
                "market_total": market_total,
                "market_home_spread": home_spread,
                "cfg": cfg,
                "excluded_player_keys_by_team": excluded_game,
                "pregame_context": pre_ctx,
                "processed_root": out_path.parent,
            },
        )
        log_runtime_memory(
            "smart_sim_worker_run_local:after_simulation",
            date_str=date_s,
            home_tri=home_tri,
            away_tri=away_tri,
            out_path=out_path_s,
        )

        # (lane nba-current-rosters) stamp the player pool this sim was built from, so a reuse can tell a roster change.
        try:
            if isinstance(out, dict):
                if not isinstance(out.get("context"), dict):
                    out["context"] = {}
                out["context"]["props_pool"] = _props_pool_for_teams_local(state.get("props_df"), (home_tri, away_tri))
        except Exception:
            pass

        # (lane nba-no-history-admit) take the stand-ins out of this sim's players[] (kept in
        # context.no_history_standins): their rates ARE the posted line, so nothing may price their own props
        # (nba_no_history_standins docstring). Never touches context.props_pool, the reuse key stamped above.
        try:
            from syndicate.features.shared.nba_no_history_standins import tag_sim_output as _tag_no_history_standins

            _tag_no_history_standins(out, state.get("props_df"), (home_tri, away_tri))
        except Exception:
            pass

        # P3: record the pre-sim market anchoring alongside the sim output so
        # the raw model means survive into the artifact whatever the flag state.
        try:
            if isinstance(out, dict):
                anchor_record = dict(getattr(qsum, "market_anchor", None) or {})
                anchor_record["market_total_source"] = (
                    "job" if market_total is not None else ("period_lines_h1_total_x2" if market_total_for_quarters is not None else None)
                )
                # (lane nba-sim-anchor-staleness) where the job's line came from, when it is the refreshed consensus.
                if job.get("market_line_source"):
                    anchor_record["market_line_source"] = job.get("market_line_source")
                    anchor_record["market_line_as_of"] = job.get("market_line_as_of")
                # (todo #821 F0) whether the game model reached this sim's team ratings, and which columns it found.
                anchor_record.update(_game_model_anchor_fields_local(job))
                out["market_anchor"] = anchor_record
        except Exception:
            pass

        try:
            name_to_id_local = state.get("name_to_id") or {}
            team_name_to_id_local = state.get("team_name_to_id") or {}
            players = out.get("players") if isinstance(out, dict) else None
            if isinstance(players, dict):
                for side, team_tri in (("home", home_tri), ("away", away_tri)):
                    arr = players.get(side)
                    if not isinstance(arr, list):
                        continue
                    for player_row in arr:
                        if not isinstance(player_row, dict):
                            continue
                        pid = player_row.get("player_id")
                        if pid is None or (isinstance(pid, float) and (not np.isfinite(pid))):
                            name = str(player_row.get("player_name") or "")
                            player_key = _norm_name_key(name) if name else ""
                            if player_key:
                                fixed = team_name_to_id_local.get((team_tri, player_key)) or name_to_id_local.get(player_key)
                                if fixed is not None:
                                    player_row["player_id"] = int(fixed)
                        else:
                            try:
                                player_row["player_id"] = int(pd.to_numeric(pid, errors="coerce"))
                            except Exception:
                                pass
        except Exception:
            pass

        try:
            game_id = (state.get("game_id_map") or {}).get((home_tri, away_tri))
            if game_id is not None and isinstance(out, dict):
                out["game_id"] = int(game_id)
        except Exception:
            pass

        try:
            players_obj = out.get("players") if isinstance(out, dict) else None
            home_players = players_obj.get("home") if isinstance(players_obj, dict) and isinstance(players_obj.get("home"), list) else []
            away_players = players_obj.get("away") if isinstance(players_obj, dict) and isinstance(players_obj.get("away"), list) else []
            if (len(home_players) + len(away_players)) <= 0:
                return {
                    "status": "failed",
                    "home": home_tri,
                    "away": away_tri,
                    "out_path": out_path_s,
                    "error": "smart_sim produced zero player rows",
                }
        except Exception:
            pass

        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
        log_runtime_memory(
            "smart_sim_worker_run_local:before_json_write",
            date_str=date_s,
            home_tri=home_tri,
            away_tri=away_tri,
            out_path=out_path_s,
            players_count=int(len(home_players) + len(away_players)) if "home_players" in locals() and "away_players" in locals() else None,
        )
        tmp_path.write_text(_json_dumps_safe_local(out), encoding="utf-8")
        try:
            tmp_path.replace(out_path)
        except Exception:
            out_path.write_text(_json_dumps_safe_local(out), encoding="utf-8")
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
        return {"status": "wrote", "home": home_tri, "away": away_tri, "out_path": str(out_path)}
    except Exception as exc:
        return {"status": "failed", "home": home_tri, "away": away_tri, "out_path": out_path_s, "error": str(exc)}


# --- todo #821 F0: does the game model reach the quarter model? (lane nba-game-model-fed-audit; behaviour-neutral) ---
# The pregame job build turns the game model's predicted total and margin (predictions_<D>.csv) into each team's
# off_rating. It reads WNBA's column names. NBA's predictions carry pred_total/pred_margin instead (41 of 41 fleet files,
# 2026-11-16), so on NBA the read finds nothing and both teams fall back to baseline_off_rating: the raw margin is then
# only the injury/back-to-back adjustments (.syndicate/findings_2026-11-16_nba_margin_raw_zero.md). Feeding the NBA
# names is F1, a separate user-gated betting change. This block only RECORDS whether the read found anything.
GAME_MODEL_READ_COLUMNS_LOCAL = ("totals", "spread_margin")
GAME_MODEL_PRED_COLUMNS_LOCAL = ("pred_total", "pred_margin")
GAME_MODEL_KNOWN_COLUMNS_LOCAL = ("totals", "spread_margin", "pred_total", "pred_margin")
GAME_MODEL_UNFED_TAG_LOCAL = "SMART_SIM_GAME_MODEL_UNFED"
# F1 (todo #821, user 2026-11-17 "build F1 behind the switch, default off"): a key in the same NBA switch file as
# skip_def_subtraction / skip_outs_penalties (NBA_TOTAL_INPUTS_FILE_LOCAL). ABSENT or false = today (F0, byte-identical).
# True = the job build falls back to the NBA names, so each team's off_rating comes from the game model's points.
# Measured before building (findings 2x2, 192 graded games): fed WITH the outs penalties on is the worst arm on the
# anchored total; pair any switch-on with the skip_outs_penalties decision. Switching it on is a betting change.
NBA_FEED_GAME_MODEL_KEY_LOCAL = "feed_game_model"


def _nba_feed_game_model_switch_local(*, processed_root: Any, league_code: Any) -> bool:
    """True only when the NBA processed root's switch file says `"feed_game_model": true`. Re-read per call; NBA only;
    absent file, absent key, unreadable file or any other league -> False. Never raises."""
    try:
        if str(league_code or "").strip().lower() != "nba" or processed_root is None:
            return False
        path = Path(processed_root) / NBA_TOTAL_INPUTS_FILE_LOCAL
        if not path.is_file():
            return False
        raw = json.loads(path.read_text(encoding="utf-8"))
        return bool(raw.get(NBA_FEED_GAME_MODEL_KEY_LOCAL, False)) if isinstance(raw, dict) else False
    except Exception:
        return False


def _game_model_points_local(row: Any, num: Any, *, read_pred_columns: bool = False) -> tuple[float | None, float | None, dict[str, Any]]:
    """(home_mu, away_mu, audit) for one predictions row, through the caller's own `num` coercion.

    Off (`read_pred_columns` False, the default): `totals` and `spread_margin` only, exactly as the job build always
    read. On (F1): each of the two values falls back to the NBA name (`pred_total`, `pred_margin`) when the WNBA name is
    missing, as `nba/live_tick/tick.py` already does. `audit` is {"game_model_fed": both values were read,
    "game_model_columns": the known game-model columns this row carries with a finite value}, plus
    "game_model_read": [the two columns actually read] only when a fallback name was used -- so an off run's audit is
    identical to F0's. The audit never changes the means."""
    pred_total = num(row.get("totals"))
    pred_margin = num(row.get("spread_margin"))
    read = list(GAME_MODEL_READ_COLUMNS_LOCAL)
    if read_pred_columns:
        if pred_total is None:
            pred_total, read[0] = num(row.get("pred_total")), "pred_total"
        if pred_margin is None:
            pred_margin, read[1] = num(row.get("pred_margin")), "pred_margin"
    fed = pred_total is not None and pred_margin is not None
    home_mu = (0.5 * (pred_total + pred_margin)) if fed else None
    away_mu = (0.5 * (pred_total - pred_margin)) if fed else None
    found = [column for column in GAME_MODEL_KNOWN_COLUMNS_LOCAL if num(row.get(column)) is not None]
    audit: dict[str, Any] = {"game_model_fed": bool(fed), "game_model_columns": found}
    if fed and read != list(GAME_MODEL_READ_COLUMNS_LOCAL):
        audit["game_model_read"] = read
    return home_mu, away_mu, audit


def _game_model_anchor_fields_local(job: Any) -> dict[str, Any]:
    """The job's game-model audit as market_anchor fields. {} for a job built without the audit: absent is not False."""
    if not isinstance(job, dict) or "game_model_fed" not in job:
        return {}
    fields = {"game_model_fed": bool(job.get("game_model_fed")),
              "game_model_columns": [str(column) for column in (job.get("game_model_columns") or [])]}
    if job.get("game_model_read"):
        fields["game_model_read"] = [str(column) for column in job.get("game_model_read")]
    return fields


def _report_game_model_unfed_local(jobs: list[dict], *, date_str: str, league_code: str) -> None:
    """One line per run when any job's game-model read found nothing; silent when every job is fed. print(flush=True)
    because logger.info never reached the role logs. Never raises."""
    try:
        unfed = [job for job in jobs if job.get("game_model_fed") is False]
        if not unfed:
            return
        found = [c for c in GAME_MODEL_KNOWN_COLUMNS_LOCAL if any(c in (job.get("game_model_columns") or []) for job in unfed)]
        games = ",".join(f"{job.get('home_tri')}_{job.get('away_tri')}" for job in unfed[:8])
        print(
            f"{GAME_MODEL_UNFED_TAG_LOCAL} league={str(league_code or 'nba').strip().lower()} date={date_str} "
            f"unfed={len(unfed)} of={len(jobs)} read={'/'.join(GAME_MODEL_READ_COLUMNS_LOCAL)} "
            f"found={','.join(found) or 'none'} games={games}{',...' if len(unfed) > 8 else ''}",
            flush=True,
        )
    except Exception:
        pass


def _smart_sim_run_date_local(*, processed_root: Path, raw_root: Path, date_str: str, n_sims: int, seed: int | None, max_games: int | None, overwrite: bool, pbp: bool = True, workers: int | None = None, roster_mode: str = "historical", out_prefix: str = "smart_sim", league_code: str = "nba", only_matchups: set[tuple[str, str]] | None = None) -> dict:
    import pandas as pd
    import numpy as np
    from concurrent.futures import ProcessPoolExecutor, as_completed

    to_tricode = _to_tricode_local
    normalize_team = _normalize_team_local
    compute_rest_for_matchups = _compute_rest_for_matchups_local
    LEAGUE = _league_for_code_local(league_code)
    out_prefix_s = str(out_prefix or "smart_sim").strip() or "smart_sim"

    if overwrite:
        for stale_path in processed_root.glob(f"{out_prefix_s}_{date_str}_*.json"):
            try:
                if stale_path.is_file():
                    stale_path.unlink()
            except Exception:
                continue

    pred_path = processed_root / f"predictions_{date_str}.csv"
    if not pred_path.exists():
        return {"date": date_str, "wrote": 0, "skipped": 0, "failures": 0, "reason": f"missing_predictions:{pred_path}"}
    pdf = pd.read_csv(pred_path)
    if pdf is None or pdf.empty:
        return {"date": date_str, "wrote": 0, "skipped": 0, "failures": 0, "reason": f"empty_predictions:{pred_path}"}
    props_path = processed_root / f"props_predictions_{date_str}.csv"
    if not props_path.exists():
        return {"date": date_str, "wrote": 0, "skipped": 0, "failures": 0, "reason": f"missing_props:{props_path}"}
    props_df = pd.read_csv(props_path)
    # (lane nba-no-history-admit) a current-roster player with a posted pre-tip prop line and NO player_logs history
    # has no props_predictions row, so the sim never saw him and spread his minutes over his teammates (DAL simulated
    # 9 players on 2026-10-21). With SYNDICATE_NBA_NO_HISTORY_STANDINS=on a market-implied stand-in joins the pool
    # here -- before the injury map, the reuse pool check and the engine-input record, so each treats him like any
    # pool row. Off (the default) returns props_df untouched; NBA only.
    from syndicate.features.shared.nba_no_history_standins import add_standins as _add_no_history_standins

    props_df = _add_no_history_standins(props_df, processed_root=processed_root, date_str=date_str,
                                        league_code=league_code, to_tri=_to_tricode_local)
    excluded_map = _smart_sim_injuries_excluded_map_for_date_local(processed_root=processed_root, raw_root=raw_root, date_str=date_str, props_df=props_df)
    # Players who missed their team's recent games stay out of the pool (lane wnba-sim-availability). WNBA-only and
    # OFF unless SYNDICATE_WNBA_SIM_AVAILABILITY is set; only ADDS keys, never overrides a playing_today flag.
    from syndicate.features.shared.wnba_sim_availability import add_recency_exclusions

    add_recency_exclusions(excluded_map, processed_root=processed_root, date_str=date_str, league_code=league_code,
                           props_df=props_df, name_key=_norm_name_key)
    # NBA: players who missed their team's last 2 regular-season games stay out (lane nba-prop-calibration; this
    # call loaned by basketball-injury-exclusion-reinclusion, f47f546e). NBA-only, regular season only, re-admits a
    # player with a posted pre-tip prop line, ADDS keys only; OFF unless nba_sim_availability.json is enabled.
    from syndicate.features.shared.nba_sim_availability import add_nba_recency_exclusions

    add_nba_recency_exclusions(excluded_map, processed_root=processed_root, date_str=date_str, league_code=league_code,
                               name_key=_norm_name_key, props_df=props_df)
    # (lane nba-current-rosters) is the props_df pool re-keyed to an ESPN current roster for this date? Then an NBA
    # sim file without a pool stamp was built from last season's teams and must not be reused.
    current_roster_active = False
    if str(league_code or "").strip().lower() == "nba":
        from syndicate.features.shared.nba_current_rosters import current_roster_index

        current_roster_active = current_roster_index(processed_root, str(date_str)[:10]) is not None

    odds_df = None
    odds_path = processed_root / f"game_odds_{date_str}.csv"
    if odds_path.exists():
        try:
            odds_df = pd.read_csv(odds_path)
            if odds_df is not None and not odds_df.empty:
                odds_df = odds_df.copy()
                odds_df["home_tri"] = odds_df.get("home_team", "").astype(str).map(to_tricode)
                odds_df["away_tri"] = odds_df.get("visitor_team", "").astype(str).map(to_tricode)
        except Exception:
            odds_df = None

    game_id_map: dict[tuple[str, str], int] = {}
    try:
        pbp_map_path = processed_root / f"pbp_reconcile_{date_str}.csv"
        if pbp_map_path.exists():
            mdf = pd.read_csv(pbp_map_path)
            if mdf is not None and not mdf.empty:
                mdf = mdf.copy()
                mdf["home_tri"] = mdf.get("home_team", "").astype(str).map(to_tricode)
                mdf["away_tri"] = mdf.get("visitor_team", "").astype(str).map(to_tricode)
                mdf["game_id"] = pd.to_numeric(mdf.get("game_id"), errors="coerce")
                mdf = mdf.dropna(subset=["home_tri", "away_tri", "game_id"])
                mdf = mdf.drop_duplicates(subset=["home_tri", "away_tri", "game_id"]).copy()
                for _, row in mdf.iterrows():
                    ht = str(row.get("home_tri") or "").strip().upper()
                    at = str(row.get("away_tri") or "").strip().upper()
                    try:
                        gid = int(row.get("game_id"))
                    except Exception:
                        continue
                    if ht and at:
                        game_id_map[(ht, at)] = gid
                        if (at, ht) not in game_id_map:
                            game_id_map[(at, ht)] = gid
    except Exception:
        game_id_map = {}

    try:
        cards_path = processed_root / f"game_cards_{date_str}.csv"
        if cards_path.exists():
            cdf = pd.read_csv(cards_path)
            if cdf is not None and not cdf.empty:
                cdf = cdf.copy()
                cdf["home_tri"] = cdf.get("home_team", "").astype(str).map(to_tricode)
                cdf["away_tri"] = cdf.get("visitor_team", "").astype(str).map(to_tricode)
                cdf["game_id"] = pd.to_numeric(cdf.get("game_id"), errors="coerce")
                cdf = cdf.dropna(subset=["home_tri", "away_tri", "game_id"])
                for _, row in cdf.iterrows():
                    ht = str(row.get("home_tri") or "").strip().upper()
                    at = str(row.get("away_tri") or "").strip().upper()
                    try:
                        gid = int(row.get("game_id"))
                    except Exception:
                        continue
                    if ht and at and (ht, at) not in game_id_map:
                        game_id_map[(ht, at)] = gid
    except Exception:
        pass

    adv_map: dict[str, dict[str, float]] = {}
    try:
        # League-aware: WNBA labels seasons by start year (July 2026 ->
        # season 2026); the old inline NBA-only formula computed 2027 and the
        # as-of file lookup never matched for in-season WNBA dates.
        season_year_value = _season_from_date_str_local(date_str=date_str, league=_league_for_code_local(league_code))
        season_year = int(season_year_value) if int(season_year_value) > 0 else None
    except Exception:
        season_year = None

    def _load_adv_map(season_y: int) -> dict[str, dict[str, float]]:
        # team_advanced_stats_{season}.csv (no as-of date) is a stale/empty
        # placeholder in this pipeline -- the real, date-scoped data lives in
        # team_advanced_stats_{season}_asof_{date}.csv. Reuse the loader that
        # already knows to prefer the as-of file so pace/off_rtg/def_rtg don't
        # silently fall back to the league baseline for every team.
        out: dict[str, dict[str, float]] = {}
        try:
            # The as-of file is written with a compact YYYYMMDD suffix
            # (team_advanced_stats_2026_asof_20260713.csv), not the ISO
            # YYYY-MM-DD date_str used everywhere else in this pipeline.
            compact_date_str = str(date_str).strip().replace("-", "")
            sdf = _load_team_advanced_stats_asof_local(
                processed_root=processed_root,
                season=int(season_y),
                as_of_date_str=compact_date_str,
                league_code=str(league_code or ""),
            )
            if sdf is None or sdf.empty:
                return {}
            for _, row in sdf.iterrows():
                team = str(row.get("team") or "").strip().upper()
                if not team:
                    continue
                try:
                    pace_v = float(pd.to_numeric(row.get("pace"), errors="coerce"))
                except Exception:
                    pace_v = float("nan")
                try:
                    def_v = float(pd.to_numeric(row.get("def_rtg"), errors="coerce"))
                except Exception:
                    def_v = float("nan")
                try:
                    off_v = float(pd.to_numeric(row.get("off_rtg"), errors="coerce"))
                except Exception:
                    off_v = float("nan")
                out[team] = {"pace": pace_v, "def_rtg": def_v, "off_rtg": off_v}
        except Exception:
            return {}
        return out

    if season_year is not None:
        adv_map = _load_adv_map(int(season_year))

    def _num(value):
        try:
            numeric = float(pd.to_numeric(value, errors="coerce"))
            return numeric if np.isfinite(numeric) else None
        except Exception:
            return None

    try:
        feats_csv = processed_root / "features.csv"
        feats_parquet = processed_root / "features.parquet"
        if feats_csv.exists():
            hist = pd.read_csv(feats_csv)
        elif feats_parquet.exists():
            hist = pd.read_parquet(feats_parquet)
        else:
            hist = None
        if hist is not None and not hist.empty:
            hist_matchups = hist[[column for column in ["date", "home_team", "visitor_team"] if column in hist.columns]].copy()
            if {"date", "home_team", "visitor_team"}.issubset(set(hist_matchups.columns)):
                hist_matchups["home_team"] = hist_matchups["home_team"].astype(str).map(normalize_team)
                hist_matchups["visitor_team"] = hist_matchups["visitor_team"].astype(str).map(normalize_team)
                matchups = pdf[[column for column in ["date", "home_team", "visitor_team"] if column in pdf.columns]].copy()
                if "date" not in matchups.columns:
                    matchups["date"] = date_str
                matchups["home_team"] = matchups.get("home_team", "").astype(str).map(normalize_team)
                matchups["visitor_team"] = matchups.get("visitor_team", "").astype(str).map(normalize_team)
                rest_df = compute_rest_for_matchups(matchups, hist_matchups)
                if rest_df is not None and not rest_df.empty:
                    rest_cols = [column for column in ["home_rest_days", "visitor_rest_days", "home_b2b", "visitor_b2b"] if column in rest_df.columns]
                    key_cols = [column for column in ["date", "home_team", "visitor_team"] if column in rest_df.columns]
                    if rest_cols and key_cols:
                        pdf = pdf.copy()
                        pdf["date"] = pdf.get("date", date_str)
                        pdf["home_team"] = pdf.get("home_team", "").astype(str).map(normalize_team)
                        pdf["visitor_team"] = pdf.get("visitor_team", "").astype(str).map(normalize_team)
                        rest_df = rest_df.copy()
                        rest_df["date"] = rest_df.get("date", date_str)
                        rest_df["home_team"] = rest_df.get("home_team", "").astype(str).map(normalize_team)
                        rest_df["visitor_team"] = rest_df.get("visitor_team", "").astype(str).map(normalize_team)
                        pdf = pdf.merge(rest_df[key_cols + rest_cols], on=key_cols, how="left")
    except Exception:
        pass

    pdf = pdf.copy()
    pdf["home_tri"] = pdf.get("home_team", "").astype(str).map(to_tricode)
    pdf["away_tri"] = pdf.get("visitor_team", "").astype(str).map(to_tricode)
    pdf = pdf[(pdf["home_tri"].astype(str).str.len() == 3) & (pdf["away_tri"].astype(str).str.len() == 3)].copy()
    if pdf.empty:
        return {"date": date_str, "wrote": 0, "skipped": 0, "failures": 0, "reason": "no_valid_games"}
    failure_path = processed_root / f"{out_prefix_s}_failures_{date_str}.csv"
    try:
        if failure_path.exists() and failure_path.is_file():
            failure_path.unlink()
    except Exception:
        pass
    expected_matchups = {(str(row.get("home_tri") or "").strip().upper(), str(row.get("away_tri") or "").strip().upper()) for _, row in pdf.iterrows() if str(row.get("home_tri") or "").strip() and str(row.get("away_tri") or "").strip()}
    try:
        _prune_stale_smart_sim_outputs_local(processed_root=processed_root, date_str=date_str, expected_matchups=expected_matchups, out_prefix=out_prefix_s, remove_all=bool(overwrite and max_games is not None))
    except Exception:
        pass
    if max_games is not None:
        try:
            pdf = pdf.head(int(max_games))
        except Exception:
            pass

    wrote = 0
    skipped = 0
    failures: list[dict[str, object]] = []
    jobs: list[dict[str, object]] = []
    name_to_id: dict[str, int] = {}
    team_name_to_id: dict[tuple[str, str], int] = {}
    try:
        boxscores_path = processed_root / f"boxscores_{date_str}.csv"
        if boxscores_path.exists():
            bdf = pd.read_csv(boxscores_path)
            if bdf is not None and not bdf.empty and {"PLAYER_NAME", "PLAYER_ID"}.issubset(set(bdf.columns)):
                bdf = bdf.copy()
                bdf["PLAYER_ID"] = pd.to_numeric(bdf["PLAYER_ID"], errors="coerce")
                bdf = bdf.dropna(subset=["PLAYER_ID"])
                bdf["_pkey"] = bdf["PLAYER_NAME"].astype(str).map(_norm_name_key)
                if "TEAM_ABBREVIATION" in bdf.columns:
                    bdf["_tri"] = bdf["TEAM_ABBREVIATION"].astype(str).map(lambda value: to_tricode(str(value)) or str(value))
                    bdf["_tri"] = bdf["_tri"].astype(str).str.upper().str.strip()
                for _, row in bdf.iterrows():
                    try:
                        player_key = str(row.get("_pkey") or "").strip().upper()
                        player_id = int(row.get("PLAYER_ID"))
                        if player_key:
                            name_to_id.setdefault(player_key, player_id)
                        if "_tri" in row and player_key:
                            team = str(row.get("_tri") or "").strip().upper()
                            if team:
                                team_name_to_id.setdefault((team, player_key), player_id)
                    except Exception:
                        continue
    except Exception:
        pass

    try:
        dts = pd.to_datetime(date_str, errors="coerce")
        start_year = int(dts.year) if (not pd.isna(dts) and int(dts.month) >= 7) else (int(dts.year) - 1 if not pd.isna(dts) else None)
        season = f"{start_year}-{str(start_year + 1)[-2:]}" if start_year is not None else None
    except Exception:
        season = None
    roster_file = None
    if season:
        candidate = processed_root / f"rosters_{season}.csv"
        if candidate.exists():
            roster_file = candidate
    if roster_file is None:
        files = list(processed_root.glob("rosters_*.csv"))
        if files:
            files.sort(key=lambda path: path.stat().st_mtime if path.exists() else 0, reverse=True)
            roster_file = files[0]
    try:
        if roster_file is not None and roster_file.exists():
            rdf = pd.read_csv(roster_file)
            if rdf is not None and not rdf.empty:
                cols = {column.upper(): column for column in rdf.columns}
                name_col = cols.get("PLAYER")
                id_col = cols.get("PLAYER_ID")
                tri_col = cols.get("TEAM_ABBREVIATION")
                if name_col and id_col:
                    tmp = rdf[[name_col, id_col] + ([tri_col] if tri_col else [])].copy()
                    tmp[id_col] = pd.to_numeric(tmp[id_col], errors="coerce")
                    tmp = tmp.dropna(subset=[id_col])
                    tmp["_pkey"] = tmp[name_col].astype(str).map(_norm_name_key)
                    if tri_col:
                        tmp["_tri"] = tmp[tri_col].astype(str).map(lambda value: to_tricode(str(value)) or str(value))
                        tmp["_tri"] = tmp["_tri"].astype(str).str.upper().str.strip()
                    for _, row in tmp.iterrows():
                        try:
                            player_key = str(row.get("_pkey") or "").strip().upper()
                            player_id = int(row.get(id_col))
                            if player_key:
                                name_to_id.setdefault(player_key, player_id)
                            if tri_col:
                                team = str(row.get("_tri") or "").strip().upper()
                                if player_key and team:
                                    team_name_to_id.setdefault((team, player_key), player_id)
                        except Exception:
                            continue
    except Exception:
        pass

    # (lane freeze-nba-pregame-sims) tip times for the freeze below; the schedule is the fallback source.
    from syndicate.features.shared import smart_sim_tip_freeze as _tip_freeze

    tip_schedule = _tip_freeze.schedule_tips(processed_root, date_str) if _tip_freeze.mode() != "off" else {}

    # (lane nba-sim-anchor-staleness, todo #721) the market line the sim anchors to was predictions_<D>.csv's, written
    # once about two days before tip and never again. NBA only: this run's props snapshot gives the current consensus
    # (same modal statistic); the reuse check below rebuilds a pregame sim that drifted, and the job takes the fresh
    # line. Switch SYNDICATE_NBA_SIM_ANCHOR_REFRESH (absent = on, shadow, off).
    from syndicate.features.shared import smart_sim_anchor_refresh as _anchor_refresh

    try:
        _stored_line_written = pred_path.stat().st_mtime
    except Exception:
        _stored_line_written = None
    fresh_anchor_lines = _anchor_refresh.fresh_lines(processed_root, date_str, league=league_code, to_tricode=to_tricode,
                                                     stored_written=_stored_line_written)

    for _, row in pdf.iterrows():
        home_tri = str(row.get("home_tri") or "").strip().upper()
        away_tri = str(row.get("away_tri") or "").strip().upper()
        if not home_tri or not away_tri:
            continue
        out_path = processed_root / f"{out_prefix_s}_{date_str}_{home_tri}_{away_tri}.json"
        # only_matchups is a force-invalidate list, not an MLB-style
        # skip-list: unlike MLB's sim (which resims everything by default,
        # so --only-game-pks exists to narrow), this loop already skips any
        # game with an adequate existing artifact by default (overwrite=
        # False). Untargeted games need no new logic -- that existing
        # skip-if-adequate/resim-if-inadequate behavior already is the
        # "fails open" behavior MLB's fix had to add. A targeted matchup
        # forces its (possibly-adequate) existing artifact to be dropped and
        # rebuilt, same as overwrite=True but scoped to just this game.
        is_targeted = only_matchups is not None and (home_tri, away_tri) in only_matchups
        force_this_game = bool(overwrite) or is_targeted
        # (lane freeze-nba-pregame-sims) a game that has tipped, or whose rebuild would finish after tip, keeps the sim
        # it has. A rebuild rewrites the pregame artifact AND engine_inputs/<D>/<H>_<A>.pkl, which the live re-sim reloads
        # every tick (measured: 10 of 145 NBA builds ran after tip, 10-03..10-21). This sits before the force-unlink (the
        # WNBA targeted trigger) and before the reuse checks. overwrite=True already deleted the date and is not frozen.
        if (not overwrite) and _tip_freeze.mode() != "off" and _tip_freeze.keep_existing(
            out_path,
            has_players=out_path.exists() and _smart_sim_file_has_players_local(out_path),
            tip=_tip_freeze.tip_time(row, odds_df=odds_df, schedule=tip_schedule, home=home_tri, away=away_tri),
            queued=len(jobs),
            date_str=date_str,
            league=league_code,
        ):
            skipped += 1
            continue
        if force_this_game and out_path.exists():
            try:
                out_path.unlink()
            except Exception:
                pass
        if out_path.exists() and (not force_this_game):
            # (lane nba-prop-calibration, LOANED) an NBA sim written under a different prop calibration than the one now
            # active is STALE: without this, a sim from before an enable/constant change is reused (and served) forever.
            # NBA-only; for WNBA sim_is_stale returns False without reading the file.
            from syndicate.features.shared.nba_prop_calibration import sim_is_stale as _nba_calibration_stale

            # (lane smart-sim-reuse-stale-exclusions, LOANED) a sim built with a different exclusion set than this run
            # would pass is STALE: the scoped trigger misses D+1 dates, new-date baselines, unhashed exclusion inputs and
            # launch-gate refusals, so without this a sim keeps an OUT player (or drops a returned one) until tip.
            from syndicate.features.shared.smart_sim_reuse import reuse_verdict as _exclusions_current
            # (lane nba-current-rosters) a sim built from a different player pool than this run's props_df is STALE:
            # a roster change moves no exclusion. Unstamped NBA files count as stale while the current-roster re-key
            # is active (they were built from last season's teams).
            from syndicate.features.shared.smart_sim_reuse import props_pool_verdict as _pool_current

            if _smart_sim_file_has_players_local(out_path) and _pool_current(
                out_path,
                expected=_props_pool_for_teams_local(props_df, (home_tri, away_tri)),
                teams=(home_tri, away_tri),
                date_str=date_str,
                league=league_code,
                require_stamp=current_roster_active,
            ) and not _nba_calibration_stale(
                out_path, league_code=league_code, processed_root=processed_root
            ) and _exclusions_current(
                out_path,
                expected=_excluded_keys_for_source_filter(
                    excluded_map,
                    (home_tri, away_tri),
                    _build_local_smart_sim_module(processed_root=processed_root, league_code=league_code),
                ),
                teams=(home_tri, away_tri),
                date_str=date_str,
                league=league_code,
            ) and _anchor_refresh.anchor_current(
                out_path, fresh_anchor_lines.get((home_tri, away_tri)), date_str=date_str, league=league_code,
            ):
                skipped += 1
                continue
            try:
                out_path.unlink()
            except Exception:
                pass
        market_total = _num(row.get("total"))
        home_spread = _num(row.get("home_spread"))
        if (market_total is None or home_spread is None) and (odds_df is not None and not odds_df.empty):
            match = odds_df[(odds_df["home_tri"] == home_tri) & (odds_df["away_tri"] == away_tri)]
            if not match.empty:
                match_row = match.iloc[0]
                if market_total is None:
                    market_total = _num(match_row.get("total"))
                if home_spread is None:
                    home_spread = _num(match_row.get("home_spread"))
        # (lane nba-sim-anchor-staleness) the current pregame consensus replaces the stored line (switch on).
        market_total, home_spread, anchor_line_stamp = _anchor_refresh.override(
            market_total, home_spread, fresh_anchor_lines.get((home_tri, away_tri)),
            date_str=date_str, league=league_code, home=home_tri, away=away_tri,
        )
        # (todo #821 F0) same read as always (totals/spread_margin); the audit records whether it found anything.
        # (todo #821 F1) with "feed_game_model": true in the NBA switch file, fall back to pred_total/pred_margin.
        home_mu, away_mu, game_model_audit = _game_model_points_local(
            row, _num, read_pred_columns=_nba_feed_game_model_switch_local(processed_root=processed_root, league_code=league_code))
        try:
            home_pace = float(adv_map.get(home_tri, {}).get("pace"))
        except Exception:
            home_pace = float("nan")
        try:
            away_pace = float(adv_map.get(away_tri, {}).get("pace"))
        except Exception:
            away_pace = float("nan")
        if not np.isfinite(home_pace):
            home_pace = getattr(LEAGUE, "baseline_pace")
        if not np.isfinite(away_pace):
            away_pace = getattr(LEAGUE, "baseline_pace")
        matchup_pace = float(np.mean([home_pace, away_pace])) if (np.isfinite(home_pace) and np.isfinite(away_pace)) else getattr(LEAGUE, "baseline_pace")
        try:
            home_def_rtg = float(adv_map.get(home_tri, {}).get("def_rtg"))
        except Exception:
            home_def_rtg = float("nan")
        try:
            away_def_rtg = float(adv_map.get(away_tri, {}).get("def_rtg"))
        except Exception:
            away_def_rtg = float("nan")
        if not np.isfinite(home_def_rtg):
            home_def_rtg = getattr(LEAGUE, "baseline_def_rating")
        if not np.isfinite(away_def_rtg):
            away_def_rtg = getattr(LEAGUE, "baseline_def_rating")

        def _rating_from_mu(mu: float | None, pace_val: float) -> float:
            try:
                if mu is None or (not np.isfinite(mu)):
                    return float(getattr(LEAGUE, "baseline_off_rating"))
                return float((float(mu) / max(1e-6, float(pace_val))) * 100.0)
            except Exception:
                return float(getattr(LEAGUE, "baseline_off_rating"))

        home_off_rtg = _rating_from_mu(home_mu, matchup_pace)
        away_off_rtg = _rating_from_mu(away_mu, matchup_pace)
        try:
            home_rest_days = int(pd.to_numeric(row.get("home_rest_days"), errors="coerce")) if pd.notna(row.get("home_rest_days")) else None
        except Exception:
            home_rest_days = None
        try:
            away_rest_days = int(pd.to_numeric(row.get("visitor_rest_days"), errors="coerce")) if pd.notna(row.get("visitor_rest_days")) else None
        except Exception:
            away_rest_days = None
        try:
            home_b2b = bool(pd.to_numeric(row.get("home_b2b"), errors="coerce") == 1) if pd.notna(row.get("home_b2b")) else False
        except Exception:
            home_b2b = False
        try:
            away_b2b = bool(pd.to_numeric(row.get("visitor_b2b"), errors="coerce") == 1) if pd.notna(row.get("visitor_b2b")) else False
        except Exception:
            away_b2b = False
        home_outs = int(max(0, min(5, len(excluded_map.get(home_tri, set())))))
        away_outs = int(max(0, min(5, len(excluded_map.get(away_tri, set())))))
        jobs.append({
            "date_str": date_str,
            "home_tri": home_tri,
            "away_tri": away_tri,
            "out_path": str(out_path),
            "roster_mode": str(roster_mode or "historical"),
            "market_total": market_total,
            "home_spread": home_spread,
            "home_pace": float(home_pace),
            "away_pace": float(away_pace),
            "matchup_pace": float(matchup_pace),
            "home_def_rtg": float(home_def_rtg),
            "away_def_rtg": float(away_def_rtg),
            "home_off_rtg": float(home_off_rtg),
            "away_off_rtg": float(away_off_rtg),
            # WNBA only: measured there (lane wnba-game-total-level); NBA has not been backtested.
            "off_rtg_from_points": bool(home_mu is not None and away_mu is not None and str(league_code or "").strip().lower() == "wnba"),
            "home_outs": int(home_outs),
            "away_outs": int(away_outs),
            "home_b2b": bool(home_b2b),
            "away_b2b": bool(away_b2b),
            "home_rest_days": home_rest_days,
            "away_rest_days": away_rest_days,
            **anchor_line_stamp,
            **game_model_audit,
        })

    _report_game_model_unfed_local(jobs, date_str=str(date_str), league_code=str(league_code or "nba"))

    env_workers = None
    try:
        env_workers = int(os.environ.get("SMARTSIM_WORKERS") or os.environ.get("SMART_SIM_WORKERS") or 0)
    except Exception:
        env_workers = None
    if workers is None:
        workers = env_workers if (env_workers is not None and int(env_workers) > 0) else 1
    try:
        workers = int(workers)
    except Exception:
        workers = 1
    if workers < 1:
        workers = 1

    log_runtime_memory(
        "smart_sim_run_date_local:prepared_jobs",
        date_str=str(date_str),
        league_code=str(league_code or "nba"),
        job_count=int(len(jobs)),
        n_sims=int(n_sims),
        workers=int(workers),
    )

    if jobs:
        if workers == 1 or len(jobs) == 1:
            log_runtime_memory(
                "smart_sim_run_date_local:sequential_before_init",
                date_str=str(date_str),
                league_code=str(league_code or "nba"),
                job_count=int(len(jobs)),
                n_sims=int(n_sims),
                workers=int(workers),
            )
            _smart_sim_worker_init_local(str(date_str), int(n_sims), seed, bool(pbp), str(props_path), str(roster_mode or "historical"), str(league_code or "nba"), excluded_map, adv_map, game_id_map, name_to_id, team_name_to_id)
            for job in jobs:
                result = _smart_sim_worker_run_local(job)
                if result.get("status") == "wrote":
                    wrote += 1
                else:
                    failures.append({"home": result.get("home"), "away": result.get("away"), "error": result.get("error")})
            log_runtime_memory(
                "smart_sim_run_date_local:sequential_after_jobs",
                date_str=str(date_str),
                league_code=str(league_code or "nba"),
                job_count=int(len(jobs)),
                wrote=int(wrote),
                failures=int(len(failures)),
                workers=int(workers),
            )
        else:
            worker_count = min(int(workers), int(len(jobs)))
            log_runtime_memory(
                "smart_sim_run_date_local:pool_before_executor",
                date_str=str(date_str),
                league_code=str(league_code or "nba"),
                job_count=int(len(jobs)),
                worker_count=int(worker_count),
                n_sims=int(n_sims),
            )
            with ProcessPoolExecutor(max_workers=int(worker_count), initializer=_smart_sim_worker_init_local, initargs=(str(date_str), int(n_sims), seed, bool(pbp), str(props_path), str(roster_mode or "historical"), str(league_code or "nba"), excluded_map, adv_map, game_id_map, name_to_id, team_name_to_id)) as executor:
                futures = [executor.submit(_smart_sim_worker_run_local, job) for job in jobs]
                for future in as_completed(futures):
                    try:
                        result = future.result()
                    except Exception as exc:
                        failures.append({"home": None, "away": None, "error": str(exc)})
                        continue
                    if result.get("status") == "wrote":
                        wrote += 1
                    else:
                        failures.append({"home": result.get("home"), "away": result.get("away"), "error": result.get("error")})
            log_runtime_memory(
                "smart_sim_run_date_local:pool_after_executor",
                date_str=str(date_str),
                league_code=str(league_code or "nba"),
                job_count=int(len(jobs)),
                worker_count=int(worker_count),
                wrote=int(wrote),
                failures=int(len(failures)),
            )

    if failures:
        try:
            pd.DataFrame(failures).to_csv(failure_path, index=False)
        except Exception:
            pass
        return {"date": date_str, "wrote": int(wrote), "skipped": int(skipped), "failures": int(len(failures)), "failures_file": str(failure_path), "scoped_matchups": sorted(only_matchups) if only_matchups else None}
    return {"date": date_str, "wrote": int(wrote), "skipped": int(skipped), "failures": 0, "scoped_matchups": sorted(only_matchups) if only_matchups else None}


def _apply_basic_slate_filter(*, preds, processed_root: Path, date_str: str):
    import pandas as pd

    go_path = processed_root / f"game_odds_{date_str}.csv"
    pred_path = processed_root / f"predictions_{date_str}.csv"
    props_path = processed_root / f"oddsapi_player_props_{date_str}.csv"
    if preds is None or getattr(preds, "empty", False) or "team" not in preds.columns:
        return preds

    slate_teams: set[str] = set()
    slate_tricodes: set[str] = set()

    def _add_team(value: object) -> None:
        team = str(value or "").strip().upper()
        if not team:
            return
        slate_teams.add(team)
        tri = _to_tricode_local(team)
        if tri:
            slate_tricodes.add(str(tri).strip().upper())

    def _load_pairs(path: Path, home_candidates: tuple[str, ...], away_candidates: tuple[str, ...]) -> None:
        if not path.exists() or not path.is_file():
            return
        try:
            frame = pd.read_csv(path)
        except Exception:
            return
        if frame is None or frame.empty:
            return
        home_col = next((column for column in home_candidates if column in frame.columns), None)
        away_col = next((column for column in away_candidates if column in frame.columns), None)
        if not home_col or not away_col:
            return
        for _, row in frame.iterrows():
            _add_team(row.get(home_col))
            _add_team(row.get(away_col))

    # Prefer repaired canonical predictions and current props snapshot over game_odds, which may be stale/cross-league.
    _load_pairs(pred_path, ("home_team",), ("visitor_team", "away_team"))
    _load_pairs(props_path, ("home_team",), ("away_team", "visitor_team"))
    _load_pairs(go_path, ("home_team",), ("visitor_team", "away_team"))

    # Keep compatibility with either full names or tricodes in prediction rows.
    slate_all = set(slate_teams) | set(slate_tricodes)
    if not slate_all:
        return preds
    filtered = preds.copy()
    filtered["team"] = filtered["team"].astype(str).str.upper().str.strip()
    filtered["team_tri"] = filtered["team"].map(_to_tricode_local).astype(str).str.upper().str.strip()
    mask = filtered["team"].isin(slate_all) | filtered["team_tri"].isin(slate_all)
    return filtered[mask].drop(columns=["team_tri"], errors="ignore").copy()


def _load_sim_df(*, processed_root: Path, date_str: str, smart_sim_prefix: str):
    import pandas as pd

    sim_rows: list[dict[str, object]] = []
    sim_files = sorted(processed_root.glob(f"{smart_sim_prefix}_{date_str}_*.json"))
    for file_path in sim_files:
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict) or payload.get("error"):
            continue
        home_tri = str(payload.get("home") or "").strip().upper()
        away_tri = str(payload.get("away") or "").strip().upper()
        players = payload.get("players") or {}
        for side, team_tri in (("home", home_tri), ("away", away_tri)):
            rows = players.get(side) or []
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                player_name = str(row.get("player_name") or "").strip()
                if not player_name:
                    continue
                try:
                    player_id = int(pd.to_numeric(row.get("player_id"), errors="coerce")) if row.get("player_id") is not None else None
                except Exception:
                    player_id = None
                sim_rows.append(
                    {
                        "team": team_tri,
                        "player_id": player_id,
                        "player_name": player_name,
                        "name_key": _norm_name_key(player_name),
                        "opponent": away_tri if side == "home" else home_tri,
                        "home": side == "home",
                        "mean_pts": row.get("pts_mean"),
                        "mean_reb": row.get("reb_mean"),
                        "mean_ast": row.get("ast_mean"),
                        "mean_threes": row.get("threes_mean"),
                        "mean_pra": row.get("pra_mean"),
                        "mean_stl": row.get("stl_mean"),
                        "mean_blk": row.get("blk_mean"),
                        "mean_tov": row.get("tov_mean"),
                        "sd_pts": row.get("pts_sd"),
                        "sd_reb": row.get("reb_sd"),
                        "sd_ast": row.get("ast_sd"),
                        "sd_threes": row.get("threes_sd"),
                        "sd_pra": row.get("pra_sd"),
                        "sd_stl": row.get("stl_sd"),
                        "sd_blk": row.get("blk_sd"),
                        "sd_tov": row.get("tov_sd"),
                    }
                )
    return pd.DataFrame(sim_rows)


def _merge_smart_sim_into_preds(*, preds, sim_df):
    import pandas as pd
    import numpy as np

    if sim_df is None or sim_df.empty:
        return preds
    sim_df = sim_df.copy()
    sim_df["team"] = sim_df["team"].astype(str).str.upper().str.strip()
    sim_df["name_key"] = sim_df["name_key"].astype(str).str.upper().str.strip()
    if "player_id" in sim_df.columns:
        sim_df["player_id"] = pd.to_numeric(sim_df["player_id"], errors="coerce").astype("Int64")
    for column in [
        "mean_pts", "mean_reb", "mean_ast", "mean_threes", "mean_pra", "mean_stl", "mean_blk", "mean_tov",
        "sd_pts", "sd_reb", "sd_ast", "sd_threes", "sd_pra", "sd_stl", "sd_blk", "sd_tov",
    ]:
        if column in sim_df.columns:
            sim_df[column] = pd.to_numeric(sim_df[column], errors="coerce")
    sim_df_pid = sim_df[sim_df["player_id"].notna()].drop_duplicates(subset=["player_id"], keep="last") if "player_id" in sim_df.columns else pd.DataFrame()
    sim_df_name = sim_df.drop_duplicates(subset=["team", "name_key"], keep="last")

    merged = preds
    if "team" in merged.columns:
        merged["team"] = merged["team"].astype(str).str.upper().str.strip()
    if "player_name" not in merged.columns:
        merged["player_name"] = None
    merged["_name_key"] = merged["player_name"].astype(str).map(_norm_name_key)
    if ("player_id" in merged.columns) and (not sim_df_pid.empty):
        merged["player_id"] = pd.to_numeric(merged["player_id"], errors="coerce").astype("Int64")
        merged = merged.merge(sim_df_pid, on=["player_id"], how="left", suffixes=("", "_sim"))
    need_name_match = pd.Series([True] * len(merged), index=merged.index)
    if merged.filter(like="_sim").shape[1] > 0:
        need_name_match = ~merged.filter(like="_sim").notna().any(axis=1)
    if bool(need_name_match.any()):
        sub_idx = merged.index[need_name_match]
        by_name = merged.loc[need_name_match].merge(
            sim_df_name,
            left_on=["team", "_name_key"],
            right_on=["team", "name_key"],
            how="left",
            suffixes=("", "_sim2"),
        )
        by_name.index = sub_idx
        for column in [
            "mean_pts", "mean_reb", "mean_ast", "mean_threes", "mean_pra", "mean_stl", "mean_blk", "mean_tov",
            "sd_pts", "sd_reb", "sd_ast", "sd_threes", "sd_pra", "sd_stl", "sd_blk", "sd_tov",
        ]:
            sim2_col = f"{column}_sim2"
            sim_col = f"{column}_sim"
            if sim2_col in by_name.columns:
                if sim_col not in by_name.columns:
                    by_name[sim_col] = np.nan
                by_name[sim_col] = by_name[sim2_col].where(by_name[sim2_col].notna(), by_name[sim_col])
        for base_col in ("player_id", "player_name", "opponent", "home"):
            sim2_col = f"{base_col}_sim2"
            if sim2_col in by_name.columns:
                if base_col not in by_name.columns:
                    by_name[base_col] = np.nan
                by_name[base_col] = by_name[sim2_col].where(by_name[sim2_col].notna(), by_name[base_col])
        update_cols = [column for column in by_name.columns if column.endswith("_sim") and column in merged.columns]
        update_cols.extend([column for column in ("player_id", "player_name", "opponent", "home") if column in merged.columns and column in by_name.columns])
        update_cols = list(dict.fromkeys(update_cols))
        if update_cols:
            merged.loc[sub_idx, update_cols] = by_name[update_cols]
    for column in [
        "mean_pts", "mean_reb", "mean_ast", "mean_threes", "mean_pra", "mean_stl", "mean_blk", "mean_tov",
        "sd_pts", "sd_reb", "sd_ast", "sd_threes", "sd_pra", "sd_stl", "sd_blk", "sd_tov",
    ]:
        sim_col = f"{column}_sim"
        if sim_col in merged.columns:
            if column not in merged.columns:
                merged[column] = np.nan
            merged[column] = merged[sim_col].where(merged[sim_col].notna(), merged[column])
    out = merged.drop(columns=[column for column in merged.columns if column.endswith("_sim") or column in {"_name_key", "name_key"}], errors="ignore")

    existing_ids: set[int] = set()
    if "player_id" in out.columns:
        existing_ids = set(pd.to_numeric(out["player_id"], errors="coerce").dropna().astype(int).tolist())
    sim_add = sim_df_name.copy()
    if "player_id" in sim_add.columns:
        sim_add["player_id"] = pd.to_numeric(sim_add["player_id"], errors="coerce")
        sim_add = sim_add[sim_add["player_id"].isna() | ~sim_add["player_id"].astype("Int64").isin(list(existing_ids))].copy()
    if not sim_add.empty:
        base_columns = list(out.columns)
        append_rows: list[dict[str, object]] = []
        for _, row in sim_add.iterrows():
            append_row = {column: np.nan for column in base_columns}
            for column in base_columns:
                if column in {"team", "player_id", "player_name", "opponent", "home"}:
                    append_row[column] = row.get(column)
                elif column.startswith("mean_") or column.startswith("sd_"):
                    append_row[column] = row.get(column)
            append_rows.append(append_row)
        if append_rows:
            out = pd.concat([out, pd.DataFrame(append_rows)], ignore_index=True)
    return out


def export_props_predictions_with_smart_sim_local(
    *,
    source_root: Path,
    date_str: str,
    out_path: Path,
    smart_sim_n_sims: int,
    smart_sim_pbp: bool,
    smart_sim_workers: int,
    smart_sim_overwrite: bool = False,
    only_matchups: set[tuple[str, str]] | None = None,
) -> tuple[int, Path]:
    import pandas as pd

    from .basketball_props_predictions import _export_props_predictions_without_smart_sim_local

    _, written_path = _export_props_predictions_without_smart_sim_local(
        source_root=source_root,
        date_str=date_str,
        out_path=out_path,
    )
    processed_root = source_root / "data" / "processed"
    preds = pd.read_csv(written_path)
    preds = _apply_basic_slate_filter(preds=preds, processed_root=processed_root, date_str=date_str)
    default_pp = processed_root / f"props_predictions_{date_str}.csv"
    default_pp.parent.mkdir(parents=True, exist_ok=True)
    preds.to_csv(default_pp, index=False)

    roster_mode = _resolve_smart_sim_roster_mode_local(date_str=date_str, roster_mode="historical")
    league_code = _league_code_from_source_root_local(source_root)
    _smart_sim_run_date_local(
        processed_root=processed_root,
        raw_root=source_root / "data" / "raw",
        date_str=date_str,
        n_sims=int(smart_sim_n_sims),
        seed=None,
        max_games=None,
        overwrite=bool(smart_sim_overwrite),
        pbp=bool(smart_sim_pbp),
        workers=int(smart_sim_workers),
        roster_mode=roster_mode,
        out_prefix="smart_sim",
        league_code=league_code,
        only_matchups=only_matchups,
    )
    print(
        f"SMART_SIM_RETURNED date={date_str} workers={int(smart_sim_workers)} n_sims={int(smart_sim_n_sims)}",
        flush=True,
    )

    sim_df = _load_sim_df(processed_root=processed_root, date_str=date_str, smart_sim_prefix="smart_sim")
    print(
        f"SMART_SIM_RESULT_LOAD_COMPLETE date={date_str} rows={0 if sim_df is None else len(sim_df.index)}",
        flush=True,
    )
    if sim_df is None or sim_df.empty:
        failures_path = processed_root / f"smart_sim_failures_{date_str}.csv"
        reason = f"SmartSim produced no player rows for {date_str}"
        if failures_path.exists() and failures_path.is_file():
            reason = f"{reason}; see {failures_path.name}"
        raise RuntimeError(reason)
    preds = _merge_smart_sim_into_preds(preds=preds, sim_df=sim_df)
    print(
        f"SMART_SIM_MERGE_COMPLETE date={date_str} rows={len(preds.index)}",
        flush=True,
    )
    preds.to_csv(written_path, index=False)
    return int(len(preds.index)), written_path