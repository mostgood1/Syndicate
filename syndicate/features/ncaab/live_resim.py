"""NCAAB LIVE RE-SIM: P1's native possession engine, resumed under NCAAB rules from P2's live state.

    load_player_priors(date)                 -> PlayerPriors | NcaabResimRefusal
    build_engine_inputs(date, home, away)    -> dict (engine kwargs) | NcaabResimRefusal
    resume_from_summary(summary)             -> (LiveGameState, GameState, ResumeFacts) | NcaabResimRefusal
    resim_live_game(inputs, game_state, ...) -> result dict | NcaabResimRefusal
    build_live_lens_snapshot(date)           -> the shared `gameLens` snapshot

Phase P4 of `docs/ai_context/basketball_live_native_plan.md` (lane `ncaab-native-live-tier`).
User decision 2026-10-12: P1's PLAYER-level engine, fed by a new NCAAB player-prior producer
(`scripts/build_ncaab_player_priors.py`). Template: `syndicate/features/nba/live_resim.py` (P3);
its name helpers are imported, not copied.

--------------------------------------------------------------------------
NOTHING HERE IMPORTS `vendor.`
--------------------------------------------------------------------------

WHERE THE INPUTS COME FROM, which is the one real difference from NBA. NBA resumes from the
kwargs its PREGAME sim persisted. NCAAB has no pregame sim, so the inputs are BUILT here from
two Syndicate tables, both dated and both read strictly before the game:

  * team prior   `ncaab/live_team_model.prior_for_game` (efficiency ratings): possessions and
                 the points targets.
  * player rows  `player_priors_<season>_asof_<date>.csv`: `_sim_min` (projected minutes scaled
                 to the league's 200 team-minutes), `starter_prob`, `pred_pts`, `_prior_<k>_pm`.

A team with fewer than MIN_ROTATION projected players refuses (`thin_rotation`); an unrated team
refuses by the team model's own token. Nothing is defaulted.

--------------------------------------------------------------------------
REFUSE RATHER THAN DEGRADE -- and NAME every refusal
--------------------------------------------------------------------------

A refusal publishes a `pregame_only` lane with NO probability (`#414`), which
`live_gameline_join.LIVE_LENS_SOURCES_BY_SPORT["ncaab"]` rejects by its stamp. The budget is a
refusal, not fewer sims (`simsRun` is what the join's precision gate trusts).

The served full-game MARGIN is market-anchored (user 2026-11-03): see "margin anchor" below.

--------------------------------------------------------------------------
THE SLATE IS BIGGER THAN NBA'S, so a tick ROTATES
--------------------------------------------------------------------------

An NCAAB night has 50-150 games live at once (169 events on the 2025-26 opener). One tick
cannot re-sim them all at player level, so each tick starts where the last one stopped
(`_ROTATION_CURSOR`), re-sims until the budget, and CARRIES FORWARD every other game's last
published lane unchanged -- its `liveStateAsOf` is the time it was computed, so the join's own
freshness gate judges it. A game never computed yet publishes `budget_exhausted`.

--------------------------------------------------------------------------
WHY THE BUDGET RAN OUT ON SMALL SLATES, AND THE TWO CHANGES (#762, lane ncaab-live-resim-capacity)
--------------------------------------------------------------------------

The draws are pure-Python CPU work and this loop is a THREAD in the live-odds-worker process, which runs about a
dozen other CPU-active threads under ONE interpreter lock. Fleet, 2026-11-07 22:25-22:35Z (per-thread
`/proc/<pid>/task/<tid>/stat`, 2 s samples): the process ran at 103% of a core; this thread got 12.1% of it, and
18.0% over its 22:27:40-22:31:40Z tick (43.2 CPU-s in 240 s wall), which re-simmed 1 of 15 games. The rest went
to the live-lens loop (17.2%), the NBA re-sim (13.6%), the WNCAAB re-sim (9.4%), the main loop and three others.
A game costs about 20 CPU-s at 200 sims, so at an 18% share it costs about 110 s of wall time. Offline the same
re-sim is x2.17 slower as one of two threads and x0.92 as one of two processes
(`scripts/ncaab_resim_contention_probe.py`).

  1. RE-SIM WORKERS (`SYNDICATE_COLLEGE_LIVE_RESIM_WORKERS`; the LOOP defaults to 2, user 2026-11-07 "Yes, load
     workers=2"; a direct `build_live_lens_snapshot` call defaults to 0 = the calling thread). With N > 0 each
     game's draws run in one of N child processes (`shared/live_resim_workers.py`), shared by the men's and women's
     threads, while this thread fetches, resumes and anchors the next games. Same inputs, same seed, same refusal
     on the deadline. A child that fails names it (`worker_errors`) and the rest of the tick runs here.
  2. THE CARRY IS BOUNDED (`SYNDICATE_COLLEGE_LIVE_RESIM_CARRY_BOUND` off|shadow|on, default shadow;
     `..._CARRY_MAX_AGE_SECONDS`, default 900 s, NBA's measured bound). A carried `live_resim` lane older than the
     bound (or with no state time) is refused as `budget_exhausted` under `on`; `shadow` carries it as before and
     counts it (`carry_expired`). Lanes reached 1,506 s on 11-07 and 5,750 s on 11-05 with no bound at all.

--------------------------------------------------------------------------
RUNS ON A WORKER. NEVER IN A REQUEST HANDLER. A DEDICATED THREAD, OFF BY DEFAULT.
--------------------------------------------------------------------------

`build_live_lens_snapshot` calls `refuse_if_compute_in_request_path`. Like NBA it is not a
`_LIVE_LENS_SPORTS` builder: tens of seconds per game would stall every other sport's lens. It
runs only when `SYNDICATE_NCAAB_LIVE_RESIM` is on (absent = off, checked, not assumed).

--------------------------------------------------------------------------
WOMEN'S COLLEGE BASKETBALL: `league="wncaab"` (lane wncaab-module, user 2026-11-03 "Build it")
--------------------------------------------------------------------------

The same tick, resumed from the women's live state: four 10:00 quarters, so `resume_from_summary`
resumes inside a quarter and the result carries q1..q4 plus h1 = Q1+Q2, h2 = Q3+Q4. Inputs come from
the women's dated tables (`wncaab_source/data/processed/`), with no men-fitted adjustment (no half
split, no live mechanisms). It writes `live/wncaab_live_resim.json` and logs WNCAAB_LIVE_RESIM_TICK.

Its own thread, started beside the men's (`start_ncaab_live_resim_loop`). `SYNDICATE_WNCAAB_LIVE_RESIM`
switches it; ABSENT, IT FOLLOWS `SYNDICATE_NCAAB_LIVE_RESIM` -- so it runs exactly where the men's
re-sim runs (the live-odds-worker) and nowhere else, and `SYNDICATE_WNCAAB_LIVE_RESIM=0` stops it
alone. Its budget is its own (`SYNDICATE_WNCAAB_LIVE_RESIM_BUDGET_SECONDS`, default 120 s: the
women's slate is about half the men's, and both threads share one interpreter).

--------------------------------------------------------------------------
A GAME STILL LIVE AT MIDNIGHT CENTRAL (#774, lane college-live-resim-midnight)
--------------------------------------------------------------------------

The tick's date is `central_today_iso()`, and at 00:00 CT it reads the NEW date's scoreboard, so a game tipped late on
the previous date was never re-simmed again. Measured 2026-11-10 (fleet logs, 5 midnights; ESPN, 7 slates
11-03..11-09): 2 of 7 men's slates had a D1-vs-D1 game live at the roll -- WICH vs USC (11-08) 30.4 min to its last
play, PORT @ HAW (11-09) 78.5 min, its whole second half -- and 0 of 7 women's. Every tick after 06:00Z read live=0.
Layer 2's carryover kept rebuilding that date's board while its chip read live, but every NCAAB join after the roll
read `games_in_snapshot=0`: 0 rows priced and 0 displayed, where the last pre-roll joins priced 3-12 and displayed
31-42.

So the LOOP's tick (no explicit date) re-sims the previous date's in-progress board games first, for
`SYNDICATE_COLLEGE_LIVE_RESIM_PRIOR_DATE_HOURS` after midnight Central (absent = 4 h, "0" = off, capped at 12; the
latest measured end was 1:18 AM CT), on THAT date's inputs (odds names, anchor quotes and pregame sims, priors), and
publishes them in the same snapshot with `slateDate` on each row. The board's join and the chips key this file by
team names, never by its `date`, so the carryover board finds the lane with no reader change. Today's slate gets
the budget they leave. A quiet night costs one scoreboard fetch per tick, and none once every event on it is final
(`_PRIOR_SLATE_FINAL`). Tick line: `prior_date= prior_live= prior_resimmed= prior_carried_forward= prior_skip=`,
inside the window only; `live=` and the other counts include those games.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
import threading
import time
import zlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

LIVE_RESIM_LENS_SOURCE = "live_resim"
PREGAME_LENS_SOURCE = "pregame_only"
LEAGUE = "ncaab"
WOMENS_LEAGUE = "wncaab"

DEFAULT_SIMS = int(os.environ.get("SYNDICATE_NCAAB_LIVE_RESIM_SIMS", "200") or 200)
DEFAULT_BUDGET_SECONDS = float(os.environ.get("SYNDICATE_NCAAB_LIVE_RESIM_BUDGET_SECONDS", "240") or 240)
WNCAAB_DEFAULT_BUDGET_SECONDS = 120.0
MIN_SIMS = 100
MAX_HEADER_LEAD = 3
MIN_ROTATION = 7  # projected players with minutes; fewer cannot field the engine's lineups
TEAM_MINUTES = 200.0  # NCAAB regulation team-minutes (basketball_engine.league.NCAAB)
# Size budget (docs/ai_context/ncaab_live_tier.md): <= 20 KB/game at 200 games is 4 MB, half the
# 8 MiB keyvalue cap. A lane here carries NO per-player rows and NO pbp history.
MAX_SNAPSHOT_BYTES = 4_000_000
MAX_LANE_BYTES = 20_000

RATE_STATS = ("pts", "fga", "fgm", "threes_att", "threes", "fta", "ftm", "oreb", "dreb", "reb", "ast", "tov", "stl", "blk", "pf")
_PRIORS_RE = re.compile(r"player_priors_(\d{4})_asof_(\d{8})\.csv$")


@dataclass(frozen=True)
class NcaabResimRefusal:
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class ResumeFacts:
    event_id: str
    home_id: str
    away_id: str
    home_score: int
    away_score: int
    period: int
    clock_seconds: float
    possession: Optional[str]
    last_seq: int
    as_of: str
    score_source: str = "official"
    tip_wallclock: str = ""  # the first play's ESPN wall clock: the actual tip, the margin anchor's close cutoff
    # The ESPN wall clock of the LAST play that changed the score in the state the re-sim used; "" when unknown
    # (published as `liveScoreChangedAt`, read by `live_gameline_join.quote_behind_score_verdict`, #762).
    score_changed_at: str = ""
    # Every play with an ESPN wall clock and a score, in ESPN's order: (wall clock, period, clock left, home, away).
    # Read only by the IN-PLAY margin anchor (`inplay_anchor_margin`), which needs the score and clock at each book
    # quote's own time. Not published; kept out of repr and equality.
    score_timeline: tuple[tuple[str, int, float, int, int], ...] = field(default=(), repr=False, compare=False)


@dataclass(frozen=True)
class PlayerPriors:
    season: int
    as_of: dt.date
    source: str
    by_team: Mapping[str, Sequence[Mapping[str, Any]]]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _regulation_periods(league: str) -> int:
    """2 halves (NCAAB) or 4 quarters (WNCAAB), from the one college league description."""
    from syndicate.features.college_basketball.league import league_for

    return int(league_for(league).periods)


# Which regulation periods (0-based) each segment spans: halves for the men, quarters and halves for the women.
_SEGMENTS_BY_PERIODS: dict[int, dict[str, tuple[int, ...]]] = {
    2: {"h1": (0,), "h2": (1,)},
    4: {"q1": (0,), "q2": (1,), "q3": (2,), "q4": (3,), "h1": (0, 1), "h2": (2, 3)},
}
# The segments whose market settles with overtime in it. A fourth quarter settles on the fourth quarter alone.
OVERTIME_SEGMENTS = frozenset({"h2"})


def segment_layout(league: str) -> dict[str, tuple[int, ...]]:
    return dict(_SEGMENTS_BY_PERIODS.get(_regulation_periods(league), {}))


def _ot_points(box: Any) -> int:
    pts = box.get("ot_pts") if isinstance(box, Mapping) else None
    return int(sum(int(x) for x in pts)) if isinstance(pts, (list, tuple)) else 0


def segment_progress(league: str, segment: str, period: int, clock_seconds: float) -> tuple[float, bool]:
    """(share of REGULATION still to play inside `segment`, whether the segment is over) at a resume point.

    The share is what the margin anchor scales by: the segments' shares add up to the full game's
    `remaining_regulation_fraction`. A segment is over once its last period has ended -- except one that settles
    with overtime, which is over only when the game is."""
    from syndicate.features.college_basketball.league import league_for

    spec = league_for(league)
    idx = segment_layout(league).get(segment)
    if not idx:
        return 0.0, False
    period = int(period or 1)
    clock = max(0.0, min(float(clock_seconds or 0.0), float(spec.period_seconds)))
    remaining = 0.0
    for i in idx:
        p = i + 1
        if p > period:
            remaining += float(spec.period_seconds)
        elif p == period:
            remaining += clock
    last = idx[-1] + 1
    over = segment not in OVERTIME_SEGMENTS and (period > last or (period == last and clock <= 0.0))
    return max(0.0, min(1.0, remaining / float(spec.periods * spec.period_seconds))), over


# ------------------------------------------------------------------------------------------- inputs

def _processed_dirs(league: str = "ncaab") -> list[Path]:
    from syndicate.features.ncaab.live_team_model import ratings_dirs

    return ratings_dirs(league)


def load_player_priors(game_date: dt.date, *, dirs: Optional[Sequence[Path]] = None):
    """The newest `player_priors_<season>_asof_<d>.csv` with d <= the game date, for its season.

    A priors table dated D is built from games STRICTLY BEFORE D (`build_ncaab_player_priors.py`),
    so D == the game date carries no leakage -- unlike the ratings tables, whose as_of is the last
    game INCLUDED. No table for the season refuses (`no_player_priors`); the preseason has none
    until the first night's games are in, and that is said, not hidden.
    """
    from syndicate.features.ncaab.live_team_model import espn_season_for

    season = espn_season_for(game_date)
    found: list[tuple[dt.date, Path]] = []
    for d in dirs if dirs is not None else _processed_dirs():
        if not Path(d).is_dir():
            continue
        for path in Path(d).glob(f"player_priors_{season}_asof_*.csv"):
            m = _PRIORS_RE.search(path.name)
            if not m:
                continue
            as_of = dt.datetime.strptime(m.group(2), "%Y%m%d").date()
            if as_of <= game_date:
                found.append((as_of, path))
    if not found:
        return NcaabResimRefusal("no_player_priors", f"season {season} <= {game_date}")
    as_of, path = max(found)
    by_team: dict[str, list[dict[str, Any]]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            by_team.setdefault(str(row.get("team_id") or ""), []).append(row)
    # A TEAM WITH NO IN-SEASON ROWS YET TAKES ITS PRESEASON ROWS (2026-11-02, lane ncaab-board-slate, user-approved
    # loan). The in-season table carries only teams with box rows, so the first few finals replaced the preseason
    # table for EVERY team: on the 11-02 opener `player_priors_2027_asof_20261102` held 4 teams while
    # `player_preseason_2027_asof_20261101` held 346, and every other game refused. The builder blends the same
    # preseason rows into a team once it has played; a team that has not played gets them unblended.
    preseason = _newest_preseason(season, game_date, dirs)
    if preseason is not None:
        with preseason.open(encoding="utf-8", newline="") as fh:
            filled: dict[str, list[dict[str, Any]]] = {}
            for row in csv.DictReader(fh):
                tid = str(row.get("team_id") or "")
                if tid not in by_team:
                    filled.setdefault(tid, []).append(row)
        by_team.update(filled)
    return PlayerPriors(season=season, as_of=as_of, source=str(path), by_team=by_team)


_PRESEASON_RE = re.compile(r"player_preseason_(\d{4})_asof_(\d{8})\.csv$")


def _newest_preseason(season: int, game_date: dt.date, dirs: Optional[Sequence[Path]]) -> Optional[Path]:
    found: list[tuple[dt.date, Path]] = []
    for d in dirs if dirs is not None else _processed_dirs():
        if not Path(d).is_dir():
            continue
        for path in Path(d).glob(f"player_preseason_{season}_asof_*.csv"):
            m = _PRESEASON_RE.search(path.name)
            if m and dt.datetime.strptime(m.group(2), "%Y%m%d").date() <= game_date:
                found.append((dt.datetime.strptime(m.group(2), "%Y%m%d").date(), path))
    return max(found)[1] if found else None


def _num(value: Any) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return 0.0
    return out if out == out else 0.0


def team_frame(rows: Sequence[Mapping[str, Any]], *, team_code: str, date: str):
    """Engine player frame for one team, or a refusal. Minutes scaled to TEAM_MINUTES."""
    import pandas as pd

    active = [r for r in rows if _num(r.get("min_proj")) > 0]
    if len(active) < MIN_ROTATION:
        return NcaabResimRefusal("thin_rotation", f"{team_code}:{len(active)}<{MIN_ROTATION}")
    total = sum(_num(r.get("min_proj")) for r in active)
    scale = TEAM_MINUTES / total if total > 0 else 0.0
    ordered = sorted(active, key=lambda r: -_num(r.get("starter_prob")) - 1e-3 * _num(r.get("min_proj")))
    starters = {id(r) for r in ordered[:5]}
    records = []
    for r in active:
        sim_min = min(40.0, _num(r.get("min_proj")) * scale)
        rec = {
            "player_name": str(r.get("player_name") or ""),
            "athlete_id": str(r.get("athlete_id") or ""),
            "team": str(team_code),
            "asof_date": str(date),
            "_sim_min": sim_min,
            "starter_prob": _num(r.get("starter_prob")),
            "is_starter": id(r) in starters,
            "pred_pts": sim_min * _num(r.get("pts_pm")),
        }
        for k in RATE_STATS:
            rec[f"_prior_{k}_pm"] = _num(r.get(f"{k}_pm"))
        records.append(rec)
    return pd.DataFrame.from_records(records)


def build_engine_inputs(date: str, home_id: str, away_id: str, *, neutral: bool, home_code: str = "",
                        away_code: str = "", priors: Any = None, team_prior: Any = None,
                        dirs: Optional[Sequence[Path]] = None, league: str = LEAGUE):
    """The engine kwargs for one NCAAB game, built from Syndicate's own dated tables.

    `league="wncaab"` (lane wncaab-module, user-approved loan 2026-11-02) reads the women's tables and runs NO
    men-fitted adjustment: the half split (H1_SHARE is the men's 47.43%) and the live mechanisms (fitted on
    men's games) stay off for the women until women's fits exist. Every NCAAB value is unchanged."""
    from syndicate.features.basketball_engine.engine import EventSimConfig
    from syndicate.features.ncaab import live_team_model as tm

    day = dt.date.fromisoformat(str(date))
    if dirs is None and league != LEAGUE:
        dirs = _processed_dirs(league)
    if team_prior is None:
        team_prior = tm.prior_for_game(day, str(home_id), str(away_id), neutral=bool(neutral), dirs=dirs)
    if isinstance(team_prior, tm.NcaabPriorRefusal):
        return NcaabResimRefusal(team_prior.reason, team_prior.detail)
    if priors is None:
        priors = load_player_priors(day, dirs=dirs)
    if isinstance(priors, NcaabResimRefusal):
        return priors
    frames = {}
    for side, tid, code in (("home", str(home_id), home_code or str(home_id)), ("away", str(away_id), away_code or str(away_id))):
        rows = priors.by_team.get(tid) or []
        if not rows:
            return NcaabResimRefusal("team_has_no_player_priors", f"{side}:{tid}")
        frame = team_frame(rows, team_code=code, date=str(date))
        if isinstance(frame, NcaabResimRefusal):
            return frame
        frames[side] = frame
    mechanisms = live_mechanisms_from_env() if league == LEAGUE else {}
    half_split = half_split_enabled() and league == LEAGUE
    return {
        "home_players": frames["home"],
        "away_players": frames["away"],
        "cfg": EventSimConfig(possessions_per_game=float(team_prior.possessions), **mechanisms),
        "target_home_points": float(team_prior.home_points),
        "target_away_points": float(team_prior.away_points),
        "quarters": half_targets(team_prior.home_points, team_prior.away_points) if half_split else None,
        "_provenance": {
            "league": league,
            "halfSplit": half_split,
            "mechanisms": sorted(mechanisms),
            "ratingsAsOf": team_prior.ratings_as_of.isoformat(),
            "priorSeasonFallback": bool(team_prior.prior_season_fallback),
            "playerPriorsAsOf": priors.as_of.isoformat(),
            "pregameTotal": round(float(team_prior.total), 2),
            "pregameHomeMargin": round(float(team_prior.home_margin), 2),
            # `college_basketball/prior_calibration.py` (2026-11-03): the fit the targets above carry, and the raw prior.
            "priorCalibration": getattr(team_prior, "calibration", None),
            "rawPregameTotal": _round_or_none(getattr(team_prior, "raw_total", None)),
            "rawPregameHomeMargin": _round_or_none(getattr(team_prior, "raw_home_margin", None)),
            "effMultBounds": eff_mult_bounds(league),
        },
    }


def eff_mult_bounds(league: str = LEAGUE) -> dict[str, list[float]]:
    """The engine's efficiency-multiplier bounds for `league` (`basketball_engine/league.py`). They sit in the
    pregame inputs key, so a new bound re-sims a published game."""
    from syndicate.features.basketball_engine import league_params

    params = league_params(league)
    return {"solve": [float(b) for b in params.exact_target_solve_bounds], "final": [float(b) for b in params.eff_mult_final_bounds]}


def _round_or_none(value: Any) -> Optional[float]:
    return None if value is None else round(float(value), 2)


_ENGINES: dict[bool, Any] = {}
_ENGINE_LOCK = threading.Lock()
# The engine's exact points-per-possession target solve (`engine.py` EXACT_TARGET_CALIBRATION, a
# LeagueParams field, False for NCAAB in league.py). The P4 backtest (2026-10-12) found the default
# approximate solve overshoots NCAAB totals by +6..+10 at the tip; this switch is the measured fix
# candidate. ABSENT IS OFF until the re-backtest decides (`ncaab_live_tier.md`).
EXACT_TARGET_ENV = "SYNDICATE_NCAAB_EXACT_TARGET"


def exact_target_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(EXACT_TARGET_ENV, "") or "").strip().lower()
    return raw in {"1", "true", "on", "yes"}


def ncaab_engine(exact_target: Optional[bool] = None, league: str = LEAGUE):
    """P1's engine bound to NCAAB params and production's lineup sampler. Never NBA's: the smart sim's
    `_engine_for_league_local` maps every non-WNBA code to NBA, so it is NOT used here. `league="wncaab"`
    binds the women's params (four quarters) -- `basketball_engine.league.WNCAAB`."""
    exact = exact_target_enabled() if exact_target is None else bool(exact_target)
    key = (league, exact)
    with _ENGINE_LOCK:
        if key not in _ENGINES:
            import dataclasses

            from syndicate.features.basketball_engine import league_params
            from syndicate.features.basketball_engine.league_engine import LeagueEngine
            from syndicate.features.shared.basketball_props_smart_sim import _sample_lineup_local

            params = league_params(league)
            if exact:
                params = dataclasses.replace(params, exact_target_calibration=True)
            _ENGINES[key] = LeagueEngine(params, sample_lineup=_sample_lineup_local)
        return _ENGINES[key]


_ENGINE_KWARGS = ("home_players", "away_players", "cfg", "target_home_points", "target_away_points", "quarters")

# THE HALF SPLIT (estimator, default OFF until the paired backtest decides). NCAAB first halves score 47.43% of a
# game's points (2025-26 regular season, measured 2026-10-12); the engine splits a target evenly, so it projected
# first halves ~7.5 too high and second halves short. The engine already reads per-period targets (`quarters`:
# home/away_pts_mu, sigma, corr) and shifts each period's pace and efficiency toward them (sqrt split, clipped
# +-6%). Sigma is set to the engine's 2% floor (sd_frac) so the input moves the MEAN and adds almost no noise: the
# sim's own randomness already produces the measured ~10% half-to-half variation.
HALF_SPLIT_ENV = "SYNDICATE_NCAAB_HALF_SPLIT"
H1_SHARE = 0.4743
_HALF_SIGMA_FRAC = 0.02


# ENGINE MECHANISMS (default OFF): `SYNDICATE_NCAAB_LIVE_MECHANISMS='{"endgame_foul_window_s": 120, ...}'` sets
# EventSimConfig fields on the NCAAB engine config -- P3's end-game intentional fouling and the bonus free-throw
# mechanism among them. Absent, empty, unparseable or naming a field the engine does not have -> {} (OFF), never a
# partial guess (NBA's `live_mechanisms_from_env` rule). Lists become tuples (`endgame_foul_p_by_deficit`).
LIVE_MECHANISMS_ENV = "SYNDICATE_NCAAB_LIVE_MECHANISMS"


def live_mechanisms_from_env(env: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
    from dataclasses import fields as _fields

    from syndicate.features.basketball_engine.engine import EventSimConfig

    raw = (env if env is not None else os.environ).get(LIVE_MECHANISMS_ENV, "")
    if not str(raw or "").strip():
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    known = {f.name for f in _fields(EventSimConfig)}
    if not isinstance(parsed, dict) or not parsed or set(parsed) - known:
        return {}
    return {k: tuple(v) if isinstance(v, list) else v for k, v in parsed.items()}


def half_split_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(HALF_SPLIT_ENV, "") or "").strip().lower()
    return raw in {"1", "true", "on", "yes"}


def half_targets(home_points: float, away_points: float) -> list[dict[str, float]]:
    out = []
    for share in (H1_SHARE, 1.0 - H1_SHARE):
        hm, am = float(home_points) * share, float(away_points) * share
        out.append({"home_pts_mu": hm, "away_pts_mu": am, "home_pts_sigma": _HALF_SIGMA_FRAC * hm,
                    "away_pts_sigma": _HALF_SIGMA_FRAC * am, "corr": 1.0})
    return out


# ------------------------------------------------------------------------------------------- live state

def last_score_change_wallclock(events: Sequence[Any]) -> str:
    """ESPN wall clock of the last play that changed the cumulative score; "" when none did or that play has none.

    WHY (#762, user 2026-11-08 "Score-change rule"): the join refused an NCAAB quote taken more than 30 s before the
    lane's STATE FETCH. With fresh lanes that refused nearly every quote. Re-measured
    (`findings_2026-11-08_college_quote_order_by_score_change.md`), the check's spurious edge sits where a score changed
    between the quote and the state (ncaab spreads -0.0221 Brier vs the market), not where none did (-0.0043 +- 0.0100).
    So the join judges an NCAAB quote against THIS time. An unknown time ("") keeps the state-fetch rule, the stricter one.
    """
    last, prev = "", (0, 0)
    for event in events:
        home, away = getattr(event, "home_score", None), getattr(event, "away_score", None)
        if home is None or away is None:
            continue
        score = (int(home), int(away))
        if score != prev:
            last = str(getattr(event, "wallclock", "") or "")
            prev = score
    return last


def _period_points(events: Sequence[Any], period: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
    from syndicate.features.nba.live_resim import period_points

    return period_points(events, period)


# Lane ncaab-resim-official-fallback (2026-12-06): a play-by-play log that disagrees with ESPN's official score by more
# than a lagging header (e.g. Arkansas-Pine Bluff @ Texas A&M, pbp 64-25 vs official 61-25) refused the whole game. With
# this switch ON the re-sim starts from the OFFICIAL score instead, the difference booked to the current period, and the
# lane says so (score_source="official_fallback"; no score-change time, so the quote-order join keeps its stricter rule).
# ABSENT = OFF: only an explicit on/1/true/yes changes anything. A betting change (it adds live models), so it loads in
# a betting-change window only. WNCAAB shares this resume, so the one switch covers both leagues.
OFFICIAL_SCORE_FALLBACK_ENV = "SYNDICATE_NCAAB_RESIM_OFFICIAL_SCORE_FALLBACK"
OFFICIAL_FALLBACK_SOURCE = "official_fallback"


def official_score_fallback_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = (os.environ if env is None else env).get(OFFICIAL_SCORE_FALLBACK_ENV, "")
    return str(raw or "").strip().lower() in {"on", "1", "true", "yes"}


def _official_score_periods(hp: tuple[int, ...], ap: tuple[int, ...], home_official: Any, away_official: Any,
                            env: Optional[Mapping[str, str]] = None):
    """The per-period points restated so they sum to the official score, or None (switch off, no usable official
    score, or a correction that would leave the current period negative). Earlier periods are kept as logged."""
    if not official_score_fallback_enabled(env) or not hp or not ap:
        return None
    try:
        home_off, away_off = int(home_official), int(away_official)
    except (TypeError, ValueError):
        return None
    if home_off < 0 or away_off < 0:
        return None
    cur_h = hp[-1] + home_off - sum(hp)
    cur_a = ap[-1] + away_off - sum(ap)
    if cur_h < 0 or cur_a < 0:
        return None
    return hp[:-1] + (cur_h,), ap[:-1] + (cur_a,)


def resume_from_summary(summary: Mapping[str, Any], *, date: str = "", as_of: str = "", league: str = LEAGUE):
    """ESPN summary -> (LiveGameState, GameState, ResumeFacts), or a named refusal. NBA's resume, the league's
    clock: two halves (NCAAB) or four quarters (WNCAAB)."""
    from syndicate.features.basketball_engine.resume import GameState
    from syndicate.features.shared import basketball_pbp as pbp
    from syndicate.features.shared.basketball_live_state import build_live_game_state

    if not isinstance(summary, Mapping):
        return NcaabResimRefusal("summary_not_a_mapping")
    try:
        rec = pbp.reconstruct(summary, league, date=date)
        state = build_live_game_state(summary, league, date=date)
    except Exception as exc:  # noqa: BLE001
        return NcaabResimRefusal("live_state_unparseable", type(exc).__name__)
    status = str(state.status_state or "").lower()
    if status == "pre":
        return NcaabResimRefusal("game_not_started")
    if status == "post" or state.completed:
        return NcaabResimRefusal("game_final")
    if status != "in":
        return NcaabResimRefusal("game_state_unrecognised", status or "<empty>")
    if not state.event_id:
        return NcaabResimRefusal("no_game_id")
    if not rec.events:
        return NcaabResimRefusal("no_plays")
    period = int(state.period or 0)
    if period < 1:
        return NcaabResimRefusal("no_period")
    clock = state.clock_left
    if clock is None or clock < 0:
        return NcaabResimRefusal("no_clock")
    hp, ap = _period_points(rec.events, period)
    score_source = "official"
    if (sum(hp), sum(ap)) != (state.home.score, state.away.score):
        lead_h, lead_a = state.home.score - sum(hp), state.away.score - sum(ap)
        if 0 <= lead_h <= MAX_HEADER_LEAD and 0 <= lead_a <= MAX_HEADER_LEAD:
            score_source = "pbp_lagging_header"
        else:
            restated = _official_score_periods(hp, ap, state.home.score, state.away.score)
            if restated is None:
                return NcaabResimRefusal("pbp_score_mismatch",
                                         f"pbp {sum(hp)}-{sum(ap)} official {state.home.score}-{state.away.score}")
            hp, ap = restated
            score_source = OFFICIAL_FALLBACK_SOURCE
    if clock <= 0:
        if period >= _regulation_periods(league) and sum(hp) != sum(ap):
            return NcaabResimRefusal("regulation_over")
        r_period, r_secs = period + 1, None
        hp, ap = hp + (0,), ap + (0,)
    else:
        r_period, r_secs = period, int(round(clock))
        for side in ("home", "away"):
            five = _names(state, side)
            if len(set(five)) != 5:
                return NcaabResimRefusal("on_floor_incomplete", f"{side}:{len(set(five))}")
    fouls = {p.name: int(p.pf) for p in state.players if p.pf}
    home_names = {p.name for p in state.players if p.side == "home"}
    gs = GameState(
        period=r_period,
        seconds_remaining=r_secs,
        home_period_pts=hp,
        away_period_pts=ap,
        possession=state.possession_side if r_secs is not None else None,
        home_on_floor=tuple(_names(state, "home")) if r_secs is not None else (),
        away_on_floor=tuple(_names(state, "away")) if r_secs is not None else (),
        home_player_fouls={k: v for k, v in fouls.items() if k in home_names},
        away_player_fouls={k: v for k, v in fouls.items() if k not in home_names},
        home_team_fouls=int(state.home.team_fouls_period) if r_secs is not None else 0,
        away_team_fouls=int(state.away.team_fouls_period) if r_secs is not None else 0,
    )
    facts = ResumeFacts(
        event_id=str(state.event_id), home_id=str(state.home.team_id), away_id=str(state.away.team_id),
        home_score=int(sum(hp)), away_score=int(sum(ap)), period=period, clock_seconds=float(clock),
        possession=state.possession_side, last_seq=int(state.last_seq),
        as_of=as_of or state.built_at or _utc_now_iso(), score_source=score_source,
        tip_wallclock=min((str(e.wallclock) for e in rec.events if getattr(e, "wallclock", "")), default=""),
        # Only when the plays ARE the official score: a header ahead of the play-by-play scored after the last play
        # we can time, so the real change time is unknown and the join must keep its stricter rule.
        score_changed_at=last_score_change_wallclock(rec.events) if score_source == "official" else "",
        score_timeline=play_score_timeline(rec.events),
    )
    return state, gs, facts


def play_score_timeline(events: Sequence[Any]) -> tuple[tuple[str, int, float, int, int], ...]:
    """(wall clock, period, clock left, home score, away score) of every play that carries a wall clock and a score."""
    out = []
    for event in events:
        wall = str(getattr(event, "wallclock", "") or "")
        home, away = getattr(event, "home_score", None), getattr(event, "away_score", None)
        if not wall or home is None or away is None:
            continue
        try:
            out.append((wall, int(getattr(event, "period", 0) or 0), float(getattr(event, "clock_left", 0.0) or 0.0),
                        int(home), int(away)))
        except (TypeError, ValueError):
            continue
    return tuple(out)


def _names(state: Any, side: str) -> list[str]:
    by_id = {p.player_id: p.name for p in state.players}
    team = state.home if side == "home" else state.away
    return [by_id[pid] for pid in team.on_floor if pid in by_id]


# ------------------------------------------------------------------------------------------- the re-sim

def stable_seed(event_id: str, last_seq: int, league: str = LEAGUE) -> int:
    return zlib.crc32(f"{league}-live-resim|{event_id}|{int(last_seq)}".encode("utf-8")) & 0x7FFFFFFF


def _hist(values: Sequence[int]) -> dict[str, int]:
    return {str(k): int(v) for k, v in sorted(Counter(int(x) for x in values).items())}


# WNCAAB LIVE TOTAL QUARTER OFFSET (college-basketball owner, 2026-12-11; read logged 9a576bed3). MEASURED on the
# graded live-totals sightings 11-20..12-09, first sighting per game x quarter at near-even lines: the re-sim's
# full-game total minus the book line is Q1 -0.02, Q2 -1.92 (se 0.39, 152 g), Q3 -2.18 (se 0.36, 141 g), Q4 +0.08,
# and the served P(over) is 0.461 / 0.450 in Q2 / Q3 against an actual 0.493 / 0.504 (the #816 refit's level term
# does not absorb it). NCAAB shows no such bias (+0.84 / -0.06 by half), so this is WNCAAB only.
# `SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET` = "2:1.9,3:2.2" (quarter:points; absent / empty / unparsable = off =
# today). With a quarter listed, every sim's FULL-GAME total is raised by that many points (the fraction by a
# separate seeded draw, so the sims themselves are untouched) when the game is resumed in that quarter. Margins,
# the win probability and the segment distributions do not move. Default-off; a betting change for a window.
WNCAAB_TOTAL_QUARTER_OFFSET_ENV = "SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET"


def wncaab_total_quarter_offsets(env: Optional[Mapping[str, str]] = None) -> dict[int, float]:
    raw = str((os.environ if env is None else env).get(WNCAAB_TOTAL_QUARTER_OFFSET_ENV) or "").strip()
    out: dict[int, float] = {}
    for part in raw.split(","):
        if not part.strip():
            continue
        try:
            q, pts = part.split(":", 1)
            quarter, points = int(q.strip()), float(pts.strip())
        except ValueError:
            return {}
        if not 1 <= quarter <= 4 or not -10.0 <= points <= 10.0:
            return {}
        out[quarter] = points
    return out


def _quarter_offset_totals(totals: list[int], offset: float, seed: int) -> list[int]:
    """Each total raised by `offset` points: the whole part to all, the fractional part as a seeded coin per sim."""
    import numpy as np

    whole = int(np.floor(offset))
    frac = float(offset - whole)
    coins = np.random.default_rng(seed).random(len(totals)) < frac if frac > 0 else [False] * len(totals)
    return [int(t) + whole + (1 if c else 0) for t, c in zip(totals, coins)]


def resim_live_game(inputs: Mapping[str, Any], game_state: Any, *, sims: int = DEFAULT_SIMS, base_seed: int = 0,
                    deadline: Optional[float] = None, simulate: Optional[Callable[..., Any]] = None,
                    clock: Callable[[], float] = time.monotonic, league: str = LEAGUE):
    """`sims` resumed games from `game_state`; full-game and per-half distributions.

    Hitting `deadline` before `sims` draws finish is `budget_exhausted` -- partial draws are
    DISCARDED, never published as a thinner number."""
    import numpy as np

    if sims < MIN_SIMS:
        return NcaabResimRefusal("sims_below_floor", f"{sims}<{MIN_SIMS}")
    if simulate is None:
        engine = ncaab_engine(league=league)
        kwargs = {k: inputs[k] for k in _ENGINE_KWARGS}

        def simulate(rng, gs):  # noqa: E306
            return engine.simulate_pbp_game_boxscore(rng=rng, **kwargs, state=gs)

    rng = np.random.default_rng(int(base_seed))
    totals: list[int] = []
    margins: list[int] = []
    # Regulation periods per sim: halves for the men, quarters for the women (`league="wncaab"`).
    regulation = _regulation_periods(league)
    periods: list[tuple[tuple[int, ...], tuple[int, ...], int, int]] = []
    for i in range(int(sims)):
        if deadline is not None and clock() >= deadline:
            return NcaabResimRefusal("budget_exhausted", f"{i}/{sims}")
        try:
            hb, ab, hq, aq = simulate(rng, game_state)
        except Exception as exc:  # noqa: BLE001
            return NcaabResimRefusal("engine_resume_rejected", type(exc).__name__)
        # FINAL SCORES, OVERTIME INCLUDED (2026-11-05, `#763`). The engine keeps overtime in the box's `ot_pts`,
        # outside the period list, and this summed the periods alone: a sim that went to overtime ended as a
        # regulation tie with its overtime points missing. Pregame that is 1.44% of men's sims (11-01..11-04);
        # a game RESUMED in overtime was ALL ties -- every total at the regulation score, below any live line,
        # and a coin-flip win probability whatever the overtime score.
        h, a = int(sum(hq)) + _ot_points(hb), int(sum(aq)) + _ot_points(ab)
        totals.append(h + a)
        margins.append(h - a)
        if len(hq) >= regulation and len(aq) >= regulation:
            periods.append((tuple(int(x) for x in hq[:regulation]), tuple(int(x) for x in aq[:regulation]),
                            _ot_points(hb), _ot_points(ab)))
    n = len(totals)
    if league == "wncaab":
        offset = wncaab_total_quarter_offsets().get(int(getattr(game_state, "period", 0) or 0))
        if offset:
            totals = _quarter_offset_totals(totals, offset, int(base_seed) ^ 0x5A17)
    segments: dict[str, Any] = {}
    for name, idx in segment_layout(league).items():
        # The second half settles on every point after halftime, overtime included (`segment_actuals`, the book
        # convention); the engine keeps overtime in the box's `ot_pts`, outside the period list.
        ot = name in OVERTIME_SEGMENTS
        tot = [sum(h[i] for i in idx) + sum(a[i] for i in idx) + ((oh + oa) if ot else 0) for h, a, oh, oa in periods]
        mar = [sum(h[i] for i in idx) - sum(a[i] for i in idx) + ((oh - oa) if ot else 0) for h, a, oh, oa in periods]
        if tot:
            segments[name] = {"total_mean": sum(tot) / len(tot), "total_dist": _hist(tot), "margin_dist": _hist(mar),
                              "sims": len(tot), "includesOvertime": ot}
    return {
        "sims_run": n,
        "home_win_prob": sum(1 for m in margins if m > 0) / n,
        "total_mean": float(np.mean(totals)),
        "home_margin_mean": float(np.mean(margins)),
        "total_dist": _hist(totals),
        "margin_dist": _hist(margins),
        "segments": segments,
    }


# ------------------------------------------------------------------------------------------- names

def odds_team_names(date: str, *, dirs: Optional[Sequence[Path]] = None, league: str = LEAGUE) -> dict[str, str]:
    """canonical team -> the OddsAPI name the board's rows carry, from `odds_<date>.csv`.

    `live_gameline_join` keys on exact lower-cased names, so the lane must carry the BOARD's
    spelling. Any failure -> {} and every game falls back to ESPN's display name, which the lane
    labels (`nameSource`)."""
    from syndicate.features.shared.team_aliases import canonical_team

    out: dict[str, str] = {}
    roots = list(dirs) if dirs is not None else _processed_dirs(league)
    for d in roots:
        base = Path(d).parent.parent if Path(d).name == "processed" else Path(d)
        for path in base.rglob(f"odds_{date}.csv"):
            try:
                with path.open(encoding="utf-8", newline="") as fh:
                    for row in csv.DictReader(fh):
                        for col in ("home_team", "away_team", "home_team_name", "away_team_name"):
                            name = str(row.get(col) or "").strip()
                            canon = canonical_team(league, name) if name else None
                            if canon and canon not in out:
                                out[canon] = name
            except Exception:  # noqa: BLE001
                continue
        if out:
            break
    return out


def board_name(espn_display: str, odds_names: Mapping[str, str], league: str = LEAGUE) -> tuple[str, str]:
    from syndicate.features.shared.team_aliases import canonical_team

    canon = canonical_team(league, espn_display) if espn_display else None
    if canon and canon in odds_names:
        return odds_names[canon], "odds"
    return espn_display, "espn_display"


# ------------------------------------------------------------------------------------------- margin anchor

# LIVE MARGINS ARE MARKET-ANCHORED (user 2026-11-03 "Anchor them", both leagues). The sim's margins run at about
# 0.69 of the market's (2026-11-02, 102 games), so a live spread or moneyline priced straight off the sim carried
# that scale defect as an "edge": measured on the first live women's game, ECU -26.5 read -27 pp. Pregame, the
# same defect is answered by serving the de-vigged fair (`college_game_projections`); live, that would erase the
# in-game information too. So the live FULL-GAME margin is shifted by the game's PREGAME gap -- the closing
# consensus home margin minus the pregame sim's home margin, frozen at tip -- SCALED BY THE SHARE OF REGULATION
# STILL TO PLAY (the gap is the sim's error over the possessions it simulates; the scored points are real). At the
# tip the anchored margin IS the market's; every edge after that comes from what the sim makes of the game state.
# Totals stay raw (the pregame decision). The half/quarter margins take the same anchor, each scaled by its own share
# of regulation still to play (`_anchor_segments`); their totals stay raw too.
#
# A game with no closing spread or no pregame sim margin REFUSES by name (`no_margin_anchor`) before it is simmed:
# a raw margin would bring the defect back, and such a game has no priced board row to lose. ABSENT IS ON (the
# user's decision); `SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR=0` serves the raw sim again.
MARGIN_ANCHOR_ENV = "SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR"
_ANCHOR_SOURCES_TTL_S = 600.0


def margin_anchor_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(MARGIN_ANCHOR_ENV, "") or "").strip().lower()
    return raw not in {"0", "false", "off", "no"}


@dataclass(frozen=True)
class MarginAnchor:
    market_home_margin: float  # closing consensus, in the LIVE home orientation
    sim_home_margin: float     # the pregame sim's mean, same orientation
    books: int
    # Where the market margin came from: the pre-tip close, or (no close) the in-play back-out `INPLAY_ANCHOR_SOURCE`.
    source: str = "book_quotes_close"
    # In-play only: the least share of regulation left at any of the quotes it was backed out of.
    min_remaining_fraction: Optional[float] = None

    @property
    def offset(self) -> float:
        return self.market_home_margin - self.sim_home_margin

    def as_dict(self) -> dict[str, Any]:
        out = {"marketHomeMargin": round(self.market_home_margin, 2), "simHomeMargin": round(self.sim_home_margin, 2),
               "offset": round(self.offset, 2), "books": self.books, "source": f"{self.source}+pregame_sim"}
        if self.min_remaining_fraction is not None:
            out["inplayMinRemainingFraction"] = round(float(self.min_remaining_fraction), 4)
        return out


def _join_key(league: str, name: Any) -> str:
    from syndicate.features.shared.team_aliases import chip_join_key

    text = str(name or "").strip()
    return chip_join_key(league, text) or text.lower()


def _utc(value: Any) -> Optional[datetime]:
    """An ISO timestamp as an aware UTC datetime, or None. PARSED, never compared as text: the quote log writes
    `commence_time` as `2026-11-03 16:00:00+00:00` and `snapshot_ts` as `2026-11-03T16:00:02...`, and as strings
    every same-day quote sorts AFTER its own commence (' ' < 'T') -- measured on the 11-03 women's shard."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# (observed at, book, home spread line, commence) for one game's full-game home-spread quotes.
SpreadQuote = tuple[datetime, str, float, Optional[datetime]]


def home_spread_quotes(league: str, date_str: str, *, rows: Optional[Any] = None) -> dict[tuple[str, str], list[SpreadQuote]]:
    """(home_key, away_key) -> every full-game HOME spread quote of the date's quote-log shard (Central kickoff date)."""
    from collections import defaultdict

    if rows is None:
        from syndicate.features.shared.odds_book_quotes import iter_book_quotes

        rows = iter_book_quotes(league, date_str)
    out: dict[tuple[str, str], list[SpreadQuote]] = defaultdict(list)
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("market") != "spreads" or row.get("selection") != "home"
                or str(row.get("segment") or "full") not in ("full", "full_game") or row.get("line") is None):
            continue
        seen = _utc(row.get("snapshot_ts") or row.get("captured_at"))
        if seen is None:
            continue
        try:
            line = float(row["line"])
        except (TypeError, ValueError):
            continue
        key = (_join_key(league, row.get("home_team")), _join_key(league, row.get("away_team")))
        out[key].append((seen, str(row.get("bookmaker") or ""), line, _utc(row.get("commence_time"))))
    return dict(out)


