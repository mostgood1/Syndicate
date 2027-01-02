"""Generate the standalone SmartSim 2.0 NCAAF projection artifact for one week.

Writes data/ncaaf_source/data/smartsim2_projections_{season}_wk{week}.csv,
one row per FBS-vs-FBS game on the current engine's own schedule for that
week (read from the predicted-totals snapshot, so SmartSim only ever
projects games the legacy engine already covers).

This script does not modify SmartSim 2.0 or the legacy engine -- it only
calls syndicate.features.football.sim_engine.smartsim2 as a library, using
NCAAF_CALIBRATION_PROFILE exactly as shipped.

Usage:
  python scripts/generate_smartsim2_ncaaf_projections.py --season 2025 --week 8
  # Requires CFBD_API_KEY in environment (team ratings, real game ids).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from datetime import timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.football.sim_engine.smartsim2.contracts import SmartSim2SimulationInput
from syndicate.features.football.sim_engine.smartsim2.game_simulator import simulate_game
from syndicate.features.football.sim_engine.smartsim2.ncaaf_calibration_profile import NCAAF_CALIBRATION_PROFILE
from syndicate.features.football.sim_engine.smartsim2.ncaaf_calibration_profile import NCAAF_CALIBRATION_PROFILE_METADATA
from syndicate.features.ncaaf.cfbd_backoff import call_with_retry
from syndicate.features.ncaaf.cfbd_quota_latch import (
    QuotaExhausted,
    note_quota_exhausted,
    raise_if_latched,
)
from syndicate.features.ncaaf.smartsim2_projection import SmartSimNcaafProjection
from syndicate.features.shared.football_segment_distributions import FootballSegmentAccumulator
from syndicate.features.shared.football_segment_distributions import segment_distributions_enabled
from syndicate.features.shared.football_segment_distributions import write_segment_distributions_artifact
from syndicate.features.ncaaf.smartsim2_projection import write_projection_artifact
from syndicate.features.ncaaf.sources import default_ncaaf_source_root

DATA_ROOT = default_ncaaf_source_root() / "data"
ENHANCED_CSV = DATA_ROOT / "college_football_schedule_2025_predicted_totals_enhanced.csv"

CFBD_API_BASE = "https://api.collegefootballdata.com"
CFBD_ENV_VARS = ("CFBD_API_KEY", "COLLEGEFOOTBALLDATA_API_KEY", "COLLEGE_FOOTBALL_DATA_API_KEY")
SEEDS_PER_GAME = 300
PROFILE_NAME = "ncaaf_v2"


def _api_key() -> str:
    for env_var in CFBD_ENV_VARS:
        value = os.environ.get(env_var)
        if value:
            return value
    raise RuntimeError("Missing CFBD API key. Set CFBD_API_KEY, COLLEGEFOOTBALLDATA_API_KEY, or COLLEGE_FOOTBALL_DATA_API_KEY.")


def _classify_cfbd_error(exc: BaseException) -> tuple[int | None, object] | None:
    """`(status, Retry-After)` for an HTTP error, or None to re-raise as-is.

    Only `HTTPError` carries a status. A bare `URLError` (DNS, connection
    refused) deliberately falls through to None: it is not the throttle this
    backoff exists for, and retrying it here would delay a real outage behind
    three minutes of sleeping.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return getattr(exc, "code", None), (exc.headers or {}).get("Retry-After")
    return None


def _cfbd_get(path: str, params: dict[str, object]) -> object:
    """One CFBD GET, retried on 429/5xx per `ncaaf/cfbd_backoff.py`.

    THE 429 THAT MADE THIS NECESSARY was not on the path this script's usage
    line advertises: week 1 has no in-season PPA, so `load_ppa_ratings_asof`
    falls back to the PRIOR season and issues a second `/ppa/teams` call. That
    is the one that was throttled, ~30 times over 2h45m on 2026-08-29, leaving
    the projection artifact three days stale.
    """
    # THE MONTHLY QUOTA IS NOT A THROTTLE AND MUST NOT BE RETRIED LIKE ONE.
    # Measured 2026-08-31: this script relaunched HOURLY for days against a
    # quota CFBD had already said was gone, because a failed run leaves the
    # artifact stale and the staleness trigger refires every tick
    # (`interval_seconds=86400`, firing ~24x that). `raise_if_latched` makes
    # this fail in microseconds with NO request until the month rolls.
    raise_if_latched(f"GET {path}", log=lambda message: print(message, flush=True))

    query = "&".join(f"{key}={value}" for key, value in params.items())
    url = f"{CFBD_API_BASE}{path}?{query}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {_api_key()}", "User-Agent": "syndicate-smartsim2-shadow/1.0"})

    def _once() -> object:
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # THE BODY IS THE DISCRIMINATOR, NOT THE STATUS. A short-window
            # throttle and an exhausted monthly quota are both 429 and need
            # opposite responses, so an unrecognised 429 falls through to
            # `cfbd_backoff`'s retries exactly as before.
            if getattr(exc, "code", None) == 429:
                try:
                    body = exc.read().decode("utf-8", "replace")
                except Exception:
                    body = ""
                if note_quota_exhausted(body, log=lambda message: print(message, flush=True)):
                    # ABANDON THE LADDER, do not merely record the latch.
                    #
                    # MEASURED in production 2026-08-31 05:16:39-05:16:58: FIVE
                    # `LATCH_SET` lines at 2s/5s/10s gaps -- exactly
                    # `MAX_ATTEMPTS`. The latch was set by the first 429 and the
                    # four retries behind it still went out, because
                    # `raise_if_latched` is checked once BEFORE
                    # `call_with_retry` and never again inside it. On the run
                    # that DISCOVERS the exhaustion the latch was saving zero
                    # calls.
                    #
                    # `QuotaExhausted` is not an `HTTPError`, so
                    # `_classify_cfbd_error` returns None and `call_with_retry`
                    # re-raises immediately instead of sleeping and retrying a
                    # limit it has just been told about. It is also the type
                    # `load_ppa_ratings` already catches to fall back to cache,
                    # so the discovering run now gets the stale-cache path too.
                    raise QuotaExhausted(
                        "CFBD monthly quota exhausted (first 429 of this run); "
                        "abandoning the retry ladder."
                    ) from exc
            raise

    return call_with_retry(
        _once,
        classify=_classify_cfbd_error,
        describe=f"GET {path}",
        # `print`, not `logging`: `logger.info` never reaches Render's log
        # collector, and a backoff nobody can see is indistinguishable from a
        # hang. See CLAUDE.md.
        log=lambda message: print(message, flush=True),
    )


def norm(name: str) -> str:
    text = (name or "").strip().lower()
    text = text.replace("state", "st").replace("&", "and")
    text = re.sub(r"[^a-z0-9 ]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def load_engine_schedule(season: int, week: int) -> list[dict[str, str]]:
    """Rows for this season/week from the legacy engine's predicted-totals CSV.

    RETURNS EMPTY WHEN THE FILE IS ABSENT, DELIBERATELY. `#445`.

    `games_from_cfbd_when_engine_schedule_empty` below is the intended handling
    for a season this file does not cover, and its own docstring says so: "a
    single, non-season-partitioned file that is only ever refreshed for the
    engine's own season". `main` already calls it on an empty result. But this
    function OPENED the path unguarded, so an absent file raised
    FileNotFoundError and killed the run before that fallback could engage --
    the fallback has been unreachable for exactly the case it was written for.

    Measured 2026-08-16 on refresh-worker: every launch for season=2026 week=1
    died here on
    `.../ncaaf_source/data/college_football_schedule_2025_predicted_totals_enhanced.csv`,
    and the staleness gate relaunched it indefinitely
    (`SEASON_PROJECTION_ARTIFACT_MISSING sport=ncaaf ... since_launch_seconds=2866`).
    All 278 of these files in the checkout are season 2025; there is no 2026 one
    and nothing writes one.

    NOTE THE FILENAME IS PINNED TO 2025 WHILE THE FILTER BELOW IS SEASON-AWARE.
    That is left alone on purpose: pointing it at a 2026 file would be worse, not
    better, because no such file exists and inventing one would rate the 2026
    season from 2025 predicted totals. CFBD is the correct source for a season
    the legacy engine never covered.
    """
    if not ENHANCED_CSV.is_file():
        # Attributable, not silent: "no rows for this week" and "the file is not
        # there at all" are different facts, and the caller's fallback log line
        # cannot tell them apart on its own.
        print(
            f"ENGINE_SCHEDULE_ABSENT path={ENHANCED_CSV} season={season} week={week} "
            "-- falling back to CFBD games",
            flush=True,
        )
        return []
    with ENHANCED_CSV.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row.get("week") == str(week) and row.get("season") == str(season)]
    return rows


def _cached_games(season: int, week: int) -> list[dict] | None:
    """`/games` from the historical-truth cache the loader already maintains.

    THE SECOND OF TWO CFBD CALLS THIS SCRIPT CANNOT AVOID -- and unlike SP+,
    this one HAS a local equivalent. `historical_truth/games_<season>.json.gz`
    is CREATED by `ncaaf_historical_loader.ensure_games_cached` and REFRESHED by
    `ncaaf_historical_loader.refresh_games_cache`, which `main()` calls; for 2026
    it holds 888 rows covering weeks 1-13 and 15.

    THE PREVIOUS VERSION OF THIS PARAGRAPH SAID `ensure_games_cached` REFRESHED
    IT. It does not and never did -- it returns early on `path.exists()`. That
    one word is why nobody went looking: the file was written 2026-07-21 and
    still read `completed: False` on 888 of 888 games six weeks later, which
    pinned `ncaaf_target_week` to 1 and the whole board to week 1. The week span
    was wrong too (1-6, measured as 1-13 and 15), from reading the row count and
    guessing the range.

    Measured 2026-08-27: with the CFBD quota exhausted, BOTH `/games` and
    `/ratings/sp` returned HTTP 429 and projections could not regenerate at all.
    Serving the schedule from disk reduces the hard dependency to exactly ONE
    endpoint, so a single successful SP+ fetch is all a regeneration needs.

    Returns None (not an empty list) when the cache is absent or unusable, so
    the caller falls through to the API rather than treating "no cache" as
    "no games" -- an empty schedule would silently produce zero projections.
    """
    # The loader's own cache dir (the data root), so this reads the copy that
    # `refresh_games_cache` keeps current rather than the git-tracked seed.
    try:
        from syndicate.features.football.sim_engine.smartsim2.historical_truth.ncaaf_historical_loader import (
            DEFAULT_CACHE_DIR as _games_cache_dir,
        )
    except Exception:
        _games_cache_dir = Path(__file__).resolve().parents[1] / "data" / "ncaaf_source" / "historical_truth"
    path = Path(_games_cache_dir) / f"games_{season}.json.gz"
    if not path.exists():
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return None
    rows = payload if isinstance(payload, list) else (payload.get("data") if isinstance(payload, dict) else None)
    if not isinstance(rows, list):
        return None
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            if int(row.get("week") or 0) != int(week):
                continue
        except (TypeError, ValueError):
            continue
        # Regular season only, matching the API call's own params.
        if str(row.get("seasonType") or "regular").lower() != "regular":
            continue
        out.append(row)
    return out or None


def _postseason_games_for_week(season: int, week: int) -> list[dict] | None:
    """The bowls/CFP rows when `week` is the postseason's VIRTUAL week; None otherwise (lane ncaaf-bowls).

    DEFAULT OFF: without `SYNDICATE_NCAAF_POSTSEASON` this returns None before reading anything.
    """
    from syndicate.features.ncaaf.postseason import is_postseason_row, postseason_enabled

    if not postseason_enabled():
        return None
    try:
        from syndicate.features.football.sim_engine.smartsim2.historical_truth.ncaaf_historical_loader import (
            load_games_season,
        )

        rows = [r for r in load_games_season(season) if is_postseason_row(r) and int(r.get("week") or 0) == int(week)]
    except Exception:  # noqa: BLE001 - an unreadable schedule falls through to the regular path
        return None
    return rows or None


def load_cfbd_games(season: int, week: int) -> dict[tuple[str, str], dict]:
    postseason = _postseason_games_for_week(season, week)
    if postseason is not None:
        print(f"[games] season={season} week={week} source=postseason_cache rows={len(postseason)}", flush=True)
        return {(norm(g.get("homeTeam", "")), norm(g.get("awayTeam", ""))): g for g in postseason}
    cached = _cached_games(season, week)
    if cached is not None:
        print(f"[games] season={season} week={week} source=cache rows={len(cached)}", flush=True)
        payload: object = cached
    else:
        payload = _cfbd_get("/games", {"year": season, "week": week, "seasonType": "regular", "classification": "fbs"})
        print(f"[games] season={season} week={week} source=api", flush=True)
    index: dict[tuple[str, str], dict] = {}
    if isinstance(payload, list):
        for game in payload:
            index[(norm(game.get("homeTeam", "")), norm(game.get("awayTeam", "")))] = game
    return index


