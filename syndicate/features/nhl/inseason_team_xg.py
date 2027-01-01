"""NHL in-season team xG: `team_xg_<season>.csv` rebuilt from the current season as games are played.
Lane `nhl-season-inputs-in-season`.

WHY. Production projected every 2026-27 game from FROZEN 2025-26 season files: `team_xg_latest.csv` was
built 2026-08-18, `_ensure_season_inputs` only pulls missing `_latest` files, and nothing rebuilt season
inputs in-season. Team xG is the ONLY team-strength input to the game lines (`projection.project_game`;
Elo's blend weight is 0). The loaders already prefer `team_xg_<season>.csv` over `team_xg_latest.csv`
(`features/loaders.load_team_xg_map`), so writing the season file is the whole switch.

WHAT IT WRITES. Per team, an empirical-Bayes blend of last season and this season-to-date:
    rate = (W * prior + n * current) / (W + n)      n = the team's finished regular-season games
  * prior   -- `team_xg_latest.csv` exactly as production holds it (the previous full season);
  * current -- this season's play-by-play, every Fenwick shot incl. empty-net summed per game (the
    production aggregation of `scripts/build_nhl_xg_artifact.py`), scored by FROZEN_XG and put on the
    prior's scale by CURRENT_TO_PRIOR_SCALE.
MEASURED (scripts/nhl_season_inputs_experiment.py): W=10 chosen on 2024-25 (prior 2023-24), then frozen;
on 2025-26 from opening night (n=1,312, production form) blend - prior-only ML Brier -0.0033
[-0.0052, -0.0015], total MAE not worse; vs the close prior-only +0.0037 -> blend +0.0004.

FROZEN_XG. The production estimator (`shot_xg_model.featurize` + logistic), fit 2026-10-04 on 341,079
Fenwick shots of the 2023-24, 2024-25 and 2025-26 regular seasons (every one before 2026-27). On 2025-26
it ranks teams like production's own `team_xg_latest.csv` (corr 0.9987 xGF / 0.9984 xGA) at a level
3.27% higher, hence CURRENT_TO_PRIOR_SCALE = 1 / 1.0327.

NEVER RAISES. Generation must still run: any failure returns a status dict and writes nothing, so the
loaders keep reading the previous file (or `_latest`).
"""
from __future__ import annotations

import csv
import json
import math
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

BLEND_WEIGHT_GAMES = 10.0
CURRENT_TO_PRIOR_SCALE = 1.0 / 1.0327
FROZEN_XG = {
    "intercept": -0.5954893263738329,
    # order == shot_xg_model.FEATURE_NAMES: distance, angle, is_rebound, is_empty_net, shot_type_backhand,
    # _deflected, _slap, _snap, _tip-in, _wrap-around, _other, strength_PP, strength_SH
    "coef": [-0.055017, -0.017572, -0.103703, 3.993485, -0.371359, -0.591091, 0.404817, 0.358949,
             -0.828223, -0.656677, -0.194265, 0.300123, 0.029769],
}
REGULAR_SEASON = 2
FINAL_STATES = frozenset({"FINAL", "OFF"})