def closing_home_margin(quotes: Sequence[SpreadQuote], *, tip: Optional[datetime] = None) -> Optional[tuple[float, int]]:
    """(closing consensus home margin, books): each book's LAST home spread observed strictly before the tip,
    then the median across books (per book, not per line, so a line a book stopped offering never votes; the
    rule of `odds_book_quotes.closing_quotes`). Home margin = -home spread.

    The cutoff is the ACTUAL tip -- the first play's ESPN wall clock -- when known, else the scheduled commence.
    College games tip minutes after the listed time, and the women's feed can post a game's first line at the
    listed time itself (ECU 11-03: first quote 16:00:02Z for a 16:00:00Z listing)."""
    from statistics import median

    latest: dict[str, tuple[datetime, float]] = {}
    for seen, book, line, commence in quotes:
        cutoff = tip or commence
        if cutoff is None or seen >= cutoff:
            continue
        if book not in latest or seen > latest[book][0]:
            latest[book] = (seen, line)
    if not latest:
        return None
    return float(median(-line for _seen, line in latest.values())), len(latest)


# ------------------------------------------------------------------------------------------- in-play anchor

# A GAME NO BOOK PRICED BEFORE THE TIP (user 2026-11-28 "Test the in-play anchor", then "Build it" to "Build the
# in-play anchor, off by default, for a betting-change window?"). The close above needs a pre-tip line. Many priced
# women's games get their first line only after the tip, so they refuse `no_margin_anchor`: 20 of 105 over
# 11-21..11-27, and 12 of 16 live WNCAAB games at 12:23 PM CST 11-29. Each in-play full-game home spread is backed out
# to the pregame margin it implies, with the score and clock of the last play at or before the BOOK's update time:
#
#     pregame-equivalent home margin = (-line - home lead) / share of regulation left
#
# (live spreads settle on the full-game score). The anchor is the MEDIAN OF THE GAME'S FIRST THREE such quotes, any
# book, in capture order. It is used only when all three came with at least INPLAY_ANCHOR_MIN_FRACTION of regulation
# left; a game whose third quote came later keeps `no_margin_anchor`, as now.
#
# Tested on the 79 games that DID have a close (11-21..11-27, `.syndicate/findings_2026-11-28_wncaab_inplay_anchor.md`):
# - median abs error against the close 0.81, mean +0.06 (95% CI -0.28..+0.40), 96% within 3 points, max 8.0;
# - the raw pregame sim's median abs error was 2.46;
# - one single quote was 32.7 points off (a BetRivers sign flip); the median of three absorbed it.
# Limits: it agrees with the CLOSE, not with outcomes. And the share left divides every line or score error, which is
# why late quotes do not vote (INPLAY_QUOTE_MIN_FRACTION) and the third must be early.
#
# A quote is timed against the summary's own plays (`ResumeFacts.score_timeline`). Until the play log reaches a
# quote's time the game WAITS (still `no_margin_anchor`), so an anchor is never backed out of a stale score. A found
# anchor is cached per game like the close (`_ANCHOR_CACHE`), so it never drifts.
#
# OFF unless the league is listed in SYNDICATE_COLLEGE_LIVE_INPLAY_ANCHOR_LEAGUES (comma or "+" separated; only
# `wncaab` was tested). On, it anchors games that then price live board rows: a BETTING change, loaded only in a
# betting-change window. Exchange strike ladders (Kalshi, Polymarket) are not a book's spread and never vote.
INPLAY_ANCHOR_ENV = "SYNDICATE_COLLEGE_LIVE_INPLAY_ANCHOR_LEAGUES"
INPLAY_ANCHOR_SOURCE = "inplay_first3"
INPLAY_ANCHOR_QUOTES = 3
INPLAY_ANCHOR_MIN_FRACTION = 0.75   # every one of the three: at least this share of regulation left
INPLAY_QUOTE_MIN_FRACTION = 0.5     # a later quote never votes (the backtest's floor)
INPLAY_NO_UPDATE_GRACE_S = 60.0     # a row with no book update time counts only from a minute after the tip
INPLAY_EXCHANGE_BOOKS = frozenset({"kalshi", "polymarket"})