def _ppa_cache_path(season: int) -> Path:
    root = str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip()
    base = Path(root) if root else Path(__file__).resolve().parents[1] / "data"
    return base / "ncaaf_source" / "historical_truth" / f"ppa_teams_{season}.json.gz"


def _read_ppa_cache(season: int) -> tuple[list, float] | None:
    """`(rows, age_seconds)` from the local PPA cache, or None."""
    path = _ppa_cache_path(season)
    if not path.exists():
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
        rows = payload.get("rows") if isinstance(payload, dict) else payload
        if not isinstance(rows, list) or not rows:
            return None
        written = float((payload or {}).get("written_epoch") or 0.0) if isinstance(payload, dict) else 0.0
        age = max(0.0, time.time() - written) if written else float("inf")
        return rows, age
    except Exception:
        return None


def _write_ppa_cache(season: int, rows: list) -> None:
    """Best effort. A cache that cannot be written must not fail the run."""
    if not rows:
        return
    try:
        path = _ppa_cache_path(season)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as handle:
            json.dump({"written_epoch": time.time(), "season": season, "rows": rows}, handle)
        tmp.replace(path)
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[ppa] CACHE_WRITE_FAILED season={season} {type(exc).__name__}", flush=True)


# How old a cached PPA may be before we prefer a fresh fetch. PPA is a
# season-aggregate that moves as games are played, so a day is the natural
# grain -- the artifact this feeds regenerates daily by design
# (`interval_seconds=86400`).
_PPA_CACHE_FRESH_SECONDS = 86400.0

# The last PPA age actually used, in hours, or None when the fetch was fresh.
# Read by `main` to stamp provenance into the output CSV: a cached rating that
# cannot be told apart from a fresh one is the failure this whole file's
# `rating_source` column exists to prevent.
PPA_CACHE_AGE_HOURS: float | None = None


def load_ppa_ratings(season: int) -> dict[str, dict]:
    """Season-aggregate PPA, from cache when fresh and from cache when the
    quota is gone.

    `/ppa/teams` WAS THE LAST HARD CFBD DEPENDENCY IN A REGENERATION. `/games`
    has been served from `historical_truth` since `514d5ed4` and `/ratings/sp`
    is cached, so this one endpoint was the difference between "regenerates"
    and "dies" for the whole NCAAF projection artifact. Measured 2026-08-31:
    the artifact had been stale 4.25 days and every hourly attempt died here.

    THE STALE FALLBACK IS THE POINT, AND IT MUST ANNOUNCE ITSELF. When the
    quota is exhausted the choice is not "fresh PPA vs cached PPA", it is
    "cached PPA vs NO PROJECTIONS AT ALL" -- and a week-old season aggregate is
    a far better input than nothing. But a silent stale read is how a cached
    number gets mistaken for a measured one, so the age is logged AND stamped
    into `rating_source` on every row it produces.
    """
    global PPA_CACHE_AGE_HOURS
    PPA_CACHE_AGE_HOURS = None

    cached = _read_ppa_cache(season)
    if cached is not None and cached[1] <= _PPA_CACHE_FRESH_SECONDS:
        rows, age = cached
        PPA_CACHE_AGE_HOURS = round(age / 3600.0, 1)
        print(f"[ppa] season={season} source=cache age_hours={PPA_CACHE_AGE_HOURS} rows={len(rows)}", flush=True)
        payload: object = rows
    else:
        try:
            payload = _cfbd_get("/ppa/teams", {"year": season, "excludeGarbageTime": "true"})
            print(f"[ppa] season={season} source=api", flush=True)
            if isinstance(payload, list):
                _write_ppa_cache(season, payload)
        except QuotaExhausted:
            # The quota is KNOWN gone -- distinct from a network failure, which
            # is why the latch raises its own type. Serve the stale cache and
            # say how stale, or re-raise if there is nothing to serve.
            if cached is None:
                print(f"[ppa] season={season} source=none reason=quota_exhausted_and_cache_empty", flush=True)
                raise
            rows, age = cached
            PPA_CACHE_AGE_HOURS = round(age / 3600.0, 1)
            print(
                f"[ppa] season={season} source=cache_stale age_hours={PPA_CACHE_AGE_HOURS} "
                f"rows={len(rows)} reason=quota_exhausted -- STALE, and stamped into rating_source",
                flush=True,
            )
            payload = rows

    index: dict[str, dict] = {}
    if isinstance(payload, list):
        for row in payload:
            index[norm(row.get("team", ""))] = row
    return index


# Minimum prior games before a team's as-of PPA is trusted. Below this the
# team falls back to the prior season rather than being rated on two games --
# and it is reported as fallback, never silently averaged.
_MIN_ASOF_GAMES = 3


# (season, week) -> rows. `load_ppa_ratings_asof` and the in-season blend read
# the SAME weeks in one run; without this the blend would double the run's
# `/ppa/games` calls. Process-local: every run starts empty.
_PPA_GAMES_WEEK_MEMO: dict[tuple[int, int], list[dict]] = {}


def load_ppa_games_week(season: int, week: int) -> list[dict]:
    key = (int(season), int(week))
    if key not in _PPA_GAMES_WEEK_MEMO:
        _PPA_GAMES_WEEK_MEMO[key] = _load_ppa_games_week_uncached(season, week)
    return _PPA_GAMES_WEEK_MEMO[key]


def _load_ppa_games_week_uncached(season: int, week: int) -> list[dict]:
    """Per-GAME PPA for one REGULAR-SEASON week.

    `seasonType=regular` IS LOAD-BEARING AND ITS ABSENCE IS A WORSE LEAK THAN
    THE ONE THIS FILE EXISTS TO FIX. Without it, `/ppa/games?week=1` returns
    regular week 1 AND the postseason's "week 1" -- the College Football Playoff.
    Measured 2026-08-19: Ohio State came back with FIVE rows for 2024 week 1,
    one against Akron (the real week-1 game) and four against Texas, Notre Dame,
    Oregon and Tennessee, all played the following JANUARY. Aggregating
    "weeks < 8" was therefore importing games from months AFTER the target week,
    which is strictly worse than the season-aggregate leak it replaced.

    The tell was an impossible count, not a failing test: 10 prior games through
    week 7 for a team that plays once a week, and 231 rows in week 1 against
    ~100-127 in every other week. A postseason row is otherwise indistinguishable
    from a regular one -- same shape, same fields, plausible values.
    """
    payload = _cfbd_get("/ppa/games", {
        "year": season, "week": week,
        "seasonType": "regular", "excludeGarbageTime": "true",
    })
    return [row for row in (payload if isinstance(payload, list) else [])
            if str(row.get("seasonType") or "regular") == "regular"]


def load_ppa_ratings_asof(season: int, week: int) -> tuple[dict[str, dict], str]:
    """Team PPA aggregated over weeks STRICTLY BEFORE `week`.

    WHY THIS REPLACES `/ppa/teams`. That endpoint returns season-aggregate PPA --
    its own docstring below says so -- which for a completed season includes the
    game being predicted. Measured 2026-08-19 over 558 games of 2024:

        r(full-season PPA differential, margin) = 0.663   <- leaked
        r(as-of      PPA differential, margin) = 0.487   <- this function

    a 0.176 gap, inflating apparent skill by 36%. The as-of value sits in the
    0.3-0.5 band expected of honest prior form, which is the same frame that
    caught the NFL in-game leak at r = 0.988.

    AND THE OBVIOUS FIX IS A SILENT NO-OP, which is why this takes the longer
    route. `/ppa/teams` ACCEPTS `week=N` AND IGNORES IT -- measured, identical
    134 rows and identical 0.42 for Ohio State with and without `week=5`. Adding
    a week parameter there yields the same leaked number, a clean diff and a
    false all-clear. `/ppa/games` is the only week-scoped source.

    Returns the SAME SHAPE as `/ppa/teams` ({"offense": {"overall": x}, ...})
    so `offense_defense_rating` is unchanged.

    Cost: week-1 CFBD calls instead of 1. CFBD is not the OddsAPI budget and a
    full season is ~15 calls.
    """
    offs: dict[str, list[float]] = {}
    defs: dict[str, list[float]] = {}
    for wk in range(1, max(1, int(week))):
        for row in load_ppa_games_week(season, wk):
            team = row.get("team")
            o = (row.get("offense") or {}).get("overall")
            d = (row.get("defense") or {}).get("overall")
            if team is None or o is None or d is None:
                continue
            offs.setdefault(norm(team), []).append(float(o))
            defs.setdefault(norm(team), []).append(float(d))

    index: dict[str, dict] = {}
    for key, values in offs.items():
        if len(values) < _MIN_ASOF_GAMES:
            continue
        index[key] = {
            "offense": {"overall": sum(values) / len(values)},
            "defense": {"overall": sum(defs[key]) / len(defs[key])},
            "_asof_games": len(values),
        }
    if index:
        return index, f"cfbd_ppa_asof_{season}_through_wk{int(week) - 1}"

    # No usable in-season history (week 1, or a season that has not started).
    # The prior season's FULL aggregate is a legitimate preseason proxy and is
    # not a leak: it contains no information about the season being predicted.
    prior = load_ppa_ratings(season - 1)
    if prior:
        return prior, f"cfbd_ppa_season_{season - 1}_fallback_for_{season}"
    return {}, f"cfbd_ppa_asof_{season}_unavailable"


def load_ppa_ratings_with_fallback(season: int) -> tuple[dict[str, dict], str]:
    """PPA ratings are season-aggregate stats computed from games actually
    played that season -- for the first week(s) of a brand-new season, CFBD
    has nothing yet (confirmed empty for a pre-season 2026 request). Fall
    back to the prior season's final ratings as a preseason proxy for team
    strength, same idea real prediction systems use for week 1 of a new
    season. The fallback is whole-index (not per-team): PPA data for a
    season is either fully populated (games have been played) or entirely
    empty (none have), not partially populated.
    """
    index = load_ppa_ratings(season)
    if index:
        return index, f"cfbd_ppa_season_{season}"
    fallback_index = load_ppa_ratings(season - 1)
    if fallback_index:
        return fallback_index, f"cfbd_ppa_season_{season - 1}_fallback_for_{season}"
    return index, f"cfbd_ppa_season_{season}"


# SP+ -> engine-rating scale. CALIBRATED EMPIRICALLY, not derived.
#
# `build_drive_priors` does `clamp(0.5 + rating, 0.05, 0.95)`, so a rating
# outside about +/-0.45 CLAMPS. SP+ component ratings are points-per-game in the
# 10-40 band, so passing them raw would clamp every team to 0.95 and destroy
# exactly the discrimination they are here to provide.
#
# The divisor converts a centred SP+ component into that band. It is set so the
# projected margin SD across a real slate lands near the market's, which is the
# only defensible target: the model should be LESS dispersed than realised
# margins (SD ~20.4, that gap is game-day variance) and about as dispersed as
# the market (SD ~14.5).
SP_RATING_SCALE = 10.0

# THE TOTAL-LEVEL SHRINK lives in ONE place, `syndicate/features/ncaaf/total_level.py`,
# because the live re-sim applies the same lambda and two copies of a constant
# drift. The names are re-exported here for this module's callers and tests.
from syndicate.features.ncaaf.total_anchor import PILOT_SEEDS as _CLOSE_ANCHOR_PILOT_SEEDS  # noqa: E402
from syndicate.features.ncaaf.total_anchor import anchor_alpha as _close_anchor_alpha  # noqa: E402
from syndicate.features.ncaaf.total_anchor import apply_offense_shift as _apply_close_anchor  # noqa: E402
from syndicate.features.ncaaf.total_anchor import solve_offense_shift as _solve_close_anchor  # noqa: E402
from syndicate.features.ncaaf.total_anchor import apply_margin_shift as _apply_margin_anchor  # noqa: E402
from syndicate.features.ncaaf.total_anchor import margin_anchor_alpha as _margin_anchor_alpha  # noqa: E402
from syndicate.features.ncaaf.total_anchor import solve_margin_shift as _solve_margin_anchor  # noqa: E402
from syndicate.features.ncaaf import total_target as _total_target  # noqa: E402
from syndicate.features.shared.football_shape_output import ShapeAccumulator, shape_enabled  # noqa: E402
from syndicate.features.ncaaf.total_level import (  # noqa: E402
    NCAAF_TOTAL_LEVEL_SHRINK,
    shrink_rating_level,
    total_level_shrink as _total_level_shrink,
)

# Set from --refresh-sp-cache. Module-level because `load_sp_ratings` is called
# from other scripts (the re-fit harnesses import it directly) that have no
# argparse of their own and should get the cached path by default.
_SP_CACHE_REFRESH = False