# --- score-adjusted team xG (game lines only; user override 2026-10-05: "ship score-adjusted xG anyway") ----
# A shot's xG is weighted by the shooter's score state, w_d = 0.5 / share_d, share_d = xG by shooters leading
# by d / (that + xG by shooters trailing by d), d clipped to [-3, 3]: trailing teams shoot more and leading teams
# less, so raw xG overstates trailing teams. H13 (lane nhl-game-lines-model, 2026-10-03) passed 4 of its 5
# pre-registered criteria and failed (d) by +0.000026 (playoff point estimate, n=82); shipped on the user's
# override. Applied ONLY to game lines (`scripts/build_nhl_artifacts._predictions_and_markets`); props and the
# season file `team_xg_<season>.csv` keep the unadjusted rates. Off switch: SYNDICATE_NHL_SCOREADJ_XG=off.
SCOREADJ_ENV = "SYNDICATE_NHL_SCOREADJ_XG"
# Frozen 2026-10-05 with FROZEN_XG on every 2023-24..2025-26 regular-season Fenwick shot (3936 games, all
# aligned). Near 1 everywhere; the leading/trailing asymmetry includes empty-net shots, as in H13.
SCORE_WEIGHTS: Dict[int, float] = {-3: 0.965, -2: 1.0354, -1: 1.0006, 0: 1.0, 1: 0.9994, 2: 0.9669, 3: 1.0376}
# 2025-26 per team (the season `team_xg_latest.csv` holds): adjusted / unadjusted xGF and xGA under SCORE_WEIGHTS
# (1312 games). The prior's adjusted rate = prior x ratio. Range 0.9969..1.0028.
PRIOR_SCOREADJ_RATIO: Dict[str, Tuple[float, float]] = {
    "ANA": (1.001, 1.0006), "BOS": (0.9996, 0.9999), "BUF": (1.0008, 0.9987), "CAR": (1.0001, 0.9997),
    "CBJ": (0.9982, 1.0009), "CGY": (0.9985, 1.0017), "CHI": (0.9995, 1.0009), "COL": (1.0011, 0.9988),
    "DAL": (1.0025, 0.9981), "DET": (1.0003, 1.0003), "EDM": (0.9993, 1.0023), "FLA": (1.0007, 0.9996),
    "LAK": (0.9997, 1.0), "MIN": (1.0004, 0.9995), "MTL": (1.0001, 1.0003), "NJD": (0.9988, 1.0013),
    "NSH": (1.0019, 0.9979), "NYI": (1.001, 0.9995), "NYR": (1.0024, 0.9969), "OTT": (1.0, 1.0012),
    "PHI": (0.9997, 0.9987), "PIT": (0.9985, 1.001), "SEA": (0.9992, 1.0002), "SJS": (0.9973, 1.0018),
    "STL": (0.9989, 1.0028), "TBL": (0.9998, 0.9994), "TOR": (1.0013, 0.9998), "UTA": (1.0002, 0.9985),
    "VAN": (1.0004, 0.9996), "VGK": (1.0016, 0.9981), "WPG": (0.9986, 1.0018), "WSH": (0.9986, 1.0008),
}

FetchJson = Callable[[str], Any]


def season_code(day: date) -> str:
    """NHL season of a calendar date: September onward belongs to the season starting that year."""
    start = day.year if day.month >= 9 else day.year - 1
    return f"{start}-{start + 1}"


def _xg(shots: list) -> List[float]:
    from syndicate.features.nhl.sim_engine.hockeysim.historical_truth import shot_xg_model as X

    out = []
    for row in X.featurize(shots):
        z = FROZEN_XG["intercept"] + sum(c * v for c, v in zip(FROZEN_XG["coef"], row))
        out.append(1.0 / (1.0 + math.exp(-z)))
    return out


def game_xg(pbp: dict) -> Optional[Tuple[str, str, float, float]]:
    """(home_abbr, away_abbr, home xGF, away xGF) for one finished game's play-by-play."""
    from syndicate.features.nhl.sim_engine.hockeysim.historical_truth import shot_xg_model as X

    home, away = pbp.get("homeTeam") or {}, pbp.get("awayTeam") or {}
    if home.get("id") is None or not pbp.get("plays"):
        return None
    shots = X.parse_play_by_play_shots(pbp)
    xs = _xg(shots)
    home_id = int(home["id"])
    hx = sum(x for s, x in zip(shots, xs) if s.team_id == home_id)
    ax = sum(x for s, x in zip(shots, xs) if s.team_id != home_id)
    return str(home.get("abbrev") or "").upper(), str(away.get("abbrev") or "").upper(), hx, ax