# (captured at, book updated at or None, book, home spread line): one game's candidate in-play quote.
InplayQuote = tuple[datetime, Optional[datetime], str, float]


def inplay_anchor_enabled(league: str, env: Optional[Mapping[str, str]] = None) -> bool:
    """True only when `league` is listed in the switch. Absent, empty or any other value is OFF."""
    raw = str((env if env is not None else os.environ).get(INPLAY_ANCHOR_ENV, "") or "")
    listed = {part.strip().lower() for part in raw.replace("+", ",").split(",") if part.strip()}
    return str(league or "").strip().lower() in listed


def inplay_home_spread_quotes(league: str, date_str: str, *,
                              rows: Optional[Any] = None) -> dict[tuple[str, str], list[InplayQuote]]:
    """(home_key, away_key) -> the date shard's full-game HOME spread quotes with their book update times, in capture
    order (ties keep the log's order), exchanges excluded. Which are in play is decided per game against its tip."""
    from collections import defaultdict

    if rows is None:
        from syndicate.features.shared.odds_book_quotes import iter_book_quotes

        rows = iter_book_quotes(league, date_str)
    out: dict[tuple[str, str], list[InplayQuote]] = defaultdict(list)
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("market") != "spreads" or row.get("selection") != "home"
                or str(row.get("segment") or "full") not in ("full", "full_game") or row.get("line") is None):
            continue
        book = str(row.get("bookmaker") or "")
        if book.strip().lower() in INPLAY_EXCHANGE_BOOKS:
            continue
        captured = _utc(row.get("snapshot_ts") or row.get("captured_at"))
        if captured is None:
            continue
        try:
            line = float(row["line"])
        except (TypeError, ValueError):
            continue
        key = (_join_key(league, row.get("home_team")), _join_key(league, row.get("away_team")))
        out[key].append((captured, _utc(row.get("book_updated_at")), book, line))
    for quotes in out.values():
        quotes.sort(key=lambda q: q[0])  # stable: same-instant rows keep the log's order
    return dict(out)