def sp_ratings_cache_path(season: int) -> Path:
    """Beside the other CFBD caches this repo already keeps."""
    override = str(os.environ.get("SYNDICATE_SP_RATINGS_CACHE_DIR") or "").strip()
    base = Path(override) if override else (Path(__file__).resolve().parents[1] / "data" / "ncaaf_source" / "historical_truth")
    return base / f"sp_ratings_{season}.json"


def _read_sp_cache(path: Path) -> dict[str, tuple[float, float]]:
    """Never raises: a corrupt cache behaves exactly as if it were absent."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    teams = raw.get("teams") if isinstance(raw, dict) else None
    if not isinstance(teams, dict):
        return {}
    out: dict[str, tuple[float, float]] = {}
    for team, pair in teams.items():
        try:
            out[str(team)] = (float(pair[0]), float(pair[1]))
        except Exception:
            continue
    return out


# ---------------------------------------------------------------------------
# SP+ IN-SEASON REFRESH. Lane `ncaaf-sim-inseason-ratings`, 2026-09-18.
# ---------------------------------------------------------------------------
#
# THE DEFECT. The cache above is keyed by SEASON and nothing re-fetched it:
# `--refresh-sp-cache` is the only way in and the refresh-worker never passes
# it. Measured 2026-09-18: the git-tracked `sp_ratings_2026.json` carried
# `fetched_at 2026-09-05T21:43Z`, and a live `/ratings/sp?year=2026` the same
# day had moved EVERY one of the 105 name-matched teams (max 4.5 pts on a
# component). Week 3 was priced on a two-week-old rating of a season whose
# whole point, in-season, is that the rating moves.
#
# THE SECOND DEFECT, which would have made a naive fix inert. The live re-sim
# (`run_refresh_worker._ncaaf_sp_ratings_index`) mirrors whatever
# `load_sp_ratings` returned through `_write_sp_cache`, and `_write_sp_cache`
# stamped `fetched_at = now`. So a stale copy was RE-STAMPED AS NEW once a day,
# and an age rule reading `fetched_at` would have called a two-week-old rating
# "fresh" forever. `fetched_at` now means "when CFBD answered", carried through
# a rewrite by `_SP_PROVENANCE`; a copy that cannot vouch for that meaning
# (`fetched_at_source` absent -- every file written before this change) is
# treated as UNKNOWN AGE, which is STALE: unknown must not default permissive.

# How old the best cached copy of the CURRENT season may be before a re-fetch.
# SP+ is republished weekly; six days keeps each slate at most one update
# behind, for one CFBD call a week.
SP_RATINGS_MAX_AGE_SECONDS = 6 * 86400.0

# A failed or refused refresh is not retried inside this window. Same number,
# same reason as `ncaaf_historical_loader._GAMES_REFRESH_RETRY_SECONDS`: the
# generator relaunches hourly while its artifact is stale, and a non-quota
# failure (500, DNS) never trips `cfbd_quota_latch`, so without a throttle this
# path would be the per-tick hammer the latch exists to stop.
SP_RATINGS_REFRESH_RETRY_SECONDS = 6 * 3600.0

# The value of `fetched_at_source` that makes `fetched_at` trustworthy as the
# moment CFBD answered. Anything else is a legacy or re-stamped copy.
_SP_FETCHED_AT_VERIFIED = "cfbd_fetch"

# season -> (index, fetched_at, verified) for the copy `load_sp_ratings` last
# returned. Read by `_write_sp_cache` so a caller that mirrors that index (the
# live re-sim) writes the ORIGINAL fetch time, not the time of the copy.
_SP_PROVENANCE: dict[int, tuple[dict[str, tuple[float, float]], str | None, bool]] = {}


def _utc_iso(epoch: float) -> str:
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat()


def _parse_fetched_at(value: object) -> float | None:
    """Epoch seconds for an ISO timestamp, or None. A naive value is UTC."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def current_ncaaf_season(now: float) -> int:
    """The season a moment belongs to: August-December is that year's season,
    January-July the previous one's (bowls, then the offseason)."""
    moment = datetime.fromtimestamp(float(now), tz=timezone.utc)
    return moment.year if moment.month >= 8 else moment.year - 1


def sp_ratings_durable_path(season: int) -> Path:
    """Where a REFRESHED copy is written: the mounted disk, when there is one.

    The SAME path `run_refresh_worker._ncaaf_sp_ratings_durable_path` reads for
    the live re-sim -- `default_ncaaf_source_root()` is
    `$SYNDICATE_NCAAF_SOURCE_ROOT`, else `$SYNDICATE_DATA_ROOT/ncaaf_source`,
    else the checkout -- and the path `HOT_ARTIFACT_PATTERNS` allowlists
    (`ncaaf_source/historical_truth/sp_ratings_*.json`). `sp_ratings_cache_path`
    resolves off `__file__`, i.e. Render's EPHEMERAL checkout, which every
    deploy resets to the git copy; a refresh written there would be undone
    several times a day.

    `SYNDICATE_SP_RATINGS_CACHE_DIR`, when set, pins every SP+ read and write to
    that one directory. It is the tests' isolation knob, and an override that
    left a second, real directory in play would not isolate anything.
    """
    if str(os.environ.get("SYNDICATE_SP_RATINGS_CACHE_DIR") or "").strip():
        return sp_ratings_cache_path(season)
    try:
        return default_ncaaf_source_root() / "historical_truth" / f"sp_ratings_{season}.json"
    except Exception:  # noqa: BLE001 - a misconfigured root must not stop a run
        return sp_ratings_cache_path(season)


def _sp_cache_candidates(season: int) -> list[Path]:
    """Every place a JSON copy of this season's SP+ may live, durable first."""
    out: list[Path] = []
    seen: set[str] = set()
    for path in (sp_ratings_durable_path(season), sp_ratings_cache_path(season)):
        try:
            key = str(path.resolve())
        except Exception:  # noqa: BLE001
            key = str(path)
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out


def _read_sp_cache_record(path: Path) -> dict | None:
    """`{index, fetched_at, fetched_epoch, verified, path}`, or None. Never raises."""
    index = _read_sp_cache(path)
    if not index:
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        raw = {}
    fetched_at = raw.get("fetched_at") if isinstance(raw, dict) else None
    verified = isinstance(raw, dict) and raw.get("fetched_at_source") == _SP_FETCHED_AT_VERIFIED
    return {
        "index": index,
        "fetched_at": str(fetched_at) if fetched_at else None,
        "fetched_epoch": _parse_fetched_at(fetched_at),
        "verified": bool(verified),
        "path": path,
    }


def _best_sp_cache(season: int) -> dict | None:
    """The copy with the NEWEST `fetched_at`; a copy with none ranks last.

    Ties go to the earlier candidate, i.e. the durable copy. On Render two
    copies exist by construction -- the git copy in the checkout and the
    refreshed one on the mounted disk -- and a fixed order would keep serving
    whichever it names first, so the order is by what each copy says of itself.
    """
    best: dict | None = None
    for path in _sp_cache_candidates(season):
        record = _read_sp_cache_record(path)
        if record is None:
            continue
        if best is None:
            best = record
            continue
        mine, theirs = record["fetched_epoch"], best["fetched_epoch"]
        if mine is not None and (theirs is None or mine > theirs):
            best = record
    return best


def _sp_index_from_payload(payload: object) -> dict[str, tuple[float, float]]:
    """`/ratings/sp` rows -> `{norm(team): (offense, defense)}`; sentinel dropped."""
    index: dict[str, tuple[float, float]] = {}
    if isinstance(payload, list):
        for row in payload:
            if not isinstance(row, dict):
                continue
            team = row.get("team")
            if not team or team == "nationalAverages":
                continue
            off = (row.get("offense") or {}).get("rating")
            dfn = (row.get("defense") or {}).get("rating")
            if off is None or dfn is None:
                continue
            index[norm(team)] = (float(off), float(dfn))
    return index


def _write_sp_cache(
    path: Path,
    season: int,
    index: dict[str, tuple[float, float]],
    *,
    fetched_at: str | None = None,
) -> bool:
    """Atomic write; True on success. Never raises.

    `fetched_at` given -> the caller holds a fresh CFBD answer and says when.
    Omitted -> this is a COPY of something already loaded (the live re-sim's
    mirror is the caller that matters), so the loaded copy's own `fetched_at`
    and verification are carried across unchanged. Only an index nobody loaded
    here falls back to `now`, and that stamp is written UNVERIFIED.
    """
    if fetched_at is not None:
        stamp: str | None = fetched_at
        verified = True
    else:
        provenance = _SP_PROVENANCE.get(int(season))
        if provenance is not None and provenance[0] == index:
            stamp, verified = provenance[1], provenance[2]
        else:
            stamp, verified = datetime.now(timezone.utc).isoformat(), False
    document: dict[str, object] = {
        "season": season,
        "fetched_at": stamp,
        "source": "cfbd /ratings/sp",
        "teams": {k: [v[0], v[1]] for k, v in sorted(index.items())},
    }
    if verified:
        document["fetched_at_source"] = _SP_FETCHED_AT_VERIFIED
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_text(json.dumps(document, indent=1, sort_keys=True), encoding="utf-8")
        # `replace`, not a direct write: the live re-sim reads this file from
        # the same service, and a half-written JSON reads as ABSENT there
        # (`_read_sp_cache` never raises) for no reason at all.
        tmp.replace(path)
        return True
    except Exception as exc:
        print(f"[sp_ratings] cache write failed ({type(exc).__name__}) -- continuing without it", flush=True)
        return False


def _sp_refresh_marker_path(season: int) -> Path:
    return sp_ratings_durable_path(season).with_name(f"sp_ratings_{season}.refresh_attempt")


def _fetch_sp_payload(season: int) -> object:
    """The one CFBD call, through the latch and the retry ladder (`_cfbd_get`)."""
    return _cfbd_get("/ratings/sp", {"year": season})


def refresh_sp_ratings_cache(
    season: int,
    *,
    now: float | None = None,
    fetch=None,
    publish=None,
) -> dict[str, object]:
    """Re-fetch the CURRENT season's SP+ when the best cached copy is > 6 days old.

    Never raises; returns a status dict whose `status` is one of:

      fresh                  best copy is verified and younger than 6 days
      not_current_season     never re-fetched: a past season's SP+ is FINAL
                             (and leaky -- `[ncaaf-ratings-leak]`), a future
                             one's does not exist yet
      throttled              an attempt was made < 6 h ago
      fetch_failed           any exception, including `QuotaExhausted`
      short_payload_refused  fewer teams than the copy already held (or none)
      write_failed           the fetch was good and the disk refused it
      refreshed              written to `sp_ratings_durable_path` and published

    The four rules of `ncaaf_historical_loader.refresh_games_cache`, each a
    failure worse than the staleness it replaces: through the quota latch (the
    default `fetch` is `_cfbd_get`); never clobber a good copy with a short one;
    stale beats blank (every failure leaves the existing copies in place and
    `load_sp_ratings` keeps serving them); throttled on failure, the marker
    stamped BEFORE the call so a run killed mid-fetch still counts.
    """
    now = time.time() if now is None else float(now)
    fetch = fetch or _fetch_sp_payload
    best = _best_sp_cache(season)
    held = len(best["index"]) if best else 0
    status: dict[str, object] = {
        "season": season,
        "fetched_at": best["fetched_at"] if best else None,
        "teams": held,
    }

    if int(season) != current_ncaaf_season(now):
        return {"status": "not_current_season", **status}

    age = None
    if best and best["verified"] and best["fetched_epoch"] is not None:
        age = now - float(best["fetched_epoch"])
    if age is not None and age < SP_RATINGS_MAX_AGE_SECONDS:
        return {"status": "fresh", **status, "age_hours": round(age / 3600.0, 1)}
    status["age_hours"] = round(age / 3600.0, 1) if age is not None else "unverified"

    marker = _sp_refresh_marker_path(season)
    try:
        last_attempt = float(marker.read_text(encoding="utf-8").strip())
    except Exception:  # noqa: BLE001 - absent or unparseable means "never attempted"
        last_attempt = None
    if last_attempt is not None and 0 <= (now - last_attempt) < SP_RATINGS_REFRESH_RETRY_SECONDS:
        return {
            "status": "throttled",
            **status,
            "retry_in_seconds": int(SP_RATINGS_REFRESH_RETRY_SECONDS - (now - last_attempt)),
        }
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(now), encoding="utf-8")
    except Exception:  # noqa: BLE001 - an unwritable marker must not block the refresh
        pass

    try:
        payload = fetch(season)
    except Exception as exc:  # noqa: BLE001 - includes QuotaExhausted; stale beats blank
        return {"status": "fetch_failed", **status, "error": f"{type(exc).__name__}: {exc}"[:200]}

    index = _sp_index_from_payload(payload)
    if not index or len(index) < held:
        # SP+ rates every FBS team every week; it does not shrink. Fewer teams
        # than we hold is a partial or filtered answer, and writing it would
        # drop teams to the PPA fallback with no error anywhere.
        return {"status": "short_payload_refused", **status, "incoming_teams": len(index)}

    fetched_at = _utc_iso(now)
    path = sp_ratings_durable_path(season)
    if not _write_sp_cache(path, season, index, fetched_at=fetched_at):
        return {"status": "write_failed", **status, "path": str(path)}

    # Published like every other worker-built input (model_engine_standard
    # section 3), so web can audit which snapshot priced the week. Best effort:
    # `publish_hot_artifact` never raises and returns False on every local run.
    published: object = False
    try:
        if publish is None:
            from syndicate.features.shared.artifact_publisher import publish_hot_artifact as publish
        published = bool(publish(path))
    except Exception as exc:  # noqa: BLE001 - transfer must never fail generation
        published = f"error:{type(exc).__name__}"
    return {
        "status": "refreshed",
        "season": season,
        "fetched_at": fetched_at,
        "teams": len(index),
        "previous_fetched_at": status["fetched_at"],
        "previous_teams": held,
        "path": str(path),
        "published": published,
    }


