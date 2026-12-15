"""Daily NHL player-data jobs: a read-only AGE ALARM by default, a rebuild only when the env switch is on.

Plan row 17 (2026-12-14). NHL player data was rebuilt only by hand. Two supervisor jobs now call this:

    nhl_player_data_job.py game-logs     # 11:12 UTC  player_game_stats.csv + prior-season player_game_log_<season>.csv
    nhl_player_data_job.py boxscore-pbp  # 11:13 UTC  alarm only: newest boxscore cache file + the in-season rate CSVs

Default (SYNDICATE_NHL_PLAYER_DATA_DAILY unset/false): NOTHING is built. Each subcommand reads the artifacts' ages and
exits AGE_STALE_RC (5) with one printed line per stale artifact -- the watchdog emails on a non-zero rc. Turning the
switch on re-runs the game-log builder (boxscore-pbp has nothing to build). Not needed in production: the logs and
the season rate files are already refreshed daily by other paths; this job's value is the alarm.

AGE SOURCE: these artifacts are CSVs with NO embedded `generated_at`, so the alarm reads FILE MTIME. That is sound
here because every builder rewrites its whole file on each run (an `os.replace` of a fresh temp file), so mtime is the
last successful build. (The MLB season artifacts are JSON with `generated_at`; this is the one difference.)

THRESHOLDS (in-season NHL plays most days):
  player_game_stats.csv        3 days  -- the odds-refresh writer appends every game day; 3 days misses at most one
                                           All-Star/holiday gap without alarming a real outage.
  player_game_log_<season>.csv CLOSED prior seasons never change, so they only need to EXIST (missing = alarm,
                                           never age-checked: a 67-day-old closed season is correct). The CURRENT
                                           season's log, if present, gets the 3-day limit.
  <stem>_<season>.csv rate CSVs 7 days (the files the sim reads; the in-season refresh rewrites them daily) -- season-aggregate rates over hundreds of games: a week of staleness
                                           moves them by a few games' worth, a month by a trade deadline.
OFF-SEASON: July-September exit 0 without a check. The calendar is used rather than "no games in N days" because the
newest game date is itself read from the files being alarmed on (a dead feed would look like an off-season).

NHL player data is NOT filled by this job: `nhl-season-to-date` (11:05) already caches this season's boxscore, landing and
play-by-play for every finished game into `ingestion_cache/`, so the switch-on path does not re-fetch that.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

DAILY_ENV = "SYNDICATE_NHL_PLAYER_DATA_DAILY"
AGE_STALE_RC = 5
STATS_MAX_AGE_DAYS = 3.0
RATES_MAX_AGE_DAYS = 7.0
OFF_SEASON_MONTHS = frozenset({7, 8, 9})

# The files the sim READS in-season: loaders prefer `<stem>_<season>.csv` over `<stem>_latest.csv`
# (features/loaders.py), and the in-season refresh rewrites them. `_latest` is last season's frozen base and is
# never age-checked (a 2026-12-15 alarm on `_latest` was a false alarm: the season files were hours old).
RATE_STEMS = ("player_rates", "team_rates", "team_special_teams")
CACHE_MAX_AGE_DAYS = 3.0
BUILD_STEPS = {
    "game-logs": (("scripts/build_nhl_player_game_logs.py",),),
    # Nothing to build: `nhl-season-to-date` fills ingestion_cache/, and the in-season refresh
    # (inseason_season_inputs.refresh_inseason_season_inputs, run by refresh_nhl_oddsapi.py) rewrites the season
    # rate files. The old full-truth builders REFUSE on the fleet (no truth/raw) and would only rewrite `_latest`,
    # last season's base, which is not what the sim reads. This subcommand is an age alarm only.
    "boxscore-pbp": (),
}


def daily_on(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(DAILY_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def nhl_root(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    override = str(env.get("SYNDICATE_NHL_SOURCE_ROOT") or "").strip()
    if override:
        return Path(override)
    return Path(env.get("SYNDICATE_DATA_ROOT") or str(REPO / "data")) / "nhl_source"


def current_season_start(today: dt.date) -> int:
    return today.year if today.month >= 9 else today.year - 1


def expected_artifacts(root: Path, subcommand: str, today: dt.date) -> list[tuple[Path, float | None]]:
    """(path, max age in days or None = existence only) for every artifact the subcommand is responsible for."""
    raw = root / "source_artifacts" / "data" / "raw"
    if subcommand == "game-logs":
        start = current_season_start(today)
        out = [(raw / "player_game_stats.csv", STATS_MAX_AGE_DAYS)]
        out += [(raw / f"player_game_log_{y}{y + 1}.csv", None) for y in range(start - 3, start)]
        current = raw / f"player_game_log_{start}{start + 1}.csv"
        if current.is_file():
            out.append((current, STATS_MAX_AGE_DAYS))
        return out
    start = current_season_start(today)
    season = f"{start}-{start + 1}"
    out = [(root / "data" / "processed" / f"{stem}_{season}.csv", RATES_MAX_AGE_DAYS) for stem in RATE_STEMS]
    cache = root / "data" / "ingestion_cache"
    newest = max(cache.glob("boxscore_*.json"), key=lambda p: p.stat().st_mtime, default=None) if cache.is_dir() else None
    out.append((newest or cache / "boxscore_MISSING.json", CACHE_MAX_AGE_DAYS))
    return out


def stale_artifacts(root: Path, subcommand: str, now: dt.datetime) -> list[tuple[Path, float | None, float | None]]:
    """(path, age in days or None if missing, limit) for each artifact missing or older than its limit."""
    out = []
    for path, limit in expected_artifacts(root, subcommand, now.date()):
        if not path.is_file():
            out.append((path, None, limit))
            continue
        age = (now.timestamp() - path.stat().st_mtime) / 86400
        if limit is not None and age > limit:
            out.append((path, age, limit))
    return out


def run_script(argv: tuple[str, ...], env: dict[str, str]) -> int:
    return subprocess.run([sys.executable, *argv], cwd=str(REPO), env=env).returncode


def age_check(root: Path, subcommand: str, now: dt.datetime) -> int:
    stale = stale_artifacts(root, subcommand, now)
    for path, age, limit in stale:
        shown = "missing" if age is None else f"{age:.1f} days old"
        print(f"STALE {path}: {shown} (limit {limit:g} days, file mtime)" if limit is not None else f"STALE {path}: missing (closed season log must exist)", flush=True)
    if stale:
        print(f"AGE ALARM nhl-{subcommand}: {len(stale)} NHL artifact(s) stale; the daily rebuild is off "
              f"({DAILY_ENV} unset) or failed.", flush=True)
        return AGE_STALE_RC
    print(f"AGE OK nhl-{subcommand} ({now.date()}): every artifact is within its limit", flush=True)
    return 0


def main(argv: list[str] | None = None, *, now: dt.datetime | None = None,
         env: dict[str, str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("subcommand", choices=sorted(BUILD_STEPS))
    args = ap.parse_args(argv)
    env = dict(os.environ if env is None else env)
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.month in OFF_SEASON_MONTHS:
        print(f"NHL off-season ({now.date()}): nhl-{args.subcommand} skipped", flush=True)
        return 0
    root = nhl_root(env)
    if daily_on(env):
        # The rate builders resolve their truth/cache/output dirs from SYNDICATE_ARTIFACT_ROOT_NHL, else the
        # CHECKOUT's data/nhl_source -- which on the fleet is not the data root. Point them at the data root.
        child_env = dict(env)
        child_env.setdefault("SYNDICATE_ARTIFACT_ROOT_NHL", str(root))
        for step in BUILD_STEPS[args.subcommand]:
            rc = run_script(step, child_env)
            if rc != 0:
                print(f"NHL BUILD FAILED rc={rc}: {' '.join(step)}", flush=True)
                if "fetch" not in step[0]:  # a fetch is cache-first and retried tomorrow; a builder failure alarms
                    return rc
    return age_check(root, args.subcommand, now)


if __name__ == "__main__":
    sys.exit(main())