def _regulation_left(period: int, clock_left: float, league: str) -> float:
    """`remaining_regulation_fraction` for a play's own period and clock."""
    from syndicate.features.college_basketball.league import league_for

    spec = league_for(league)
    if int(period) > spec.periods:
        return 0.0
    remaining = (spec.periods - int(period)) * spec.period_seconds + max(0.0, min(float(clock_left), spec.period_seconds))
    return max(0.0, min(1.0, remaining / float(spec.periods * spec.period_seconds)))


@dataclass(frozen=True)
class InplayAnchorRead:
    home_margin: float             # pregame-equivalent, LIVE home orientation
    books: int                     # distinct books among the quotes used
    min_remaining_fraction: float  # the least share of regulation left at any of them


def inplay_anchor_margin(quotes: Sequence[InplayQuote], timeline: Sequence[tuple[str, int, float, int, int]], *,
                         tip: Optional[datetime], flip: bool, league: str):
    """The median back-out of a game's first INPLAY_ANCHOR_QUOTES in-play quotes as an `InplayAnchorRead`, or the
    reason there is none (a string). `flip`: the quotes' home is the live AWAY side."""
    from bisect import bisect_right
    from statistics import median

    if tip is None:
        return "no tip time"
    plays = []
    for order, (wall, period, clock_left, home, away) in enumerate(timeline or ()):
        at = _utc(wall)
        if at is not None:
            plays.append((at, order, int(period), float(clock_left), int(home), int(away)))
    if not plays:
        return "no timed plays"
    plays.sort(key=lambda p: (p[0], p[1]))
    times = [p[0] for p in plays]
    grace = timedelta(seconds=INPLAY_NO_UPDATE_GRACE_S)
    used: list[tuple[float, float, str]] = []
    for captured, updated, book, line in quotes:
        if updated is not None and updated < tip:
            continue  # a pregame line captured after the tip: it would agree with the close trivially
        if updated is None and captured < tip + grace:
            continue
        at = updated if updated is not None else captured
        if at > times[-1]:
            return f"waiting for plays: {len(used)} of {INPLAY_ANCHOR_QUOTES} in-play quotes timed"
        i = bisect_right(times, at)
        if i == 0:
            continue
        _at, _order, period, clock_left, home, away = plays[i - 1]
        share = _regulation_left(period, clock_left, league)
        if share < INPLAY_QUOTE_MIN_FRACTION:
            continue
        live_line = -line if flip else line
        used.append(((-live_line - (home - away)) / share, share, book))
        if len(used) == INPLAY_ANCHOR_QUOTES:
            break
    if len(used) < INPLAY_ANCHOR_QUOTES:
        return f"{len(used)} of {INPLAY_ANCHOR_QUOTES} in-play quotes"
    least = min(share for _m, share, _b in used)
    if least < INPLAY_ANCHOR_MIN_FRACTION:
        return f"an in-play quote at {least:.2f} of regulation left (needs {INPLAY_ANCHOR_MIN_FRACTION})"
    return InplayAnchorRead(home_margin=float(median(m for m, _s, _b in used)),
                            books=len({b for _m, _s, b in used}), min_remaining_fraction=least)


def _venue_anchor_enabled(league: str) -> bool:
    """The venue-ladder anchor's switch (`venue_margin_anchor.ENV`); absent = OFF."""
    from syndicate.features.college_basketball import venue_margin_anchor as vma

    return vma.enabled(league)


_VENUE_SOURCES: dict[tuple[str, str], tuple[float, Any]] = {}


def _venue_sources(league: str, date_str: str, clock: Callable[[], float] = time.monotonic):
    """Kalshi's spread ladders for a league-date, read at most every 10 minutes, and only while the venue-ladder
    anchor is on for the league. Only pre-tip quotes ever vote, so a re-read never moves a found anchor."""
    from syndicate.features.college_basketball import venue_margin_anchor as vma

    key = (league, str(date_str))
    hit = _VENUE_SOURCES.get(key)
    if hit is not None and clock() - hit[0] < _ANCHOR_SOURCES_TTL_S:
        return hit[1]
    ladders = vma.ladders_for(league, str(date_str), lambda name: _join_key(league, name))
    _VENUE_SOURCES[key] = (clock(), ladders)
    return ladders


def pregame_sim_margins(league: str, date_str: str) -> dict[str, tuple[float, str]]:
    """ESPN event id -> (pregame sim home margin, the sim's home ESPN id), from `pregame_sim_<date>.json`."""
    from syndicate.features.college_basketball.pregame_sim import read_pregame_sims

    out: dict[str, tuple[float, str]] = {}
    for event_id, game in ((read_pregame_sims(str(date_str), league) or {}).get("games") or {}).items():
        margin = game.get("home_margin_mean") if isinstance(game, Mapping) else None
        if margin is None:
            continue
        out[str(event_id)] = (float(margin), str((game.get("home") or {}).get("espn_id") or ""))
    return out


def margin_anchor_for(facts: ResumeFacts, names: Mapping[str, str], *, league: str,
                      market: Mapping[tuple[str, str], Sequence[SpreadQuote]],
                      sims: Mapping[str, tuple[float, str]],
                      inplay: Optional[Mapping[tuple[str, str], Sequence[InplayQuote]]] = None,
                      venue: Optional[Mapping[str, Sequence[Any]]] = None):
    """The game's anchor in the LIVE home orientation, or `no_margin_anchor`. A neutral-site game can be oriented
    differently by the odds feed or the slate than by ESPN's summary; both are flipped onto the live home side.

    `venue` (None = the venue-ladder anchor is off; `college_basketball/venue_margin_anchor.py`): with no close,
    Kalshi's pre-tip "wins by over X" ladder stands in.
    `inplay` (None = the in-play anchor is off): with neither, the game's first in-play quotes backed out
    (`inplay_anchor_margin`) stand in for it."""
    sim = sims.get(str(facts.event_id))
    if sim is None:
        return NcaabResimRefusal("no_margin_anchor", "no pregame sim margin for this game")
    sim_margin, sim_home = sim
    if sim_home and sim_home not in (str(facts.home_id), str(facts.away_id)):
        return NcaabResimRefusal("no_margin_anchor", f"pregame sim home {sim_home} is neither side")
    if sim_home and sim_home != str(facts.home_id):
        sim_margin = -sim_margin
    home, away = _join_key(league, names.get("home")), _join_key(league, names.get("away"))
    tip = _utc(facts.tip_wallclock)
    for key, flip in (((home, away), False), ((away, home), True)):
        close = closing_home_margin(market.get(key) or (), tip=tip)
        if close is not None:
            market_margin, books = close
            return MarginAnchor(market_home_margin=-market_margin if flip else market_margin,
                                sim_home_margin=sim_margin, books=books)
    if venue is not None:
        from syndicate.features.college_basketball import venue_margin_anchor as vma

        ladder_margin = vma.home_margin(venue, home, away, tip)
        if ladder_margin is not None:
            return MarginAnchor(market_home_margin=ladder_margin, sim_home_margin=sim_margin, books=1,
                                source=vma.SOURCE)
    if inplay is None:
        return NcaabResimRefusal("no_margin_anchor", "no closing full-game spread in the quote log")
    why = "no in-play full-game spread"
    for key, flip in (((home, away), False), ((away, home), True)):
        quotes = inplay.get(key)
        if not quotes:
            continue
        read = inplay_anchor_margin(quotes, facts.score_timeline, tip=tip, flip=flip, league=league)
        if isinstance(read, InplayAnchorRead):
            return MarginAnchor(market_home_margin=read.home_margin, sim_home_margin=sim_margin, books=read.books,
                                source=INPLAY_ANCHOR_SOURCE, min_remaining_fraction=read.min_remaining_fraction)
        why = read
    return NcaabResimRefusal("no_margin_anchor", f"no closing full-game spread in the quote log; in-play: {why}")


def remaining_regulation_fraction(facts: ResumeFacts, league: str = LEAGUE) -> float:
    """Share of regulation still to play at the resume point: 1.0 at the tip, 0.5 at halftime, 0.0 in overtime."""
    from syndicate.features.college_basketball.league import league_for

    spec = league_for(league)
    period = int(facts.period or 1)
    if period > spec.periods:
        return 0.0
    remaining = (spec.periods - period) * spec.period_seconds + max(0.0, min(float(facts.clock_seconds or 0.0), spec.period_seconds))
    return max(0.0, min(1.0, remaining / float(spec.periods * spec.period_seconds)))