def format_sp_refresh_line(result: dict[str, object]) -> str:
    """`SP_RATINGS_REFRESH season=.. status=.. fetched_at=.. teams=.. <rest>`"""
    head = ("season", "status", "fetched_at", "teams")
    parts = [f"{key}={result.get(key)}" for key in head]
    parts += [f"{key}={value}" for key, value in result.items() if key not in head]
    return "SP_RATINGS_REFRESH " + " ".join(parts)


def load_sp_ratings(season: int) -> dict[str, tuple[float, float]]:
    """`{norm(team): (offense_rating, defense_rating)}` from SP+, in POINTS.

    WHY SP+ REPLACES PPA AS THE RATING SOURCE. Backtested 2026-08-19 on ~740
    games per season, prior-season rating against the NEXT season's realised
    margins, so no leakage:

        prior->target   rating      r       residual SD
        2023 -> 2024    SP+         0.442   18.25   <- better
                        PPA diff    0.348   19.08
        2024 -> 2025    SP+         0.506   17.63   <- better
                        PPA diff    0.372   18.97

    SP+ wins on correlation and residual SD in BOTH independent pairs.

    It also fixes a units problem PPA could not. PPA `overall` is a PER-PLAY
    rate with SD 0.089; across the 51-game 2026 wk1 slate the resulting
    differential had SD 0.136, which the engine rendered as margin SD **1.74
    against a market SD of 14.46**. SP+ is already denominated in points per
    game (SD ~13), which is the quantity a margin model needs.

    `defense.rating` is POINTS ALLOWED -- lower is better -- so it is negated
    for the engine, whose `defense_rating` means "how good this defense is".
    """
    # CACHED ON DISK, because this is the only CFBD call a projections run
    # cannot get from an artifact we already hold — and it is the one that
    # blocks everything when the quota goes.
    #
    # Of the four endpoints this script hits, `/games` is already covered by
    # `historical_truth/games_<season>.json.gz` (888 rows, weeks 1-6 for 2026),
    # and `/ppa/*` is only the FALLBACK rating source. SP+ is the primary.
    #
    # A COMPLETED SEASON'S SP+ NEVER CHANGES, so re-fetching it every run buys
    # nothing and costs the quota. Measured 2026-08-27: a few full-season pulls
    # put EVERY CFBD endpoint behind HTTP 429 for over two hours — 20 retries,
    # all refused — which blocked the totals re-fit and the confirmation that a
    # promoted calibration artifact had loaded. Both were gated on this one call.
    #
    # In-season a rating still moves week to week, so the cache is keyed by
    # season and `--refresh-sp-cache` forces a re-fetch; the file is only ever
    # written after a successful, NON-EMPTY fetch, so a rate-limited run can
    # never poison it with an empty index.
    # THE LOADER'S CACHE FIRST. `ncaaf_historical_loader` now caches SP+ beside
    # games/drives/plays (`ensure_ratings_cached`), which is where a CFBD payload
    # belongs -- one owner, one refresh path. This script's own JSON cache stays
    # as the second lookup so an existing one keeps working, but the loader's is
    # authoritative and is what a scheduled refresh will populate.
    #
    # 2026-09-18 (`ncaaf-sim-inseason-ratings`): "authoritative" now yields to a
    # JSON copy that is PROVABLY NEWER. Nothing refreshes the loader's gzip (it
    # is write-once, `ensure_ratings_cached`), so for the current season a
    # refreshed JSON copy is newer by construction; letting the gzip win
    # unconditionally would make `refresh_sp_ratings_cache` inert wherever one
    # exists. The gzip carries no `fetched_at`, so its file mtime stands in --
    # it is not git-tracked, so that mtime is its write time. An unknown mtime
    # keeps the old precedence.
    best = None if _SP_CACHE_REFRESH else _best_sp_cache(season)
    if not _SP_CACHE_REFRESH:
        loader_mtime = None
        try:
            from syndicate.features.football.sim_engine.smartsim2.historical_truth import ncaaf_historical_loader as _loader

            raw = _loader.load_cached_ratings(season)
            try:
                loader_mtime = _loader._ratings_cache_path(season, _loader.DEFAULT_CACHE_DIR).stat().st_mtime
            except Exception:  # noqa: BLE001 - absent file, or a patched loader
                loader_mtime = None
        except Exception:
            raw = None
        index = _sp_index_from_payload(raw) if raw else {}
        newer_json = (
            best is not None
            and best["fetched_epoch"] is not None
            and loader_mtime is not None
            and best["fetched_epoch"] > loader_mtime
        )
        if index and not newer_json:
            print(f"[sp_ratings] season={season} source=loader_cache teams={len(index)}", flush=True)
            _SP_PROVENANCE[int(season)] = (
                dict(index),
                _utc_iso(loader_mtime) if loader_mtime is not None else None,
                False,
            )
            return index

    if best is not None:
        # `log` is defined INSIDE main(); this runs at module scope, so print.
        # `flush=True` because todo.md records logger.info never reaching
        # Render's log collector.
        print(
            f"[sp_ratings] season={season} source=cache teams={len(best['index'])} "
            f"fetched_at={best['fetched_at']} verified={best['verified']} path={best['path']}",
            flush=True,
        )
        _SP_PROVENANCE[int(season)] = (dict(best["index"]), best["fetched_at"], bool(best["verified"]))
        return best["index"]

    cache_path = sp_ratings_durable_path(season)
    payload = _cfbd_get("/ratings/sp", {"year": season})
    index = _sp_index_from_payload(payload)
    if index:
        fetched_at = datetime.now(timezone.utc).isoformat()
        _write_sp_cache(cache_path, season, index, fetched_at=fetched_at)
        _SP_PROVENANCE[int(season)] = (dict(index), fetched_at, True)
        print(f"[sp_ratings] season={season} source=api teams={len(index)} cached={cache_path}", flush=True)
    else:
        # NEVER cache an empty index. A rate-limited or malformed response would
        # otherwise be written once and served forever as though it were real.
        print(f"[sp_ratings] season={season} source=api teams=0 NOT CACHED (empty)", flush=True)
    return index


def resolve_sp_ratings(
    season: int,
    *,
    now: float | None = None,
    fetch=None,
    publish=None,
) -> tuple[dict[str, tuple[float, float]], dict[str, object]]:
    """The run's SP+ index, refreshed first when the current season's is stale.

    The ONE hop `main` takes, so a test of this function is a test of what the
    generator prices with -- not merely of what landed on disk. Exactly one
    `SP_RATINGS_REFRESH` line per run, printed (not logged): `logger.info`
    never reaches Render's log collector, and this line is the verification
    for the lane that added it.

    `--refresh-sp-cache` keeps its meaning (ignore every cache and fetch), so
    the age-gated refresh is skipped under it rather than spending a second call.
    """
    if _SP_CACHE_REFRESH:
        result: dict[str, object] = {"status": "forced_by_flag", "season": season, "fetched_at": None, "teams": None}
    else:
        try:
            result = refresh_sp_ratings_cache(season, now=now, fetch=fetch, publish=publish)
        except Exception as exc:  # noqa: BLE001 - it never raises; belt and braces
            result = {"status": "raised", "season": season, "fetched_at": None, "teams": None,
                      "error": f"{type(exc).__name__}: {exc}"[:200]}
    index = load_sp_ratings(season)
    provenance = _SP_PROVENANCE.get(int(season))
    result["served_teams"] = len(index)
    result["served_fetched_at"] = provenance[1] if provenance else None
    print(format_sp_refresh_line(result), flush=True)
    return index, result


# ---------------------------------------------------------------------------
# SEASON-TO-DATE BLEND. Lane `ncaaf-sim-inseason-ratings`, 2026-09-18.
# ---------------------------------------------------------------------------
#
# WHAT SHIPPED AND WHY: `scripts/backtest_ncaaf_inseason_blend.py`. Leak-free
# as-of backtest, tuned on 2023+2024 (1,288 games), graded ONCE on held-out
# 2025 weeks 3-15 (644 FBS-vs-FBS games, every one with a close) through this
# generator's own `build_projection`, 300 seeds, common random numbers:
#
#                     margin MAE   dMAE vs static prior [95% bootstrap CI]
#   static prior SP+    16.334     --
#   this blend          12.830     -3.504 [-4.33, -2.68]    <- rule met
#     weeks 3-5 -2.28 [-3.85, -0.77] | 6-9 -3.79 [-5.21, -2.32] | 10-15 -3.91 [-5.20, -2.61]
#   closing line        11.900     the blend is still +0.93 [+0.55, +1.32] behind it,
#                                  w (model - market) = +0.04 [-0.18, +0.25]
#
# So it is a large gain over what the generator did, and NOT a market edge:
# picks stay suppressed (`football/pick_gate.py`). Part of the gain is
# dispersion -- the static prior's margin SD is 18.0 against a close of 12.8,
# this blend's 13.5 -- but it also beat the best pure RESCALE of the static
# prior (`SP_RATING_SCALE = 10/0.35`) by -1.37 [-2.10, -0.64] on the engine
# surrogate, i.e. the in-season information is real, not just a scale fix.
#
# THE CONSTRUCTION, exactly as measured (`blend_ppa[k=2]`):
#   prior      SP+ of season S-1 (FINAL), the backtest's leak-free baseline;
#   current    a ridge SRS on `/ppa/games` offense PPA for weeks < N, each row
#              `beta * ppa` points, y = mu + h*home + o[team] - d[opponent],
#              lambda 1 toward league average, every unrated team pooled;
#   blend      per team, current weight n/(n+k), n = its games so far.
# `tests/test_generate_smartsim2_ncaaf_projections.py` pins this function
# equal to the backtest's `ratings_asof(Setting("blend_ppa", 2))` on the same
# rows, so the code that ships is the code that was graded.
#
# WHAT WAS NOT MEASURED, stated so nobody reads more into it: the baseline was
# STATIC prior-season SP+, and production's current rating is CFBD's in-season
# SP+ refreshed by `refresh_sp_ratings_cache`. SP+ in-season is itself a
# prior/current blend, and no historical weekly snapshots of it exist to
# grade. Weeks 1-2 are outside the graded range and keep the current-season
# SP+ path (`INSEASON_BLEND_MIN_WEEK`).

INSEASON_BLEND_ENV = "SYNDICATE_NCAAF_INSEASON_BLEND"
INSEASON_BLEND_K = 2.0
INSEASON_BLEND_MIN_WEEK = 3
_INSEASON_CURRENT_LAMBDA = 1.0
_INSEASON_OTHER_LAMBDA = 0.01
# CFBD per-game PPA -> SP+ points, fitted on 2025 (2025 FINAL SP+ regressed on
# full-season opponent-adjusted `/ppa/games` offense PPA, both sides stacked,
# through the origin). The same fit read 47.07 on 2023 and 44.66 on 2024; the
# 2025 held-out grade used 44.66, i.e. only data older than what it graded.
INSEASON_PPA_POINTS_SCALE = 44.497
_INSEASON_OTHER = "__other__"


def inseason_blend_enabled() -> bool:
    """ON unless `SYNDICATE_NCAAF_INSEASON_BLEND` says off. ABSENT MEANS ON."""
    raw = str(os.environ.get(INSEASON_BLEND_ENV) or "").strip().lower()
    return raw not in {"0", "false", "off", "no"}


