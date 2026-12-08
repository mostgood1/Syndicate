"""Build Syndicate-UI-facing soccer artifacts for one league/date.

Fetches the league's ESPN scoreboard for the date (upcoming + in-progress
fixtures), rates teams from locally ingested history, runs SoccerSim
(``SoccerSimulationAdapter.simulate_props``, which also produces the game-
level outputs), and writes two artifacts under ``data/soccer_source/{league}/api/``:

- ``recommendations/recommendations_{date}.json`` -- one row per fixture
  (win/draw/away probability, projected score, total/BTTS, shot/corner
  volume) plus a flat list of top player-prop projections. This is the one
  file ``syndicate/features/soccer/cards.py`` reads.
- ``display_prediction_dates.json`` -- the running date index cards/archive
  use for date-picker navigation, in the same ``{"dates": [...], "latest":
  ...}`` shape NCAAB's mirror uses.

Usage:
    python scripts/build_soccer_artifacts.py --league epl --date 2026-07-19
    python scripts/build_soccer_artifacts.py --league epl  # defaults to today
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import date as date_cls
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.soccer.adapters import build_soccer_simulation_adapter
from syndicate.features.soccer.features.corners_estimator import CORNERS_BASIS
from syndicate.features.soccer.features.corners_estimator import apply_corners_estimator
from syndicate.features.soccer.features.lineups import attach_confirmed_starters
from syndicate.features.soccer.features.loaders import build_soccer_simulation_input
from syndicate.features.soccer.features.loaders import RatingV2
from syndicate.features.soccer.features.loaders import compute_team_ratings
from syndicate.features.soccer.features.loaders import rating_from_raw
from syndicate.features.soccer.features import live_side_anchor
from syndicate.features.soccer.sim_engine.soccersim.league_profiles import get_league_profile
from syndicate.features.soccer.features.market_anchoring import anchor_ratings_to_market
from syndicate.features.soccer.features.market_odds import attach_market_features
from syndicate.features.soccer.features.market_odds import attach_market_odds
from syndicate.features.soccer.features.market_odds import home_win_probability_by_event
from syndicate.features.soccer.features.market_odds import market_lines_by_event
from syndicate.features.soccer.features.lineups import _norm_player_name
from syndicate.features.soccer.sources import default_season
from syndicate.features.soccer.sources import roster_rows
from syndicate.features.soccer.features.loaders import team_rows_from_match_history
from syndicate.features.soccer.features.team_names import canonical_team_name
from syndicate.features.soccer.features.team_names import match_team_name
from syndicate.features.soccer.ingestion.espn_lineups import LEAGUE_ESPN_SLUGS
from syndicate.features.soccer.ingestion.espn_lineups import fetch_events
from syndicate.features.soccer.ingestion.player_history import fetch_asa_mls_team_history
from syndicate.features.shared.service_identity import service_marker

_GOALS_BASED_RATING_LEAGUES = {"eredivisie", "primeira_liga", "championship", "belgian_pro_league"}
PROMOTED_TEAM_RATING = {"attack_rating": -0.18, "defense_rating": -0.18}

#: RATING V2 (lane `soccer-team-strength`; shipped by user decision 2026-10-19). Recency, a current-season blend,
#: and shrinkage toward a fitted promoted-club prior, which replaces the hard few-match gate. Measured -0.0019
#: [-0.0031, -0.0009] 1X2 log loss on 27,285 held-out matches (`findings_2026-10-16_soccer_rating_inputs.md`) and
#: re-checked through the real SoccerSim before shipping (`findings_2026-10-19_soccer_rating_v2_sim.md`).
#: OFF unless the env says "1" / "on" -- PENDING the real-sim do-no-harm A/B; the default flips to ON only if it passes.
#: Off is the original rating plus the gate exactly. Applied ONLY to the
#: eight leagues it was measured on. MLS (undated aggregates) and the Championship (never measured) are unchanged.
_RATING_V2_ENV = "SYNDICATE_SOCCER_RATING_V2"
#: Fitted promoted-club prior, RAW deviation space (attack, defense): the mean raw x of promoted clubs over their
#: promotion seasons 2015-2025 (`soccer_team_strength_experiments.TeamStore.promoted_prior(league, 2026)` on the
#: full production history). The flat prior these replace is -0.3273 / -0.3273 (= -0.18 / 0.55).
RATING_V2_PROMOTED_PRIOR: dict[str, tuple[float, float]] = {
    "epl": (-0.2065, -0.1689),
    "la_liga": (-0.1621, -0.1426),
    "bundesliga": (-0.2271, -0.1190),
    "serie_a": (-0.2136, -0.2700),
    "ligue_1": (-0.1800, -0.1189),
    "eredivisie": (-0.2359, -0.2178),
    "primeira_liga": (-0.2151, -0.1439),
    "belgian_pro_league": (-0.0759, -0.2064),
}


def _rating_v2(league: str) -> RatingV2 | None:
    """The league's RatingV2 config, or None when V2 is off or the league was never measured."""
    if str(os.environ.get(_RATING_V2_ENV) or "").strip().lower() not in {"1", "true", "on", "yes"}:
        return None
    prior = RATING_V2_PROMOTED_PRIOR.get(league)
    return RatingV2(promoted_prior=prior) if prior is not None else None
_DEFAULT_SIMULATIONS = 400


def _api_root(league: str, out_root: Path) -> Path:
    return out_root / league / "api"


#: MLS RATINGS ACROSS A SEASON BOUNDARY (lane `mls-ratings-season-rollover`; user 2026-11-27 "Fix the ratings year
#: rollover before January").
#:
#: THE DEFECT. The MLS branch fetched ASA's aggregates for `date.today().year`. From 2027-01-01 that is season 2027,
#: which has no games until the late-February opener, so the fetch returns nothing and `_fill_promoted` gives every
#: MLS team the same PROMOTED_TEAM_RATING: the opener priced with no team strength at all, and the first weeks from
#: 1-3 games each with no shrinkage. It happened at the 2026 opener too.
#:
#: THE FIX, two parts. (1) The season is the BUILD DATE's (`as_of`), not the wall clock's: MLS seasons are calendar
#: years. (2) Until a team has a full season of games this season, the gap is filled at last season's per-match rates:
#: `(n * this + max(0, W - n) * last) / (n + max(0, W - n))`, W = 34 (one regular season). A team with no game yet
#: this season is rated from last season alone; one with no last season (expansion) from this season alone, as before.
#:
#: MEASURED 2026-11-27 (`scripts/rail_monitor/mls_rollover/mls_rollover_study.py`, ASA per-game xG, every 2025 and
#: 2026 match rated from games before its day, Poisson log-likelihood of the actual goals vs season-to-date only):
#: 1-4 games +0.304 +- 0.220 (n 122), 5-9 +0.030 (n 153), 10-16 +0.029 (n 214), 17-33 +0.011 +- 0.009 (n 501), all
#: +0.050 +- 0.030 (n 1,060; 2025 +0.028, 2026 +0.072); 1X2 Brier 0.6365 -> 0.6235. The best of the seven rules tried
#: (last season only, switch at 5 / 10 / 17 games, window 17 or 34). At 0 games (n 30) no rule beat equal teams
#: (-0.029 +- 0.120): noise at that n, and the 1-4 bucket is where the old rule lost.
#:
#: IDENTICAL WHILE EVERY TEAM HAS 34+ GAMES: then the fetch's rows are returned untouched and the previous season is
#: not even fetched. Every 2026 build since the regular season ended is in that case (30 teams at 34-36 games).
_MLS_RATING_WINDOW_GAMES = 34.0


def _mls_season_for(as_of: str) -> int:
    """The MLS season a build is FOR: its date's calendar year (MLS runs February to December)."""
    return int(str(as_of)[:4])


def _mls_team_rows(as_of: str) -> list[dict[str, Any]]:
    """ASA season-aggregate rows for the season `as_of` falls in, with last season filling each team's first 34
    games (see the block above). One row per team, the shape `fetch_asa_mls_team_history` returns."""
    season = _mls_season_for(as_of)
    current = fetch_asa_mls_team_history(season)
    window = _MLS_RATING_WINDOW_GAMES
    if current and all(float(row.get("games") or 0.0) >= window for row in current):
        return current
    try:
        previous = fetch_asa_mls_team_history(season - 1)
    except Exception as exc:  # never worse than before: rate from this season alone
        print(f"[soccer_ratings] MLS_SEASON_CARRY_UNAVAILABLE as_of={as_of} season={season} previous={season - 1} "
              f"{type(exc).__name__}: {exc} -- rating from season {season} alone", flush=True)
        return current
    last = {str(row.get("team")): row for row in previous}
    out: list[dict[str, Any]] = []
    carried = 0
    seen: set[str] = set()
    for row in current:
        team = str(row.get("team"))
        seen.add(team)
        n = float(row.get("games") or 0.0)
        prior = last.get(team)
        fill = max(0.0, window - n) if prior is not None else 0.0
        if fill <= 0.0:
            out.append(row)
            continue
        carried += 1
        out.append({
            **row,
            "xg_for": round((n * float(row["xg_for"]) + fill * float(prior["xg_for"])) / (n + fill), 4),
            "xg_against": round((n * float(row["xg_against"]) + fill * float(prior["xg_against"])) / (n + fill), 4),
            "carried_games": fill,
            "carried_from_season": str(season - 1),
        })
    for team, prior in last.items():
        if team in seen:
            continue
        carried += 1
        out.append({**prior, "season": str(season), "games": 0.0, "carried_games": window,
                    "carried_from_season": str(season - 1)})
    print(f"[soccer_ratings] MLS_SEASON_CARRY as_of={as_of} season={season} previous={season - 1} teams={len(out)} "
          f"carried={carried} window_games={window:g}", flush=True)
    return out