def anchor_result(result: Mapping[str, Any], anchor: MarginAnchor, *, remaining_fraction: float = 1.0) -> dict[str, Any]:
    """Shift the full-game margin histogram by the anchor's offset SCALED BY THE SHARE OF REGULATION STILL TO
    PLAY, and re-derive the win probability from it.

    WHY SCALED (measured 2026-11-03 16:45Z, the first anchored board build): the pregame gap is the sim's error over
    a WHOLE game -- its rates understate the stronger side -- and the points already scored are real, not simmed.
    Shifting the full +10.37 at 2:11 of the women's Q2 (55% of regulation left) moved ECU's margin 17.5 -> 27.8
    against a live market of 21.5: a +20 pp spread "edge" that was the anchor itself. Scaled, the shift is +5.8
    (-> 23.2). At the tip the two agree.

    The join reads integer margins and integer counts (`live_gameline_join._two_way_home_prob`), so a fractional
    offset splits each bucket between its two neighbours, allocated by CUMULATIVE rounding: the counts stay
    integers, their total is unchanged, and the mean moves by the offset to within 1/sims. A shifted margin of 0
    (a game cannot end tied) counts half to each side. The sim's own numbers stay on the result (`raw_*`)."""
    fraction = max(0.0, min(1.0, float(remaining_fraction)))
    offset = float(anchor.offset) * fraction
    shifted = _shift_margin_hist(result.get("margin_dist"), offset)
    n = sum(shifted.values())
    out = dict(result)
    out["raw_home_win_prob"] = result.get("home_win_prob")
    out["raw_home_margin_mean"] = result.get("home_margin_mean")
    out["margin_anchor"] = {**anchor.as_dict(), "remainingFraction": round(fraction, 4), "appliedOffset": round(offset, 2)}
    out["segments"] = _anchor_segments(result.get("segments"), anchor)
    if n <= 0:
        return out
    out["margin_dist"] = {str(m): c for m, c in sorted(shifted.items())}
    out["home_margin_mean"] = sum(m * c for m, c in shifted.items()) / n
    out["home_win_prob"] = (sum(c for m, c in shifted.items() if m > 0) + 0.5 * shifted.get(0, 0)) / n
    return out


def _shift_margin_hist(dist: Any, offset: float) -> Counter:
    """An integer margin histogram moved by a fractional `offset` (cumulative rounding, see `anchor_result`)."""
    import math

    base = math.floor(offset)
    frac = offset - base
    shifted: Counter = Counter()
    cumulative = 0.0
    allocated = 0
    for raw_margin, raw_count in sorted(((int(k), int(v)) for k, v in (dist or {}).items()), key=lambda kv: kv[0]):
        cumulative += raw_count * frac
        up = int(round(cumulative)) - allocated
        allocated += up
        if raw_count - up:
            shifted[raw_margin + base] += raw_count - up
        if up:
            shifted[raw_margin + base + 1] += up
    return shifted


def stamp_segment_progress(result: Mapping[str, Any], facts: ResumeFacts, league: str = LEAGUE) -> dict[str, Any]:
    """Each segment's share of regulation still to play and whether it is over, at this resume point."""
    out = dict(result)
    segments: dict[str, Any] = {}
    for name, block in (result.get("segments") or {}).items():
        share, over = segment_progress(league, name, facts.period, facts.clock_seconds)
        segments[name] = {**block, "remainingFraction": round(share, 4), "settled": over}
    out["segments"] = segments
    return out


def _anchor_segments(segments: Any, anchor: MarginAnchor) -> dict[str, Any]:
    """THE SAME ANCHOR, PER SEGMENT (lane wncaab-module, 2026-11-04): each segment's margin moves by the pregame gap
    times ITS OWN share of regulation still to play, so the segments' shifts add up to the full game's. A segment
    the tick did not stamp (`stamp_segment_progress`) is left raw and marked unanchored, and the join prices no
    margin off it -- the raw sim margin is the scale defect the anchor exists for."""
    out: dict[str, Any] = {}
    for name, block in (segments or {}).items():
        if not isinstance(block, Mapping):
            continue
        share = block.get("remainingFraction")
        if share is None:
            out[name] = {**block, "marginAnchored": False}
            continue
        offset = float(anchor.offset) * max(0.0, min(1.0, float(share)))
        shifted = _shift_margin_hist(block.get("margin_dist"), offset)
        n = sum(shifted.values())
        out[name] = {**block, "marginAnchored": True, "marginAnchorOffset": round(offset, 2),
                     "margin_dist": {str(m): c for m, c in sorted(shifted.items())} if n > 0 else block.get("margin_dist")}
    return out


# Lane college-live-totals-without-anchor (2026-12-07, coordinator on the user's standing rule "never throw out a whole
# game or line"): `no_margin_anchor` refused the WHOLE game, totals included, though totals never use the anchor (they
# stay raw by decision). Measured on the fleet's live evidence 11-23..12-06: WNCAAB refused 497 games for it, 84 of them
# with tradeable totals or moneylines. With SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR=on such a game is simmed
# anyway and its lane publishes the TOTALS only: `modelHomeWinProb` and every margin histogram are withheld (the raw sim
# margin is the scale defect the anchor exists for), the lane says why (`marginWithheld`), and the join refuses each
# h2h / spread row by name. ABSENT = OFF; a betting change (it prices totals the gate refuses today), so it loads in a
# betting-change window only.
TOTALS_WITHOUT_ANCHOR_ENV = "SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR"


def totals_without_anchor_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = (os.environ if env is None else env).get(TOTALS_WITHOUT_ANCHOR_ENV, "")
    return str(raw or "").strip().lower() in {"on", "1", "true", "yes"}


def withhold_margins(result: Mapping[str, Any], refusal: "NcaabResimRefusal") -> dict[str, Any]:
    """A re-sim result with every MARGIN number withheld and the totals kept: the full-game win probability and margin
    mean move to raw_* keys, the margin histograms are emptied, and each segment is marked unanchored."""
    out = dict(result)
    out["raw_home_win_prob"] = result.get("home_win_prob")
    out["raw_home_margin_mean"] = result.get("home_margin_mean")
    out["home_win_prob"] = None
    out["home_margin_mean"] = None
    out["margin_dist"] = {}
    out["margin_withheld"] = {"reason": refusal.reason, "detail": str(refusal.detail or "")[:200]}
    out["segments"] = {name: {**block, "marginAnchored": False, "margin_dist": {}}
                       for name, block in (result.get("segments") or {}).items() if isinstance(block, Mapping)}
    return out


_ANCHOR_CACHE: dict[tuple[str, str], MarginAnchor] = {}
_ANCHOR_SOURCES: dict[tuple[str, str], tuple[float, Any, Any]] = {}


def _anchor_sources(league: str, date_str: str, clock: Callable[[], float] = time.monotonic):
    """(closing margins, pregame sim margins) for a league-date, read at most every 10 minutes. An anchor once found
    is cached per game for the process (`_ANCHOR_CACHE`), so it never drifts during a game."""
    key = (league, str(date_str))
    hit = _ANCHOR_SOURCES.get(key)
    if hit is not None and clock() - hit[0] < _ANCHOR_SOURCES_TTL_S:
        return hit[1], hit[2]
    market = home_spread_quotes(league, str(date_str))
    sims = pregame_sim_margins(league, str(date_str))
    _ANCHOR_SOURCES[key] = (clock(), market, sims)
    return market, sims


_INPLAY_SOURCES: dict[tuple[str, str], tuple[float, Any]] = {}


def _inplay_sources(league: str, date_str: str, clock: Callable[[], float] = time.monotonic):
    """In-play spread quotes for a league-date, read at most every 10 minutes, and only while the in-play anchor is
    on for the league (the women's shard was 10,189 rows / 4.8 MB on 11-28)."""
    key = (league, str(date_str))
    hit = _INPLAY_SOURCES.get(key)
    if hit is not None and clock() - hit[0] < _ANCHOR_SOURCES_TTL_S:
        return hit[1]
    quotes = inplay_home_spread_quotes(league, str(date_str))
    _INPLAY_SOURCES[key] = (clock(), quotes)
    return quotes


# ------------------------------------------------------------------------------------------- the lane

def build_game_lens(facts: Optional[ResumeFacts], result: Any, *, live_state_as_of: str = "",
                    match_report: Optional[Mapping[str, Any]] = None,
                    provenance: Optional[Mapping[str, Any]] = None) -> list[dict[str, Any]]:
    """Exactly one lane, honestly stamped. A refusal is a lane with NO probability (`#414`)."""
    if isinstance(result, NcaabResimRefusal) or facts is None:
        reason = result.reason if isinstance(result, NcaabResimRefusal) else "no_resume_state"
        detail = result.detail if isinstance(result, NcaabResimRefusal) else ""
        return [{
            "key": "live", "label": "Live", "source": PREGAME_LENS_SOURCE,
            "closed": reason in ("game_final", "regulation_over"),
            "liveResimRefusal": reason, "liveResimRefusalDetail": detail[:200],
            "liveStateAsOf": live_state_as_of,
        }]
    lane = {
        "key": "live", "label": "Live", "source": LIVE_RESIM_LENS_SOURCE, "closed": False,
        "modelHomeWinProb": result["home_win_prob"],
        "simsRun": result["sims_run"],
        "liveStateAsOf": live_state_as_of or facts.as_of,
        "liveScoreChangedAt": facts.score_changed_at,
        "projection": {
            "homeMargin": result["home_margin_mean"],
            "total": result["total_mean"],
            "homeScore": facts.home_score,
            "awayScore": facts.away_score,
            "period": facts.period,
            "clockSeconds": facts.clock_seconds,
            "scoreSource": facts.score_source,
            "totalRunsDist": result["total_dist"],
            "marginDist": result["margin_dist"],
            "segments": result.get("segments") or {},
        },
        "resumeMatch": dict(match_report or {}),
        "inputs": dict(provenance or {}),
    }
    if result.get("margin_withheld"):
        # Totals only: no win probability, no margin (the join refuses every margin row by this key).
        lane["marginWithheld"] = result["margin_withheld"].get("reason") or "no_margin_anchor"
        lane["marginWithheldDetail"] = result["margin_withheld"].get("detail") or ""
        lane["rawModelHomeWinProb"] = result.get("raw_home_win_prob")
        lane["projection"]["rawHomeMargin"] = result.get("raw_home_margin_mean")
    if result.get("margin_anchor"):
        # The served margin is anchored; the sim's own numbers stay beside it.
        lane["rawModelHomeWinProb"] = result.get("raw_home_win_prob")
        lane["projection"]["rawHomeMargin"] = result.get("raw_home_margin_mean")
        lane["projection"]["marginAnchor"] = result["margin_anchor"]
    return [lane]