def inseason_blend_index(
    prior: dict[str, tuple[float, float]],
    ppa_rows: list[dict],
    games_by_id: dict[int, dict],
    *,
    k: float = INSEASON_BLEND_K,
    beta: float = INSEASON_PPA_POINTS_SCALE,
) -> tuple[dict[str, tuple[float, float]], dict[str, int]]:
    """`(SP+-shaped index, games per team)` for the prior's teams.

    `ppa_rows` are `/ppa/games` rows for weeks < N; `games_by_id` the COMPLETED
    regular-season games of those weeks (home/away/neutral come from here, and a
    row whose game is not in it is dropped -- the backtest's own rule).
    """
    import numpy as np

    if not prior:
        return {}, {}
    teams = sorted(prior)
    ids = {team: i for i, team in enumerate(teams)}
    ids[_INSEASON_OTHER] = len(teams)
    n_teams = len(ids)
    n_params = 2 * n_teams + 2
    rows: list[tuple[int, int, float, float]] = []
    counts: dict[str, int] = {}
    for row in ppa_rows or []:
        try:
            game = games_by_id.get(int(row.get("gameId")))
            value = (row.get("offense") or {}).get("overall")
        except (TypeError, ValueError):
            continue
        if game is None or value is None:
            continue
        team = norm(row.get("team") or "")
        home, away = norm(game.get("homeTeam") or ""), norm(game.get("awayTeam") or "")
        if team not in (home, away):
            continue
        opponent = away if team == home else home
        home_flag = 1.0 if (team == home and not game.get("neutralSite")) else 0.0
        rows.append((ids.get(team, ids[_INSEASON_OTHER]), n_teams + ids.get(opponent, ids[_INSEASON_OTHER]),
                     home_flag, beta * float(value)))
        counts[team] = counts.get(team, 0) + 1
    x = np.zeros((len(rows), n_params))
    y = np.zeros(len(rows))
    for r, (i_o, i_d, home_flag, value) in enumerate(rows):
        x[r, i_o] += 1.0
        x[r, i_d] -= 1.0
        x[r, 2 * n_teams] = 1.0
        x[r, 2 * n_teams + 1] = home_flag
        y[r] = value
    penalty = np.full(n_params, 1e-6)
    penalty[: 2 * n_teams] = _INSEASON_CURRENT_LAMBDA
    penalty[ids[_INSEASON_OTHER]] = penalty[n_teams + ids[_INSEASON_OTHER]] = _INSEASON_OTHER_LAMBDA
    solution = np.linalg.solve(x.T @ x + np.diag(penalty), x.T @ y)

    mean_o = statistics.fmean(v[0] for v in prior.values())
    mean_d = statistics.fmean(v[1] for v in prior.values())
    out: dict[str, tuple[float, float]] = {}
    for team in teams:
        i = ids[team]
        n = counts.get(team, 0)
        w = n / (n + k) if n > 0 else 0.0
        p_o, p_d = prior[team][0] - mean_o, mean_d - prior[team][1]
        o = (1 - w) * p_o + w * float(solution[i])
        d = (1 - w) * p_d + w * float(solution[n_teams + i])
        out[team] = (mean_o + o, mean_d - d)
    return out, counts


def inseason_blend_artifact_path(season: int) -> Path:
    """Beside the SP+ mirror, so `ncaaf_source/historical_truth/sp_ratings_*.json`
    (already in `HOT_ARTIFACT_PATTERNS`) admits it: the rating the engine was
    actually handed is then auditable on Render (model_engine_standard §3)."""
    return sp_ratings_durable_path(season).with_name(f"sp_ratings_inseason_blend_{season}.json")