def home_lead_before_shots(pbp: dict) -> List[int]:
    """Home lead BEFORE each Fenwick shot `shot_xg_model.parse_play_by_play_shots` keeps (same filters, same
    order), walking every play and updating on goals (which carry the score AFTER the goal)."""
    from syndicate.features.nhl.sim_engine.hockeysim.historical_truth import shot_xg_model as X

    home_id = (pbp.get("homeTeam") or {}).get("id")
    hs = as_ = 0
    out: List[int] = []
    for pl in pbp.get("plays") or []:
        d = pl.get("details") or {}
        kept = False
        if pl.get("typeDescKey") in X._FENWICK_TYPES and d.get("eventOwnerTeamId") is not None                 and d.get("xCoord") is not None and d.get("yCoord") is not None:
            try:
                float(d["xCoord"]); float(d["yCoord"]); tid = int(d["eventOwnerTeamId"])
                kept = X._situation_state(pl.get("situationCode"), shooter_is_home=(tid == home_id)) is not None
            except (TypeError, ValueError):
                kept = False
        if kept:
            out.append(hs - as_)
        if pl.get("typeDescKey") == "goal" and d.get("homeScore") is not None:
            hs, as_ = int(d["homeScore"]), int(d["awayScore"])
    return out


def score_weight(lead: int, weights: Optional[Dict[int, float]] = None) -> float:
    w = SCORE_WEIGHTS if weights is None else weights
    return float(w.get(max(-3, min(3, int(lead))), 1.0))


def game_xg_scoreadj(pbp: dict, weights: Optional[Dict[int, float]] = None
                     ) -> Optional[Tuple[str, str, float, float, float, float]]:
    """(home, away, home xGF, away xGF, home adj xGF, away adj xGF) for one finished game; None when the
    score walk cannot be aligned 1:1 with the parsed shots (then the game counts unadjusted)."""
    from syndicate.features.nhl.sim_engine.hockeysim.historical_truth import shot_xg_model as X

    home, away = pbp.get("homeTeam") or {}, pbp.get("awayTeam") or {}
    if home.get("id") is None or not pbp.get("plays"):
        return None
    shots = X.parse_play_by_play_shots(pbp)
    xs = _xg(shots)
    leads = home_lead_before_shots(pbp)
    home_id = int(home["id"])
    hx = ax = hxa = axa = 0.0
    aligned = len(leads) == len(shots)
    for i, (s, x) in enumerate(zip(shots, xs)):
        is_home = s.team_id == home_id
        lead = (leads[i] if is_home else -leads[i]) if aligned else 0
        wx = x * (score_weight(lead, weights) if aligned else 1.0)
        if is_home:
            hx += x; hxa += wx
        else:
            ax += x; axa += wx
    return str(home.get("abbrev") or "").upper(), str(away.get("abbrev") or "").upper(), hx, ax, hxa, axa


def scoreadj_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(SCOREADJ_ENV) or "").strip().lower()
    return raw not in {"0", "off", "false", "no"}


def load_scoreadj_map(processed: Path, day: date) -> Dict[str, Tuple[float, float]]:
    """{abbr: (adj xgf60, adj xga60)} from `team_xg_scoreadj_<season>.csv`; {} when absent or switched off."""
    if not scoreadj_enabled():
        return {}
    path = Path(processed) / f"team_xg_scoreadj_{season_code(day)}.csv"
    out: Dict[str, Tuple[float, float]] = {}
    try:
        for row in csv.DictReader(path.open(encoding="utf-8")):
            out[str(row["abbr"]).upper()] = (float(row["xgf60"]), float(row["xga60"]))
    except (OSError, KeyError, ValueError):
        return {}
    return out


def _read_prior(path: Path) -> Dict[str, Tuple[float, float]]:
    out: Dict[str, Tuple[float, float]] = {}
    try:
        for row in csv.DictReader(path.open(encoding="utf-8")):
            out[str(row["abbr"]).upper()] = (float(row["xgf60"]), float(row["xga60"]))
    except (OSError, KeyError, ValueError):
        return {}
    return out