def _load_team_ratings(league: str, source_root: Path, as_of: str) -> dict[str, dict[str, float]]:
    """PRODUCTION path. `as_of` is the date being built for (audit §7 #6).

    Behaviour is UNCHANGED here and that is deliberate: this builds artifacts
    for matches that have not been played, so every history row already
    predates `as_of` and nothing is filtered out. It passes a date only because
    `compute_team_ratings` now requires one -- the requirement exists so the two
    EVALUATION callers cannot silently keep using future results, and making it
    optional would have left exactly that hole open.
    """
    if league == "mls":
        rows = _mls_team_rows(as_of)
        # MLS rows are SEASON AGGREGATES with no date. Safe here and only
        # here: this builds for a future date, so no row can postdate `as_of`.
        # Dropping them would silently empty MLS ratings in production.
        return compute_team_ratings(rows, as_of=as_of, allow_undated=True)
    if league in _GOALS_BASED_RATING_LEAGUES:
        history_dir = source_root / league / "history"
        frames = [pd.read_csv(path) for path in sorted(history_dir.glob("matches_*.csv"))]
        if not frames:
            raise SystemExit(f"no match history under {history_dir}; run fetch_soccer_history_local.py --kind matches first")
        match_rows = pd.concat(frames, ignore_index=True).to_dict("records")
        # Possession%/set-piece-goal-share, if `espn_match_stats.py`'s offline
        # backfill has been run for this league. Absent file -> empty list ->
        # `team_rows_from_match_history` behaves exactly as before -- this is
        # the PRODUCTION path, so a league with no backfill yet must not raise
        # or degrade, only miss out on the two extra fields.
        espn_path = history_dir / "espn_match_stats.json"
        espn_stats = []
        if espn_path.exists():
            try:
                espn_stats = json.loads(espn_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                espn_stats = []
        rows = team_rows_from_match_history(match_rows, espn_stats=espn_stats)
        return compute_team_ratings(rows, as_of=as_of, window=90, v2=_rating_v2(league))
    history_dir = source_root / league / "team_history"
    frames = [pd.read_csv(path) for path in sorted(history_dir.glob("teams_*.csv"))]
    if not frames:
        raise SystemExit(f"no team history under {history_dir}; run fetch_soccer_history_local.py --kind teams first")
    rows = pd.concat(frames, ignore_index=True).to_dict("records")
    if _understat_splice_enabled():
        rows = rows + _understat_splice_rows(league, source_root, rows, as_of)
    return compute_team_ratings(rows, as_of=as_of, window=45, v2=_rating_v2(league))


#: UNDERSTAT OUTAGE SPLICE (lane `understat-fallback-backtest`, 2026-11-18). OFF unless "1"/"true"/"on"/"yes":
#: absent is today's code exactly, and switching it on is a BETTING CHANGE (it moves every big-5 rating, pregame and
#: in-play -- `poll_soccer_live_state` reads `_load_team_ratings` too), so it loads only in a betting-change window.
#:
#: understat.com has served a maintenance page since 2026-11-03, so `teams_<season>.csv` stops at 2026-10-31 and the
#: big five are rated on a 45-row window that is k rounds old. ON appends, for every league match the Understat rows
#: do not hold yet, one goals-as-xG row per club from the ESPN schedule already on disk (`api/schedule/
#: schedule_<season>.json`, status `post`) -- no new fetch. A spliced row carries ONLY the fields an Understat row
#: carries that the engine reads (`xg_for`/`xg_against` = goals, `goals_for`/`goals_against`, `points`), so no new
#: metric enters the sim; ppda stays the mean of the Understat rows. When Understat returns and refetches, its rows
#: cover those matches and the splice adds nothing.
#:
#: Measured leak-free (`findings_2026-11-18_understat_fallback_backtest.md`, Stage A link + Stage B real sim): see the
#: findings for the per-k numbers this was licensed on.
_UNDERSTAT_SPLICE_ENV = "SYNDICATE_SOCCER_UNDERSTAT_SPLICE"
_UNDERSTAT_SPLICE_SOURCE = "espn_goals_splice"


def _understat_splice_enabled() -> bool:
    return str(os.environ.get(_UNDERSTAT_SPLICE_ENV) or "").strip().lower() in {"1", "true", "on", "yes"}


#: WHICH NUMBER A SPLICED ROW CARRIES AS xG (soccer-owner, 2026-12-07; `findings_2026-12-07_understat_xg_alternatives.md`).
#: `SYNDICATE_SOCCER_UNDERSTAT_SPLICE_XG`: absent / `goals` / anything unrecognised = goals as xG, exactly as before.
#: `shots` = a shots proxy from the ESPN box the live poller already wrote (`api/live_state/live_state_<day>.json`
#: `match_box[event_id]`, no new fetch): xg = -0.142 + 0.075*shots + 0.070*on_target + 0.296*goals, floored at 0.
#: Weights fit on football-data's 2024-25 big 5 against Understat; held out on 2025-26 they track Understat xG at
#: r 0.80 / MAE 0.42, against r 0.63 / MAE 0.79 for raw goals; on ESPN's own box counts (Oct 2026, 150 held-out
#: club-matches) r 0.79 / MAE 0.46, against goals 0.64 / 0.87. A match with no box (or a box without both clubs'
#: shots and shots on target) keeps goals, and the audit line counts it. Only read while the splice itself is on.
_UNDERSTAT_SPLICE_XG_ENV = "SYNDICATE_SOCCER_UNDERSTAT_SPLICE_XG"
_SHOTS_PROXY_WEIGHTS = (-0.142, 0.075, 0.070, 0.296)   # intercept, shots, shots on target, goals
_UNDERSTAT_SPLICE_SHOTS_SOURCE = "espn_shots_proxy_splice"


def _understat_splice_xg_mode() -> str:
    return "shots" if str(os.environ.get(_UNDERSTAT_SPLICE_XG_ENV) or "").strip().lower() == "shots" else "goals"


def _shots_proxy_xg(shots: float, on_target: float, goals: float) -> float:
    a, b, c, d = _SHOTS_PROXY_WEIGHTS
    return round(max(0.0, a + b * shots + c * on_target + d * goals), 4)


def _espn_box_shots(league: str, source_root: Path, days: set[str]) -> dict[str, tuple[float, float, float, float]]:
    """event_id -> (home shots, home on target, away shots, away on target) from the live poller's ESPN boxes."""
    def num(value: Any) -> float | None:
        try:
            return float(str(value).strip().rstrip("%"))
        except (TypeError, ValueError):
            return None

    out: dict[str, tuple[float, float, float, float]] = {}
    for day in sorted(days):
        path = source_root / league / "api" / "live_state" / f"live_state_{day}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for event_id, box in ((payload.get("match_box") or {}) if isinstance(payload, dict) else {}).items():
            teams = (box or {}).get("teams") or {}
            home = ((teams.get("home") or {}).get("stats")) or {}
            away = ((teams.get("away") or {}).get("stats")) or {}
            values = (num(home.get("Shots")), num(home.get("On target")), num(away.get("Shots")), num(away.get("On target")))
            if None not in values:
                out[str(event_id)] = values  # type: ignore[assignment]
    return out


def _understat_splice_rows(
    league: str, source_root: Path, understat_rows: list[dict[str, Any]], as_of: str
) -> list[dict[str, Any]]:
    """Goals-as-xG club rows for the finished league matches `understat_rows` does not cover, dated before `as_of`.

    A match counts as COVERED when its home club has an Understat row within a day of it (Understat stamps the
    kickoff, ESPN the UTC kickoff, and the two can straddle midnight). Only matches from the day before the newest
    Understat row onward are considered, so a gap the history always had (a season Understat never fetched) is
    not back-filled from goals. ESPN club names are resolved to Understat's through production's own matcher over
    the clubs of the newest Understat season; an unresolved club is skipped and named in the audit line.
    """
    from datetime import date as _date, timedelta as _timedelta

    from syndicate.features.soccer.features.loaders import _as_iso_day, season_label

    cutoff = _as_iso_day(as_of)
    dated = [(day, row) for row in understat_rows for day in [_as_iso_day(row.get("date"))] if day]
    if not dated or not cutoff:
        return []
    last_day = max(day for day, _ in dated)
    # Clubs of the newest season only: a promoted club must not resolve to a relegated namesake's old rows.
    newest_season = season_label(last_day)
    clubs = sorted({str(row.get("team")) for day, row in dated if season_label(day) == newest_season})
    covered = {(day, str(row.get("team"))) for day, row in dated}
    floor = (_date.fromisoformat(last_day) - _timedelta(days=1)).isoformat()

    out: list[dict[str, Any]] = []
    unresolved: set[str] = set()
    spliced = 0
    xg_mode = _understat_splice_xg_mode()
    boxes: dict[str, tuple[float, float, float, float]] | None = None
    shots_rows = no_box = 0
    for season in sorted({season_label(last_day), season_label(cutoff)}):
        path = source_root / league / "api" / "schedule" / f"schedule_{season}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for match in (payload.get("matches") or []) if isinstance(payload, dict) else []:
            if str(match.get("status_state") or "").lower() != "post":
                continue
            day = _as_iso_day(str(match.get("date") or "")[:10])
            if not day or not (floor <= day < cutoff):
                continue
            try:
                home_goals, away_goals = float(match.get("home_score")), float(match.get("away_score"))
            except (TypeError, ValueError):
                continue
            home = match_team_name(str(match.get("home_team") or ""), clubs)
            away = match_team_name(str(match.get("away_team") or ""), clubs)
            if home is None or away is None:
                unresolved.update(name for name, hit in ((match.get("home_team"), home), (match.get("away_team"), away)) if hit is None)
                continue
            near = {(_date.fromisoformat(day) + _timedelta(days=delta)).isoformat() for delta in (-1, 0, 1)}
            if any((d, home) in covered for d in near):
                continue
            spliced += 1
            home_xg, away_xg, source = home_goals, away_goals, _UNDERSTAT_SPLICE_SOURCE
            if xg_mode == "shots":
                if boxes is None:
                    days = {(_date.fromisoformat(floor) + _timedelta(days=i)).isoformat()
                            for i in range((_date.fromisoformat(cutoff) - _date.fromisoformat(floor)).days + 2)}
                    boxes = _espn_box_shots(league, source_root, days)
                box = boxes.get(str(match.get("event_id") or ""))
                if box is None:
                    no_box += 1
                else:
                    hs, hst, as_, ast = box
                    home_xg, away_xg = _shots_proxy_xg(hs, hst, home_goals), _shots_proxy_xg(as_, ast, away_goals)
                    source = _UNDERSTAT_SPLICE_SHOTS_SOURCE
                    shots_rows += 1
            for team, scored, conceded, side, xg_for, xg_against in (
                    (home, home_goals, away_goals, "h", home_xg, away_xg), (away, away_goals, home_goals, "a", away_xg, home_xg)):
                out.append({
                    "league": league, "season": season, "team": team, "date": day, "home_away": side,
                    "xg_for": xg_for, "xg_against": xg_against, "goals_for": scored, "goals_against": conceded,
                    "points": 3.0 if scored > conceded else (1.0 if scored == conceded else 0.0),
                    "source": source,
                })
    print(
        f"[build_soccer_artifacts] SOCCER_UNDERSTAT_SPLICE league={league} as_of={cutoff} "
        f"understat_last_day={last_day} spliced_matches={spliced} unresolved={sorted(unresolved)}"
        + (f" xg_mode=shots shots_matches={shots_rows} no_box_matches={no_box}" if xg_mode == "shots" else ""),
        flush=True,
    )
    return out


def _current_roster_names(league: str, source_root: Path | None = None) -> set[str]:
    """Normalized names on the club's CURRENT ESPN roster, best effort.

    Used ONLY to RESCUE a player from the season filter below, never to drop
    one. That direction is the whole design and it is not a style choice --
    measured across the ten leagues 2026-08-20, using the roster as a FILTER
    would have wrongly deleted 1,970 current-season players, because:

      - several roster files are badly incomplete (bundesliga 142 rows against
        567 players with stats; ligue_1 223; la_liga 353). `sources.py`'s own
        `SPARSE_ROSTER_THRESHOLD` comment already documents ESPN populating
        2026-27 squads late for exactly these leagues; and
      - the name join is lossy in both directions -- the roster spells them
        "Viktor Gyokeres", "Gabriel Magalhaes" and "Martin Odegaard" where the
        stats feed has "Viktor Gyokeres", "Gabriel" and "Martin Odegaard".

    Used as a rescue list, a missing roster file or a failed name match costs
    exactly nothing: the player falls back to the season rule. An absent
    roster is therefore NOT a reason to skip filtering -- it just means no
    rescues, which is the pre-existing behaviour.

    Shares `_norm_player_name` with `features/lineups.py` on purpose, so the
    identity used to keep a player here is the same identity
    `attach_confirmed_starters` uses to match them to a confirmed XI. Two
    different normalizers would let a player be kept by one and unresolvable
    by the other.
    """
    # READS THROUGH `roster_rows`, NOT A DIRECT GLOB. The first version of
    # this globbed `source_root / league / "api" / "rosters"` -- ONE root --
    # and it was INERT IN PRODUCTION while passing locally.
    #
    # Measured 2026-08-20 23:17:45Z, first artifact rebuilt by the deployed
    # code: Arsenal 28 -> 21, all five departed players correctly gone, and
    # `rescued_by_roster` EFFECTIVELY ZERO -- 21 is exactly the
    # `players_2025.csv` count. Ethan Nwaneri and Reiss Nelson, both really at
    # the club and both carrying a real bookmaker price, were dropped. Locally
    # the same code returned 23.
    #
    # `sources._api_read_path` iterates `_source_roots()` -- the runtime disk
    # AND a git-shipped repo fallback -- and its own docstring says why:
    # "`_api_root` resolves `_source_roots()[0]` -- the runtime disk only --
    # and `preferred_source_roots` appends a repo fallback on Render precisely
    # so a git-shipped artifact stays reachable when that disk never received
    # it. Every read below threw the fallback away unread, and the cost was
    # the whole soccer sim." A single-root glob throws the fallback away in
    # exactly that way. `rosters_*.csv` is also absent from
    # `HOT_ARTIFACT_PATTERNS`, so the worker's disk has no route to receive
    # it and the fallback is the ONLY way this file is ever readable there.
    try:
        rows = roster_rows(league, default_season(league))
    except Exception as error:
        print(
            f"[build_soccer_artifacts] SOCCER_ROSTER_READ_FAILED league={league} "
            f"error={error} (no roster rescues this build; players fall back "
            "to the season rule)",
            flush=True,
        )
        return set()
    names = {
        _norm_player_name(row.get("player_name"))
        for row in rows
        if str(row.get("player_name") or "").strip()
    }
    if not names:
        # Not fatal -- the season rule still applies -- but it is the
        # difference between dropping 5 phantoms and dropping 7 players, so
        # it must never be silent again.
        print(
            f"[build_soccer_artifacts] SOCCER_ROSTER_EMPTY league={league} "
            f"season={default_season(league)} (no roster rescues this build)",
            flush=True,
        )
    return names


#: How many minutes the BUSIEST player in the newest season file must have
#: before that file is trusted to define "the current squad". 450 is five full
#: matches: enough that an ever-present starter is unmistakable, while a file
#: one or two matchweeks old still refuses.
#:
#: This was ADDED ALONGSIDE the pre-existing row-count floor, which `3355d621`
#: silently disarmed -- not in place of it; the two catch different failures.
#: See the comment at the guard itself. Stated as an absolute rather than a
#: fraction of last season on purpose: the quantity being tested is "has enough
#: football been played to know who is in the squad", which does not depend on
#: how many names last season's file happened to list.
_MIN_LATEST_SEASON_MINUTES = 450.0


def _busiest_player_minutes(frame: "pd.DataFrame") -> float:
    """Minutes played by the most-used player in `frame`, or 0.0 if unknowable.

    0.0 on ANY failure is deliberate, and is the conservative direction: the
    caller treats a low value as "too early in the season to trust this file",
    so a missing or unparseable `minutes` column makes the guard REFUSE to
    filter rather than quietly permitting it. A guard whose unknown case falls
    through to its permissive branch is not a guard.
    """
    series = _minutes_series(frame)
    if series is None:
        return 0.0
    try:
        value = series.max()
    except Exception:
        return 0.0
    if value is None or pd.isna(value):
        return 0.0
    return float(value)


_MINUTES_COLUMNS = ("minutes", "minutes_played")


def _minutes_series(frame):
    """Minutes for every row, whatever the source called the column.

    Understat and ASA rows say `minutes`; ESPN rows say `minutes_played`.
    Reading only `minutes` made BOTH guards below blind on exactly the four
    leagues ESPN serves.
    """
    present = [c for c in _MINUTES_COLUMNS if c in getattr(frame, "columns", [])]
    if not present:
        return None
    series = pd.to_numeric(frame[present[0]], errors="coerce")
    for column in present[1:]:
        series = series.combine_first(pd.to_numeric(frame[column], errors="coerce"))
    return series


#: When a club's CURRENT-season rows may define its squad: its busiest player
#: has two full matches, and at least a starting XI has played.
#:
#: WHY PER CLUB, NOT PER LEAGUE. The league-wide guard waited for the busiest
#: player IN THE LEAGUE to reach `_MIN_LATEST_SEASON_MINUTES` (450), i.e. five
#: full matchweeks, and until then kept EVERY prior-season player. Measured
#: 2026-09-15 on production's `players_2026.csv`: busiest 180 min in the
#: bundesliga, 270 in epl/serie_a/ligue_1, 450 in la_liga. So the filter was
#: off in four of the big five through mid-September, and phantom rows (listed,
#: absent from the ESPN matchday squad) were prior-season-only players on 81% of
#: bundesliga phantoms, 70% ligue_1, 69% serie_a, 62% epl, 54% la_liga.
#: Every phantom dilutes each real teammate's allocated shot share.
#:
#: The per-club test keeps what the league test protected against: a club with
#: one matchweek in the file (busiest <= 90) is never trimmed, and a truncated
#: write is still refused league-wide by `too_few`.
_MIN_CLUB_CURRENT_MINUTES = 180.0
_MIN_CLUB_CURRENT_PLAYERS = 11

#: What the last `_load_player_rows` call did, published into the artifact. The
#: builder runs as a child whose stdout is discarded (`ops_refresh.py` launches
#: it with DEVNULL -- see `_apply_market_anchor`), so a print is not an
#: instrument here. A field is.
_PLAYER_LOAD_AUDIT: dict[str, Any] = {}


def _club_keys(team_value: Any) -> list[str]:
    """Canonical club keys of a `team` cell. A comma-joined transfer row names
    more than one club, and counts toward each."""
    parts = [part.strip() for part in str(team_value or "").split(",") if part.strip()]
    return [key for key in (canonical_team_name(part) for part in parts) if key]


def _clubs_ready(latest_frame: "pd.DataFrame") -> tuple[set[str], set[str]]:
    """(ready, seen) canonical club keys in the newest season file.

    UNKNOWN IS NOT READY: no `team` column or unreadable minutes -> no club
    qualifies, so nothing is trimmed on evidence that cannot be read.
    """
    if "team" not in getattr(latest_frame, "columns", []):
        return set(), set()
    minutes = _minutes_series(latest_frame)
    if minutes is None:
        return set(), set()
    busiest: dict[str, float] = {}
    played: dict[str, int] = {}
    for team_value, value in zip(latest_frame["team"], minutes.fillna(0.0)):
        for key in _club_keys(team_value):
            busiest[key] = max(busiest.get(key, 0.0), float(value))
            if float(value) > 0:
                played[key] = played.get(key, 0) + 1
    ready = {
        key
        for key, top in busiest.items()
        if top >= _MIN_CLUB_CURRENT_MINUTES and played.get(key, 0) >= _MIN_CLUB_CURRENT_PLAYERS
    }
    return ready, set(busiest)


def _tag_season_evidence(frame: "pd.DataFrame", latest_frame: "pd.DataFrame | None") -> list[dict[str, Any]]:
    """Rows, each tagged `season_evidence`: `current` (in the newest season
    file), `prior_only`, or `single_season` (only one file exists, so the
    question cannot be asked). Nothing in the sim reads it --
    `build_soccer_player_features` copies an explicit key list -- so it can only
    feed the published `squad_audit`."""
    rows = frame.to_dict("records")
    if latest_frame is None or "player_id" not in getattr(latest_frame, "columns", []):
        for row in rows:
            row["season_evidence"] = "single_season"
        return rows
    latest_ids = {str(value) for value in latest_frame["player_id"].astype(str)}
    for row in rows:
        row["season_evidence"] = "current" if str(row.get("player_id")) in latest_ids else "prior_only"
    return rows


#: ESPN player rows carry NO goals column: for them `xg_per90` IS actual goals per
#: 90 (source `espn_true_per90`, `espn_player_stats.py`). 53.0% of APPEARED
#: ESPN-league outfield rows were priced at exactly 0.0 anytime-scorer probability
#: because of it (H15), and shrinking these two fields toward a positional prior
#: moved ESPN-league held-out log loss 0.3551 -> 0.2666 with this stabilizer fitted
#: on TRAIN (H16, lane `soccer-anytime-scorer`).
#:
#: IT RUNS HERE, AFTER THE DEDUPE, AND THE PLACEMENT IS THE WHOLE POINT. The same
#: shrink applied in the PRODUCER never reached the engine: the dedupe above keeps
#: the row with the MOST MINUTES, and a completed prior season outweighs eight
#: matchweeks -- measured 2026-09-15 on production's own files, the 2025 row wins
#: for 129 of 196 championship players present in both files (65.8%) and 187 of 201
#: in eredivisie (93.0%). H19 was falsified on exactly that, and the producer
#: commit was reverted (`d2d7b398`). A transform that runs and changes nothing the
#: engine reads is indistinguishable from a working one at every level except the
#: data, which is why the test asserts `off != on` through `_load_player_rows`.
_ESPN_GOAL_SHRINK_STABILIZER = 180.0
_ESPN_GOAL_SHRINK_FIELDS = ("xg_per90", "xa_per90")
_ESPN_GOAL_SHRINK_SOURCE = "espn_true_per90"


#: `SYNDICATE_SOCCER_ESPN_GOAL_SHRINK_STABILIZER` (absent = 180 = today). Lane
#: soccer-owner 2026-12-07: 180 minutes is far too weak for goals, a rare event. Fitted
#: held out on the fleet's own logs (`.syndicate/findings_2026-12-07_soccer_props_vs_outcomes.md`
#: s4): the 2025 players row (what the dedupe usually keeps) shrunk with S, scored by Poisson
#: log-lik of every 2026 ESPN-league appearance, is best near S 1,080-1,500 (xg +0.0118,
#: xa +0.0144 nats per appearance over 180); a within-season split agrees (S 2,000-3,000).
#: Moves ESPN-league player goal/assist rates, so setting it is a BETTING change.
_ESPN_GOAL_SHRINK_STABILIZER_ENV = "SYNDICATE_SOCCER_ESPN_GOAL_SHRINK_STABILIZER"


def _espn_goal_shrink_stabilizer() -> float:
    """The stabilizer in minutes: the env value when it is a finite number in
    (0, 20000], otherwise the 180 default, so an absent or malformed key is today."""
    raw = str(os.environ.get(_ESPN_GOAL_SHRINK_STABILIZER_ENV) or "").strip()
    if not raw:
        return _ESPN_GOAL_SHRINK_STABILIZER
    try:
        value = float(raw)
    except ValueError:
        return _ESPN_GOAL_SHRINK_STABILIZER
    if not (value == value) or value <= 0.0 or value > 20000.0:
        return _ESPN_GOAL_SHRINK_STABILIZER
    return value


def _espn_goal_shrink_enabled() -> bool:
    """On unless explicitly disabled. The off switch exists so the reachability
    test can compare the two paths through the real loader."""
    raw = str(os.environ.get("SYNDICATE_SOCCER_ESPN_GOAL_SHRINK") or "").strip().lower()
    return raw not in ("0", "off", "false", "no")


def _position_bucket(position: Any) -> str:
    """Keyword buckets, because ESPN spells positions in prose ("Center Left
    Defender", "Left Midfielder") and 100-213 rows per league file say only
    "Substitute" or nothing -- those take the league prior rather than a
    fabricated one."""
    text = str(position or "").lower()
    if "goalkeeper" in text:
        return "GK"
    if "defender" in text or "back" in text or "sweeper" in text:
        return "D"
    if "midfielder" in text:
        return "M"
    if "forward" in text or "striker" in text or "wing" in text:
        return "F"
    return "?"


def _row_float(row: dict[str, Any], keys: tuple[str, ...]) -> float:
    for key in keys:
        value = row.get(key)
        if value is None or str(value).strip() == "":
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number == number:  # not NaN
            return number
    return 0.0


def _shrink_espn_goal_rates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Shrink ESPN rows' `xg_per90` / `xa_per90` toward a (bucket, league)
    minutes-weighted prior: `w * own + (1 - w) * prior`, `w = minutes / (minutes +
    180)`. Shots are untouched -- the conditional shot ladder owns those.

    Mutates and returns `rows`, and records what it did in the published
    `player_substrate` audit, so the mechanism is observable in production rather
    than only in a test.
    """
    audit = _PLAYER_LOAD_AUDIT
    if not _espn_goal_shrink_enabled():
        audit["espn_goal_shrink"] = {"state": "disabled"}
        return rows
    espn = [
        row for row in rows
        if str(row.get("source")) == _ESPN_GOAL_SHRINK_SOURCE
        and _position_bucket(row.get("position")) != "GK"
    ]
    if not espn:
        audit["espn_goal_shrink"] = {"state": "no_espn_rows"}
        return rows

    def minutes_of(row: dict[str, Any]) -> float:
        return _row_float(row, ("minutes_played", "minutes"))

    def weighted_prior(group: list[dict[str, Any]]) -> dict[str, float] | None:
        total = sum(minutes_of(row) for row in group)
        if total <= 0:
            return None
        return {
            field: sum(_row_float(row, (field,)) * minutes_of(row) for row in group) / total
            for field in _ESPN_GOAL_SHRINK_FIELDS
        }

    league_prior = weighted_prior(espn) or {field: 0.0 for field in _ESPN_GOAL_SHRINK_FIELDS}
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in espn:
        groups.setdefault(_position_bucket(row.get("position")), []).append(row)
    stabilizer = _espn_goal_shrink_stabilizer()
    zeros_before = sum(1 for row in espn if _row_float(row, ("xg_per90",)) == 0.0)
    for bucket, group in groups.items():
        # The "?" bucket is Substitute/blank -- no position information, so it
        # takes the league outfield prior rather than a prior of other unknowns.
        prior = (weighted_prior(group) if bucket != "?" else None) or league_prior
        for row in group:
            minutes = minutes_of(row)
            weight = minutes / (minutes + stabilizer)
            for field in _ESPN_GOAL_SHRINK_FIELDS:
                row[field] = weight * _row_float(row, (field,)) + (1.0 - weight) * prior[field]
    zeros_after = sum(1 for row in espn if _row_float(row, ("xg_per90",)) == 0.0)
    audit["espn_goal_shrink"] = {
        "state": "applied",
        "stabilizer": stabilizer,
        "rows": len(espn),
        "buckets": {bucket: len(group) for bucket, group in sorted(groups.items())},
        "xg_zero_rows_before": zeros_before,
        "xg_zero_rows_after": zeros_after,
    }
    print(
        f"[build_soccer_artifacts] SOCCER_ESPN_GOAL_SHRINK rows={len(espn)} "
        f"stabilizer={stabilizer:.0f} "
        f"buckets={ {bucket: len(group) for bucket, group in sorted(groups.items())} } "
        f"xg_zero {zeros_before} -> {zeros_after}",
        flush=True,
    )
    return rows


#: `SYNDICATE_SOCCER_UNDERSTAT_RATE_SHRINK` (minutes; absent = OFF = today, Understat rows are
#: not shrunk at all). Lane soccer-owner 2026-12-07: big-5 anytime scorer runs ~25% low for
#: non-forwards. Fitted held out on the fleet's files (`.syndicate/findings_2026-12-07_soccer_props_vs_outcomes.md`
#: s5): the 2025 Understat row's xg_per90 / xa_per90 shrunk toward its (league, position) prior,
#: scored by Poisson log-lik of 11,336 2026 big-5 appearances, gains +0.0058 (S 360, player
#: bootstrap CI [+0.0022, +0.0101]) and +0.0034 (S 720, [+0.0014, +0.0055]) per appearance.
#: Setting it moves big-5 player goal/assist shares, so it is a BETTING change.
_UNDERSTAT_RATE_SHRINK_ENV = "SYNDICATE_SOCCER_UNDERSTAT_RATE_SHRINK"
_UNDERSTAT_RATE_SHRINK_SOURCE = "understat"


def _understat_position_bucket(position: Any) -> str:
    """Understat codes positions as letters ("F S", "D M S", "GK"); "S" alone means
    substitute appearances only, which carries no position and takes the league prior."""
    tokens = str(position or "").upper().split()
    return tokens[0] if tokens and tokens[0] in ("GK", "D", "M", "F") else "?"


def _understat_rate_shrink_stabilizer() -> float | None:
    """Minutes stabilizer when the env holds a finite number in (0, 20000], else None (off)."""
    raw = str(os.environ.get(_UNDERSTAT_RATE_SHRINK_ENV) or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if not (value == value) or value <= 0.0 or value > 20000.0:
        return None
    return value


def _shrink_understat_rates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Shrink Understat rows' `xg_per90` / `xa_per90` toward a (position, league)
    minutes-weighted prior, `w = minutes / (minutes + S)`, the same form as the ESPN
    goal shrink. Off unless the env sets S. Records what it did in the audit."""
    audit = _PLAYER_LOAD_AUDIT
    stabilizer = _understat_rate_shrink_stabilizer()
    if stabilizer is None:
        audit["understat_rate_shrink"] = {"state": "off"}
        return rows
    rows_us = [
        row for row in rows
        if str(row.get("source")) == _UNDERSTAT_RATE_SHRINK_SOURCE
        and _understat_position_bucket(row.get("position")) != "GK"
    ]
    if not rows_us:
        audit["understat_rate_shrink"] = {"state": "no_understat_rows", "stabilizer": stabilizer}
        return rows

    def minutes_of(row: dict[str, Any]) -> float:
        return _row_float(row, ("minutes_played", "minutes"))

    def weighted_prior(group: list[dict[str, Any]]) -> dict[str, float] | None:
        total = sum(minutes_of(row) for row in group)
        if total <= 0:
            return None
        return {
            field: sum(_row_float(row, (field,)) * minutes_of(row) for row in group) / total
            for field in _ESPN_GOAL_SHRINK_FIELDS
        }

    league_prior = weighted_prior(rows_us) or {field: 0.0 for field in _ESPN_GOAL_SHRINK_FIELDS}
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows_us:
        groups.setdefault(_understat_position_bucket(row.get("position")), []).append(row)
    for bucket, group in groups.items():
        prior = (weighted_prior(group) if bucket != "?" else None) or league_prior
        for row in group:
            minutes = minutes_of(row)
            weight = minutes / (minutes + stabilizer)
            for field in _ESPN_GOAL_SHRINK_FIELDS:
                row[field] = weight * _row_float(row, (field,)) + (1.0 - weight) * prior[field]
    audit["understat_rate_shrink"] = {
        "state": "applied",
        "stabilizer": stabilizer,
        "rows": len(rows_us),
        "buckets": {bucket: len(group) for bucket, group in sorted(groups.items())},
    }
    print(
        f"[build_soccer_artifacts] SOCCER_UNDERSTAT_RATE_SHRINK rows={len(rows_us)} "
        f"stabilizer={stabilizer:.0f} "
        f"buckets={ {bucket: len(group) for bucket, group in sorted(groups.items())} }",
        flush=True,
    )
    return rows


def _finalize_player_rows(
    frame: "pd.DataFrame", latest_frame: "pd.DataFrame | None"
) -> list[dict[str, Any]]:
    """The single exit every non-empty `_load_player_rows` path takes: tag season
    evidence, then shrink ESPN goal rates, then (switch on) Understat rates. All act on
    the DEDUPED rows, which is the only place a change reaches `build_usage_profiles`."""
    return _shrink_understat_rates(_shrink_espn_goal_rates(_tag_season_evidence(frame, latest_frame)))


def _drop_departed_players(
    league: str,
    deduped: "pd.DataFrame",
    latest_frame: "pd.DataFrame",
    roster_names: set[str],
    ready_clubs: set[str] | None = None,
) -> "pd.DataFrame":
    """Remove players who are in no current squad but still carry old stats.

    THE BUG THIS FIXES. `_load_player_rows` concatenates every season's
    `players_*.csv` and dedupes by `player_id` keeping the most recent row.
    That asks "what is this player's newest row" and never "is this player
    still here", so anyone who ever played in the league survives forever
    under their last-known club.

    Measured on production 2026-08-20, Arsenal v Coventry: the sim published
    a 28-man Arsenal squad containing Thomas Partey, Kieran Tierney,
    Jorginho, Raheem Sterling and Jakub Kiwior -- all departed, none in
    `players_2025.csv`, all still carried by their 2024 row. Exposure was not
    local to Arsenal: the five two-season leagues carried 160-215 stale-only
    players each. They are not harmless passengers, either -- by this
    function's own existing reasoning about duplicate rows, every extra squad
    member dilutes each real teammate's allocated shot and prop share.

    A player is kept when EITHER
      - they appear in the latest season's stats file, or
      - they are on the current ESPN roster (see `_current_roster_names`).
    Dropped only when both say absent.

    The roster half is load-bearing and was added after measuring: filtering
    on the latest season ALONE would have dropped Ethan Nwaneri and Reiss
    Nelson, both genuinely at the club and both carrying a real bookmaker
    price, because neither has a 2025 stats row. Across the ten leagues the
    roster rescues 121 such players.
    """
    if latest_frame.empty:
        return deduped
    latest_ids = {str(value) for value in latest_frame["player_id"].astype(str)}
    keep_mask = deduped["player_id"].astype(str).isin(latest_ids)
    if roster_names:
        on_roster = deduped["player_name"].map(lambda name: _norm_player_name(name) in roster_names)
        keep_mask = keep_mask | on_roster
    if ready_clubs is not None:
        # PER CLUB: a club whose current-season rows are still too thin keeps
        # every player. `None` keeps the league-wide behaviour for callers that
        # decided readiness themselves.
        if "team" in deduped.columns:
            club_ready = deduped["team"].map(lambda value: any(key in ready_clubs for key in _club_keys(value)))
        else:
            club_ready = pd.Series(False, index=deduped.index)
        keep_mask = keep_mask | ~club_ready.astype(bool)
    kept = deduped[keep_mask]
    dropped = deduped[~keep_mask]
    if dropped.empty:
        return deduped
    sample = ", ".join(
        f"{row.player_name} ({row.team})" for row in dropped.head(5).itertuples()
    )
    print(
        f"[build_soccer_artifacts] SOCCER_DEPARTED_PLAYERS_DROPPED league={league} "
        f"clubs_ready={'all' if ready_clubs is None else len(ready_clubs)} "
        f"dropped={len(dropped)} kept={len(kept)} rescued_by_roster="
        f"{int((~deduped['player_id'].astype(str).isin(latest_ids) & keep_mask).sum())} "
        f"e.g. {sample}",
        flush=True,
    )
    return kept


def _load_player_rows(league: str, source_root: Path) -> list[dict[str, Any]]:
    players_dir = source_root / league / "players"
    player_csv_paths = sorted(players_dir.glob("players_*.csv"))
    _PLAYER_LOAD_AUDIT.clear()
    audit = _PLAYER_LOAD_AUDIT
    audit.update({"league": league, "files": [path.name for path in player_csv_paths]})
    if not player_csv_paths:
        audit["departed_filter"] = "no_files"
        # #170 follow-up to #146/#148: this was a silent `return []` with no
        # trace anywhere -- the same "no error path for missing/empty data"
        # shape as both of those fixes, just one call earlier in the chain.
        # A league whose runtime disk never received (or lost) its
        # players_{season}.csv roster seed degrades to zero player props for
        # every match, every cycle, indistinguishable in the logs from a
        # league that genuinely has no roster data source yet. Print so the
        # next incident is a five-second log grep instead of a multi-hour
        # trace through the adapter and sim engine to rule out everything
        # downstream first.
        print(
            f"[build_soccer_artifacts] SOCCER_PLAYER_ROWS_MISSING league={league} "
            f"players_dir={players_dir} (no players_*.csv found; player props "
            "will be empty for every fixture this build)",
            flush=True,
        )
        return []
    frames = [pd.read_csv(path) for path in player_csv_paths]
    combined = pd.concat(frames, ignore_index=True)
    if combined.empty:
        audit["departed_filter"] = "empty_files"
        print(
            f"[build_soccer_artifacts] SOCCER_PLAYER_ROWS_MISSING league={league} "
            f"players_dir={players_dir} files={[p.name for p in player_csv_paths]} "
            "(files exist but contain zero rows; player props will be empty for "
            "every fixture this build)",
            flush=True,
        )
        return []
    # A player who appears in more than one season's file (the common case)
    # otherwise gets one row per season here -- build_usage_profiles treats
    # each row as a distinct squad member, so a duplicated player dilutes
    # every teammate's allocated shot/prop share and inflates the effective
    # squad size (verified: 293 of ~600 EPL players were duplicated this
    # way before this fix). Keep exactly one row per player_id, and make it
    # THE ROW WITH THE MOST MINUTES rather than the newest season's.
    #
    # This used to sort by season (`sorted(glob(...))` orders frames oldest to
    # newest, so `keep="last"` took the latest file), which was right while
    # every file on disk was a COMPLETED season. It stops being right the
    # moment a current-season file lands: a returning player's 2,000-minute
    # rate would be replaced by a 90-minute one shrunk almost entirely to the
    # positional prior, and would stay that way for months. The intent was
    # always "trust the better sample" -- minutes is the quantity that actually
    # carries that, and it degrades gracefully, since a current-season row
    # overtakes last season's only once it really has more evidence behind it.
    #
    # Rows with no id can't be identified as duplicates, so they're left alone
    # rather than dropped.
    has_id = combined["player_id"].astype(str).str.strip() != ""
    with_id = combined[has_id].copy()
    _minutes = _minutes_series(with_id)
    if _minutes is not None:
        # A non-numeric or missing value sorts FIRST, i.e. loses to any row
        # with real minutes -- an unreadable sample is not a better one.
        with_id["_dedupe_minutes"] = _minutes.fillna(-1.0)
    else:
        with_id["_dedupe_minutes"] = -1.0
    with_id = (
        with_id.sort_values("_dedupe_minutes", kind="stable")
        .drop_duplicates(subset="player_id", keep="last")
        .drop(columns=["_dedupe_minutes"])
    )
    deduped = pd.concat([with_id, combined[~has_id]], ignore_index=True)
    audit["rows"] = int(len(deduped))

    # THE CLUB COMES FROM THE NEWEST SEASON THE PLAYER APPEARS IN; THE RATES
    # STAY WITH THE BIGGER SAMPLE.
    #
    # The dedupe above keeps the max-minutes row, and that row carries ITS
    # season's `team`. For a player who moved within the league, that is his
    # OLD club: the 2,000-minute 2025 row wins, he binds to a fixture he no
    # longer plays in, and his new club lists him nowhere. Measured 2026-09-15
    # (lane `soccer-player-substrate`): shots by players whose only file row sat
    # under ANOTHER club of the same league were 14.4% of all championship
    # shots, 13.3% eredivisie, 12.0% primeira_liga, 6.9% belgian_pro_league --
    # hidden while those leagues had no current-season file, and mis-bound the
    # moment they get one.
    newest_team: dict[str, str] = {}
    for frame in frames:  # oldest -> newest, so a later season overwrites
        if "team" not in frame.columns or "player_id" not in frame.columns:
            continue
        for player_id, team in zip(frame["player_id"].astype(str), frame["team"]):
            if player_id.strip() and isinstance(team, str) and team.strip():
                newest_team[player_id] = team
    audit["club_from_newest_season"] = 0
    if "team" in deduped.columns and newest_team:
        current_team = deduped["player_id"].astype(str).map(newest_team)
        moved = current_team.notna() & (current_team != deduped["team"])
        audit["club_from_newest_season"] = int(moved.sum())
        if moved.any():
            sample = ", ".join(
                f"{row.player_name}: {row.team} -> {newest_team[str(row.player_id)]}"
                for row in deduped[moved].head(5).itertuples()
            )
            print(
                f"[build_soccer_artifacts] SOCCER_PLAYER_CLUB_FROM_NEWEST_SEASON league={league} "
                f"moved={int(moved.sum())} e.g. {sample}",
                flush=True,
            )
        deduped["team"] = current_team.where(current_team.notna(), deduped["team"])

    if len(frames) < 2:
        # One season on disk means no stale population is possible, and
        # nothing to compare a thin file against. The four ESPN leagues were in
        # this state until their producer ran (see `refresh_odds_sources.py`
        # `_SOCCER_ESPN_PLAYER_LEAGUES`); MLS still is.
        audit["departed_filter"] = "single_season"
        return _finalize_player_rows(deduped, None)
    latest_frame, previous_frame = frames[-1], frames[-2]
    # A NEW SEASON'S FILE STARTS EMPTY AND FILLS UP. Filtering against a file
    # that is still being populated would delete most of the league on the
    # first build of a season -- and the failure would look exactly like this
    # fix working. So refuse to treat the newest file as "the current squad"
    # until enough season has actually been played, and say so rather than
    # silently skipping.
    #
    # TWO CONDITIONS, TRIPPING ON EITHER, because they detect different
    # failures and only one of them was disarmed:
    #
    #   MINUTES -- "barely any of the season has been played". This is the test
    #     `3355d621` silently broke. It lowered the ingestion floor from 180
    #     minutes to 1 and shrinks thin rates toward a prior instead of dropping
    #     the player, so the same early-season fixtures that produced 100 rows
    #     now produce ~364 -- sailing over the 220-row floor that a 440-row
    #     previous season implies, in roughly matchweek 3. Row count stopped
    #     measuring season progress. Minutes did not.
    #
    #   ROWS -- "this file is missing players it should have": a truncated
    #     write, a partial fetch, a scrape that half-failed. Minutes says
    #     NOTHING about this; one complete-looking 900-minute row satisfies it
    #     while nine players are missing. So the row test is kept, not replaced.
    #
    # The failure direction is safe either way: refusing means departed players
    # linger for one build, while a wrong pass deletes most of a league.
    #
    # MINUTES ARE NOW JUDGED PER CLUB (`_clubs_ready`). The league-wide
    # `too_early` below is still computed and reported, but it no longer
    # refuses by itself: it kept every prior-season player in four of the big
    # five through mid-September 2026. A club trims only once ITS OWN rows show
    # two full matches and a starting XI. `too_few` still refuses league-wide,
    # because a truncated write is a property of the file, not of a club.
    latest_minutes = _busiest_player_minutes(latest_frame)
    too_early = latest_minutes < _MIN_LATEST_SEASON_MINUTES
    too_few = len(latest_frame) < 0.5 * max(len(previous_frame), 1)
    ready_clubs, seen_clubs = _clubs_ready(latest_frame)
    audit.update(
        {
            "latest_file_rows": int(len(latest_frame)),
            "previous_file_rows": int(len(previous_frame)),
            "latest_max_minutes": round(float(latest_minutes), 1),
            "clubs_ready": len(ready_clubs),
            "clubs_seen": len(seen_clubs),
        }
    )
    if too_few or not ready_clubs:
        audit["departed_filter"] = "refused_too_few" if too_few else "refused_no_club_ready"
        print(
            f"[build_soccer_artifacts] SOCCER_LATEST_SEASON_FILE_THIN league={league} "
            f"latest={len(latest_frame)} previous={len(previous_frame)} "
            f"latest_max_minutes={latest_minutes:.0f} "
            f"floor={_MIN_LATEST_SEASON_MINUTES:.0f} "
            # WHICH condition tripped, because they mean different things and
            # call for different responses: too_early resolves itself as the
            # season proceeds, too_few means a file failed to write and will
            # not resolve on its own.
            f"too_early={too_early} too_few={too_few} "
            f"clubs_ready={len(ready_clubs)}/{len(seen_clubs)} "
            "(NOT filtering departed players this build, because a "
            "partially-populated file cannot define the current squad)",
            flush=True,
        )
        return _finalize_player_rows(deduped, latest_frame)
    before = len(deduped)
    deduped = _drop_departed_players(
        league,
        deduped,
        latest_frame,
        _current_roster_names(league, source_root),
        ready_clubs=ready_clubs,
    )
    audit["departed_filter"] = "per_club"
    audit["dropped"] = int(before - len(deduped))
    return _finalize_player_rows(deduped, latest_frame)


#: Same switch as `refresh_odds_sources._soccer_current_history_step`: the gate only matters once current-season
#: history is on disk, and it must never be off while that is on. Absent is OFF.
_CURRENT_HISTORY_ENV = "SYNDICATE_SOCCER_CURRENT_HISTORY"
#: A team rated from fewer rows than this keeps PROMOTED_TEAM_RATING.
_FEW_MATCH_GATE = 10


def _gate_few_match(ratings: dict[str, dict[str, float]], team_names: list[str], league: str | None = None) -> list[str]:
    """A fixture team rated from 1..9 rows gets PROMOTED_TEAM_RATING instead of that rating.

    MEASURED 2026-10-07 (lane `soccer-team-history-current-season`, findings 2026-10-06): with current-season
    history on, a promoted club a few matches in is otherwise rated from those few rows (`compute_team_ratings`
    applies no shrinkage). On n 461 leak-free matches (2025-08..2026-09, nine leagues), rating such sides raw was
    WORSE on 1X2 Brier than this default by +0.0166 [+0.0015, +0.0321]; shrinking toward the default was no
    better than it (+0.0014 [-0.0091, +0.0109]). OFF unless `SYNDICATE_SOCCER_CURRENT_HISTORY` is on. Returns
    the rating keys it replaced; their `matches` count is kept so the artifact still shows how thin they were.

    SKIPPED for a RATING V2 league: V2's shrinkage `n / (n + 5)` toward the fitted prior replaces this hard switch
    (stage 1: C_gate +0.0007 worse than shrinkage at n0 = 5), and gating would overwrite the shrunk rating."""
    if league is not None and _rating_v2(league) is not None:
        return []
    if str(os.environ.get(_CURRENT_HISTORY_ENV) or "").strip().lower() not in {"1", "true", "on", "yes"}:
        return []
    gated: list[str] = []
    for team in team_names:
        key = match_team_name(team, list(ratings))
        if key is None or key in gated:
            continue
        n = float(ratings[key].get("matches", 0.0) or 0.0)
        if 0 < n < _FEW_MATCH_GATE:
            ratings[key] = {**PROMOTED_TEAM_RATING, "matches": n}
            gated.append(key)
    return gated


def _fill_promoted(ratings: dict[str, dict[str, float]], team_names: list[str], league: str | None = None) -> list[str]:
    """A fixture team with NO rating row gets the promoted-club prior: RATING V2's fitted per-league prior when V2
    applies to `league`, else the flat PROMOTED_TEAM_RATING."""
    v2 = _rating_v2(league) if league is not None else None
    fill = (dict(PROMOTED_TEAM_RATING) if v2 is None else
            {"attack_rating": rating_from_raw(v2.promoted_prior[0]), "defense_rating": rating_from_raw(v2.promoted_prior[1]),
             "matches": 0.0, "rating_model": v2.label})
    filled: list[str] = []
    for team in team_names:
        if match_team_name(team, list(ratings)) is None:
            ratings[team] = dict(fill)
            filled.append(team)
    return filled


def _fetch_fixtures(league: str, iso_date: str) -> list[dict[str, Any]]:
    compact = iso_date.replace("-", "")
    # THE BARE DATE, NOT A ONE-DAY RANGE. Measured 2026-09-16 03:51Z: ESPN returns
    # 400 to every `dates=` range, including ranges it answered 200 the day before,
    # while the bare `YYYYMMDD` returns 200. The range form therefore bought a
    # guaranteed 400 plus a retry on every build, for a request the fallback then
    # issued in this exact shape anyway (lane `soccer-espn-window-validation`).
    window = compact
    events = fetch_events(league, date_windows=[window], statuses={"pre", "in", "post"})
    fixtures: list[dict[str, Any]] = []
    for event in events:
        home = str(event.get("home_team") or "").strip()
        away = str(event.get("away_team") or "").strip()
        if not home or not away:
            continue
        fixtures.append(
            {
                "event_id": str(event.get("event_id") or ""),
                "home_team": home,
                "away_team": away,
                "kickoff": event.get("date"),
                "status_state": event.get("status_state"),
                "home_score": event.get("home_score"),
                "away_score": event.get("away_score"),
            }
        )
    return fixtures


def _soccer_anchor_weight() -> float:
    """Blend weight toward the market-implied rating shift. 0.0 = OFF.

    A WEIGHT rather than a boolean because that is the tunable the plan asks
    for ("choose `market_anchoring`'s weight"), and because 0.0 is a real
    setting rather than a special case -- `anchor_team_ratings` at weight 0
    returns the history ratings unchanged, so OFF and ON differ only in this
    number and the off!=on test is meaningful.

    DEFAULT IS 0.0 AND STAYS THERE. Anchoring is a MECHANISM added to a
    calibrated engine, and `model_engine_standard.md` §4.4 requires re-fitting
    the rates that were absorbing its absence -- this repo has a MEASURED
    negative interaction in 4 of 4 markets from skipping that step. Wiring it
    reachable and turning it on are two different decisions.
    """
    raw_value = str(os.environ.get("SYNDICATE_SOCCER_MARKET_ANCHOR_WEIGHT") or "").strip()
    try:
        value = float(raw_value or 0.0)
    except ValueError:
        value = 0.0
    return max(0.0, min(1.0, value))


def _apply_market_anchor(
    league: str,
    source_root: Path,
    fixtures: list[dict[str, Any]],
    ratings: dict[str, dict[str, float]],
    *,
    simulations: int | None = None,
) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
    """Attach market odds to fixtures and, if the weight is > 0, anchor ratings.

    Returns `(ratings, audit)`. **THE AUDIT IS PUBLISHED INTO THE ARTIFACT, and
    that is the only reason this mechanism is observable at all.**

    WHY A RETURNED AUDIT AND NOT THE PRINTS BELOW. The prints are unreadable in
    production and always have been. `ops_refresh.py:1402` launches every
    refresh unit detached with `stdout=subprocess.DEVNULL`, and this module runs
    as that child. Measured 2026-09-02 over a window in which seven soccer units
    demonstrably ran and wrote artifacts: every token printed by THIS FILE
    returned 0 matches from the Render logs API -- including `player projections`,
    which prints on every success -- while the parent's `SOCCER_UNIT_LAUNCHED`
    returned 5. The search works; the child's output simply never arrives.

    So the `[soccer_anchor]` lines are kept (they are readable when the script is
    run by hand, which is how it is developed) but they are NOT the instrument.
    The artifact field is.

    THE ODDS ARE ATTACHED AND COUNTED EVEN WHEN ANCHORING IS OFF, and `state`
    carries WHICH of the five outcomes happened. The feed's health and the
    mechanism's arming are separate questions, and collapsing them is how
    `#626`(h) hid: with one silent switch, "no odds" and "anchoring disabled"
    produce the same nothing. A single boolean, or a bare count, would rebuild
    that ambiguity in a new place -- so `state` is a named value and every
    branch below sets exactly one.
    """
    odds_path = source_root / league / "api" / "odds" / "game_odds_current.csv"
    weight = _soccer_anchor_weight()
    audit: dict[str, Any] = {
        "state": None,
        "weight": weight,
        "odds_path": str(odds_path),
        "fixtures": len(fixtures),
    }

    if not odds_path.is_file():
        print(
            f"[soccer_anchor] ODDS_ABSENT league={league} path={odds_path} "
            f"weight={weight} -- fixtures carry no market_odds, anchoring cannot run",
            flush=True,
        )
        audit["state"] = "odds_absent"
        return ratings, audit

    try:
        with odds_path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except Exception as exc:
        print(f"[soccer_anchor] ODDS_UNREADABLE league={league} error={type(exc).__name__}: {exc}", flush=True)
        audit["state"] = "odds_unreadable"
        audit["error"] = f"{type(exc).__name__}: {exc}"
        return ratings, audit

    priced = home_win_probability_by_event(rows)
    attach = attach_market_odds(fixtures, priced)

    # ABOVE THE `weight <= 0.0` EARLY RETURN, DELIBERATELY.
    #
    # That return is the state production is actually in (anchor weight 0.0), so
    # anything placed after it never runs on the worker -- it would be a feature
    # that is present, tested, and unreachable, which is the failure mode this
    # whole change is about. The sim engine's market prior has NOTHING to do
    # with the anchor's arming, so it must not inherit the anchor's switch.
    #
    # `totals` and `spreads` rows were parsed out of this very CSV and dropped:
    # 1,450 and 812 rows respectively across the ten leagues on 2026-09-07,
    # against 3,783 h2h. `_market_prior_index` read the resulting empty dict and
    # returned a CONSTANT 0.5 for every fixture ever simulated.
    # BEHIND A FLAG, DEFAULT OFF -- and the reason is a measurement, not caution.
    #
    # Sized 2026-09-07 over all ten leagues' live boards, n=181 priced events:
    # unfed, `_market_prior_index` returns 0.5 for EVERY fixture; fed, it runs
    # min 0.133 / median 0.633 / max 1.000, sd 0.201. So the median moves the
    # term UP, from 0.5*0.02 to ~0.633*0.02 -- this is not added variance around
    # the old value, it is a SYSTEMATIC SHIFT into an engine whose rates were
    # calibrated with the term pinned. That is the mechanism-vs-estimator hazard
    # in CLAUDE.md verbatim: the rates that were absorbing the constant have to
    # be re-fit, or the shift lands as bias. It also saturates -- a 3.0 total
    # with a -1.5 spread already exceeds the 1.0 clamp.
    #
    # Effect if armed: shot_generation_probability moves by mean 0.0044, max
    # 0.0100 (weight 0.02 at `possession_priors.py:347`).
    #
    # ON REQUIRES A BACKTEST, per the 2026-09-07 user decision that approved
    # feeding these inputs: graded soccer sim output with the flag off vs on over
    # dates with retained `odds_history`, not a slate average. Until that exists
    # this stays off and the attach is a REACHABILITY fixture -- the wiring is
    # live, tested, and one env var from being armed.
    market_prior_on = str(os.environ.get("SYNDICATE_SOCCER_MARKET_PRIOR") or "").strip().lower() in ("1", "on", "true")
    if market_prior_on:
        mfeat = attach_market_features(fixtures, market_lines_by_event(rows))
    else:
        # Still COUNT what would have been attached. A bare "disabled" line makes
        # "flag off" and "feed broken" the same nothing, which is the ambiguity
        # `#626`(h) and the anchor's own `state` field exist to prevent.
        mfeat = attach_market_features([dict(f) for f in fixtures], market_lines_by_event(rows))
    audit["market_features"] = dict(mfeat, armed=market_prior_on)
    print(
        f"[soccer_market_prior] MARKET_FEATURES league={league} armed={market_prior_on} "
        f"fixtures={mfeat['fixtures']} attached={mfeat['attached']} "
        f"with_total={mfeat['with_total']} with_spread={mfeat['with_spread']} "
        f"skipped={mfeat['skipped']} priced_events={mfeat['priced_events']}"
        + ("" if market_prior_on else " -- COUNTED ONLY, fixtures unchanged (SYNDICATE_SOCCER_MARKET_PRIOR unset)"),
        flush=True,
    )
    audit.update(
        {
            "attached": attach["attached"],
            "skipped": attach["skipped"],
            "priced_events": attach["priced_events"],
            "by_stage": attach.get("by_stage"),
            "skipped_reasons": attach.get("skipped_reasons"),
            "skipped_examples": attach.get("skipped_examples"),
        }
    )
    print(
        f"[soccer_anchor] ODDS_ATTACHED league={league} weight={weight} "
        f"fixtures={attach['fixtures']} attached={attach['attached']} "
        f"skipped={attach['skipped']} priced_events={attach['priced_events']} "
        f"examples={attach['skipped_examples']}",
        flush=True,
    )
    if weight <= 0.0:
        # Reachable and instrumented, deliberately not armed. This is the state
        # production is actually in, so it is the one the field must report
        # correctly -- `disabled` with a live attach count is a WORKING FEED
        # plus a DISARMED mechanism, and reads differently from `odds_absent`.
        audit["state"] = "disabled"
        return ratings, audit
    if attach["attached"] == 0:
        print(f"[soccer_anchor] ANCHOR_SKIPPED league={league} reason=no_priced_fixtures", flush=True)
        audit["state"] = "no_priced_fixtures"
        return ratings, audit

    started = time.perf_counter()
    reach: dict[str, Any] = {}
    # `simulations` is a TEST SEAM and is omitted entirely when None, so the
    # production call is byte-identical to what it was -- passing the library
    # default explicitly would silently pin a number that belongs to the
    # library, and the two would drift apart the first time it changed there.
    # A solve costs 5 x simulations full match sims; at the default that is
    # ~100 s per fixture, which is not a unit-test budget.
    solver_kwargs: dict[str, Any] = {} if simulations is None else {"simulations": simulations}
    anchored = anchor_ratings_to_market(ratings, fixtures, weight=weight, audit=reach, **solver_kwargs)
    changed = sum(1 for team, rating in anchored.items() if ratings.get(team) != rating)
    elapsed = time.perf_counter() - started
    # `teams_changed` CANNOT answer whether the anchor reached the sim: before the
    # 2026-09-02 name-join fix it counted spurious keys -- written under the ESPN
    # fixture name, which `loaders._rating_for` never reads -- as successes, and
    # read `2 of 25` while 0 teams changed for the simulation. `teams_resolved` /
    # `teams_unresolved` come from the resolver itself and are the honest pair.
    audit.update(
        {
            "state": "anchored",
            "teams_changed": changed,
            "teams_total": len(anchored),
            "teams_resolved": reach.get("teams_resolved"),
            "teams_unresolved": reach.get("teams_unresolved"),
            "unresolved_examples": reach.get("unresolved_examples"),
            "fixtures_priced": reach.get("fixtures_priced"),
            "elapsed_s": round(elapsed, 2),
        }
    )
    print(
        f"[soccer_anchor] ANCHORED league={league} weight={weight} "
        f"teams_changed={changed} of {len(anchored)} "
        f"teams_resolved={reach.get('teams_resolved')} "
        f"teams_unresolved={reach.get('teams_unresolved')} "
        f"elapsed_s={elapsed:.1f}",
        flush=True,
    )
    return anchored, audit


def _attach_confirmed_starters(league: str, iso_date: str, fixtures: list[dict[str, Any]], player_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Opt-in preprocessing step, same pattern as market anchoring: if ESPN
    has a confirmed lineup posted for a fixture (typically within ~an hour
    of kickoff), props allocate off the real starting XI instead of
    season-long usage rates -- proven to measurably improve prop accuracy
    (Phase 7/8 backtests, 5-15% MAE reduction depending on league).
    Fixtures with no confirmed lineup yet come back unchanged; this never
    blocks or degrades the pipeline when nothing is posted."""
    if not player_rows:
        return fixtures
    player_rows_by_team: dict[str, list[dict[str, Any]]] = {}
    for row in player_rows:
        team = str(row.get("team") or "").strip()
        if team:
            player_rows_by_team.setdefault(team, []).append(row)
    if not player_rows_by_team:
        return fixtures
    compact = iso_date.replace("-", "")
    # Bare date, same reason as `_fetch_fixtures`: every range 400s as of 2026-09-16.
    window = compact
    try:
        updated = attach_confirmed_starters(
            fixtures,
            league=league,
            player_rows_by_team=player_rows_by_team,
            date_windows=[window],
        )
    except Exception as error:
        print(f"attach_confirmed_starters failed for {league} {iso_date}, falling back to season-only allocation: {error}")
        return fixtures
    # ALWAYS REPORT, INCLUDING ZERO. This printed only inside `if confirmed:`,
    # so the outcome that actually needs investigating -- no fixture got a
    # lineup -- produced no line at all. Measured 2026-08-21: three of four
    # fixtures had 22 ESPN starters posted and none reached the sim, and the
    # silence made it look like a publication-timing miss for hours. A zero
    # that cannot be seen is indistinguishable from a step that never ran.
    #
    # Counted PER SIDE, because the gate is now per side: a fixture can be
    # home-confirmed and away-unconfirmed, and "1/1 fixtures" would hide that.
    home_confirmed = sum(1 for fixture in updated if fixture.get("home_starter_ids"))
    away_confirmed = sum(1 for fixture in updated if fixture.get("away_starter_ids"))
    sides = 2 * len(updated)
    print(
        f"[build_soccer_artifacts] SOCCER_CONFIRMED_LINEUPS league={league} date={iso_date} "
        f"sides_confirmed={home_confirmed + away_confirmed}/{sides} "
        f"home={home_confirmed}/{len(updated)} away={away_confirmed}/{len(updated)}",
        flush=True,
    )
    return updated


_SQUAD_EVIDENCE = ("current", "prior_only", "single_season")


def _empty_squad_side() -> dict[str, int]:
    return {"listed": 0, **{key: 0 for key in _SQUAD_EVIDENCE}}


def _squad_audit(player_outputs: list[dict[str, Any]], player_rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, int]]]:
    """Per match, per side: how many players were listed, and on what evidence.

    PUBLISHED SO A STALE SQUAD CAN BE SEEN AND GATED without rerunning an audit.
    The 2026-09-15 season audit had to join box scores offline to learn that
    whole sides were published with ZERO players (36% of championship shots)
    and that listed squads were last season's. `listed == 0` is the empty side;
    `prior_only / listed` is how much of a list rests on last season alone.
    """
    evidence = {
        str(row.get("player_id")): row.get("season_evidence")
        for row in player_rows
        if str(row.get("player_id") or "").strip()
    }
    out: dict[str, dict[str, dict[str, int]]] = {}
    for row in player_outputs:
        side = row.get("side")
        if side not in ("home", "away"):
            continue
        match = out.setdefault(str(row.get("match_id")), {"home": _empty_squad_side(), "away": _empty_squad_side()})
        match[side]["listed"] += 1
        tag = evidence.get(str(row.get("player_id")))
        if tag in _SQUAD_EVIDENCE:
            match[side][tag] += 1
    return out


def _top_props_for_match(player_outputs: list[dict[str, Any]], match_id: str, *, limit: int = 8) -> list[dict[str, Any]]:
    rows = [row for row in player_outputs if row.get("match_id") == match_id]
    rows.sort(key=lambda row: row.get("anytime_scorer_probability") or 0.0, reverse=True)
    return [
        {
            "player_id": row.get("player_id"),
            "player_name": row.get("player_name"),
            "team": row.get("team"),
            "side": row.get("side"),
            "position": row.get("position"),
            "anytime_scorer_probability": row.get("anytime_scorer_probability"),
            "expected_shots": row.get("expected_shots"),
            "expected_shots_on_target": row.get("expected_shots_on_target"),
            "expected_minutes_share": row.get("expected_minutes_share"),
        }
        for row in rows[:limit]
    ]


def _empty_overwrite_refusal(league: str, iso_date: str, rec_path: Path) -> str | None:
    """Why an EMPTY payload must not replace `rec_path`, or None when it may.

    ESPN answering a date with nothing is not proof the date is empty (lane
    `soccer-recs-empty-overwrite`, 2026-10-03). A failed request already raises
    before any write (`espn_lineups._scoreboard_payloads`), so what reaches this
    branch is a 200 with no in-window pre/in/post event, and that has three causes:

      * a postponement -- the date really is empty, and overwriting is RIGHT;
      * a unit asking the wrong day -- measured: mls 10-02/10-07 were written empty
        while ESPN filed those kickoffs under the previous local day (`e26ba342`);
      * a stale or off-window 200, which `fetch_events` filters to nothing.

    Only the schedule tells the first from the other two. So a file that holds
    matches is kept while the schedule still lists a played-or-upcoming fixture
    on this Central slate date. An unreadable schedule also keeps it: unknown
    must not take the destructive branch. Nothing to protect (no file, an
    unreadable one, or one already empty) is not a refusal.
    """
    try:
        existing = json.loads(rec_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    held = len(existing.get("matches") or []) if isinstance(existing, dict) else 0
    if held <= 0:
        return None
    from syndicate.features.soccer.ingestion.espn_lineups import record_is_unplayed
    from syndicate.features.soccer.sources import fixture_slate_date
    from syndicate.features.soccer.sources import schedule_payload

    try:
        schedule = schedule_payload(league, default_season(league)) or {}
        matches = schedule.get("matches") if isinstance(schedule, dict) else None
    except Exception as exc:
        return f"reason=schedule_unreadable error={type(exc).__name__} existing_matches={held}"
    if not isinstance(matches, list) or not matches:
        return f"reason=schedule_unreadable error=no_matches existing_matches={held}"
    live = [
        match
        for match in matches
        if isinstance(match, dict) and fixture_slate_date(match) == iso_date and not record_is_unplayed(match)
    ]
    if live:
        return f"reason=schedule_lists_fixtures scheduled={len(live)} existing_matches={held}"
    return None


def build_artifacts(league: str, iso_date: str, *, source_root: Path, out_root: Path, simulations: int) -> dict[str, Any]:
    if league not in LEAGUE_ESPN_SLUGS:
        raise SystemExit(f"unknown league {league!r}; choices: {sorted(LEAGUE_ESPN_SLUGS)}")
    # Registered for fixtures/odds only (the UEFA cups): every rating here is fit per
    # domestic league, so a build would rate each club at a silent league average.
    from syndicate.features.soccer.sources import league_has_sim

    if not league_has_sim(league):
        raise SystemExit(f"{league!r} has no model (soccer.sources.UEFA_COMPETITIONS); refusing to simulate it")

    fixtures_raw = _fetch_fixtures(league, iso_date)
    api_root = _api_root(league, out_root)
    rec_path = api_root / "recommendations" / f"recommendations_{iso_date}.json"

    if not fixtures_raw:
        refusal = _empty_overwrite_refusal(league, iso_date, rec_path)
        if refusal is not None:
            print(
                f"[soccer_artifacts] SOCCER_RECS_EMPTY_OVERWRITE_REFUSED league={league} date={iso_date} "
                f"{refusal} path={rec_path}",
                flush=True,
            )
            return json.loads(rec_path.read_text(encoding="utf-8"))
        # `anchor` is present on EVERY payload, including this one. A reader that
        # has to distinguish "key absent" from "state absent" has been handed the
        # same ambiguity the field exists to remove.
        payload = {"league": league, "date": iso_date, "generated_at": pd.Timestamp.now("UTC").isoformat(), "matches": [], "player_props": [],
                   "anchor": {"state": "no_fixtures", "weight": _soccer_anchor_weight(), "fixtures": 0}}
        rec_path.parent.mkdir(parents=True, exist_ok=True)
        rec_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        _update_date_index(api_root, iso_date)
        print(f"no ESPN fixtures found for {league} on {iso_date}; wrote empty artifact")
        return payload

    ratings = _load_team_ratings(league, source_root, iso_date)
    team_names = [fixture["home_team"] for fixture in fixtures_raw] + [fixture["away_team"] for fixture in fixtures_raw]
    promoted = _fill_promoted(ratings, team_names, league)
    few_match_gated = _gate_few_match(ratings, team_names, league)
    player_rows = _load_player_rows(league, source_root)

    fixtures = [
        {
            "match_id": fixture["event_id"] or f"{league}_{iso_date}_{fixture['home_team']}_{fixture['away_team']}".replace(" ", "_"),
            "home_team": fixture["home_team"],
            "away_team": fixture["away_team"],
        }
        for fixture in fixtures_raw
    ]
    fixtures = _attach_confirmed_starters(league, iso_date, fixtures, player_rows)
    # The ratings the LIVE poller simulates from (it never applies the pregame anchor), kept for the live
    # side anchor below; `_apply_market_anchor` returns a new dict, so this one is not mutated by it.
    history_ratings = ratings
    ratings, anchor_audit = _apply_market_anchor(league, source_root, fixtures, ratings)
    simulation_input = build_soccer_simulation_input(
        league=league,
        date=iso_date,
        fixtures=fixtures,
        ratings=ratings,
        player_rows=player_rows,
        simulations=simulations,
    )
    adapter = build_soccer_simulation_adapter(league)
    output = adapter.simulate_props(simulation_input)
    match_outputs = list(output.match_outputs)
    player_outputs = list(output.player_outputs)
    print(f"simulated {len(match_outputs)} {league} matches, {len(player_outputs)} player projections for {iso_date}")
    squad_audit_by_match = _squad_audit(player_outputs, player_rows)

    fixture_meta_by_id = {fixture["event_id"] or fixtures[i]["match_id"]: fixture for i, fixture in enumerate(fixtures_raw)}
    matches: list[dict[str, Any]] = []
    for match_output in match_outputs:
        match_id = match_output["match_id"]
        meta = fixture_meta_by_id.get(match_id, {})
        matches.append(
            {
                **match_output,
                "event_id": meta.get("event_id") or match_id,
                "kickoff": meta.get("kickoff"),
                "status_state": meta.get("status_state") or "pre",
                "live_home_score": meta.get("home_score"),
                "live_away_score": meta.get("away_score"),
                "top_props": _top_props_for_match(player_outputs, match_id),
                "squad_audit": squad_audit_by_match.get(str(match_id))
                or {"home": _empty_squad_side(), "away": _empty_squad_side()},
            }
        )

    # THE PUBLISHED CORNERS COME FROM THE CORNERS ESTIMATOR, not the possession sim
    # (lane `soccer-corners-model-rebuild`, H27). The sim's own values stay beside
    # them on each match; see `features/corners_estimator.py` for why and how.
    corners_audit = _apply_corners_estimator(league, source_root, iso_date, matches)
    # Lane soccer-live-side-anchor: absent switch = nothing solved, no key published.
    side_anchor_audit = (
        live_side_anchor.attach_side_anchors(matches, fixtures, history_ratings, profile=get_league_profile(league))
        if live_side_anchor.enabled() else None
    )

    payload = {
        "league": league,
        "date": iso_date,
        "generated_at": pd.Timestamp.now("UTC").isoformat(),
        "simulations": simulations,
        # Published for the same reason as `anchor`: the builder's stdout is discarded.
        "corners_estimator": corners_audit,
        "promoted_prior_teams": promoted,
        # Present only when the few-match gate replaced a rating (flag on), so flag-off payloads are unchanged.
        **({"few_match_prior_teams": few_match_gated} if few_match_gated else {}),
        # PUBLISHED BECAUSE THE LOGS CANNOT BE READ. See `_apply_market_anchor`.
        "anchor": anchor_audit,
        **({"live_side_anchor": side_anchor_audit} if side_anchor_audit is not None else {}),
        # Same reason: which player files were read, whether the departed filter
        # ran, and how many clubs' current-season rows were ready.
        "player_substrate": dict(_PLAYER_LOAD_AUDIT),
        "matches": matches,
        "player_props": [
            {
                "player_id": row.get("player_id"),
                "player_name": row.get("player_name"),
                "team": row.get("team"),
                "side": row.get("side"),
                "position": row.get("position"),
                "match_id": row.get("match_id"),
                "anytime_scorer_probability": row.get("anytime_scorer_probability"),
                "anytime_scorer_probability_if_playing": row.get("anytime_scorer_probability_if_playing"),
                "expected_shots": row.get("expected_shots"),
                "expected_shots_if_playing": row.get("expected_shots_if_playing"),
                "expected_shots_on_target": row.get("expected_shots_on_target"),
                "expected_shots_on_target_if_playing": row.get("expected_shots_on_target_if_playing"),
                "expected_minutes_share": row.get("expected_minutes_share"),
                # THE PER-LINE PROBABILITIES THE SIM ALREADY COMPUTES.
                #
                # This allowlist is hand-written, and everything absent from it
                # was silently discarded -- including three probability dicts
                # the player-prop model produces on every build. The board was
                # therefore pricing `player_shots` and `player_shots_on_target`
                # from a MEAN (`expected_shots`), which cannot answer "over
                # 2.5?" and so can only ever carry `edge_vs_line` in shot units,
                # never a probability edge. Meanwhile `shots_over_probabilities`
                # sat in the same object, dropped one line later.
                #
                # `player_assists` is worse: it is a LIVE market on the board
                # (74 rows measured 2026-08-21) with no projection at all,
                # because `expected_assists` never reached the artifact either.
                "shots_over_probabilities": row.get("shots_over_probabilities") or {},
                "shots_on_target_over_probabilities": row.get("shots_on_target_over_probabilities") or {},
                "assists_over_probabilities": row.get("assists_over_probabilities") or {},
                "expected_assists": row.get("expected_assists"),
                "expected_assists_if_playing": row.get("expected_assists_if_playing"),
                "expected_goals": row.get("expected_goals"),
                # Modelled and captured by no market YET -- carried so the
                # market can be priced the day it is captured, rather than
                # needing a rebuild first.
                "goal_or_assist_probability": row.get("goal_or_assist_probability"),
                "two_or_more_scorer_probability": row.get("two_or_more_scorer_probability"),
                # H38 provenance (lane soccer-shots-allocation-blend): present ONLY when the own-rate blend
                # produced this row's shot/SOT ladder, so a flag-off artifact is byte-identical to before.
                **({"own_rate_blend": row["own_rate_blend"]} if row.get("own_rate_blend") else {}),
                # The allocation inputs this row was built from (lane soccer-goal-allocation, 2026-10-07): makes the
                # build gradable as-of. Present only when the sim supplied them, so other payloads are unchanged.
                **({"usage_inputs": row["usage_inputs"]} if row.get("usage_inputs") else {}),
            }
            for row in player_outputs
        ],
    }
    rec_path.parent.mkdir(parents=True, exist_ok=True)
    rec_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _update_date_index(api_root, iso_date)
    print(f"wrote {rec_path}")
    # AFTER the artifact is written, and unable to fail it: the freeze is an
    # evaluation record, and no evaluation record is worth a missing board.
    try:
        counts = freeze_prekickoff(rec_path.parent, iso_date, payload)
        print(
            f"SOCCER_PREKICKOFF_FREEZE league={league} date={iso_date} "
            + " ".join(f"{key}={value}" for key, value in counts.items()),
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"SOCCER_PREKICKOFF_FREEZE_FAILED league={league} date={iso_date} error={type(exc).__name__}: {exc}", flush=True)
    return payload


def _apply_corners_estimator(league: str, source_root: Path, iso_date: str, matches: list[dict[str, Any]]) -> dict[str, Any]:
    """The estimator never costs the board: a failure leaves the sim's corners and says so."""
    try:
        return apply_corners_estimator(league, source_root, iso_date, matches)
    except Exception as exc:  # noqa: BLE001
        return {"basis": CORNERS_BASIS, "state": f"failed:{type(exc).__name__}", "error": str(exc)[:300]}


# ---------------------------------------------------------------------------
# PRE-KICKOFF FREEZE
# ---------------------------------------------------------------------------
#
# WHY. `recommendations_{date}.json` is ONE file per league-date, rewritten on
# every build as its matches go pre -> in -> post, so after kickoff nothing
# production holds says what the model published beforehand. Read 2026-09-17
# 01:21:48Z over 09-13..09-16: 43 of 43 matches sat in an artifact generated
# AFTER their kickoff. Every forward test that needs "the model before the
# game" -- H24 (todo #665) and the soccer watch-list (#664 item 10) -- had a
# qualifying population of zero, and a props grade on a post-match rebuild
# would read a squad that already knows who played.
#
# THE RULE. A match's entry is (re)written only by a build generated BEFORE
# its kickoff while its state is still `pre`; once a build runs at or after
# kickoff, the entry is never touched again. So each entry is the LAST
# pre-kickoff output. A match with no kickoff is never frozen: nothing could
# prove its entry pre-dates the game.
#
# ONE FILE PER SERVICE. live-odds-worker and refresh-worker both build and
# publish soccer recommendations. One shared path would be a whole-file replace
# from two writers on web (#630). The service name goes in the file name, and
# a grader merges the services' files, taking each match's latest `frozen_at`
# that precedes the real kickoff.
#
# PUBLISHED WITHOUT A PUBLISHER CHANGE. The name matches the existing hot
# pattern `soccer_source/*/api/recommendations/recommendations_*.json`, and
# `sweep_changed_hot_artifacts` globs hot patterns. No production code lists
# this directory (2026-09-17), so the extra name cannot be read as a date.

PREKICKOFF_FREEZE_SCHEMA = "soccer_prekickoff_freeze_v1"


def _prekickoff_service_tag() -> str:
    raw = str(service_marker("SYNDICATE_SERVICE_NAME") or "").strip().lower()
    tag = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in raw).strip("-")
    return tag or "local"


def prekickoff_freeze_path(rec_dir: Path, iso_date: str, service: str | None = None) -> Path:
    return rec_dir / f"recommendations_prekickoff_{iso_date}.{service or _prekickoff_service_tag()}.json"


def _utc_timestamp(value: Any) -> pd.Timestamp | None:
    if value in (None, ""):
        return None
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(stamp):
        return None
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def freeze_prekickoff(rec_dir: Path, iso_date: str, payload: dict[str, Any], *, service: str | None = None) -> dict[str, int]:
    """Fold one build's matches into the pre-kickoff freeze. Returns this build's counts."""
    service = service or _prekickoff_service_tag()
    path = prekickoff_freeze_path(rec_dir, iso_date, service)
    existing: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 -- a corrupt freeze restarts; it must not stop the build
            loaded = None
        if isinstance(loaded, dict) and isinstance(loaded.get("matches"), dict):
            existing = loaded["matches"]

    generated_at = _utc_timestamp(payload.get("generated_at"))
    props_by_match: dict[str, list[dict[str, Any]]] = {}
    for row in payload.get("player_props") or []:
        props_by_match.setdefault(str(row.get("match_id")), []).append(row)

    frozen = dict(existing)
    counts = {"frozen_this_build": 0, "kept_after_kickoff": 0, "started_unfrozen": 0, "not_pre": 0, "no_kickoff": 0}
    for match in payload.get("matches") or []:
        match_id = str(match.get("match_id") or "")
        if not match_id:
            continue
        kickoff = _utc_timestamp(match.get("kickoff"))
        if kickoff is None or generated_at is None:
            counts["no_kickoff"] += 1
            continue
        if generated_at >= kickoff:
            counts["kept_after_kickoff" if match_id in existing else "started_unfrozen"] += 1
            continue
        if str(match.get("status_state") or "pre") != "pre":
            counts["not_pre"] += 1
            continue
        frozen[match_id] = {
            "frozen_at": generated_at.isoformat(),
            "kickoff": kickoff.isoformat(),
            "match": match,
            "player_props": props_by_match.get(match_id, []),
        }
        counts["frozen_this_build"] += 1

    body = {
        "schema": PREKICKOFF_FREEZE_SCHEMA,
        "league": payload.get("league"),
        "date": iso_date,
        "service": service,
        "updated_at": generated_at.isoformat() if generated_at is not None else None,
        "rule": "an entry is the last build generated before its kickoff while status_state was pre; builds at or after kickoff never touch it",
        "last_build": counts,
        "matches": frozen,
    }
    # Built in full before any file is opened, then swapped in: a failure part
    # way through leaves the previous freeze intact, never an empty file. The
    # temp name carries the pid so two builds of one league-date on one service
    # cannot write the same temp file; the later replace wins, and a match that
    # build dropped is re-frozen by the next pre-kickoff build.
    text = json.dumps(body, indent=2)
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)
    return counts