def _write_inseason_blend_artifact(season: int, week: int, index: dict, counts: dict, meta: dict) -> Path | None:
    """One document per season, one entry per target week. Never raises."""
    path = inseason_blend_artifact_path(season)
    try:
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception:  # noqa: BLE001 - a corrupt document is rebuilt, not trusted
        doc = {}
    if not isinstance(doc, dict) or not isinstance(doc.get("weeks"), dict):
        doc = {"season": season, "weeks": {}}
    doc["weeks"][str(week)] = {
        **meta,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "teams": {team: [round(o, 4), round(d, 4), int(counts.get(team, 0))] for team, (o, d) in sorted(index.items())},
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(path)
        return path
    except Exception as exc:  # noqa: BLE001
        print(f"[inseason_blend] artifact write failed ({type(exc).__name__}) -- continuing", flush=True)
        return None


def resolve_inseason_blend(
    season: int,
    week: int,
    current_sp: dict[str, tuple[float, float]],
    *,
    games: list[dict] | None = None,
    ppa_week_loader=None,
    publish=None,
) -> tuple[dict[str, tuple[float, float]] | None, str]:
    """`(blended index, reason)`; the index is None when the blend does not apply.

    Never raises -- a blend failure falls back to the SP+ path, with the reason
    printed on the `INSEASON_BLEND` line, never silently.
    """
    if not inseason_blend_enabled():
        return None, "disabled_by_env"
    if int(week) < INSEASON_BLEND_MIN_WEEK:
        return None, f"week_below_{INSEASON_BLEND_MIN_WEEK}"
    try:
        prior = dict(load_sp_ratings(int(season) - 1))
        if not prior:
            return None, "no_prior_season_sp"
        # A team new to FBS has no prior-season SP+; its current-season SP+ is
        # the only rating it has, so it stands in as that team's prior (the
        # backtest excluded such games -- unmeasured, and at most a handful).
        for team, value in (current_sp or {}).items():
            prior.setdefault(team, value)
        if games is None:
            from syndicate.features.football.sim_engine.smartsim2.historical_truth.ncaaf_historical_loader import (
                load_games_season,
            )

            games = load_games_season(int(season))
        games_by_id = {}
        for game in games or []:
            try:
                wk = int(game.get("week") or 0)
            except (TypeError, ValueError):
                continue
            if (str(game.get("seasonType") or "regular") == "regular" and wk < int(week)
                    and game.get("homePoints") is not None and game.get("awayPoints") is not None):
                games_by_id[int(game["id"])] = game
        loader = ppa_week_loader or load_ppa_games_week
        rows = [row for wk in range(1, int(week)) for row in loader(int(season), wk)]
        index, counts = inseason_blend_index(prior, rows, games_by_id)
    except Exception as exc:  # noqa: BLE001 - never fail generation over a blend
        return None, f"error:{type(exc).__name__}"
    if not counts:
        return None, "no_season_to_date_ppa"
    meta = {"k": INSEASON_BLEND_K, "beta": INSEASON_PPA_POINTS_SCALE, "prior_season": int(season) - 1,
            "through_week": int(week) - 1, "ppa_rows": sum(counts.values()), "games": len(games_by_id)}
    path = _write_inseason_blend_artifact(int(season), int(week), index, counts, meta)
    published: object = False
    if path is not None:
        try:
            if publish is None:
                from syndicate.features.shared.artifact_publisher import publish_hot_artifact as publish
            published = bool(publish(path))
        except Exception as exc:  # noqa: BLE001
            published = f"error:{type(exc).__name__}"
    print(
        f"INSEASON_BLEND season={season} week={week} status=applied k={INSEASON_BLEND_K:g} "
        f"beta={INSEASON_PPA_POINTS_SCALE:g} prior_season={int(season) - 1} teams={len(index)} "
        f"teams_with_games={len(counts)} ppa_rows={meta['ppa_rows']} artifact={path} published={published}",
        flush=True,
    )
    return index, "applied"


def inseason_blend_rating_source(season: int, week: int) -> str:
    """Names the construction. `asof` keeps `pick_ledger.leak_status` at "clean":
    every input is from weeks < N or from season S-1."""
    return (f"inseason_blend_ppa[k={INSEASON_BLEND_K:g},beta={INSEASON_PPA_POINTS_SCALE:g}]"
            f"_prior_cfbd_sp_plus_{int(season) - 1}_asof_{int(season)}_through_wk{int(week) - 1}")


def sp_offense_defense_rating(team: str, sp_index: dict[str, tuple[float, float]],
                              means: tuple[float, float]) -> tuple[float, float] | None:
    """SP+ components -> engine ratings, centred on the league mean.

    CENTRING IS NOT COSMETIC. The engine treats 0.0 as an average team
    (`0.5 + rating`), and SP+ components are absolute points-per-game around a
    non-zero league mean. Feeding them uncentred would shift EVERY team the same
    way, which is the same bias that put the NFL payload's league-mean
    offense_index at 0.405 against a neutral 0.500.

    Returns None for an unmatched team rather than (0.0, 0.0). A neutral default
    is indistinguishable from a genuinely average team, and the caller needs to
    know to fall back rather than silently rate an unknown team as league-average.
    """
    row = sp_index.get(norm(team))
    if row is None:
        return None
    off_mean, def_mean = means
    offense = (row[0] - off_mean) / SP_RATING_SCALE
    # negate: SP+ defense is points ALLOWED, engine wants defensive STRENGTH
    defense = -(row[1] - def_mean) / SP_RATING_SCALE
    return offense, defense


def sp_league_means(sp_index: dict[str, tuple[float, float]]) -> tuple[float, float]:
    if not sp_index:
        return (0.0, 0.0)
    offs = [v[0] for v in sp_index.values()]
    defs = [v[1] for v in sp_index.values()]
    return (sum(offs) / len(offs), sum(defs) / len(defs))


def offense_defense_rating(team: str, ppa_index: dict[str, dict]) -> tuple[float, float]:
    row = ppa_index.get(norm(team))
    if row is None:
        return 0.0, 0.0
    offense = float((row.get("offense") or {}).get("overall") or 0.0)
    defense_allowed = float((row.get("defense") or {}).get("overall") or 0.0)
    return offense, -defense_allowed


def games_from_cfbd_when_engine_schedule_empty(cfbd_games: dict[tuple[str, str], dict]) -> list[dict[str, str]]:
    """Fallback game list for a season the legacy engine has no schedule for
    (its predicted-totals CSV is a single, non-season-partitioned file that
    is only ever refreshed for the engine's own season). Reuses the same
    real CFBD game data already fetched for cross-referencing -- filtered to
    strict FBS-vs-FBS, matching the same check the normal engine-schedule
    path applies downstream."""
    rows = []
    for game in cfbd_games.values():
        if game.get("homeClassification") != "fbs" or game.get("awayClassification") != "fbs":
            continue
        home_team = str(game.get("homeTeam") or "").strip()
        away_team = str(game.get("awayTeam") or "").strip()
        if not home_team or not away_team:
            continue
        rows.append({"home_team": home_team, "away_team": away_team})
    return rows




# ---------------------------------------------------------------------------
# DRIVE-PRIOR FEATURE PAYLOAD (`#457` closed at the CONSUMER end)
# ---------------------------------------------------------------------------
#
# `football_sim_input_checklist` alarm: this script built
# `SmartSim2SimulationInput` without `feature_generation_payload`, so all nine
# blocks `drive_priors.build_drive_priors` reads were neutral on every NCAAF
# game.
#
# THE BUILDER ALREADY EXISTED. `syndicate/features/ncaaf/feature_payload.py`
# fills four blocks from the 2026-08-27 snapshots and documents why it leaves
# three EMPTY (`defensive_metrics` misrouted, `pace` null at source,
# `player_usage` wrong grain). `#457` records that all three production
# entrypoints constructed the input WITHOUT the payload -- so a complete builder
# sat behind a flag nothing consulted. The missing half was the WIRING, which is
# all this section is. I wrote a second builder before finding it; that duplicate
# is deleted rather than kept beside the original, because a second copy of a
# rule is how the first one rots.


def _ncaaf_drive_priors_enabled() -> bool:
    """OFF by default. `SYNDICATE_NCAAF_DRIVE_PRIORS=1` turns it on.

    `state.md`, quoted in `feature_payload.py`: *"DO NOT JUST WIRE IT. Both
    calibration profiles were fit against a payload the engine cannot read, so
    this is a mechanism added to a calibrated engine and owes a re-fit"* -- the
    same pattern measured elsewhere as a NEGATIVE interaction in 4 of 4 markets.
    The published deltas (margin -1.125, total -1.685, home win% -6.50pts) are
    the DISTURBANCE, not the improvement.

    So the flag makes the mechanism MEASURABLE; it is not an intent to enable.
    `scripts/refit_ncaaf_smartsim2_payload.py` is the go/no-go, and its benchmark
    is the MARKET (margins: model MAE 15.775 vs market 12.212, n=2233, t=+17.20),
    not the model's own past. A change that beats OFF while still losing to the
    close has not earned a deploy.
    """
    return str(os.environ.get("SYNDICATE_NCAAF_DRIVE_PRIORS") or "").strip().lower() in {"1", "true", "yes", "on"}


def _ncaaf_build_feature_payload(*, home_team: str, away_team: str, season: int) -> dict[str, object]:
    """Thin adapter onto the existing builder. Never a second implementation."""
    from syndicate.features.ncaaf import feature_payload

    try:
        return feature_payload.build_payload(home_team=home_team, away_team=away_team, season=season)
    except Exception:
        # ABSENT MUST STAY ABSENT: a failed snapshot read leaves the engine on its
        # documented defaults rather than on a half-filled block.
        return {}


NEUTRAL_SITE_SYMMETRIC_ENV = "SYNDICATE_NCAAF_NEUTRAL_SITE_SYMMETRIC"


def neutral_site_symmetric_enabled() -> bool:
    """ON by default (Amyn 12-05). `SYNDICATE_NCAAF_NEUTRAL_SITE_SYMMETRIC=off` turns it off.

    WHY. The engine is not symmetric in the home/away SLOT: with `possession_aware_priors` off (the shipped
    NCAAF profile; turning it on owes the scenario re-fit) every drive's priors read the HOME team's offense
    and the HOME team's own defense (`drive_priors.build_drive_priors`, the H4 defect). So the label decides
    the game. Measured 2026-12-05 on the fleet, same ratings and profile, labels swapped: Indiana-UCLA total
    53.2 vs 38.9, Georgia-Texas 56.0 vs 46.0. CFBD's home label at a NEUTRAL site is arbitrary (it flipped
    for Indiana-UCLA between two fetches), so the projection for a title game or bowl was a coin toss.

    WHAT. For `neutralSite` games only, every second seed runs with the labels swapped and its scores mapped
    back, so the projection is the average of the two orientations and no longer depends on the label.
    Campus games are untouched (their home slot is real; H4's bias there waits for the re-fit).
    """
    # ON BY DEFAULT since Amyn's yes (12-05, outside window: risk reduction). `=off` restores the label-driven run.
    return str(os.environ.get(NEUTRAL_SITE_SYMMETRIC_ENV) or "on").strip().lower() not in {"0", "false", "no", "off"}


class _SwappedOutput:
    """A sim output with home and away exchanged, for the segment accumulator (which reads
    `quarter_log`, `final_score`, `input_state` and `seed`)."""

    def __init__(self, output: Any) -> None:
        self.seed = getattr(output, "seed", None)
        self.input_state = getattr(output, "input_state", None)
        self.final_score = {"home": output.final_score["away"], "away": output.final_score["home"]}
        self.drive_log = getattr(output, "drive_log", None)
        self.quarter_log = tuple(
            {**entry, "home_points": entry.get("away_points"), "away_points": entry.get("home_points")}
            for entry in (getattr(output, "quarter_log", None) or ())
        )


def _load_total_target_table(season: int, week: int, week_games: dict) -> dict | None:
    """Table for `SYNDICATE_NCAAF_TOTAL_TARGET=own`: earlier-games points scored/allowed per team.

    As-of = the earliest kickoff of THIS week's games, so a game never informs its own target. Reads the
    completed-games mirrors beside the SP+ files (`historical_truth/games_<Y>[_postseason].json.gz`), the
    disk-backed copy the workers already write. Never raises: no table means no target (the game runs untouched).
    The table is also written to `sp_ratings_total_target_<season>.json` beside the blend so the number the engine
    was steered toward is auditable (`model_engine_standard` section 3)."""
    try:
        import gzip

        hist = sp_ratings_durable_path(season).parent
        games: list[dict] = []
        for y in (season - 1, season):
            for suffix in ("", "_postseason"):
                path = hist / f"games_{y}{suffix}.json.gz"
                if path.exists():
                    games.extend(json.loads(gzip.open(path).read()))
        starts = sorted(str(g.get("startDate") or "") for g in week_games.values() if g.get("startDate"))
        asof = starts[0] if starts else datetime.now(timezone.utc).isoformat()
        table = _total_target.build_team_table(games, season=season, asof_iso=asof, norm=norm)
        table["asof"] = asof
        print(f"[ncaaf_total_target] table season={season} week={week} teams={len(table['teams'])} "
              f"league_total={table['league_total']} asof={asof}", flush=True)
        try:
            path = hist / f"sp_ratings_total_target_{season}.json"
            doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not isinstance(doc.get("weeks"), dict):
                doc = {"season": season, "weeks": {}}
            doc["weeks"][str(week)] = {**table, "generated_at": datetime.now(timezone.utc).isoformat()}
            tmp = path.with_name(path.name + ".part")
            tmp.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
            tmp.replace(path)
        except Exception as exc:  # noqa: BLE001 - an audit copy must never fail generation
            print(f"[ncaaf_total_target] audit write failed ({type(exc).__name__})", flush=True)
        return table
    except Exception as exc:  # noqa: BLE001
        print(f"[ncaaf_total_target] table failed ({type(exc).__name__}: {exc}) -- games run untouched", flush=True)
        return None


def build_projection(
    *,
    season: int,
    week: int,
    home_team: str,
    away_team: str,
    game_id: str,
    ppa_index: dict[str, dict],
    rating_source: str,
    seeds: int = SEEDS_PER_GAME,
    sp_index: dict[str, tuple[float, float]] | None = None,
    sp_means: tuple[float, float] = (0.0, 0.0),
    segment_accumulator: FootballSegmentAccumulator | None = None,
    shape_accumulator: ShapeAccumulator | None = None,
    neutral_site: bool = False,
    market_total: float | None = None,
    market_margin: float | None = None,
    total_target_table: dict | None = None,
) -> SmartSimNcaafProjection:
    # SP+ FIRST, PPA AS FALLBACK. SP+ is points-per-game and backtests better on
    # margin (r 0.506 vs 0.372, residual SD 17.63 vs 18.97 over 740 games); PPA
    # is a per-play rate whose differential SD of 0.136 produced margin SD 1.74
    # against a market 14.46. Per team, so one unrated team does not discard the
    # whole slate's SP+ ratings.
    home_sp = sp_offense_defense_rating(home_team, sp_index or {}, sp_means)
    away_sp = sp_offense_defense_rating(away_team, sp_index or {}, sp_means)
    if home_sp is not None and away_sp is not None:
        (home_off, home_def), (away_off, away_def) = home_sp, away_sp
    else:
        home_off, home_def = offense_defense_rating(home_team, ppa_index)
        away_off, away_def = offense_defense_rating(away_team, ppa_index)

    # AFTER both rating paths, so SP+ and the PPA fallback are shrunk alike --
    # the last point every pregame rating passes through before the engine.
    level_shrink = _total_level_shrink()
    home_off, home_def, away_off, away_def = shrink_rating_level(
        home_off, home_def, away_off, away_def, level_shrink
    )
    if level_shrink != 1.0:
        # The artifact records its own setting, as NFL's does.
        rating_source += f"+level_shrink_{level_shrink:g}"

    home_scores: list[int] = []
    away_scores: list[int] = []
    # ONCE PER GAME, not per seed: it does not vary with the seed, and the
    # snapshots are cached module-side so this is a dict lookup after the first
    # game rather than a CSV read per simulation.
    # DELEGATES to `syndicate/features/ncaaf/feature_payload.py`, which already
    # existed and which I duplicated before finding it. That module is strictly
    # better than what I wrote: it fills FOUR blocks (returning production 136
    # teams, coach continuity 138, transfers 3,305, roster 15,496) where mine
    # filled two, and it carries the reasoning for the three it deliberately
    # leaves EMPTY -- `defensive_metrics` MISROUTED (all 7 keys sit in
    # `team_metrics`), `pace` NULL AT SOURCE, `player_usage` WRONG GRAIN. Each
    # needs a different remedy, and emitting a neutral default for any of them
    # "would make an unfed block indistinguishable from a working one".
    #
    # It also settles the pace question independently: that module never fed pace
    # either. The wiring was the missing half all along -- `#457` records that all
    # three production entrypoints built `SmartSim2SimulationInput` WITHOUT the
    # payload, so a complete builder sat unused behind a flag nothing consulted.
    _ncaaf_feature_payload = (
        _ncaaf_build_feature_payload(home_team=home_team, away_team=away_team, season=season)
        if _ncaaf_drive_priors_enabled()
        else {}
    )

    symmetric = bool(neutral_site) and neutral_site_symmetric_enabled()
    _swapped_payload = (
        _ncaaf_build_feature_payload(home_team=away_team, away_team=home_team, season=season)
        if symmetric and _ncaaf_drive_priors_enabled()
        else {}
    )
    # CLOSE ANCHOR (`ncaaf-total-close-anchor`, default OFF): after the shrink, so
    # it sets the level the engine actually plays. Off -> nothing below runs.
    close_alpha = _close_anchor_alpha()
    if close_alpha > 0.0:
        def _pilot_mean_total(shift: float) -> float:
            pilot_totals = []
            for pilot_seed in range(1, _CLOSE_ANCHOR_PILOT_SEEDS + 1):
                pilot = simulate_game(
                    SmartSim2SimulationInput(
                        feature_generation_payload=_ncaaf_feature_payload,
                        home_team=home_team,
                        away_team=away_team,
                        seed=pilot_seed,
                        home_offense_rating=home_off + shift,
                        home_defense_rating=home_def,
                        away_offense_rating=away_off + shift,
                        away_defense_rating=away_def,
                    ),
                    profile=NCAAF_CALIBRATION_PROFILE,
                )
                pilot_totals.append(pilot.final_score["home"] + pilot.final_score["away"])
            return statistics.fmean(pilot_totals)

        anchor = _solve_close_anchor(_pilot_mean_total, market_total, close_alpha)
        home_off, away_off = _apply_close_anchor(home_off, away_off, anchor.shift)
        rating_source += f"+close_anchor_{close_alpha:g}"
        print(
            f"[ncaaf_close_anchor] game={game_id} alpha={close_alpha:g} reason={anchor.reason} "
            f"market_total={anchor.market_total} pilot_total={anchor.pilot_total} "
            f"target_total={anchor.target_total} shift={anchor.shift:+.4f}",
            flush=True,
        )


    # OWN-DATA TOTAL TARGET (`ncaaf-number-rebuild`, default OFF): after the close anchor, which takes precedence
    # (line-based), before the margin anchor. Off -> nothing below runs and the output is byte-identical.
    _target_mode = _total_target.target_mode()
    _hold_base_margin: float | None = None
    if _target_mode != "off" and close_alpha <= 0.0:
        def _pilot_mean_total_sym(shift: float) -> float:
            # Same neutral-site swap as the real seeds, so a neutral game's pilot total does not depend on the label.
            pilot_totals = []
            for pilot_seed in range(1, _total_target.PILOT_SEEDS + 1):
                if symmetric and pilot_seed % 2 == 0:
                    sim_in = SmartSim2SimulationInput(
                        feature_generation_payload=_swapped_payload, home_team=away_team, away_team=home_team,
                        seed=pilot_seed, home_offense_rating=away_off + shift, home_defense_rating=away_def,
                        away_offense_rating=home_off + shift, away_defense_rating=home_def,
                    )
                else:
                    sim_in = SmartSim2SimulationInput(
                        feature_generation_payload=_ncaaf_feature_payload, home_team=home_team, away_team=away_team,
                        seed=pilot_seed, home_offense_rating=home_off + shift, home_defense_rating=home_def,
                        away_offense_rating=away_off + shift, away_defense_rating=away_def,
                    )
                pilot = simulate_game(sim_in, profile=NCAAF_CALIBRATION_PROFILE)
                pilot_totals.append(pilot.final_score["home"] + pilot.final_score["away"])
            return statistics.fmean(pilot_totals)

        if _total_target.hold_margin_enabled() and _margin_anchor_alpha() <= 0.0:
            # HOLD THE MARGIN. Adding equal offense to both sides is not margin-neutral in a lopsided game (measured:
            # the margin moved 1.3 on average and 5.3 at worst, against 0.7-0.8 / 2.8 for pure seed noise). So play the
            # UNSHIFTED game on the same seeds first, and after the shifted run translate every seed's margin by the
            # difference of the two means. Total and spread are kept; win chance is recomputed from the moved margins.
            _hold_margins = []
            for _s in range(1, seeds + 1):
                if symmetric and _s % 2 == 0:
                    _o = simulate_game(SmartSim2SimulationInput(
                        feature_generation_payload=_swapped_payload, home_team=away_team, away_team=home_team,
                        seed=_s, home_offense_rating=away_off, home_defense_rating=away_def,
                        away_offense_rating=home_off, away_defense_rating=home_def), profile=NCAAF_CALIBRATION_PROFILE)
                    _hold_margins.append(_o.final_score["away"] - _o.final_score["home"])
                else:
                    _o = simulate_game(SmartSim2SimulationInput(
                        feature_generation_payload=_ncaaf_feature_payload, home_team=home_team, away_team=away_team,
                        seed=_s, home_offense_rating=home_off, home_defense_rating=home_def,
                        away_offense_rating=away_off, away_defense_rating=away_def), profile=NCAAF_CALIBRATION_PROFILE)
                    _hold_margins.append(_o.final_score["home"] - _o.final_score["away"])
            _hold_base_margin = statistics.fmean(_hold_margins)
        if _target_mode == "flat":
            # A CONSTANT rating shift (no pilot, so no pilot noise): `flat_shift_points` / INITIAL_SLOPE.
            _flat = _total_target.flat_shift_points()
            _shift = _total_target.flat_rating_shift(_flat)
            home_off, away_off = _apply_close_anchor(home_off, away_off, _shift)
            print(f"[ncaaf_total_target] game={game_id} mode=flat points={_flat:+g} shift={_shift:+.4f}", flush=True)
        else:
            _goal = _total_target.own_target(total_target_table, home_team, away_team, norm)
            _alpha = _total_target.target_alpha()
            _tres = _solve_close_anchor(_pilot_mean_total_sym, _goal, _alpha)
            home_off, away_off = _apply_close_anchor(home_off, away_off, _tres.shift)
            print(
                f"[ncaaf_total_target] game={game_id} mode=own alpha={_alpha:g} reason={_tres.reason} "
                f"goal={_goal} pilot_total={_tres.pilot_total} shift={_tres.shift:+.4f}",
                flush=True,
            )
        rating_source += f"+total_target_{_target_mode}"

    # MARGIN ANCHOR (same lane, default OFF): AFTER the total anchor, so its pilot
    # plays the level the engine will play. Home offense +d, away offense -d.
    margin_alpha = _margin_anchor_alpha()
    if margin_alpha > 0.0:
        def _pilot_mean_margin(shift: float) -> float:
            pilot_margins = []
            for pilot_seed in range(1, _CLOSE_ANCHOR_PILOT_SEEDS + 1):
                # The SAME neutral-site swap as the real seeds below, so a neutral
                # game's pilot carries no home-field edge the real run averages out.
                if symmetric and pilot_seed % 2 == 0:
                    pilot = simulate_game(
                        SmartSim2SimulationInput(
                            feature_generation_payload=_swapped_payload,
                            home_team=away_team,
                            away_team=home_team,
                            seed=pilot_seed,
                            home_offense_rating=away_off - shift,
                            home_defense_rating=away_def,
                            away_offense_rating=home_off + shift,
                            away_defense_rating=home_def,
                        ),
                        profile=NCAAF_CALIBRATION_PROFILE,
                    )
                    pilot_margins.append(pilot.final_score["away"] - pilot.final_score["home"])
                    continue
                pilot = simulate_game(
                    SmartSim2SimulationInput(
                        feature_generation_payload=_ncaaf_feature_payload,
                        home_team=home_team,
                        away_team=away_team,
                        seed=pilot_seed,
                        home_offense_rating=home_off + shift,
                        home_defense_rating=home_def,
                        away_offense_rating=away_off - shift,
                        away_defense_rating=away_def,
                    ),
                    profile=NCAAF_CALIBRATION_PROFILE,
                )
                pilot_margins.append(pilot.final_score["home"] - pilot.final_score["away"])
            return statistics.fmean(pilot_margins)

        margin_anchor = _solve_margin_anchor(_pilot_mean_margin, market_margin, margin_alpha)
        home_off, away_off = _apply_margin_anchor(home_off, away_off, margin_anchor.shift)
        rating_source += f"+margin_anchor_{margin_alpha:g}"
        print(
            f"[ncaaf_margin_anchor] game={game_id} alpha={margin_alpha:g} reason={margin_anchor.reason} "
            f"market_margin={margin_anchor.market_margin} pilot_margin={margin_anchor.pilot_margin} "
            f"target_margin={margin_anchor.target_margin} shift={margin_anchor.shift:+.4f}",
            flush=True,
        )
        # RE-SOLVE THE TOTAL (v2). The engine is convex in each team's level, so home +d / away -d RAISES the
        # total: measured on 644 L25 games, the margin-only pass moved the sim total off the close (|gap| 1.80 ->
        # 3.15, +2.46 on games whose margin moved >= 7) and full total MAE worsened +0.43. One more total pass on the
        # shifted ratings puts it back; its common shift moves the margin by a second-order amount only. The pilot
        # closure reads home_off / away_off at call time, so it plays the margin-shifted ratings.
        if close_alpha > 0.0 and margin_anchor.shift != 0.0:
            retotal = _solve_close_anchor(_pilot_mean_total, market_total, close_alpha)
            home_off, away_off = _apply_close_anchor(home_off, away_off, retotal.shift)
            rating_source += "+close_anchor_resolved"
            print(
                f"[ncaaf_close_anchor_resolve] game={game_id} reason={retotal.reason} "
                f"pilot_total={retotal.pilot_total} target_total={retotal.target_total} shift={retotal.shift:+.4f}",
                flush=True,
            )

    for seed in range(1, seeds + 1):
        swap = symmetric and seed % 2 == 0
        if swap:
            sim_input = SmartSim2SimulationInput(
                feature_generation_payload=_swapped_payload,
                home_team=away_team,
                away_team=home_team,
                seed=seed,
                home_offense_rating=away_off,
                home_defense_rating=away_def,
                away_offense_rating=home_off,
                away_defense_rating=home_def,
            )
        else:
            sim_input = SmartSim2SimulationInput(
                feature_generation_payload=_ncaaf_feature_payload,
                home_team=home_team,
                away_team=away_team,
                seed=seed,
                home_offense_rating=home_off,
                home_defense_rating=home_def,
                away_offense_rating=away_off,
                away_defense_rating=away_def,
            )
        output = simulate_game(sim_input, profile=NCAAF_CALIBRATION_PROFILE)
        if swap:
            output = _SwappedOutput(output)
        home_scores.append(output.final_score["home"])
        away_scores.append(output.final_score["away"])
        # STOP DISCARDING `quarter_log`. `#S1`. Identical seam to the NFL
        # generator, folding through the SAME shared accumulator so the two
        # sports cannot bin `h1`/`h2` differently. `final_score` handling above
        # is untouched; None unless the flag is on.
        if segment_accumulator is not None:
            segment_accumulator.add(output)
        if shape_accumulator is not None:
            # `swap` maps the neutral-site swapped run's drive owners back to the real home/away labels.
            shape_accumulator.add(output, swapped=swap)

    if symmetric:
        rating_source += "+neutral_site_symmetric"
    if _hold_base_margin is not None:
        _delta = _hold_base_margin - statistics.fmean(h - a for h, a in zip(home_scores, away_scores))
        home_scores = [h + _delta / 2.0 for h in home_scores]
        away_scores = [a - _delta / 2.0 for a in away_scores]
        print(f"[ncaaf_total_target] game={game_id} hold_margin delta={_delta:+.3f}", flush=True)
    margins = [h - a for h, a in zip(home_scores, away_scores)]
    totals = [h + a for h, a in zip(home_scores, away_scores)]
    home_win_rate = sum(1 for m in margins if m > 0) / seeds

    return SmartSimNcaafProjection(
        game_id=game_id,
        season=season,
        week=week,
        home_team=home_team,
        away_team=away_team,
        home_score_mean=round(statistics.fmean(home_scores), 3),
        away_score_mean=round(statistics.fmean(away_scores), 3),
        margin_mean=round(statistics.fmean(margins), 3),
        total_mean=round(statistics.fmean(totals), 3),
        margin_stdev=round(statistics.pstdev(margins), 3),
        total_stdev=round(statistics.pstdev(totals), 3),
        home_win_rate=round(home_win_rate, 4),
        seeds_used=seeds,
        profile_name=PROFILE_NAME,
        rating_source=rating_source,
        generated_at=datetime.now(timezone.utc).isoformat(),
        # Read from the LOADED profile's metadata, not from a constant -- the
        # point is to record which calibration actually produced this row.
        profile_source=str(NCAAF_CALIBRATION_PROFILE_METADATA.get("source") or "unknown"),
        profile_version=str(NCAAF_CALIBRATION_PROFILE_METADATA.get("version") or ""),
    )


def _load_env() -> None:
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:
        return
    load_dotenv()


def keep_sim_write(projections_csv: Path, sidecar: Path, *, season: int, week: int,
                   history_dir: Path | None = None) -> str:
    """Keep a dated copy of this write (todo #807); returns the `key=value` line to print.

    The CSV and sidecar are rewritten daily through the week, and a grade needs the
    write each game was priced off (`football_segment_distributions.archive_sim_write`).
    This is a grading record only, so it NEVER raises: the publish that follows it in
    `main` is what the board depends on.

    The import is HERE, not at module top, on purpose: refresh-worker imports this
    module in-process (`run_refresh_worker.py`, the live re-sim and ratings-cache
    paths). After a fleet ff and before its restart, an old process holding the old
    `football_segment_distributions` would fail a top-level import of these names, and
    take those paths down with it."""
    try:
        from syndicate.features.shared.football_segment_distributions import (
            archive_sim_write,
            sim_history_dir,
        )

        kept = archive_sim_write(
            projections_csv=projections_csv, sidecar=sidecar, season=season, week=week,
            history_dir=history_dir if history_dir is not None else sim_history_dir(sport="ncaaf"),
        )
    except Exception as exc:  # noqa: BLE001 -- see the docstring
        return f"sim_history_error={type(exc).__name__}: {exc}"
    return f"sim_history_kept={kept if kept is not None else 'unchanged'}"


def main() -> None:
    _load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-sp-cache", action="store_true",
                        help="Ignore any cached SP+ ratings and re-fetch. In-season a rating still moves week to week; a completed season's never does.")
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--week", type=int, required=True)
    parser.add_argument("--seeds", type=int, default=SEEDS_PER_GAME)
    parser.add_argument("--leaked-season-ppa", action="store_true",
                        help="use season-aggregate PPA (LEAKED for a completed season). "
                             "Reproduces pre-2026-08-19 behaviour for comparison only.")
    parser.add_argument("--ratings-season", type=int, default=None,
                        help="Season whose SP+ ratings to use. Defaults to --season. "
                             "SET IT TO THE PRIOR SEASON TO BACKTEST A COMPLETED ONE: "
                             "/ratings/sp?year=<completed season> returns FINAL ratings, "
                             "which contain the outcome of the games being predicted. "
                             "The rating_source records whichever season is actually "
                             "used, so a leaked run is identifiable downstream rather "
                             "than merely disclaimed here.")
    parser.add_argument("--progress-log", type=Path, default=None)
    args = parser.parse_args()
    global _SP_CACHE_REFRESH
    _SP_CACHE_REFRESH = bool(getattr(args, 'refresh_sp_cache', False))

    def log(message: str) -> None:
        if args.progress_log:
            with args.progress_log.open("a", encoding="utf-8") as handle:
                handle.write(f"{time.strftime('%H:%M:%S')} {message}\n")

    start = time.time()
    log(f"START season={args.season} week={args.week} seeds={args.seeds}")

    # KEEP THE SCHEDULE'S `completed` FLAGS HONEST. This is the producer half of
    # the games cache, and it runs HERE because this script is the NCAAF process
    # that already runs on refresh-worker on a daily interval, already holds the
    # CFBD key, and already has the quota latch wired.
    #
    # It cannot live in `ensure_games_cached`: that is reached from Flask request
    # handlers via `ncaaf_target_week`, and the web service does no on-request
    # backfill.
    #
    # Measured 2026-09-01, which is why this exists: `games_2026.json.gz` was
    # written 2026-07-21 and never re-fetched, so 888 of 888 games still read
    # `completed: False`. `ncaaf_target_week` is `min(week with an unplayed
    # game)` -> 1, permanently, and `_week_is_within_pregame_window` then trimmed
    # the board's week list to `[1]` while artifacts existed for weeks 1-13, 15.
    #
    # Best-effort, like the publish below: `refresh_games_cache` never raises,
    # and a generator must not die because a refresh did.
    try:
        from syndicate.features.football.sim_engine.smartsim2.historical_truth.ncaaf_historical_loader import (
            refresh_games_cache,
        )

        games_refresh = refresh_games_cache(args.season)
    except Exception as exc:  # noqa: BLE001 - a refresh must never fail generation
        games_refresh = {"status": "raised", "error": f"{type(exc).__name__}: {exc}"}
    # Printed every run, including the no-op ones. `status=fresh` and
    # `status=throttled` are the healthy quiet states; `status=stale` never
    # appears because a stale cache is acted on rather than reported.
    log(f"GAMES_CACHE_REFRESH {' '.join(f'{k}={v}' for k, v in games_refresh.items())}")

    # POSTSEASON CACHE (lane ncaaf-bowls). DEFAULT OFF; with the switch on, the bowls/CFP schedule is
    # fetched through the quota latch beside the regular cache, BEFORE the week state below counts it.
    try:
        from syndicate.features.ncaaf.postseason import postseason_mode, refresh_postseason_cache

        if postseason_mode() != "off":
            post = refresh_postseason_cache(args.season)
            log(f"POSTSEASON_CACHE_REFRESH mode={postseason_mode()} {' '.join(f'{k}={v}' for k, v in post.items())}")
    except Exception as exc:  # noqa: BLE001 - a refresh must never fail generation
        log(f"POSTSEASON_CACHE_REFRESH_ERROR {type(exc).__name__}: {exc}")

    # DERIVE AND PUBLISH THE WEEK STATE. The refresh above fixes THIS service's
    # copy of the games cache; web has its own disk and cannot receive that file
    # (a sub-4MB publish goes up as UTF-8 text, so a `.gz` returns
    # SKIP_READ_FAILED). This is the small owned artifact that does cross, and
    # it is what `ncaaf_target_week` reads on web -- so without it the whole
    # refresh is worker-only and the cards board stays pinned to week 1.
    try:
        from syndicate.features.football.sim_engine.smartsim2.historical_truth.ncaaf_historical_loader import (
            load_games_season,
        )
        from syndicate.features.ncaaf.week_state import build_week_state, write_week_state

        state = build_week_state(args.season, games=load_games_season(args.season), now=time.time())
        state_path = write_week_state(state)
        try:
            from syndicate.features.shared.artifact_publisher import publish_hot_artifact

            state_published = publish_hot_artifact(state_path)
        except Exception as exc:  # noqa: BLE001 - transfer must never fail generation
            state_published = False
            log(f"WEEK_STATE_PUBLISH_ERROR {type(exc).__name__}: {exc}")
        # `stale_completion_flags` is the number this exists to surface: games
        # whose kickoff is well past that the source still calls unplayed. It
        # was 8 on the frozen 2026 snapshot and is 0 on a healthy one.
        log(
            f"WEEK_STATE season={args.season} games={state['games']} "
            f"weeks={len(state['weeks'])} stale_completion_flags={state['stale_completion_flags']} "
            f"published={state_published} path={state_path}"
        )
    except Exception as exc:  # noqa: BLE001 - a derived artifact must not fail generation
        log(f"WEEK_STATE_ERROR {type(exc).__name__}: {exc}")

    schedule_rows = load_engine_schedule(args.season, args.week)
    log(f"ENGINE_SCHEDULE rows={len(schedule_rows)}")

    cfbd_games = load_cfbd_games(args.season, args.week)
    log(f"CFBD_GAMES fbs_vs_any={len(cfbd_games)}")

    used_cfbd_schedule_fallback = False
    if not schedule_rows:
        schedule_rows = games_from_cfbd_when_engine_schedule_empty(cfbd_games)
        used_cfbd_schedule_fallback = True
        log(f"ENGINE_SCHEDULE_EMPTY falling back to CFBD games directly rows={len(schedule_rows)}")

    # AS-OF, not season-aggregate. `load_ppa_ratings_with_fallback` is retained
    # below for reference and for the `--leaked-season-ppa` escape hatch, but the
    # default is now leak-free. See `load_ppa_ratings_asof`.
    if args.leaked_season_ppa:
        ppa_index, rating_source = load_ppa_ratings_with_fallback(args.season)
        print("WARNING: --leaked-season-ppa in use. Ratings contain the games "
              "being predicted; any accuracy number from this run is an UPPER "
              "BOUND, not a measurement.", flush=True)
    else:
        ppa_index, rating_source = load_ppa_ratings_asof(args.season, args.week)
    # PROVENANCE TRAVELS WITH THE NUMBER. When PPA came from a stale cache --
    # which is what happens while the CFBD monthly quota is exhausted -- every
    # row this run writes carries that fact in `rating_source`, the same column
    # that already distinguishes which SEASON's ratings were used. A cached
    # rating that reads identically to a fresh one is precisely the confusion
    # this column exists to prevent, and the whole reason the stale fallback is
    # safe to have at all.
    if PPA_CACHE_AGE_HOURS is not None:
        rating_source = f"{rating_source}[ppa_cache_age_hours={PPA_CACHE_AGE_HOURS:g}]"
        log(f"PPA_FROM_CACHE age_hours={PPA_CACHE_AGE_HOURS:g} -- stamped into rating_source")
    log(f"PPA_RATINGS teams={len(ppa_index)} rating_source={rating_source}")

    # SP+ is the primary rating source; PPA above stays as the per-team fallback.
    ratings_season = args.ratings_season if args.ratings_season is not None else args.season
    sp_index, sp_refresh = resolve_sp_ratings(ratings_season)
    log(format_sp_refresh_line(sp_refresh))
    # THE SEASON-TO-DATE BLEND replaces the SP+ index from week 3 on (see
    # `resolve_inseason_blend`). It reads the `/ppa/games` weeks that
    # `load_ppa_ratings_asof` above already fetched (memoised), so it adds no
    # CFBD call. `--leaked-season-ppa` reproduces the pre-2026-08-19 generator
    # and so never blends.
    if args.leaked_season_ppa:
        blend_index, blend_reason = None, "leaked_season_ppa_flag"
    else:
        blend_index, blend_reason = resolve_inseason_blend(args.season, args.week, sp_index)
    if blend_index is not None:
        sp_index = blend_index
        rating_source = (f"{inseason_blend_rating_source(args.season, args.week)}"
                         f"[scale={SP_RATING_SCALE:g}]+{rating_source}")
    else:
        print(f"INSEASON_BLEND season={args.season} week={args.week} status=skipped reason={blend_reason}", flush=True)
    log(f"INSEASON_BLEND applied={blend_index is not None} reason={blend_reason}")
    sp_means = sp_league_means(sp_index)
    if sp_index and blend_index is None:
        rating_source = f"cfbd_sp_plus_{ratings_season}[scale={SP_RATING_SCALE:g}]+{rating_source}"
    if ratings_season != args.season:
        log(f"RATINGS_SEASON_OVERRIDE ratings={ratings_season} games={args.season} "
            f"(prior-season ratings -> leak-free backtest)" )
    log(f"SP_RATINGS teams={len(sp_index)} off_mean={sp_means[0]:.2f} def_mean={sp_means[1]:.2f}")

    total_target_table = (
        _load_total_target_table(args.season, args.week, cfbd_games)
        if _total_target.target_mode() == "own" else None
    )
    projections: list[SmartSimNcaafProjection] = []
    # ABSENT => OFF => no accumulator is built and no sidecar is written.
    segments_enabled = segment_distributions_enabled()
    segment_blocks: dict[str, dict] = {}
    skipped_no_cfbd_match: list[str] = []
    skipped_not_fbs_vs_fbs: list[str] = []

    # CLOSE ANCHOR market totals: read ONLY when the anchor is on, from the SAME
    # merged line index the NCAAF board joins on (OddsAPI quote log, CFBD fill),
    # so the anchor and the board can never disagree about what the market said.
    close_market_lines: dict = {}
    close_key_fn = None
    if _close_anchor_alpha() > 0.0 or _margin_anchor_alpha() > 0.0:
        try:
            from syndicate.features.ncaaf import cards as _ncaaf_cards

            close_key_fn = _ncaaf_cards._normalize_text
            close_market_lines = _ncaaf_cards._smartsim2_standalone_market_lines(
                args.season,
                args.week,
                kickoff_dates=_ncaaf_cards._ncaaf_week_kickoff_dates(args.season, args.week),
            ) or {}
        except Exception as exc:  # a missing market is "no anchor", never a failed slate
            log(f"CLOSE_ANCHOR_MARKET_READ_FAILED {type(exc).__name__}: {exc}")
        log(
            f"CLOSE_ANCHOR alpha={_close_anchor_alpha():g} margin_alpha={_margin_anchor_alpha():g} "
            f"market_games={len(close_market_lines)}"
        )

    for row in schedule_rows:
        home_team = str(row.get("home_team") or "").strip()
        away_team = str(row.get("away_team") or "").strip()
        if not home_team or not away_team:
            continue
        cfbd_game = cfbd_games.get((norm(home_team), norm(away_team)))
        if cfbd_game is None:
            skipped_no_cfbd_match.append(f"{away_team} @ {home_team}")
            continue
        if cfbd_game.get("homeClassification") != "fbs" or cfbd_game.get("awayClassification") != "fbs":
            skipped_not_fbs_vs_fbs.append(f"{away_team} @ {home_team}")
            continue
        game_id = str(cfbd_game.get("id") or f"{args.season}_{args.week}_{home_team}_{away_team}".replace(" ", "_"))
        segment_accumulator = FootballSegmentAccumulator() if segments_enabled else None
        shape_accumulator = ShapeAccumulator() if (segments_enabled and shape_enabled()) else None
        projection = build_projection(
            season=args.season,
            week=args.week,
            home_team=home_team,
            away_team=away_team,
            game_id=game_id,
            ppa_index=ppa_index,
            sp_index=sp_index,
            sp_means=sp_means,
            rating_source=rating_source,
            seeds=args.seeds,
            segment_accumulator=segment_accumulator,
            shape_accumulator=shape_accumulator,
            neutral_site=bool(cfbd_game.get("neutralSite")),
            market_total=(
                (close_market_lines.get((close_key_fn(home_team), close_key_fn(away_team))) or {}).get("market_total")
                if close_key_fn is not None
                else None
            ),
            market_margin=(
                (close_market_lines.get((close_key_fn(home_team), close_key_fn(away_team))) or {}).get("market_margin")
                if close_key_fn is not None
                else None
            ),
            total_target_table=total_target_table,
        )
        projections.append(projection)
        if segment_accumulator is not None:
            block = segment_accumulator.payload()
            if block is not None:
                if shape_accumulator is not None:
                    shape_block = shape_accumulator.payload()
                    if shape_block is not None:
                        block = {**block, "shape": shape_block}
                segment_blocks[str(game_id)] = block
        log(f"PROJECTED {away_team} @ {home_team} -> {projection.home_score_mean:.1f}-{projection.away_score_mean:.1f}")

    path = write_projection_artifact(projections, season=args.season, week=args.week, data_root=DATA_ROOT)
    # ABSENT => OFF => no sidecar, and the CSV above is byte-identical to the
    # one this script wrote before segment capture existed.
    if segments_enabled:
        segment_path = write_segment_distributions_artifact(
            segment_blocks, season=args.season, week=args.week, data_root=DATA_ROOT
        )
        log(f"SEGMENT_DISTRIBUTIONS path={segment_path} games={len(segment_blocks)} bytes={segment_path.stat().st_size}")
        print(f"segment_distributions_path={segment_path}", flush=True)
        print(f"segment_distributions_games={len(segment_blocks)}", flush=True)
        print(f"segment_distributions_bytes={segment_path.stat().st_size}", flush=True)
        print(keep_sim_write(path, segment_path, season=args.season, week=args.week), flush=True)
    else:
        print("segment_distributions=off", flush=True)
    elapsed = time.time() - start

    log(f"WRITE_DONE path={path} projections={len(projections)} elapsed={elapsed:.1f}s")
    log(f"SKIPPED_NO_CFBD_MATCH count={len(skipped_no_cfbd_match)} {skipped_no_cfbd_match}")
    log(f"SKIPPED_NOT_FBS_VS_FBS count={len(skipped_not_fbs_vs_fbs)} {skipped_not_fbs_vs_fbs}")
    print(f"engine_schedule_rows={len(schedule_rows)}")
    print(f"used_cfbd_schedule_fallback={used_cfbd_schedule_fallback}")
    print(f"rating_source={rating_source}")
    print(f"projections_written={len(projections)}")
    print(f"skipped_no_cfbd_match={len(skipped_no_cfbd_match)}: {skipped_no_cfbd_match}")
    print(f"skipped_not_fbs_vs_fbs={len(skipped_not_fbs_vs_fbs)}: {skipped_not_fbs_vs_fbs}")
    print(f"elapsed_seconds={elapsed:.1f}")
    print(f"artifact_path={path}")

    # PUBLISH TO WEB. Without this the whole run is inert for the board.
    #
    # Measured 2026-08-19: refresh-worker regenerated this artifact on its own
    # disk and the served board did not move for HOURS, because the worker and
    # web do not share a disk and nothing pushed the file across. Web reads
    # SYNDICATE_NCAAF_SOURCE_ROOT (its MOUNTED DISK); the only other way in is
    # committing the CSV to git and riding a web deploy, which is a deploy per
    # model change and leaves the worker's own autorun pointless.
    #
    # The relative path lands where web already reads: the worker publishes
    # `ncaaf_source/data/smartsim2_projections_<season>_wk<week>.csv` relative
    # to SYNDICATE_DATA_ROOT, and web writes it under its own data root --
    # `/opt/render/project/data/ncaaf_source/data/...`, which is exactly
    # SYNDICATE_NCAAF_SOURCE_ROOT. So no read-path change is needed on web.
    #
    # Best-effort by design: publish_hot_artifact never raises and returns
    # False when unconfigured (every local run), when the path is not
    # allowlisted, or on a network error. A generator must not fail because a
    # transfer did -- the artifact on disk is still correct and still the
    # output of this script.
    try:
        from syndicate.features.shared.artifact_publisher import publish_hot_artifact

        published = publish_hot_artifact(Path(path))
    except Exception as exc:  # noqa: BLE001 - transfer must never fail generation
        published = False
        print(f"artifact_publish_error={type(exc).__name__}: {exc}", flush=True)
    # Printed either way. `published=False` on the worker means the board is
    # still serving whatever it had -- the condition that was invisible for the
    # entire life of this gap, and the first thing to check when a model change
    # does not show up.
    print(f"artifact_published={published}", flush=True)


if __name__ == "__main__":
    main()