def _lane_row(event_id: str, names: Mapping[str, str], facts: Optional[ResumeFacts], result: Any,
              match: Optional[Mapping[str, Any]] = None, provenance: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    return {
        "event_id": event_id,
        # FULL BOARD NAMES under `home`/`away` on success AND refusal (NHL's rule): a refusal the board
        # cannot key is invisible.
        "home": names.get("home", ""),
        "away": names.get("away", ""),
        "home_name": names.get("home", ""),
        "away_name": names.get("away", ""),
        "home_id": names.get("home_id", ""),
        "away_id": names.get("away_id", ""),
        "nameSource": names.get("source", ""),
        "status": {"detailedState": "In Progress" if facts else "Unknown"},
        "gameLens": build_game_lens(facts, result, live_state_as_of=facts.as_of if facts else "",
                                    match_report=match, provenance=provenance),
    }


def _refusals_by_reason(games: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for g in games:
        for lane in g.get("gameLens") or []:
            if lane.get("source") == PREGAME_LENS_SOURCE:
                r = str(lane.get("liveResimRefusal") or "unknown")
                out[r] = out.get(r, 0) + 1
    return out


def live_lens_snapshot_path(league: str = LEAGUE) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "live" / f"{league}_live_resim.json"


def _previous_lanes(date_str: str, league: str = LEAGUE) -> dict[str, dict[str, Any]]:
    """The last published snapshot's game rows for this date, keyed by event id (for carry-forward)."""
    try:
        from syndicate.features.shared.refresh_state_store import read_json_file

        prev = read_json_file(live_lens_snapshot_path(league))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(prev, Mapping) or str(prev.get("date")) != str(date_str):
        return {}
    return {str(g.get("event_id")): dict(g) for g in prev.get("games") or [] if isinstance(g, Mapping)}


# Keyed by date for NCAAB (its key since P4) and by "<league>|<date>" for any other league, so the two
# threads never move each other's cursor.
_ROTATION_CURSOR: dict[str, int] = {}


def _cursor_key(date_str: str, league: str) -> str:
    return str(date_str) if league == LEAGUE else f"{league}|{date_str}"


def _carry(game: Mapping[str, Any], age_seconds: Optional[float] = None) -> dict[str, Any]:
    """A previous tick's game row, re-published unchanged except for the carry marks. The LANE flag is
    what the join reads (`live_gameline_join`: `liveStateCarriedForward`, MLB's convention); its
    `liveStateAsOf` stays the time it was computed, so freshness is judged on the real age. `carriedAgeSeconds`
    is that age when this tick carried it (replaced, never stacked)."""
    out = {**game, "carriedForward": True}
    extra = {} if age_seconds is None else {"carriedAgeSeconds": round(max(0.0, age_seconds), 1)}
    out["gameLens"] = [{**lane, "liveStateCarriedForward": True, **extra} for lane in game.get("gameLens") or []]
    return out


# ------------------------------------------------------------------------------------------- the carry bound
# (#762, lane ncaab-live-resim-capacity; module docstring "WHY THE BUDGET RAN OUT"). NBA's rule
# (`nba/live_resim.DEFAULT_CARRY_MAX_AGE_SECONDS`): one missed tick is bridged, a starved game is not papered
# over. The college cadence under load is NBA's: a 240 s tick plus a 120 s wait, so ~360 s between ticks, and 900 s
# covers one missed tick with margin. Only a lane that carries a NUMBER (`live_resim`) is judged; a carried
# refusal publishes no probability and keeps its own reason.
CARRY_BOUND_ENV = "SYNDICATE_COLLEGE_LIVE_RESIM_CARRY_BOUND"
CARRY_MAX_AGE_ENV = "SYNDICATE_COLLEGE_LIVE_RESIM_CARRY_MAX_AGE_SECONDS"
CARRY_BOUND_MODES = ("off", "shadow", "on")
# SHADOW until the user's deploy decision: it carries exactly as before and prints `carry_expired`, so riding along
# on another lane's live-odds-worker restart changes no board row (`on` withholds the old number).
DEFAULT_CARRY_BOUND = "shadow"
DEFAULT_CARRY_MAX_AGE_SECONDS = 900.0


def carry_bound_mode(env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on. Absent or unrecognised = the default, never an unbounded carry by accident."""
    raw = str((env if env is not None else os.environ).get(CARRY_BOUND_ENV, "") or "").strip().lower()
    return raw if raw in CARRY_BOUND_MODES else DEFAULT_CARRY_BOUND


def carry_max_age_seconds(env: Optional[Mapping[str, str]] = None) -> float:
    """A bad or non-positive value falls back to the default rather than meaning "carry forever" (NBA's rule)."""
    import math

    raw = str((env if env is not None else os.environ).get(CARRY_MAX_AGE_ENV, "") or "").strip()
    try:
        value = float(raw) if raw else DEFAULT_CARRY_MAX_AGE_SECONDS
    except ValueError:
        return DEFAULT_CARRY_MAX_AGE_SECONDS
    return value if value > 0 and math.isfinite(value) else DEFAULT_CARRY_MAX_AGE_SECONDS


def _carried_number_age(game: Mapping[str, Any], now: datetime) -> tuple[bool, Optional[float]]:
    """(does the row carry a live NUMBER, the oldest such lane's age in seconds or None when it has no state time)."""
    has_number, ages = False, []
    for lane in game.get("gameLens") or []:
        if lane.get("source") != LIVE_RESIM_LENS_SOURCE:
            continue
        has_number = True
        as_of = _utc(lane.get("liveStateAsOf"))
        if as_of is None:
            return True, None
        ages.append((now - as_of).total_seconds())
    return has_number, (max(ages) if ages else None)


# ------------------------------------------------------------------------------------------- re-sim workers
WORKERS_ENV = "SYNDICATE_COLLEGE_LIVE_RESIM_WORKERS"
# DIRECT callers (tests, backtests, scripts calling `build_live_lens_snapshot`): 0 = the draws run in the calling
# thread, exactly as before. THE LOOP (the live-odds-worker, the only place SYNDICATE_NCAAB_LIVE_RESIM switches it on)
# defaults to LOOP_DEFAULT_WORKERS instead -- user 2026-11-07 "Yes, load workers=2". `..._WORKERS=0` turns it off.
DEFAULT_WORKERS = 0
LOOP_DEFAULT_WORKERS = 2
MAX_WORKERS = 6
# A worker checks the deadline before every draw, so a job still running at the deadline returns within one draw.
WORKER_GRACE_SECONDS = 5.0
_POOL_LOCK = threading.Lock()
_POOL: Optional[Any] = None


def resim_workers(env: Optional[Mapping[str, str]] = None) -> int:
    """0..MAX_WORKERS. Absent, unparseable or negative = DEFAULT_WORKERS (the thread, as before)."""
    raw = str((env if env is not None else os.environ).get(WORKERS_ENV, "") or "").strip()
    try:
        value = int(raw) if raw else DEFAULT_WORKERS
    except ValueError:
        return DEFAULT_WORKERS
    return min(max(value, 0), MAX_WORKERS) if value >= 0 else DEFAULT_WORKERS


def _college_pool(workers: int):
    """The process's ONE college re-sim pool (both leagues' threads share it), or None to run in the thread.

    A pool that disabled itself (`MAX_CONSECUTIVE_FAILURES`) is KEPT, so every later tick runs in the thread for the
    life of the process instead of re-spawning children that fail the same way each tick."""
    global _POOL
    if workers <= 0:
        return None
    with _POOL_LOCK:
        if _POOL is not None and _POOL.workers != workers:
            _POOL.close()
            _POOL = None
        if _POOL is None:
            from syndicate.features.shared.live_resim_workers import ResimWorkerPool

            _POOL = ResimWorkerPool(workers, name="college-live-resim")
        return None if _POOL.disabled else _POOL


def pool_resim_job(*, inputs: Mapping[str, Any], game_state: Any, sims: int, base_seed: int, deadline_epoch: float,
                   league: str = LEAGUE):
    """The job a worker process runs: `resim_live_game` on the WALL clock (the parent's monotonic deadline is
    converted at submit, since a monotonic reading means nothing in another process)."""
    return resim_live_game(inputs, game_state, sims=sims, base_seed=base_seed, deadline=deadline_epoch,
                           clock=time.time, league=league)


def _neutral(summary: Mapping[str, Any]) -> bool:
    comp = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    return bool(comp.get("neutralSite"))


def _espn_names(summary: Mapping[str, Any]) -> dict[str, str]:
    comp = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    out: dict[str, str] = {}
    for c in comp.get("competitors") or []:
        side = str(c.get("homeAway") or "")
        team = c.get("team") or {}
        if side in ("home", "away"):
            out[side] = str(team.get("displayName") or team.get("location") or "")
            out[f"{side}_id"] = str(team.get("id") or c.get("id") or "")
    return out


# ------------------------------------------------------------------------------------- the live player-exit gate
# Lane live-player-exit-gate (user 2026-11-16, "Yes, NCAAB next"). A KEY player (a boxscore starter) gone from a live
# game -- ejection, in-game injury, or a foul-out the engine state does not carry -- refuses the game
# `key_player_out`. NBA's rule (`nba/live_resim.py`, user 2026-11-16 "No, keep pricing"): a foul-out whose name
# maps onto the engine state is MODELLED (the engine drops every lineup holding a player at the league's limit, 5
# here) and stays priced.
#
# THE ROTATION IS WHY THIS IS TWO READS. A game the loop re-sims this tick is read from the summary it already
# fetched (no extra GET). A game it CARRIES (or never reached) was not fetched, and its carried lane would stay
# priced after a starter left; so every such game is read once per tick on a small thread pool inside
# EXIT_READ_BUDGET_SECONDS (`live_player_exit_tick.collect_exit_statuses`, NCAAF's producer path). A carried lane
# counts a foul-out as modelled only if that lane's own `playersOut` already marked it modelled (the lane was
# computed after the foul-out); any other key exit replaces it with the refusal.
REASON_KEY_PLAYER_OUT = "key_player_out"
EXIT_READ_BUDGET_SECONDS = 15.0

# Lane ncaab-model-key-exits (2026-12-06, coordinator on the user's standing rule "never throw out a whole game or
# line"): with SYNDICATE_COLLEGE_LIVE_MODEL_KEY_EXITS=on a key exit that is NOT a foul-out (off_floor, an in-game
# injury, an ejection, a replacement) is MODELLED the way a foul-out is: the player is pinned at the league's foul limit
# in the engine state, so the engine gives every lineup holding him no further weight, and the game stays priced. A
# pinned player standing in the state's on-floor five clears that side's five (the engine samples the lineup, as at a
# period tip). A name the engine frame cannot match stays unmodelled and refuses as before. ABSENT = OFF; a betting
# change (it prices games the gate refuses today), so it loads in a betting-change window only. 12-06 case: Miss Valley
# St @ North Texas refused key_player_out at 22:32Z (UNT:Reece Robinson:off_floor, out since H1 15:14).
MODEL_KEY_EXITS_ENV = "SYNDICATE_COLLEGE_LIVE_MODEL_KEY_EXITS"
PINNABLE_EXIT_REASONS = frozenset({"off_floor", "injury", "injured_in_play", "ejection", "replaced"})
PINNED_BY = "pinned_at_foul_limit"


def model_key_exits_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = (os.environ if env is None else env).get(MODEL_KEY_EXITS_ENV, "")
    return str(raw or "").strip().lower() in {"on", "1", "true", "yes"}


def pin_key_exits(gs: Any, players_out: list[dict[str, Any]], limit: int, home_frame: Any, away_frame: Any):
    """The engine state with every pinnable KEY exit set at the foul limit, stamping `modelled` / `modelledBy` on each
    exit it pinned. Matches each name against the engine frames (the state is already re-keyed onto them); a name in
    neither frame, or in both, is left alone (still unmodelled)."""
    from dataclasses import replace

    from syndicate.features.shared.live_player_status import normalize_name

    def table(frame):
        out = {}
        try:
            for nm in frame["player_name"].tolist():
                out.setdefault(normalize_name(nm), str(nm))
        except Exception:  # noqa: BLE001
            pass
        return out

    th, ta = table(home_frame), table(away_frame)
    fouls = {"home": dict(gs.home_player_fouls or {}), "away": dict(gs.away_player_fouls or {})}
    floor = {"home": tuple(gs.home_on_floor or ()), "away": tuple(gs.away_on_floor or ())}
    pinned = 0
    for p in players_out:
        if not p.get("key") or p.get("modelled") or p.get("reason") not in PINNABLE_EXIT_REASONS:
            continue
        key = normalize_name(p.get("player"))
        sides = [side for side, t in (("home", th), ("away", ta)) if key in t]
        if len(sides) != 1:
            continue
        side = sides[0]
        name = (th if side == "home" else ta)[key]
        fouls[side][name] = max(int(fouls[side].get(name, 0) or 0), int(limit))
        if name in floor[side]:
            floor[side] = ()
        p["modelled"] = True
        p["modelledBy"] = PINNED_BY
        pinned += 1
    if not pinned:
        return gs, 0
    return replace(gs, home_player_fouls=fouls["home"], away_player_fouls=fouls["away"],
                   home_on_floor=floor["home"], away_on_floor=floor["away"]), pinned


def _exit_refusal_row(event_id: str, names: Mapping[str, str], facts: Optional[ResumeFacts], key_out: Sequence[str],
                      players_out: list[dict[str, Any]]) -> dict[str, Any]:
    row = _lane_row(event_id, names, facts, NcaabResimRefusal(REASON_KEY_PLAYER_OUT, "; ".join(key_out)))
    row["playersOut"] = players_out
    return row


def _row_names(row: Mapping[str, Any]) -> dict[str, str]:
    names = {k: str(row.get(k) or "") for k in ("home", "away", "home_id", "away_id")}
    names["source"] = str(row.get("nameSource") or "")
    return names


def _gate_published_rows(games: dict[str, dict[str, Any]], ids: Sequence[str], exits_now: Mapping[str, list],
                         counts: dict[str, int], tally: dict[str, Any]) -> None:
    """Attach this tick's `playersOut` to every game row it was read for, and refuse a CARRIED lane a key player has
    left since it was computed. Rows refused or priced this tick already decided their exits."""
    from syndicate.features.nba.live_resim import _unmodelled_key_exits
    from syndicate.features.shared.live_player_status import normalize_name

    for event_id in ids:
        row, players_out = games.get(event_id), exits_now.get(event_id)
        if row is None or players_out is None:
            continue
        if row.get("carriedForward"):
            prev = {normalize_name(p.get("player")) for p in row.get("playersOut") or ()
                    if isinstance(p, Mapping) and p.get("modelled")}
            carry_reasons = {"foul_out"} | (set(PINNABLE_EXIT_REASONS) if model_key_exits_enabled() else set())
            players_out = [{**p, "modelled": normalize_name(p.get("player")) in prev}
                           if p.get("reason") in carry_reasons else p for p in players_out]
            key_out = _unmodelled_key_exits(players_out, ())
            if key_out:
                games[event_id] = _exit_refusal_row(event_id, _row_names(row), None, key_out, players_out)
                counts["carried_forward"] -= 1
                counts["refused"] += 1
                tally["refused_games"] = tally.get("refused_games", 0) + 1
                tally["refused_carried"] = tally.get("refused_carried", 0) + 1
                continue
            row["playersOut"] = players_out
        elif "playersOut" not in row:
            row["playersOut"] = players_out


def build_live_lens_snapshot(date_str: str, *, sims: int = DEFAULT_SIMS, budget_seconds: float = DEFAULT_BUDGET_SECONDS,
                             fetch_scoreboard: Optional[Callable[..., Any]] = None,
                             fetch_summary: Optional[Callable[..., Any]] = None,
                             dirs: Optional[Sequence[Path]] = None,
                             previous: Optional[Mapping[str, Mapping[str, Any]]] = None,
                             clock: Callable[[], float] = time.monotonic, league: str = LEAGUE,
                             d1_ids: Optional[frozenset[str]] = None, workers: Optional[int] = None,
                             executor: Optional[Any] = None, now: Optional[datetime] = None,
                             carry_bound: Optional[str] = None, carry_max_age: Optional[float] = None) -> dict[str, Any]:
    """One tick's snapshot. `workers` / `executor` (tests) pick where the draws run (module docstring, "WHY THE
    BUDGET RAN OUT"); `now` / `carry_bound` / `carry_max_age` judge carried lanes (None = the env / wall clock)."""
    from concurrent.futures import FIRST_COMPLETED, wait

    from syndicate.features.shared import basketball_pbp as pbp
    from syndicate.features.nba.live_resim import (
        MODELLED_EXIT_REASONS,
        _mark_modelled_foul_outs,
        _unmodelled_key_exits,
        map_state_names,
    )
    from syndicate.features.ncaab import slate
    from syndicate.features.shared import live_player_exit_tick as exit_tick
    from syndicate.features.shared import live_player_status as lps
    from syndicate.features.shared.request_path_guard import refuse_if_compute_in_request_path

    refuse_if_compute_in_request_path(f"{league}_live_resim_snapshot")
    fetch_scoreboard = fetch_scoreboard or pbp.fetch_scoreboard
    fetch_summary = fetch_summary or pbp.fetch_summary
    started = clock()
    deadline = started + float(budget_seconds)
    previous = dict(previous) if previous is not None else _previous_lanes(date_str, league)
    if dirs is None and league != LEAGUE:
        dirs = _processed_dirs(league)
    day = dt.date.fromisoformat(str(date_str))
    priors = load_player_priors(day, dirs=dirs)
    odds_names = odds_team_names(str(date_str), dirs=dirs, league=league)
    events = [ev for ev in pbp.scoreboard_events(fetch_scoreboard(league, str(date_str).replace("-", "")))
              if str(ev.get("status_state") or ev.get("state") or "").lower() == "in"]
    # BOARD GAMES ONLY (2026-11-04, lane wncaab-module): `groups=50` returns every game a D1 team plays, and
    # the board keeps D1 vs D1 (`slate.parse_scoreboard`). A game against a non-D1 school cost a summary
    # fetch every tick only to be refused for its unrated side -- 3 of the 4 live women's games at midday
    # on 11-04. Same registry as the slate; a side ESPN does not name is kept and refused downstream by
    # name, and an empty registry filters nothing rather than emptying the tick.
    d1 = slate._d1_ids(league) if d1_ids is None else d1_ids
    live_count = len(events)
    if d1:
        events = [ev for ev in events
                  if {s for s in (str(ev.get("home_id") or ""), str(ev.get("away_id") or "")) if s} <= d1]
    ids = [str(ev.get("event_id") or ev.get("id") or "") for ev in events]
    cursor_key = _cursor_key(str(date_str), league)
    anchor_on = margin_anchor_enabled()
    inplay_on = anchor_on and inplay_anchor_enabled(league)
    venue_on = anchor_on and _venue_anchor_enabled(league)
    totals_only_on = anchor_on and totals_without_anchor_enabled()
    if anchor_on:
        # Never carry forward a priced lane computed before the anchor existed: it would republish the raw margin. A
        # totals-only lane publishes no margin, so it may carry while its switch is on.
        previous = {eid: g for eid, g in previous.items()
                    if all(lane.get("source") != LIVE_RESIM_LENS_SOURCE or (lane.get("projection") or {}).get("marginAnchor")
                           or (totals_only_on and lane.get("marginWithheld"))
                           for lane in g.get("gameLens") or [])}
    start = _ROTATION_CURSOR.get(cursor_key, 0) % max(1, len(ids)) if ids else 0
    order = ids[start:] + ids[:start]
    games: dict[str, dict[str, Any]] = {}
    counts = {"live": len(ids), "resimmed": 0, "refused": 0, "carried_forward": 0, "not_reached": 0,
              "dropped_non_d1": live_count - len(ids), "carry_expired": 0}
    # WHERE THE DRAWS RUN. `executor` is a test seam (anything with `.submit(job, **kwargs) -> Future`).
    n_workers = resim_workers() if workers is None else max(0, int(workers))
    pool = executor if executor is not None else _college_pool(n_workers)
    slots = max(1, int(getattr(pool, "workers", n_workers) or 1))
    timing = {"workers": slots if pool is not None else 0, "resim_jobs": 0, "resim_wall_s": 0.0,
              "resim_cpu_s": 0.0, "worker_errors": 0}
    worker_pids: set[int] = set()
    bound = carry_bound_mode() if carry_bound is None else (
        carry_bound if carry_bound in CARRY_BOUND_MODES else DEFAULT_CARRY_BOUND)
    max_age = carry_max_age_seconds() if carry_max_age is None else float(carry_max_age)
    carry_now = now or datetime.now(timezone.utc)
    carried_ages: list[float] = []
    # The next tick starts at the FIRST game in this tick's order that the budget stopped (carried or not reached);
    # with none, one full lap. In the thread that is exactly the cursor the sequential loop always kept.
    stops: list[int] = []
    # The player-exit gate (see "the live player-exit gate" above): what each game's summary said THIS tick.
    exit_tally = exit_tick.new_tally()
    exit_tally["refused_games"] = 0
    exits_now: dict[str, list[dict[str, Any]]] = {}
    exit_seen: set[str] = set()

    def carry_or_expire(event_id: str) -> dict[str, Any]:
        game = previous[event_id]
        has_number, age = _carried_number_age(game, carry_now)
        expired = has_number and (age is None or age > max_age)
        if expired and bound != "off":
            counts["carry_expired"] += 1
        if expired and bound == "on":
            # Refused exactly like a game the budget never reached, keyed by its board names (a refusal the board
            # cannot key is invisible).
            names = {k: str(game.get(k) or "") for k in ("home", "away", "home_id", "away_id")}
            names["source"] = str(game.get("nameSource") or "")
            counts["not_reached"] += 1
            detail = "carry_expired:no_state_time" if age is None else f"carry_expired:{age:.0f}s>{max_age:.0f}s"
            return _lane_row(event_id, names, None, NcaabResimRefusal("budget_exhausted", detail))
        counts["carried_forward"] += 1
        if has_number and age is not None:
            carried_ages.append(age)
        return _carry(game, age if has_number else None)

    def budget_stop(pos: int, event_id: str) -> None:
        stops.append(pos)
        if event_id in previous:
            games[event_id] = carry_or_expire(event_id)
        else:
            games[event_id] = _lane_row(event_id, {}, None, NcaabResimRefusal("budget_exhausted", "not_reached"))
            counts["not_reached"] += 1

    def finish(job: dict[str, Any], result: Any) -> None:
        pos, event_id, facts, anchor = job["pos"], job["event_id"], job["facts"], job["anchor"]
        if not isinstance(result, NcaabResimRefusal):
            result = stamp_segment_progress(result, facts, league)
        if isinstance(anchor, MarginAnchor) and not isinstance(result, NcaabResimRefusal):
            result = anchor_result(result, anchor, remaining_fraction=remaining_regulation_fraction(facts, league))
        elif isinstance(anchor, NcaabResimRefusal) and not isinstance(result, NcaabResimRefusal):
            result = withhold_margins(result, anchor)  # totals only (TOTALS_WITHOUT_ANCHOR_ENV)
        if isinstance(result, NcaabResimRefusal) and result.reason == "budget_exhausted" and event_id in previous:
            stops.append(pos)
            games[event_id] = carry_or_expire(event_id)
            return
        games[event_id] = _lane_row(event_id, job["names"], facts, result, job["match"], job["provenance"])
        counts["resimmed" if not isinstance(result, NcaabResimRefusal) else "refused"] += 1

    inflight: dict[Any, dict[str, Any]] = {}

    def harvest(done: Any) -> None:
        nonlocal pool
        for fut in done:
            job = inflight.pop(fut)
            try:
                result, meta = fut.result()
            except Exception as exc:  # noqa: BLE001 -- named on the tick line; the rest of the tick runs here
                timing["worker_errors"] += 1
                print(f"{league.upper()}_LIVE_RESIM_WORKER_ERROR event={job['event_id']} {type(exc).__name__}: "
                      f"{str(exc)[:200]}", flush=True)
                pool = None
                budget_stop(job["pos"], job["event_id"])
                continue
            timing["resim_jobs"] += 1
            timing["resim_wall_s"] += float((meta or {}).get("wall_s") or 0.0)
            timing["resim_cpu_s"] += float((meta or {}).get("cpu_s") or 0.0)
            if (meta or {}).get("pid") is not None:
                worker_pids.add(int(meta["pid"]))
            finish(job, result)

    def run_here(job: dict[str, Any], inputs: Mapping[str, Any], gs: Any, seed: int) -> None:
        wall0, cpu0 = time.perf_counter(), time.thread_time()
        result = resim_live_game(inputs, gs, sims=sims, base_seed=seed, deadline=deadline, clock=clock, league=league)
        timing["resim_jobs"] += 1
        timing["resim_wall_s"] += time.perf_counter() - wall0
        timing["resim_cpu_s"] += time.thread_time() - cpu0
        finish(job, result)

    for pos, event_id in enumerate(order):
        if clock() >= deadline:
            for later, rest in enumerate(order[pos:], start=pos):
                budget_stop(later, rest)
            break
        # ATTEMPTED this tick: the exit pool never fetches it again (a row refused at the resume publishes no number).
        exit_seen.add(event_id)
        try:
            summary = fetch_summary(league, event_id)
        except Exception as exc:  # noqa: BLE001
            games[event_id] = _lane_row(event_id, {}, None, NcaabResimRefusal("summary_fetch_failed", type(exc).__name__))
            counts["refused"] += 1
            continue
        espn = _espn_names(summary)
        home_name, src_h = board_name(espn.get("home", ""), odds_names, league=league)
        away_name, src_a = board_name(espn.get("away", ""), odds_names, league=league)
        names = {"home": home_name, "away": away_name, "home_id": espn.get("home_id", ""),
                 "away_id": espn.get("away_id", ""), "source": src_h if src_h == src_a else f"{src_a}/{src_h}"}
        resumed = resume_from_summary(summary, date=str(date_str), league=league)
        if isinstance(resumed, NcaabResimRefusal):
            games[event_id] = _lane_row(event_id, names, None, resumed)
            counts["refused"] += 1
            continue
        _state, gs, facts = resumed
        exits =exit_tick.status_from_summary(league, summary, event_id, exit_tally, log_tag=f"{league}_live_resim")
        players_out = [dict(p.__dict__) for p in exits.players_out] if exits is not None else None
        if players_out is not None:
            exits_now[event_id] = players_out
        # An ejection / in-game injury is not modelled: refused before any input build or draw. A foul-out waits
        # for the name mapping below.
        pin_exits = model_key_exits_enabled()
        key_out = _unmodelled_key_exits(players_out, MODELLED_EXIT_REASONS | (PINNABLE_EXIT_REASONS if pin_exits
                                                                               else frozenset()))
        if key_out:
            games[event_id] = _exit_refusal_row(event_id, names, facts, key_out, players_out or [])
            counts["refused"] += 1
            exit_tally["refused_games"] += 1
            continue
        inputs = build_engine_inputs(str(date_str), facts.home_id, facts.away_id, neutral=_neutral(summary),
                                     priors=priors, dirs=dirs, league=league)
        if isinstance(inputs, NcaabResimRefusal):
            games[event_id] = _lane_row(event_id, names, facts, inputs)
            counts["refused"] += 1
            continue
        anchor = None
        if anchor_on:
            anchor = _ANCHOR_CACHE.get((league, str(facts.event_id)))
            if anchor is None:
                try:
                    market, sim_margins = _anchor_sources(league, str(date_str))
                    inplay = _inplay_sources(league, str(date_str)) if inplay_on else None
                    venue = _venue_sources(league, str(date_str)) if venue_on else None
                    anchor = margin_anchor_for(facts, names, league=league, market=market, sims=sim_margins,
                                               inplay=inplay, venue=venue)
                except Exception as exc:  # noqa: BLE001 -- unreadable sources are this game's named refusal
                    anchor = NcaabResimRefusal("no_margin_anchor", f"anchor sources unreadable: {type(exc).__name__}")
                if isinstance(anchor, MarginAnchor):
                    _ANCHOR_CACHE[(league, str(facts.event_id))] = anchor
            if isinstance(anchor, NcaabResimRefusal) and not (totals_only_on and anchor.reason == "no_margin_anchor"):
                games[event_id] = _lane_row(event_id, names, facts, anchor)
                counts["refused"] += 1
                continue
            if isinstance(anchor, NcaabResimRefusal):
                counts["totals_only"] = counts.get("totals_only", 0) + 1
        gs, match = map_state_names(gs, inputs["home_players"], inputs["away_players"])
        if players_out:
            limit = lps.FOUL_LIMIT.get(str(league).lower(), 5)
            _mark_modelled_foul_outs(players_out, gs, limit)
            if pin_exits:
                gs, n_pinned = pin_key_exits(gs, players_out, limit, inputs["home_players"], inputs["away_players"])
                if n_pinned:
                    exit_tally["pinned_exits"] = exit_tally.get("pinned_exits", 0) + n_pinned
                    exit_tally["pinned_games"] = exit_tally.get("pinned_games", 0) + 1
            key_out = _unmodelled_key_exits(players_out, ())
            if key_out:  # a starter's foul-out the engine state does not carry: not modelled, so refused
                games[event_id] = _exit_refusal_row(event_id, names, facts, key_out, players_out)
                counts["refused"] += 1
                exit_tally["refused_games"] += 1
                continue
        job = {"pos": pos, "event_id": event_id, "names": names, "facts": facts, "anchor": anchor, "match": match,
               "provenance": inputs.get("_provenance")}
        seed = stable_seed(facts.event_id, facts.last_seq, league)
        # PREPARE FIRST, THEN WAIT FOR A SLOT: the next game's fetch and resume overlap the workers' draws.
        while pool is not None and len(inflight) >= slots and clock() < deadline:
            harvest(wait(list(inflight), timeout=max(0.0, min(1.0, deadline - clock())), return_when=FIRST_COMPLETED)[0])
        if pool is None:  # no pool, or a worker failed while this game waited: the draws run here, as before
            run_here(job, inputs, gs, seed)
            continue
        if clock() >= deadline:
            for later, rest in enumerate(order[pos:], start=pos):
                budget_stop(later, rest)
            break
        fut = pool.submit("syndicate.features.ncaab.live_resim:pool_resim_job",
                          inputs={k: inputs[k] for k in _ENGINE_KWARGS}, game_state=gs, sims=int(sims), base_seed=seed,
                          deadline_epoch=time.time() + max(0.0, deadline - clock()), league=league)
        inflight[fut] = job
    if inflight:
        done, _pending = wait(list(inflight), timeout=max(0.0, deadline - clock()) + WORKER_GRACE_SECONDS)
        harvest(done)
        for fut, job in list(inflight.items()):  # still running past the grace: discarded, the game is carried
            fut.cancel()
            inflight.pop(fut)
            budget_stop(job["pos"], job["event_id"])
    if ids:
        _ROTATION_CURSOR[cursor_key] = (start + (min(stops) if stops else len(order))) % len(ids)
    else:
        _ROTATION_CURSOR[cursor_key] = start
    # The games this tick did not read (carried, never reached, or refused before the resume): one exit read each.
    unread = [i for i in ids if i in games and i not in exit_seen]
    if unread:
        statuses, extra = exit_tick.collect_exit_statuses(
            league, [{"event_id": i, "state": "in"} for i in unread], fetch=lambda e: fetch_summary(league, e),
            budget_seconds=EXIT_READ_BUDGET_SECONDS, log_tag=f"{league}_live_resim_unread")
        for key, value in extra.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool) and key != "elapsed_seconds":
                exit_tally[key] = exit_tally.get(key, 0) + value
            elif key in ("enabled", "error"):
                exit_tally[key] = value
        exit_tally["unread_elapsed_seconds"] = extra.get("elapsed_seconds")
        for event_id, status in statuses.items():
            exits_now[event_id] = [dict(p.__dict__) for p in status.players_out]
    _gate_published_rows(games, ids, exits_now, counts, exit_tally)
    if exit_tally.get("live_games"):
        print(f"[{league}_live_resim] PLAYER_EXIT_TICK " + " ".join(f"{k}={v}" for k, v in exit_tally.items()),
              flush=True)
    out_games = [games[i] for i in ids if i in games]
    return {
        "sport": league,
        "date": str(date_str),
        "generatedAt": _utc_now_iso(),
        "source": LIVE_RESIM_LENS_SOURCE,
        "simsPerGame": int(sims),
        "budgetSeconds": float(budget_seconds),
        "elapsedSeconds": round(clock() - started, 2),
        "playerPriors": priors.source if isinstance(priors, PlayerPriors) else f"refused:{priors.reason}",
        "oddsNamesIndexed": len(odds_names),
        "marginAnchor": "on" if anchor_on else "off",
        **({"inplayMarginAnchor": "on"} if inplay_on else {}),  # absent = off: the off snapshot is unchanged
        "counts": counts,
        "carryBound": {"mode": bound, "maxAgeSeconds": max_age,
                       "carriedAgeMaxSeconds": round(max(carried_ages), 1) if carried_ages else None},
        "resimTiming": {**timing, "resim_wall_s": round(timing["resim_wall_s"], 1),
                        "resim_cpu_s": round(timing["resim_cpu_s"], 1), "worker_pids": sorted(worker_pids)},
        "games": out_games,
        "refusalsByReason": _refusals_by_reason(out_games),
        "playerExits": exit_tally,
    }


# ------------------------------------------------------------------------------------- the midnight roll (#774)
# Module docstring, "A GAME STILL LIVE AT MIDNIGHT CENTRAL", has the measurement.
PRIOR_DATE_HOURS_ENV = "SYNDICATE_COLLEGE_LIVE_RESIM_PRIOR_DATE_HOURS"
DEFAULT_PRIOR_DATE_HOURS = 4.0
MAX_PRIOR_DATE_HOURS = 12.0
# The key a prior-date game row carries, so a reader that files rows by date can tell it from today's rows.
SLATE_DATE_KEY = "slateDate"
# (league, date) whose ESPN scoreboard read every event final: nothing on it can go live again, so later ticks in the
# window skip the fetch. Per process; a restart re-reads it once.
_PRIOR_SLATE_FINAL: set[tuple[str, str]] = set()


def prior_date_hours(env: Optional[Mapping[str, str]] = None) -> float:
    """Hours after midnight Central during which the tick also re-sims the previous date's in-progress games.
    Absent, unparseable, negative or not finite = DEFAULT_PRIOR_DATE_HOURS; "0" turns it off; capped at
    MAX_PRIOR_DATE_HOURS."""
    import math

    raw = str((env if env is not None else os.environ).get(PRIOR_DATE_HOURS_ENV, "") or "").strip()
    try:
        value = float(raw) if raw else DEFAULT_PRIOR_DATE_HOURS
    except ValueError:
        return DEFAULT_PRIOR_DATE_HOURS
    if not math.isfinite(value) or value < 0:
        return DEFAULT_PRIOR_DATE_HOURS
    return min(value, MAX_PRIOR_DATE_HOURS)


def prior_slate_date(now: Optional[datetime] = None, *, hours: Optional[float] = None) -> Optional[str]:
    """The previous Central date while `now` is less than `hours` past midnight Central; else None (and always None
    when `hours` is 0). Elapsed time is measured in UTC, so a DST night counts real hours."""
    from syndicate.features.shared.timezone import CENTRAL_TIMEZONE

    window = prior_date_hours() if hours is None else float(hours)
    if window <= 0:
        return None
    central = (now or datetime.now(timezone.utc)).astimezone(CENTRAL_TIMEZONE)
    midnight = central.replace(hour=0, minute=0, second=0, microsecond=0)
    if central.astimezone(timezone.utc) - midnight.astimezone(timezone.utc) >= dt.timedelta(hours=window):
        return None
    return (central.date() - dt.timedelta(days=1)).isoformat()


def _previous_lanes_for_slate(date_str: str, league: str = LEAGUE) -> dict[str, dict[str, Any]]:
    """The last published snapshot's rows FOR `date_str`, keyed by event id: all of them when the snapshot is that
    date's (the first tick after the roll reads the pre-midnight snapshot), else the rows stamped with it."""
    try:
        from syndicate.features.shared.refresh_state_store import read_json_file

        prev = read_json_file(live_lens_snapshot_path(league))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(prev, Mapping):
        return {}
    snap_date = str(prev.get("date") or "")
    return {str(g.get("event_id")): dict(g) for g in prev.get("games") or []
            if isinstance(g, Mapping) and str(g.get(SLATE_DATE_KEY) or snap_date) == str(date_str)}


def prior_slate_snapshot(prior_date: str, *, league: str = LEAGUE, fetch_scoreboard: Optional[Callable[..., Any]] = None,
                         d1_ids: Optional[frozenset[str]] = None, **kwargs: Any) -> tuple[Optional[dict[str, Any]], str]:
    """(the previous date's snapshot, "") when a board game on it is still in progress; else (None, why it was
    skipped). The build is `build_live_lens_snapshot` on THAT date -- its odds names, its anchor quotes and pregame
    sims, its priors -- fed the scoreboard read here, so a quiet night costs one scoreboard fetch and nothing else."""
    from syndicate.features.shared import basketball_pbp as pbp
    from syndicate.features.ncaab import slate

    key = (league, str(prior_date))
    if key in _PRIOR_SLATE_FINAL:
        return None, "slate_final"
    fetch = fetch_scoreboard or pbp.fetch_scoreboard
    try:
        board = fetch(league, str(prior_date).replace("-", ""))
    except Exception as exc:  # noqa: BLE001 -- named on the tick line; today's slate still runs
        return None, f"scoreboard_fetch_failed:{type(exc).__name__}"
    events = pbp.scoreboard_events(board)
    states = [str(ev.get("status_state") or ev.get("state") or "").lower() for ev in events]
    d1 = slate._d1_ids(league) if d1_ids is None else d1_ids
    in_play = [ev for ev, state in zip(events, states) if state == "in"
               and (not d1 or {s for s in (str(ev.get("home_id") or ""), str(ev.get("away_id") or "")) if s} <= d1)]
    if not in_play:
        if states and all(state == "post" for state in states):
            _PRIOR_SLATE_FINAL.add(key)
            return None, "slate_final"
        return None, "none_in_progress"
    kwargs.pop("previous", None)  # a caller's `previous` describes today's slate, never this one
    snapshot = build_live_lens_snapshot(str(prior_date), league=league, fetch_scoreboard=lambda *_a, **_k: board,
                                        d1_ids=d1_ids, previous=_previous_lanes_for_slate(str(prior_date), league),
                                        **kwargs)
    return snapshot, ""


def merge_prior_slate(snapshot: Mapping[str, Any], prior: Mapping[str, Any]) -> dict[str, Any]:
    """Today's snapshot with the previous date's games in front, each stamped `slateDate`. `counts` and the tick's
    cost add up (so `live=` counts every game this tick re-sims); `priorSlate` keeps the previous date's own counts.
    An event on both dates' scoreboards keeps today's row."""
    out = dict(snapshot)
    today_games = list(snapshot.get("games") or [])
    today_ids = {str(g.get("event_id")) for g in today_games if isinstance(g, Mapping)}
    prior_date = str(prior.get("date") or "")
    prior_games = [{**g, SLATE_DATE_KEY: prior_date} for g in prior.get("games") or []
                   if isinstance(g, Mapping) and str(g.get("event_id")) not in today_ids]
    out["games"] = prior_games + today_games
    a, b = dict(snapshot.get("counts") or {}), dict(prior.get("counts") or {})
    out["counts"] = {k: int(a.get(k) or 0) + int(b.get(k) or 0) for k in list(a) + [k for k in b if k not in a]}
    out["refusalsByReason"] = _refusals_by_reason(out["games"])
    ta, tb = dict(snapshot.get("resimTiming") or {}), dict(prior.get("resimTiming") or {})
    timing = {**ta}
    for k in ("resim_jobs", "worker_errors"):
        timing[k] = int(ta.get(k) or 0) + int(tb.get(k) or 0)
    for k in ("resim_wall_s", "resim_cpu_s"):
        timing[k] = round(float(ta.get(k) or 0.0) + float(tb.get(k) or 0.0), 1)
    timing["workers"] = max(int(ta.get("workers") or 0), int(tb.get("workers") or 0))
    timing["worker_pids"] = sorted(set(ta.get("worker_pids") or []) | set(tb.get("worker_pids") or []))
    out["resimTiming"] = timing
    ca, cb = dict(snapshot.get("carryBound") or {}), dict(prior.get("carryBound") or {})
    ages = [x for x in (ca.get("carriedAgeMaxSeconds"), cb.get("carriedAgeMaxSeconds")) if x is not None]
    out["carryBound"] = {**ca, "carriedAgeMaxSeconds": max(ages) if ages else None}
    out["elapsedSeconds"] = round(float(snapshot.get("elapsedSeconds") or 0.0) + float(prior.get("elapsedSeconds") or 0.0), 2)
    out["priorSlate"] = {"date": prior_date, "counts": b, "elapsedSeconds": prior.get("elapsedSeconds"),
                         "refusalsByReason": dict(prior.get("refusalsByReason") or {}),
                         "dropped_also_today": len(prior.get("games") or []) - len(prior_games)}
    return out


# ------------------------------------------------------------------------------------------- size, tick, loop

def fit_snapshot_to_budget(snapshot: dict[str, Any], *, max_bytes: int = MAX_SNAPSHOT_BYTES,
                           max_lane_bytes: int = MAX_LANE_BYTES) -> tuple[dict[str, Any], int]:
    """Measure; drop the HISTOGRAMS of any lane over its per-game budget (the means and the
    probability stay), then of every lane if the whole snapshot is still over. Game lines are
    never dropped for size; a lane that lost its distribution says so (`distDroppedForSize`)."""
    def size(obj: Any) -> int:
        return len(json.dumps(obj, separators=(",", ":")))

    def strip(game: dict[str, Any]) -> None:
        for lane in game.get("gameLens") or []:
            proj = lane.get("projection")
            if isinstance(proj, dict) and proj.get("totalRunsDist") is not None:
                for key in ("totalRunsDist", "marginDist", "segments"):
                    proj.pop(key, None)
                lane["distDroppedForSize"] = True

    for g in snapshot.get("games") or []:
        if size(g) > max_lane_bytes:
            strip(g)
    total = size(snapshot)
    if total > max_bytes:
        for g in snapshot.get("games") or []:
            strip(g)
        snapshot["distDroppedForSize"] = True
        total = size(snapshot)
    return snapshot, total


LIVE_RESIM_ENV = "SYNDICATE_NCAAB_LIVE_RESIM"
LIVE_RESIM_INTERVAL_ENV = "SYNDICATE_NCAAB_LIVE_RESIM_INTERVAL_SECONDS"
WNCAAB_LIVE_RESIM_ENV = "SYNDICATE_WNCAAB_LIVE_RESIM"

_LOOP_THREADS: dict[str, threading.Thread] = {}
_LOOP_STOP = threading.Event()
_LOOP_LOCK = threading.Lock()
_ON = {"1", "true", "on", "yes"}


def _env_name(league: str, suffix: str = "") -> str:
    return f"SYNDICATE_{league.upper()}_LIVE_RESIM{suffix}"


def ncaab_live_resim_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(LIVE_RESIM_ENV, "") or "").strip().lower()
    return raw in _ON


def wncaab_live_resim_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """`SYNDICATE_WNCAAB_LIVE_RESIM` when set; ABSENT, the men's switch (module docstring says why)."""
    source = env if env is not None else os.environ
    raw = str(source.get(WNCAAB_LIVE_RESIM_ENV, "") or "").strip().lower()
    if not raw:
        return ncaab_live_resim_enabled(source)
    return raw in _ON


def live_resim_enabled(league: str = LEAGUE, env: Optional[Mapping[str, str]] = None) -> bool:
    return wncaab_live_resim_enabled(env) if league == WOMENS_LEAGUE else ncaab_live_resim_enabled(env)


def _interval_seconds(env: Optional[Mapping[str, str]] = None, league: str = LEAGUE) -> float:
    raw = str((env if env is not None else os.environ).get(_env_name(league, "_INTERVAL_SECONDS"), "") or "").strip()
    try:
        return max(30.0, float(raw or 120))
    except ValueError:
        return 120.0


def _tick_kwargs(league: str, env: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
    """The women's sims / budget from their own env names; NCAAB keeps its import-time defaults."""
    if league == LEAGUE:
        return {}
    source = env if env is not None else os.environ
    try:
        sims = int(str(source.get(_env_name(league, "_SIMS"), "") or "").strip() or DEFAULT_SIMS)
    except ValueError:
        sims = DEFAULT_SIMS
    try:
        budget = float(str(source.get(_env_name(league, "_BUDGET_SECONDS"), "") or "").strip() or WNCAAB_DEFAULT_BUDGET_SECONDS)
    except ValueError:
        budget = WNCAAB_DEFAULT_BUDGET_SECONDS
    return {"sims": sims, "budget_seconds": budget}


def run_live_resim_tick(date_str: Optional[str] = None, *, league: str = LEAGUE, **kwargs: Any) -> dict[str, Any]:
    """One tick: build, size-fit, write. Prints one line, prefix <LEAGUE>_LIVE_RESIM_TICK.

    With no `date_str` (the loop), for `prior_date_hours()` after midnight Central the previous date's in-progress
    games are re-simmed first and published in the same snapshot (`merge_prior_slate`); today's slate gets the
    budget they leave. An explicit `date_str` re-sims that date only, as before."""
    from syndicate.features.shared.refresh_state_store import write_json_file
    from syndicate.features.shared.timezone import CENTRAL_TIMEZONE

    prior_date = None
    if not date_str:
        # ONE clock read for both dates, so a tick that straddles 00:00 CT cannot pair the new day with no window.
        clock_now = kwargs.get("now") or datetime.now(timezone.utc)
        date_str = clock_now.astimezone(CENTRAL_TIMEZONE).date().isoformat()
        prior_date = prior_slate_date(clock_now)
    started = time.monotonic()
    build_kwargs = {**_tick_kwargs(league), **kwargs}
    prior, prior_skip = None, ""
    if prior_date and prior_date != date_str:
        try:
            prior, prior_skip = prior_slate_snapshot(prior_date, league=league, **build_kwargs)
        except Exception as exc:  # noqa: BLE001 -- the previous date must never cost today's slate its tick
            prior, prior_skip = None, f"error:{type(exc).__name__}"
            print(f"{league.upper()}_LIVE_RESIM_PRIOR_ERROR date={prior_date} {type(exc).__name__}: "
                  f"{str(exc)[:300]}", flush=True)
        if prior is not None:
            budget = float(build_kwargs.get("budget_seconds", DEFAULT_BUDGET_SECONDS))
            build_kwargs["budget_seconds"] = max(0.0, budget - float(prior.get("elapsedSeconds") or 0.0))
    snapshot = build_live_lens_snapshot(date_str, league=league, **build_kwargs)
    if prior is not None:
        snapshot = merge_prior_slate(snapshot, prior)
    snapshot, size = fit_snapshot_to_budget(snapshot)
    carry = snapshot.get("carryBound") or {}
    timing = snapshot.get("resimTiming") or {}
    status = {
        "date": date_str,
        **(snapshot.get("counts") or {}),
        # #762: the carry bound's mode and the oldest number this tick still carried; where the draws ran and what
        # they cost (cpu / wall = the share of a core they got: ~1.0 in a worker, measured 0.12-0.18 in the thread).
        "carry_bound": carry.get("mode"),
        "carry_age_max_s": carry.get("carriedAgeMaxSeconds"),
        "workers": timing.get("workers", 0),
        "resim_jobs": timing.get("resim_jobs", 0),
        "resim_wall_s": timing.get("resim_wall_s", 0.0),
        "resim_cpu_s": timing.get("resim_cpu_s", 0.0),
        "worker_errors": timing.get("worker_errors", 0),
    }
    if prior_date:
        # #774: only inside the window after midnight Central, and before `refusals` so every field a reader already
        # parses keeps its place. The counts above already include these games.
        prior_counts = (snapshot.get("priorSlate") or {}).get("counts") or {}
        status.update({"prior_date": prior_date, "prior_live": int(prior_counts.get("live") or 0),
                       "prior_resimmed": int(prior_counts.get("resimmed") or 0),
                       "prior_carried_forward": int(prior_counts.get("carried_forward") or 0),
                       "prior_skip": prior_skip or "-"})
    status.update({"refusals": snapshot.get("refusalsByReason") or {}, "bytes": size, "written": False})
    if size <= MAX_SNAPSHOT_BYTES:
        write_json_file(live_lens_snapshot_path(league), snapshot)
        status["written"] = True
    status["elapsed_s"] = round(time.monotonic() - started, 1)
    print(f"{league.upper()}_LIVE_RESIM_TICK " + " ".join(f"{k}={v}" for k, v in status.items()), flush=True)
    return status


def loop_resim_workers(env: Optional[Mapping[str, str]] = None) -> int:
    """The loop's worker count: the env when set (`resim_workers`' parse, so "0" or a bad value = the thread),
    LOOP_DEFAULT_WORKERS when absent."""
    source = env if env is not None else os.environ
    return resim_workers(source) if str(source.get(WORKERS_ENV, "") or "").strip() else LOOP_DEFAULT_WORKERS


def _loop(league: str = LEAGUE) -> None:
    while not _LOOP_STOP.is_set():
        try:
            run_live_resim_tick(league=league, workers=loop_resim_workers())
        except Exception as exc:  # noqa: BLE001
            print(f"{league.upper()}_LIVE_RESIM_TICK_ERROR {type(exc).__name__}: {str(exc)[:300]}", flush=True)
        _LOOP_STOP.wait(_interval_seconds(league=league))


def _start_loop(league: str) -> bool:
    if not live_resim_enabled(league):
        return False
    with _LOOP_LOCK:
        running = _LOOP_THREADS.get(league)
        if running is not None and running.is_alive():
            return False
        _LOOP_STOP.clear()
        thread = threading.Thread(target=_loop, args=(league,), name=f"syndicate-{league}-live-resim", daemon=True)
        _LOOP_THREADS[league] = thread
        thread.start()
        print(f"{league.upper()}_LIVE_RESIM_LOOP_STARTED interval_s={_interval_seconds(league=league)} "
              f"workers={loop_resim_workers()}", flush=True)
        return True


def start_wncaab_live_resim_loop() -> bool:
    """The women's thread, once per process, only when `wncaab_live_resim_enabled()`."""
    return _start_loop(WOMENS_LEAGUE)


def start_ncaab_live_resim_loop() -> bool:
    """Start the men's thread once per process, only when `SYNDICATE_NCAAB_LIVE_RESIM` is on. Returns whether
    THE MEN'S thread started.

    It also starts the women's thread (`start_wncaab_live_resim_loop`, its own switch), because this is the
    one call `live_lens_loop` makes for college basketball and that file belongs to another lane
    (wnba-native-live-cutover)."""
    started = _start_loop(LEAGUE)
    try:
        start_wncaab_live_resim_loop()
    except Exception as exc:  # noqa: BLE001 -- never let the women's thread stop the men's
        print(f"WNCAAB_LIVE_RESIM_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)
    return started