def blend(prior: Dict[str, Tuple[float, float]], current: Dict[str, Tuple[int, float, float]],
          w: float = BLEND_WEIGHT_GAMES) -> Dict[str, Tuple[float, float, int]]:
    """{abbr: (xgf60, xga60, n_current)}. current = {abbr: (n, sum xGF, sum xGA)} on the PRIOR's scale."""
    out = {}
    for team, (pf, pa) in prior.items():
        n, sf, sa = current.get(team, (0, 0.0, 0.0))
        out[team] = ((w * pf + sf) / (w + n), (w * pa + sa) / (w + n), n)
    return out


def finished_regular_games(fetch: FetchJson, *, start: date, end: date, base: str,
                           cache_dir: Optional[Path] = None) -> Tuple[List[dict], List[str]]:
    """Every finished regular-season game filed on start..end. A day at least two days old is settled,
    so its score payload is cached under `cache_dir` and never re-fetched (without this a late-season
    run would re-read ~200 days of the feed every sweep)."""
    from syndicate.features.shared.bet_status_nhl import parse_score_games

    games, unreadable = [], []
    seen = set()
    day = start
    while day <= end:
        payload = None
        cached_path = cache_dir / f"score_{day.isoformat()}.json" if cache_dir is not None else None
        settled = day <= end - timedelta(days=2)
        if settled and cached_path is not None and cached_path.exists():
            try:
                payload = json.loads(cached_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = None
        if payload is None:
            payload = fetch(f"{base}/score/{day.isoformat()}")
            if settled and cached_path is not None and parse_score_games(payload) is not None:
                cached_path.parent.mkdir(parents=True, exist_ok=True)
                cached_path.write_text(json.dumps(payload), encoding="utf-8")
        parsed = parse_score_games(payload)
        if parsed is None:
            unreadable.append(day.isoformat())
        for g in parsed or []:
            if g.get("game_type") == REGULAR_SEASON and g.get("state") in FINAL_STATES and g["game_id"] not in seen:
                seen.add(g["game_id"])
                games.append(g)
        day += timedelta(days=1)
    return games, unreadable


def _write_atomic(path: Path, rows: List[Tuple[str, float, float, int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["abbr", "xgf60", "xga60", "games"])
        for abbr, f, a, n in rows:
            w.writerow([abbr, round(f, 4), round(a, 4), n])
    os.replace(tmp, path)


STRICT_CUTOFF_ENV = "SYNDICATE_NHL_XG_STRICT_CUTOFF"


def strict_cutoff_enabled() -> bool:
    """DEFAULT OFF. On: ratings use only games dated strictly before today's ET date, so a rewrite made after
    day D's games (00:50 ET) can no longer include day D's own result (measured 2027-01-01: worth 0.0031 Brier
    in the saved raw number, `.syndicate/findings_2027-01-01_nhl_package_for_01_05.md`). The evening file people
    bet from is built before the games and is unchanged either way."""
    return str(os.environ.get(STRICT_CUTOFF_ENV) or "").strip().lower() in ("1", "true", "on", "yes")


def refresh_inseason_team_xg(artifact_root: Path, *, today: Optional[date] = None, fetch: Optional[FetchJson] = None,
                             season_start: Optional[date] = None, base: str = "https://api-web.nhle.com/v1") -> Dict[str, Any]:
    """Rebuild `<root>/data/processed/team_xg_<season>.csv` from the cached + newly finished games.
    Play-by-play is cached under `<root>/data/ingestion_cache/playbyplay_<gid>.json` (fetched once)."""
    status: Dict[str, Any] = {"wrote": False}
    try:
        if fetch is None:
            from syndicate.features.nhl.boxscore_log import fetch_json as fetch
        today_given = today is not None
        today = today or date.today()
        season = season_code(today)
        start_year = int(season[:4])
        season_start = season_start or date(start_year, 9, 15)
        processed = artifact_root / "data" / "processed"
        cache = artifact_root / "data" / "ingestion_cache"
        prior = _read_prior(processed / "team_xg_latest.csv")
        status.update(season=season, prior_teams=len(prior))
        if len(prior) < 30:
            status["reason"] = "prior team_xg_latest.csv missing or short; nothing written"
            return status
        end = today
        if strict_cutoff_enabled():
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo

            et_today = today if today_given else _dt.now(ZoneInfo("America/New_York")).date()
            end = et_today - timedelta(days=1)
            status["strict_cutoff_end"] = end.isoformat()
        games, unreadable = finished_regular_games(fetch, start=season_start, end=end, base=base, cache_dir=cache)
        status.update(finished_regular_games=len(games), unreadable_days=len(unreadable))
        current: Dict[str, List[float]] = {}
        current_adj: Dict[str, List[float]] = {}
        fetched = cached = failed = 0
        for g in games:
            gid = g["game_id"]
            path = cache / f"playbyplay_{gid}.json"
            pbp = None
            if path.exists() and path.stat().st_size > 0:
                try:
                    pbp = json.loads(path.read_text(encoding="utf-8"))
                    cached += 1
                except (OSError, ValueError):
                    pbp = None
            if pbp is None:
                pbp = fetch(f"{base}/gamecenter/{gid}/play-by-play")
                if not isinstance(pbp, dict) or not pbp.get("plays"):
                    failed += 1
                    continue
                cache.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(pbp), encoding="utf-8")
                fetched += 1
            res = game_xg_scoreadj(pbp)
            if res is None:
                failed += 1
                continue
            h, a, hx, ax, hxa, axa = res
            for team, xf, xa, xfa, xaa in ((h, hx, ax, hxa, axa), (a, ax, hx, axa, hxa)):
                e = current.setdefault(team, [0, 0.0, 0.0])
                e[0] += 1
                e[1] += xf * CURRENT_TO_PRIOR_SCALE
                e[2] += xa * CURRENT_TO_PRIOR_SCALE
                ea = current_adj.setdefault(team, [0, 0.0, 0.0])
                ea[0] += 1
                ea[1] += xfa * CURRENT_TO_PRIOR_SCALE
                ea[2] += xaa * CURRENT_TO_PRIOR_SCALE
        status.update(pbp_cached=cached, pbp_fetched=fetched, pbp_failed=failed)
        rates = blend(prior, {t: (int(v[0]), v[1], v[2]) for t, v in current.items()})
        rows = sorted((t, f, a, n) for t, (f, a, n) in rates.items())
        out = processed / f"team_xg_{season}.csv"
        _write_atomic(out, rows)
        # game-lines-only score-adjusted twin: prior x its 2025-26 ratio, blended the same way
        prior_adj = {tm: (pf * PRIOR_SCOREADJ_RATIO.get(tm, (1.0, 1.0))[0], pa * PRIOR_SCOREADJ_RATIO.get(tm, (1.0, 1.0))[1])
                     for tm, (pf, pa) in prior.items()}
        rates_adj = blend(prior_adj, {tm: (int(v[0]), v[1], v[2]) for tm, v in current_adj.items()})
        _write_atomic(processed / f"team_xg_scoreadj_{season}.csv",
                      sorted((tm, f, a_, n) for tm, (f, a_, n) in rates_adj.items()))
        status["scoreadj_written"] = True
        status.update(wrote=True, path=str(out), teams=len(rows), games_used=sum(int(v[0]) for v in current.values()) // 2,
                      max_team_games=max((int(v[0]) for v in current.values()), default=0))
    except Exception as exc:  # noqa: BLE001 -- generation must still run on the previous file
        status["reason"] = f"error={type(exc).__name__}: {exc}"
    print(f"[nhl_inseason_xg] NHL_INSEASON_TEAM_XG {json.dumps(status, sort_keys=True)}", flush=True)
    return status