def _update_date_index(api_root: Path, iso_date: str) -> None:
    index_path = api_root / "display_prediction_dates.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if index_path.exists():
        try:
            existing = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    dates = set(existing.get("dates") or [])
    dates.add(iso_date)
    sorted_dates = sorted(dates)
    index_path.write_text(json.dumps({"dates": sorted_dates, "latest": sorted_dates[-1]}, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", required=True, choices=sorted(LEAGUE_ESPN_SLUGS))
    parser.add_argument("--date", default=None, help="ISO date, default today")
    parser.add_argument("--week", type=int, default=None, help="Matchweek number (requires --season); loops build_artifacts over every date the schedule artifact lists for that week")
    parser.add_argument("--season", type=int, default=None)
    parser.add_argument("--horizon-days", type=int, default=None, help="With --week, only simulate dates within N days of --date/today. Omit for the whole week.")
    parser.add_argument("--simulations", type=int, default=_DEFAULT_SIMULATIONS)
    parser.add_argument("--source-root", default=str(REPO_ROOT / "data" / "soccer_source"))
    parser.add_argument("--out-root", default=str(REPO_ROOT / "data" / "soccer_source"))
    args = parser.parse_args()

    if args.week is not None:
        from syndicate.features.soccer.sources import default_season
        from syndicate.features.soccer.sources import week_date_list
        from syndicate.features.soccer.sources import week_dates_within_horizon

        season = args.season or default_season(args.league)
        week_dates = week_date_list(args.league, season, args.week)
        # TWO DIFFERENT EMPTIES, and conflating them is what cost two sessions.
        # No dates for the week AT ALL means the schedule artifact is missing or
        # unreadable -- a real error, and the one that silently killed nine
        # leagues' sims (see sources._api_read_path). Dates that exist but all
        # fall outside the horizon is normal and expected: a league whose next
        # fixture is three weeks out has nothing to simulate today.
        if not week_dates:
            raise SystemExit(
                f"no dates found for {args.league} week {args.week} season {season}; "
                f"run scripts/build_soccer_schedule.py --league {args.league} --season {season} first"
            )
        dates = week_dates_within_horizon(
            args.league,
            season,
            args.week,
            reference_date=args.date,
            horizon_days=args.horizon_days,
        )
        if not dates:
            print(
                f"{args.league} week {args.week} has {len(week_dates)} date(s) "
                f"({week_dates[0]}..{week_dates[-1]}), none within "
                f"{args.horizon_days} day(s) of {args.date or 'today'}; nothing to simulate",
                flush=True,
            )
            return 0
        for iso_date in dates:
            build_artifacts(
                args.league,
                iso_date,
                source_root=Path(args.source_root),
                out_root=Path(args.out_root),
                simulations=args.simulations,
            )
        return 0

    iso_date = args.date or date_cls.today().isoformat()
    build_artifacts(
        args.league,
        iso_date,
        source_root=Path(args.source_root),
        out_root=Path(args.out_root),
        simulations=args.simulations,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
