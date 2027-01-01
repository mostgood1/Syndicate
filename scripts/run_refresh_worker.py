from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared.ops_refresh import launch_refresh_run
from syndicate.features.shared.ops_refresh import _active_sports_for_date
from syndicate.features.shared.ops_refresh import _REFRESH_WORKER_LANE_KEY
from syndicate.features.shared.ops_refresh import _refresh_lane_key
from syndicate.features.shared.ops_refresh import _refresh_manifest_filename
from syndicate.features.shared.process_liveness import pid_is_alive
from pipeline.intelligence_state import start_intelligence_state_background_loop
from syndicate.features.shared.timezone import central_datetime_from_epoch
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.shared.football_season import football_season
from syndicate.features.shared.live_refresh_loop import _run_mlb_sim_tick
from syndicate.features.shared.service_identity import service_marker


def _refresh_state_store() -> dict[str, Any]:
    from syndicate.features.shared.refresh_state_store import assert_refresh_state_backend_ready
    from syndicate.features.shared.refresh_state_store import data_root
    from syndicate.features.shared.refresh_state_store import read_json_file
    from syndicate.features.shared.refresh_state_store import reports_root
    from syndicate.features.shared.refresh_state_store import write_json_file

    return {
        "assert_refresh_state_backend_ready": assert_refresh_state_backend_ready,
        "data_root": data_root,
        "read_json_file": read_json_file,
        "reports_root": reports_root,
        "write_json_file": write_json_file,
    }


def _bootstrap_soccer_seed_files(*, relative_subdir: str, glob_pattern: str) -> list[str]:
    # Shared by _bootstrap_soccer_player_seed_files (#145) and
    # _bootstrap_soccer_schedule_seed_files (#170 follow-up) -- same
    # deliberately narrow, provably safe pattern: only ever copies files
    # into a subdirectory that has NONE matching yet, so it can never touch
    # or replace anything the real pipeline has already written. See
    # _bootstrap_soccer_player_seed_files's own comment for why this doesn't
    # reuse bootstrap_data_root.py's sync.
    #
    # That sync was "copy whenever the content differs", and the reason given
    # here for not reusing it -- it must never replace what the pipeline has
    # already written -- turned out to be the real defect in it, not just a
    # reason to keep this one narrow. Measured 2026-08-20: the boot sync
    # replaced a current La Liga recommendations artifact on web's disk with the
    # month-old committed mirror, and the card served a finished 1-1 match as a
    # 0-0 that had not kicked off. `bootstrap_data_root` is now seed-only for
    # every artifact root, so the two agree; this seeder stays as it is because
    # "a subdirectory with none matching yet" is a narrower and cheaper test than
    # the per-file one, not because the shared path is still unsafe.
    try:
        data_root = _refresh_state_store()["data_root"]()
    except Exception as exc:
        print(f"[refresh_worker] SOCCER_SEED_BOOTSTRAP_SKIPPED subdir={relative_subdir} error={type(exc).__name__}: {exc}", flush=True)
        return []
    source_root = REPO_ROOT / "data" / "soccer_source"
    if not source_root.is_dir():
        # `#362`: was a silent `return []`. Copying nothing because everything is
        # already present and copying nothing because the source tree is not
        # THERE are opposite facts that rendered identically -- and the caller
        # only printed on a non-empty result, so both looked like a healthy boot.
        print(
            f"[refresh_worker] SOCCER_SEED_CENSUS subdir={relative_subdir} source_root_missing={source_root}",
            flush=True,
        )
        return []
    seeded_leagues: list[str] = []
    already_present: list[str] = []
    no_source: list[str] = []
    for league_dir in sorted(source_root.iterdir()):
        if not league_dir.is_dir():
            continue
        source_dir = league_dir / relative_subdir
        source_files = sorted(source_dir.glob(glob_pattern)) if source_dir.is_dir() else []
        if not source_files:
            no_source.append(league_dir.name)
            continue
        dest_dir = data_root / "soccer_source" / league_dir.name / relative_subdir
        existing = list(dest_dir.glob(glob_pattern)) if dest_dir.is_dir() else []
        if existing:
            already_present.append(league_dir.name)
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src_file in source_files:
            shutil.copy2(src_file, dest_dir / src_file.name)
        seeded_leagues.append(league_dir.name)
    # Printed UNCONDITIONALLY and on every boot. A seeder that speaks only when it
    # copies cannot answer "is this league's input on the disk?", which is the
    # only question anyone ever asks it -- and answering it previously required a
    # deploy, because refresh-worker serves no HTTP and its disk is unreadable
    # from anywhere else.
    print(
        f"[refresh_worker] SOCCER_SEED_CENSUS subdir={relative_subdir} "
        f"seeded={sorted(seeded_leagues)} already_present={sorted(already_present)} "
        f"no_source_in_checkout={sorted(no_source)}",
        flush=True,
    )
    return seeded_leagues


def _bootstrap_soccer_player_seed_files() -> None:
    # #145. Root-caused live 2026-07-30: soccer's per-league player-roster
    # seed CSVs (data/soccer_source/{league}/players/players_{season}.csv --
    # committed to git, e.g. 572 real MLS players) are what
    # scripts/build_soccer_artifacts.py's _load_player_rows reads to run
    # SoccerSim's player-props pass (simulate_props). That function has no
    # error path at all for a missing file -- an empty players/ dir just
    # silently returns [], so simulate_props() ran "successfully" every
    # cycle producing real match-level sims (team ratings/history ARE
    # present) but zero player projections, with no error anywhere to catch.
    # Root cause: refresh_odds_sources.py's soccer steps resolve
    # --source-root to the PERSISTENT DATA DISK
    # (_local_source_bundle_root -> SYNDICATE_DATA_ROOT/soccer_source), not
    # the git checkout -- and unlike web (syndicate/app.py's
    # _bootstrap_hosted_data, gated the same way), refresh-worker (a plain
    # script, no Flask app) never ran ANY bootstrap sync from git onto its
    # own disk. The committed players CSVs were real and correct the whole
    # time; refresh-worker's disk just never received them.
    seeded_leagues = _bootstrap_soccer_seed_files(relative_subdir="players", glob_pattern="players_*.csv")
    if seeded_leagues:
        print(f"[refresh_worker] SOCCER_PLAYER_SEED_BOOTSTRAPPED leagues={seeded_leagues}", flush=True)


def _bootstrap_soccer_schedule_seed_files() -> None:
    # #170 follow-up, root-caused 2026-08-01: soccer's per-league schedule
    # artifact (data/soccer_source/{league}/api/schedule/schedule_{season}.json
    # -- committed to git) is what syndicate/features/soccer/sources.py's
    # schedule_payload/available_weeks/default_week read to resolve "which
    # week is today" for the props/picks pipeline (build_props_page_context,
    # week-keyed not date-keyed). default_week() has an explicit fallback
    # (`if not weeks: return 1`) for exactly the missing-schedule case, but
    # week 1 is always in the past for an in-season league, so
    # week_date_list(league, season, 1) resolves to an empty date list --
    # every player-prop rank card silently comes back empty regardless of
    # how fresh or correct the underlying picks/recommendations data is.
    # Confirmed by direct local reproduction: build_props_page_context('mls',
    # None, None) produced 0 rank cards against a source root missing only
    # schedule_2026.json, and 36 real rank cards once it was added back --
    # everything else (player_props, picks.csv PROP rows) was already
    # correct. Same missing-bootstrap root cause as #145/#146, just for a
    # different file that per-cycle pull_hot_artifacts's date-scoped pattern
    # match can never reach either (schedule_2026.json has no date suffix).
    seeded_leagues = _bootstrap_soccer_seed_files(relative_subdir="api/schedule", glob_pattern="schedule_*.json")
    if seeded_leagues:
        print(f"[refresh_worker] SOCCER_SCHEDULE_SEED_BOOTSTRAPPED leagues={seeded_leagues}", flush=True)


def _bootstrap_soccer_history_seed_files() -> None:
    # Third of the same family as #145 (players) and #170 (schedule), and the
    # one that was actually stopping every non-MLS sim from producing anything.
    #
    # `build_soccer_artifacts.py`'s `_load_team_ratings` reads per-league match
    # history from its `--source-root`, which on the worker is the RUNTIME disk.
    # The history CSVs are committed to git for all nine non-MLS leagues and
    # nothing ever copied them across, so the sim raised
    #
    #   "no match history under <root>/<league>/history;
    #    run fetch_soccer_history_local.py --kind matches first"
    #
    # and exited in TWO SECONDS, before writing any artifact. Reproduced
    # directly against an empty source root, 2026-08-08.
    #
    # MLS is legitimately absent here and must stay absent: it has no
    # `history/` directory in git because it sources team history from ASA
    # (`fetch_asa_mls_team_history`) instead. That is exactly why MLS was the
    # ONE league still producing recommendations while the other nine went
    # silent -- the split that made this look like a per-league data problem
    # for two sessions.
    #
    # Note this is the SECOND stage of the same failure: `c9fbb736` fixed the
    # schedule read (which had pinned every league to `--week 1`), and the run
    # then got one step further and died here instead. Both had to be fixed;
    # neither alone produces a sim.
    # BOTH ratings inputs, because `_load_team_ratings` has TWO disk branches and
    # seeding one of them is what left this half-fixed for a further session
    # (`#361`):
    #
    #   mls                                    live ASA fetch, nothing on disk
    #   eredivisie/primeira/championship/       <league>/history/matches_*.csv
    #     belgian_pro_league                      -- seeded since the comment above
    #   epl/la_liga/bundesliga/serie_a/ligue_1  <league>/team_history/teams_*.csv
    #                                             -- NOT seeded until now
    #
    # Both raise `SystemExit` on an empty glob, so both exit ~10s before writing
    # anything. Measured 2026-08-11: after the `history` seeding landed, the four
    # goals-based leagues began writing and la_liga did not -- 44 launches, 0
    # writes -- and the split read as a per-league data problem rather than as a
    # per-BRANCH one for most of a session.
    #
    # This is latent for four more leagues, not just a la_liga fix. epl,
    # bundesliga, serie_a and ligue_1 take the same Understat branch and open on
    # 08-21/08-22/08-28, so they sit outside the 7-day sim horizon today and would
    # each have failed identically on entering it.
    seeded_leagues = _bootstrap_soccer_seed_files(relative_subdir="history", glob_pattern="*.csv")
    if seeded_leagues:
        print(f"[refresh_worker] SOCCER_HISTORY_SEED_BOOTSTRAPPED leagues={seeded_leagues}", flush=True)

    # `espn_match_stats.json` LIVES IN THE SAME `history/` DIRECTORY AND THE
    # `*.csv` GLOB ABOVE SILENTLY EXCLUDES IT.
    #
    # FOUND BY MEASUREMENT, on the first soccer `sim_input_report` ever
    # published from production (2026-09-07T19:42:35Z, host=worker,
    # data_root=/opt/render/project/data). Everything derived from
    # `matches_*.csv` read `ok` -- shots_per_match, corners_per_match,
    # points_per_match -- and every field derived from the ESPN file alarmed:
    # `possession_metrics.possession_share`, both `set_piece_xg_share` sites,
    # and `availability_metrics.availability_index`. Same directory, opposite
    # verdicts, which is what named the glob as the cause.
    #
    # It is git-tracked for 9 leagues (636KB-1.18MB each) and had been sitting
    # in the checkout since 2026-08-19 while the worker's disk never received
    # it. refresh-worker runs NO general bootstrap -- see the comment on
    # `_bootstrap_soccer_player_seed_files`: it is a plain script with no Flask
    # app, so `_bootstrap_hosted_data` never runs here and these narrow seeders
    # are the only path from the checkout onto this disk.
    #
    # Its own glob, not a widened `*` on the call above: the seeder skips a
    # directory that already has ANY file matching the pattern, so widening it
    # to `*` would make the existing `matches_*.csv` suppress the JSON forever.
    # A separate pattern gets its own presence test, which is exactly what makes
    # this copy reachable at all.
    seeded_espn = _bootstrap_soccer_seed_files(
        relative_subdir="history", glob_pattern="espn_match_stats.json")
    if seeded_espn:
        print(f"[refresh_worker] SOCCER_ESPN_STATS_SEED_BOOTSTRAPPED leagues={seeded_espn}", flush=True)
    seeded_team_history = _bootstrap_soccer_seed_files(relative_subdir="team_history", glob_pattern="teams_*.csv")
    if seeded_team_history:
        print(
            f"[refresh_worker] SOCCER_TEAM_HISTORY_SEED_BOOTSTRAPPED leagues={seeded_team_history}",
            flush=True,
        )


def _default_latest_manifest_path() -> Path:
    # This poll loop only ever runs on refresh-worker, and it's the only
    # process that claims queued/external-runner contracts -- so its manifest
    # must always be refresh-worker's own lane (matching the same hardcoded
    # lane launch_refresh_run resolves external-runner launches to), regardless
    # of which service actually enqueued the job.
    lane_key = _refresh_lane_key(_REFRESH_WORKER_LANE_KEY)
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / _refresh_manifest_filename(lane_key)


def _default_worker_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "refresh_worker_status.json"


def _default_poll_seconds() -> float:
    raw_value = str(os.environ.get("SYNDICATE_REFRESH_WORKER_POLL_SECONDS") or "30").strip()
    try:
        poll_seconds = float(raw_value)
    except ValueError:
        poll_seconds = 30.0
    return max(1.0, poll_seconds)


def _default_max_active_jobs() -> int:
    raw_value = str(os.environ.get("SYNDICATE_REFRESH_WORKER_MAX_ACTIVE_JOBS") or "1").strip()
    try:
        value = int(raw_value)
    except ValueError:
        value = 1
    return max(1, value)


def _default_stuck_claim_timeout_minutes() -> int:
    raw_value = str(os.environ.get("SYNDICATE_REFRESH_WORKER_STUCK_CLAIM_TIMEOUT_MINUTES") or "15").strip()
    try:
        value = int(raw_value)
    except ValueError:
        value = 15
    return max(1, value)


def _mlb_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("MLB_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _mlb_live_lens_report_path(selected_date: str) -> Path:
    data_root = _refresh_state_store()["data_root"]()
    date_slug = str(selected_date or "").replace("-", "_")
    return data_root / "mlb_source" / "source_artifacts" / "data" / "live_lens" / f"live_lens_report_{date_slug}.json"


def _file_age_seconds(path: Path) -> float | None:
    try:
        stat_result = path.stat()
    except Exception:
        return None
    return max(0.0, time.time() - float(stat_result.st_mtime))


def _mlb_live_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("MLB_LIVE_ODDSAPI_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 60)
    except ValueError:
        value = 60
    return max(1, value)


def _launch_autorun_mlb_refresh(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    if not _mlb_auto_refresh_enabled():
        return False
    selected_date = central_today_iso()
    report_path = _mlb_live_lens_report_path(selected_date)
    report_age_seconds = _file_age_seconds(report_path)
    if report_age_seconds is not None and report_age_seconds < float(_mlb_live_refresh_interval_seconds()):
        return False

    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="mlb",
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode=str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MODE") or "full"),
            launch_mode="web_process",
        )
    except Exception as exc:
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-launch MLB refresh: {type(exc).__name__}: {exc}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched MLB refresh because {selected_date} report was stale.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(result.get("pid") or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# NFL/NCAAF/NCAAB have no live worker coverage today -- they only ever
# refreshed via the daily-update GHA cron, since live_refresh_loop.py's
# adaptive tick only covers MLB/NBA/WNBA/NHL. Mirrors the MLB autorun above,
# but these are weekly (not daily) sports, so it uses its own last-attempt
# marker for staleness instead of a per-date report file, and reuses
# ops_refresh's own season-window gate rather than duplicating those windows
# here.
def _weekly_sports_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("WEEKLY_SPORTS_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _weekly_sports_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("WEEKLY_SPORTS_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 21600)
    except ValueError:
        value = 21600
    return max(1, value)


def _weekly_sports_autorun_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "weekly_sports_autorun_status.json"


def _active_weekly_sports_for_date(selected_date: str) -> str:
    """Weekly sports this autorun still owns -- i.e. the ones NOT on the fast tick.

    The other half of the ownership partition described in
    live_refresh_loop.py's `_weekly_sport_claimed_by_fast_tick`. A sport with
    games in the horizon belongs to the fast odds tick (prices move all day and
    a 6-hourly capture left the NFL board 24 hours stale); a sport with no games
    stays here for schedule/artifact work.

    Dropping them here is what keeps the write race impossible. Both sides call
    the SAME predicate, so a sport is claimed by exactly one owner. If this ever
    stops mirroring the loop's exclusion, two refresh runs can target the same
    non-date-partitioned football artifacts again -- the reason the blanket
    split existed in the first place.
    """
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    candidates = [sport for sport in ("nfl", "ncaaf", "ncaab", "wncaab") if sport in active]
    try:
        from syndicate.features.shared.live_refresh_loop import _weekly_sport_claimed_by_fast_tick

        candidates = [
            sport for sport in candidates if not _weekly_sport_claimed_by_fast_tick(sport, selected_date)
        ]
    except Exception:
        # Cannot resolve ownership -> YIELD, do not run them here.
        #
        # The two failure directions are not symmetric. The fast tick claims on
        # unknown, so yielding here means at worst nobody runs a weekly sport
        # for a cycle -- a stale board, which is visible and which
        # audit_slate_coverage.py (#264) is built to catch. Running them anyway
        # would mean BOTH owners writing the same non-date-partitioned football
        # artifact, which corrupts silently and is the exact race the blanket
        # split existed to prevent. Prefer the loud failure.
        return ""
    return ",".join(candidates)


def _launch_autorun_weekly_sports_refresh(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    if not _weekly_sports_auto_refresh_enabled():
        return False
    selected_date = central_today_iso()
    weekly_sports = _active_weekly_sports_for_date(selected_date)
    if not weekly_sports:
        return False

    status_path = _weekly_sports_autorun_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_weekly_sports_refresh_interval_seconds()):
        return False

    try:
        result = launch_refresh_run(
            date=selected_date,
            sports=weekly_sports,
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode=str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MODE") or "full"),
            launch_mode="web_process",
        )
    except Exception as exc:
        _refresh_state_store()["write_json_file"](status_path, {"epoch": time.time(), "sports": weekly_sports, "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-launch weekly-sports refresh ({weekly_sports}): {type(exc).__name__}: {exc}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False

    _refresh_state_store()["write_json_file"](status_path, {"epoch": time.time(), "sports": weekly_sports, "date": selected_date})
    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched weekly-sports refresh ({weekly_sports}) for {selected_date}.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(result.get("pid") or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# Soccer (MLS et al.) gets its own dedicated autorun, deliberately separate
# from the NFL/NCAAF/NCAAB weekly-sports one above, per explicit user
# direction (2026-07-29): reusing that flag/cadence would have activated a
# currently-dark path for those three sports too, as a side effect of just
# fixing soccer. Root cause this exists to fix, confirmed live: soccer's
# pregame-only steps (soccer_{league}_schedule/odds/props/picks --
# scripts/refresh_odds_sources.py's _build_soccer_steps, phases=("pregame",))
# never ran anywhere in production. live-odds-worker is the only service
# with SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP on, and it's pinned to
# SYNDICATE_LIVE_ODDS_REFRESH_PHASE=live, so those steps were silently
# excluded from the one tick that's actually running -- only
# soccer_{league}_artifacts (phases=("pregame", "live")) ever fired, against
# stale/missing odds and no real recommendations coverage. Confirmed via
# /soccer/mls/api/cards: this week's Saturday fixtures all carried
# is_unsimulated_placeholder=True (no real line, no sim -- matches todo #52's
# "71% of MLS board has no sim projection at all"), while Tue/Wed fixtures
# earlier in the same week did not, consistent with the pregame pipeline
# simply never running for the *current* week's later games.
#
# default_week()/_soccer_artifact_scope_args() (soccer/sources.py,
# refresh_odds_sources.py) already resolve the CONTAINING week correctly --
# there is no "wait until game day" gate to fix. phase="all" here is what
# actually runs schedule/odds/props/picks (pregame-only) AND artifacts/
# live_state (pregame+live / live-only) together in one launch, instead of
# needing two separate phase-scoped calls.
def _soccer_weekly_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_SOCCER_WEEKLY_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _soccer_weekly_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_SOCCER_WEEKLY_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 14400)  # 4h default -- shorter than NFL/NCAAF's 6h since soccer's tracked leagues run mid-week fixtures too, not just a single weekly slate.
    except ValueError:
        value = 14400
    return max(1, value)


def _soccer_weekly_autorun_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "soccer_weekly_autorun_status.json"


def _soccer_active_for_date(selected_date: str) -> bool:
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    return "soccer" in active


# PER-LEAGUE-DATE UNITS (#282), user-directed.
#
# THE PROBLEM THIS BOUNDS. `_has_pending_external_contract` re-claims a
# manifest that is `running` + `queue_state: queued` + no live pid, on every
# poll tick, and NOTHING in that path bounds how many claims run concurrently.
# So when a manifest wedges, the steady-state overlap is
#
#     concurrent jobs ~= job_duration / poll_interval
#
# On 2026-08-08 that arithmetic OOM-killed refresh-worker nine times in 82
# minutes (process count 13 -> 79). Shrinking the JOB shrinks both terms of the
# damage: fewer overlapping jobs, and each one holding a fraction of the work.
#
# MEASURED IN PRODUCTION, 2026-08-09, off refresh-worker's own
# ALL_PROCESS_MEMORY per-process lists (STEP_END never reaches the log
# collector -- run_refresh_odds_job.py pipes the orchestrator's stdout/stderr
# to files). Eight consecutive whole-sport jobs:
#
#     job start   eredivisie  primeira_liga  belgian_pro_league   whole job
#     01:55Z         596s          315s            340s            1391s
#     04:45Z         332s          322s            363s            1154s
#     05:55Z         179s          251s            187s             660s
#     08:04Z         182s          168s            209s             603s
#     09:03Z         146s          211s            216s             616s
#     09:56Z         155s          203s            234s             628s
#     13:56Z         147s          191s            228s             606s
#     17:56Z         311s          431s            390s            1213s
#
# The other seven in-season leagues exit in ~0s -- 16c26e5f's horizon bound
# means they have nothing inside today+1 to simulate.
#
# SO THE HONEST RATIO IS ~2.8x, NOT THE ~6x THE ORIGINAL ESTIMATE ASSUMED, and
# the reason is worth keeping: concurrency after the split is set by the
# LONGEST SINGLE UNIT, not the average one. Three leagues do essentially all
# the work, so splitting ten ways buys 616/216 ~= 2.9x on the median job and
# 1213/431 ~= 2.8x on the worst observed one -- not 10x, and not the 6x that
# an equal-league-dates model predicts. Still a real reduction: at a 30s poll
# interval a wedged claim goes from ~20 concurrent jobs to ~7, each holding one
# league instead of ten.
def _soccer_refresh_units(selected_date: str) -> tuple[list[dict[str, str]], str]:
    """Every (league, date) the soccer sim should cover, and how we got it.

    Returns (units, scope_kind). `scope_kind` is part of the contract, not
    debug colour: it says which of three different things an empty or small
    unit list MEANS, and those must never render identically.

      league_date  -- the schedule resolved; one unit per in-horizon date
      league_only  -- the schedule did NOT resolve for some league, so that
                      league falls back to its own horizon-bounded matchweek
                      (still one league per job, just possibly >1 date)
    """
    from syndicate.features.soccer.sources import active_leagues_for_date
    from syndicate.features.soccer.sources import default_season
    from syndicate.features.soccer.sources import default_week
    from syndicate.features.soccer.sources import league_has_sim
    from syndicate.features.soccer.sources import week_dates_within_horizon

    horizon_raw = str(os.environ.get("SYNDICATE_SOCCER_SIM_HORIZON_DAYS") or "").strip()
    try:
        horizon_days = max(0, int(horizon_raw)) if horizon_raw else 1
    except ValueError:
        horizon_days = 1

    units: list[dict[str, str]] = []
    scope_kind = "league_date"
    for league in active_leagues_for_date(selected_date):
        # A unit is the SIM for one league-date, confirmed by its
        # `recommendations_<date>.json` (`_soccer_unit_wrote_since`). A competition
        # with no model (the UEFA cups) never writes one, so its unit would read
        # unconfirmed and relaunch forever, holding the spacing gate against real
        # leagues. Its schedule/odds come from live-odds-worker's pregame autorun.
        if not league_has_sim(league):
            continue
        try:
            season = default_season(league)
            week = default_week(league, season, reference_date=selected_date)
            # Schedule-driven first (`#369`): every in-horizon fixture date,
            # not just the ones inside the current matchweek. Falls back to the
            # week-scoped view when the schedule cannot be read, so an
            # unreadable artifact degrades to the old behaviour rather than to
            # zero units.
            dates = _soccer_schedule_dates_in_horizon(
                league, season, selected_date, horizon_days
            )
            if not dates:
                dates = week_dates_within_horizon(
                    league,
                    season,
                    week,
                    reference_date=selected_date,
                    horizon_days=horizon_days,
                )
        except Exception as exc:
            # Degrade to league-only scope rather than dropping the league.
            # Dropping it would be a silent zero, and the whole point of this
            # change is that a soccer league producing nothing must say why.
            print(
                f"[refresh_worker] SOCCER_UNIT_RESOLVE_FAILED league={league} date={selected_date} "
                f"error={type(exc).__name__}: {exc} fallback=league_only",
                flush=True,
            )
            units.append({"league": league, "date": ""})
            scope_kind = "league_only"
            continue
        if not dates:
            # Legitimately nothing inside the horizon for this league. Not a
            # unit, and not a failure -- but it must be distinguishable from
            # the exception branch above, which is why they log differently.
            continue
        for date_text in dates:
            units.append({"league": league, "date": str(date_text)})
    return units, scope_kind


def _soccer_schedule_dates_in_horizon(
    league: str, season: Any, selected_date: str, horizon_days: int
) -> list[str]:
    """Every SCHEDULED fixture date for this league inside the horizon (`#369`).

    Replaces a week-scoped enumeration that could not see past the current
    matchweek. `week_dates_within_horizon` resolves ONE week via `default_week`
    and then filters that week's dates -- so a 7-day horizon could never reach a
    fixture belonging to the following matchweek, no matter how close it was.

    Measured 2026-08-11 against the real schedules, reference date 2026-08-11,
    horizon 7:

        unit-dates enumerated   8
        fixture dates in window 20

    Twelve fixture-dates could not be simulated because no unit was ever created
    for them, and it showed on the board exactly where you would predict:
    primeira_liga 0/27 projected game rows, championship 3/43, belgian 5/43,
    mls 18/86 -- while la_liga ran 21/33 purely because its matchweek happened
    to span its whole in-horizon slate.

    Reads the schedule through `schedule_payload`, which resolves via
    `_api_read_path` (repo fallback included) rather than the runtime-disk-only
    `_api_root`.
    """
    from datetime import date as _date

    from syndicate.features.soccer.sources import fixture_slate_date
    from syndicate.features.soccer.sources import schedule_payload

    try:
        reference = _date.fromisoformat(str(selected_date)[:10])
    except ValueError:
        return []
    try:
        payload = schedule_payload(league, season) or {}
    except Exception:
        return []
    matches = payload.get("matches") if isinstance(payload, Mapping) else None
    if not isinstance(matches, list):
        return []
    found: set[str] = set()
    for match in matches:
        if not isinstance(match, Mapping):
            continue
        # The CENTRAL slate date, not the UTC prefix: the unit date becomes the
        # builder's ESPN `dates=` query, and ESPN files a 00:30Z kickoff under
        # the previous day -- keyed on the prefix it simulated an empty day
        # (lane `soccer-projections-gap`; see `fixture_slate_date`).
        text = fixture_slate_date(match)
        try:
            when = _date.fromisoformat(text)
        except ValueError:
            continue
        delta = (when - reference).days
        if 0 <= delta <= max(0, int(horizon_days)):
            found.add(text)
    return sorted(found)


def _soccer_unit_key(unit: dict[str, str]) -> str:
    return f"{unit.get('league') or ''}|{unit.get('date') or ''}"


def _soccer_unit_last_touched(
    key: str,
    unit_epochs: Mapping[str, Any] | None,
    last_attempts: Mapping[str, Any] | None,
) -> float:
    """When this unit last consumed a slot -- by succeeding OR by trying.

    The soccer autorun picks `due[0]` after sorting on this, so it decides which
    league runs. `#356`: it used to sort on the success epoch alone, which starves
    the queue the moment a unit can launch but not write -- that unit's success
    epoch never advances, so it is permanently the stalest and wins every round.

    `max()` and not `min()`, and not the attempt epoch alone:

      - a unit that just attempted goes to the BACK, so a broken league costs one
        slot per backoff instead of every slot;
      - a unit that has not attempted recently has an attempt epoch older than its
        success epoch, so `max()` collapses to the success epoch and genuine
        stalest-first ordering is preserved for every healthy unit;
      - a never-seen unit scores 0.0 and sorts first, which is what a cold start
        should do.
    """
    return max(
        _coerce_epoch((unit_epochs or {}).get(key)),
        _coerce_epoch((last_attempts or {}).get(key)),
    )


def _coerce_epoch(value: Any) -> float:
    # State comes back through the keyvalue store as JSON, so a stamp can arrive
    # as a string or as null. A raw float() would raise on either and take the
    # whole autorun down rather than treating an unreadable stamp as "never".
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


# Last skip reason printed, so steady state does not reprint every 30s tick.
_SOCCER_SKIP_REASON_LAST: dict[str, str] = {}


def _soccer_autorun_skipped(reason: str, detail: str) -> bool:
    """Say why the soccer autorun declined, exactly once per reason change.

    WHY THIS EXISTS. The first #282 deploy produced no `SOCCER_UNIT_LAUNCHED`
    and no `SOCCER_UNITS_EMPTY` for 15 minutes, and from outside the container
    there was no way to tell which of three gates had stopped it -- spacing,
    an active job, or nothing due. All three returned a bare `False`.

    That is the same defect this item was written to fix, in my own code: I made
    the empty-unit zero attributable and left the three that actually fire in
    steady state silent. A gate that declines without saying so is
    indistinguishable from a gate that is broken.

    Printed on CHANGE rather than every tick: at a 30s poll a per-tick line
    would be ~2900 lines a day saying nothing new, on a service whose log and
    write volume is already load-bearing. A transition is the informative event;
    the steady state is not.
    """
    # Dedup on the REASON only. `detail` carries counters that tick every cycle
    # (`since_last_launch_s`, `next_due_in_s`), so keying on reason+detail would
    # differ every time and print every time -- the exact spam this is avoiding.
    if _SOCCER_SKIP_REASON_LAST.get("reason") != reason:
        _SOCCER_SKIP_REASON_LAST["reason"] = reason
        print(f"[refresh_worker] SOCCER_AUTORUN_SKIPPED reason={reason} {detail}", flush=True)
    return False


def _soccer_unit_launch_spacing_seconds(unit_count: int) -> int:
    """How long to wait between two per-league launches.

    Default spreads one full pass over the same interval the whole-sport job
    used, so each league's own refresh PERIOD is unchanged -- this trades a
    single ~10-20 minute burst every 4h for ~10 short jobs spread across the
    same 4h, which is the entire point. Without it, the first tick after a
    deploy would find every unit stale and fire them back-to-back on
    consecutive 30s ticks, recreating by design the overlap this exists to
    prevent.
    """
    raw = str(os.environ.get("SYNDICATE_SOCCER_LEAGUE_LAUNCH_SPACING_SECONDS") or "").strip()
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            pass
    interval = _soccer_weekly_refresh_interval_seconds()
    return max(60, interval // max(1, int(unit_count)))


def _soccer_unit_wrote_since(unit_key: str, launched_epoch: float) -> tuple[bool | None, str, float]:
    """Did this unit's recommendations file land AFTER its launch? (`#353`)

    Returns (wrote, path, mtime). `wrote is None` means unknowable -- an
    unparseable key or an IO error -- and callers must treat that as "do not
    conclude", never as failure. Marking a unit failed because we could not
    look would retry it forever.

    One definition of "wrote", shared by the diagnostic and the scheduler, so
    the line an operator reads and the decision the worker makes can never
    disagree.
    """
    key = str(unit_key or "").strip()
    league, sep, unit_date = key.partition("|")
    if not sep or not league or not unit_date or launched_epoch <= 0.0:
        return None, "", 0.0
    try:
        from syndicate.features.shared.refresh_state_store import data_root

        rec_path = (
            data_root() / "soccer_source" / league / "api" / "recommendations"
            / f"recommendations_{unit_date}.json"
        )
        if not rec_path.is_file():
            return False, str(rec_path), 0.0
        mtime = rec_path.stat().st_mtime
    except Exception:
        return None, "", 0.0
    # 5s slack for clock skew between the launch stamp and the file write.
    return bool(mtime >= launched_epoch - 5.0), str(rec_path), mtime


# Diagnostics that fire on EVERY run, success or failure, and are written LAST.
# A plain tail therefore shows only these. Measured 2026-08-11: the first real
# `SOCCER_RUN_FAILED` (run_stamp=20260811_213249, exit 1 in 10s) reported three
# MAIN_THREAD_STACK/MAIN_RETURN frames and not one word about the cause -- the
# instrumentation worked and still could not answer the question it was built for.
_STDERR_NOISE_SUBSTRINGS = (
    "ALL_PROCESS_MEMORY",
    "PROCESS_TREE_MEMORY",
    "PROCESS_ENUM_DEBUG",
    "CONTAINER_MEMORY",
    "MAIN_THREAD_STACK",
    "MAIN_RETURN",
)
_STDERR_NOISE_PREFIXES = (
    "[refresh_odds_sources] THREADS",
    "[refresh_odds_sources] RUNTIME_SNAPSHOT",
    "[refresh_odds_sources] CHILD_PROCESSES",
)
# Lines that actually explain an exit. `_load_team_ratings` and `_load_player_rows`
# both `raise SystemExit(f"no ... under {dir}")`, which names the exact directory
# that was empty -- the single most useful line in the file, and the one a tail
# was dropping.
_STDERR_CAUSAL_SUBSTRINGS = (
    "Traceback",
    "SystemExit",
    "Error",
    "error=",
    "STEP_FAIL",
    "MISSING",
    "no team history under",
    "no match history under",
    "no dates found for",
    "no fixtures",
)


def _is_stderr_noise(line: str) -> bool:
    if any(marker in line for marker in _STDERR_NOISE_SUBSTRINGS):
        return True
    return line.startswith(_STDERR_NOISE_PREFIXES)


def _stderr_failure_tail(
    text: str, *, limit: int = 15, max_chars: int = 2400, head_may_be_partial: bool = False
) -> str:
    """The lines that explain the exit, not merely the last lines written.

    A blocklist alone is whack-a-mole: every new heartbeat marker refills the
    window and pushes the cause back out, and the next person only finds out
    during an incident. So causal lines are pulled in FIRST regardless of how
    far back they sit, and the remaining slots are filled from the tail.

    Output stays in file order, because a stack trace read bottom-up is worse
    than useless when the point is to hand someone a cause at a glance.
    """
    if head_may_be_partial:
        # The caller slices the file by CHARACTERS, so the first line is a
        # fragment whose leading marker was cut away -- and the noise test keys
        # on that marker, so an orphaned heartbeat tail reads as signal and gets
        # emitted as the cause. Measured on the worker its heartbeat lines are
        # 800-2,572 chars (15+ per 40KB window), so this drops at most one line;
        # measured on a dev box with 300 processes a SINGLE such line exceeded
        # the whole window and the emitted "tail" was pure garbage.
        text = text.split("\n", 1)[1] if "\n" in text else ""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not _is_stderr_noise(line.strip())]
    if not lines:
        return ""
    position = {}
    for index, line in enumerate(lines):
        position.setdefault(line, index)
    causal = [line for line in lines if any(marker in line for marker in _STDERR_CAUSAL_SUBSTRINGS)]
    picked: list[str] = []
    for line in causal[-6:]:
        if line not in picked:
            picked.append(line)
    for line in reversed(lines):
        if len(picked) >= limit:
            break
        if line not in picked:
            picked.append(line)
    picked.sort(key=lambda line: position.get(line, 0))
    return " | ".join(picked)[:max_chars]


def _report_soccer_unit_failure(latest_manifest_path: Path) -> None:
    """Say WHY the last soccer run failed, in the worker's own log (`#357`).

    THE FAILURE WAS NEVER HIDDEN -- IT WAS WRITTEN DOWN AND NOTHING READ IT.
    Every soccer run on 2026-08-11 recorded `exitCode: 1` with a 9-14s runtime in
    the shared manifest, while the board showed ten leagues fully simulated off
    git artifacts stamped 2026-07-20. Three instruments were each blind in a
    different way: the launcher is fire-and-forget, `SOCCER_UNIT_OUTCOME` reports
    only that the file is absent, and `stderr_preview` is computed READ-SIDE
    against a path on the other service's disk -- so on web it is `""` always,
    which is not "no error" but "wrong disk".

    The asymmetry this exploits: **the worker CAN read its own stderr file.** The
    bytes were on local disk the whole time; only the reader was on the wrong
    service. So the tail goes to stdout, which Render's collector does receive.

    Deliberately reports FAILURES only, and only the tail. A per-tick dump of a
    healthy run would be the log spam `_soccer_autorun_skipped` already avoids.
    """
    try:
        manifest = _refresh_state_store()["read_json_file"](latest_manifest_path) or {}
    except Exception:
        return
    if str(manifest.get("oddsSports") or "").strip().lower() != "soccer":
        return
    exit_code = manifest.get("exitCode")
    if exit_code in (None, 0):
        return
    run_stamp = str(manifest.get("runStamp") or "")
    stderr_path = str(((manifest.get("externalRunner") or {}).get("stderrPath")) or "")
    tail = ""
    if stderr_path:
        try:
            raw = Path(stderr_path).read_text(encoding="utf-8", errors="replace")
            tail = _stderr_failure_tail(raw[-40000:], head_may_be_partial=len(raw) > 40000)
        except Exception as exc:  # noqa: BLE001
            tail = f"<unreadable: {type(exc).__name__}: {exc}>"
    print(
        f"[refresh_worker] SOCCER_RUN_FAILED exit_code={exit_code} run_stamp={run_stamp} "
        f"stderr_path={stderr_path or '<none>'} tail={tail or '<empty>'}",
        flush=True,
    )


def _report_soccer_unit_outcome(last_status: dict) -> None:
    """Did the PREVIOUS soccer unit actually write its artifact? (`#352`)

    The launch is fire-and-forget: the worker records a pid and returns without
    ever checking what the subprocess did. So a unit that dies in two seconds
    and one that simulates a full slate are indistinguishable from outside --
    both produce a `SOCCER_UNIT_LAUNCHED` line, both decrement `due`, neither
    reports an outcome.

    Measured 2026-08-11: units ran at 15:36 (la_liga 08-15) and 16:13 (la_liga
    08-16), `due` fell 8 -> 7, and BOTH target files still carried
    `generated_at: 2026-07-20T21:32` -- 22 days old. The subprocess emitted none
    of its own prints either, not even the unconditional "wrote empty artifact"
    on its no-fixtures path, because its stdout does not reach this log.

    VERIFIES BY STATE, NOT BY LOG. The file is the outcome; a captured stdout we
    cannot read is not. This is the same approach that settled `#344` -- one
    tick converts "the units do nothing" from an inference into a fact, and
    distinguishes the three live hypotheses: wrote nothing (died early), wrote
    elsewhere (wrong root), or wrote correctly (the join is at fault after all).
    """
    unit_key = str(last_status.get("lastUnit") or "").strip()
    launched = float(last_status.get("lastLaunchEpoch") or 0.0)
    if not unit_key or launched <= 0.0:
        return
    # `lastUnit` is "<league>|<date>" -- see `_soccer_unit_key`, which uses a
    # PIPE. I first wrote this parsing on ":" without reading that function, so
    # the split produced no date, the guard below returned early, and the
    # diagnostic printed NOTHING on every tick. An instrument that declines
    # silently is the exact defect it was built to expose, so it now says so.
    league, sep, unit_date = unit_key.partition("|")
    if not sep or not league or not unit_date:
        print(
            f"[refresh_worker] SOCCER_UNIT_OUTCOME_UNPARSED unit={unit_key!r} "
            "expected=<league>|<date>",
            flush=True,
        )
        return
    try:
        from syndicate.features.shared.refresh_state_store import data_root

        rec_path = (
            data_root() / "soccer_source" / league / "api" / "recommendations"
            / f"recommendations_{unit_date}.json"
        )
        exists = rec_path.is_file()
        mtime = rec_path.stat().st_mtime if exists else 0.0
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] SOCCER_UNIT_OUTCOME_ERROR unit={unit_key} {type(exc).__name__}: {exc}", flush=True)
        return
    # Written AFTER the launch is the only thing that proves this run produced
    # it. An older file means the unit ran and left it untouched, which is the
    # failure being chased -- and is NOT the same as the file being absent.
    wrote = bool(exists and mtime >= launched - 5.0)
    print(
        f"[refresh_worker] SOCCER_UNIT_OUTCOME unit={unit_key} exists={exists} "
        f"wrote_since_launch={wrote} file_age_s={int(time.time() - mtime) if exists else -1} "
        f"since_launch_s={int(time.time() - launched)} path={rec_path}",
        flush=True,
    )


def _launch_autorun_soccer_weekly_refresh(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    if not _soccer_weekly_refresh_enabled():
        return False
    selected_date = central_today_iso()
    if not _soccer_active_for_date(selected_date):
        return False

    status_path = _soccer_weekly_autorun_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}

    # `#353`: CONFIRM THE PREVIOUS UNIT BEFORE DECIDING WHAT IS DUE.
    #
    # `unitEpochs` was stamped at LAUNCH, before the subprocess had done
    # anything -- so a unit that failed marked itself satisfied for the full
    # 4-hour interval, exactly as if it had succeeded. Measured 2026-08-11:
    # la_liga launched at 15:36, 16:13 and 16:46, wrote nothing at any of its
    # three dates, and at 18:36 the autorun reported
    # `no_unit_due units=8 next_due_in_s=3612` while five other leagues had
    # refreshed. Its files stayed on `generated_at: 2026-07-20` -- 22 days --
    # and would have stayed there indefinitely, because each retry re-stamps on
    # launch and sleeps again.
    #
    # Same shape as `#347`, where the reuse recorder fired after a REUSE and the
    # guard agreed with itself forever. Here the scheduler agrees with itself.
    #
    # So the success epoch is now written only once the file is verified on
    # disk. A launch records an ATTEMPT; only a write records a refresh.
    unit_epochs_state = last_status.get("unitEpochs") if isinstance(last_status.get("unitEpochs"), dict) else {}
    pending_key = str(last_status.get("lastUnit") or "").strip()
    pending_epoch = float(last_status.get("lastLaunchEpoch") or 0.0)
    if pending_key and pending_epoch > 0.0:
        wrote, _path, mtime = _soccer_unit_wrote_since(pending_key, pending_epoch)
        if wrote is True and float(unit_epochs_state.get(pending_key) or 0.0) < mtime:
            unit_epochs_state = {**unit_epochs_state, pending_key: mtime}
            _refresh_state_store()["write_json_file"](
                status_path, {**last_status, "unitEpochs": unit_epochs_state}
            )
            last_status = {**last_status, "unitEpochs": unit_epochs_state}
            print(
                f"[refresh_worker] SOCCER_UNIT_CONFIRMED unit={pending_key} "
                f"wrote_at={int(mtime)} launched_at={int(pending_epoch)}",
                flush=True,
            )
        # `wrote is None` is deliberately NOT a failure: unknowable means do not
        # conclude. Marking a unit failed because we could not look would retry
        # it forever.

    # `#352`: report what the PREVIOUS unit produced, before queuing the next.
    # Placed here so it runs on every tick regardless of which gate stops this
    # one -- an outcome that only prints when a new launch happens would go
    # silent exactly when the units stop working.
    _report_soccer_unit_outcome(last_status)
    # `#357`: and WHY, if the run that produced that outcome failed. Same
    # placement and same reason -- the cause must print on the tick where the
    # outcome does, not only when a new launch happens.
    _report_soccer_unit_failure(latest_manifest_path)

    # #282: one job per league-date instead of one job for all ten leagues.
    units, scope_kind = _soccer_refresh_units(selected_date)
    if not units:
        # Every in-season league resolved cleanly and none has a fixture inside
        # the horizon. A real, attributable zero -- say so once per tick rather
        # than returning a bare False that looks identical to "disabled".
        print(
            f"[refresh_worker] SOCCER_UNITS_EMPTY date={selected_date} reason=no_fixtures_in_horizon",
            flush=True,
        )
        return False

    now = time.time()
    interval_seconds = float(_soccer_weekly_refresh_interval_seconds())
    spacing_seconds = float(_soccer_unit_launch_spacing_seconds(len(units)))

    # Spacing gate. Distinct from the per-unit interval below: that one decides
    # WHETHER a unit is due, this one decides whether it is this tick's turn.
    last_launch_epoch = float(last_status.get("lastLaunchEpoch") or last_status.get("epoch") or 0.0)
    if last_launch_epoch > 0.0 and (now - last_launch_epoch) < spacing_seconds:
        return _soccer_autorun_skipped(
            "spacing_gate",
            f"units={len(units)} spacing_s={int(spacing_seconds)} since_last_launch_s={int(now - last_launch_epoch)}",
        )

    # Never stack a soccer job on top of a live one. launch_refresh_run's own
    # _assert_no_active_refresh_run would raise here, which is caught below and
    # written out as an `error` status -- true but misleading, since declining
    # to start a second job is correct behaviour, not a failure.
    active_jobs_now = _current_active_job_count(latest_manifest_path)
    if active_jobs_now > 0:
        return _soccer_autorun_skipped("active_job", f"active_jobs={active_jobs_now}")

    unit_epochs = last_status.get("unitEpochs") if isinstance(last_status.get("unitEpochs"), dict) else {}
    last_attempts = last_status.get("lastAttemptEpochs") if isinstance(last_status.get("lastAttemptEpochs"), dict) else {}

    # `#353`: two clocks, because a refresh and an attempt are different events.
    #
    # `unitEpochs` is the last VERIFIED write and gates the normal 4h cadence.
    # `lastAttemptEpochs` is the last launch and paces RETRIES, so a unit that
    # fails comes back in minutes instead of sleeping four hours pretending it
    # succeeded -- while still not hammering: a permanently broken league
    # retries on this backoff, not on every spacing window.
    #
    # 600s chosen against the measured unit cost (~105MB, 41-66s observed), so
    # a league failing all day costs ~6 attempts an hour rather than 12, and
    # recovers within ten minutes of whatever was wrong being fixed.
    retry_backoff_seconds = max(600.0, float(spacing_seconds))

    def _unit_due(unit: dict[str, str]) -> bool:
        key = _soccer_unit_key(unit)
        since_success = now - float(unit_epochs.get(key) or 0.0)
        if since_success < interval_seconds:
            return False
        # Never verified, or verified long ago -- but do not retry faster than
        # the backoff allows.
        since_attempt = now - float(last_attempts.get(key) or 0.0)
        return since_attempt >= retry_backoff_seconds

    due = [unit for unit in units if _unit_due(unit)]
    if not due:
        soonest = min(
            (interval_seconds - (now - float(unit_epochs.get(_soccer_unit_key(unit)) or 0.0)) for unit in units),
            default=0.0,
        )
        return _soccer_autorun_skipped(
            "no_unit_due",
            f"units={len(units)} interval_s={int(interval_seconds)} next_due_in_s={int(max(0.0, soonest))}",
        )
    # LEAST-RECENTLY-TOUCHED FIRST, where "touched" is a success OR an attempt.
    #
    # `#356`. This used to sort on `unit_epochs` alone -- last VERIFIED write --
    # and the comment claimed "a unit can never be starved by ordering", which was
    # true right up until `#353` stopped stamping that field on launch. After
    # `#353` a unit that launches cleanly and writes nothing keeps its ancient
    # success epoch forever, so it is permanently the stalest unit, wins `due[0]`
    # every retry window, and starves every other league. Measured on 2026-08-11:
    #
    #   before #353 (17:30-19:07)  belgian 35 · eredivisie 32 · mls 25 · champ 7 · primeira 1
    #   after  #353 (19:07-20:10)  la_liga 44 · belgian 27
    #
    # la_liga|2026-08-15 launched cleanly 44 times, wrote nothing 44 times, and
    # took the slot every ten minutes. `run_refresh_worker.py` already warns about
    # exactly this starvation mode on the launch-exception path below -- `#353`
    # opened the same door on the success path.
    #
    # Sorting on max(success, attempt) fixes it without giving back what `#353`
    # bought: `unitEpochs` still means "last verified write" and still gates the
    # 4h cadence, so nothing pretends to be fresh. A unit that just burned a slot
    # simply goes to the back of the queue. Among units that have NOT attempted
    # recently the attempt epoch is older than the success epoch, so `max()`
    # collapses to the success epoch and genuine stalest-first is preserved.
    due.sort(key=lambda unit: _soccer_unit_last_touched(_soccer_unit_key(unit), unit_epochs, last_attempts))
    unit = due[0]
    unit_league = str(unit.get("league") or "")
    unit_date = str(unit.get("date") or "")

    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="soccer",
            soccer_leagues=unit_league,
            soccer_date=unit_date,
            # #148: was "all" -- ran soccer_{league}_odds/props/schedule
            # (fetch_soccer_oddsapi_odds_local.py/fetch_soccer_oddsapi_props_local.py,
            # direct OddsAPI calls) from refresh-worker on top of
            # soccer_{league}_artifacts (the sim, the actual reason this
            # autorun belongs here). That's a second, independent OddsAPI
            # caller for soccer alongside live-odds-worker -- the same
            # violation class fixed for MLB in #139/#144, just for a
            # different sport. "live" keeps this autorun's real job (the sim
            # -- soccer_{league}_artifacts and _live_state both accept
            # phase="live" per their own phases tuples) while dropping the
            # pregame-only odds/props/schedule steps, which
            # _launch_autorun_soccer_pregame_refresh (run_live_odds_refresh_worker.py)
            # now owns instead, on live-odds-worker, independent of the
            # shared adaptive tick's global (cross-sport) phase.
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode=str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MODE") or "full"),
            launch_mode="web_process",
        )
    except Exception as exc:
        # Stamp the unit even on failure. Leaving its epoch untouched would
        # make a permanently-failing unit the stalest one forever, so the
        # stalest-first pick above would return it every spacing interval and
        # nothing else would ever run -- a starvation bug that only appears
        # once something is already broken.
        _refresh_state_store()["write_json_file"](
            status_path,
            {
                **last_status,
                "epoch": time.time(),
                "lastLaunchEpoch": time.time(),
                "sports": "soccer",
                "date": selected_date,
                "unitEpochs": {**unit_epochs, _soccer_unit_key(unit): time.time()},
                "lastUnit": _soccer_unit_key(unit),
                "scopeKind": scope_kind,
                "unitCount": len(units),
                "error": f"{type(exc).__name__}: {exc}",
            },
        )
        print(
            f"[refresh_worker] SOCCER_UNIT_LAUNCH_FAILED league={unit_league} unit_date={unit_date or 'week_scope'} "
            f"error={type(exc).__name__}: {exc}",
            flush=True,
        )
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-launch soccer refresh for {unit_league} {unit_date or '(week scope)'}: {type(exc).__name__}: {exc}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False

    launched_epoch = time.time()
    # A launch ends the current skip regime, so the next skip -- even for the
    # same reason -- is a new transition and should print.
    _SOCCER_SKIP_REASON_LAST.pop("reason", None)
    _refresh_state_store()["write_json_file"](
        status_path,
        {
            **last_status,
            "epoch": launched_epoch,
            "lastLaunchEpoch": launched_epoch,
            "sports": "soccer",
            "date": selected_date,
            # `#353`: NOT stamped here. `unitEpochs` now means "last verified
            # write", confirmed against the file on a later tick. Stamping on
            # launch is what let three failed la_liga units sleep four hours
            # each while reporting themselves done.
            "unitEpochs": unit_epochs,
            "lastAttemptEpochs": {**last_attempts, _soccer_unit_key(unit): launched_epoch},
            "lastUnit": _soccer_unit_key(unit),
            "scopeKind": scope_kind,
            "unitCount": len(units),
            "error": None,
        },
    )
    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    print(
        f"[refresh_worker] SOCCER_UNIT_LAUNCHED league={unit_league} unit_date={unit_date or 'week_scope'} "
        f"scope_kind={scope_kind} unit={due.index(unit) + 1}/{len(units)} due={len(due)} "
        # `#356`: WHY this unit won. The starvation ran for an hour undetected
        # because the launch line named the winner and never the queue -- 44
        # identical la_liga launches read as "the autorun is working". Printing
        # the runners-up makes one league monopolizing the slot visible in a
        # single line instead of requiring a unit histogram over the log window.
        f"queue={','.join(_soccer_unit_key(u) for u in due[:4])}{'...' if len(due) > 4 else ''} "
        f"last_success_age_s={int(now - float(unit_epochs.get(_soccer_unit_key(unit)) or 0.0))} "
        f"last_attempt_age_s={int(now - float(last_attempts.get(_soccer_unit_key(unit)) or 0.0))} "
        f"spacing_seconds={int(spacing_seconds)} pid={int(result.get('pid') or 0)}",
        flush=True,
    )
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched soccer refresh for {unit_league} {unit_date or '(week scope)'} on {selected_date}.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(result.get("pid") or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# Prediction reconciliation/grading never runs on Render today -- it was only
# ever invoked from scripts/daily_update.ps1's GHA pipeline. Runs in-process
# (unlike the launch_refresh_run-based autoruns above) since it's a light
# read/write over the prediction ledger, not a heavy subprocess. Reconciles
# yesterday's and today's Central-time dates PLUS every date that still has
# an unsettled prediction (pending_prediction_dates()) on every run: matching
# predictions are skipped cheaply (see reconcile_prediction_results_for_date),
# so this is safe to call repeatedly rather than needing to precisely
# replicate the old pipeline's exact run-time semantics.
def _reconciliation_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("RECONCILIATION_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _reconciliation_interval_seconds() -> int:
    raw_value = str(os.environ.get("RECONCILIATION_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 86400)
    except ValueError:
        value = 86400
    return max(1, value)


def _reconciliation_autorun_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "reconciliation_autorun_status.json"


def _mlb_actuals_writer_enabled() -> bool:
    raw_value = str(os.environ.get("RECONCILIATION_ENABLE_MLB_ACTUALS_WRITER") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _mlb_actuals_writer_interval_seconds() -> int:
    raw_value = str(os.environ.get("RECONCILIATION_MLB_ACTUALS_WRITER_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 3600)
    except ValueError:
        value = 3600
    return max(1, value)


def _mlb_actuals_writer_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "mlb_actuals_writer_status.json"


def _run_mlb_actuals_writer_tick() -> dict[str, Any] | None:
    # Gated and run independently of _launch_autorun_reconciliation below --
    # deliberately does NOT live inside that function's elif chain (see the
    # main loop), so a cycle that also claims a reconciliation-autorun turn
    # still gets a fresh actuals write first. Own env var/interval so it can
    # be toggled without touching the (already-working, per #96) reconciliation
    # autorun flag.
    if not _mlb_actuals_writer_enabled():
        return None
    status_path = _mlb_actuals_writer_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_mlb_actuals_writer_interval_seconds()):
        return None

    from scripts.build_mlb_actuals import write_mlb_actuals_for_date
    from syndicate.features.prediction_reconciliation import pending_prediction_dates
    from syndicate.features.prediction_reconciliation import autorun_max_age_days

    today_date = central_today_iso()
    yesterday_date = (date.fromisoformat(today_date) - timedelta(days=1)).isoformat()
    try:
        stale_pending_dates = pending_prediction_dates(max_age_days=autorun_max_age_days(), today=today_date)
    except Exception:
        stale_pending_dates = []
    target_dates = tuple(sorted({yesterday_date, today_date, *stale_pending_dates}))
    output_root = _refresh_state_store()["data_root"]()

    summaries: dict[str, Any] = {}
    error_text: str | None = None
    try:
        for target_date in target_dates:
            result = write_mlb_actuals_for_date(target_date, output_root=output_root)
            summaries[target_date] = result.get("summary")
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"

    status = {"epoch": time.time(), "dates": list(target_dates), "summaries": summaries, "error": error_text}
    _refresh_state_store()["write_json_file"](status_path, status)
    return status


def _mlb_betting_day_backfill_target_dates() -> list[str]:
    """Every date named in `MLB_BETTING_DAY_BACKFILL_DATE`, in order.

    WAS SINGLE-DATE, and that made a backlog cost one DEPLOY PER DATE.
    Render only injects env vars on a deploy, so re-grading a 7-day window
    meant seven env writes and seven deploys -- and every refresh-worker
    deploy kills whatever sim is in flight. A comma-separated list makes the
    same backlog one env write and one deploy.

    Shaped after `_mlb_actuals` directly above, which already takes a list
    and records `dates` -- matching the neighbour rather than inventing a
    second convention for the same idea.

    Order is preserved and duplicates dropped: the caller does ONE date per
    tick, so the order here is the order they are regraded.
    """
    raw = str(os.environ.get("MLB_BETTING_DAY_BACKFILL_DATE") or "").strip()
    if not raw:
        return []
    seen: set[str] = set()
    dates: list[str] = []
    for part in raw.replace(";", ",").split(","):
        token = part.strip()
        if not token or token in seen:
            continue
        seen.add(token)
        dates.append(token)
    return dates


def _mlb_betting_day_backfill_completed_dates(last_status: Mapping[str, Any] | None) -> set[str]:
    """Dates this backfill has already finished successfully.

    Reads BOTH shapes on purpose. The pre-2026-08-31 marker was a single
    `{"date": ..., "ok": true}`; ignoring it would silently re-run a date
    that had already completed, which is the sort of "harmless" repeat that
    turns into a builder subprocess firing on every tick forever.
    """
    if not isinstance(last_status, Mapping):
        return set()
    done: set[str] = set()
    per_date = last_status.get("dates")
    # The legacy shape ONLY when there is no per-date map. The current document
    # also carries a top-level `date`/`ok` describing the LAST TICK, so reading
    # it unconditionally would mark that one date done while ignoring the
    # published-check below -- pinning whichever date happened to run last.
    if not isinstance(per_date, Mapping):
        legacy_date = str(last_status.get("date") or "").strip()
        if legacy_date and bool(last_status.get("ok")):
            done.add(legacy_date)
    if isinstance(per_date, Mapping):
        for key, value in per_date.items():
            if not isinstance(value, Mapping) or not value.get("ok"):
                continue
            # A DATE THAT BUILT BUT WAS NEVER PUBLISHED IS NOT DONE.
            #
            # Self-heals the window rebuilt on 2026-08-31 at 19:03-19:08Z,
            # before the publish call existed: seven dates sit `ok: True` with
            # their payloads on this worker's disk and no copy on web, so the
            # regrade cannot be verified and the accuracy page still serves the
            # pre-fix numbers. There is no way to clear these markers from
            # outside -- `keyvalue/expire-run-artifacts` matches the key
            # (`matched_keys: 1`) but refuses it for having no run stamp
            # (`skipped_no_run_stamp: 1`, measured), and every other route needs
            # an env write. So the tick heals itself instead.
            #
            # BOUNDED TO EXACTLY ONE RE-RUN PER DATE, deliberately: the test is
            # whether `published` is ABSENT, not whether it is False. Once a
            # date re-runs, `published` is set either way and it never qualifies
            # again -- so a persistently failing publish costs one rebuild per
            # date, not a 600s subprocess on every tick forever.
            if "published" not in value:
                continue
            done.add(str(key))
    return done


def _season_betting_day_filename(season: int, date_str: str) -> str:
    """`season_betting_day_<season>_<MM>_<DD>.json`.

    The rule is not obvious -- the slug is the date with underscores, and the
    SEASON PREFIX IS STRIPPED from it, so 2026-08-30 becomes
    `season_betting_day_2026_08_30.json` and not `..._2026_2026_08_30.json`.
    Duplicated from `syndicate.features.mlb.sources.season_betting_card_day_path`
    rather than called, because that helper resolves against ITS OWN data root
    while the caller here must publish the file the subprocess actually wrote,
    under the `--day-payload-dir` it was handed. Importing it would couple two
    root resolutions that are allowed to differ.

    `test_season_betting_day_filename_matches_the_canonical_helper` pins the two
    together so the duplication cannot drift silently.
    """
    slug = str(date_str).replace("-", "_")
    prefix = f"{int(season)}_"
    if slug.startswith(prefix):
        slug = slug[len(prefix):]
    return f"season_betting_day_{int(season)}_{slug}.json"


def _mlb_betting_day_backfill_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "mlb_betting_day_backfill_status.json"


# --------------------------------------------------------------------------
# WNBA post-game producers: the outcome half of WNBA settlement.
#
# WHY THIS EXISTS. Measured 2026-08-31 (lane `wnba-accuracy-assessment`), every
# WNBA accuracy surface on production reported zero, and two of the three causes
# were missing post-game artifacts:
#
#   recon_games_*.csv    4 files in ALL of production, and in every one the
#                        outcome columns are EMPTY STRINGS -- written pregame
#                        carrying `pred_margin`, never rewritten with what
#                        happened. recon_quarters_*.csv has NEVER existed.
#   boxscores_*.csv      last date 2026-08-25, then nothing.
#
# `scripts/build_wnba_recon.py` and `scripts/build_wnba_boxscores.py` are the
# producers. Neither was scheduled anywhere, which is why they are wired here.
#
# WHY THIS IS NOT `#241` ("periodic worker work is never free" -- which put this
# worker into a production restart loop at ~1.4GB headroom):
#
#   * ONE DATE PER TICK, the same rule `_run_mlb_betting_day_backfill_tick`
#     already follows. A backlog drains over successive ticks; it never
#     multiplies a single tick's cost. This is the exact shape `#241` got wrong.
#   * The per-tick cost is one ESPN scoreboard fetch plus at most ~6 summary
#     fetches -- a WNBA slate is 1-6 games -- and ~10KB of CSV writes. Transient
#     JSON is well under 2MB and is freed inside the call. No subprocess, no
#     model, no sim.
#   * Interval-gated at 1 hour by default, and it self-skips entirely once every
#     target date is done, so the steady state on a finished backlog is a single
#     dict lookup.
#   * Dates are only attempted once they are COMPLETE (yesterday and earlier in
#     US-Central), so a live slate is never half-written.
#
# Off switch: SYNDICATE_WNBA_POSTGAME_PRODUCER=off.
_WNBA_POSTGAME_INTERVAL_DEFAULT_SECONDS = 3600.0
#: `#675`: rebuilds of a DONE date whose box score is not on disk, per date.
_WNBA_BOX_REBUILD_MAX_ATTEMPTS = 3


def _wnba_postgame_producer_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_WNBA_POSTGAME_PRODUCER") or "").strip().lower()
    # Absent means ON. Stated explicitly because CLAUDE.md's standing rule is
    # that absent != off and the code's default is what decides.
    return raw not in {"off", "0", "false", "no"}


def _wnba_postgame_interval_seconds() -> float:
    raw = str(os.environ.get("SYNDICATE_WNBA_POSTGAME_INTERVAL_SECONDS") or "").strip()
    try:
        return max(300.0, float(raw))
    except (TypeError, ValueError):
        return _WNBA_POSTGAME_INTERVAL_DEFAULT_SECONDS


def _wnba_postgame_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "wnba_postgame_producer.json"


def _wnba_postgame_target_dates(lookback_days: int = 30) -> list[str]:
    """Completed Central dates, most recent first.

    Most recent first because a fresh slate is worth more than a three-week-old
    one, and because the backlog is drained one per tick.

    30 days, not the original 21 (`#675`): the dated box scores lost to keyvalue
    run from 2026-08-26 (web has 08-25), 24-25 days before the fix reaches production.
    """
    from syndicate.features.shared.timezone import central_today

    today = central_today()
    return [(today - timedelta(days=offset)).isoformat() for offset in range(1, lookback_days + 1)]


def _run_wnba_postgame_producer_tick() -> dict[str, Any] | None:
    """Build recon + boxscores for ONE outstanding completed WNBA date."""
    if not _wnba_postgame_producer_enabled():
        return None

    status_path = _wnba_postgame_status_path()
    store = _refresh_state_store()
    last_status = store["read_json_file"](status_path) or {}
    now = time.time()

    last_run = last_status.get("lastRunEpoch")
    try:
        last_run_epoch = float(last_run)
    except (TypeError, ValueError):
        last_run_epoch = 0.0
    if now - last_run_epoch < _wnba_postgame_interval_seconds():
        return None

    done = last_status.get("done") if isinstance(last_status.get("done"), dict) else {}
    box_rebuilds = last_status.get("box_rebuilds") if isinstance(last_status.get("box_rebuilds"), dict) else {}
    box_published = last_status.get("box_published") if isinstance(last_status.get("box_published"), dict) else {}

    # `#675` BACKFILL. A date is also outstanding when it is DONE with recon `ok`
    # (so it had finished games) and its box score has never been PUBLISHED from
    # here. Every slate from 2026-08-26 was "done" while its box score lived only
    # in keyvalue, expiring after ten days; the marker in `refresh_state_store`
    # moves new writes to disk, and this puts the lost dates on web. Capped per
    # date, so a slate ESPN will not serve cannot pin the producer on one date.
    #
    # PUBLISHED, NOT "ON DISK". The settlement pass (`intelligence_state.
    # _refresh_wnba_boxscores`, this same service, every ~3 min) also builds
    # today's and yesterday's box score and does not publish it. Keyed on the
    # file being on disk, this skipped exactly the dates that pass had already
    # written, and 2026-09-18 would never have reached web.
    rebuild = False
    target = None
    for date_str in _wnba_postgame_target_dates():
        if not done.get(date_str):
            target = date_str
            break
        if (done.get(date_str) == "ok" and not box_published.get(date_str)
                and int(box_rebuilds.get(date_str) or 0) < _WNBA_BOX_REBUILD_MAX_ATTEMPTS):
            target, rebuild = date_str, True
            break
    if target is None:
        # Backlog drained. Stamp the run so the interval gate keeps this to one
        # dict lookup per hour rather than one per cycle.
        store["write_json_file"](status_path, {**last_status, "lastRunEpoch": now, "done": done})
        return None
    if rebuild:
        box_rebuilds = {**box_rebuilds, target: int(box_rebuilds.get(target) or 0) + 1}

    from scripts import build_wnba_boxscores, build_wnba_recon

    data_root =str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip() or None
    result: dict[str, Any] = {"date": target, "box_rebuild": rebuild}
    recon_paths: dict[str, str] = {}
    try:
        recon = build_wnba_recon.build_date(target, data_root=Path(data_root) if data_root else None)
        result["recon"] = {key: recon.get(key) for key in ("status", "games", "quarters", "props")}
        # Kept OUT of the summary above (absolute worker paths are noise in a log
        # line) but needed by the publish block below. Dropping it there is what
        # made the first version of this publish nothing at all.
        recon_paths = {key: str(value) for key, value in (recon.get("paths") or {}).items()}
    except Exception as exc:
        result["recon"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    try:
        box = build_wnba_boxscores.build_date(target)
        result["boxscores"] = {"status": box.get("status"), "rows": box.get("rows")}
    except Exception as exc:
        result["boxscores"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

    # PUBLISH TO WEB, or none of this is observable.
    #
    # Same trap as the MLB backfill block below, and its comment is the
    # precedent: this worker writes to ITS disk, `/wnba/api/live-lens-accuracy`
    # reads WEB's, and **there is no blanket sweep on this service** --
    # `sweep_changed_hot_artifacts`'s only production caller is `live_lens_loop`,
    # on another service. Allowlisting a path in `HOT_ARTIFACT_PATTERNS` makes it
    # ELIGIBLE to cross; it does not carry it.
    #
    # MEASURED 2026-09-01: the tick logged `recon.status ok, games 4, quarters 4,
    # props 86` at 03:54:53Z, and web still reported `recon_games: false` and
    # `boxscores_present: false` for the same date -- because the files existed
    # only on the worker. Without this block the web-facing gate is
    # STRUCTURALLY unreachable, and polling it would have read as "the producer
    # failed" after a long enough wait. The MLB block records two watchers
    # burning ~35 minutes on exactly that.
    #
    # Failures are recorded per path, never silent: a `published: false` with no
    # reason is the same blindness this exists to remove.
    published: dict[str, Any] = {}
    try:
        from syndicate.features.shared.artifact_publisher import publish_hot_artifact
        from syndicate.features.shared.refresh_state_store import data_root as _data_root

        targets: list[Path] = [Path(value) for value in recon_paths.values()]
        if str((result.get("boxscores") or {}).get("status") or "") == "ok":
            from scripts.build_wnba_boxscores import artifact_relative_path

            targets.append(Path(_data_root()) / artifact_relative_path(target))
        from syndicate.features.shared.refresh_state_store import _keyvalue_backed

        for path in targets:
            # A FILE ON DISK IS PUBLISHED, WHATEVER THE BACKEND (`#675`). This
            # asked `_keyvalue_backed(path)` FIRST, and under the keyvalue backend
            # that is true of every path not in `_KEYVALUE_EXCLUDED_PATH_MARKERS`
            # -- including the three recon CSVs, which `build_wnba_recon` writes to
            # disk with a plain `write_text`. So real files were refused as
            # `keyvalue_backed_not_a_file` on every slate (2026-09-18's result read
            # that for all four), and web never received a recon file.
            #
            # A path that is NOT on disk and IS keyvalue-backed is still named as
            # such rather than `missing`: measured 2026-09-01,
            # `boxscores_2026-08-29.csv` reported `missing` while the producer had
            # written it fine, into keyvalue.
            if path.is_file():
                published[path.name] = bool(publish_hot_artifact(path, timeout_seconds=120))
                continue
            try:
                if _keyvalue_backed(path):
                    published[path.name] = "keyvalue_backed_not_a_file"
                    continue
            except Exception:
                pass
            published[path.name] = "missing"
    except Exception as exc:
        published["error"] = f"{type(exc).__name__}: {exc}"
    result["published"] = published
    if published.get(f"boxscores_{target}.csv") is True:
        box_published = {**box_published, target: True}

    # `no_final` is DONE, not a failure: a date with no completed WNBA games
    # (an off day, or the World Cup break) will never produce rows and must not
    # be retried forever. An `error` is left undone so it retries.
    recon_status = str((result.get("recon") or {}).get("status") or "")
    settled = recon_status in {"ok", "no_final"}
    if settled:
        done = {**done, target: recon_status}
    store["write_json_file"](status_path, {"lastRunEpoch": now, "done": done, "box_rebuilds": box_rebuilds,
                                     "box_published": box_published, "last": result})
    result["marked_done"] = settled
    return result


# ##########################################################################
# NCAAF LIVE RE-SIM -- the producer for `data/live/ncaaf_live_lens.json`.
#
# `syndicate/features/ncaaf/live_resim.py` shipped 2026-09-05 (`ca5be54b`,
# `7d9ec94e`) with the engine, the join and 50 tests, AND NOTHING CALLED IT.
# Measured on production that evening: `/ncaaf/api/live-lens` served 51 games,
# 8 live, and every live card's win probability was the PREGAME number -- Boise
# State led Oregon 17-7 in Q2 beside a published "Oregon 97.7%". The board is
# right to suppress an edge on those rows (`#340`); what was missing is a
# probability that knows the score. This is the call site.
#
# ####################################################################
# IT MUST BE THIS SERVICE, AND THE REASON IS THE INPUTS, NOT THE COMPUTE.
# ####################################################################
# The obvious home is `live_lens_loop`, which already builds every other
# sport's lens -- and it runs on live-odds-worker
# (`SYNDICATE_ENABLE_LIVE_LENS_LOOP=true` appears ONLY in that block of
# `render.yaml`, read 2026-09-05). The re-sim's two inputs are on THIS
# service's disk:
#
#   ncaaf_source/data/smartsim2_projections_<season>_wk<week>.csv
#       written by `_launch_autorun_season_projections` above, in this file.
#       Allowlisted, but it carries `wk1` and NO date token, so
#       `pull_hot_artifacts`' `*<date>*` glob would never carry it across.
#   ncaaf_source/historical_truth/sp_ratings_<season>.json
#       see `_ncaaf_sp_ratings_index` below -- the generator writes it to the
#       EPHEMERAL CHECKOUT, which is the reason that function exists at all.
#
# Wiring this into `live_lens_loop` would put the compute on the one service
# that cannot read what it needs. The OUTPUT has no such problem:
# `data/live/ncaaf_live_lens.json` matches none of
# `_KEYVALUE_EXCLUDED_PATH_MARKERS`, so `write_json_file` routes it to the
# keyvalue store and web reads it back through the same `read_json_file`
# `board_enrichment.attach_live_gamelines_for_sport` calls. That is the route
# `mlb_live_lens.json` and `wnba_live_lens.json` already take.
#
# UNCONDITIONAL, like the ticks above and for the same reason: it is
# interval-gated internally, it returns None in a few microseconds when there
# is no NCAAF week to project, and it has no business waiting on the
# claimed_count/elif chain that a live MLB slate keeps winning (`#341`).
# ##########################################################################

# 180s, not 60s. Two things set this and they pull opposite ways. The re-sim
# itself is cheap and gets cheaper (154 ms/sim with a full game left, 0.7 ms at
# Q4 0:15; 7 live games measured at ~35 s total for the slate). The ESPN
# scoreboard fetch is NOT: `?groups=80&limit=200` returned **1,441,192 bytes**
# uncompressed on the 2026-09-05 slate, measured by lane
# `render-egress-transport` the same evening, and `urllib` sends no
# `Accept-Encoding` at any of this repo's 122 call sites, so a 60s tick would
# pull ~86 MB/hour to buy 120 seconds of freshness on a number that moves with
# the game clock. When that lane lands gzip on the shared fetcher this inherits
# a measured 13.4x and the interval can come down.
_NCAAF_LIVE_RESIM_INTERVAL_DEFAULT_SECONDS = 180.0

# How long a mirrored SP+ file is trusted before the loader is asked again.
# Bounds staleness of an IN-SEASON rating (SP+ moves week to week) without
# putting a CFBD call anywhere near the per-tick path.
_NCAAF_SP_RATINGS_MAX_AGE_SECONDS = 24 * 3600.0

# season -> (ratings index, monotonic stamp, source). Process-local by design:
# a reboot re-reads, which is what makes the durable mirror the thing that has
# to be right rather than this cache.
_NCAAF_SP_RATINGS_MEMO: dict[int, tuple[dict[str, tuple[float, float]], float, str]] = {}


def _ncaaf_live_resim_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_NCAAF_LIVE_RESIM") or "").strip().lower()
    # ABSENT MEANS ON, stated explicitly because CLAUDE.md's standing rule is
    # that absent != off and the code's default is what decides. Turning this
    # off needs no deploy; turning it on needs no env var.
    return raw not in {"off", "0", "false", "no"}


# PUBLISH LATENCY IS THE BINDING CONSTRAINT ON A LIVE PROBABILITY, and it was
# measured before it was changed `[2026-09-06, WSU @ WASH, 15 intervals]`:
#
#     tick gaps  median 235 s   min 185 s   max 478 s   against a 180 s gate
#     tick cost  median 4.5 s   max 7.2 s   (one live game; ~3 s per game)
#
# `min 185 s` sitting on the gate is what identifies the gate as the FLOOR --
# the worker's loop does come round promptly, and this function was holding the
# tick back. Meanwhile the published probability went 5 SAMPLES without changing
# while the game ran ~8 plays, a possession change and three first downs: one
# snapshot at 20:53:40Z, the next at 20:58:39Z, 299 s apart. A number that knows
# the score but is five minutes behind it is only partly the fix for the defect
# this lane exists to solve.
#
# SO THE INTERVAL IS NOW STATE-DEPENDENT, and short exactly when it matters.
# Nothing is live -> the tick publishes refusals and nothing else, so its cadence
# buys nothing and stays at 180 s. A game IS live -> 75 s.
#
# AND IT IS SELF-LIMITING ON MEASURED COST, which is the half that makes it safe
# to shorten at all. `#241` restarted production in a loop by adding periodic
# work to this service, so the floor is not a constant: it is
# `max(75, 6 x last_elapsed)`, which holds this tick under ~1/6 of wall time
# whatever the slate does. One live game (4.5 s) -> 75 s. Seven (21.7 s,
# measured 2026-09-05) -> 130 s. A budget-capped 90 s tick -> 540 s, i.e. it
# backs OFF on a big Saturday instead of pinning the box. The cadence cannot
# outrun the cost because it is derived from it.
# THE 90 s BUDGET IS ALREADY EXCEEDED AT PEAK, measured rather than projected.
# ESPN's real Saturday slate 2026-09-05: 68 FBS games, **30 concurrent at
# 02:00Z** (25 at 00:00Z, 19 at 22:00Z). At the measured ~3.1 s/game
# (21.7 s for 7 games, 2026-09-05) that is **~93 s against a 90 s budget** --
# so the busiest hour of the week is already spilling into
# `tick_budget_exhausted`, and the games dropped are the EARLY ones, since the
# builder simulates cheapest-first and cost falls as a game runs.
#
# 120 s covers ~38 games at today's sim count, which clears the measured peak
# with headroom rather than sitting on it. The budget is a REFUSAL, not a
# timeout: it stops adding games, it does not interrupt one mid-simulation.
#
# SAFE BECAUSE THE CADENCE IS DERIVED FROM COST. `max(75, 6*elapsed)` turns a
# 120 s tick into a 720 s interval -- ~17% duty -- so raising the ceiling cannot
# turn into a hot loop on a service that OOMs. Raising the budget WITHOUT that
# coupling would be `#241` again.
#
# Set HERE rather than in `live_resim.DEFAULT_BUDGET_SECONDS` because that file
# belongs to lane `ncaaf-live-resim`. The env var it reads is honoured
# identically, so an operator override still wins and no knob is lost.
_NCAAF_LIVE_RESIM_BUDGET_DEFAULT_SECONDS = 120.0


def _ncaaf_live_resim_budget_seconds() -> float:
    raw = str(os.environ.get("NCAAF_LIVE_RESIM_BUDGET_SECONDS") or "").strip()
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return _NCAAF_LIVE_RESIM_BUDGET_DEFAULT_SECONDS
    return value if value > 0 else _NCAAF_LIVE_RESIM_BUDGET_DEFAULT_SECONDS


_NCAAF_LIVE_RESIM_LIVE_INTERVAL_SECONDS = 75.0
_NCAAF_LIVE_RESIM_DUTY_DIVISOR = 6.0


def _ncaaf_live_resim_interval_seconds(last_status: Mapping[str, Any] | None = None) -> float:
    """Seconds between ticks. Shorter while a game is in play, cost-limited.

    An explicit env value still WINS and is not second-guessed -- an operator
    turning this down in an incident must not have it silently widened by the
    duty-cycle floor.
    """
    raw = str(os.environ.get("SYNDICATE_NCAAF_LIVE_RESIM_INTERVAL_SECONDS") or "").strip()
    try:
        return max(60.0, float(raw))
    except (TypeError, ValueError):
        pass

    status = last_status if isinstance(last_status, Mapping) else {}
    last = status.get("last") if isinstance(status.get("last"), Mapping) else {}
    coverage = last.get("coverage") if isinstance(last.get("coverage"), Mapping) else {}
    try:
        live = int(coverage.get("live_resimmed") or 0)
    except (TypeError, ValueError):
        live = 0
    if live <= 0:
        # Nothing in play: this tick emits refusals only. Cadence buys nothing.
        return _NCAAF_LIVE_RESIM_INTERVAL_DEFAULT_SECONDS
    try:
        elapsed = float(last.get("elapsed_seconds") or 0.0)
    except (TypeError, ValueError):
        elapsed = 0.0
    return max(_NCAAF_LIVE_RESIM_LIVE_INTERVAL_SECONDS, elapsed * _NCAAF_LIVE_RESIM_DUTY_DIVISOR)


def _ncaaf_live_resim_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "ncaaf_live_resim.json"


def _ncaaf_sp_ratings_durable_path(season: int) -> Path:
    """The mirror THIS producer reads. On the MOUNTED disk, deliberately.

    `default_ncaaf_source_root()` is `$SYNDICATE_NCAAF_SOURCE_ROOT` ==
    `/opt/render/project/data/ncaaf_source`, so this survives a deploy, and it
    is `ncaaf_source/historical_truth/sp_ratings_*.json` relative to
    `data_root()` -- the entry added to `HOT_ARTIFACT_PATTERNS` for it.
    """
    from syndicate.features.ncaaf.sources import default_ncaaf_source_root

    return default_ncaaf_source_root() / "historical_truth" / f"sp_ratings_{season}.json"


def _ncaaf_sp_ratings_index(season: int) -> tuple[dict[str, tuple[float, float]], str]:
    """`{norm(team): (offense, defense)}` in RAW SP+ points, and where it came from.

    ####################################################################
    WHY THIS IS NOT JUST `load_sp_ratings(season)`.
    ####################################################################
    MEASURED on refresh-worker's own logs, 2026-09-05:

      2026-09-04T01:03:29Z [sp_ratings] season=2026 source=api teams=138
        cached=/opt/render/project/src/data/ncaaf_source/historical_truth/sp_ratings_2026.json
      2026-09-05T01:15:49Z [sp_ratings] season=2026 source=api teams=138
        cached=/opt/render/project/src/data/ncaaf_source/historical_truth/sp_ratings_2026.json

    `/src/` is the EPHEMERAL CHECKOUT. `sp_ratings_cache_path` and
    `ncaaf_historical_loader.DEFAULT_CACHE_DIR` both resolve relative to
    `__file__`, not to `SYNDICATE_DATA_ROOT`, so **every deploy deletes this
    model's ratings** -- which is why both runs above read `source=api` rather
    than `source=cache`. Nothing is git-tracked under
    `data/ncaaf_source/historical_truth/` except four `games_*.json.gz`.

    Wiring the re-sim without noticing that would have shipped a producer whose
    FIRST reading after its own deploy is `no_pregame_ratings` on every game,
    for the ~24 hours until the daily projections autorun next runs. A zero is
    indistinguishable from an inert feature, and this one would have arrived
    looking exactly like the bug the lane exists to fix.

    ####################################################################
    THE ORDER, AND WHY EACH STEP IS WHERE IT IS.
    ####################################################################
      1. the in-process memo, so the per-tick path does no IO at all;
      2. the DURABLE mirror on the mounted disk, if younger than 24 h. This is
         the post-deploy answer and it involves no network;
      3. `load_sp_ratings(season)` -- the generator's OWN function, imported
         read-only, whose order is loader-cache -> its JSON cache -> CFBD. It
         is reached at most once per 24 h per process, so a CFBD call happens
         only when the mirror is missing or stale;
      4. on success the mirror is REWRITTEN, which is what keeps in-season
         ratings moving. A frozen mirror is the quieter of the two failures and
         is the one worth designing against.

    NEVER a neutral default. `sp_offense_defense_rating` returns None for an
    unmatched team because 0.0 is the engine's AVERAGE team; an empty index
    here therefore produces `no_pregame_ratings` refusals BY NAME, and the
    tick's own status carries `sp_ratings_teams` so that refusal can be
    attributed to the loader rather than to a team-name mismatch.
    """
    memo = _NCAAF_SP_RATINGS_MEMO.get(season)
    if memo is not None and (time.monotonic() - memo[1]) < _NCAAF_SP_RATINGS_MAX_AGE_SECONDS:
        return memo[0], memo[2]

    from scripts.generate_smartsim2_ncaaf_projections import _read_sp_cache, _write_sp_cache

    durable_path = _ncaaf_sp_ratings_durable_path(season)
    durable = _read_sp_cache(durable_path)
    durable_age = None
    if durable:
        try:
            raw = json.loads(durable_path.read_text(encoding="utf-8"))
            fetched = _parse_utc_timestamp(str((raw or {}).get("fetched_at") or "") or None)
            if fetched is not None:
                # NAIVE UTC ON BOTH SIDES. `_parse_utc_timestamp` ends with
                # `.replace(tzinfo=None)`, so subtracting it from an AWARE
                # `datetime.now(timezone.utc)` raises TypeError -- and the first
                # cut of this function did exactly that inside a bare `except`,
                # so `durable_age` was always None, the mirror was never
                # trusted, and every boot fell through to the loader. It failed
                # in the SAFE direction, which is why nothing looked wrong: the
                # ratings were still correct, they were just fetched again. The
                # discriminating run (no `CFBD_API_KEY` in the environment at
                # all, which is the post-deploy state this branch exists for)
                # is what caught it.
                durable_age = (datetime.now(timezone.utc).replace(tzinfo=None) - fetched).total_seconds()
            else:
                print(
                    f"[ncaaf_live_resim] SP_RATINGS_MIRROR_NO_TIMESTAMP path={durable_path}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001
            # NAMED. An unreadable age sends this to the loader, which is safe
            # and silent -- and silence here is what hid the bug above.
            print(
                f"[ncaaf_live_resim] SP_RATINGS_MIRROR_AGE_UNREADABLE "
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )
            durable_age = None
    if durable and durable_age is not None and durable_age < _NCAAF_SP_RATINGS_MAX_AGE_SECONDS:
        _NCAAF_SP_RATINGS_MEMO[season] = (durable, time.monotonic(), "durable_mirror")
        return durable, "durable_mirror"

    index: dict[str, tuple[float, float]] = {}
    source = "loader"
    try:
        from scripts.generate_smartsim2_ncaaf_projections import load_sp_ratings

        index = dict(load_sp_ratings(season) or {})
    except Exception as exc:  # noqa: BLE001 -- a rating fetch must never kill the tick
        print(f"[ncaaf_live_resim] SP_RATINGS_LOAD_FAILED {type(exc).__name__}: {exc}", flush=True)
        index = {}

    if index:
        try:
            _write_sp_cache(durable_path, season, index)
        except Exception as exc:  # noqa: BLE001
            print(f"[ncaaf_live_resim] SP_RATINGS_MIRROR_FAILED {type(exc).__name__}: {exc}", flush=True)
    elif durable:
        # The loader came back empty -- CFBD rate-limited, most likely; see
        # `cfbd_quota_latch`, and `[cfbd-monthly-quota-exhausted]` in
        # `state_football.md` for the incident. A STALE rating is a far better
        # answer than none, and it is reported as stale rather than passed off
        # as current.
        index, source = durable, "durable_mirror_stale"

    # Memoised EVEN WHEN EMPTY, so a rate-limited CFBD is retried once a day
    # rather than once a tick. The empty case is visible in the status line.
    _NCAAF_SP_RATINGS_MEMO[season] = (index, time.monotonic(), source)
    return index, source


def _ncaaf_inseason_blend_index(season: int, week: int) -> tuple[dict[str, tuple[float, float]] | None, str]:
    """The pregame generator's in-season blend for `week`, in the SP+ shape, or None.

    `todo #678`, lane `ncaaf-live-resim-blend`. From week 3 the pregame
    generator prices on `inseason_blend_ppa` (prior-season SP+ blended with
    season-to-date per-game PPA; `findings_2026-09-18_ncaaf_inseason_blend.md`)
    while this tick kept reading SP+, so one game's pregame and live numbers
    rested on different team ratings. The generator hands the engine the blend
    by replacing its SP+ index wholesale (`sp_index = blend_index`); this is the
    same substitution, read from the document the generator writes beside the
    SP+ mirror on the mounted disk -- no CFBD call, no recomputation here.

    Same switch as the generator (`SYNDICATE_NCAAF_INSEASON_BLEND`, absent =
    on), so `off` reverts pregame AND live together. A week with no entry falls
    back to the newest EARLIER entry and says so (`stale_week`); nothing
    usable returns None with the reason, and the caller keeps SP+.
    """
    try:
        from scripts.generate_smartsim2_ncaaf_projections import (
            INSEASON_BLEND_MIN_WEEK,
            inseason_blend_artifact_path,
            inseason_blend_enabled,
        )
    except Exception as exc:  # noqa: BLE001 -- a missing blend must never kill the tick
        return None, f"blend_import_failed:{type(exc).__name__}"
    if not inseason_blend_enabled():
        return None, "blend_disabled"
    if int(week) < int(INSEASON_BLEND_MIN_WEEK):
        return None, f"week_below_{INSEASON_BLEND_MIN_WEEK}"
    path = inseason_blend_artifact_path(season)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, "no_blend_artifact"
    except Exception as exc:  # noqa: BLE001
        return None, f"blend_artifact_unreadable:{type(exc).__name__}"
    weeks = doc.get("weeks") if isinstance(doc, dict) else None
    if not isinstance(weeks, dict):
        return None, "blend_artifact_no_weeks"
    usable: list[int] = []
    for key in weeks:
        try:
            if int(key) <= int(week):
                usable.append(int(key))
        except (TypeError, ValueError):
            continue
    if not usable:
        return None, f"no_blend_entry_at_or_before_wk{week}"
    chosen = max(usable)
    teams = (weeks.get(str(chosen)) or {}).get("teams")
    index: dict[str, tuple[float, float]] = {}
    if isinstance(teams, dict):
        for team, value in teams.items():
            try:
                index[str(team)] = (float(value[0]), float(value[1]))
            except (TypeError, ValueError, IndexError):
                continue
    if not index:
        return None, f"blend_entry_wk{chosen}_empty"
    source = f"inseason_blend_wk{chosen}"
    if chosen != int(week):
        source += f"_stale_week_for_wk{week}"
    return index, source


def _ncaaf_live_resim_espn_dates(now_utc: datetime) -> list[str]:
    """Which ESPN scoreboard dates can carry a game that is live RIGHT NOW.

    Today-UTC always. Yesterday-UTC only in the first 12 hours of a UTC day,
    which is the window in which an evening-ET kickoff -- filed by ESPN under
    the ET date, i.e. yesterday-UTC -- can still be in progress. Outside that
    window the second fetch is 1.4 MB for a slate that is entirely final.
    """
    today = now_utc.date()
    dates: list[str] = []
    if now_utc.hour < 12:
        dates.append((today - timedelta(days=1)).isoformat())
    dates.append(today.isoformat())
    return dates


# TWO FIELDS SEPARATE "READ THE WORKER'S RECORD" FROM "FETCH ESPN AGAIN", and
# they are named here rather than discovered as a bad probability.
#
# `ncaaf-live-state-to-worker` (`fc7e7d74`) made `poll_ncaaf_live_state` persist
# `home_id` / `away_id` / `period` / `clock` alongside `_game_from_event`, so web
# stopped fetching ESPN per request. This tick can ride the same record and drop
# the second fetch -- but only when it carries what a RE-SIM needs, which is more
# than an eyebrow needs:
#
#   home_location / away_location   THE JOIN KEY. Measured 2026-09-05 over the
#                                   live slate: ESPN `team.location` matched
#                                   35/51 board games, `team.displayName`
#                                   matched **0**. The record persists
#                                   displayName (`_game_from_event`), so keying
#                                   off it would index NOTHING while looking
#                                   healthy -- the 257-of-257 shape again.
#   situation                       down / distance / yardLine / possession.
#                                   `resim_live_game` starts the rest-of-game
#                                   sim from these; absent, `field_position`
#                                   defaults to the 25 and possession is
#                                   marginalised. That is not a missing
#                                   diagnostic, it is a WORSE PROBABILITY, and
#                                   an unfed input is indistinguishable from a
#                                   working one at every level except the data
#                                   (`model_engine_standard.md`).
#
# So this REFUSES BY NAME instead of degrading. A fallback that quietly works is
# indistinguishable from the feature working -- the trap this repo has paid for
# repeatedly -- so every refusal is counted and surfaced on the tick's own log
# line. The moment the producer adds those two fields the reason disappears and
# the fetch stops, with no change here.
_NCAAF_RECORD_MAX_AGE_DEFAULT_SECONDS = 400.0


def _ncaaf_live_state_record_max_age_seconds() -> float:
    """Shares the producer's knob, with a DIFFERENT default, deliberately.

    `SYNDICATE_NCAAF_LIVE_STATE_MAX_AGE_SECONDS` is web's 240 s bound. This tick
    runs on a 180 s interval, so 240 s tolerates ZERO missed producer cycles --
    a single skipped sweep would silently send it back to fetching. 400 s is
    just over two of this tick's intervals, so one missed cycle is survivable
    and two are not, which is the bound worth having.
    """
    raw = str(os.environ.get("SYNDICATE_NCAAF_LIVE_STATE_MAX_AGE_SECONDS") or "").strip()
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 0.0
    if value > 0:
        return value
    # THE SECOND LATENCY TERM, and it is bounded here rather than by the
    # producer. End-to-end lag is `state age + publish interval`; shortening the
    # tick alone would just republish stale state faster. The live-state record
    # is written every ~514 s (median, n=27, measured 2026-09-06), and mean age
    # at a random read was 251 s -- four minutes of a game in which possession,
    # down and field position all move.
    #
    # So while a game is IN PLAY this refuses anything older than 120 s and
    # fetches ESPN instead. That deliberately GIVES BACK part of the fetch
    # saving this reader was built for, and the trade is the right way round: the
    # saving exists to avoid a redundant fetch on a quiet slate, not to price a
    # live game off four-minute-old state. Off a live slate the 400 s bound
    # stands and the saving is kept in full.
    if _ncaaf_live_games_in_play():
        return _NCAAF_RECORD_MAX_AGE_LIVE_SECONDS
    return _NCAAF_RECORD_MAX_AGE_DEFAULT_SECONDS


_NCAAF_RECORD_MAX_AGE_LIVE_SECONDS = 120.0


def _ncaaf_live_games_in_play() -> bool:
    """Was a game in play on the LAST tick? Cheap, and deliberately backward-looking.

    Read off this producer's own status file rather than by asking ESPN, because
    the staleness bound is consulted while BUILDING the index -- calling out to
    decide whether to call out is circular, and would add a fetch to the quiet
    path this reader exists to keep quiet.

    Being one tick behind is the correct error: it means the FIRST tick after
    kickoff still uses the 400 s bound, and every tick after it uses 120 s. The
    opposite mistake -- tightening a tick late after the game ends -- costs only
    a redundant fetch.
    """
    try:
        status = _refresh_state_store()["read_json_file"](_ncaaf_live_resim_status_path()) or {}
        last = status.get("last") if isinstance(status.get("last"), Mapping) else {}
        coverage = last.get("coverage") if isinstance(last.get("coverage"), Mapping) else {}
        return int(coverage.get("live_resimmed") or 0) > 0
    except Exception:
        # Unknown must not default permissive: an unreadable status means the
        # LOOSE bound, which keeps today's behaviour rather than silently
        # tightening into extra fetches on a path nobody is watching.
        return False


def _ncaaf_live_state_rows_from_record(
    iso_date: str, *, now_epoch: float | None = None
) -> tuple[dict[str, dict[str, Any]] | None, str]:
    """The worker's persisted live-state record as MY index, or None + a reason.

    Returns rows keyed exactly as the fetch path keys them, so the caller cannot
    tell the two apart downstream -- which is the point: one code path prices
    them, and a difference would be a second parser.

    ALL-OR-NOTHING PER DATE. A record covering only some games would index a
    partial slate and read as "ESPN has no game for these teams", which is the
    reading that cost this lane a whole board. Better one named refusal for the
    date than a quietly short index.
    """
    from scripts.poll_ncaaf_live_state import live_state_path
    from syndicate.features.ncaaf.live_resim import _norm_name, possession_side_from_espn

    store = _refresh_state_store()
    try:
        record = store["read_json_file"](live_state_path(iso_date))
    except Exception as exc:  # noqa: BLE001 -- a reader must never take the tick down
        return None, f"record_read_failed_{type(exc).__name__}"
    if not isinstance(record, Mapping):
        return None, "record_absent"

    games = record.get("games")
    if not isinstance(games, list) or not games:
        return None, "record_carries_no_games"

    fetched_at = record.get("fetched_at")
    try:
        age = float(now_epoch if now_epoch is not None else time.time()) - float(fetched_at)
    except (TypeError, ValueError):
        # NOT treated as fresh. An unstamped record is exactly the one whose age
        # cannot be argued about, and `absent must not default permissive`.
        return None, "record_has_no_fetched_at"
    if age > _ncaaf_live_state_record_max_age_seconds():
        return None, "record_stale"

    as_of = datetime.fromtimestamp(float(fetched_at), tz=timezone.utc).isoformat()
    rows: dict[str, dict[str, Any]] = {}
    for game in games:
        if not isinstance(game, Mapping):
            continue
        away_loc = _norm_name(game.get("away_location"))
        home_loc = _norm_name(game.get("home_location"))
        if not away_loc or not home_loc:
            return None, "record_lacks_team_location"
        if bool(game.get("in_progress")) and "situation" not in game:
            # Only IN-PROGRESS games have a situation to carry, so requiring it
            # of a pregame row would refuse a correct record forever.
            return None, "record_lacks_situation"
        row = dict(game)
        # POSSESSION IS RESOLVED HERE, THROUGH THE SAME FUNCTION THE FETCH
        # PATH USES. ESPN names the possessing TEAM BY ID (`situation.
        # possession = "2"`), never by side, and the producer persists the raw
        # situation without resolving it -- so copying the record verbatim
        # yields `possession_owner = None` where the fetch path yields "home".
        # Caught by `test_the_record_path_and_the_fetch_path_build_the_SAME_
        # index`, which is the entire reason that test compares two DIFFERENT
        # inputs rather than one value against itself.
        #
        # `possession_side_from_espn` reads `competition["situation"]`, so it
        # is handed a synthetic competition rather than reimplemented: a second
        # copy of this resolution is how the two paths would drift apart again.
        owner, situation = possession_side_from_espn(
            {"situation": game.get("situation") or {}},
            home_id=game.get("home_id"),
            away_id=game.get("away_id"),
        )
        row["possession_owner"] = owner
        row["situation"] = situation
        row["as_of"] = as_of
        rows[f"{away_loc}@{home_loc}"] = row
    if not rows:
        return None, "record_yielded_no_keys"
    return rows, "record"


def _ncaaf_live_resim_live_index(dates: list[str]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """ESPN state keyed `"{away_location}@{home_location}"`, plus fetch counters.

    ####################################################################
    NOT A THIRD STATE PARSER, AND NOT A THIRD KEY EITHER.
    ####################################################################
    `scripts/poll_ncaaf_live_state._game_from_event` owns what "in progress"
    and "final" mean -- including reading BOTH `completed` and `state == post`,
    and suppressing the 0-0 placeholder on an unstarted game -- and is imported
    unmodified. `live_resim.possession_side_from_espn` owns the
    down/distance/possession block. This adds only `period`, `displayClock` and
    the team `location`s, read off the SAME `competitions[0]` mapping so they
    cannot disagree with the state beside them. That is exactly the shape
    `ncaaf/live_game_state._state_rows_for_date` already uses on web.

    THE KEY IS THE TEAM `location` PAIR, NOT ESPN's TEAM IDS, and the reason is
    that the PROJECTIONS ARTIFACT carries no ESPN id -- only `home_team` /
    `away_team`, which are also the board's join key. Re-derived here rather
    than inherited, 2026-09-05T~21:40Z against the live slate:

      board 51 games, ESPN 76 events over two dates
        ESPN team-id pair key      35 / 51 matched
        ESPN `team.location` key   35 / 51 matched      DISAGREEMENTS: 0
        ESPN `team.displayName`     0 / 51 matched
      projections artifact -> ESPN `location` key: 35 / 51, of which 8 in progress

    So the name key needs no id map, and `displayName` ("Boise State Broncos")
    would have matched NOTHING -- the difference between the two ESPN name
    fields is the whole join.
    """
    from scripts.poll_ncaaf_live_state import _fetch_scoreboard, _game_from_event
    from syndicate.features.ncaaf.live_resim import _norm_name, possession_side_from_espn

    index: dict[str, dict[str, Any]] = {}
    stats: dict[str, Any] = {
        "dates": list(dates), "fetch_failures": 0, "events": 0, "keyed": 0, "in_progress": 0,
        # WHICH SOURCE SERVED THE INDEX, per date. Without this, "the record
        # is being used" and "the record is missing and we quietly refetched"
        # produce an identical index and an identical log line.
        "record_dates": 0, "fetch_dates": 0, "fetch_reasons": {},
    }
    as_of = datetime.now(timezone.utc).isoformat()

    for iso_date in dates:
        # THE WORKER'S RECORD FIRST, ESPN ONLY WHEN IT CANNOT SERVE.
        record_rows, record_reason = _ncaaf_live_state_rows_from_record(iso_date)
        if record_rows is not None:
            index.update(record_rows)
            stats["record_dates"] = int(stats["record_dates"]) + 1
            stats["keyed"] = int(stats["keyed"]) + len(record_rows)
            stats["events"] = int(stats["events"]) + len(record_rows)
            stats["in_progress"] = int(stats["in_progress"]) + sum(
                1 for r in record_rows.values() if bool(r.get("in_progress"))
            )
            continue
        # NAMED, and counted. A silent fall-through to the fetch is the
        # thing this whole branch exists to make visible.
        stats["fetch_dates"] = int(stats["fetch_dates"]) + 1
        reasons = stats["fetch_reasons"]
        reasons[record_reason] = int(reasons.get(record_reason, 0)) + 1
        payload = _fetch_scoreboard(iso_date)
        if not isinstance(payload, Mapping):
            # NAMED, never silent. An ESPN outage and a quiet slate both yield
            # an empty index and must not read the same way.
            stats["fetch_failures"] = int(stats["fetch_failures"]) + 1
            continue
        events = payload.get("events")
        for event in events if isinstance(events, list) else ():
            if not isinstance(event, Mapping):
                continue
            state = _game_from_event(event)
            if state is None:
                continue
            stats["events"] = int(stats["events"]) + 1

            competitions = event.get("competitions")
            competition = (
                competitions[0]
                if isinstance(competitions, list) and competitions and isinstance(competitions[0], Mapping)
                else {}
            )
            sides: dict[str, Mapping[str, Any]] = {}
            competitors = competition.get("competitors")
            for row in competitors if isinstance(competitors, list) else ():
                if not isinstance(row, Mapping):
                    continue
                side = str(row.get("homeAway") or "").strip().lower()
                if side in ("home", "away") and isinstance(row.get("team"), Mapping):
                    sides[side] = row["team"]
            home_team = sides.get("home") or {}
            away_team = sides.get("away") or {}
            key = f"{_norm_name(away_team.get('location'))}@{_norm_name(home_team.get('location'))}"
            if key == "@":
                continue

            row_state = dict(state)
            status = event.get("status") if isinstance(event.get("status"), Mapping) else {}
            period = status.get("period")
            if isinstance(period, (int, float)):
                row_state["period"] = int(period)
            row_state["clock"] = str(status.get("displayClock") or "").strip()
            possession_owner, situation = possession_side_from_espn(
                competition, home_id=home_team.get("id"), away_id=away_team.get("id")
            )
            row_state["possession_owner"] = possession_owner
            row_state["situation"] = situation
            row_state["as_of"] = as_of

            index[key] = row_state
            stats["keyed"] = int(stats["keyed"]) + 1
            if bool(row_state.get("in_progress")):
                stats["in_progress"] = int(stats["in_progress"]) + 1
    return index, stats


def _nfl_live_resim_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_live_resim.json"


def _nfl_live_resim_interval_seconds() -> float:
    """Seconds between NFL ticks. Reuses NCAAF's env knob shape, own default.

    300s rather than NCAAF's tighter cadence because an NFL slate is ~16 games
    against a Saturday's ~60, and because every tick that finds nothing still
    costs a projections stat and a scoreboard fetch.
    """
    raw = str(os.environ.get("SYNDICATE_NFL_LIVE_RESIM_INTERVAL_SECONDS") or "").strip()
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 300.0
    return value if value > 0 else 300.0


def _run_nfl_live_resim_tick() -> dict[str, Any] | None:
    """Re-sim every live NFL game from its current state and publish the lens.

    Mirrors `_run_ncaaf_live_resim_tick` in shape. Two deliberate differences,
    both because NFL's inputs are not NCAAF's:

    RATINGS COME FROM AN ARTIFACT, NOT FROM PLAY-BY-PLAY. `team_rating()` needs
    two `load_pbp_plays()` calls -- 98 MB / 48,771 rows / 2.29 s per season,
    measured -- which on a cadence is `#241`, the hazard that restart-looped
    production. It would also let this re-sim's ratings DRIFT from the pregame
    projection it exists to update, and neither the re-sim flag nor
    `UNINFORMATIVE_BAND` would catch that: they gate the probability, not its
    provenance. `generate_smartsim2_nfl_projections.py` now writes the ratings
    it used; this reads them.

    THE LIVE ROWS GO THROUGH AN ADAPTER. `nfl_game_state_index` and
    `live_state_from_row` genuinely disagree on field names and value shapes --
    see `scripts/_nfl_live_resim_tick.normalise_live_row`, which documents the
    mismatch field by field. Without it every game refuses
    `game_not_in_progress` on a display string.
    """
    from syndicate.features.nfl.live_resim import nfl_live_resim_enabled

    if not nfl_live_resim_enabled():
        return None

    store = _refresh_state_store()
    status_path = _nfl_live_resim_status_path()
    last_status = store["read_json_file"](status_path) or {}
    now = time.time()
    try:
        last_run_epoch = float(last_status.get("lastRunEpoch"))
    except (TypeError, ValueError):
        last_run_epoch = 0.0
    if now - last_run_epoch < _nfl_live_resim_interval_seconds():
        return None

    season = football_season()
    week = _season_projection_target_week("nfl", season)
    if week is None:
        store["write_json_file"](
            status_path, {**last_status, "lastRunEpoch": now, "last": {"skipped": "no_target_week"}}
        )
        return {"skipped": "no_target_week", "season": season}

    from syndicate.features.nfl.smartsim2_projection import (
        read_projection_artifact,
        read_ratings_artifact,
    )

    data_root = store["data_root"]()
    nfl_root = data_root / "nfl_source"
    projections = read_projection_artifact(season=season, week=week, data_root=nfl_root)
    if not projections:
        # NO SCOREBOARD FETCH ON THIS PATH, same reasoning as NCAAF's: with no
        # games to join, the pull buys nothing. Out of season this is the branch
        # that runs, forever, for the cost of one artifact stat.
        store["write_json_file"](
            status_path,
            {**last_status, "lastRunEpoch": now, "last": {"skipped": "no_projection_artifact", "week": week}},
        )
        return {"skipped": "no_projection_artifact", "season": season, "week": week}

    ratings = read_ratings_artifact(season=season, week=week, data_root=nfl_root)
    # NOT a hard stop. An absent ratings artifact means every game refuses
    # `no_pregame_ratings` BY NAME, which is readable; returning early here
    # would make "ratings missing" indistinguishable from "no games".

    from syndicate.features.nfl.live_game_state import nfl_game_state_index
    from syndicate.features.nfl.live_resim import (
        build_live_lens_snapshot,
        live_lens_snapshot_path,
        validate_live_lens_snapshot,
    )
    from scripts._nfl_live_resim_tick import build_live_index

    games = [
        {
            "away_team": projection.away_team,
            "home_team": projection.home_team,
            "live_key": f"{projection.away_team}@{projection.home_team}",
        }
        for projection in projections
    ]

    try:
        state_index = nfl_game_state_index(season, week, seasontype=2)
    except Exception as exc:  # noqa: BLE001 - a scoreboard outage must not kill the tick
        state_index = {}
        print(f"[refresh_worker] NFL_LIVE_RESIM_STATE_FETCH_FAILED {type(exc).__name__}: {exc}", flush=True)

    live_index = build_live_index(state_index, games)
    # todo #813: how many live games resumed from the drive in progress, and why
    # the rest fell back to the marginalised fresh drive. Instrumentation only.
    try:
        from scripts._nfl_live_resim_tick import situation_tally

        print(f"[refresh_worker] NFL_LIVE_SITUATION {situation_tally(live_index)}", flush=True)
    except Exception as exc:  # noqa: BLE001 - a log line must not cost the tick
        print(f"[refresh_worker] NFL_LIVE_SITUATION_FAILED {type(exc).__name__}", flush=True)
    now_utc = datetime.now(timezone.utc)
    snapshot = build_live_lens_snapshot(
        now_utc.date().isoformat(),
        games=games,
        live_index=live_index,
        ratings=ratings,
    )

    written = False
    valid, reason = validate_live_lens_snapshot(snapshot)
    if valid:
        store["write_json_file"](live_lens_snapshot_path(data_root), snapshot)
        written = True

    result = {
        "season": season,
        "week": week,
        "date": snapshot.get("date"),
        "projections": len(projections),
        "ratings_teams": len(ratings),
        "state_index": len(state_index),
        "live_index": len(live_index),
        "written": written,
        "invalid_reason": None if valid else reason,
        "coverage": snapshot.get("coverage"),
    }
    store["write_json_file"](status_path, {"lastRunEpoch": now, "last": result})
    return result


def _espn_location_key(event: Mapping[str, Any]) -> str:
    """`"{away_location}@{home_location}"` for one ESPN event -- the SAME key
    `_ncaaf_live_resim_live_index` builds, through the same `_norm_name`."""
    from syndicate.features.ncaaf.live_resim import _norm_name

    competitions = event.get("competitions")
    competition = (
        competitions[0]
        if isinstance(competitions, list) and competitions and isinstance(competitions[0], Mapping)
        else {}
    )
    sides: dict[str, Mapping[str, Any]] = {}
    for row in competition.get("competitors") or ():
        if isinstance(row, Mapping) and isinstance(row.get("team"), Mapping):
            sides[str(row.get("homeAway") or "").strip().lower()] = row["team"]
    return (
        f"{_norm_name((sides.get('away') or {}).get('location'))}"
        f"@{_norm_name((sides.get('home') or {}).get('location'))}"
    )


def _ncaaf_fcs_market_implied_games(
    *,
    projections: Any,
    live_index: Mapping[str, Mapping[str, Any]],
    sp_index: dict[str, tuple[float, float]],
    ratings: dict[str, tuple[float, float]],
    fcs_lines: dict[str, Any],
    now_utc: datetime,
    stats: dict[str, Any],
) -> list[dict[str, Any]]:
    """FBS-vs-FCS games, re-simmed on a MARKET-IMPLIED rating for the FCS side.

    `[2026-09-10, user decision: "Market-implied rating", for FAMU @ MIA.]` The
    projections artifact is FBS-vs-FBS only (`SKIPPED_NOT_FBS_VS_FBS`), so these
    games never reached `games` above, and `_ratings_for` would refuse them anyway
    (`no_pregame_ratings`: the FCS side has no SP+ row, and a neutral default would
    rate it league-average). This adds them from the ESPN live index instead, and
    rates the FCS side off the market's PREGAME spread and total through
    `live_resim.market_implied_sp_components`.

    THE LINE IS CAPTURED PREGAME AND ONLY PREGAME. ESPN's scoreboard carries the
    book's line on a `pre` event; the worker's live-state record does not carry
    odds, so one scoreboard fetch per tick is made ONLY while a candidate is still
    pregame and has no captured line. The line is persisted in the tick's keyvalue
    status (`fcsPregameLines`), so a reboot mid-game still has it, and a live quote
    is never read as a pregame one (`pregame_line_from_espn_event` returns None on
    anything but `pre`). A live game with no captured line is refused by name
    (`no_pregame_line`), never priced.

    Mutates `ratings` (both sides of every priced game) and `fcs_lines`.
    """
    from scripts.generate_smartsim2_ncaaf_projections import (
        norm as sp_norm,
        sp_league_means,
        sp_offense_defense_rating,
    )
    from syndicate.features.ncaaf.live_resim import (
        MARKET_IMPLIED_RATING_SOURCE,
        _norm_name,
        market_implied_sp_components,
        pregame_line_from_espn_event,
    )

    stats.update({
        "enabled": True, "candidates": 0, "priced_on_implied_rating": 0, "no_pregame_line": 0,
        "lines_captured": 0, "line_fetch_failures": 0, "implied_rating_refused": 0,
        "both_unrated": 0, "both_rated_unprojected": 0,
    })
    means = sp_league_means(sp_index)
    projected = {f"{_norm_name(p.away_team)}@{_norm_name(p.home_team)}" for p in projections}

    candidates: list[tuple[str, Mapping[str, Any], str, str, Any, Any]] = []
    for key, row in live_index.items():
        if key in projected or not isinstance(row, Mapping) or bool(row.get("final")):
            continue
        away_key, _, home_key = key.partition("@")
        away_name = str(row.get("away_location") or away_key).strip()
        home_name = str(row.get("home_location") or home_key).strip()
        home_pair = sp_offense_defense_rating(home_name, sp_index, means)
        away_pair = sp_offense_defense_rating(away_name, sp_index, means)
        if home_pair is None and away_pair is None:
            stats["both_unrated"] += 1
            continue
        if home_pair is not None and away_pair is not None:
            # Not this path's question: an FBS-vs-FBS game missing from the
            # projections is a projections defect, and rating it here would hide it.
            stats["both_rated_unprojected"] += 1
            continue
        candidates.append((key, row, away_name, home_name, home_pair, away_pair))
    stats["candidates"] = len(candidates)
    if not candidates:
        return []

    wanted = {c[0] for c in candidates if c[0] not in fcs_lines and not bool(c[1].get("in_progress"))}
    if wanted:
        from scripts.poll_ncaaf_live_state import _fetch_scoreboard

        for iso_date in _ncaaf_live_resim_espn_dates(now_utc):
            payload = _fetch_scoreboard(iso_date)
            if not isinstance(payload, Mapping):
                stats["line_fetch_failures"] += 1
                continue
            for event in payload.get("events") or ():
                if not isinstance(event, Mapping):
                    continue
                event_key = _espn_location_key(event)
                if event_key not in wanted:
                    continue
                line = pregame_line_from_espn_event(event)
                if line is None:
                    continue
                fcs_lines[event_key] = {
                    **line, "event_id": str(event.get("id") or ""), "captured_at": now_utc.isoformat(),
                }
                stats["lines_captured"] += 1

    games: list[dict[str, Any]] = []
    for key, _row, away_name, home_name, home_pair, away_pair in candidates:
        entry: dict[str, Any] = {"away_team": away_name, "home_team": home_name, "live_key": key}
        line = fcs_lines.get(key)
        if not isinstance(line, Mapping):
            stats["no_pregame_line"] += 1
            entry["refusal"] = (
                "no_pregame_line",
                "FBS-vs-FCS game with no pregame spread/total captured before kickoff; "
                "the market-implied rating needs one and a live quote is never used",
            )
            games.append(entry)
            continue
        rated_is_home = home_pair is not None
        rated_name, unrated_name = (home_name, away_name) if rated_is_home else (away_name, home_name)
        raw_rated = sp_index.get(sp_norm(rated_name))
        raw = None
        if raw_rated is not None:
            raw = market_implied_sp_components(
                rated_offense=float(raw_rated[0]),
                rated_defense=float(raw_rated[1]),
                rated_is_home=rated_is_home,
                home_margin=float(line.get("home_margin")),
                total=float(line.get("total")),
                league_means=means,
            )
        if raw is None:
            stats["implied_rating_refused"] += 1
            entry["refusal"] = ("implied_rating_refused", f"line cannot imply non-negative scores: {dict(line)}")
            games.append(entry)
            continue
        # THROUGH THE GENERATOR'S OWN CENTRING, exactly as every FBS team is rated.
        implied_pair = sp_offense_defense_rating(unrated_name, {sp_norm(unrated_name): raw}, means)
        ratings[_norm_name(rated_name)] = home_pair if rated_is_home else away_pair
        ratings[_norm_name(unrated_name)] = implied_pair
        entry["rating_provenance"] = {
            "source": MARKET_IMPLIED_RATING_SOURCE,
            "unrated_team": unrated_name,
            "implied_sp_offense": round(raw[0], 2),
            "implied_sp_defense": round(raw[1], 2),
            "line": {k: line.get(k) for k in ("home_margin", "total", "provider", "details", "event_id", "captured_at")},
        }
        stats["priced_on_implied_rating"] += 1
        games.append(entry)
    return games


def _run_ncaaf_live_resim_tick() -> dict[str, Any] | None:
    """Re-sim every live NCAAF game from its current state and publish the lens.

    Returns a summary the caller logs, or None when the tick did no work.
    """
    if not _ncaaf_live_resim_enabled():
        return None

    store = _refresh_state_store()
    status_path = _ncaaf_live_resim_status_path()
    last_status = store["read_json_file"](status_path) or {}
    now = time.time()
    try:
        last_run_epoch = float(last_status.get("lastRunEpoch"))
    except (TypeError, ValueError):
        last_run_epoch = 0.0
    if now - last_run_epoch < _ncaaf_live_resim_interval_seconds(last_status):
        return None

    season = football_season()
    week = _season_projection_target_week("ncaaf", season)
    if week is None:
        store["write_json_file"](
            status_path, {**last_status, "lastRunEpoch": now, "last": {"skipped": "no_target_week"}}
        )
        return {"skipped": "no_target_week", "season": season}

    from syndicate.features.ncaaf.smartsim2_projection import read_projection_artifact

    data_root = store["data_root"]()
    projections = read_projection_artifact(
        season=season, week=week, data_root=data_root / "ncaaf_source" / "data"
    )
    if not projections:
        # NO ESPN FETCH ON THIS PATH, deliberately: with no games to join, the
        # 1.4 MB scoreboard pull buys nothing. Out of season this is the branch
        # that runs, forever, for the cost of one artifact stat.
        store["write_json_file"](
            status_path,
            {**last_status, "lastRunEpoch": now, "last": {"skipped": "no_projection_artifact", "week": week}},
        )
        return {"skipped": "no_projection_artifact", "season": season, "week": week}

    from syndicate.features.ncaaf.live_resim import (
        _norm_name,
        build_live_lens_snapshot,
        live_lens_snapshot_path,
        validate_live_lens_snapshot,
    )

    sp_index, sp_source = _ncaaf_sp_ratings_index(season)
    # THE PREGAME GENERATOR'S RATINGS, when it priced this week on the blend
    # (`todo #678`). Replaced before anything below reads `sp_index` -- the
    # per-team ratings, the league means and the FCS market-implied back-out --
    # so every live lane rests on the same ratings as the game's pregame row.
    blend_index, blend_reason = _ncaaf_inseason_blend_index(season, week)
    if blend_index:
        sp_index, sp_source = blend_index, blend_reason
    ratings: dict[str, tuple[float, float]] = {}
    if sp_index:
        from scripts.generate_smartsim2_ncaaf_projections import (
            sp_league_means,
            sp_offense_defense_rating,
        )

        means = sp_league_means(sp_index)
        for projection in projections:
            for team in (projection.home_team, projection.away_team):
                key = _norm_name(team)
                if not key or key in ratings:
                    continue
                # THROUGH THE GENERATOR'S OWN FUNCTION, so the centring and the
                # defense negation cannot drift from the pregame projection this
                # re-sim exists to update. It returns None for an unmatched team;
                # that team is then simply absent here and `_ratings_for` refuses
                # the game by name rather than rating it league-average.
                pair = sp_offense_defense_rating(team, sp_index, means)
                if pair is not None:
                    ratings[key] = pair

    now_utc = datetime.now(timezone.utc)
    live_index, fetch_stats = _ncaaf_live_resim_live_index(_ncaaf_live_resim_espn_dates(now_utc))

    # THE KEY IS BUILT WITH `_norm_name`, the SAME function `_ratings_for` looks
    # up with, and the same normalisation `live_gameline_join._norm_team` and
    # `ncaaf/game_projections._norm` implement. Importing it rather than writing
    # a fourth copy is the point: a divergence between these two spellings would
    # be silent and would look exactly like ESPN not covering the slate.
    games = [
        {
            "away_team": projection.away_team,
            "home_team": projection.home_team,
            "live_key": f"{_norm_name(projection.away_team)}@{_norm_name(projection.home_team)}",
        }
        for projection in projections
    ]

    # FBS-vs-FCS games on a market-implied FCS rating -- see
    # `_ncaaf_fcs_market_implied_games`. Captured pregame lines ride the status.
    from syndicate.features.ncaaf.live_resim import fcs_market_implied_enabled

    fcs_lines: dict[str, Any] = {
        str(k): dict(v)
        for k, v in dict(last_status.get("fcsPregameLines") or {}).items()
        if isinstance(v, Mapping)
    }
    fcs_stats: dict[str, Any] = {"enabled": False}
    if fcs_market_implied_enabled() and sp_index:
        games.extend(_ncaaf_fcs_market_implied_games(
            projections=projections,
            live_index=live_index,
            sp_index=sp_index,
            ratings=ratings,
            fcs_lines=fcs_lines,
            now_utc=now_utc,
            stats=fcs_stats,
        ))

    snapshot = build_live_lens_snapshot(
        now_utc.date().isoformat(),
        games=games,
        live_index=live_index,
        ratings=ratings,
        budget_seconds=_ncaaf_live_resim_budget_seconds(),
    )
    # ####################################################################
    # THE JOIN KEY IS THE GRID'S SPELLING, AND IT IS NOT THE ARTIFACT'S.
    # ####################################################################
    # MEASURED IN PRODUCTION 2026-09-05T23:17:39Z, the first board rebuild after
    # the first snapshot: the index BUILT correctly -- `index_size 8`,
    # `sources_seen {live_resim: 8, pregame: 43}` -- and then
    # `rows_live_gameline_considered 257`, `rows_live_gameline_edged 0`,
    # `withheld_by_reason {no_live_gameline_projection: 257}`. Every row missed.
    # Intersection of the two key sets: **ZERO of 8**.
    #
    #   lens key, from the projections artifact   grid key, from the odds source
    #   ('baylor', 'auburn')                      ('baylor bears', 'auburn tigers')
    #   ('tulane', 'duke')                        ('tulane green wave', 'duke blue devils')
    #   ('wyoming', 'colorado state')             ('wyoming cowboys', 'colorado state rams')
    #
    # `live_gameline_join._norm_team` is a plain lowercase with NO alias table,
    # deliberately -- its own docstring records that MLB's two sides match
    # exactly and that reproducing the prop join's alias machinery would import
    # a 91% miss rate. That is true of MLB because both sides come from one
    # source. NCAAF's do not: the board grid is named by the ODDS source and the
    # projections artifact by CFBD.
    #
    # SO THE FIX IS TO PUBLISH THE GRID'S SPELLING, and ESPN already has it.
    # Measured against the 61 live grid keys, over the 8 re-simmed games:
    #
    #   ESPN `displayName`        7 / 8      <- this one
    #   ESPN `location`           0 / 8      (what the artifact uses)
    #   ESPN `shortDisplayName`   0 / 8
    #   ESPN `name`               0 / 8
    #
    # `build_live_gameline_index` reads `matchup.away.name` / `matchup.home.name`
    # FIRST and falls through to `away_name`/`home_name`, taking the first shape
    # that yields both -- so stamping `matchup` here changes the key without
    # touching that function and without disturbing `away_name`/`home_name`,
    # which stay the artifact's own spelling for anyone reading the payload.
    #
    # THE 8th IS NAMED, NOT PAPERED OVER: ESPN says `sam houston bearkats` and
    # the grid says `sam houston state bearkats`. One alias would fix tonight's
    # miss and would be a guess about the odds source's naming everywhere else;
    # the counter reports it as `no_live_gameline_projection` by name, which is
    # what a residual should look like. 7 of 8 is the honest number.
    #
    # Games with no ESPN row get NO `matchup` and fall through to the artifact
    # spelling -- they are refused (`no_live_state`) either way, and inventing a
    # key for them would only make a miss harder to attribute.
    for game_entry in snapshot.get("games") or ():
        if not isinstance(game_entry, dict):
            continue
        state_row = live_index.get(
            f"{_norm_name(game_entry.get('away_name'))}@{_norm_name(game_entry.get('home_name'))}"
        )
        if not isinstance(state_row, Mapping):
            continue
        # `_game_from_event` returns ESPN's `displayName` under these two keys.
        away_display = str(state_row.get("away_team") or "").strip()
        home_display = str(state_row.get("home_team") or "").strip()
        if away_display and home_display:
            game_entry["matchup"] = {
                "away": {"name": away_display},
                "home": {"name": home_display},
            }

    # PROVENANCE ON THE OUTPUT, not in a log line. `smartsim2_projection.py`'s
    # own `profile_source` comment is the precedent: a boot-time print is weakly
    # reachable, and the question "which ratings produced this probability" has
    # to be answerable from the artifact a reader already has.
    snapshot["season"] = season
    snapshot["week"] = week
    snapshot["spRatingsSource"] = sp_source
    snapshot["spRatingsTeams"] = len(sp_index)
    # Why the blend was or was not used, including when SP+ stayed in place.
    snapshot["inseasonBlend"] = blend_reason
    snapshot["espnFetch"] = fetch_stats

    # THE LIVE TOTAL CALIBRATION (todo #835, lane ncaaf-live-total-dispersion): each live re-sim lane's full-game
    # total anchored to the closing consensus total and widened 1.2x, on the ratings this tick just ran on.
    # `SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION` absent = off: returns None and touches nothing, so the snapshot and
    # this tick's status stay byte-identical (`ncaaf/live_total_dispersion.py`).
    from syndicate.features.ncaaf.live_total_dispersion import calibrate_snapshot_totals

    total_calibration = calibrate_snapshot_totals(snapshot, ratings=ratings, date_str=now_utc.date().isoformat())

    # THE LIVE MARGIN ANCHOR (todo #859, lane ncaaf-margin-aware-endgame): each live re-sim lane's margin and win
    # probability moved by (closing consensus home margin - the engine's own kickoff margin) x the share of regulation
    # left, on the ratings this tick just ran on. `SYNDICATE_NCAAF_LIVE_MARGIN_ANCHOR` absent = off: returns None and
    # touches nothing, so the snapshot and this tick's status stay byte-identical (`ncaaf/live_margin_anchor.py`).
    from syndicate.features.ncaaf.live_margin_anchor import anchor_snapshot_margins

    margin_anchor = anchor_snapshot_margins(snapshot, ratings=ratings, date_str=now_utc.date().isoformat())

    written = False
    valid, reason = validate_live_lens_snapshot(snapshot)
    if valid:
        store["write_json_file"](live_lens_snapshot_path(data_root), snapshot)
        written = True

    result = {
        "season": season,
        "week": week,
        "date": snapshot.get("date"),
        "projections": len(projections),
        "sp_ratings_teams": len(sp_index),
        "sp_ratings_source": sp_source,
        "inseason_blend": blend_reason,
        "ratings_teams": len(ratings),
        "espn": fetch_stats,
        "live_index": len(live_index),
        "written": written,
        "invalid_reason": None if valid else reason,
        "elapsed_seconds": snapshot.get("elapsedSeconds"),
        # THE DENOMINATORS TRAVEL WITH THE COUNT (`A RATE, NOT A COUNT`).
        # `live_resimmed` alone cannot say whether a small number is a quiet
        # slate or a dead producer; `refusals_by_reason` is what separates them,
        # and it is the second half of this lane's closing reading.
        "coverage": snapshot.get("coverage") or {},
        "fcs": fcs_stats,
    }
    if total_calibration is not None:  # only when on, so the status is byte-identical when off
        result["total_calibration"] = total_calibration
    if margin_anchor is not None:  # only when on, as above
        result["margin_anchor"] = margin_anchor
    # CAPTURED PREGAME LINES OUTLIVE THE TICK, bounded: a line is only needed
    # until its game is final, so anything captured more than two days ago goes.
    cutoff = now_utc - timedelta(days=2)
    kept_lines: dict[str, Any] = {}
    for key, line in fcs_lines.items():
        try:
            captured = datetime.fromisoformat(str(line.get("captured_at")))
        except (TypeError, ValueError):
            continue
        if captured.tzinfo is None:
            captured = captured.replace(tzinfo=timezone.utc)
        if captured >= cutoff:
            kept_lines[key] = line
    store["write_json_file"](
        status_path, {"lastRunEpoch": now, "last": result, "fcsPregameLines": kept_lines}
    )
    return result


def _run_mlb_betting_day_backfill_tick() -> dict[str, Any] | None:
    """One-off backfill (2026-08-04): re-runs
    vendor/mlb_bettingv2/tools/eval/build_season_betting_cards_manifest.py
    for a SINGLE named date, so a stale season_betting_day_{date}.json --
    written before df9df584's odds-path fix, when _odds_paths resolved
    against the code checkout instead of the mounted data disk and every
    day silently produced zero graded rows -- gets regenerated with the
    fix now in place. There is no automated daily trigger for this specific
    step on Render (see todo.md); this exists to backfill specific dates on
    demand without inventing a general-purpose remote-script-execution
    endpoint.

    Deliberately one-off, not interval-gated: fires once for the exact
    date named in MLB_BETTING_DAY_BACKFILL_DATE, writes a completion
    marker keyed to that date, and self-disables (returns None) on every
    later tick once that marker shows ok=True for the same date -- so the
    operator can leave the env var set without it silently repeating.
    Narrowly scoped by design: passes --date so the manifest script's own
    full_publish path (which touches the season-wide manifest/recap
    shared across every date) never engages; only this date's own card
    and day-payload files are written. --out/--recap-md are pointed at a
    scratch path for exactly that reason -- the script's own default
    would otherwise overwrite the real season-wide manifest with a
    single-day version.
    """
    target_dates = _mlb_betting_day_backfill_target_dates()
    if not target_dates:
        return None
    status_path = _mlb_betting_day_backfill_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    completed = _mlb_betting_day_backfill_completed_dates(last_status)

    # ONE DATE PER TICK, deliberately. The builder is a subprocess with a
    # 600s timeout on a worker that has run at 2.6GB RSS and has ~1.4GB of
    # headroom; running a 7-date backlog back-to-back inside one tick would
    # multiply this tick's cost by seven and is exactly the shape that put
    # `#241` into a production restart loop. Taking the first outstanding
    # date and returning keeps the per-tick cost identical to the
    # single-date version it replaces -- the backlog just drains over
    # successive ticks instead of one long one.
    # UNTRIED DATES FIRST, THEN RETRIES OLDEST-ATTEMPT-FIRST.
    #
    # A failed attempt still retries -- that invariant predates this change
    # and is deliberate ("a failed attempt must NOT self-disable"), so it is
    # preserved exactly: with one date, a failure retries on the very next
    # tick, unchanged.
    #
    # The ORDER is what multi-date needs and single-date never did. Taking a
    # flat `remaining[0]` would mean a date that fails permanently -- a slate
    # whose batch report was never written, say -- is retried forever while
    # dates 2..N behind it are NEVER attempted at all. Head-of-line blocking
    # that the single-date version could not exhibit, introduced by this
    # change, so it is this change's job to not introduce it.
    prior = last_status.get("dates") if isinstance(last_status.get("dates"), Mapping) else {}

    def _last_attempt_epoch(date: str) -> float:
        record = prior.get(date) if isinstance(prior, Mapping) else None
        if not isinstance(record, Mapping):
            return 0.0
        try:
            return float(record.get("epoch") or 0.0)
        except (TypeError, ValueError):
            return 0.0

    outstanding = [date for date in target_dates if date not in completed]
    if not outstanding:
        return None
    untried = [date for date in outstanding if _last_attempt_epoch(date) <= 0.0]
    retries = sorted((date for date in outstanding if _last_attempt_epoch(date) > 0.0), key=_last_attempt_epoch)
    target_date = untried[0] if untried else retries[0]

    try:
        season = int(target_date[:4])
    except ValueError:
        status = {"epoch": time.time(), "date": target_date, "ok": False, "error": f"could not parse a season from {target_date!r}"}
        _refresh_state_store()["write_json_file"](status_path, status)
        return status

    data_root = _refresh_state_store()["data_root"]()
    mlb_root = data_root / "mlb_source" / "source_artifacts" / "data"
    batch_dir = mlb_root / "eval" / "batches" / f"season_{season}_ui_daily_live"
    season_dir = mlb_root / "eval" / "seasons" / str(season)
    day_payload_dir = season_dir / "betting_day_payloads_retuned"
    cards_dir = season_dir / "locked_cards_retuned"
    scratch_dir = _refresh_state_store()["reports_root"]() / "refresh_status" / "latest"
    scratch_out = scratch_dir / f"mlb_betting_day_backfill_manifest_{target_date}.json"
    scratch_recap = scratch_dir / f"mlb_betting_day_backfill_recap_{target_date}.md"

    # Syndicate's copy of the vendored script (lane mlb-daily-sim-native-p3; syndicate/features/mlb/FROZEN_FROM_VENDOR.md).
    script_path = REPO_ROOT / "syndicate" / "features" / "mlb" / "native" / "tools" / "eval" / "build_season_betting_cards_manifest.py"
    command = [
        sys.executable,
        str(script_path),
        "--season", str(season),
        "--batch-dir", str(batch_dir),
        "--date", target_date,
        "--day-payload-dir", str(day_payload_dir),
        "--cards-dir", str(cards_dir),
        "--profile-name", "retuned",
        "--out", str(scratch_out),
        "--recap-md", str(scratch_recap),
    ]
    started = time.time()
    try:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(command, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=600)
        status = {
            "epoch": time.time(),
            "date": target_date,
            "ok": result.returncode == 0,
            "return_code": result.returncode,
            "elapsed_seconds": round(time.time() - started, 1),
            "stdout_tail": (result.stdout or "")[-4000:],
            "stderr_tail": (result.stderr or "")[-4000:],
            "command": [str(part) for part in command],
        }
    except Exception as exc:
        status = {
            "epoch": time.time(),
            "date": target_date,
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "command": [str(part) for part in command],
        }
    # PUBLISH THE REBUILT PAYLOAD TO WEB.
    #
    # Without this the backfill is UNOBSERVABLE. It writes to refresh-worker's
    # disk; `/mlb/api/market-accuracy` reads WEB's. This worker publishes
    # explicitly per path (`publish_hot_artifact`, see the shard loop) and there
    # is no blanket sweep here -- `sweep_changed_hot_artifacts`'s only
    # production caller is `live_lens_loop`, on another service. So nothing
    # bridged a backfilled payload across, and a regrade could not be verified
    # from anywhere. Measured 2026-08-31: two watchers polled market-accuracy
    # for ~35 minutes for a change that was structurally impossible, and a
    # 90-minute timeout would have read as "the regrade failed".
    #
    # Settlement itself does NOT need this -- it runs on this worker against
    # this disk. This is for the web-facing accuracy page and for being able to
    # prove a backfill did something.
    #
    # `season_betting_day_*.json` is already in HOT_ARTIFACT_PATTERNS
    # (`artifact_publisher.py:442`), so nothing needs allowlisting.
    if status.get("ok"):
        try:
            from syndicate.features.shared.artifact_publisher import publish_hot_artifact

            payload_path = day_payload_dir / _season_betting_day_filename(season, target_date)
            if payload_path.is_file():
                published = bool(publish_hot_artifact(payload_path, timeout_seconds=120))
                status["published"] = published
                status["published_path"] = str(payload_path)
                status["published_bytes"] = payload_path.stat().st_size
            else:
                # NAME THE PATH WE LOOKED FOR. A silent False here is the same
                # blindness this block exists to remove.
                status["published"] = False
                status["publish_skip_reason"] = f"payload not found at {payload_path}"
        except Exception as exc:
            status["published"] = False
            status["publish_error"] = f"{type(exc).__name__}: {exc}"

    # MERGE, never overwrite. The completion markers ARE the self-disable, so
    # a write that dropped the other dates' records would make every finished
    # date outstanding again on the next tick.
    merged_dates: dict[str, Any] = {str(k): v for k, v in prior.items()} if isinstance(prior, Mapping) else {}
    merged_dates[target_date] = status
    document = {
        "epoch": status.get("epoch") or time.time(),
        # Top-level `date`/`ok` describe THIS tick and keep the pre-2026-08-31
        # marker shape readable by anything that already parses it.
        "date": target_date,
        "ok": status.get("ok"),
        "requested_dates": list(target_dates),
        "completed_dates": sorted(completed | ({target_date} if status.get("ok") else set())),
        "dates": merged_dates,
    }
    _refresh_state_store()["write_json_file"](status_path, document)
    done = len(document["completed_dates"])
    print(
        f"[refresh_worker] MLB_BETTING_DAY_BACKFILL_TICK date={target_date} "
        f"ok={status.get('ok')} progress={done}/{len(target_dates)}",
        flush=True,
    )
    return status


def _launch_autorun_reconciliation(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    if not _reconciliation_auto_refresh_enabled():
        return False

    status_path = _reconciliation_autorun_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    age = time.time() - last_epoch if last_epoch > 0.0 else None
    interval = float(_reconciliation_interval_seconds())
    # A FAILED RUN MUST NOT CONSUME THE WHOLE DAY. The status epoch is written
    # on the error path too, so before this a single transient failure -- a
    # results API timeout, a half-written shard -- blocked every retry for 24
    # hours and produced nothing, silently. That is the same "enabled but mute"
    # outcome as the ordering bug, reached by a different route, so fixing one
    # without the other would leave the loop just as easy to stall.
    #
    # Backs off an hour rather than retrying immediately: a persistent failure
    # should not become a hot loop on a worker that has been at 2.6GB RSS.
    if str((last_status or {}).get("error") or "").strip():
        interval = min(interval, 3600.0)
    if age is not None and age < interval:
        # SAY WHY. Silence here is what made `#341` invisible: an enabled job
        # that declines every tick and an enabled job that never gets a tick
        # look identical from outside, and neither emits anything. Printed
        # rather than logger.info -- logger.info does not reach Render's
        # collector.
        print(
            f"[refresh_worker] RECONCILIATION_AUTORUN_GATED age_sec={age:.0f} "
            f"interval_sec={interval:.0f} next_in_sec={interval - age:.0f}",
            flush=True,
        )
        return False
    print(
        f"[refresh_worker] RECONCILIATION_AUTORUN_RUNNING last_epoch_age_sec="
        f"{'never' if age is None else f'{age:.0f}'}",
        flush=True,
    )

    from syndicate.features.prediction_reconciliation import pending_prediction_dates
    from syndicate.features.prediction_reconciliation import autorun_max_age_days
    from syndicate.features.prediction_reconciliation import reconcile_prediction_results_for_date

    today_date = central_today_iso()
    yesterday_date = (date.fromisoformat(today_date) - timedelta(days=1)).isoformat()
    # Always include yesterday/today (cheap, catches same-day settlement),
    # unioned with every date that still has an unsettled prediction --
    # reconcile_prediction_results_for_date is already a safe no-op for
    # anything already settled, so retrying a growing date list here costs
    # nothing extra once a date's predictions are actually resolved. Without
    # this union, any prediction dated outside yesterday/today (worker
    # downtime, the autorun flag not being live yet when it was logged, an
    # advance bet placed a few days ahead of the game) could never be
    # retried again, no matter how long the app kept running.
    try:
        stale_pending_dates = pending_prediction_dates(max_age_days=autorun_max_age_days(), today=today_date)
    except Exception:
        stale_pending_dates = []
    target_dates = tuple(sorted({yesterday_date, today_date, *stale_pending_dates}))
    # reconcile_prediction_results_for_date's own default result_roots
    # ([repo_root]/data) is the EPHEMERAL code checkout, not the persistent
    # Render disk (data_root(), SYNDICATE_DATA_ROOT) result-file writers
    # (e.g. scripts/build_mlb_actuals.py) actually write to -- passing it
    # explicitly here is what lets the autorun path actually find them.
    # The CLI entrypoint (scripts/daily_update.ps1's GHA pipeline) keeps
    # using the function's own repo-relative default, unaffected by this.
    result_roots = [_refresh_state_store()["data_root"]()]
    # Emit the result files BEFORE reconciling. #214: reconciliation was never
    # broken, it was starved -- it globs for closing_lines_{date}.csv and found
    # nothing, so every prediction logged "no match found" and production sat at
    # settled_count 0 with avg_clv null. Emitting inside the same autorun keeps
    # the two in lockstep; a separate schedule would reintroduce the window
    # where reconciliation runs against files that do not exist yet.
    emit_summary: dict[str, Any] = {}
    try:
        from scripts.emit_settlement_inputs import emit_for_date

        for target_date in target_dates:
            emit_summary[target_date] = emit_for_date(target_date)
    except Exception as exc:  # noqa: BLE001
        # Never fatal: stale or missing result files degrade settlement, but a
        # failure here must not stop the reconciliation pass from retrying
        # whatever files already exist.
        emit_summary["error"] = f"{type(exc).__name__}: {exc}"
        print(f"[settlement_inputs] emit FAILED {emit_summary['error']}", flush=True)

    summaries: dict[str, Any] = {}
    error_text: str | None = None
    try:
        for target_date in target_dates:
            result = reconcile_prediction_results_for_date(target_date, result_roots=result_roots)
            summaries[target_date] = result.get("summary")
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"

    _refresh_state_store()["write_json_file"](
        status_path,
        {
            "epoch": time.time(),
            "dates": list(target_dates),
            "summaries": summaries,
            "settlement_inputs": emit_summary,
            "error": error_text,
        },
    )

    if error_text:
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-run prediction reconciliation: {error_text}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-ran prediction reconciliation for {', '.join(target_dates)}.",
        ran_job=True,
        run_exit_code=0,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# Evaluation-ledger settlement (syndicate.features.shared.evaluation_settlement)
# never runs on Render today -- the ledger's settle_result() had no caller at
# all until this autorun was added. Off by default so it can be verified
# against real production data (dry-run match rates) before being trusted to
# write on a schedule; mirrors the reconciliation autorun's shape above.
def _evaluation_settlement_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _evaluation_settlement_interval_seconds() -> int:
    raw_value = str(os.environ.get("EVALUATION_SETTLEMENT_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 86400)
    except ValueError:
        value = 86400
    return max(1, value)


def _evaluation_settlement_lookback_days() -> int:
    """How many days back the settlement autorun sweeps.

    Was hardcoded to (yesterday, today). That is only correct when grading
    has always worked: any date whose graded rows appear LATER than two days
    after the fact can never be settled, because the window has already moved
    past it. Confirmed live 2026-08-04 -- grading had produced zero rows for
    16 days, and when it was fixed, 14 dates (2026-07-20..2026-08-02) came
    back graded while the autorun was still only looking at 08-03/08-04. The
    ledger stayed 100% pending with matched=0 against rows that existed.

    Default 21 rather than 14: from 2026-08-04 a 14-day window still missed
    the two oldest graded dates (07-20, 07-21). 21 covers the whole observed
    backfill with margin.

    Re-sweeping settled dates is close to free: settle_ledger_for_date skips
    records that already have a non-pending result (already_resolved_records),
    so an old date costs one chunk read and no writes.
    """
    raw_value = str(os.environ.get("EVALUATION_SETTLEMENT_LOOKBACK_DAYS") or "").strip()
    try:
        value = int(raw_value or 21)
    except ValueError:
        value = 14
    # Bounded so a typo cannot turn every cycle into a full-season scan.
    return max(1, min(60, value))


def _evaluation_settlement_sports() -> tuple[str, ...]:
    """Which sports the settlement autorun sweeps. ABSENT = every registered grader.

    `EVALUATION_SETTLEMENT_SPORTS="mlb,wnba"` narrows the daily pass to those
    graders. Absent keeps the pre-existing behaviour (all of
    `GRADED_OUTCOME_GRADERS`) so deploying this changes nothing until the key
    is set. Unknown tokens are DROPPED rather than guessed, and dropping every
    token falls back to ALL rather than to an empty sweep -- an empty sweep
    would read as a healthy run that settled nothing, which is the
    deployed-inert shape `#625` names. The resolved scope is written into the
    status payload so a reader can see what the run covered.

    Why a scope exists at all (2026-09-08, user decision): each lookback date is
    a ~250-350 MB chunk on a 4 GB worker, and the graders for football/soccer
    are being extended for segments the same week. Narrowing to the two
    shards whose grading is known-good limits the blast radius of the first
    settled chunks reaching the ranker's 14-day window.
    """
    from syndicate.features.shared.graded_outcomes import GRADED_OUTCOME_GRADERS

    registered = tuple(sorted(GRADED_OUTCOME_GRADERS.keys()))
    raw = str(os.environ.get("EVALUATION_SETTLEMENT_SPORTS") or "").strip().lower()
    if not raw:
        return registered
    wanted = [token.strip() for token in raw.split(",") if token.strip()]
    kept = tuple(token for token in registered if token in wanted)
    return kept or registered


def _evaluation_settlement_target_hour_central() -> int:
    """Central-time hour after which the daily settlement autorun is
    allowed to run.

    Reported live 2026-08-05: settlement had last run at 21:01 CT (an
    accident of when the interval-based gate last happened to fire), so the
    24h-interval default meant the NEXT run wasn't due until ~21:01 the
    following night -- hours after that morning's grading had already
    produced fresh rows for yesterday's slate. Interval-since-last-run has
    no concept of time of day, so "when it runs" was pure accident, not a
    schedule.

    Default 6 (6am Central): by then even a West-coast night game
    (finishing ~11pm-1am CT) plus its resim/reconcile has had hours of
    buffer, and settling before the board is used for the day means
    reliability multipliers / dynamic thresholds / policy promotion from
    yesterday's results can influence TODAY's recommendations, which is the
    entire point of the feedback loop existing.
    """
    raw_value = str(os.environ.get("EVALUATION_SETTLEMENT_TARGET_HOUR_CENTRAL") or "").strip()
    try:
        value = int(raw_value or 6)
    except ValueError:
        value = 6
    return max(0, min(23, value))


def _evaluation_settlement_should_run_now(*, now_epoch: float, last_epoch: float) -> bool:
    """Once per Central calendar day, at or after the target hour -- not a
    fixed interval since the last run.

    EVALUATION_SETTLEMENT_REFRESH_INTERVAL_SECONDS, if explicitly set,
    overrides this entirely and restores the old interval-only gate -- kept
    for the diagnostic use this already had twice (forcing a fast cycle to
    confirm a fix), which the once-a-day gate below cannot do quickly.

    Self-catching-up by construction: if the worker was down at 6am and
    comes up at 9am having never run today, "different Central date than
    last run" is still true and it fires on the next tick, rather than
    waiting for tomorrow's window.
    """
    if str(os.environ.get("EVALUATION_SETTLEMENT_REFRESH_INTERVAL_SECONDS") or "").strip():
        return last_epoch <= 0.0 or (now_epoch - last_epoch) >= float(_evaluation_settlement_interval_seconds())
    if last_epoch <= 0.0:
        return True
    last_central_date = central_datetime_from_epoch(last_epoch).date()
    now_central = central_datetime_from_epoch(now_epoch)
    if now_central.date() == last_central_date:
        # Already ran today (or the clock hasn't rolled to a new Central
        # date yet since the last run) -- wait for tomorrow's window.
        return False
    return now_central.hour >= _evaluation_settlement_target_hour_central()


def _evaluation_settlement_autorun_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "evaluation_settlement_autorun_status.json"


# #275: emitted ONCE PER PROCESS, and deliberately BEFORE the disabled-autorun
# early return below, because it must report from the service that cannot be
# asked.
#
# The chunk index is the DOMINANT term in settlement's per-record cost -- measured
# 2026-08-08, halving the chunk changed nothing while shrinking the index 10x cut
# the cost 6.5x. It is also the one term nobody can see: it is not in
# HOT_ARTIFACT_PATTERNS so it never crosses to web, refresh-worker serves no HTTP,
# and two lanes independently confirmed there is no path to it from any service
# with an API. A subsystem whose dominant cost is observable only from a process
# that publishes nothing cannot be priced without changing it first -- this is
# that change, and it is the cheapest possible one.
#
# WHY THIS IS NOT "periodic worker work is never free" (#241): it is one
# `Path.stat()` -- a metadata syscall, no read, no parse, no allocation -- fired
# once per process lifetime, not once per cycle. The worker reboots often enough
# (7 restarts in two hours on 2026-08-08) that the number arrives promptly
# regardless. Guarded once-per-boot rather than rate-limited so it cannot become
# periodic work by accident later.
#
# Reaches the Render logs API only via print(..., flush=True); logger.info does
# not survive the collector.
_EVALUATION_LEDGER_INDEX_SIZE_REPORTED = False


def _report_evaluation_ledger_index_size() -> None:
    global _EVALUATION_LEDGER_INDEX_SIZE_REPORTED
    if _EVALUATION_LEDGER_INDEX_SIZE_REPORTED:
        return
    _EVALUATION_LEDGER_INDEX_SIZE_REPORTED = True
    try:
        from syndicate.features.shared.intelligence_evaluation import DEFAULT_LEDGER_PATH
        from syndicate.features.shared.intelligence_evaluation import _ledger_index_path

        index_path = _ledger_index_path(DEFAULT_LEDGER_PATH)
        size = index_path.stat().st_size if index_path.exists() else -1
        print(
            "[evaluation_settlement] LEDGER_INDEX_SIZE "
            f"bytes={size} path={index_path} autorun_enabled={_evaluation_settlement_auto_refresh_enabled()} "
            "-- #275: the dominant per-record cost term; ~2.58MB RSS and ~0.058s per MB of this file, "
            "PER SETTLED RECORD, until the round trip is hoisted out of the loop",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001
        # Never let a diagnostic break the refresh cycle.
        print(f"[evaluation_settlement] LEDGER_INDEX_SIZE_FAILED {type(exc).__name__}: {exc}", flush=True)


# ACCURACY SUMMARY AUTORUN (`#626`(h), Phase 0 of the edge plan).
#
# `build_accuracy_summary` -- overall metrics, the segmented
# (sport, market_family, confidence_tier) reliability surface, and
# win-rate/CLV drift -- has existed since the learning-loop plan's Stage 5 and
# has had NO scheduled caller. Its own docstring names this autorun as the
# intended home: "the natural body of a future refresh-worker autorun that
# publishes its result through refresh_state_store the same way
# evaluation-settlement's autorun status already does". Until then the loop
# could only score itself when a person ran a CLI, which is why every finding
# of the 2026-08-31 assessments was made by hand and none by the platform.
#
# MEMORY, because periodic work on this host is never free (`#241` restart
# loop, `#256`'s 110 OOM kills over eleven hours). The peak here is the
# DEDUPED record set, not the ledger's bytes: `_latest_by_recommendation_id`
# is single-pass and iterate-only over a generator "so the peak is the reduced
# set" (`#254`), which puts this in the same order as the settlement pass that
# already runs daily (~40MB / 71s measured 2026-08-22). That was checked by
# reading the reducer, not inferred from the call site -- the call site alone
# reads like the all-records shape `#256` forbade, and stopping there would
# have blocked a safe job on a wrong reading.
#
# OFF BY DEFAULT, which is this file's own convention for a new periodic job
# (`EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN` is absent = OFF for
# exactly this reason). Arming it is a one-key decision that should be taken
# WITH the cost telemetry this job emits about itself on its first real run.
def _accuracy_summary_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("ACCURACY_SUMMARY_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _accuracy_summary_target_hour_central() -> int:
    """Central hour after which the daily summary may run.

    Default 7, one hour behind settlement's 6: this summarises what settlement
    just wrote, so running it first would score yesterday's ledger and report a
    drift window that is one day stale every single day.
    """
    raw_value = str(os.environ.get("ACCURACY_SUMMARY_TARGET_HOUR_CENTRAL") or "").strip()
    try:
        value = int(raw_value or 7)
    except ValueError:
        value = 7
    return max(0, min(23, value))


def _accuracy_summary_autorun_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "accuracy_summary_autorun_status.json"


def _accuracy_summary_should_run_now(*, now_epoch: float, last_epoch: float) -> bool:
    """Once per Central day, at or after the target hour.

    Same shape as settlement's gate and for the same reason: an
    interval-since-last-run has no concept of time of day, so "when it runs"
    becomes an accident of when it last happened to fire.
    """
    now_central = central_datetime_from_epoch(now_epoch)
    if now_central.hour < _accuracy_summary_target_hour_central():
        return False
    if last_epoch <= 0:
        return True
    return central_datetime_from_epoch(last_epoch).date() < now_central.date()


def _bounded_accuracy_summary(summary: Mapping[str, Any], *, max_segments: int = 50) -> dict[str, Any]:
    """What gets PERSISTED, as opposed to what was computed.

    The status store is keyvalue-backed with an 8MB ceiling per key, and the
    segmented reliability surface is (sport x market_family x confidence_tier)
    -- it grows with coverage, which is the whole point of it, and is therefore
    exactly the field that would one day exceed the key. Truncating with a
    stated `segments_total` keeps the artifact readable AND keeps the fact that
    it was truncated visible; dropping the field silently, or persisting it
    whole and discovering the ceiling in production, are the two failure modes
    this repo has already paid for (`state.md [layer2-board-keyvalue-ceiling]`,
    where a raised cap corrupted the board for ~29 minutes).

    **TWO DEFECTS FIXED 2026-09-02** `[lane accuracy-summary-ledger-budget,
    cross-lane by user decision; measured, not reasoned]`:

    1. **It truncated the WRONG CONTAINER, so it never truncated at all.**
       `build_accuracy_summary` returns `segmented_reliability` as a MAPPING
       `{global, shrinkage_k, segments}` -- the growing thing is the `segments`
       LIST inside it, not the mapping. `list(mapping.items())[:50]` therefore
       sliced three fixed top-level keys and passed the list through whole.
       Measured on a real summary: `segments_total` reported **3** while
       `len(segments)` was **7**, `segments_truncated` was pinned **False** at
       any coverage, and the "bounded" payload came out **LARGER** than the raw
       one (3,585 vs 3,535 bytes). The 8MB ceiling this function exists to
       defend was undefended for its whole life, and every test passed because
       a cap that never fires looks exactly like a cap that is never needed.
    2. **It dropped `ledger_coverage`.** This dict is built from a FIELD
       WHITELIST, so a field added upstream is silently discarded. The accuracy
       summary's ledger load is now BYTE-BUDGETED (`#626`(h)) and publishes what
       it actually read -- dates covered, bytes accepted, whether it was
       truncated. At a 90MB budget against 95-332 MB/day chunks that is ONE DAY
       against a `recent_days=7` + `baseline_days=21` window, so an artifact
       without the coverage block reads as a 28-day drift measurement when it is
       a one-day one. Publishing it is the difference between a narrowed sample
       and a misleading one.

    Segments are truncated LARGEST-SAMPLE-FIRST rather than in dict order. If
    the cap must drop segments it should drop the thinnest ones; dropping an
    arbitrary set makes the surviving surface unrepresentative in a way nothing
    downstream can detect.
    """
    out: dict[str, Any] = {
        "sport": summary.get("sport"),
        "generated_at": summary.get("generated_at"),
        "sample_size": summary.get("sample_size"),
        "settled_count": summary.get("settled_count"),
        "metrics": summary.get("metrics"),
        "drift": summary.get("drift"),
        # WHAT THE NUMBERS ABOVE REST ON. Never drop this: a budgeted load whose
        # narrowing is invisible is worse than an unbudgeted one.
        "ledger_coverage": summary.get("ledger_coverage"),
    }

    def _segment_weight(segment: Any) -> float:
        if not isinstance(segment, Mapping):
            return 0.0
        for key in ("decisive_count", "sample_size", "calibration_sample_size"):
            try:
                value = segment.get(key)
                if value is not None:
                    return float(value)
            except (TypeError, ValueError):
                continue
        return 0.0

    segments = summary.get("segmented_reliability")
    if isinstance(segments, Mapping) and isinstance(segments.get("segments"), list):
        # The real shape. Bound the LIST; keep `global`/`shrinkage_k`, which are
        # fixed-size and are what make the surviving segments interpretable.
        inner = segments["segments"]
        kept = sorted(inner, key=_segment_weight, reverse=True)[:max_segments]
        bounded = dict(segments)
        bounded["segments"] = kept
        out["segmented_reliability"] = bounded
        out["segments_total"] = len(inner)
        out["segments_truncated"] = len(inner) > max_segments
    elif isinstance(segments, Mapping):
        # Unexpected mapping shape -- bound it the old way rather than passing
        # an unbounded payload through, but say so in the count.
        items = list(segments.items())
        out["segments_total"] = len(items)
        out["segmented_reliability"] = dict(items[:max_segments])
        out["segments_truncated"] = len(items) > max_segments
    elif isinstance(segments, list):
        kept = sorted(segments, key=_segment_weight, reverse=True)[:max_segments]
        out["segments_total"] = len(segments)
        out["segmented_reliability"] = kept
        out["segments_truncated"] = len(segments) > max_segments
    return out


def _launch_autorun_accuracy_summary(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    # SAY WHY, exactly as `_launch_autorun_reconciliation` does. Both of these
    # returns used to be SILENT, and that cost a real investigation on
    # 2026-09-02: the flag was set, the deploy injected it, and the job produced
    # nothing for 100 minutes. "disabled", "gate refused" and "never reached"
    # were indistinguishable from outside, because none of them emitted
    # anything -- so the silence carried no information at all. That is `#341`'s
    # lesson, which this file already states one function above, and which this
    # job shipped without.
    #
    # `print`, not `logger.info`: logger.info does not reach Render's collector.
    if not _accuracy_summary_auto_refresh_enabled():
        print(
            "[refresh_worker] ACCURACY_SUMMARY_AUTORUN_GATED reason=disabled "
            "env=ACCURACY_SUMMARY_ENABLE_REFRESH_WORKER_AUTORUN -- set it and DEPLOY "
            "(a Render env change is not injected without one)",
            flush=True,
        )
        return False

    status_path = _accuracy_summary_autorun_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if not _accuracy_summary_should_run_now(now_epoch=time.time(), last_epoch=last_epoch):
        now_epoch = time.time()
        age = now_epoch - last_epoch if last_epoch else -1.0
        print(
            "[refresh_worker] ACCURACY_SUMMARY_AUTORUN_GATED reason=daily_gate "
            f"target_hour_central={_accuracy_summary_target_hour_central()} "
            f"last_epoch={last_epoch:.0f} age_sec={age:.0f} "
            f"never_run={'yes' if not last_epoch else 'no'}",
            flush=True,
        )
        return False

    # `#256`: CLAIM THE RUN BEFORE DOING THE WORK. A status written only at the
    # end plus a self-catching-up gate is the crash loop that cost eleven hours
    # -- a death mid-pass leaves the epoch unadvanced, so the next boot runs it
    # again, forever. Claiming first makes a crash cost ONE run.
    if str((last_status or {}).get("state") or "") == "started":
        # SAY WHAT ACTUALLY HAPPENS NEXT. This line used to read "Not retrying
        # today", and then the very next statement claimed the run and retried
        # -- a log line that reports the OPPOSITE of the code beneath it, which
        # is worse than no line at all: a crash would be read as a halt.
        #
        # Retrying IS the intended behaviour. `#256`'s claim-before-work
        # advances the epoch at claim time, so a death mid-pass costs exactly
        # ONE run and the daily gate holds everything else back. What the
        # operator needs to know is that a previous pass DIED, not that this one
        # is being skipped.
        print(
            "[accuracy_summary] PREVIOUS_RUN_NEVER_COMPLETED "
            f"claimed_epoch={last_epoch} -- the worker died inside the summary. "
            "PROCEEDING with today's run (the claim already cost that day); "
            "investigate if this repeats, because a repeat means it dies every pass.",
            flush=True,
        )
    _refresh_state_store()["write_json_file"](
        status_path,
        {
            "epoch": time.time(),
            "state": "started",
            "note": "#256: claimed before the work; the final write replaces this with results",
        },
    )

    started_at = time.time()
    summaries: dict[str, Any] = {}
    error_text: str | None = None
    try:
        from syndicate.features.shared.graded_outcomes import GRADED_OUTCOME_GRADERS
        from syndicate.features.shared.intelligence_evaluation import build_accuracy_summaries

        # ONE LEDGER READ FOR EVERY SPORT (2026-09-10, lane
        # `accuracy-ledger-budget-raise`). This loop called
        # `build_accuracy_summary(sport=...)` eight times, and each call
        # re-streamed the whole bounded ledger to keep one sport: eight
        # `LEDGER_CHUNKS_ACCEPTED` lines per run, ~8 GB each under the
        # chunk-count bound, parsed inline in this loop. The per-sport results
        # are identical (`tests/test_accuracy_summary_single_pass.py`).
        sports = sorted(GRADED_OUTCOME_GRADERS.keys())
        try:
            computed = build_accuracy_summaries(sports)
        except Exception as exc:
            # The READ failed, so no sport has a summary. Recorded against every
            # sport, which is what eight failing per-sport calls used to write.
            computed = {sport: {"error": f"{type(exc).__name__}: {exc}"} for sport in sports}
        for sport in sports:
            summary = computed.get(sport) or {}
            if "error" in summary:
                # One sport's failure must not cost the other seven their
                # summary -- `build_accuracy_summaries` isolates each sport's
                # computation; this keeps its error in the artifact.
                summaries[sport] = summary
                continue
            summaries[sport] = _bounded_accuracy_summary(summary)
            # ITS OWN COST, EMITTED. This is what makes arming it a decision
            # rather than a hope: the first real run reports the size of the
            # set it reduced and how long it took, against the settlement
            # pass's known ~40MB / 71s.
            print(
                f"[accuracy_summary] SPORT_SCORED sport={sport} "
                f"sample_size={summary.get('sample_size')} "
                f"settled={summary.get('settled_count')}",
                flush=True,
            )
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"

    # `#626`(h) FOLLOW-ON: persist the PROJECTED ledger, so it can leave this
    # box at all. The raw chunks are 95-332 MB/day against a 12 MiB publish
    # ceiling and this service serves no HTTP, so the projected copy is the
    # ONLY form of the ledger that can reach web -- and therefore the only way
    # the summary can ever be computed off a 4 GB worker that is also running
    # board builds and sims.
    #
    # Placed here ON PURPOSE, on three counts. It rides the once-per-day
    # autorun rather than adding a loop ("worker periodic work is never free"
    # -- `#241` cost a production restart loop). It runs AFTER the summaries,
    # so the artifact that was just computed is never at risk. And its own
    # `try` keeps a mirror failure from marking the SUMMARY run errored: these
    # are different products and conflating them would hide a good summary
    # behind a bad mirror.
    #
    # Bounded to `DEFAULT_MAX_CHUNKS_PER_RUN` newest-first, so the first pass
    # does not stream the whole ~8 GB history inside a job that already takes
    # ~669 s. It converges over a few days; the steady state is one chunk.
    projection_stats = {}
    try:
        from syndicate.features.shared.evaluation_ledger_projection import project_ledger_chunks

        projection_stats = project_ledger_chunks() or {}
    except Exception as exc:
        projection_stats = {"error": f"{type(exc).__name__}: {exc}"}
        print(
            f"[ledger_projection] AUTORUN_FAILED error={type(exc).__name__}: {exc}",
            flush=True,
        )

    elapsed = round(time.time() - started_at, 3)
    print(
        f"[accuracy_summary] AUTORUN_DONE sports={len(summaries)} "
        f"elapsed_s={elapsed} error={error_text or 'none'}",
        flush=True,
    )
    _refresh_state_store()["write_json_file"](
        status_path,
        {
            "epoch": time.time(),
            "state": "error" if error_text else "ok",
            "elapsed_seconds": elapsed,
            "error": error_text,
            "sports": summaries,
            # PUBLISHED, not just logged. The 2026-09-04 truncation was
            # discoverable only off this worker's stdout, and stdout is the one
            # surface nobody can read from web.
            "ledger_projection": projection_stats,
        },
    )
    return True


def _ledger_projection_interval_seconds() -> int:
    """Seconds between projected-ledger mirror passes. **0 or absent = OFF.**

    Absent means OFF here, and that is the conservative direction rather than
    the permissive one: this is NEW PERIODIC WORK on a 4 GB worker that also
    runs board builds, MLB sims and odds refreshes, and `#241` turned exactly
    that into a production restart loop. Nothing runs until someone sets this.

    The mirror ALSO runs from the once-daily accuracy autorun, and the two
    compose safely because the producer is incremental -- whichever fires first
    writes the chunk, and the other finds it fresh and does nothing. This knob
    exists because the daily gate is `last_run_date < today`, so on the day the
    producer ships there is no way to exercise it at all.
    """
    raw = str(os.environ.get("SYNDICATE_LEDGER_PROJECTION_INTERVAL_SECONDS") or "").strip()
    if not raw:
        return 0
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


def _ledger_projection_status_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "ledger_projection_status.json"


def _launch_autorun_ledger_projection() -> bool:
    """Refresh the projected ledger mirror on its own cadence.

    Returns True when it did work, so the tick chain treats it like every other
    autorun and does not also fire a later one in the same tick.
    """
    interval = _ledger_projection_interval_seconds()
    if interval <= 0:
        return False

    status_path = _ledger_projection_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    now_epoch = time.time()
    # `last_epoch <= 0` runs IMMEDIATELY: a freshly armed worker should produce
    # the mirror on its first tick rather than waiting a full interval for a
    # job whose whole point is that it has never run.
    if last_epoch > 0 and (now_epoch - last_epoch) < interval:
        return False

    # `#256`: CLAIM THE RUN BEFORE DOING THE WORK. The status is written with
    # the epoch FIRST, so a process that dies mid-pass has still advanced the
    # clock and the next boot waits an interval instead of hot-looping on a
    # pass that kills it. That defect turned an expensive job into an
    # eleven-hour outage once already.
    _refresh_state_store()["write_json_file"](
        status_path, {"epoch": now_epoch, "state": "started", "interval_seconds": interval}
    )

    started_at = time.time()
    stats: dict[str, Any] = {}
    error_text = None
    try:
        from syndicate.features.shared.evaluation_ledger_projection import project_ledger_chunks

        stats = project_ledger_chunks() or {}
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"
        print(f"[ledger_projection] AUTORUN_FAILED error={error_text}", flush=True)

    elapsed = round(time.time() - started_at, 3)
    _refresh_state_store()["write_json_file"](
        status_path,
        {
            "epoch": now_epoch,
            "state": "error" if error_text else "ok",
            "elapsed_seconds": elapsed,
            "error": error_text,
            "interval_seconds": interval,
            "stats": stats,
        },
    )
    print(
        f"[ledger_projection] AUTORUN_DONE elapsed_s={elapsed} "
        f"written={stats.get('chunks_written')} published={stats.get('published')} "
        f"error={error_text or 'none'}",
        flush=True,
    )
    return True


def _launch_autorun_evaluation_settlement(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    _report_evaluation_ledger_index_size()
    if not _evaluation_settlement_auto_refresh_enabled():
        return False

    status_path = _evaluation_settlement_autorun_status_path()
    last_status = _refresh_state_store()["read_json_file"](status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if not _evaluation_settlement_should_run_now(now_epoch=time.time(), last_epoch=last_epoch):
        return False

    # #256: CLAIM THE RUN BEFORE DOING THE WORK.
    #
    # This is the defect that turned an expensive pass into an eleven-hour
    # outage. The status file below was written only at the END, and
    # _evaluation_settlement_should_run_now is "self-catching-up by
    # construction" (its own docstring) -- so if the process died mid-run, the
    # epoch never advanced and the next boot ran it again. Measured on
    # refresh-worker 2026-08-07: 110 OOM kills over eleven hours at ~4 minute
    # intervals, which is one boot-to-kill cycle, repeating forever:
    #
    #     boot -> settlement fires (last run never completed)
    #          -> 21 date chunks read whole and accumulated (see below)
    #          -> OOM
    #          -> status never written
    #          -> boot -> settlement fires ...
    #
    # Every mitigation shipped that night missed it because they all guarded
    # the BOARD path: #249/#250's circuit breakers sit in _build_candidate_pool,
    # #251/#252 are board-build fixes, and #254 streamed seven readers in
    # intelligence_evaluation.py -- a file settlement does not call. The board
    # was already being refused correctly (candidate_count=0, MEMORY_GUARD_ABORT
    # at 3588MB); it was being refused on memory settlement had already spent.
    #
    # Claiming first makes a crash cost ONE run, not every run forever. The
    # trade is deliberate and it is the right way round: a genuine transient
    # failure now waits for the next window instead of retrying, and the
    # summary/error fields are still filled in by the final write below. An
    # autorun that cannot make progress is a bad day; an autorun that kills its
    # host and then retries is an outage.
    #
    # Deliberately NOT a short backoff-and-retry, which was the other proposal.
    # A backoff still retries, and if the run is fatal the result is the same
    # crash loop with a longer period -- slower, harder to spot, and it would
    # have taken far more than eleven hours to notice. "Claimed today, so not
    # again today" cannot loop by construction. The cost of being wrong is one
    # missed settlement day, which the loud log below makes visible.
    if str((last_status or {}).get("state") or "") == "started":
        # The previous run claimed and never finished -- i.e. the process died
        # inside it. This is the ONLY signal that the crash happened at all,
        # because a killed process writes no traceback and no completion.
        print(
            "[evaluation_settlement] PREVIOUS_RUN_NEVER_COMPLETED "
            f"claimed_epoch={last_epoch} -- the worker died inside settlement. "
            "Not retrying today (see #256); investigate before re-enabling.",
            flush=True,
        )
    _refresh_state_store()["write_json_file"](
        status_path,
        {
            "epoch": time.time(),
            "state": "started",
            "note": "#256: claimed before the work; the final write replaces this with results",
        },
    )

    from syndicate.features.shared.evaluation_settlement import settle_ledger_for_dates

    today_date = central_today_iso()
    lookback_days = _evaluation_settlement_lookback_days()
    settlement_sports = _evaluation_settlement_sports()
    # Oldest first, so a backfill settles in chronological order and the
    # status summary reads naturally.
    target_dates = tuple(
        (date.fromisoformat(today_date) - timedelta(days=offset)).isoformat()
        for offset in range(lookback_days - 1, -1, -1)
    )
    summaries: dict[str, Any] = {}
    error_text: str | None = None
    try:
        # Every sport with a registered grader (graded_outcomes.py), not the
        # old hardcoded ["mlb", "wnba"] -- that list predates Stage 1 of the
        # learning-loop plan, which is precisely what gave nba/nhl/nfl their
        # own graders. A sport whose grader is still a documented []-stub
        # (soccer/ncaab/ncaaf) costs one cheap no-op pass here and settles
        # for real the moment its grader lands, with no autorun change.
        result = settle_ledger_for_dates(list(target_dates), sports=list(settlement_sports))
        summaries = result.get("totals") or {}
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"

    # #216: carry those outcomes across to the PORTFOLIO ledger. There are two
    # ledgers and /portfolio reads only data/prediction_ledger.json -- the
    # evaluation ledger settled just above is, in this repo's own words, "a
    # separate evaluation ledger the Portfolio page never reads". Both autoruns
    # were enabled and production still showed settled_count 0 on five tracked
    # bets, one of them a 4-leg parlay that reconciliation structurally cannot
    # settle because it has no single market to match on.
    #
    # Runs here rather than in the reconciliation autorun so it sees the records
    # settle_ledger_for_dates just wrote, instead of last cycle's.
    bridge_summary: dict[str, Any] = {}
    try:
        from syndicate.features.shared.evaluation_settlement import _read_ledger_records_for_date
        from syndicate.features.shared.intelligence_evaluation import DEFAULT_LEDGER_PATH
        from syndicate.features.shared.ledger_bridge import bridge_settled_results

        # #256: bridge ONE DATE AT A TIME.
        #
        # This accumulated every record from all 21 lookback dates into a single
        # list and held them simultaneously. Production ledger chunks measured
        # 367,229,260 and 480,112,146 bytes on 2026-08-07, and the reader
        # underneath (_read_chunk_records) has no size ceiling at all -- so this
        # loop was the single largest allocation on a 4GiB worker, and it ran
        # before anything else could be blamed for the floor.
        #
        # bridge_settled_results is per-record, so a date at a time is
        # equivalent: the only thing lost is a cross-date view it never took.
        # Peak is now one date instead of twenty-one.
        bridge_totals: dict[str, int] = {}
        bridged_dates = 0
        for target_date in target_dates:
            date_records = _read_ledger_records_for_date(DEFAULT_LEDGER_PATH, target_date) or []
            if not date_records:
                continue
            date_summary = bridge_settled_results(evaluation_records=date_records) or {}
            bridged_dates += 1
            for key, value in date_summary.items():
                if isinstance(value, bool):
                    continue
                if isinstance(value, (int, float)):
                    bridge_totals[key] = bridge_totals.get(key, 0) + int(value)
                elif isinstance(value, Mapping):
                    # `#505`: MERGE ONE LEVEL DEEP. The bridge now reports
                    # `skip_reasons` and `index_sizes` as nested counters, and
                    # the flat isinstance check above dropped them on the floor
                    # -- the breakdown would have been computed on every run and
                    # reached no log, which is the silent-no-op shape this repo
                    # keeps getting bitten by. Bounded to one level on purpose:
                    # these are counter dicts, not arbitrary payloads.
                    bucket = bridge_totals.setdefault(key, {})
                    if isinstance(bucket, dict):
                        for inner_key, inner_value in value.items():
                            if isinstance(inner_value, bool) or not isinstance(inner_value, (int, float)):
                                continue
                            bucket[inner_key] = bucket.get(inner_key, 0) + int(inner_value)
            del date_records
        bridge_summary = {**bridge_totals, "dates_bridged": bridged_dates}
        # Raised 400 -> 1200: the per-reason breakdown roughly triples this
        # line, and a truncated JSON summary is worse than a long one -- it
        # reads as valid and silently loses the counters that say WHY.
        print(f"[ledger_bridge] {json.dumps(bridge_summary, default=str)[:1200]}", flush=True)
    except Exception as exc:  # noqa: BLE001
        bridge_summary = {"error": f"{type(exc).__name__}: {exc}"}
        print(f"[ledger_bridge] FAILED {bridge_summary['error']}", flush=True)

    # Reported live 2026-08-05: total_recommendation_records dropped from a
    # real 194 (19:41Z) to 0 (15:17Z, ~19.5h later) across the SAME date
    # window, with no code change to the counting/reading path in between.
    # This status file is the ONLY cross-service visibility into
    # refresh-worker's local ledger disk -- the web service that serves
    # /api/ops/evaluation-settlement/status cannot see this filesystem at
    # all (refresh-worker runs no HTTP server), so a bare summary of "0"
    # cannot be told apart from "the chunk files are genuinely gone" without
    # this. Read directly, independent of settle_ledger_for_dates' own
    # counting, so a bug in ITS counting would not also hide from this.
    chunk_diagnostics: dict[str, Any] = {}
    try:
        from syndicate.features.shared.intelligence_evaluation import DEFAULT_LEDGER_PATH
        from syndicate.features.shared.intelligence_evaluation import _count_jsonl_records
        from syndicate.features.shared.intelligence_evaluation import _ledger_chunk_path

        # Reported live 2026-08-05: after fixing DEFAULT_LEDGER_PATH to use
        # reports_root() (ac068787), the chunk file this SAME process wrote
        # still resolved under /opt/render/project/src/... (the ephemeral
        # checkout) rather than /opt/render/project/data/... (the mounted
        # disk SYNDICATE_REPORTS_ROOT points at, confirmed set correctly via
        # the Render env-vars API). reports_root() was verified correct in
        # isolation with the same env var simulated locally. So something
        # about THIS process disagrees with that isolated test -- report
        # exactly what it sees, not what it should see.
        chunk_diagnostics["_env_as_seen_by_process"] = {
            "SYNDICATE_REPORTS_ROOT": os.environ.get("SYNDICATE_REPORTS_ROOT"),
            "SYNDICATE_STATE_ROOT": os.environ.get("SYNDICATE_STATE_ROOT"),
            "SYNDICATE_HOSTED": service_marker("SYNDICATE_HOSTED"),
        }
        chunk_diagnostics["_default_ledger_path_as_imported"] = str(DEFAULT_LEDGER_PATH)

        for chunk_date in target_dates:
            chunk_path = _ledger_chunk_path(DEFAULT_LEDGER_PATH, chunk_date)
            if not chunk_path.exists():
                chunk_diagnostics[chunk_date] = {"exists": False}
                continue
            try:
                stat = chunk_path.stat()
                # #256: streamed. This was
                #   sum(1 for line in chunk_path.read_text(...).splitlines() if line.strip())
                # inside a loop over all 21 lookback dates -- re-reading every
                # 367-480MB chunk whole, a second time, purely to report a line
                # count in a DIAGNOSTIC. Same defect #75 fixed in
                # odds_lifecycle and #254 fixed in intelligence_evaluation;
                # this is the third file it lived in.
                line_count = _count_jsonl_records(chunk_path)
            except Exception as exc:
                chunk_diagnostics[chunk_date] = {"exists": True, "error": f"{type(exc).__name__}: {exc}"}
                continue
            chunk_diagnostics[chunk_date] = {"exists": True, "size_bytes": stat.st_size, "line_count": line_count, "path": str(chunk_path)}
    except Exception as exc:
        chunk_diagnostics["_error"] = f"{type(exc).__name__}: {exc}"

    _refresh_state_store()["write_json_file"](
        status_path,
        {
            "epoch": time.time(),
            # #256: pairs with the "started" claim written before the work. A
            # status file left at "started" means the process died inside
            # settlement -- the only durable evidence of that, since a SIGKILL
            # writes no traceback.
            "state": "completed",
            "dates": list(target_dates),
            "sports": list(settlement_sports),
            "summary": summaries,
            "error": error_text,
            "chunk_diagnostics": chunk_diagnostics,
            # The only cross-service visibility into whether the portfolio
            # ledger actually received these outcomes -- refresh-worker serves
            # no HTTP, so without this "the bridge ran and matched nothing" and
            # "the bridge never ran" look identical from the web service.
            "ledger_bridge": bridge_summary,
        },
    )

    if error_text:
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-run evaluation-ledger settlement: {error_text}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-ran evaluation-ledger settlement for {', '.join(target_dates)}: {summaries}.",
        ran_job=True,
        run_exit_code=0,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        refresh_cycle=refresh_cycle,
    )
    return True


def _pid_is_running(pid: int | None) -> bool:
    if not isinstance(pid, int):
        return False
    # Not `os.kill(pid, 0)`: on Windows signal 0 is CTRL_C_EVENT (#692).
    return pid_is_alive(pid, unknown=False)


def _parse_utc_timestamp(value: str | None) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(candidate)
    except Exception:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _latest_manifest_payload(latest_manifest_path: Path) -> dict[str, Any]:
    payload = _refresh_state_store()["read_json_file"](latest_manifest_path) or {}
    return payload if isinstance(payload, dict) else {}


def _artifact_path_text(payload: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and str(value).strip():
            return str(value).strip()
    return ""


def _job_status_path_from_manifest(payload: dict[str, Any]) -> Path | None:
    run_summary_path_text = _artifact_path_text(payload, "runSummaryPath")
    if not run_summary_path_text:
        external_runner = payload.get("externalRunner") if isinstance(payload.get("externalRunner"), dict) else {}
        if isinstance(external_runner, dict):
            run_summary_path_text = _artifact_path_text(external_runner, "runSummaryPath")
    if not run_summary_path_text:
        return None
    return Path(run_summary_path_text).parent / "refresh_job_status.json"


def _odds_refresh_path_from_manifest(payload: dict[str, Any]) -> Path | None:
    odds_refresh_path_text = _artifact_path_text(payload, "oddsRefreshPath", "stdoutPath")
    if not odds_refresh_path_text:
        external_runner = payload.get("externalRunner") if isinstance(payload.get("externalRunner"), dict) else {}
        if isinstance(external_runner, dict):
            odds_refresh_path_text = _artifact_path_text(external_runner, "stdoutPath")
    if not odds_refresh_path_text:
        return None
    return Path(odds_refresh_path_text)


def _current_active_job_count(latest_manifest_path: Path) -> int:
    payload = _latest_manifest_payload(latest_manifest_path)
    state = str(payload.get("state") or "").strip().lower()
    if state not in {"claimed", "launched", "running"}:
        return 0
    pid = payload.get("launchPid")
    if isinstance(pid, int) and _pid_is_running(pid):
        return 1
    pid = payload.get("pid")
    if isinstance(pid, int) and _pid_is_running(pid):
        return 1
    return 0


# #311. Count `run_refresh_odds_job.py`, because it is the ONE process both
# launch paths have in common, exactly once per running job:
#
#   queued-contract path   _spawn_pending_job -> run_queued_refresh_job.py
#                          -> run_refresh_odds_job.py        <- counted here
#   autorun path           launch_refresh_run(launch_mode="web_process")
#                          -> run_refresh_odds_job.py        <- counted here
#
# CORRECTED 2026-08-10 after the first deploy. This was
# `run_queued_refresh_job.py`, which only the queued path uses, so it read 0
# during every autorun-launched job. Measured on refresh-worker, 1.5h window:
#
#   run_queued_refresh_job.py    0 samples >0
#   run_refresh_odds_job.py     33 samples >0  (max concurrent 1)
#
# Two consequences, and the second is the one that mattered:
#   - the cap fell back to the manifest for the COMMON case, leaving the hole
#     this item exists to close still open on the autorun path;
#   - `JOB_COUNT_DISAGREEMENT` fired on every ordinary autorun job
#     (`manifest=1 processes=0`), so a marker documented as "the wedged-manifest
#     signature" was in fact mostly noise. A signal that cries wolf during
#     normal operation is worse than no signal, because it is indistinguishable
#     from the real thing at the moment you need it.
#
# NOT `refresh_odds_sources.py`: `run_refresh_odds_job.py` carries it as a
# trailing argument, so that string matches twice per job.
_JOB_PROCESS_MARKER = "run_refresh_odds_job.py"


def _job_belongs_elsewhere(entry: Path, own_service: str) -> bool:
    """True only when the job's environ positively names a DIFFERENT service.

    Unreadable, or no service name on either side, is False: count it. The name is
    `SYNDICATE_SERVICE_NAME` (`service_identity`), which the fleet launcher sets on
    every role and every job inherits.
    """
    if not own_service:
        return False
    try:
        blob = (entry / "environ").read_bytes()
    except (OSError, PermissionError):
        return False
    from syndicate.features.shared.service_identity import environ_markers

    service = str(service_marker("SYNDICATE_SERVICE_NAME", env=environ_markers(blob)) or "").strip()
    return bool(service) and service != own_service


def _running_job_process_count(proc_root: Path | None = None) -> int | None:
    """Live refresh-job processes, or None when that cannot be determined.

    Counts `run_refresh_odds_job.py` -- see `_JOB_PROCESS_MARKER` for why that
    specific process and not the one this originally counted.

    WHY THIS EXISTS RATHER THAN REUSING `_current_active_job_count`. That
    function reads the manifest, and the manifest is the thing that lies. It
    returns 0 whenever the state is `running` with no live pid -- which is
    EXACTLY the condition `_has_pending_external_contract` requires in order to
    re-claim. The two predicates are mutually exclusive by construction, so the
    manifest-derived cap reads zero precisely when the runaway it is supposed to
    bound is running. On 2026-08-08 that let the process count reach 79.

    None means "could not enumerate", and callers MUST NOT treat that as zero.

    ONLY THIS WORKER'S JOBS (lane `refresh-worker-soccer-loop-silent`, 2026-10-03).
    The walk covered all of `/proc`. On Render that was one container, so "every
    job process" meant this service's. On the one-host local fleet it also counts
    LIVE-ODDS-WORKER's odds jobs, and refresh-worker's cap is 1. Measured
    16:15-17:26Z: 17 of 18 ticks were `JOB_CAP_THROTTLED`, and 6 ownership samples
    found 0 refresh-worker jobs among the counted ones. Every autorun below the
    throttle starved; soccer got 0 of 18 ticks. An orphan counted too: a job
    launched seconds before live-odds-worker's 6-hourly exit was reparented to
    `/init` and kept counting for 27+ min.

    A job inherits its role's environment, and that survives reparenting. So a
    job whose `SYNDICATE_SERVICE_NAME` names ANOTHER service is not ours. A job
    whose environ cannot be read, or that carries no name, still counts: unknown
    must not read low, because low is the direction that spawns. With no name of
    our own (a bare local run) nothing is filtered, which is the old behaviour.
    """
    own_service = str(service_marker("SYNDICATE_SERVICE_NAME") or "").strip()
    try:
        proc_root = Path("/proc") if proc_root is None else Path(proc_root)
        if proc_root.is_dir():
            count = 0
            enumerated = 0
            for entry in proc_root.iterdir():
                if not entry.name.isdigit():
                    continue
                try:
                    cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
                except (OSError, PermissionError):
                    # A pid that exited mid-walk is normal and not a failure to
                    # enumerate; keep going.
                    continue
                enumerated += 1
                if _JOB_PROCESS_MARKER in cmdline and not _job_belongs_elsewhere(entry, own_service):
                    count += 1
            if enumerated:
                return count
            return None
    except Exception:
        pass
    try:
        import psutil  # type: ignore

        count = 0
        for process in psutil.process_iter(attrs=["cmdline"]):
            try:
                parts = process.info.get("cmdline") or []
            except Exception:
                continue
            if not any(_JOB_PROCESS_MARKER in str(part) for part in parts):
                continue
            try:
                service = str(service_marker("SYNDICATE_SERVICE_NAME", env=process.environ() or {}) or "").strip()
            except Exception:
                service = ""
            if own_service and service and service != own_service:
                continue
            count += 1
        return count
    except Exception:
        return None


def _cap_exempt_autoruns() -> tuple:
    """Autoruns that may launch while the odds-job cap is full, in chain order.

    Lane `refresh-worker-odds-job-slot`, measured 2026-10-13: the cap counts the
    worker's live `run_refresh_odds_job.py` trees -- including ones a previous
    worker incarnation left running (16:56Z: 3, started 16:04 / 16:41 / 16:46Z,
    one alive 65 min) -- and at cap the WHOLE chain was skipped, so the daily
    settlement and the 10:00Z NFL pbp fetch waited for an odds-free tick.
    Every entry here is self-rate-limited by its own marker / daily gate and
    starts no odds job: settlement and ledger projection run in this process
    (settlement's window peaked at 3.6 GB of 6.1 GB on 10-13; odds trees are
    ~200-250 MB each), the NFL / NCAAF fetchers are small subprocesses.
    NOT here: reconciliation and the accuracy summary (in-process, cost not yet
    measured), the NFL fantasy artifact, and the mlb / weekly / soccer /
    projection refreshes, which start refresh jobs of their own.
    """
    return (
        _launch_autorun_evaluation_settlement,
        _launch_autorun_ledger_projection,
        _launch_autorun_nfl_pbp_fetch,
        _launch_autorun_nfl_injuries_fetch,
        _launch_autorun_nfl_roster_snapshot,
        _launch_autorun_nfl_depth_chart_snapshot,
        _launch_autorun_nfl_news_capture,
        _launch_autorun_nfl_game_injuries_fetch,
        _launch_autorun_ncaaf_player_stats,
    )


def _launch_cap_exempt_autorun(*, latest_manifest_path: Path, worker_status_path: Path, refresh_cycle: dict) -> str | None:
    """Launch the first DUE cap-exempt autorun (one per tick, like the chain); its name, or None."""
    for fn in _cap_exempt_autoruns():
        try:
            if fn is _launch_autorun_ledger_projection:
                launched = fn()
            else:
                launched = fn(latest_manifest_path=latest_manifest_path, worker_status_path=worker_status_path, refresh_cycle=refresh_cycle)
        except Exception as exc:  # noqa: BLE001 -- one autorun failing must not stop the loop
            print(f"[refresh_worker] CAP_EXEMPT_AUTORUN_FAILED fn={fn.__name__} error={type(exc).__name__}: {exc}", flush=True)
            continue
        if launched:
            print(f"[refresh_worker] CAP_EXEMPT_AUTORUN launched={fn.__name__}", flush=True)
            return fn.__name__
    return None


def _resolve_active_job_count(latest_manifest_path: Path) -> tuple[int, str]:
    """How many refresh jobs are running, and which instrument said so.

    Takes the MAXIMUM of the process count and the manifest count rather than
    replacing one with the other: they fail in opposite directions. The
    manifest misses a job whose pid it never recorded; process enumeration
    misses a job that has been claimed but has not spawned yet. Either alone
    reads low, and reading low is the direction that spawns.
    """
    manifest_jobs = _current_active_job_count(latest_manifest_path)
    process_jobs = _running_job_process_count()
    if process_jobs is None:
        # UNKNOWN MUST NOT MEAN ZERO. Treating an un-enumerable container as
        # "no jobs running" hands the permissive branch to exactly the case we
        # cannot see, which is how the cap failed in the first place. Report
        # the manifest count but label the source, so a reader can tell a
        # verified zero from an unverifiable one.
        return manifest_jobs, "manifest_only_process_enum_unavailable"
    if process_jobs != manifest_jobs:
        # Worth a line: a persistent disagreement here IS the wedged-manifest
        # signature, and it was previously invisible.
        print(
            f"[refresh_worker] JOB_COUNT_DISAGREEMENT manifest={manifest_jobs} processes={process_jobs} "
            f"using={max(manifest_jobs, process_jobs)}",
            flush=True,
        )
    return max(manifest_jobs, process_jobs), "process_and_manifest"


def _recover_stuck_claim(latest_manifest_path: Path, *, timeout_minutes: int) -> bool:
    payload = _latest_manifest_payload(latest_manifest_path)
    if str(payload.get("state") or "").strip().lower() != "claimed":
        return False
    if _current_active_job_count(latest_manifest_path) > 0:
        return False
    claimed_at = _parse_utc_timestamp(str(payload.get("workerClaimedAt") or "") or str(payload.get("runnerClaimedAt") or "") or str(payload.get("claimedAt") or ""))
    if claimed_at is None:
        return False
    age_minutes = max(0, int((datetime.utcnow() - claimed_at).total_seconds() // 60))
    if age_minutes < int(timeout_minutes):
        return False
    payload["state"] = "pending_external"
    payload["workerRecoveredAt"] = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    payload["workerRecoveryReason"] = f"stuck_claim_timeout_{timeout_minutes}m"
    for key in ("workerClaimedAt", "workerKind", "launchPid"):
        payload.pop(key, None)
    _refresh_state_store()["write_json_file"](latest_manifest_path, payload)
    return True


def _recover_dead_active_contract(latest_manifest_path: Path) -> bool:
    payload = _latest_manifest_payload(latest_manifest_path)
    state = str(payload.get("state") or "").strip().lower()
    if state not in {"launched", "running"}:
        return False

    launch_pid_raw = payload.get("launchPid")
    pid_raw = payload.get("pid")
    launch_pid = int(launch_pid_raw) if isinstance(launch_pid_raw, int) else None
    pid = int(pid_raw) if isinstance(pid_raw, int) else None

    if launch_pid is not None and _pid_is_running(launch_pid):
        return False
    if pid is not None and _pid_is_running(pid):
        return False
    if launch_pid is None and pid is None:
        return False

    job_status_path = _job_status_path_from_manifest(payload)
    job_status = _refresh_state_store()["read_json_file"](job_status_path) if job_status_path is not None else {}
    job_status = job_status if isinstance(job_status, dict) else {}
    job_status_state = str(job_status.get("state") or "").strip().lower()
    job_status_updated_at = _parse_utc_timestamp(str(job_status.get("updatedAt") or ""))
    if job_status_state == "running" and job_status_updated_at is not None:
        if (datetime.utcnow() - job_status_updated_at).total_seconds() < 120:
            return False
    if job_status_state in {"finished", "failed"}:
        return False

    odds_refresh_path = _odds_refresh_path_from_manifest(payload)
    if odds_refresh_path is not None:
        odds_refresh_payload = _refresh_state_store()["read_json_file"](odds_refresh_path)
        if isinstance(odds_refresh_payload, dict):
            return False

    run_summary_path_text = _artifact_path_text(payload, "runSummaryPath")
    if not run_summary_path_text:
        external_runner = payload.get("externalRunner") if isinstance(payload.get("externalRunner"), dict) else {}
        if isinstance(external_runner, dict):
            run_summary_path_text = _artifact_path_text(external_runner, "runSummaryPath")
    if run_summary_path_text:
        run_summary = _refresh_state_store()["read_json_file"](Path(run_summary_path_text)) or {}
        if isinstance(run_summary, dict):
            run_summary_state = str(run_summary.get("state") or "").strip().lower()
            if run_summary_state in {"finished", "failed"} or run_summary.get("finishedAt"):
                return False

    payload["state"] = "failed"
    payload["workerRecoveredAt"] = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    payload["workerRecoveryReason"] = "dead_refresh_process"
    for key in ("launchPid", "pid", "workerClaimedAt", "workerKind"):
        payload.pop(key, None)
    _refresh_state_store()["write_json_file"](latest_manifest_path, payload)
    return True


def _has_pending_external_contract(latest_manifest_path: Path) -> bool:
    payload = _refresh_state_store()["read_json_file"](latest_manifest_path) or {}
    state = str(payload.get("state") or "").strip().lower()
    if state == "pending_external":
        return isinstance(payload.get("externalRunner"), dict)
    if state != "running":
        return False
    if isinstance(payload.get("pid"), int) and int(payload.get("pid") or 0) > 0:
        return False
    contract = payload.get("externalRunner") if isinstance(payload.get("externalRunner"), dict) else {}
    if str(contract.get("queue_state") or "").strip().lower() != "queued":
        return False
    return bool(str(contract.get("command") or "").strip()) or bool(str(contract.get("runStamp") or "").strip())


def _build_runner_command(latest_manifest_path: Path) -> list[str]:
    payload = _refresh_state_store()["read_json_file"](latest_manifest_path) or {}
    run_stamp = str(payload.get("runStamp") or "").strip()
    return [
        sys.executable,
        str(REPO_ROOT / "scripts" / "run_queued_refresh_job.py"),
        "--latest-manifest",
        str(latest_manifest_path),
        *(["--run-stamp", run_stamp] if run_stamp else []),
    ]


def _write_worker_status(
    *,
    worker_status_path: Path,
    latest_manifest_path: Path,
    state: str,
    detail: str,
    ran_job: bool = False,
    run_exit_code: int | None = None,
    latest_manifest_state: str | None = None,
    launch_pid: int | None = None,
    refresh_cycle: dict[str, int] | None = None,
) -> None:
    _refresh_state_store()["write_json_file"](
        worker_status_path,
        {
            "state": state,
            "detail": detail,
            "latestManifestPath": str(latest_manifest_path),
            "ranJob": bool(ran_job),
            "runExitCode": int(run_exit_code) if run_exit_code is not None else None,
            "latestManifestState": latest_manifest_state,
            "launchPid": int(launch_pid) if launch_pid is not None else None,
            "refreshCycle": refresh_cycle or {"claimed_count": 0, "reclaimed_count": 0, "skipped_due_to_cap": 0},
            "updatedAt": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        },
    )


DRAIN_GATES_JOB_LAUNCH_ENV = "SYNDICATE_DRAIN_GATES_JOB_LAUNCH"


def _drain_gates_job_launch() -> bool:
    """Whether a deploy drain also stops the job-launch chain (absent = off)."""
    return str(os.environ.get(DRAIN_GATES_JOB_LAUNCH_ENV) or "").strip().lower() in {"1", "true", "on", "yes"}


def _spawn_pending_job(latest_manifest_path: Path) -> subprocess.Popen[Any]:
    command = _build_runner_command(latest_manifest_path)
    popen_kwargs: dict[str, Any] = {
        "cwd": str(REPO_ROOT),
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["start_new_session"] = True
    return subprocess.Popen(command, **popen_kwargs)


def _mark_claimed_external_contract(latest_manifest_path: Path) -> None:
    latest_manifest = _refresh_state_store()["read_json_file"](latest_manifest_path) or {}
    if not latest_manifest:
        return
    claimed_at = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    latest_manifest["state"] = "claimed"
    latest_manifest["workerClaimedAt"] = claimed_at
    latest_manifest["workerKind"] = "refresh_worker"
    _refresh_state_store()["write_json_file"](latest_manifest_path, latest_manifest)


def _mark_throttled_worker_status(*, worker_status_path: Path, latest_manifest_path: Path, active_jobs: int, max_active_jobs: int) -> None:
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="throttled",
        detail=f"Active refresh jobs {active_jobs} reached the configured limit {max_active_jobs}.",
        ran_job=False,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        refresh_cycle={"claimed_count": 0, "reclaimed_count": 0, "skipped_due_to_cap": 1},
    )


_SEASON_PROJECTION_SPORTS: tuple[str, ...] = ("nfl", "ncaaf")


def _season_projection_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("SEASON_PROJECTION_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _season_projection_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SEASON_PROJECTION_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 86400)
    except ValueError:
        value = 86400
    return max(1, value)


def _season_projection_relaunch_cooldown_seconds() -> int:
    """Minimum gap between launches for the SAME target when the artifact is
    stale. Absent env var = 3600.

    A SEPARATE, SHORTER NUMBER THAN THE REFRESH INTERVAL, DELIBERATELY.
    Reusing the 86400 cadence as the cooldown would mean one transient upstream
    failure parks the sport for a day; an hour recovers from a blip while
    turning a hot loop into ~1 launch/hour.

    NOT IN `render.yaml`, ON PURPOSE. Pushing that file fires `blueprint_sync`,
    which rewrites the WHOLE env block on all three services regardless of
    `autoDeploy = no` (CLAUDE.md). This key's behaviour must therefore be
    correct with the variable ABSENT, which is what the `or 3600` gives it --
    "absent != off" is the trap that rule exists for.
    """
    raw_value = str(os.environ.get("SEASON_PROJECTION_RELAUNCH_COOLDOWN_SECONDS") or "").strip()
    try:
        value = int(raw_value or 3600)
    except ValueError:
        value = 3600
    return max(1, value)


def _season_projection_target_week(sport: str, season: int) -> int | None:
    if sport == "nfl":
        from syndicate.features.nfl.sources import nfl_target_week

        return nfl_target_week(season)
    if sport == "ncaaf":
        from syndicate.features.ncaaf.sources import ncaaf_target_week

        return ncaaf_target_week(season)
    return None


def _season_projection_artifact_path(sport: str, season: int, week: int) -> Path:
    # `#389` follow-up: NFL resolves through nfl_artifact_output_root(), the SAME
    # function the generator writes with, so the guard and the writer cannot
    # diverge again. They did: measured 2026-08-12, the generator wrote to
    # /opt/render/project/src/data/nfl_source (the ephemeral repo checkout)
    # while this guard read /opt/render/project/data/nfl_source (the mounted
    # disk), so the artifact existed and was invisible here, and every deploy
    # discarded it.
    #
    # NCAAF still resolves locally -- its generator has not been audited and
    # guessing a second sport's layout from one sport's bug would be inventing
    # a fact. Left explicit rather than silently generalised.
    if sport == "nfl":
        from syndicate.features.nfl.sources import nfl_artifact_output_root
        
        return nfl_artifact_output_root() / f"smartsim2_projections_{season}_wk{week}.csv"
    data_root = _refresh_state_store()["data_root"]()
    return data_root / "ncaaf_source" / "data" / f"smartsim2_projections_{season}_wk{week}.csv"


def _season_projection_script_args(sport: str, season: int, week: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / f"generate_smartsim2_{sport}_projections.py"
    return [sys.executable, str(script_path), "--season", str(season), "--week", str(week)]


_SEASON_PROJECTION_MAX_RUNTIME_SECONDS = 45 * 60


def _season_projection_launch_state_path(sport: str) -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / f"season_projection_launch_{sport}.json"


# ---------------------------------------------------------------------------
# NFL play-by-play ingestion (`#441`).
#
# WHY THIS AUTORUN EXISTS. `generate_smartsim2_nfl_projections.py` derives every
# team rating from the nflverse pbp, and NOTHING in this repo wrote that file --
# ten scripts referenced it, all reads. Measured in production 2026-08-16 (the
# `a775e372` diagnostic): absent from all four candidate roots, mounted disk
# included, so the degenerate-run guard refused for 2.79 days while the
# staleness gate relaunched the generator ~107x/day against a once-daily
# interval. The load was the symptom; the missing input was the defect.
#
# DEFAULT OFF, like every sibling autorun. `NFL_PBP_FETCH_ENABLE_REFRESH_WORKER_
# AUTORUN=true` arms it.
#
# I SHIPPED THIS DEFAULT-ON FIRST AND THREE EXISTING TESTS CAUGHT IT. Reasoning
# was: `#441` is a live outage, and an off-by-default fix repeats the same-day
# mistake of deploying something inert because nothing set its flag. But
# `test_main_run_once_*` in `tests/test_refresh_worker.py` runs `main()` with
# `patch.dict(os.environ, ..., clear=True)` and asserts that a worker with
# nothing pending reports `state=idle / ranJob=False`. A default-on autorun in
# the dispatch chain fires in that cleared environment, writes
# `state=launched / ranJob=True`, and breaks a contract three tests encode.
# Verified against a clean-HEAD worktree: 3 passed there, 3 failed with the
# default-on version, so the regression was unambiguously mine.
#
# The house default is not arbitrary -- `--run-once` means "do one unit of work
# and exit", and callers rely on "nothing pending => idle". An autorun that
# arms itself changes that for every caller. The inert-ship risk is real and is
# handled the right way instead: set the env var as part of the deploy and
# VERIFY the launch line appears, rather than making absence mean armed.
#
# NO PERSISTED PID GUARD, deliberately -- see `#443`. The sibling guard blocks
# on a stale pid after a restart and `continue`s with NO log line, which stalled
# a sport's projections for up to 45 minutes per deploy and twice consumed this
# very investigation's verification window. A pile-up guard is still needed, so
# this uses a last-ATTEMPT marker recorded BEFORE the launch (the same rule as
# the pregame sweep markers): a crash costs one interval, never a storm, and
# there is no pid whose liveness can be misread. The fetch is idempotent and
# installs atomically, so two overlapping runs cannot corrupt the file.
# ---------------------------------------------------------------------------

# In-process, deliberately (same rule as `_ODDS_SWEEP_REPORTED`): a reboot
# re-stating why it is skipping is useful, and persisting diagnostic bookkeeping
# to the keyvalue store buys nothing.
_NFL_PBP_SKIP_LOG_AT: dict[str, float] = {}
_NFL_PBP_SKIP_LOG_INTERVAL_SECONDS = 60.0


def _nfl_pbp_fetch_enabled() -> bool:
    # Absent means OFF -- see the block comment above for why the first version
    # of this returned True and which three tests caught it.
    raw = str(os.environ.get("NFL_PBP_FETCH_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_pbp_fetch_interval_seconds() -> int:
    raw = str(os.environ.get("NFL_PBP_FETCH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 86400)
    except Exception:
        value = 86400
    return max(3600, value)


def _nfl_pbp_fetch_morning_hour_utc() -> int:
    raw = str(os.environ.get("NFL_PBP_FETCH_MORNING_HOUR_UTC") or "").strip()
    try:
        value = int(raw or 10)
    except ValueError:
        value = 10
    return max(0, min(23, value))


def _nfl_pbp_fetch_morning_due(*, now_epoch: float, last_attempt_epoch: float) -> bool:
    """True once per UTC day after the morning hour, if the last attempt predates it.

    Lane `nfl-mnf-settlement-lag`, measured 2026-10-13: the 24 h interval had
    drifted to ~03:30Z, which is DURING Sunday- and Monday-night games, so those
    games reached the fleet a full day late and settled a day late (nfl:2026-10-12
    left 1,609 picks pending in the 12:00Z settle). nflverse rebuilds pbp at
    04:30Z and 09:00Z daily in season (its `update_data.yaml` dispatch runs,
    each ~6 min). 10:00Z is after the 09:00Z build and before the settlement
    (7 AM CT = 12:00Z / 13:00Z). A morning fetch resets the interval, so the
    schedule converges to one fetch a day near 10:00Z instead of adding one.
    """
    if last_attempt_epoch <= 0.0:
        return False  # the interval branch already launches a first fetch
    now = datetime.fromtimestamp(now_epoch, tz=timezone.utc)
    boundary = now.replace(hour=_nfl_pbp_fetch_morning_hour_utc(), minute=0, second=0, microsecond=0)
    return now >= boundary and last_attempt_epoch < boundary.timestamp()


def _nfl_pbp_fetch_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_pbp_fetch.json"


def _nfl_pbp_fetch_script_args(season: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "fetch_nfl_pbp.py"
    return [sys.executable, str(script_path), "--season", str(season), "--json"]


_NFL_FANTASY_SKIP_LOG_AT: dict[str, float] = {}
_NFL_FANTASY_SKIP_LOG_INTERVAL_SECONDS = 60.0


def _nfl_fantasy_artifact_enabled() -> bool:
    # Absent means OFF, like every other autorun gate here. The flag is set on
    # the SERVICE, not in `render.yaml` -- a `render.yaml` push fires
    # `blueprint_sync`, which rewrites the whole env block of all three
    # services.
    raw = str(os.environ.get("NFL_FANTASY_ARTIFACT_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_fantasy_artifact_interval_seconds() -> int:
    # DAILY. The projection's fastest-moving input is the depth chart, which
    # nflverse republishes about once a day; play-by-play arrives weekly. A
    # shorter interval re-runs a ~725MB build for inputs that have not changed,
    # on a worker that also runs MLB sims.
    raw = str(os.environ.get("NFL_FANTASY_ARTIFACT_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 86400)
    except Exception:
        value = 86400
    return max(3600, value)


def _nfl_fantasy_artifact_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_fantasy_artifact.json"


def _nfl_fantasy_artifact_season() -> int:
    """The season the fantasy surface projects.

    NOT `date.today().year` alone. An NFL season is named for the year it
    STARTS, so from January to summer the calendar year names the season just
    FINISHED, and projecting it would rebuild a settled past. The surface's own
    default is the authority, imported rather than duplicated so the two cannot
    drift.
    """
    try:
        from syndicate.features.nfl.fantasy import DEFAULT_FANTASY_SEASON

        return int(DEFAULT_FANTASY_SEASON)
    except Exception:  # noqa: BLE001
        return football_season()


def _nfl_fantasy_artifact_script_args(season: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "build_nfl_fantasy_projection_artifact.py"
    return [
        sys.executable,
        str(script_path),
        "--season",
        str(season),
        "--weeks",
        "1-18",
        "--prepare",
        "--publish",
    ]


_NFL_NEWS_SKIP_LOG_AT: dict[str, float] = {}


def _nfl_news_capture_enabled() -> bool:
    raw = str(os.environ.get("NFL_NEWS_CAPTURE_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_news_capture_interval_seconds() -> int:
    # SIX-HOURLY, not daily, and the difference is the point. This job exists
    # to BUILD AN ARCHIVE, and the feed rolls: a headline published at 09:00
    # can be gone from a 60-item window by 21:00. A daily poll would quietly
    # lose most of what was written. The capture is append-only within the day,
    # so four polls cost four small merges and keep everything.
    raw = str(os.environ.get("NFL_NEWS_CAPTURE_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 21600)
    except Exception:
        value = 21600
    value = max(1800, value)
    # Lane `slate-starting-soon-phase`: see `_nfl_injuries_fetch_interval_seconds`.
    try:
        from syndicate.features.shared.slate_phase import starting_soon_poll_interval

        return starting_soon_poll_interval("nfl", value, env_key="NFL_NEWS_STARTING_SOON_INTERVAL_SECONDS")
    except Exception:
        return value


def _nfl_news_capture_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_news_capture.json"


def _launch_autorun_nfl_news_capture(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Archive the NFL news feed so the text layer can EVENTUALLY be graded.

    The injury half of the news layer was gradeable the day it was written,
    because nflverse archives the weekly report back to 2009. The TEXT half was
    not gradeable at all -- and that was never a property of the problem, only
    a consequence of nobody having stored it. This stores it.

    Cheap by the standards of this worker: one HTTP GET and a small JSON merge,
    nothing like the ~725MB projection build, so it runs in-process rather than
    as a subprocess.
    """
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_NEWS_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= 60.0:
            _NFL_NEWS_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_NEWS_CAPTURE_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_news_capture_enabled():
        return _skip("disabled", "NFL_NEWS_CAPTURE_ENABLE_REFRESH_WORKER_AUTORUN is not true")

    interval = _nfl_news_capture_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_news_capture_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    if last_attempt > 0.0 and age < interval:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")

    try:
        _refresh_state_store()["write_json_file"](
            _nfl_news_capture_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_NEWS_CAPTURE_MARKER_FAILED {type(exc).__name__}: {exc}", flush=True)
        return False

    script_path = Path(__file__).resolve().parent / "capture_nfl_news.py"
    print(f"[refresh_worker] NFL_NEWS_CAPTURE_LAUNCHING interval_s={interval}", flush=True)
    try:
        subprocess.Popen([sys.executable, str(script_path), "--limit", "60", "--publish"])
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_NEWS_CAPTURE_LAUNCH_FAILED {type(exc).__name__}: {exc}", flush=True)
        return False
    return True


def _launch_autorun_nfl_fantasy_artifact(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Rebuild and publish the NFL fantasy projection artifact, daily.

    WHY THE WORKER AND NOT THE WEB. `/nfl/fantasy` serves a precomputed
    document; the web dyno has none of the engine's ~61MB of raw nflverse
    input, because Render disks are per-service. Without this job the surface
    shows its degraded state forever -- which is what production did until the
    artifact was pushed by hand on 2026-08-21.

    LAUNCHED AS A DETACHED SUBPROCESS, and that is not incidental. MEASURED
    2026-08-21: the projection build peaks at **725MB** over a 31MB baseline
    and runs ~47s, before the preparation steps. Inline, that lands in the poll
    loop's own RSS on a 4GB service that also runs MLB sims -- which is `#241`,
    a production restart loop caused by exactly this shape of "small" periodic
    addition. In a child, the memory returns to the OS on exit.

    EVERY DECLINE SAYS WHY (`#443`), throttled per reason so a 30s poll cannot
    turn this into the log storm `#378` records.
    """
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_FANTASY_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= _NFL_FANTASY_SKIP_LOG_INTERVAL_SECONDS:
            _NFL_FANTASY_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_FANTASY_ARTIFACT_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_fantasy_artifact_enabled():
        return _skip("disabled", "NFL_FANTASY_ARTIFACT_ENABLE_REFRESH_WORKER_AUTORUN is not true")

    # NO in-season gate, deliberately, and it is the one place this differs from
    # `_launch_autorun_nfl_pbp_fetch`. A DRAFT happens in August, before
    # `_active_sports_for_date` lists nfl, and the draft board is what this
    # surface is most used for. Gating on the season being live would leave it
    # stale for exactly the weeks it matters most.
    interval = _nfl_fantasy_artifact_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_fantasy_artifact_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    if last_attempt > 0.0 and age < interval:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")

    season = _nfl_fantasy_artifact_season()

    # Marker BEFORE the launch: a run that dies costs one interval instead of
    # relaunching on every tick.
    try:
        _refresh_state_store()["write_json_file"](
            _nfl_fantasy_artifact_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "season": season,
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[refresh_worker] NFL_FANTASY_ARTIFACT_MARKER_FAILED error={type(exc).__name__}: {exc}",
            flush=True,
        )
        return False

    print(
        f"[refresh_worker] NFL_FANTASY_ARTIFACT_LAUNCHING season={season} "
        f"last_attempt_age_s={int(age) if last_attempt else 'never'} interval_s={interval}",
        flush=True,
    )
    try:
        subprocess.Popen(_nfl_fantasy_artifact_script_args(season))
    except Exception as exc:  # noqa: BLE001
        print(
            f"[refresh_worker] NFL_FANTASY_ARTIFACT_LAUNCH_FAILED error={type(exc).__name__}: {exc}",
            flush=True,
        )
        return False
    return True


def _launch_autorun_nfl_pbp_fetch(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Fetch the nflverse pbp when it is missing or stale. `#441`.

    Runs BEFORE `_launch_autorun_season_projections` in the dispatch chain so the
    input exists before its only consumer asks for it.
    """
    # EVERY DECLINE SAYS WHY. `#443` is the ticket I filed against exactly this
    # shape -- a guard that returns False with no log line -- and the first
    # version of THIS function had three of them. When the fetch then failed to
    # fire after its first deploy, the silence was indistinguishable between
    # "flag off", "out of season", "rate limited" and "never reached", and the
    # real cause (elif starvation, `#341`) had to be found by reading the
    # dispatch chain instead of the logs. Throttled to once a minute per reason
    # so a 30s poll loop cannot turn this into the log storm `#378` records.
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_PBP_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= _NFL_PBP_SKIP_LOG_INTERVAL_SECONDS:
            _NFL_PBP_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_PBP_FETCH_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_pbp_fetch_enabled():
        return _skip("disabled", "NFL_PBP_FETCH_ENABLE_REFRESH_WORKER_AUTORUN is not true")
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return _skip("not_in_season", f"date={selected_date} active={','.join(sorted(active))}")

    interval = _nfl_pbp_fetch_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_pbp_fetch_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    morning_due = _nfl_pbp_fetch_morning_due(now_epoch=time.time(), last_attempt_epoch=last_attempt)
    if last_attempt > 0.0 and age < interval and not morning_due:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")
    if morning_due and age < interval:
        print(f"[refresh_worker] NFL_PBP_FETCH_MORNING_DUE hour_utc={_nfl_pbp_fetch_morning_hour_utc()} last_attempt_age_s={int(age)}", flush=True)

    season = football_season()
    # Marker BEFORE the launch: a run that dies costs one interval rather than
    # relaunching every tick, which is the failure `#441` documents downstream.
    try:
        _refresh_state_store()["write_json_file"](
            _nfl_pbp_fetch_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "season": season,
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        # A marker we cannot write means we cannot rate-limit; refuse rather than
        # risk a fetch storm against a public host.
        print(f"[refresh_worker] NFL_PBP_FETCH_MARKER_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    print(
        f"[refresh_worker] NFL_PBP_FETCH_LAUNCHING season={season} "
        f"prior_season={season - 1} last_attempt_age_s={int(age) if last_attempt else 'never'} "
        f"interval_s={interval}",
        flush=True,
    )
    try:
        process = subprocess.Popen(_nfl_pbp_fetch_script_args(season))
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_PBP_FETCH_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched NFL play-by-play fetch (season={season} and {season - 1}) because the marker was missing or older than {interval}s.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# ---------------------------------------------------------------------------
# NFL injury report ingestion (`nfl-injuries-fetcher` lane).
#
# WHY THIS AUTORUN EXISTS. `injury_adjustment.py` is the one place real
# player-level data reaches the NFL sim engine today -- it excludes an
# injured player's own real EPA contribution from their team rating, with a
# real depth-chart backup substitution. It depends entirely on
# `injuries_{season}.csv`, and there was NO ingestion path for that file
# anywhere in this repo: the only copy found anywhere was on one dev
# machine, git-untracked, dated 2026-08-01. Nothing kept it current and
# nothing would have noticed it going stale. `scripts/fetch_nfl_injuries.py`
# is the fetch side of the fix; `injury_adjustment.py` and
# `syndicate/features/nfl/sources.py` (`nfl_injuries_path`) fix the READ
# side, which had the exact same root-resolution bug `#441` already found
# and fixed for play-by-play -- this autorun is the piece that keeps the
# fetch side from going stale the same way the pbp file did before `#441`.
#
# DEFAULT OFF, like every sibling autorun -- see the pbp block above for the
# full reasoning (three existing tests caught a default-on version of that
# one; the same contract applies here). `NFL_INJURIES_FETCH_ENABLE_REFRESH_
# WORKER_AUTORUN=true` arms it.
#
# INTERVAL DEFAULT IS A CONSIDERED GUESS, NOT A MEASURED ONE. 21600s (4x/day)
# assumes injury reports change meaningfully across a practice-report cadence
# (teams file daily-ish reports in-season) without hammering the release on
# every tick. Unlike pbp there is no "how stale is too stale" incident this
# was measured against -- revisit if a real staleness complaint shows up.
#
# PLACED IMMEDIATELY AFTER THE PBP BRANCH IN THE DISPATCH CHAIN, deliberately
# -- `#341`: this is a long `elif` chain where only one branch fires per
# tick, so a branch appended at the end can go mute for weeks even while
# correctly enabled, if higher-priority branches keep winning during busy
# periods (measured historically for `reconciliation` and `nfl_pbp_fetch`
# before it was moved early). Injuries fetch is exactly as time-sensitive as
# pbp for the same sport, so it gets the same priority tier.
#
# NO PERSISTED PID GUARD, deliberately -- same rule as the pbp fetch above
# (`#443`): a last-ATTEMPT marker recorded BEFORE the launch, so a crash
# costs one interval, never a storm, and there is no pid whose liveness can
# be misread. The fetch is idempotent and installs atomically.
# ---------------------------------------------------------------------------

_NFL_INJURIES_SKIP_LOG_AT: dict[str, float] = {}
_NFL_INJURIES_SKIP_LOG_INTERVAL_SECONDS = 60.0


def _nfl_injuries_fetch_enabled() -> bool:
    # Absent means OFF -- see the block comment above.
    raw = str(os.environ.get("NFL_INJURIES_FETCH_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_injuries_fetch_interval_seconds() -> int:
    raw = str(os.environ.get("NFL_INJURIES_FETCH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 21600)
    except Exception:
        value = 21600
    value = max(3600, value)
    # Lane `slate-starting-soon-phase`: inside T-3h the 6h timer can miss the
    # whole pre-kickoff window, so poll every NFL_INJURIES_STARTING_SOON_INTERVAL_SECONDS
    # (default 900). Only while SYNDICATE_SLATE_STARTING_SOON_ENABLED is on;
    # the 3600 floor above still binds the rest of the day.
    try:
        from syndicate.features.shared.slate_phase import starting_soon_poll_interval

        return starting_soon_poll_interval("nfl", value, env_key="NFL_INJURIES_STARTING_SOON_INTERVAL_SECONDS")
    except Exception:
        return value


def _nfl_injuries_fetch_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_injuries_fetch.json"


def _nfl_injuries_fetch_script_args(season: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "fetch_nfl_injuries.py"
    return [sys.executable, str(script_path), "--season", str(season), "--json"]


def _launch_autorun_nfl_injuries_fetch(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Fetch the nflverse injury report when the marker is missing or stale.

    Runs immediately after `_launch_autorun_nfl_pbp_fetch` in the dispatch
    chain -- see the module comment above for why (`#341` starvation).
    """
    # EVERY DECLINE SAYS WHY -- same `#443` discipline as the pbp fetch.
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_INJURIES_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= _NFL_INJURIES_SKIP_LOG_INTERVAL_SECONDS:
            _NFL_INJURIES_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_INJURIES_FETCH_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_injuries_fetch_enabled():
        return _skip("disabled", "NFL_INJURIES_FETCH_ENABLE_REFRESH_WORKER_AUTORUN is not true")
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return _skip("not_in_season", f"date={selected_date} active={','.join(sorted(active))}")

    interval = _nfl_injuries_fetch_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_injuries_fetch_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    if last_attempt > 0.0 and age < interval:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")

    season = football_season()
    # Marker BEFORE the launch: a run that dies costs one interval rather than
    # relaunching every tick.
    try:
        _refresh_state_store()["write_json_file"](
            _nfl_injuries_fetch_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "season": season,
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        # A marker we cannot write means we cannot rate-limit; refuse rather than
        # risk a fetch storm against a public host.
        print(f"[refresh_worker] NFL_INJURIES_FETCH_MARKER_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    print(
        f"[refresh_worker] NFL_INJURIES_FETCH_LAUNCHING season={season} "
        f"last_attempt_age_s={int(age) if last_attempt else 'never'} "
        f"interval_s={interval}",
        flush=True,
    )
    try:
        process = subprocess.Popen(_nfl_injuries_fetch_script_args(season))
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_INJURIES_FETCH_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched NFL injuries fetch (season={season}) because the marker was missing or older than {interval}s.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# ---------------------------------------------------------------------------
# NFL GAME-DAY injury statuses from ESPN game summaries (lane
# `nfl-game-day-injuries`). The nflverse fetch above follows PRACTICE reports;
# this captures what changes on game day, per game, from T-3h to just after
# kickoff (`syndicate/features/nfl/game_injuries.py` has the source notes,
# including that ESPN carrying the INACTIVES list is not yet confirmed).
#
# DEFAULT OFF, like every sibling autorun. Gated on the NFL fixture clock
# (`_next_fixture_epoch`) so it runs only inside the capture window, then on
# its own interval (default 600 s). Marker BEFORE launch, same `#443` rule as
# the injuries fetch: a crash costs one interval, never a storm.
# ---------------------------------------------------------------------------

_NFL_GAME_INJURIES_SKIP_LOG_AT: dict[str, float] = {}


def _nfl_game_injuries_fetch_enabled() -> bool:
    raw = str(os.environ.get("NFL_GAME_INJURIES_FETCH_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_game_injuries_fetch_interval_seconds() -> int:
    raw = str(os.environ.get("NFL_GAME_INJURIES_FETCH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 600)
    except Exception:
        value = 600
    return max(300, value)


def _nfl_game_injuries_fetch_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_game_injuries_fetch.json"


def _nfl_game_in_capture_window(now_epoch: float) -> tuple[bool, str]:
    """(inside, reason). Fails OPEN on an unreadable fixture clock: the fetch is
    a free public API behind its own interval, and a missed game day is the
    failure this feed exists to prevent."""
    try:
        from syndicate.features.nfl.game_injuries import window_seconds
        from syndicate.features.shared.live_refresh_loop import _next_fixture_epoch

        before, _after = window_seconds()
        next_epoch = _next_fixture_epoch("nfl", now_epoch=now_epoch)
    except Exception as exc:  # noqa: BLE001
        return True, f"fixture_clock_unreadable:{type(exc).__name__}"
    if next_epoch is None:
        return False, "no_upcoming_nfl_game"
    seconds_out = float(next_epoch) - float(now_epoch)
    if seconds_out > before:
        return False, f"next_game_in_{int(seconds_out)}s"
    return True, f"next_game_in_{int(seconds_out)}s"


def _launch_autorun_nfl_game_injuries_fetch(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_GAME_INJURIES_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= 600.0:
            _NFL_GAME_INJURIES_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_GAME_INJURIES_FETCH_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_game_injuries_fetch_enabled():
        return _skip("disabled", "NFL_GAME_INJURIES_FETCH_ENABLE_REFRESH_WORKER_AUTORUN is not true")
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return _skip("not_in_season", f"date={selected_date}")
    inside, window_reason = _nfl_game_in_capture_window(now)
    if not inside:
        return _skip("outside_window", window_reason)
    interval = _nfl_game_injuries_fetch_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_game_injuries_fetch_state_path())
    try:
        last_attempt = float((state or {}).get("attempted_at_epoch") or 0.0) if isinstance(state, dict) else 0.0
    except (TypeError, ValueError):
        last_attempt = 0.0
    if last_attempt > 0.0 and (now - last_attempt) < interval:
        return _skip("rate_limited", f"marker_age_s={int(now - last_attempt)}/interval_s={interval}")
    try:
        _refresh_state_store()["write_json_file"](
            _nfl_game_injuries_fetch_state_path(),
            {"attempted_at_epoch": now, "date": selected_date, "interval_seconds": interval, "window": window_reason},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_GAME_INJURIES_FETCH_MARKER_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False
    script_path = Path(__file__).resolve().parent / "fetch_nfl_game_injuries.py"
    print(f"[refresh_worker] NFL_GAME_INJURIES_FETCH_LAUNCHING date={selected_date} {window_reason} interval_s={interval}", flush=True)
    try:
        process = subprocess.Popen([sys.executable, str(script_path), "--date", selected_date])
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_GAME_INJURIES_FETCH_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False
    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched NFL game-day injuries fetch ({window_reason}).",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# ---------------------------------------------------------------------------
# NFL roster and depth-chart snapshot ingestion (`nfl-roster-depth-autorun`
# lane, sibling to `nfl-injuries-fetcher`'s injuries fetch above).
#
# WHY THIS AUTORUN EXISTS. `roster_snapshot_builder.py` and `depth_chart_
# snapshot_builder.py` are real, already CONSUMED (by `ask_the_syndicate_
# data.py`'s team-profile evidence), but neither was wired into any
# scheduled/automatic run anywhere in this repo -- both were CLI-only. Worse:
# both builders' OUTPUT path used to be built off `default_nfl_source_root()`
# directly, which is the exact `#389` write-side bug already measured for
# SmartSim2 projections (a root chosen by probing for an UNRELATED file,
# `upcoming_recs_*.csv`, can silently pick the ephemeral repo checkout over
# the mounted disk) -- fixed in this same lane before this autorun was added,
# so a snapshot this autorun launches actually lands somewhere the next
# refresh-worker tick (and `injury_adjustment._depth_chart_path`, via its own
# `#441`-class read-side fix in this same lane) can find it.
#
# DEFAULT OFF, like every sibling autorun -- see the pbp block far above for
# the full reasoning (three existing tests caught a default-on version of
# that one; the same contract applies here).
# `NFL_ROSTER_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN=true` and
# `NFL_DEPTH_CHART_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN=true` arm them
# independently -- a roster snapshot is useful on its own (team-size/coverage
# evidence) even before a depth chart exists, so there is no reason to force
# them on together.
#
# INTERVAL DEFAULTS ARE CONSIDERED GUESSES, NOT MEASURED ONES -- same caveat
# the injuries autorun's own comment states. 21600s (4x/day) for both: rosters
# and depth charts change on a practice/transaction cadence, not a play-by-
# play one, so daily-ish is a reasonable starting point pending a real
# staleness complaint.
#
# NO PRODUCER/CONSUMER ORDERING NEEDED BETWEEN THESE TWO. Unlike pbp before
# season_projections, `build_nfl_depth_chart_snapshot.py` loads its own roster
# rows directly from `load_nflverse_roster` (the raw nflverse feed), not from
# the roster SNAPSHOT this sibling autorun writes -- so either can run first,
# or only one can be armed, without the other silently degrading.
#
# PLACED IMMEDIATELY AFTER THE INJURIES FETCH IN THE DISPATCH CHAIN,
# deliberately -- `#341`: the same starvation mechanism the pbp and injuries
# autoruns' own comments document. All three NFL ingestion autoruns are
# equally time-sensitive for the same sport, so they stay grouped at the
# front of the chain rather than one drifting toward the end where it could
# go mute for weeks while still enabled and correctly configured.
#
# NO PERSISTED PID GUARD, deliberately -- same `#443` rationale as pbp and
# injuries: a last-ATTEMPT marker recorded BEFORE the launch, so a crash
# costs one interval, never a storm, and there is no pid whose liveness can
# be misread. Both builders raise on validation failure (non-atomic write is
# acceptable here: unlike the fetchers, output is entirely regenerated from
# freshly-loaded source rows each run, so a failed run simply leaves the
# previous snapshot in place -- there is no partial-file risk to guard
# against with a temp-file swap).
# ---------------------------------------------------------------------------

_NFL_ROSTER_SNAPSHOT_SKIP_LOG_AT: dict[str, float] = {}
_NFL_ROSTER_SNAPSHOT_SKIP_LOG_INTERVAL_SECONDS = 60.0
_NFL_DEPTH_CHART_SNAPSHOT_SKIP_LOG_AT: dict[str, float] = {}
_NFL_DEPTH_CHART_SNAPSHOT_SKIP_LOG_INTERVAL_SECONDS = 60.0


def _nfl_roster_snapshot_enabled() -> bool:
    raw = str(os.environ.get("NFL_ROSTER_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_roster_snapshot_interval_seconds() -> int:
    raw = str(os.environ.get("NFL_ROSTER_SNAPSHOT_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 21600)
    except Exception:
        value = 21600
    return max(3600, value)


def _nfl_roster_snapshot_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_roster_snapshot.json"


def _nfl_roster_snapshot_script_args(season: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "build_nfl_roster_snapshot.py"
    return [sys.executable, str(script_path), "--season", str(season)]


def _launch_autorun_nfl_roster_snapshot(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Build the real NFL roster snapshot when the marker is missing or stale.

    Runs immediately after `_launch_autorun_nfl_injuries_fetch` -- see the
    module comment above for why (`#341` starvation).
    """
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_ROSTER_SNAPSHOT_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= _NFL_ROSTER_SNAPSHOT_SKIP_LOG_INTERVAL_SECONDS:
            _NFL_ROSTER_SNAPSHOT_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_ROSTER_SNAPSHOT_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_roster_snapshot_enabled():
        return _skip("disabled", "NFL_ROSTER_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN is not true")
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return _skip("not_in_season", f"date={selected_date} active={','.join(sorted(active))}")

    interval = _nfl_roster_snapshot_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_roster_snapshot_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    if last_attempt > 0.0 and age < interval:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")

    season = football_season()
    try:
        _refresh_state_store()["write_json_file"](
            _nfl_roster_snapshot_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "season": season,
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_ROSTER_SNAPSHOT_MARKER_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    print(
        f"[refresh_worker] NFL_ROSTER_SNAPSHOT_LAUNCHING season={season} "
        f"last_attempt_age_s={int(age) if last_attempt else 'never'} "
        f"interval_s={interval}",
        flush=True,
    )
    try:
        process = subprocess.Popen(_nfl_roster_snapshot_script_args(season))
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_ROSTER_SNAPSHOT_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched NFL roster snapshot build (season={season}) because the marker was missing or older than {interval}s.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


def _nfl_depth_chart_snapshot_enabled() -> bool:
    raw = str(os.environ.get("NFL_DEPTH_CHART_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _nfl_depth_chart_snapshot_interval_seconds() -> int:
    raw = str(os.environ.get("NFL_DEPTH_CHART_SNAPSHOT_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw or 21600)
    except Exception:
        value = 21600
    return max(3600, value)


def _nfl_depth_chart_snapshot_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "nfl_depth_chart_snapshot.json"


def _nfl_depth_chart_snapshot_script_args(season: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "build_nfl_depth_chart_snapshot.py"
    return [sys.executable, str(script_path), "--season", str(season)]


def _launch_autorun_nfl_depth_chart_snapshot(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Build the real NFL depth-chart snapshot when the marker is missing or
    stale. Runs immediately after the roster snapshot autorun -- see the
    module comment above (no producer/consumer ordering is actually required
    between the two, but grouping them keeps `#341` placement simple).
    """
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NFL_DEPTH_CHART_SNAPSHOT_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= _NFL_DEPTH_CHART_SNAPSHOT_SKIP_LOG_INTERVAL_SECONDS:
            _NFL_DEPTH_CHART_SNAPSHOT_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NFL_DEPTH_CHART_SNAPSHOT_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _nfl_depth_chart_snapshot_enabled():
        return _skip("disabled", "NFL_DEPTH_CHART_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN is not true")
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return _skip("not_in_season", f"date={selected_date} active={','.join(sorted(active))}")

    interval = _nfl_depth_chart_snapshot_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_nfl_depth_chart_snapshot_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    if last_attempt > 0.0 and age < interval:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")

    season = football_season()
    try:
        _refresh_state_store()["write_json_file"](
            _nfl_depth_chart_snapshot_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "season": season,
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_DEPTH_CHART_SNAPSHOT_MARKER_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    print(
        f"[refresh_worker] NFL_DEPTH_CHART_SNAPSHOT_LAUNCHING season={season} "
        f"last_attempt_age_s={int(age) if last_attempt else 'never'} "
        f"interval_s={interval}",
        flush=True,
    )
    try:
        process = subprocess.Popen(_nfl_depth_chart_snapshot_script_args(season))
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NFL_DEPTH_CHART_SNAPSHOT_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched NFL depth-chart snapshot build (season={season}) because the marker was missing or older than {interval}s.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


# ---------------------------------------------------------------------------
# NCAAF PLAYER-GAME-STATS SNAPSHOT AUTORUN. `lane ncaaf-player-stats-wiring`,
# 2026-09-09.
#
# WHAT THIS BRANCH IS FOR. `syndicate/features/ncaaf/player_stats_refresh.py`
# and `scripts/refresh_ncaaf_player_game_stats.py` landed complete and verified
# against the live CFBD endpoint (`year=2026&week=1` -> 203 games / 6.01 MB ->
# 4,937 rows), and NOTHING CALLED THEM. A job with no dispatch is a job that
# does not exist, and the symptom is indistinguishable from a broken one: the
# game card's Box Score tab renders its stated empty state on every 2026 card
# because the snapshot it joins against still holds only `season=2025`.
#
# THIS DOES NOT ENABLE IT, DELIBERATELY.
# `NCAAF_PLAYER_STATS_ENABLE_REFRESH_WORKER_AUTORUN` stays ABSENT, and absent is
# OFF -- `player_stats_autorun_enabled` matches an explicit affirmative and maps
# everything else, including a typo, to off rather than falling through to the
# permissive branch. What lands here is SCHEDULABILITY. The reading that the
# refresh actually runs in production is still owed and needs the flag set and a
# deploy; until then the only line this emits is a rate-limited SKIPPED.
#
# THE GATE IS DELEGATED, NOT RE-SPELLED. Both the flag and the interval are read
# through `player_stats_refresh`'s own accessors rather than a second
# `os.environ.get("NCAAF_PLAYER_STATS_...")` here. `learnings.md` 2026-09-03 is
# the reason: an env key inferred or re-typed in a second place is how "ABSENT"
# becomes a statement about spelling. A failed import is treated as OFF for the
# same reason -- unknown must never resolve to the permissive branch.
#
# CADENCE. Daily (`NCAAF_PLAYER_STATS_REFRESH_INTERVAL_SECONDS`, default 86400,
# floor 3600), because a weekly sport's stat lines settle overnight after
# Saturday's slate. Each run re-fetches a short trailing window so CFBD's
# post-game corrections land, so a missed day is not a missing week.
#
# PLACEMENT: LAST OF THE DAILY-GATED INGESTION BRANCHES, immediately ABOVE
# `_launch_autorun_mlb_refresh`. `#341` is the whole reason placement is stated
# rather than left to chance -- every branch in that chain is `elif`, so an
# entry below a high-frequency branch runs on no tick at all during a slate, and
# reconciliation was mute FOR WEEKS that way while enabled and correctly
# configured. Above `mlb_refresh` it is safe for the same reasons the NFL
# ingestion block above it is: daily-gated, so it wins at most one tick per 24h,
# and it launches a subprocess rather than running inline, so it never holds a
# job slot the refresh branches are waiting on. It sits BELOW the whole NFL
# block rather than inside it so that block stays one readable unit.
#
# NO PERSISTED PID GUARD, matching the NFL snapshot autoruns rather than the
# season projections: the marker is a last-ATTEMPT stamp written BEFORE the
# launch, so a crash costs one interval and never a storm, and there is no pid
# whose liveness can be misread (`#443`). The refresh itself is safe to repeat
# -- an empty week is a no-op that never opens the CSV, and a run that damaged
# an untargeted (season, week) group raises rather than exiting 0.
#
# `print(..., flush=True)`, never `logger.info`: the latter does not reach
# Render's log collector, which would make this branch invisible in exactly the
# state it exists to report.
# ---------------------------------------------------------------------------

_NCAAF_PLAYER_STATS_SKIP_LOG_AT: dict[str, float] = {}
_NCAAF_PLAYER_STATS_SKIP_LOG_INTERVAL_SECONDS = 60.0
_NCAAF_PLAYER_STATS_FALLBACK_INTERVAL_SECONDS = 86400


def _ncaaf_player_stats_enabled() -> bool:
    """Absent, empty, unparseable, or unimportable -> OFF."""
    try:
        from syndicate.features.ncaaf.player_stats_refresh import player_stats_autorun_enabled

        return bool(player_stats_autorun_enabled())
    except Exception:
        return False


def _ncaaf_player_stats_interval_seconds() -> int:
    try:
        from syndicate.features.ncaaf.player_stats_refresh import (
            player_stats_refresh_interval_seconds,
        )

        return int(player_stats_refresh_interval_seconds())
    except Exception:
        return _NCAAF_PLAYER_STATS_FALLBACK_INTERVAL_SECONDS


def _ncaaf_player_stats_state_path() -> Path:
    return _refresh_state_store()["reports_root"]() / "refresh_status" / "latest" / "ncaaf_player_game_stats.json"


def _ncaaf_player_stats_script_args() -> list[str]:
    script_path = Path(__file__).resolve().parent / "refresh_ncaaf_player_game_stats.py"
    return [sys.executable, str(script_path), "--json"]


def _launch_autorun_ncaaf_player_stats(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Refresh the NCAAF player-game-stats snapshot when the marker is missing
    or stale. Default OFF -- see the module comment above.
    """
    now = time.time()

    def _skip(reason: str, detail: str = "") -> bool:
        last = _NCAAF_PLAYER_STATS_SKIP_LOG_AT.get(reason, 0.0)
        if now - last >= _NCAAF_PLAYER_STATS_SKIP_LOG_INTERVAL_SECONDS:
            _NCAAF_PLAYER_STATS_SKIP_LOG_AT[reason] = now
            print(f"[refresh_worker] NCAAF_PLAYER_STATS_SKIPPED reason={reason} {detail}".rstrip(), flush=True)
        return False

    if not _ncaaf_player_stats_enabled():
        return _skip("disabled", "NCAAF_PLAYER_STATS_ENABLE_REFRESH_WORKER_AUTORUN is not true")
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "ncaaf" not in active:
        return _skip("not_in_season", f"date={selected_date} active={','.join(sorted(active))}")

    interval = _ncaaf_player_stats_interval_seconds()
    state = _refresh_state_store()["read_json_file"](_ncaaf_player_stats_state_path())
    last_attempt = 0.0
    if isinstance(state, dict):
        try:
            last_attempt = float(state.get("attempted_at_epoch") or 0.0)
        except (TypeError, ValueError):
            last_attempt = 0.0
    age = time.time() - last_attempt
    if last_attempt > 0.0 and age < interval:
        return _skip("rate_limited", f"marker_age_s={int(age)}/interval_s={interval}")

    try:
        _refresh_state_store()["write_json_file"](
            _ncaaf_player_stats_state_path(),
            {
                "attempted_at_epoch": time.time(),
                "attempted_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "interval_seconds": interval,
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NCAAF_PLAYER_STATS_MARKER_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    print(
        f"[refresh_worker] NCAAF_PLAYER_STATS_LAUNCHING date={selected_date} "
        f"last_attempt_age_s={int(age) if last_attempt else 'never'} "
        f"interval_s={interval}",
        flush=True,
    )
    try:
        process = subprocess.Popen(_ncaaf_player_stats_script_args())
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh_worker] NCAAF_PLAYER_STATS_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
        return False

    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched NCAAF player-game-stats refresh because the marker was missing or older than {interval}s.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


def _season_projection_process_still_running(sport: str) -> bool:
    # Confirmed live 2026-08-02: this autorun had no "already running" guard
    # at all -- unlike every sibling autorun here (MLB's daily sim, the
    # weekly/soccer/reconciliation/evaluation launchers), which all check a
    # persisted PID before launching. The staleness check just above (an
    # artifact-age check) can't substitute for one: the artifact's mtime
    # doesn't move until the subprocess finishes writing it, so every tick
    # while a run is still in progress sees the SAME "stale" artifact and
    # launches ANOTHER instance. Confirmed via
    # /api/ops/intelligence/memory-diagnostics on refresh-worker: 18 ->
    # 56+ concurrent generate_smartsim2_nfl_projections.py processes
    # (all still `running`) piling up over ~2 hours, driving container
    # memory from 31.6% to 53.8% of the 4GB limit and starving the actively
    # running MLB Sunday-slate sim of CPU on the same container.
    from syndicate.features.shared.live_refresh_loop import _process_exists

    store = _refresh_state_store()
    payload = store["read_json_file"](_season_projection_launch_state_path(sport))
    if not isinstance(payload, dict):
        return False
    pid = payload.get("pid")
    if not _process_exists(pid):
        return False
    started_at_epoch = float(payload.get("started_at_epoch") or 0.0)
    if started_at_epoch > 0.0 and (time.time() - started_at_epoch) > _SEASON_PROJECTION_MAX_RUNTIME_SECONDS:
        # Hung well past a generous ceiling for a single week's Monte Carlo
        # projection run -- don't let a stuck process block this sport's
        # autorun forever. Best-effort: a failed kill just means the next
        # check tries again: it never blocks re-evaluating this gate.
        try:
            os.kill(int(pid), signal.SIGTERM)
        except Exception:
            pass
        print(f"[refresh_worker] SEASON_PROJECTION_TIMEOUT sport={sport} pid={pid}", flush=True)
        return False
    return True


def _record_season_projection_in_sim_ledger(
    sport: str, *, season: int, week: int, started_at: str, pid: int,
) -> None:
    """`#390`. NFL/NCAAF sims are spawned here and nowhere else, so this is the
    choke point for them -- the counterpart to `_run_command` in
    refresh_odds_sources for the sims that live inside the odds refresh.
    
    Recorded at LAUNCH with state='running', not at completion: this autorun does
    not wait for the child, so a completion-only record would miss every run that
    dies -- exactly the hole `#388` measured on MLB, where 21 of 41 runs left no
    recordable outcome. A run marked running that nobody finalizes still beats a
    run with no trace at all.
    """
    try:
        from syndicate.features.shared.sim_run_ledger import record_sim_run
        is_pre = sport == _PRESEASON_PROJECTION_SPORT_KEY
        record_sim_run(
            sport='nfl' if is_pre else sport,
            kind='smartsim2_preseason' if is_pre else 'smartsim2_season',
            date=central_today_iso(),
            run_stamp=f"{sport}_{season}_wk{week}_{started_at}".replace(":", "").replace("-", ""),
            started_at=started_at,
            finished_at=None,
            state='running',
            trigger='season_projection_autorun',
            scope=f'season={season} week={week}',
            service=str(service_marker('SYNDICATE_SERVICE_NAME') or '') or None,
            detail=f'pid={pid}',
        )
    except Exception:
        return


def _record_season_projection_launch(sport: str, pid: int, *, season: int | None = None, week: int | None = None) -> None:
    # `#389`: season/week are recorded so the missing-artifact backoff in
    # _season_projection_should_launch can tell "we already tried THIS target"
    # from "the marker belongs to last week's run". Without them a week
    # rollover would be read as a recent attempt and the new week's first run
    # would be suppressed for a full interval.
    _refresh_state_store()["write_json_file"](
        _season_projection_launch_state_path(sport),
        {
            "sport": sport,
            "pid": int(pid),
            "season": int(season) if season is not None else None,
            "week": int(week) if week is not None else None,
            "started_at_epoch": time.time(),
            "started_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        },
    )


# `#389`. Rate limit for the missing-artifact backoff line: it is evaluated on
# every ~30s tick, and a permanently-missing artifact would otherwise emit
# ~2,880 lines/day. Module-global on purpose -- unlike `#388`'s bookkeeping,
# nothing depends on this surviving a restart; the worst case is one extra line
# after a reboot.
_SEASON_PROJECTION_MISSING_LOG_INTERVAL_SECONDS = 600
_LAST_SEASON_PROJECTION_MISSING_LOG: dict[str, float] = {}


def _seconds_since_season_projection_launch(sport: str, *, season: int, week: int) -> float | None:
    """Age of the last launch WE recorded for this exact target, or None.

    None means "no comparable prior attempt" -- a different week, an
    unparseable marker, or none at all -- and must be treated as "nothing tried
    yet", never as "tried recently".
    """
    payload = _refresh_state_store()["read_json_file"](_season_projection_launch_state_path(sport))
    if not isinstance(payload, dict):
        return None
    recorded_season, recorded_week = payload.get("season"), payload.get("week")
    if recorded_season is None or recorded_week is None:
        # Written before `#389` added the fields. Not comparable to this
        # target, so it cannot justify suppressing a launch.
        return None
    try:
        if int(recorded_season) != int(season) or int(recorded_week) != int(week):
            return None
        started_at_epoch = float(payload.get("started_at_epoch") or 0.0)
    except (TypeError, ValueError):
        return None
    if started_at_epoch <= 0.0:
        return None
    return max(0.0, time.time() - started_at_epoch)


def _season_projection_should_launch(sport: str, artifact_path: Path, *, season: int, week: int) -> tuple[bool, str]:
    """One staleness decision for BOTH the season and preseason autoruns. `#389`.

    **MEASURED 2026-08-12 on refresh-worker:** `generate_smartsim2_nfl_projections.py
    --season 2026 --week 1` ran 83 times in 43.2h and the preseason variant 72
    times -- a median of **5 minutes** between episode starts, ~3 min each,
    against a `SEASON_PROJECTION_REFRESH_INTERVAL_SECONDS` default of **86400**.
    Roughly 90 launches/day and ~4.5 process-hours/day against an expectation of
    two, on the 4GB worker that also runs MLB sims and whose memory headroom
    gates them.

    The cause was the guard reading an **unknown** as its permissive branch:

        age_seconds = _file_age_seconds(artifact_path)
        if age_seconds is not None and age_seconds < interval:
            continue

    `_file_age_seconds` returns None when `path.stat()` raises -- i.e. when the
    artifact is MISSING. So an artifact that never appears makes the sport
    permanently stale and relaunches it every tick, forever, throttled only by
    the already-running check.

    **The fix is not "fail closed" in the sense of never launching** -- a first
    ever run has no artifact either, and refusing that would replace a busy loop
    with a dead one. It is to answer a different question when the artifact
    cannot answer it: *when did we last LAUNCH this target?* An absent artifact
    plus a recent launch means the run is not producing the file, and relaunching
    in 5 minutes will not change that.

    Returns (should_launch, reason). The reason is logged, so the condition that
    was previously silent now says so.
    """
    interval = float(_season_projection_refresh_interval_seconds())
    age_seconds = _file_age_seconds(artifact_path)
    # A PRESEASON BACKFILL IS NOT A FRESH ARTIFACT. Measured 2026-10-01 on the
    # local production fleet: `smartsim2_projections_2026_wk4.csv` was the
    # 2026-08-01 backfill with a recent mtime, so this read `artifact_fresh
    # age_seconds=14071` and never built week 4 -- while the NFL readers, which
    # EXCLUDE that file via `is_preseason_backfill_projection`, logged
    # `WEEK_SUBSTITUTED requested=4 resolved=1` and served week 1 (weeks 2-5
    # alike). Any copy, seed or rsync that refreshes the mtime produces it. The
    # file is invisible to every reader, so treat it as MISSING: that branch
    # keeps `#389`'s launch backstop, so it neither stays stuck nor busy-loops.
    # NFL only -- NCAAF has no such predicate and its readers exclude nothing.
    preseason_backfill = False
    if sport == "nfl" and age_seconds is not None:
        try:
            from syndicate.features.nfl.sources import is_preseason_backfill_projection
            preseason_backfill = is_preseason_backfill_projection(artifact_path)
        except Exception:
            preseason_backfill = False
        if preseason_backfill:
            age_seconds = None
    if age_seconds is not None:
        if age_seconds < interval:
            return False, f"artifact_fresh age_seconds={int(age_seconds)} interval_seconds={int(interval)}"

        # `#389`'S BACKSTOP WAS ONLY EVER WIRED TO THE MISSING-ARTIFACT BRANCH,
        # AND THE SAME BUSY LOOP LIVES HERE.
        #
        # Measured on refresh-worker 2026-08-29: `SEASON_PROJECTION_LAUNCHING
        # sport=ncaaf reason=artifact_stale` fired ~30 times in 2h45m with
        # `age_seconds` climbing 228,608 -> 238,496, because every run died on a
        # CFBD `HTTP 429` and a run that FAILS leaves the artifact exactly as
        # stale as it found it. The docstring above already argues the general
        # case -- "an artifact that never appears makes the sport permanently
        # stale" -- and a stale artifact that never REFRESHES is the same
        # sentence with one word changed. A STALE artifact can answer "is it
        # old"; like a MISSING one it cannot answer "will relaunching now help",
        # so ask the second question `#389` already recorded the state for.
        #
        # The 429 itself is fixed separately in `ncaaf/cfbd_backoff.py`. Neither
        # half is sufficient alone: backoff without this still relaunches every
        # tick, and this without backoff just fails more slowly.
        since_stale_launch = _seconds_since_season_projection_launch(sport, season=season, week=week)
        cooldown = float(_season_projection_relaunch_cooldown_seconds())
        if since_stale_launch is not None and since_stale_launch < cooldown:
            return False, (
                f"artifact_stale_relaunched_recently age_seconds={int(age_seconds)} "
                f"since_launch_seconds={int(since_stale_launch)} cooldown_seconds={int(cooldown)}"
            )
        return True, f"artifact_stale age_seconds={int(age_seconds)} interval_seconds={int(interval)}"

    since_launch = _seconds_since_season_projection_launch(sport, season=season, week=week)
    backfill_tag = " preseason_backfill=1" if preseason_backfill else ""
    if since_launch is None:
        if preseason_backfill:
            return True, f"artifact_is_preseason_backfill path={artifact_path}"
        return True, f"artifact_missing_no_prior_launch path={artifact_path}"
    if since_launch < interval:
        return False, (
            f"artifact_missing_after_launch since_launch_seconds={int(since_launch)} "
            f"interval_seconds={int(interval)} path={artifact_path}{backfill_tag}"
        )
    return True, (
        f"artifact_missing_retry since_launch_seconds={int(since_launch)} "
        f"interval_seconds={int(interval)} path={artifact_path}{backfill_tag}"
    )


def _log_season_projection_skip(sport: str, reason: str) -> None:
    """Log a skip, rate-limited, and only for the one that means something.

    `artifact_fresh` is the healthy steady state and would be pure noise every
    tick. `artifact_missing_after_launch` means we launched and the artifact did
    not appear -- the condition that was invisible for the entire life of this
    bug -- so it is worth saying out loud, just not 2,880 times a day.

    `artifact_stale_relaunched_recently` is the 2026-08-29 sibling and is logged
    for the SAME reason. A cooldown that suppresses launches SILENTLY is a
    regression dressed as a fix: the symptom it removes is the log line
    (`SEASON_PROJECTION_LAUNCHING` ~30x in 2h45m) that made the busy loop
    visible at all, so without a line of its own the next reader sees a quiet
    worker and a three-day-old artifact with nothing connecting them.
    """
    if not reason.startswith(("artifact_missing_after_launch", "artifact_stale_relaunched_recently")):
        return
    now = time.time()
    last = _LAST_SEASON_PROJECTION_MISSING_LOG.get(sport, 0.0)
    if now - last < _SEASON_PROJECTION_MISSING_LOG_INTERVAL_SECONDS:
        return
    _LAST_SEASON_PROJECTION_MISSING_LOG[sport] = now
    label = (
        "SEASON_PROJECTION_ARTIFACT_MISSING"
        if reason.startswith("artifact_missing_after_launch")
        else "SEASON_PROJECTION_RELAUNCH_HELD"
    )
    # print, not logger.info -- logger.info never reaches Render's log collector.
    print(f"[refresh_worker] {label} sport={sport} {reason}", flush=True)


def _nfl_prop_projection_artifact_path(season: int, week: int) -> Path:
    from syndicate.features.nfl.props import nfl_prop_projection_artifact_path

    return nfl_prop_projection_artifact_path(season, week)


def _nfl_prop_projection_script_args(season: int, week: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "build_nfl_prop_projections.py"
    return [sys.executable, str(script_path), "--season", str(season), "--week", str(week)]


_NFL_PROP_ARTIFACT_SUSPECT_BYTES = 8192


def _nfl_prop_odds_newer_than_artifact(season: int, week: int, artifact_path: Path) -> float | None:
    """Seconds by which the week's prop-odds capture is newer than the projection
    artifact, or None (not newer, or either file unreadable).

    Reads the odds path through `nfl_props_path`, the resolver the props page and
    the builder's own reader use, so a checkout stub can never stand in for the
    disk copy. Two `stat()`s per tick; nothing is parsed.
    """
    try:
        from syndicate.features.nfl.sources import nfl_props_path

        odds_path = nfl_props_path(season, week)
        if not odds_path.is_file() or not artifact_path.is_file():
            return None
        lead = odds_path.stat().st_mtime - artifact_path.stat().st_mtime
    except Exception:  # noqa: BLE001 -- never fatal to the tick loop
        return None
    return lead if lead > 0 else None


def _nfl_prop_odds_newer_than_launch(
    season: int, week: int, since_launch_seconds: float | None
) -> float | None:
    """Seconds by which the week's prop-odds capture was written AFTER the last
    launch of its build, or None (no launch on record, no capture, or older).

    The missing-artifact twin of `_nfl_prop_odds_newer_than_artifact`: when a
    launch was refused there is no artifact to compare against, so the launch
    time stands in for it. Same resolver, one `stat()`, nothing parsed.
    """
    if since_launch_seconds is None:
        return None
    try:
        from syndicate.features.nfl.sources import nfl_props_path

        odds_path = nfl_props_path(season, week)
        if not odds_path.is_file():
            return None
        odds_age = time.time() - odds_path.stat().st_mtime
    except Exception:  # noqa: BLE001 -- never fatal to the tick loop
        return None
    lead = float(since_launch_seconds) - odds_age
    return lead if lead > 0 else None


def _nfl_prop_artifact_is_empty(artifact_path: Path) -> bool:
    """True only when the artifact is present and carries ZERO rows.

    Size-gated so the steady state costs one `stat()`: a real week-1 artifact is
    ~444 KB (980 rows), the empty one this exists to detect is 284 B. Anything
    larger than the suspect threshold is taken as non-empty without parsing.

    Absent is NOT empty -- a missing artifact is already handled by the
    staleness decision's own missing-artifact branch, and returning True here
    would double-count it into `#389`'s relaunch loop. Unreadable is not empty
    either: a truncated or half-written file is a state this cannot diagnose, so
    it declines to force a launch rather than guess.
    """
    try:
        if not artifact_path.is_file():
            return False
        if artifact_path.stat().st_size > _NFL_PROP_ARTIFACT_SUSPECT_BYTES:
            return False
        with artifact_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:  # noqa: BLE001 -- never fatal to the tick loop
        return False
    if not isinstance(payload, dict):
        return False
    # `sim_rows` IS THE KEY, and I got this wrong the first time in a way that
    # made the whole override inert: the helper read `rows`, which this artifact
    # has never had, so it returned False for every input and the launch was
    # never forced. The unit tests passed because I wrote their fixtures with
    # the same invented key -- a test that agrees with the bug.
    #
    # `write_nfl_prop_projection_artifact` emits {season, week, generated_at,
    # sim_rows, row_count} and `read_nfl_prop_projection_artifact` reads
    # `sim_rows`. Match the READER exactly; the test now round-trips the real
    # writer so the two cannot drift apart silently again.
    rows = payload.get("sim_rows")
    return isinstance(rows, list) and not rows


def _launch_autorun_nfl_prop_projections(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Precompute NFL player-prop projections on the WORKER, where the pbp is.

    WHY THIS AUTORUN EXISTS, measured rather than assumed. On 2026-09-08
    `/nfl/api/props` served **0 cards** for week 1 against a capture of 5,929
    real quotes. Web's own request log, once the join was instrumented:

        [nfl_props] JOIN season=2026 week=1 odds_rows=2455 sim_rows=0
                    refused_wrong_team=0 refused_unknown_team=0

    Both refusal counters at zero prove nothing reached the team check, so every
    row exited at `player_id is None` -- which requires `player_name_index`
    empty for BOTH 2026 and 2025, and both derive from play-by-play.

    CORRECTED 2026-09-08: this docstring used to end "**web has no pbp.** This
    service does." THE SECOND HALF IS FALSE, and this autorun was built on it.
    Its own first run, 120 ms after the launch line above:

        JOIN ... sim_source=computed odds_rows=2463 sim_rows=0
                 refused_wrong_team=0 refused_unknown_team=0

    2,463 odds rows here, zero sim rows, both counters zero -- the identical
    signature web showed. `nflverse_pbp_epa_rolling` in the projection artifact
    is TEAM-level EPA and never implied the player-level columns. NEITHER
    SERVICE HAS THE PLAYER pbp: `nfl_source/tracking/nflverse/pbp/pbp_*.csv` is
    not in `HOT_ARTIFACT_PATTERNS` at all, and `pbp_2025.csv` is 97.9 MB against
    a 12 MiB publish ceiling, so it cannot be shipped here either.

    SO THIS AUTORUN CANNOT SUCCEED ON THIS SERVICE, and its remaining job is to
    fail without damage: the builder refuses to publish a zero-row artifact and
    repairs its local copy from the published one. The real producer is an
    offline run on a machine that has the pbp -- which `CLAUDE.md` permits:
    artifact generation happens in background workers "or offline scripts".

    SHAPE COPIED FROM `_launch_autorun_season_projections` DELIBERATELY: same
    env gate, same `_season_projection_should_launch` staleness decision (whose
    `#389` fix -- answering "when did we last LAUNCH?" when the artifact cannot
    answer -- applies here identically, and reimplementing it would reintroduce
    the busy loop it removed), same one-job-per-tick discipline, same
    never-fatal error handling.

    IT DEPENDS ON THE ODDS CAPTURE, NOT THE OTHER WAY ROUND. A week with no
    `oddsapi_player_props_*.csv` rows produces a zero-row artifact, which the
    builder exits 3 on rather than publishing quietly -- a silent empty artifact
    is indistinguishable downstream from "this week has no market", which is the
    ambiguity this whole chain exists to remove.
    """
    if not _season_projection_auto_refresh_enabled():
        return False
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return False
    if _season_projection_process_still_running("nfl_props"):
        return False
    season = football_season()
    week = _season_projection_target_week("nfl", season)
    if week is None:
        return False

    artifact_path = _nfl_prop_projection_artifact_path(season, week)
    should_launch, decision_reason = _season_projection_should_launch(
        "nfl_props", artifact_path, season=season, week=week,
    )
    # AN EMPTY ARTIFACT IS NOT A FRESH ONE -- gate on the OUTPUT, not the mtime.
    #
    # `_season_projection_should_launch` answers "is it old?" from `stat()`
    # alone. A zero-row artifact written 10 seconds ago is mtime-fresh and
    # content-broken, and this exact state is what refresh-worker was left in:
    # the pre-guard run wrote a 284-byte empty file at 19:19:57Z, so every
    # subsequent tick for the next 24 h reads `artifact_fresh` and skips --
    # while a periodic sweep republishes that empty file over web's good copy
    # after every restart. Without this override the repair below is unreachable
    # for a day, which is to say the fix ships inert.
    #
    # Deliberately NOT changed inside `_season_projection_should_launch`: that
    # helper is shared with the MLB/NCAAF season projections, whose artifacts
    # have a different shape, and `#389`'s whole lesson is that widening a
    # relaunch condition is how a busy loop gets built. The override is scoped
    # to this sport and to the one reason string it can safely reinterpret.
    #
    # Cheap by construction: a healthy artifact is ~444 KB, an empty one 284 B,
    # so only a suspiciously small file is ever parsed. Nothing is read per tick
    # in the steady state.
    if not should_launch and decision_reason.startswith("artifact_fresh"):
        if _nfl_prop_artifact_is_empty(artifact_path):
            # THE COOLDOWN IS NOT OPTIONAL HERE -- without it this override IS
            # `#389`'s busy loop, rebuilt.
            #
            # The repair can legitimately fail to fix anything: if web's
            # published copy is ALSO empty (exactly the state right after this
            # worker's boot sweep republishes its own empty file), the builder
            # refuses, pulls an empty artifact over an empty artifact, and the
            # local file stays zero-row. The next tick then sees empty again and
            # relaunches -- forever, a subprocess per tick, on the 4 GB worker
            # whose OOM headroom already gates the MLB sims. That is the same
            # shape as `SEASON_PROJECTION_LAUNCHING reason=artifact_stale` firing
            # ~30 times in 2h45m on 2026-08-29, and as `#241`'s restart loop.
            #
            # So ask `#389`'s question -- when did we last LAUNCH this target? --
            # and reuse the SAME cooldown the stale branch uses rather than
            # inventing a second knob.
            since_launch = _seconds_since_season_projection_launch(
                "nfl_props", season=season, week=week,
            )
            cooldown = float(_season_projection_relaunch_cooldown_seconds())
            if since_launch is not None and since_launch < cooldown:
                decision_reason = (
                    f"artifact_empty_relaunched_recently "
                    f"since_launch_seconds={int(since_launch)} "
                    f"cooldown_seconds={int(cooldown)}"
                )
            else:
                should_launch = True
                decision_reason = f"artifact_empty overriding[{decision_reason}]"

    # NEW ODDS ARE A REASON TO REBUILD, NOT ONLY AGE `[2026-10-05, lane
    # nfl-prop-projection-input-refresh, user "find the nightly builder and fix it"]`.
    #
    # The builder projects only the (player, stat, line) rows present in the
    # week's odds capture WHEN IT RUNS, and the 86400 s age rule ran it once a
    # night. Measured on the fleet 2026-10-05: the 05:30Z build held 125 rows for
    # 2 games (MNF + TNF); the books posted the Sunday 10-11 props during the day
    # (521 rows in the capture by 16:07 CDT), so all 11 Sunday games -- ~350 board
    # props -- carried NO projection until the next night, and 74 more missed
    # because their line had moved (median 3.0 off the nearest projected line).
    # One build is ~6 s and ~100 MB RSS (memory snapshots 10-03/10-04).
    #
    # Same cooldown as the empty-artifact override above, for the same reason
    # (`#389`): a build that cannot advance the artifact's mtime (the builder
    # refuses a zero-row result) must not relaunch every tick.
    if not should_launch and decision_reason.startswith("artifact_fresh"):
        odds_lead = _nfl_prop_odds_newer_than_artifact(season, week, artifact_path)
        if odds_lead is not None:
            since_launch = _seconds_since_season_projection_launch(
                "nfl_props", season=season, week=week,
            )
            cooldown = float(_season_projection_relaunch_cooldown_seconds())
            if since_launch is not None and since_launch < cooldown:
                decision_reason = (
                    f"odds_newer_relaunched_recently odds_lead_seconds={int(odds_lead)} "
                    f"since_launch_seconds={int(since_launch)} cooldown_seconds={int(cooldown)}"
                )
            else:
                should_launch = True
                decision_reason = (
                    f"odds_newer odds_lead_seconds={int(odds_lead)} overriding[{decision_reason}]"
                )

    # A MISSING ARTIFACT IS REBUILT WHEN ITS ODDS ARRIVE, NOT A DAY LATER
    # `[2026-10-06, lane nfl-prop-missing-odds-relaunch]`.
    #
    # The override above rewrites only `artifact_fresh`, and it compares odds to
    # the ARTIFACT -- which a refused build never wrote. Measured on the fleet
    # 2026-10-06: wk5's first build at 03:39:01Z REFUSED `zero_sim_rows
    # odds_rows=0` (the week's capture did not exist yet); the capture held 777
    # rows by 05:12:59Z; and `artifact_missing_after_launch interval_seconds=86400`
    # held every tick until a manual publish at 15:09Z created the file -- ~10 h
    # of a board with no wk5 projections, and 24 h without that publish.
    #
    # So compare the odds to the LAST LAUNCH instead: a capture written after the
    # refused launch is exactly the input that launch lacked. Same cooldown as
    # the two overrides above (`#389`). While the cooldown holds, the reason is
    # left as `artifact_missing_after_launch` so its rate-limited log line keeps
    # firing -- a held relaunch must not go quiet.
    if not should_launch and decision_reason.startswith("artifact_missing_after_launch"):
        since_launch = _seconds_since_season_projection_launch(
            "nfl_props", season=season, week=week,
        )
        odds_lead = _nfl_prop_odds_newer_than_launch(season, week, since_launch)
        cooldown = float(_season_projection_relaunch_cooldown_seconds())
        if odds_lead is not None and since_launch is not None and since_launch >= cooldown:
            should_launch = True
            decision_reason = (
                f"odds_newer_than_launch odds_lead_seconds={int(odds_lead)} "
                f"overriding[{decision_reason}]"
            )

    if not should_launch:
        _log_season_projection_skip("nfl_props", decision_reason)
        return False

    print(
        f"[refresh_worker] NFL_PROP_PROJECTION_LAUNCHING season={season} week={week} "
        f"reason={decision_reason}",
        flush=True,
    )
    try:
        process = subprocess.Popen(_nfl_prop_projection_script_args(season, week))
    except Exception as exc:  # noqa: BLE001 -- never fatal to the tick loop
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-launch NFL prop-projection build (season={season} week={week}): {type(exc).__name__}: {exc}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False
    # THE PID IS POSITIONAL AND LOAD-BEARING. `#389`'s backstop answers "when
    # did we last LAUNCH this target?" when the artifact cannot answer, and
    # `_season_projection_process_still_running` reads the recorded pid to
    # decide whether a run is already in flight. Omitting it -- which the first
    # cut of this function did -- would have raised TypeError on the very first
    # launch, inside a `try` that only wraps Popen, i.e. it would have crashed
    # the tick rather than the launch.
    _record_season_projection_launch(
        "nfl_props", int(getattr(process, "pid", 0) or 0), season=season, week=week
    )
    return True


def _launch_autorun_season_projections(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """Real per-week Monte Carlo projection generation for NFL/NCAAF --
    added this session, mirrors the shape of every other autorun here
    exactly (env-gated off by default, staleness via _file_age_seconds,
    same as MLB's autorun above). Unlike the odds-pipeline autoruns, this
    calls the generation scripts directly via subprocess (launch_refresh_run
    is specifically the odds-refresh orchestrator's own dispatcher, not a
    generic script launcher -- confirmed by reading it before reusing it
    would have been wrong here). Claims and launches at most one sport per
    tick, same "one job per invocation" spirit as every sibling autorun --
    the next tick picks up whichever sport is still stale."""
    if not _season_projection_auto_refresh_enabled():
        return False
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    season = football_season()  # the season the date belongs to: Jan/Feb are still the previous season (football_season.py)

    for sport in _SEASON_PROJECTION_SPORTS:
        if sport not in active:
            continue
        if _season_projection_process_still_running(sport):
            continue
        week = _season_projection_target_week(sport, season)
        if week is None:
            continue
        artifact_path = _season_projection_artifact_path(sport, season, week)
        # `#389`: shared with the preseason autorun below -- both had the same
        # permissive-on-unknown guard, and fixing only the one you can see is
        # how the defect survives.
        should_launch, decision_reason = _season_projection_should_launch(
            sport, artifact_path, season=season, week=week,
        )
        if not should_launch:
            _log_season_projection_skip(sport, decision_reason)
            continue
        print(
            f"[refresh_worker] SEASON_PROJECTION_LAUNCHING sport={sport} season={season} "
            f"week={week} reason={decision_reason}",
            flush=True,
        )

        try:
            process = subprocess.Popen(_season_projection_script_args(sport, season, week))
        except Exception as exc:
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="error",
                detail=f"Failed to auto-launch {sport} season-projection refresh (season={season} week={week}): {type(exc).__name__}: {exc}",
                ran_job=False,
                latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
                refresh_cycle=refresh_cycle,
            )
            continue

        _record_season_projection_launch(sport, int(getattr(process, "pid", 0) or 0), season=season, week=week)
        _record_season_projection_in_sim_ledger(
            sport, season=season, week=week,
            started_at=datetime.utcnow().isoformat(timespec='seconds') + 'Z',
            pid=int(getattr(process, "pid", 0) or 0),
        )
        refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="launched",
            detail=f"Auto-launched {sport} season-projection refresh (season={season} week={week}) because the artifact was stale/missing.",
            ran_job=True,
            run_exit_code=None,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            launch_pid=int(getattr(process, "pid", 0) or 0) or None,
            refresh_cycle=refresh_cycle,
        )
        return True

    return False


# ---------------------------------------------------------------------------
# NFL preseason autorun -- a separate, parallel job from
# _launch_autorun_season_projections above. Deliberately its own function
# rather than a third entry in _SEASON_PROJECTION_SPORTS: preseason has its
# own week domain (1-4, real-schedule-driven via preseason_target_week()),
# its own artifact filename prefix (smartsim2_preseason_projections_*), and
# its own generation script (generate_smartsim2_nfl_preseason_projections.py)
# -- interleaving it into the regular-season sport loop would risk the same
# "unsafe to interleave preseason into the regular-season domain" mistake
# that preseason_projection.py's own docstring already warns about.
# Env-gated independently (SEASON_PROJECTION_ENABLE_REFRESH_WORKER_
# PRESEASON_AUTORUN, default OFF) so turning on the regular-season autorun
# does not silently also start firing preseason runs, and uses its own
# "nfl_preseason" sport key throughout (a distinct PID-guard status file
# from the regular-season "nfl" key) so the two autoruns never block each
# other or race on the same launch-state file.
# ---------------------------------------------------------------------------

_PRESEASON_PROJECTION_SPORT_KEY = "nfl_preseason"


def _season_projection_preseason_auto_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("SEASON_PROJECTION_ENABLE_REFRESH_WORKER_PRESEASON_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _preseason_projection_target_week(season: int) -> int | None:
    from syndicate.features.nfl.sources import preseason_target_week

    return preseason_target_week(season)


def _preseason_projection_artifact_path(season: int, week: int) -> Path:
    # `#389` follow-up: same shared resolver as the generator. See
    # _season_projection_artifact_path above.
    from syndicate.features.nfl.sources import nfl_artifact_output_root
    
    return nfl_artifact_output_root() / f"smartsim2_preseason_projections_{season}_wk{week}.csv"


def _preseason_projection_script_args(season: int, week: int) -> list[str]:
    script_path = Path(__file__).resolve().parent / "generate_smartsim2_nfl_preseason_projections.py"
    return [sys.executable, str(script_path), "--season", str(season), "--week", str(week)]


def _launch_autorun_preseason_projections(
    *,
    latest_manifest_path: Path,
    worker_status_path: Path,
    refresh_cycle: dict[str, int],
) -> bool:
    """NFL preseason's own Monte Carlo projection autorun -- mirrors
    _launch_autorun_season_projections's shape (env-gated off by default,
    staleness via _file_age_seconds, an "already running" PID guard via the
    same _season_projection_process_still_running/_record_season_projection_launch
    helpers keyed on _PRESEASON_PROJECTION_SPORT_KEY, direct subprocess.Popen
    dispatch) but scoped to the real preseason schedule/week domain and
    artifact instead of the regular-season one."""
    if not _season_projection_preseason_auto_refresh_enabled():
        return False
    selected_date = central_today_iso()
    active = {item.strip().lower() for item in _active_sports_for_date(selected_date).split(",") if item.strip()}
    if "nfl" not in active:
        return False
    if _season_projection_process_still_running(_PRESEASON_PROJECTION_SPORT_KEY):
        return False

    season = football_season()  # same rule as the regular-season autorun
    week = _preseason_projection_target_week(season)
    if week is None:
        return False

    artifact_path = _preseason_projection_artifact_path(season, week)
    # `#389`: same decision as the regular-season autorun above.
    should_launch, decision_reason = _season_projection_should_launch(
        _PRESEASON_PROJECTION_SPORT_KEY, artifact_path, season=season, week=week,
    )
    if not should_launch:
        _log_season_projection_skip(_PRESEASON_PROJECTION_SPORT_KEY, decision_reason)
        return False
    print(
        f"[refresh_worker] SEASON_PROJECTION_LAUNCHING sport={_PRESEASON_PROJECTION_SPORT_KEY} "
        f"season={season} week={week} reason={decision_reason}",
        flush=True,
    )

    try:
        process = subprocess.Popen(_preseason_projection_script_args(season, week))
    except Exception as exc:
        _write_worker_status(
            worker_status_path=worker_status_path,
            latest_manifest_path=latest_manifest_path,
            state="error",
            detail=f"Failed to auto-launch nfl preseason season-projection refresh (season={season} week={week}): {type(exc).__name__}: {exc}",
            ran_job=False,
            latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
            refresh_cycle=refresh_cycle,
        )
        return False

    _record_season_projection_launch(
        _PRESEASON_PROJECTION_SPORT_KEY, int(getattr(process, "pid", 0) or 0), season=season, week=week,
    )
    _record_season_projection_in_sim_ledger(
        _PRESEASON_PROJECTION_SPORT_KEY, season=season, week=week,
        started_at=datetime.utcnow().isoformat(timespec='seconds') + 'Z',
        pid=int(getattr(process, "pid", 0) or 0),
    )
    refresh_cycle["claimed_count"] = int(refresh_cycle.get("claimed_count") or 0) + 1
    _write_worker_status(
        worker_status_path=worker_status_path,
        latest_manifest_path=latest_manifest_path,
        state="launched",
        detail=f"Auto-launched nfl preseason season-projection refresh (season={season} week={week}) because the artifact was stale/missing.",
        ran_job=True,
        run_exit_code=None,
        latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
        launch_pid=int(getattr(process, "pid", 0) or 0) or None,
        refresh_cycle=refresh_cycle,
    )
    return True


def _diag_log_all_process_memory(stage: str) -> None:
    # Temporary boot-crash diagnostic: the worker has been OOM-killed (2GB
    # limit) within seconds-to-minutes of boot even with the MLB daily-sim
    # subprocess trigger disabled, so the cause is either a boot-time cost in
    # this process itself or a surviving detached subprocess (sim jobs are
    # launched with start_new_session=True specifically so they outlive a
    # worker restart -- see _launch_mlb_daily_sim) that isn't visible in this
    # process's own memory. log_all_process_memory enumerates every process
    # in the container (via /proc, falling back to psutil) with RSS, so this
    # settles it directly instead of guessing further. Remove once resolved.
    #
    # #327. THIS FUNCTION USED TO CALL `log_all_process_memory`, WHICH WRITES
    # STDERR ONLY. Its identically-named twin in pipeline/intelligence_state.py
    # also persisted to the ring buffer behind
    # /api/ops/intelligence/memory-diagnostics, and nothing at either call site
    # showed the difference. Measured 2026-08-10, 15:59-16:38Z: 172 pid-38
    # samples in the logs against 39 in the ring buffer, and the missing 77%
    # carried the highest values -- `post_mlb_sim_tick` (called at :2306 below)
    # peaked at 1867.4MB where the visible stages topped out at 1044.1MB. The
    # single largest memory excursion on this service was invisible to the
    # instrument built to find memory excursions.
    #
    # Both are now one implementation in memory_observability. Anything that
    # must be readable from WEB has to go through `log_and_persist_process_memory`
    # -- refresh-worker has no HTTP server of its own.
    try:
        from syndicate.features.shared.memory_observability import log_and_persist_process_memory

        log_and_persist_process_memory(stage)
    except Exception as exc:
        print(f"[refresh_worker] DIAG_MEMORY_LOG_FAILED stage={stage} {type(exc).__name__}: {exc}", flush=True)
    _diag_log_malloc_arena(stage)
    _diag_log_allocation_sites(stage)


# `#423` step 1. Rides on the stage calls above rather than a timer of its own,
# deliberately: `#241` is on record as a worker whose PERIODIC work caused a
# production restart loop, and this process already reaches its ceiling every
# ~1.1h. No new cadence is introduced, and the arena reading lands at the same
# instant as the RSS reading it has to be compared against.
#
# WHY IT IS RATE LIMITED ANYWAY. glibc's `malloc_info` walks each arena's bins
# to total them, so its cost rises with the number of free chunks -- i.e. it is
# most expensive in exactly the fragmented state we are trying to catch. 120s
# makes even a pathological 50ms call a 0.04% duty cycle. It has not been
# measured on this heap; if `MALLOC_ARENA` lines ever correlate with a stall,
# that is the first thing to suspect.
#
# Kill switch is `SYNDICATE_ARENA_DIAG=0`, but note an env change needs a deploy
# to take effect on Render -- a rollback is the faster stop.
_ARENA_DIAG_LAST: dict[str, float] = {"at": 0.0}
_ARENA_DIAG_MIN_INTERVAL_SECONDS = 120.0


def _diag_log_malloc_arena(stage: str) -> None:
    """Emit one glibc arena reading, at most every 120s. Never raises."""
    try:
        if str(os.environ.get("SYNDICATE_ARENA_DIAG") or "").strip() == "0":
            return
        now = time.time()
        if now - _ARENA_DIAG_LAST["at"] < _ARENA_DIAG_MIN_INTERVAL_SECONDS:
            return
        _ARENA_DIAG_LAST["at"] = now

        from syndicate.features.shared.memory_observability import malloc_arena_snapshot

        snapshot = malloc_arena_snapshot()
        if not snapshot:
            return  # off glibc, or unreadable -- MALLOC_INFO_INIT already said why
        # Same reason as TRACEMALLOC_SITES below: without a pid, a supervisor
        # reading and a 35MB child reading look identical.
        print(
            f"[refresh_worker] MALLOC_ARENA stage={stage} pid={os.getpid()} "
            + json.dumps(snapshot, sort_keys=True),
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 - a diagnostic must never stop the worker
        print(f"[refresh_worker] MALLOC_ARENA_FAILED stage={stage} "
              f"{type(exc).__name__}: {exc}", flush=True)


# `#423` step 2. Rate limited FIVE times as long as the arena reading, and for a
# different reason: `take_snapshot()` walks every traced block, so its cost
# scales with the leak itself -- it is most expensive exactly when the process
# is largest. 600s makes even a pathological second-long snapshot a 0.17% duty
# cycle. Inert unless SYNDICATE_TRACEMALLOC_DIAG is on, so the default path
# costs one dict lookup.
_TRACEMALLOC_DIAG_LAST: dict[str, float] = {"at": 0.0}
_TRACEMALLOC_DIAG_MIN_INTERVAL_SECONDS = 600.0


def _diag_log_allocation_sites(stage: str) -> None:
    """Emit traced-vs-anon and the largest sites. Never raises."""
    try:
        from syndicate.features.shared.memory_observability import (
            allocation_snapshot,
            allocation_tracing_enabled,
        )

        if not allocation_tracing_enabled():
            return
        now = time.time()
        if now - _TRACEMALLOC_DIAG_LAST["at"] < _TRACEMALLOC_DIAG_MIN_INTERVAL_SECONDS:
            return
        _TRACEMALLOC_DIAG_LAST["at"] = now

        snapshot = allocation_snapshot()
        if not snapshot:
            return  # not tracing -- TRACEMALLOC_INIT already said why
        # `#423`. THE PID IS NOT DECORATION. 5 of the first 6 readings came
        # from short-lived CHILD processes (anon ~70MB, top site pure import
        # machinery) and only one caught pid 39, the process that actually
        # accumulates -- indistinguishable in the log because the payload
        # carried no pid. That is the same defect that wasted time on
        # LIVE_ODDS_WORKER_MEMORY earlier the same night.
        print(
            f"[refresh_worker] TRACEMALLOC_SITES stage={stage} pid={os.getpid()} "
            + json.dumps(snapshot, sort_keys=True),
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 - a diagnostic must never stop the worker
        print(f"[refresh_worker] TRACEMALLOC_SITES_FAILED stage={stage} "
              f"{type(exc).__name__}: {exc}", flush=True)


_BOOK_GRID_LAST_RUN: dict[str, float] = {}


def _book_grid_live_refresh_interval_seconds() -> int:
    """Rebuild cadence while a game is actually live.

    120s, and ADAPTIVE rather than standing, which is the whole point. The board
    was rebuilding every 600s, so a live board could be nine minutes behind the
    market no matter how fast capture ran or how often the page polled -- this
    interval was the binding constraint on live freshness, sitting between a 60s
    capture and a 60s page poll and throwing most of both away.

    NOT applied all day. Measured 2026-08-11 00:0xZ, refresh-worker sat at
    **3,211MB of 4,096** -- 885MB raw headroom, the highest reading of the night
    and above the ~2,884MB plateau. A standing 5x increase in periodic work at
    that level is `#241` exactly: that lane caused a production restart loop by
    adding worker work that looked affordable. Tying the fast cadence to live
    games bounds the extra cost to the window where it buys something, and the
    slate is the thing that ends it.

    Costs, from tonight rather than from assumption: the MLB builder alone peaks
    211.5MB / 18.0s on the full shard, and a whole tick measured +245MB.
    """
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_LIVE_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        return max(60, int(raw))
    except ValueError:
        return 120


def _book_grid_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_BOOK_GRID_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        # An explicit override wins and DISABLES the adaptive path entirely --
        # someone pinning this value is answering the cadence question by hand,
        # and having the worker quietly speed up underneath that would make the
        # setting a lie.
        return max(60, int(raw_value))
    except ValueError:
        # 10 minutes. The shard is a per-day accumulator (measured 2026-08-09:
        # 0.9MB a few hours in, 207MB by end of day) and the grid is a research
        # surface, not a live-price feed -- rebuilding it every tick would be
        # the "worker periodic work is never free" mistake (#241 caused a
        # production restart loop that way).
        #
        # ...except while a game is live, where a 10-minute-old board is wrong
        # rather than merely stale. The flag is set by the PREVIOUS tick from the
        # grid it just built, so this needs no extra probe and cannot be fooled
        # by the liveness gate that spent 91 minutes returning False tonight
        # (`#339`). If the last tick saw a live game, run fast.
        if _BOOK_GRID_LAST_RUN.get("any_live"):
            return _book_grid_live_refresh_interval_seconds()
        return 600


# How much slower forward dates rebuild than today. 6x the main interval: a
# fixture four days out is not repriced on a ten-minute timescale, and today's
# board -- the one anyone is actually betting -- keeps the fast cadence.
_BOOK_GRID_FORWARD_INTERVAL_MULTIPLE = 6

# LEVER 2b of lane `live-inplay-board-cadence` `[2026-09-21, user decision "start on b"]`.
# While ANY game is live the tick runs at the live cadence, and it used to rebuild EVERY
# sport's today-grid at that cadence. Measured on 2026-09-20's live windows (44 ticks): a
# tick takes ~80 s median (p90 156 s), one sport after another, and the gap between ticks
# is ~150 s; in one tick NCAAF spent 17 s on a grid with nothing live. So on the live
# cadence, a sport with nothing live and nothing starting soon is rebuilt on the NON-live
# cadence instead (600 s, the same interval the whole tick uses when nothing is live).
# Less work, never more. A sport is always rebuilt when it was live last tick, when one of
# its games starts within the lead or should already have started, or when it has not been
# built today.
_BOOK_GRID_NONLIVE_SPORT_INTERVAL_SECONDS = 600
_BOOK_GRID_SPORT_STATE: dict[str, dict[str, Any]] = {}


def _book_grid_skip_nonlive_enabled() -> bool:
    """Kill switch: `SYNDICATE_BOOK_GRID_SKIP_NONLIVE_SPORTS=off` rebuilds every sport every tick again."""
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_SKIP_NONLIVE_SPORTS") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _book_grid_nonlive_lead_seconds() -> int:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_NONLIVE_LEAD_SECONDS") or "").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 900


def _book_grid_live_cadence_active() -> bool:
    """True when this tick runs on the ADAPTIVE live cadence. An explicit
    `SYNDICATE_BOOK_GRID_REFRESH_INTERVAL_SECONDS` pin answers the cadence by hand, and
    this never skips work under it."""
    try:
        int(str(os.environ.get("SYNDICATE_BOOK_GRID_REFRESH_INTERVAL_SECONDS") or "").strip())
        return False
    except ValueError:
        return bool(_BOOK_GRID_LAST_RUN.get("any_live"))


def _book_grid_sport_state_from_payload(payload: Mapping[str, Any], now: float) -> dict[str, Any]:
    """{"live": any row's game is live, "next_start": earliest kickoff not yet live or over}.

    A kickoff up to 30 minutes in the PAST still counts as upcoming when its game is not
    marked live or final: the live flag lags the clock, and those are exactly the
    first-quarter minutes the lane exists for.
    """
    live = False
    next_start: float | None = None
    for row in payload.get("rows") or []:
        game = row.get("game") if isinstance(row, Mapping) else None
        state = str(game.get("state") or "").strip().lower() if isinstance(game, Mapping) else ""
        if state == "live":
            live = True
            continue
        if state in {"final", "post", "completed"}:
            continue
        try:
            kickoff = datetime.fromisoformat(str(row.get("commence_time") or "").replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            continue
        if kickoff >= now - 1800 and (next_start is None or kickoff < next_start):
            next_start = kickoff
    return {"live": live, "next_start": next_start}


def _book_grid_sport_starting_soon(info: Mapping[str, Any] | None, now: float) -> bool:
    nxt = (info or {}).get("next_start")
    return nxt is not None and now >= float(nxt) - _book_grid_nonlive_lead_seconds()


def _book_grid_sport_due_today(sport: str, selected_date: str, now: float, *, live_cadence: bool) -> tuple[bool, str]:
    """Whether this tick rebuilds `sport`'s TODAY grid, and why. Always True off the live cadence."""
    if not live_cadence:
        return True, "all_due"
    if not _book_grid_skip_nonlive_enabled():
        return True, "skip_off"
    info = _BOOK_GRID_SPORT_STATE.get(sport)
    if not info or info.get("date") != selected_date:
        return True, "not_built_today"
    if info.get("live"):
        return True, "live"
    if _book_grid_sport_starting_soon(info, now):
        return True, "starting_soon"
    if now - float(info.get("built_at") or 0.0) >= _BOOK_GRID_NONLIVE_SPORT_INTERVAL_SECONDS:
        return True, "nonlive_interval_elapsed"
    return False, "not_live"


# PRICE ON PULL `[2026-11-11, lane live-price-on-pull, todo #786; user: "do we need to get game lines
# more often on live games to align with live resim timing", then "Do this task here"]`.
#
# The live join prices a quote only up to 120 s old for ncaab/wncaab/nba/ncaaf (`0f6e4a723`), and this
# tick -- the one that prices live lines, by rebuilding the grid and its in-play overlay -- ran on its
# own 120 s clock (~80 s per tick, one sport after another) while live-odds-worker pulls quotes on
# ANOTHER clock (NCAAB launches ~133 s, captures ~243 s apart). Nothing tied the two, so a pull often
# landed just after a build and waited out a whole tick. Measured 2026-11-11 19:5xZ on the served
# board: NCAAB overlay rows had last been SEEN a median 136 s before their build while the book had
# moved only 19 s before that look -- our lag, not the market's -- and from 18:11Z the join refused
# 320 of 570 non-segment NCAAB evaluations (WNCAAB 281 of 433) as `quote_older_than_live_pricing_ceiling`.
#
# So between ticks, every main-loop pass (~37 s median, p90 77 s) checks the sports that were LIVE at
# their last build: one whose quote shard (or its `.state.json` last-seen sidecar, rewritten on every
# flush) changed after that build read its quotes is rebuilt now, alone. Measured cost: one NCAAB grid
# build 2.9 s / 1,107 rows, the overlay 122 ms -- one extra build per pull for a live sport.
#   - QUIET: the shard must be untouched for 5 s, so a pull still flushing is not read half-written.
#   - MIN GAP: 30 s between two builds of one sport, whatever the shard does.
#   - Only today's sports that were live at their last build; never a forward or previous date.
#   - The regular tick is unchanged: same clock, same sports, same liveness bookkeeping.
# Off switch: SYNDICATE_BOOK_GRID_PRICE_ON_PULL=off (the fixed clock only, as before). Default ON: the
# fleet derives role env only at `up`, so a default-off switch could not be turned on without a full
# restart (the NCAAB in-play lane's precedent).
_BOOK_GRID_PRICE_ON_PULL_QUIET_SECONDS = 5.0
_BOOK_GRID_PRICE_ON_PULL_MIN_GAP_SECONDS = 30.0


def _book_grid_price_on_pull_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_PRICE_ON_PULL") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _book_grid_shard_mtime(sport: str, day: str) -> float | None:
    """When `sport`'s quote shard for `day` last changed: the newer of the `.jsonl` and its
    `.state.json` sidecar. None when neither exists -- unknown is never "new quotes"."""
    from syndicate.features.shared.odds_book_quotes import book_quotes_path

    path = book_quotes_path(sport, day)
    candidates = [path]
    if path.name.endswith(".jsonl"):
        candidates.append(path.with_name(path.name[: -len(".jsonl")] + ".state.json"))
    stamps: list[float] = []
    for candidate in candidates:
        try:
            stamps.append(candidate.stat().st_mtime)
        except OSError:
            continue
    return max(stamps) if stamps else None


# A SLOW SPORT GETS A SLOWER SCHEDULE (todo #790 option (c); user 2026-11-13 "Slower NBA schedule", lane
# book-grid-overlay-starvation).
#
# This tick builds every due sport one after another, and the next tick starts only after the last one.
# So one slow sport sets EVERY sport's live cadence. Measured 2026-11-11 with NBA live: the NBA grid + in-play
# overlay took 94-234 s, the tick gap went 65 -> 307 s, the NCAAB overlay went 292 s between builds, and web
# dropped it as stale (`stale_371s`). Building NBA LAST would not change that: the next tick still waits for it.
#
# So a sport whose last today-build (grid + overlay, timed below) took SLOW_SPORT_SECONDS or more is skipped
# on the regular tick right after the one that built it: every other tick. The ticks in between are short,
# and the other sports keep their cadence. A slow sport also never takes the price-on-pull path, which would
# hold the main loop the same way. A fast sport is never affected, so this is inert once the overlay is
# cheap (`019b5d15d`, same todo: 341 -> 27 s for 2,000 NBA cards in replay).
#
# Every other TICK, not a time gap: a slow build makes its own tick long, so a time gap would already have
# elapsed by the next tick (234 s on 11-11). The cost lands on the slow sport: its overlay is rewritten about
# half as often, and web drops an overlay older than 360 s.
# A skipped sport that was live still counts as live, so the tick keeps the live cadence.
#   SYNDICATE_BOOK_GRID_SLOW_SPORT_SECONDS  the threshold (default 45; college grids build in ~3 s)
#   SYNDICATE_BOOK_GRID_SLOW_SPORT_SCHEDULE=off  every due sport every tick, as before
_BOOK_GRID_SLOW_SPORT_SECONDS_DEFAULT = 45.0


def _book_grid_slow_sport_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_SLOW_SPORT_SCHEDULE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _book_grid_slow_sport_seconds() -> float:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_SLOW_SPORT_SECONDS") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return _BOOK_GRID_SLOW_SPORT_SECONDS_DEFAULT
    return value if value > 0 else _BOOK_GRID_SLOW_SPORT_SECONDS_DEFAULT


def _book_grid_sport_is_slow(info: Mapping[str, Any] | None) -> bool:
    """Its last today-build took the threshold or more. Unknown (never timed) is not slow."""
    if not _book_grid_slow_sport_enabled() or not info:
        return False
    try:
        return float(info.get("build_seconds")) >= _book_grid_slow_sport_seconds()
    except (TypeError, ValueError):
        return False


def _book_grid_slow_sport_deferred(sport: str, selected_date: str, tick_seq: int) -> bool:
    """Skip a slow sport on the regular tick right after the one that built it."""
    info = _BOOK_GRID_SPORT_STATE.get(sport)
    if not info or info.get("date") != selected_date or not _book_grid_sport_is_slow(info):
        return False
    return info.get("built_tick") == tick_seq - 1


# Clock for timing a sport's build; a module attribute so a test can drive it.
_book_grid_build_clock = time.perf_counter


# LIVE FIRST, BACKGROUND UNDER A BUDGET (todo #803, lane book-grid-live-first; user 2026-11-14: "we need a solve
# for this", about live callouts already 4-5 min old on the rail).
#
# One round built every due grid one after another: the live sports, today's pre-game sports (every 600 s),
# the next days' grids (every 6x the interval) and yesterday's. The live sports' prices -- the in-play overlay
# the rail reads -- waited for all of it. Measured on the fleet 2026-11-14 19:00-20:13Z (BOOK_GRID_TICK): live
# work alone took 20-40 s a round, and every long gap between live repricings was a round that also built
# background work -- today's pre-game NBA / NFL / soccer 54-110 s (20:08:42Z: soccer 86 s, NFL 17 s), the next
# days' grids ~170 s on 20:13:00Z (outside `build_seconds`, which counts today only), and yesterday's grids
# after each restart (5-minute holes at 19:33:58Z and 19:59:55Z). Gaps between rounds reached 221-329 s.
#
# So while games are live (the live cadence, or the first round after a start, when liveness is not yet known),
# a round builds its FOREGROUND first -- today's sports that are live, starting soon, or not yet built today,
# plus explicitly requested rebuilds -- and puts BACKGROUND work in a queue: today's sports due only because
# their 600 s elapsed, yesterday, and the next days. After the foreground, the round drains the queue until
# BACKGROUND_BUDGET_SECONDS is spent, always at least one job, so the queue always moves and nothing is dropped
# (each pair is queued once; a queued pair the foreground builds leaves the queue). Price-on-pull passes are
# unchanged and never drain the queue. The queue is cleared when the date rolls.
#
# And a restart no longer rebuilds yesterday when every one of yesterday's grids was already written after the
# date rolled (`_book_grid_previous_rebuilt_on_disk`): the in-memory marker is lost on a restart, the files are
# not.
#
#   SYNDICATE_BOOK_GRID_BACKGROUND_BUDGET_SECONDS  background seconds per round (default 20)
#   SYNDICATE_BOOK_GRID_LIVE_FIRST=off  one sequential pass of every due grid, and the in-memory yesterday
#                                       marker only, as before
_BOOK_GRID_BACKGROUND_BUDGET_SECONDS_DEFAULT = 20.0
_BOOK_GRID_BACKGROUND_QUEUE: list[tuple[str, str]] = []
_BOOK_GRID_SPORTS = ("mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "soccer")


# REACT TO LIVE PULLS WHENEVER THE MAIN THREAD IS FREE (todo #803, lane book-grid-pull-react; user 2026-11-14
# "Yes, build it").
#
# Price-on-pull (above) was looked for once per main-loop pass, at the grid step. The pass also runs the live
# re-sims (the NCAAF one 25-30 s, synchronous) and then sleeps `poll_seconds` (30 s), so a pull that landed
# during any of that waited for the next pass. Measured on the fleet 2026-11-14: a pull waited a median 38-59 s
# (afternoon) and 61-103 s (evening, NBA live) before its prices were in the in-play overlay, price-on-pull fired
# only 4 times per sport in the evening window, and about half the pulls were overtaken by the next one before any
# build read them. A replay of reacting whenever the thread is free gave afternoon NCAAF 59 -> 28 s, evening
# 75 -> 52 s, at +22-25% main-thread build time.
#
# So the loop now also looks (a) in its sleep, every PULL_REACT_STEP_SECONDS, and (b) once right after the live
# re-sims. Each look is a PRICE-ON-PULL PASS ONLY (`_run_book_grid_artifact_tick(pull_only=True)`): it never starts
# a regular round, and costs a stat() per live sport when nothing landed. The sleep still ends on time, so the
# loop's other steps keep their pace. The 5 s quiet window and the 30 s per-sport gap of price-on-pull still hold.
#
# (b's cost offset) A regular round skips a live sport that a price-on-pull pass rebuilt in the last
# ROUND_SKIP_FRESH_SECONDS (45): that build already priced its latest pull with the latest live projections.
# The skipped sport still counts as live, so the round keeps the live cadence.
#   SYNDICATE_BOOK_GRID_PULL_REACT=off  look once per pass at the grid step, as before
#   SYNDICATE_BOOK_GRID_ROUND_SKIP_FRESH_SECONDS  (default 45; 0 = never skip)
_BOOK_GRID_PULL_REACT_STEP_SECONDS = 2.0
_BOOK_GRID_ROUND_SKIP_FRESH_SECONDS_DEFAULT = 45.0


def _book_grid_pull_react_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_PULL_REACT") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"} and _book_grid_price_on_pull_enabled()


def _book_grid_round_skip_fresh_seconds() -> float:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_ROUND_SKIP_FRESH_SECONDS") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return _BOOK_GRID_ROUND_SKIP_FRESH_SECONDS_DEFAULT
    return value if value >= 0 else _BOOK_GRID_ROUND_SKIP_FRESH_SECONDS_DEFAULT


def _book_grid_repriced_on_pull_recently(sport: str, now: float) -> bool:
    """A price-on-pull pass (not a round: `built_tick` None) read `sport`'s quotes less than ROUND_SKIP_FRESH_SECONDS
    ago. 0 seconds disables the skip.

    Measured from `quotes_read_at`, when the build read the shard, not `built_at`. `built_at` is the PASS's start,
    shared by every sport the pass builds. On the fleet 2026-11-15 03:22Z, a pass built NCAAB (56 s), NCAAF (30 s) and
    NHL (9 s), so NHL's quotes were read ~86 s after `built_at`. The next round, ~30 s after that read, rebuilt all
    three, because measured from `built_at` every one of them was past 45 s."""
    fresh = _book_grid_round_skip_fresh_seconds()
    info = _BOOK_GRID_SPORT_STATE.get(sport) or {}
    if fresh <= 0 or not info or "built_tick" not in info or info.get("built_tick") is not None:
        return False
    read_at = info.get("quotes_read_at")
    return now - float(read_at if read_at is not None else (info.get("built_at") or 0.0)) < fresh


def _book_grid_pull_check(stage: str) -> dict[str, Any] | None:
    """A price-on-pull pass now, if a live sport's quotes just landed -- never a regular round. Prints its
    BOOK_GRID_TICK (with `pull_react` naming where the loop looked). Never raises."""
    if not _book_grid_pull_react_enabled():
        return None
    try:
        meta = _run_book_grid_artifact_tick(pull_only=True)
    except Exception as exc:
        print(f"[refresh_worker] BOOK_GRID_TICK_ERROR stage={stage} {type(exc).__name__}: {exc}", flush=True)
        return None
    if meta:
        meta["pull_react"] = stage
        print(f"[refresh_worker] BOOK_GRID_TICK {json.dumps(meta, sort_keys=True, default=str)}", flush=True)
    return meta


# Module attributes so a test can drive the reacting sleep.
_pull_react_monotonic = time.monotonic
_pull_react_sleep = time.sleep


def _sleep_reacting_to_live_pulls(seconds: float) -> None:
    """Sleep `seconds`, looking for a new live pull every PULL_REACT_STEP_SECONDS while games are live. Ends at the
    same deadline as a plain sleep (a pass run inside it uses up sleep time, it does not add to the loop's pace)."""
    if not _book_grid_pull_react_enabled() or not _BOOK_GRID_LAST_RUN.get("any_live"):
        _pull_react_sleep(seconds)
        return
    deadline = _pull_react_monotonic() + max(0.0, float(seconds))
    while True:
        left = deadline - _pull_react_monotonic()
        if left <= 0:
            return
        _pull_react_sleep(min(_BOOK_GRID_PULL_REACT_STEP_SECONDS, left))
        if _pull_react_monotonic() >= deadline:
            return
        _book_grid_pull_check("sleep")


def _book_grid_live_first_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_LIVE_FIRST") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _book_grid_background_budget_seconds() -> float:
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_BACKGROUND_BUDGET_SECONDS") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return _BOOK_GRID_BACKGROUND_BUDGET_SECONDS_DEFAULT
    return value if value >= 0 else _BOOK_GRID_BACKGROUND_BUDGET_SECONDS_DEFAULT


def _book_grid_is_background_job(build_date: str, selected_date: str, reason: str | None,
                                 rebuild_only: Mapping[str, Any]) -> bool:
    """Background: another date (yesterday, the next days) unless explicitly requested, or a today sport due
    only because its non-live interval elapsed. Everything else is foreground."""
    if build_date != selected_date:
        return build_date not in rebuild_only
    return reason == "nonlive_interval_elapsed"


def _book_grid_previous_rebuilt_on_disk(previous_date: str, selected_date: str) -> bool:
    """Every sport with a quote shard for `previous_date` has a grid written after `selected_date` began
    (Central midnight): the rebuild the in-memory marker would have recorded. False when unsure."""
    from zoneinfo import ZoneInfo

    from syndicate.features.shared.book_grid_artifact import book_grid_artifact_path
    from syndicate.features.shared.odds_book_quotes import book_quotes_path

    try:
        start = date.fromisoformat(selected_date)
        rollover = datetime(start.year, start.month, start.day, tzinfo=ZoneInfo("America/Chicago")).timestamp()
    except (TypeError, ValueError):
        return False
    found = False
    for sport in _BOOK_GRID_SPORTS:
        try:
            if not book_quotes_path(sport, previous_date).is_file():
                continue
            if book_grid_artifact_path(sport, previous_date).stat().st_mtime < rollover:
                return False
        except OSError:
            return False
        found = True
    return found


def _book_grid_sports_with_new_live_quotes(selected_date: str, now: float) -> list[str]:
    """Today's sports, LIVE at their last build, whose shard changed after that build read it."""
    if not _book_grid_price_on_pull_enabled():
        return []
    due: list[str] = []
    for sport, info in sorted(_BOOK_GRID_SPORT_STATE.items()):
        if info.get("date") != selected_date or not info.get("live"):
            continue
        if _book_grid_sport_is_slow(info):
            continue  # a slow sport builds on its own schedule only (#790): on pull it would hold the loop
        built_at = float(info.get("built_at") or 0.0)
        if now - built_at < _BOOK_GRID_PRICE_ON_PULL_MIN_GAP_SECONDS:
            continue
        read_at = float(info.get("quotes_read_at") or built_at)
        changed = _book_grid_shard_mtime(sport, selected_date)
        if changed is None or changed <= read_at:
            continue
        if now - changed < _BOOK_GRID_PRICE_ON_PULL_QUIET_SECONDS:
            continue
        due.append(sport)
    return due


# PRIOR-DATE LIVE PRICING (todo #869, lane ncaab-prior-date-live-pricing; user 2026-11-28 chose "Both parts").
#
# WHY. After midnight Central a game of the previous date that is still in play was priced only from TODAY's quote
# file. Measured 11-28 (findings 2026-11-28): the tick rebuilt 11-27 once after the roll (06:02Z, 31 overlay cards)
# and never again, while that file took the #792 in-play pull's 60 s quotes for the two late games, 403-430 rows per
# 10 min, unread. Today's builds priced only the shared sweep's copies (74-98 rows every 10-20 min): written 0-29
# rows per 10 min, the overlay 0-5 cards, against 17-31 cards before midnight on the same games.
#
# WHAT. For a sport this switch lists, the tick also builds the PREVIOUS date -- grid and in-play overlay, in the
# foreground, on regular rounds and price-on-pull passes -- while that date's quote file took new quotes since it
# was last built, within the last `_PRIOR_DATE_LIVE_QUIET_SECONDS`, and within `_prior_date_live_pricing_hours()`
# of midnight. Fresh quotes on a past date mean a game still in play: only the in-play pull files there after the
# roll. Each such build costs about what that file's build cost every 30-60 s before midnight (11-28: 4.5-11.5 s).
# While one runs the tick stays on the live cadence. The same switch files NCAAB's quotes by their Central tip day
# (`refresh_ncaab_odds_history._append_ncaab_book_quotes`), so neither half loads without the other: tip-day filing
# alone would empty the only file still priced.
#
# A BETTING CHANGE (the previous date's carryover board prices rows it did not), so a window load only.
# `SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS=ncaab` (a comma list); absent or empty = OFF, today's behaviour.
_PRIOR_DATE_LIVE_PRICING_ENV = "SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS"
_PRIOR_DATE_LIVE_PRICING_HOURS_ENV = "SYNDICATE_PRIOR_DATE_LIVE_PRICING_HOURS"
_PRIOR_DATE_LIVE_PRICING_HOURS_DEFAULT = 6.0
_PRIOR_DATE_LIVE_QUIET_SECONDS = 600.0
# sport -> {"date", "built_at", "quotes_read_at"} of its last prior-date live build, in THIS process.
_BOOK_GRID_PRIOR_LIVE_STATE: dict[str, dict[str, Any]] = {}


def _prior_date_live_pricing_sports() -> frozenset[str]:
    """The sports the switch lists, among the grid's own. Absent, empty or unknown names = none (OFF)."""
    raw = str(os.environ.get(_PRIOR_DATE_LIVE_PRICING_ENV) or "")
    listed = {token.strip().lower() for token in raw.split(",") if token.strip()}
    return frozenset(listed & set(_BOOK_GRID_SPORTS))


def _prior_date_live_pricing_hours() -> float:
    raw = str(os.environ.get(_PRIOR_DATE_LIVE_PRICING_HOURS_ENV) or "").strip()
    try:
        value = float(raw) if raw else _PRIOR_DATE_LIVE_PRICING_HOURS_DEFAULT
    except ValueError:
        value = _PRIOR_DATE_LIVE_PRICING_HOURS_DEFAULT
    return max(0.0, min(12.0, value))


def _book_grid_prior_live_due(selected_date: str, now: float, *, on_pull: bool) -> list[str]:
    """Listed sports whose PREVIOUS date is due a live build now (see the block above). [] when the switch is off,
    outside the window after midnight, or with nothing new. A price-on-pull pass also keeps the pull's own gaps."""
    sports = _prior_date_live_pricing_sports()
    if not sports:
        return []
    from zoneinfo import ZoneInfo

    try:
        start = date.fromisoformat(selected_date)
        midnight = datetime(start.year, start.month, start.day, tzinfo=ZoneInfo("America/Chicago")).timestamp()
    except (TypeError, ValueError):
        return []
    if not 0.0 <= now - midnight <= _prior_date_live_pricing_hours() * 3600.0:
        return []
    previous_date = (start - timedelta(days=1)).isoformat()
    due: list[str] = []
    for sport in sorted(sports):
        changed = _book_grid_shard_mtime(sport, previous_date)
        if changed is None or now - changed > _PRIOR_DATE_LIVE_QUIET_SECONDS:
            continue
        info = _BOOK_GRID_PRIOR_LIVE_STATE.get(sport) or {}
        same_date = info.get("date") == previous_date
        read_at = float(info.get("quotes_read_at") or 0.0) if same_date else 0.0
        if changed <= read_at:
            continue
        if on_pull:
            built_at = float(info.get("built_at") or 0.0) if same_date else 0.0
            if now - built_at < _BOOK_GRID_PRICE_ON_PULL_MIN_GAP_SECONDS:
                continue
            if now - changed < _BOOK_GRID_PRICE_ON_PULL_QUIET_SECONDS:
                continue
        due.append(sport)
    return due


def _book_grid_per_sport_window_enabled() -> bool:
    """Prune (sport, date) pairs no board will ever read. `#565`.

    Off switch without a deploy: `SYNDICATE_BOOK_GRID_PER_SPORT_WINDOW=0`
    restores the previous behaviour of building every sport for every forward
    date.
    """
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_PER_SPORT_WINDOW") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _sport_covers_date(sport: str, anchor_date: str, build_date: str) -> bool:
    """Is `build_date` inside THIS sport's own slate window? `#565`.

    THE BUG THIS CLOSES. `_book_grid_forward_days` returns the MAXIMUM window
    across all sports, and the tick below then builds every sport for every date
    in that span -- so the widest sport's window silently became every sport's
    cost. `_SLATE_WINDOW_DAYS` is `{nfl: 7, ncaaf: 3, ncaab: 1, soccer: 7, ...}`,
    so ncaab was being built seven days out to serve a board that asks for one.
    Reported by the user, who recognised the shape immediately: *"we flipped
    weekly sports to 7 days out for nfl and ncaaf. this hammered us with soccer
    that we didn't intend."*

    MEASURED COST on refresh-worker `-fzb6v`, 2026-08-26: boot 00:45:38Z -> first
    `[layer2_shortlist]` line 01:05:21Z is **19m43s** inside
    `_build_candidate_pool`, against a shortlist that is itself 58 seconds. Of
    that, 00:48:58 -> 01:02:23 is **13m25s of soccer per-league context builds**
    -- five `board_contract_begin` lines in one 60-second window, 12-14 seconds
    apart, `game_count` 8-11.

    READS THE SAME TABLE `#329` INSISTED ON, just per sport instead of at the
    max. That keeps the property `max_slate_window_days`' docstring was written
    for -- the producer cannot build a narrower window than the consumer asks
    for -- while dropping the coupling that made it every sport's window. The two
    goals were never in tension; taking the max was simply the coarser way to
    reach the first one.

    UNKNOWN DATES ARE BUILT, not skipped. An unparseable anchor or build date
    means we cannot tell whether a board wants it, and the permissive branch
    costs one shard while the strict branch would silently stop publishing a
    date some board is reading. That asymmetry is why this returns True on
    failure rather than False.
    """
    if not _book_grid_per_sport_window_enabled():
        return True
    try:
        # ARTIFACT window, not the display window (2026-08-30). The two were
        # one constant, so NCAAF's deliberate 7-day DISPLAY choice was also
        # capping what gets BUILT -- and NCAAF week 1 spans ten days, so the
        # last three days of every week had no artifact and the board answered
        # `grid_rows_all_for_other_dates` on a real 300-row slate.
        # `artifact_window_days` is never below `slate_window_days`, so the
        # invariant this gate was written for still holds.
        from syndicate.features.shared.layer1_board import artifact_window_days

        offset = (date.fromisoformat(build_date) - date.fromisoformat(anchor_date)).days
    except Exception:
        return True
    if offset <= 0:
        return True
    return offset <= max(0, int(artifact_window_days(sport)) - 1)


def _book_grid_forward_days() -> int:
    """How many days past today to build, covering the widest slate window.

    Derived from `layer1_board`'s own window table rather than restated here, so
    the worker cannot build four days while the board asks for seven. A constant
    duplicated across a producer and a consumer is the drift `#329` exists to
    remove -- and this is exactly where it would reappear.

    STILL THE MAXIMUM, deliberately: this sizes the DATE LIST, which has to span
    the widest sport or that sport loses dates. `#565` fixed the coupling at the
    per-sport level instead -- see `_sport_covers_date` -- because the union of
    dates is not the problem; building every sport across it was.
    """
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_FORWARD_DAYS") or "").strip()
    if raw:
        try:
            return max(0, min(14, int(raw)))
        except ValueError:
            pass
    try:
        from syndicate.features.shared.layer1_board import max_artifact_window_days

        # -1 because a window of N days is today plus N-1 forward.
        #
        # The ARTIFACT maximum, which is >= the display maximum. This only sizes
        # the DATE LIST; `_sport_covers_date` above still prunes per sport, so
        # widening it costs the widest sport a few shard checks and every other
        # sport nothing.
        return max(0, max_artifact_window_days() - 1)
    except Exception:
        return 0


# Past (sport, date) pairs already rebuilt by `SYNDICATE_BOOK_GRID_REBUILD_DATES`
# in THIS process. Once per process, so the cost is one build per boot per pair.
_BOOK_GRID_REBUILT_ONCE: set[tuple[str, str]] = set()


def _book_grid_rebuild_dates(selected_date: str) -> dict[str, set[str]]:
    """`SYNDICATE_BOOK_GRID_REBUILD_DATES=mlb:2026-09-15,...` -> {date: {sport}}.

    WHY IT EXISTS. The tick rebuilds today and yesterday and nothing older, so a
    fix to how a board is BUILT never reaches a finished slate that is two or
    more days back. Measured 2026-09-18 (lane `mlb-past-date-chip-score`): the
    09-15 MLB board was last built 03:10Z 09-17, scored 0 of 15 games, and no
    code path would ever rebuild it.

    SCOPED BY SPORT, not a bare date: `_sport_covers_date` admits every past
    date for every sport, so a date alone would pull and pivot eight shards to
    repair one. Today and yesterday are refused -- the tick already owns them --
    as are future dates and anything malformed, each with a printed reason.
    """
    raw = str(os.environ.get("SYNDICATE_BOOK_GRID_REBUILD_DATES") or "").strip()
    out: dict[str, set[str]] = {}
    if not raw:
        return out
    try:
        today = date.fromisoformat(selected_date)
    except Exception:
        return out
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        sport, _, day = token.partition(":")
        sport, day = sport.strip().lower(), day.strip()
        try:
            offset = (today - date.fromisoformat(day)).days
        except Exception:
            print(f"[refresh_worker] BOOK_GRID_REBUILD_REFUSED token={token!r} reason=malformed", flush=True)
            continue
        if not sport or offset < 2:
            print(f"[refresh_worker] BOOK_GRID_REBUILD_REFUSED token={token!r} reason=not_older_than_yesterday_or_no_sport", flush=True)
            continue
        if (sport, day) in _BOOK_GRID_REBUILT_ONCE:
            continue
        out.setdefault(day, set()).add(sport)
    return out


def _run_book_grid_artifact_tick(*, pull_only: bool = False) -> dict[str, Any] | None:
    """#322: pivot the book_quotes shard HERE so web never has to.

    Web cannot do this pivot. Measured 2026-08-09: the MLB shard is 207MB and
    costs ~6.3x resident, so one read is ~1.3GB against a 2GB container -- it
    OOM-killed web twice on 2026-08-10. This worker has 4GB and already holds
    shards for other work.

    Deliberately does NOT run for every sport every tick. It walks sports that
    actually have a shard today, which is the same set the odds sweep wrote,
    and skips the rest -- an absent shard is not an empty grid and writing one
    would make those indistinguishable downstream.
    """
    if str(os.environ.get("SYNDICATE_ENABLE_BOOK_GRID_ARTIFACT") or "true").strip().lower() in {"0", "false", "no", "off"}:
        return None
    interval = _book_grid_refresh_interval_seconds()
    now = time.time()
    # PRICE ON PULL (see `_book_grid_sports_with_new_live_quotes`): between ticks, rebuild only the live
    # sports whose quotes just landed. The regular clock is not touched by such a pass.
    on_pull: list[str] = []
    # A pull pass for the PREVIOUS date's live sports alone (todo #869, `_book_grid_prior_live_due`): today builds
    # nothing on it. Always False with the switch off.
    prior_only = False
    # `pull_only` (todo #803, `_book_grid_pull_check`): a look between the loop's other steps runs a price-on-pull
    # pass or nothing -- never the regular round, which stays at the grid step.
    if pull_only or now - _BOOK_GRID_LAST_RUN.get("all", 0.0) < interval:
        on_pull = _book_grid_sports_with_new_live_quotes(central_today_iso(), now)
        if not on_pull:
            if not _book_grid_prior_live_due(central_today_iso(), now, on_pull=True):
                return None
            prior_only = True
    else:
        _BOOK_GRID_LAST_RUN["all"] = now
        # Regular ticks only: a slow sport skips the tick right after the one that built it (#790).
        _BOOK_GRID_LAST_RUN["tick_seq"] = int(_BOOK_GRID_LAST_RUN.get("tick_seq", 0)) + 1
    tick_seq = int(_BOOK_GRID_LAST_RUN.get("tick_seq", 0))

    from syndicate.features.shared.book_grid_artifact import (
        build_book_grid_artifact,
        write_book_grid_artifact,
    )
    from syndicate.features.shared.artifact_publisher import (
        publish_hot_artifact,
        pull_streamed_artifact,
    )
    from syndicate.features.shared.odds_book_quotes import book_quotes_path
    from syndicate.features.shared.refresh_state_store import data_root

    selected_date = central_today_iso()
    # #322 follow-up. Building ONLY today froze every finished slate at whatever
    # the shard held when the Central date rolled. Measured 2026-08-10: the
    # 2026-08-09 artifact was last written ~04:5xZ and served 807 rows all
    # segment=full, while that day's completed shard pivots to 5,547 rows
    # including 1,251 segment rows. A reader looking back at a finished slate
    # saw a partial board with nothing saying it was partial.
    #
    # Yesterday is rebuilt ONCE PER DAY, not every tick: its shard stops growing
    # after rollover, so re-pivoting a 207MB file every 10 minutes forever would
    # be pure cost for a byte-identical result. #241 is the standing reminder
    # that periodic worker work is never free.
    previous_date = (date.fromisoformat(selected_date) - timedelta(days=1)).isoformat()
    rebuild_previous = _BOOK_GRID_LAST_RUN.get("previous_date") != previous_date
    if rebuild_previous and _book_grid_live_first_enabled() and _book_grid_previous_rebuilt_on_disk(previous_date, selected_date):
        # Already rebuilt after the date rolled, by this worker before a restart (todo #803): the marker was
        # in memory, the files are on disk.
        _BOOK_GRID_LAST_RUN["previous_date"] = previous_date
        rebuild_previous = False
    dates = [selected_date] + ([previous_date] if rebuild_previous else [])
    # Explicitly requested past dates, for the named sports only. See
    # `_book_grid_rebuild_dates`.
    rebuild_only = _book_grid_rebuild_dates(selected_date)
    dates.extend(day for day in sorted(rebuild_only) if day not in dates)
    if on_pull:
        # A price-on-pull pass is today's live sports and nothing else: no previous date, no
        # requested rebuilds, no forward dates. Those stay on the regular tick.
        dates, rebuild_previous, rebuild_only = [selected_date], False, {}
    if prior_only:
        # Nothing of today's: the previous date's live builds below are the whole pass (todo #869).
        dates, rebuild_previous, rebuild_only = [], False, {}

    # FORWARD DATES, so a slate window has something to read (`#329`).
    #
    # Building today and yesterday only made the multi-day window structurally
    # empty for every sport whose slate spans days. Measured 2026-08-10: soccer's
    # 7-day window resolved 08-10..08-16 and served 7 rows, because 6 of the 7
    # artifacts do not exist -- while /api/board/book-grid for 08-15 alone
    # returns 690 rows by falling through to a LIVE PIVOT ON WEB, which is the
    # thing `#323` moved off web for OOM-killing it.
    #
    # Soccer already shards quotes by the event's own KICKOFF date, so these
    # forward shards are real files with real fixtures in them, not empty
    # placeholders.
    #
    # ON A SLOWER CADENCE THAN TODAY, and that is `#241` applied rather than
    # quoted: a forward shard grows as books quote a fixture days out, so it
    # does need rebuilding, but nothing about a fixture four days away changes
    # in ten minutes. Absent shards cost a stat() and are skipped below.
    #
    # COST NOT YET MEASURED, and said plainly rather than assumed: I tried to
    # size the forward shards on 2026-08-10 and web was mid-deploy, so the
    # numbers are not in hand. The interval is the mitigation -- and
    # BOOK_GRID_TICK already logs what it built, so the first ticks after this
    # ships are the measurement.
    forward_days = _book_grid_forward_days()
    if forward_days > 0 and not on_pull and not prior_only:
        interval_forward = interval * _BOOK_GRID_FORWARD_INTERVAL_MULTIPLE
        if now - _BOOK_GRID_LAST_RUN.get("forward", 0.0) >= interval_forward:
            _BOOK_GRID_LAST_RUN["forward"] = now
            anchor = date.fromisoformat(selected_date)
            dates.extend(
                (anchor + timedelta(days=offset)).isoformat()
                for offset in range(1, forward_days + 1)
            )

    written: list[str] = []
    skipped: list[str] = []
    skipped_not_live: list[str] = []
    deferred_slow: list[str] = []
    skipped_fresh: list[str] = []
    build_seconds: dict[str, float] = {}
    live_sports: list[str] = []
    any_live_today = False
    out_of_window = 0
    # Decided ONCE, from the previous tick, before anything is built (lever 2b).
    live_cadence = _book_grid_live_cadence_active()
    # LIVE FIRST (todo #803; see `_book_grid_is_background_job`): on the live cadence, or on the first round after
    # a start (no sport's state for today yet), background work is queued and drained under a budget.
    live_first = (not on_pull and not prior_only and _book_grid_live_first_enabled()
                  and (live_cadence or not any(info.get("date") == selected_date for info in _BOOK_GRID_SPORT_STATE.values())))
    if _BOOK_GRID_LAST_RUN.get("background_date") != selected_date:
        _BOOK_GRID_BACKGROUND_QUEUE.clear()
        _BOOK_GRID_LAST_RUN["background_date"] = selected_date
    foreground: list[tuple[str, str]] = []
    queued_now: list[str] = []
    for build_date in dates:
        for sport in _BOOK_GRID_SPORTS:
            if on_pull and sport not in on_pull:
                continue
            if build_date in rebuild_only and sport not in rebuild_only[build_date]:
                continue
            # `#565`. Skip the pairs no board will ever read, BEFORE the shard
            # reconcile below -- which is the expensive half (an HTTP Range pull
            # per sport per date, plus its `.state.json` sidecar).
            if not _sport_covers_date(sport, selected_date, build_date):
                out_of_window += 1
                continue
            why: str | None = None
            if build_date == selected_date:
                due, why = _book_grid_sport_due_today(sport, selected_date, now, live_cadence=live_cadence)
                if not due:
                    # Skipped BEFORE the shard reconcile too, the expensive half (lever 2b).
                    skipped_not_live.append(sport)
                    continue
                if not on_pull and _book_grid_slow_sport_deferred(sport, selected_date, tick_seq):
                    # Its slower schedule (#790). Still live for the cadence: its state is last tick's.
                    deferred_slow.append(sport)
                    if (_BOOK_GRID_SPORT_STATE.get(sport) or {}).get("live"):
                        any_live_today = True
                    continue
                if not on_pull and why == "live" and _book_grid_repriced_on_pull_recently(sport, now):
                    # A price-on-pull pass rebuilt it moments ago from its latest pull (todo #803). Still live.
                    skipped_fresh.append(sport)
                    any_live_today = True
                    continue
            if live_first and _book_grid_is_background_job(build_date, selected_date, why, rebuild_only):
                if (build_date, sport) not in _BOOK_GRID_BACKGROUND_QUEUE:
                    _BOOK_GRID_BACKGROUND_QUEUE.append((build_date, sport))
                    queued_now.append(sport if build_date == selected_date else f"{sport}@{build_date}")
                continue
            foreground.append((build_date, sport))

    def _build_one(build_date: str, sport: str) -> None:
        nonlocal any_live_today
        try:
            # RECONCILE THE SHARD FIRST (`#331`). This worker is not the
            # service that captures odds -- live-odds-worker is, and it
            # publishes the shard to web, which makes WEB canonical. The
            # existing repair pass only fetches artifacts this worker is
            # missing OUTRIGHT ("the list is empty once the files exist"),
            # so once a shard is pulled at date-rollover it is never
            # refreshed again.
            #
            # Measured 2026-08-10: the 2026-08-09 MLB artifact was built
            # from 7,987 quote rows against web's 478,782 -- 1.7% -- which
            # is exactly the shard's state at ~06:00Z, the hour it was
            # first pulled. The board served 807 rows instead of 5,547 and
            # ZERO segment rows instead of 1,251, which is the user-visible
            # "we lost the F1/F3/F5 filters" on /market-board/books.
            #
            # `pull_streamed_artifact` already tails append-only families by
            # HTTP Range (`#248`), so steady state is the few KB appended
            # since the last tick, not a re-fetch. A 416 means we already
            # hold everything. Failure is deliberately NOT fatal: a stale
            # shard still builds a board, and the row counts in the artifact
            # say how stale rather than leaving it to look complete.
            shard_path = book_quotes_path(sport, build_date)
            try:
                relative = shard_path.relative_to(data_root()).as_posix()
            except ValueError:
                relative = ""
            if relative:
                try:
                    pull_streamed_artifact(relative, timeout_seconds=300)
                    # The `.state.json` sidecar too, and it is NOT optional.
                    # It backs `read_quote_last_seen`, which is the only
                    # thing separating "this market has not moved" from "we
                    # stopped looking at it" -- `seen_age_seconds`. A
                    # reconciled shard with a stale sidecar gives the board
                    # real prices and wrong ages, which is worse than the
                    # starvation it replaces because it looks correct.
                    #
                    # Whole-file, not tail: this one is rewritten on every
                    # flush. `_is_append_only` now requires `.jsonl` for
                    # exactly that reason -- before `#331` it matched this
                    # path too, and pulling it here would have appended a
                    # second JSON document onto the first.
                    pull_streamed_artifact(
                        relative[: -len(".jsonl")] + ".state.json"
                        if relative.endswith(".jsonl")
                        else relative,
                        timeout_seconds=120,
                    )
                except Exception as exc:
                    print(
                        f"[refresh_worker] BOOK_GRID_SHARD_PULL_ERROR sport={sport} "
                        f"date={build_date} {type(exc).__name__}: {exc}",
                        flush=True,
                    )
            if not shard_path.is_file():
                if build_date == selected_date:
                    skipped.append(sport)
                return
            # When this build read the shard: price-on-pull compares the shard's next change to this.
            quotes_read_at = time.time()
            # The quote read's 30-min self-check is LISTED during the build and run below, once the build is
            # timed and published (todo #790, lane nba-grid-check-after-build): measured on 11-16's NBA slate it
            # took 3.2-17.5 s inside 10 of 214 NBA builds -- time the overlay waited for and the slow-sport
            # schedule counted. Off switch: SYNDICATE_BOOK_GRID_CHECK_AFTER_BUILD=off (checks inside the build).
            from syndicate.features.shared.book_grid_quote_read import checks_after_build, run_checks_after_build

            build_started = _book_grid_build_clock()
            with checks_after_build() as quote_checks:
                payload = build_book_grid_artifact(sport, build_date)
            if not payload:
                if build_date == selected_date:
                    skipped.append(sport)
                return
            if build_date == selected_date:
                # Per sport now, not "stop at the first live row": the next tick's skip
                # decision needs every sport's own state (lever 2b).
                sport_state = _book_grid_sport_state_from_payload(payload, now)
                _BOOK_GRID_SPORT_STATE[sport] = {"date": selected_date, "built_at": now,
                                                 "quotes_read_at": quotes_read_at, **sport_state,
                                                 # Which regular tick built it (None on a price-on-pull pass).
                                                 "built_tick": None if on_pull else tick_seq}
                if sport_state["live"]:
                    any_live_today = True
                    live_sports.append(sport)
            path = write_book_grid_artifact(sport, build_date, payload)
            if build_date == selected_date:
                # Grid + in-play overlay (written by `write_book_grid_artifact`): what the next
                # tick's slow-sport schedule reads (#790), and what BOOK_GRID_TICK reports.
                elapsed = round(_book_grid_build_clock() - build_started, 1)
                build_seconds[sport] = elapsed
                _BOOK_GRID_SPORT_STATE[sport]["build_seconds"] = elapsed
            label = f"{sport}:{payload.get('rows_total')}"
            written.append(label if build_date == selected_date else f"{label}@{build_date}")
            try:
                # Timeout raised from the 10s default ON PURPOSE (`#331`).
                # Reconciling the shard grows this artifact by an order of
                # magnitude: measured 2026-08-09, a full 5,547-row day with
                # `#328`'s enrichment serialises to 15.7MB against the ~2.2MB
                # a starved shard produces today. 10 seconds was sized for
                # the small file and would start failing on the real one --
                # a fix that makes the board correct and then cannot ship it.
                #
                # The result is CHECKED rather than fired and forgotten: the
                # sweep that would otherwise repair a missed publish refuses
                # this file at `_PUBLISH_MAX_BYTES` (12MB) once it is real, so
                # a failure here is not backstopped by anything and must not
                # be silent. See `#333`.
                if not publish_hot_artifact(path, timeout_seconds=120):
                    size = path.stat().st_size
                    # The sweep caveat is TRUE only above the sweep's cap; it
                    # used to print on 0.02-2MB files and read as an alarm.
                    caveat = (
                        " (sweep will NOT repair this above 12MB -- see #333)"
                        if size > 12 * 1024 * 1024
                        else " (the hot-artifact sweep retries it)"
                    )
                    print(
                        f"[refresh_worker] BOOK_GRID_PUBLISH_FAILED sport={sport} "
                        f"date={build_date} bytes={size}{caveat}",
                        flush=True,
                    )
            except Exception as exc:
                print(f"[refresh_worker] BOOK_GRID_PUBLISH_ERROR sport={sport} date={build_date} {type(exc).__name__}: {exc}", flush=True)
            # After the clock and the publish. A MISMATCH turned the incremental read off, and the rows this build
            # served were that read's: build the sport again now, from the one-pass read, so the wrong rows stand
            # only for the length of the check (before, the reference rows served the mismatching build itself).
            if quote_checks and "MISMATCH" in run_checks_after_build(quote_checks).values():
                _build_one(build_date, sport)
        except Exception as exc:
            print(f"[refresh_worker] BOOK_GRID_BUILD_ERROR sport={sport} date={build_date} {type(exc).__name__}: {exc}", flush=True)

    for build_date, sport in foreground:
        if (build_date, sport) in _BOOK_GRID_BACKGROUND_QUEUE:
            _BOOK_GRID_BACKGROUND_QUEUE.remove((build_date, sport))  # built now: it leaves the queue
        _build_one(build_date, sport)
    # PRIOR-DATE LIVE PRICING (todo #869; `_book_grid_prior_live_due`): the previous date of a listed sport whose
    # quote file took fresh quotes, in the foreground. [] with the switch off, so nothing below runs.
    prior_live_built: list[str] = []
    for sport in _book_grid_prior_live_due(selected_date, now, on_pull=bool(on_pull) or prior_only):
        pair = (previous_date, sport)
        if pair in foreground:
            continue  # this round already built it
        if pair in _BOOK_GRID_BACKGROUND_QUEUE:
            _BOOK_GRID_BACKGROUND_QUEUE.remove(pair)  # built now: it leaves the queue
        read_at = time.time()
        before = len(written)
        _build_one(*pair)
        _BOOK_GRID_PRIOR_LIVE_STATE[sport] = {"date": previous_date, "built_at": now, "quotes_read_at": read_at}
        if len(written) > before:
            prior_live_built.append(sport)
    # The queue, after the foreground: until the budget is spent, always at least one job (todo #803).
    background_built: list[str] = []
    background_seconds = 0.0
    if live_first and _BOOK_GRID_BACKGROUND_QUEUE:
        budget = _book_grid_background_budget_seconds()
        drain_started = _book_grid_build_clock()
        while _BOOK_GRID_BACKGROUND_QUEUE:
            # At least one grid BUILT per round: a pair with no shard is popped and skipped, and does not count.
            if background_built and _book_grid_build_clock() - drain_started >= budget:
                break
            build_date, sport = _BOOK_GRID_BACKGROUND_QUEUE.pop(0)
            before = len(written)
            _build_one(build_date, sport)
            if len(written) > before:
                background_built.append(sport if build_date == selected_date else f"{sport}@{build_date}")
        background_seconds = round(_book_grid_build_clock() - drain_started, 1)
    # LIVENESS, READ OFF THE GRID WE JUST BUILT rather than probed for.
    #
    # `#328` stamps `game.state` on every row, so the tick already holds the
    # answer and a second source would be a second thing to disagree. It also
    # sidesteps `_mlb_has_live_game()`, which returned False through an entire
    # live game tonight for reasons still unknown (`#339`) -- a cadence that
    # depended on it would inherit that failure.
    #
    # Only TODAY's build counts: yesterday's artifact is full of finals and a
    # forward date cannot have a live game, so including them would latch the
    # fast cadence on permanently.
    #
    # A kickoff inside the lead also puts the NEXT tick on the live cadence (lever 2b).
    # Before this, with nothing else live, the first in-play build after a kickoff could
    # wait out the whole 600 s non-live interval -- the first-quarter lines this lane is
    # about. Today's sports only, so the latch-on concern above still holds.
    starting_soon = sorted(
        sport for sport, info in _BOOK_GRID_SPORT_STATE.items()
        if info.get("date") == selected_date and not info.get("live") and _book_grid_sport_starting_soon(info, now)
    )
    # A previous-date game still in play holds the live cadence too (todo #869): bounded by the switch, the window
    # after midnight and fresh quotes on that date's file, so it cannot latch the cadence on.
    if on_pull or prior_only:
        # A price-on-pull pass built only its own sports; every other sport's state is as the last
        # full tick left it, so liveness is read across all of today's state, never just this pass.
        any_live_state = any(
            info.get("live") for info in _BOOK_GRID_SPORT_STATE.values() if info.get("date") == selected_date
        )
        _BOOK_GRID_LAST_RUN["any_live"] = bool(any_live_state or starting_soon or prior_live_built)
    else:
        _BOOK_GRID_LAST_RUN["any_live"] = bool(any_live_today or starting_soon or prior_live_built)

    # Marked only after the pass, so a crash mid-rebuild retries next tick
    # rather than marking the day done and leaving it frozen for good.
    if rebuild_previous:
        _BOOK_GRID_LAST_RUN["previous_date"] = previous_date
    for day, sports in rebuild_only.items():
        for sport in sports:
            _BOOK_GRID_REBUILT_ONCE.add((sport, day))
            hit = next((w for w in written if w.startswith(f"{sport}:") and w.endswith(f"@{day}")), None)
            print(f"[refresh_worker] BOOK_GRID_REBUILD_DONE sport={sport} date={day} written={hit}", flush=True)

    if not written and not skipped and not deferred_slow and not queued_now and not skipped_fresh:
        return None
    report = {
        "date": selected_date,
        "written": written,
        "skipped_no_shard": skipped,
        # `#565`. How many (sport, date) pairs this tick did NOT build because
        # the date is outside that sport's own slate window. Reported rather
        # than silent, for the reason the whole item exists: the previous
        # behaviour -- every sport across the widest sport's window -- was
        # invisible at every level except the clock. A zero here means the
        # pruning is doing nothing and the cost is somewhere else.
        "out_of_window": out_of_window,
        "rebuilt_previous": previous_date if rebuild_previous else None,
        # Which cadence the NEXT tick will use, and why. A board rebuilding every
        # 10 minutes during a live slate looks identical to one rebuilding every
        # 2 unless the tick says which it chose.
        "any_live": bool(any_live_today),
        "live_sports": live_sports,
        "starting_soon": starting_soon,
        "skipped_not_live": skipped_not_live,
        "live_cadence": live_cadence,
        "next_interval_seconds": _book_grid_refresh_interval_seconds(),
        # Non-empty on a price-on-pull pass: the live sports rebuilt because their quotes just landed.
        "on_pull": on_pull,
        # #790: today's grid + overlay seconds per sport built, and the slow sports this tick skipped.
        "build_seconds": build_seconds,
        "deferred_slow": deferred_slow,
        # todo #803: background work queued this round, built from the queue this round (and its seconds), and
        # what is still waiting.
        "live_first": live_first,
        "background_queued": queued_now,
        "background_built": background_built,
        "background_seconds": background_seconds,
        "background_pending": len(_BOOK_GRID_BACKGROUND_QUEUE),
        # todo #803: live sports this round skipped because a price-on-pull pass rebuilt them moments ago.
        "skipped_fresh": skipped_fresh,
    }
    # todo #869: the previous date's live builds this round (also in `written` as `sport:rows@date`). Only when
    # there were any, so the line is unchanged with the switch off.
    if prior_live_built:
        report["prior_live"] = prior_live_built
    if prior_only:
        report["prior_only"] = True
    return report


# Sports we would trade if Kalshi lists them. MATCHED against tickers Kalshi
# returns, never fetched as a guess: `KXWNBA` typed from memory returns an empty
# page that reads as "not listed", which is a confident wrong answer.
_KALSHI_SPORT_TOKENS = ("WNBA", "NBA", "NFL", "NHL", "NCAAF", "NCAAB", "MLB")


def _kalshi_series_catalogue_at_boot() -> None:
    """Ask Kalshi directly which series it lists, and name the sports we want.

    The market listing cannot answer this: 39,793 of the first 40,000 open
    markets were parlay combinations and it TRUNCATED before reaching most
    single markets, so a sport Kalshi genuinely carries can be invisible there.
    Reading that absence as "not listed" is the false negative this whole
    integration exists to avoid.

    Read-only, unauthenticated, once per boot.
    """
    try:
        from syndicate.features.shared.kalshi_client import discover_series, series_matching

        report = discover_series()
        tickers = report.get("tickers") or []
        print(
            "[refresh_worker] KALSHI_SERIES_CATALOGUE"
            f" status={report.get('status')}"
            f" count={report.get('count')}"
            f" container={report.get('container_key')}"
            # Payload and row keys, so a wrong container guess shows up as a
            # wrong guess rather than as a venue that lists nothing.
            f" payload_keys={report.get('payload_keys')}"
            f" row_keys={report.get('row_keys')}"
            f" errors={report.get('errors')}",
            flush=True,
        )
        if report.get("status") != "ok":
            # DO NOT print per-sport lines on a failed catalogue. The first run
            # of this code printed `KALSHI_SPORT WNBA series=[] n=0` after all
            # three hosts returned 429 -- which reads as "Kalshi does not list
            # WNBA" when the truth is "we could not ask". That is the exact
            # absence-versus-failure confusion this integration exists to
            # prevent, shipped by the very function meant to prevent it.
            print(
                "[refresh_worker] KALSHI_SPORT_UNKNOWN"
                " reason=catalogue_unavailable"
                f" sports={list(_KALSHI_SPORT_TOKENS)}",
                flush=True,
            )
            return

        for token in _KALSHI_SPORT_TOKENS:
            found = series_matching([token], tickers)
            # EVERY sport gets a line, including the empty ones -- but ONLY when
            # the catalogue actually answered. "We looked and Kalshi has none"
            # and "we never looked" are different facts.
            print(
                f"[refresh_worker] KALSHI_SPORT {token} series={found[:12]} n={len(found)}",
                flush=True,
            )
    except Exception as exc:
        print(
            f"[refresh_worker] KALSHI_SERIES_CATALOGUE_ERROR {type(exc).__name__}: {exc}",
            flush=True,
        )


#: The date the MLB HRR producer had healed by. `#624` step 2 measured the
#: boundary exactly: 100% zero-probability HRR rows on 2026-06-14..06-25, 0% on
#: all 43 dates from 07-20 onward. A rate re-fit on a date at or before this sits
#: in the poisoned window that already "produced a confident wrong conclusion".
_MLB_CLEAN_DATE_FLOOR = "2026-07-20"


def _mlb_roster_substrate_probe_at_boot() -> None:
    """Does the MLB rate re-fit's input tree exist HERE, and is any of it clean?

    A READ-ONLY directory count at boot. It changes nothing, writes nothing,
    publishes nothing and fits no model. It exists to answer one question that
    cannot be answered from outside this service.

    WHY A PROBE AND NOT THE RE-FIT `[#624 step 3]`. `refit_mlb_rates.py:264`
    enumerates jobs from
    `<MLB_DATA_ROOT>/daily_pitcher_props/snapshots/<date>/roster_objs/roster_obj_*.json`.
    Measured 2026-09-09: the local checkout holds **13 dates, 2026-06-15..06-27 --
    every one at or before the boundary above** -- and production's export API
    cannot see the tree at all (`daily_pitcher_props` is in NEITHER
    `HOT_ARTIFACT_PATTERNS` nor `EXPORT_ONLY_ARTIFACT_PATTERNS`, and there are
    ZERO exportable artifacts named `roster_obj*`). So no reachable source can
    supply a clean window, and shipping a re-fit runner would be shipping on an
    unverified path -- the deployed-inert shape `model_engine_standard.md`
    mandates a reachability test for, and one this session hit once already.

    **IT REPORTS BOTH TREES, BECAUSE THE MISMATCH IS THE HYPOTHESIS.**
    `daily_update.py`'s `--write-roster-artifacts` (default `on`, and the live
    cmdline does not override it) writes `data/daily/snapshots/<date>/roster_objs/`.
    The re-fit reads `daily_pitcher_props/snapshots/...`. `SYNDICATE_MLB_DATA_ROOT`
    moves the ROOT but that suffix is hard-coded, so the override cannot bridge
    them. **If only the producer tree is populated here, the defect is the
    re-fit's PATH, not the data** -- which is a far cheaper fix than an allowlist
    change, and is exactly the distinction this probe exists to make.

    NOT ONLY THE RE-FIT: eleven scripts read that same path, including
    `sim_input_checklist.py`, which `CLAUDE.md` names as the gating input
    checklist every model engine must pass.

    PRINTS UNCONDITIONALLY, INCLUDING WHEN BOTH TREES ARE ABSENT. A probe silent
    on the absent case cannot be told apart from one that never ran -- the
    ambiguity `correlation_wiring`'s `installed=` counter exists to kill, and
    which cost this session a wrong reading earlier tonight. BOOT ONLY, never per
    tick: `#241` is on record that worker periodic work is never free.
    """
    payload: dict[str, object] = {"clean_floor": _MLB_CLEAN_DATE_FLOOR}
    try:
        from pathlib import Path as _Path

        data_root = _Path(
            os.environ.get("SYNDICATE_MLB_DATA_ROOT")
            or (_Path(__file__).resolve().parents[1] / "data/mlb_source/source_artifacts/data")
        )
        payload["data_root"] = str(data_root)
        payload["data_root_exists"] = data_root.is_dir()
        for label, relative in (
            ("refit_tree", "daily_pitcher_props/snapshots"),
            ("producer_tree", "daily/snapshots"),
        ):
            root = data_root / relative
            if not root.is_dir():
                payload[label] = {"exists": False}
                continue
            dates: list[str] = []
            for child in sorted(root.iterdir()):
                try:
                    if not child.is_dir():
                        continue
                    # THE RE-FIT'S OWN GLOB, not a looser one. A count that does
                    # not match what the consumer actually reads is not an answer
                    # to the consumer's question.
                    if any((child / "roster_objs").glob("roster_obj_*.json")):
                        dates.append(child.name)
                except OSError:
                    continue
            clean = [d for d in dates if d >= _MLB_CLEAN_DATE_FLOOR]
            payload[label] = {
                "exists": True,
                "dates_with_roster_objs": len(dates),
                "clean_dates": len(clean),
                "first": dates[0] if dates else None,
                "last": dates[-1] if dates else None,
                "first_clean": clean[0] if clean else None,
            }
    except Exception as exc:  # noqa: BLE001 - a diagnostic must never stop boot
        payload["error"] = f"{type(exc).__name__}: {exc}"
    print(
        "[refresh_worker] MLB_ROSTER_SUBSTRATE " + json.dumps(payload, sort_keys=True),
        flush=True,
    )


def _kalshi_auth_probe_at_boot() -> None:
    """One signed READ-ONLY call, at process boot, before anything long runs.

    It used to ride along inside `kalshi_discovery`, which is called from the
    intelligence-state board build -- i.e. at the TAIL of a cycle currently
    taking ~15 minutes. "Once per boot" was true and useless: the answer to
    "does our signing work" arrived a quarter of an hour after the deploy that
    was meant to answer it.

    Boot is the right place because the question has nothing to do with a board.
    It needs a credential and a network, both of which exist here.

    READ-ONLY: `probe_auth` asks for the account balance. Nothing in this
    function or the module it calls can place an order, and with no credential
    configured it makes no HTTP call at all.
    """
    try:
        from syndicate.features.shared.kalshi_auth import probe_auth

        result = probe_auth()
        print(
            "[refresh_worker] KALSHI_AUTH_PROBE"
            f" status={result.get('status')}"
            f" reason={result.get('reason')}"
            f" detail={result.get('detail')}"
            f" key_shape={result.get('key_shape')}"
            # KEYS, never values. A balance is not a secret but it has no
            # business in a line whose only job is to confirm a signature.
            f" keys={result.get('keys')}"
            f" balance_present={result.get('balance_present')}",
            flush=True,
        )
    except Exception as exc:
        # Boot must not die on a diagnostic. Named so a silent absence and a
        # crashed probe cannot be confused.
        print(
            f"[refresh_worker] KALSHI_AUTH_PROBE_ERROR {type(exc).__name__}: {exc}",
            flush=True,
        )


def _probe_polymarket_order_once() -> None:
    """READ ONE VENUE ORDER AND PRINT ITS COMMISSION. Read-only, off by default.

    WHY THIS RUNS ON A WORKER AND NOT BEHIND AN OPS ROUTE. The obvious shape is
    a read-only route on web. **Web does not have the credentials.** Measured
    2026-08-30 via `audit_blueprint_drift.py` against the live env of all three
    services:

        live-odds-worker   POLYMARKET_US_API_KEY_ID/PRIVATE_KEY  present
        refresh-worker     POLYMARKET_US_API_KEY_ID/PRIVATE_KEY  present
        syndicate (web)    both ABSENT

    So a route would have deployed, returned an auth error, and looked like a
    venue problem. The readout is a printed line instead, because
    `logger.info` never reaches Render's collector and worker artifacts do not
    reach web without an allowlist -- a `print` read back through the logs API
    is the one channel that needs neither.

    WHAT IT IS FOR. Order `C65VD0R72KDG` blocked live execution for ~12h. Its
    stored row has `fill_price: None` and no persisted count, so whether it
    filled 13.13 contracts (price improvement) or 10.8953 (what we asked for)
    could not be decided from anything already recorded. `commission` is a
    SEPARATE field from `filled_count`, so it does not inherit a wrong count --
    which is what makes it a real cross-check rather than an identity. The
    three predictions were pre-committed before this ran:

        $0.197  per-contract fee, count 13.13    -> count CONFIRMED
        $0.163  per-contract fee, count 10.8953  -> our count is WRONG
        $0.094  cost-basis 3.247% of $2.89       -> fee model wrong, count OPEN
        anything else                            -> all three falsified

    STRICTLY READ-ONLY, and gated so it cannot fire by accident: it does
    nothing unless `SYNDICATE_PROBE_POLYMARKET_ORDER` names an order. It calls
    `fetch_orders`, which is a GET. It places nothing, cancels nothing, and
    writes nothing -- not to the ledger, not to an artifact, not to the venue.
    A failure prints and returns; it must never take the worker down, because
    this is a diagnostic riding inside a service that has real work to do.
    """
    order_id = str(os.environ.get("SYNDICATE_PROBE_POLYMARKET_ORDER") or "").strip()
    if not order_id:
        return
    try:
        from syndicate.features.shared.polymarket_us_orders import fetch_orders

        payload = fetch_orders(limit=100, order_ids=[order_id])
        orders = payload.get("orders") if isinstance(payload, dict) else None
        rows = [o for o in (orders or []) if isinstance(o, Mapping)]
        match = next(
            (
                o
                for o in rows
                if order_id in {str(o.get("orderId") or ""), str(o.get("id") or "")}
            ),
            None,
        )
        if match is None:
            # NOT an empty result -- say which, because "the venue has no such
            # order" and "the list call returned nothing" are different facts.
            print(
                f"[refresh_worker] PM_ORDER_PROBE id={order_id} status=not_in_list "
                f"returned_rows={len(rows)} keys={sorted(payload)[:8] if isinstance(payload, dict) else None}",
                flush=True,
            )
            return
        fields = {
            k: match.get(k)
            for k in (
                "orderId",
                "status",
                "commissionNotionalTotalCollected",
                "commissionsBasisPoints",
                "filledCount",
                "filled_count",
                "filledPrice",
                "price",
                "size",
            )
            if k in match
        }
        print(
            f"[refresh_worker] PM_ORDER_PROBE id={order_id} status=ok "
            f"fields={json.dumps(fields, sort_keys=True, default=str)}",
            flush=True,
        )
        # The whole payload once, truncated, because ten wrong field names on
        # `kalshi_client`'s first live run were corrected by exactly this.
        print(
            f"[refresh_worker] PM_ORDER_PROBE_RAW id={order_id} "
            f"{json.dumps(match, sort_keys=True, default=str)[:1400]}",
            flush=True,
        )
    except Exception as exc:  # never take the worker down for a diagnostic
        print(
            f"[refresh_worker] PM_ORDER_PROBE_ERROR id={order_id} "
            f"{type(exc).__name__}: {exc}",
            flush=True,
        )


def main() -> int:
    store = _refresh_state_store()
    assert_refresh_state_backend_ready = store["assert_refresh_state_backend_ready"]
    read_json_file = store["read_json_file"]
    print("[refresh_worker] BOOTED", flush=True)
    # One-shot, env-gated, read-only. Inert unless the env var names an order.
    _probe_polymarket_order_once()
    # `#409` phase 1. THIS SERVICE HAD NO SIGNAL HANDLER AT ALL, so every deploy
    # killed it silently -- a board build 20 minutes into a 23-minute run left no
    # line, no artifact, nothing. "The board is stale and nobody knows why" is
    # what four lanes chased on 2026-08-12. `#388` gave sims death certificates;
    # this gives builds one.
    #
    # Installed FIRST, before any loop starts, so a kill during boot is recorded
    # too. It records and exits immediately -- it does not drain, and it must
    # not, because a handler that returns would make this worker ignore SIGTERM
    # until Render SIGKILLs it, which is worse than the no-handler behaviour it
    # replaces. Draining is phase 2 and needs the deployer's cooperation.
    try:
        from syndicate.features.shared.worker_shutdown import install_shutdown_recorder

        install_shutdown_recorder("refresh-worker")
        print("[refresh_worker] SHUTDOWN_RECORDER_INSTALLED", flush=True)
    except Exception as exc:
        print(f"[refresh_worker] SHUTDOWN_RECORDER_FAILED {type(exc).__name__}: {exc}", flush=True)
    # ONE-TIME, OPT-IN schema probe for the exchange-market client modules
    # built in lane `exchange-markets-api-integration` (`todo.md #542`) --
    # narrow claim on this file, surfaced in `.syndicate/lanes.md`. A no-op
    # unless SYNDICATE_EXCHANGE_MARKETS_PROBE_ON_BOOT=1 is set; this service is
    # the one with real outbound access to verify schemas that were written
    # against research rather than a live call. Never touches the refresh
    # loop below. See `scripts/probe_exchange_markets.py`.
    try:
        from scripts.probe_exchange_markets import run_all_probes_if_enabled

        run_all_probes_if_enabled()
    except Exception as exc:
        print(f"[refresh_worker] EXCHANGE_MARKETS_PROBE_FAILED {type(exc).__name__}: {exc}", flush=True)
    # OPT-IN recurring refresh of Novig's public daily markets snapshot
    # (docs.novig.com content supplied 2026-08-24). A daemon thread on its
    # own hourly clock, started here and then self-contained -- never touches
    # the refresh loop below. No-op unless
    # SYNDICATE_NOVIG_ODDS_REFRESH_ON_BOOT=1. Same narrow claim as above.
    # See `pipeline/novig_odds_refresh.py`.
    try:
        from pipeline.novig_odds_refresh import start_background_loop_if_enabled

        start_background_loop_if_enabled()
    except Exception as exc:
        print(f"[refresh_worker] NOVIG_ODDS_REFRESH_START_FAILED {type(exc).__name__}: {exc}", flush=True)
    # ONE-SHOT diagnostic: run the Kalshi-vs-Polymarket US moneyline arb scan
    # once against real production inputs (see
    # syndicate/features/shared/kalshi_polymarket_arb.py -- detection only,
    # never places an order). No-op unless
    # SYNDICATE_KALSHI_POLYMARKET_ARB_PROBE_ON_BOOT=1; unset again once the
    # first real result is read, same pattern every other probe in this file
    # uses -- this is not meant to become a standing boot hook.
    try:
        import os as _os

        if str(_os.environ.get("SYNDICATE_KALSHI_POLYMARKET_ARB_PROBE_ON_BOOT") or "").strip().lower() in {
            "1", "true", "yes", "on",
        }:
            from datetime import datetime, timezone

            from syndicate.features.shared.kalshi_polymarket_arb import run_arb_scan

            _arb_date = _os.environ.get("SYNDICATE_KALSHI_POLYMARKET_ARB_PROBE_DATE") or datetime.now(
                timezone.utc
            ).date().isoformat()
            _arb_result = run_arb_scan(selected_date=_arb_date)
            print(f"[kalshi_polymarket_arb] SCAN date={_arb_date} result={_arb_result}", flush=True)

            # ONE-SHOT DIAGNOSTIC, same flag: kalshi_moneylines_resolved has
            # been 0 with EMPTY refusals every run tonight, which the arb
            # module's own silent-skip-on-non-moneyline design cannot explain
            # by itself -- `unmapped_series` is the function built for exactly
            # this ("what Kalshi lists that we cannot yet price, by series,
            # with an example"), just never wired to this probe.
            try:
                from syndicate.features.shared.kalshi_catalogue import unmapped_series
                from syndicate.features.shared.refresh_state_store import read_json_file, reports_root

                from pipeline.kalshi_odds_refresh import markets_from_state

                _kalshi_payload = read_json_file(reports_root() / "intelligence" / "kalshi_markets.json")
                # Through the merge helper -- `markets` is no longer a persisted
                # top-level key. A DIAGNOSTIC reading zero is worse than no
                # diagnostic: it reports "Kalshi lists nothing we cannot map",
                # which is the conclusion this line exists to test.
                _kalshi_markets_diag = markets_from_state(_kalshi_payload)
                _unmapped = unmapped_series(_kalshi_markets_diag)
                print(
                    f"[kalshi_polymarket_arb] UNMAPPED_DIAG total_markets={len(_kalshi_markets_diag)}"
                    f" unmapped={_unmapped}",
                    flush=True,
                )

                # SECOND DIAGNOSTIC: `unmapped_series` only reports NON-ok
                # verdicts, so a market that classify_market marks `status=ok`
                # but with the WRONG grammar (e.g. team_spread instead of
                # moneyline) is invisible to it -- a live, real, two-team
                # win-probability market was confirmed on kalshi.com directly
                # (Red Sox @ Marlins, YES 72c/NO 29c, $6.7M volume) at the
                # exact moment the first diagnostic reported zero moneylines,
                # so this classifies EVERY market and tallies by (series,
                # grammar-or-refusal-reason) to find where it actually landed.
                from syndicate.features.shared.kalshi_catalogue import classify_market

                _tally: dict[str, dict[str, int]] = {}
                _samples: dict[str, str] = {}
                for _m in _kalshi_markets_diag:
                    _verdict = classify_market(_m)
                    _series = str(_m.get("series") or "").strip().upper()
                    _bucket = _verdict.get("grammar") if _verdict.get("status") == "ok" else f"REFUSED:{_verdict.get('reason')}"
                    _tally.setdefault(_series, {}).setdefault(str(_bucket), 0)
                    _tally[_series][str(_bucket)] += 1
                    _samples.setdefault(_series, str(_m.get("title") or "")[:80])
                print(f"[kalshi_polymarket_arb] CLASSIFY_TALLY {_tally}", flush=True)
                print(f"[kalshi_polymarket_arb] CLASSIFY_SAMPLES {_samples}", flush=True)

                # Direct search for the confirmed live market by team name, in
                # case its series/ticker does not match anything expected.
                _needles = ("boston", "miami", "red sox", "marlins")
                _hits = [
                    {"series": m.get("series"), "ticker": m.get("ticker"), "title": m.get("title")}
                    for m in _kalshi_markets_diag
                    if any(n in str(m.get("title") or "").lower() for n in _needles)
                ][:20]
                print(f"[kalshi_polymarket_arb] BOS_MIA_SEARCH hits={len(_hits)} sample={_hits}", flush=True)

                # THIRD DIAGNOSTIC: is KXMLBGAME even a series Kalshi's own
                # catalogue lists, and what does IT call it? BOS_MIA_SEARCH
                # only sees markets already fetched into kalshi_markets.json --
                # if the moneyline series is never discovered/registered, it
                # is never fetched, and would be invisible to that search even
                # though the market is real and live on the site. This asks
                # Kalshi's /series catalogue directly, which is upstream of
                # both discovery-registration and the per-series fetch.
                try:
                    from syndicate.features.shared.kalshi_client import discover_series

                    _series_report = discover_series()
                    _titles = (_series_report or {}).get("titles") or {}
                    _game_titles = {t: v for t, v in _titles.items() if "GAME" in str(t).upper()}
                    print(
                        f"[kalshi_polymarket_arb] SERIES_CATALOGUE_DIAG status={_series_report.get('status')}"
                        f" count={_series_report.get('count')} kxmlbgame_title={_titles.get('KXMLBGAME')!r}"
                        f" game_series={_game_titles}",
                        flush=True,
                    )
                except Exception as exc:
                    print(f"[kalshi_polymarket_arb] SERIES_CATALOGUE_DIAG_FAILED {type(exc).__name__}: {exc}", flush=True)
            except Exception as exc:
                print(f"[kalshi_polymarket_arb] UNMAPPED_DIAG_FAILED {type(exc).__name__}: {exc}", flush=True)
    except Exception as exc:
        print(f"[refresh_worker] KALSHI_POLYMARKET_ARB_PROBE_FAILED {type(exc).__name__}: {exc}", flush=True)
    # ONE-SHOT, ENV-GATED: apply the MLB segment regrade. Built by lane
    # `segment-regrade-writeback` (`e796a5a5`); carried here rather than edited
    # in by them because this file is claimed by `ncaaf-live-resim-wire` and two
    # lanes editing one boot block is how a print statement got mangled earlier
    # today.
    #
    # THIS CODE IS INERT AND STAYS INERT UNTIL SOMEONE SETS THE VARIABLE. Adding
    # it is a file-ownership courtesy; SETTING
    # `SYNDICATE_SEGMENT_REGRADE_APPLY_ON_BOOT` is a decision to REWRITE SETTLED
    # MONEY HISTORY -- 49 MLB segment orders graded against the whole-game
    # actual, P&L effect -$31.32 -- and that decision belongs to the user, not
    # to either lane. Do not set it to "make the tests pass" or to tidy a
    # counter.
    #
    # WHY A BOOT HOOK IS ACCEPTABLE HERE, checked rather than assumed: the
    # script is IDEMPOTENT. `apply_segment_regrade.py:176` skips any row already
    # carrying `outcome_as_settled`, so a re-run reports `already corrected` and
    # writes nothing. That matters because this service restarts on OOM and on
    # every deploy, so a hook gated only by an operator remembering to unset a
    # variable would otherwise be a repeat-application risk rather than the
    # one-shot its name claims.
    #
    # Reversible by construction: each corrected row keeps `outcome_as_settled`
    # and `pnl_as_settled_dollars` beside the new values. The 10 venue-settled
    # rows are excluded permanently and deliberately -- for 5 of them the
    # contract HELD was a full-game `KXMLBTOTAL`, so the venue graded the
    # instrument actually owned, and "correcting" those would invent P&L no
    # position earned.
    try:
        import os as _os

        if str(_os.environ.get("SYNDICATE_SEGMENT_REGRADE_APPLY_ON_BOOT") or "").strip().lower() in {
            "1", "true", "yes", "on",
        }:
            import subprocess as _sp
            import sys as _sys

            _manifest = (
                _os.environ.get("SYNDICATE_SEGMENT_REGRADE_MANIFEST")
                or "reports/segment_regrade/manifest_2026-09-05.json"
            )
            _res = _sp.run(
                [_sys.executable, "scripts/apply_segment_regrade.py",
                 "--manifest", _manifest, "--apply"],
                capture_output=True, text=True,
            )
            print(f"[segment_regrade] rc={_res.returncode} " + (_res.stdout or "")[-1500:], flush=True)
            if _res.returncode != 0:
                # NAMED, not swallowed. rc=3 is the script's own refusal when the
                # ledger is not present -- which on this service would mean the
                # hook ran somewhere it must not, and is a louder fact than a
                # non-zero exit.
                print(f"[segment_regrade] NONZERO_EXIT stderr={(_res.stderr or '')[-600:]}", flush=True)
    except Exception as exc:
        print(f"[refresh_worker] SEGMENT_REGRADE_HOOK_FAILED {type(exc).__name__}: {exc}", flush=True)
    # NOTE: Polymarket's odds refresh (pipeline/polymarket_odds_refresh.py)
    # deliberately gets NO hook here -- another session already built and
    # wired it into scripts/run_live_odds_refresh_worker.py's own boot
    # sequence (that service, not this one). A duplicate hook here would run
    # the same fetch from two processes against the same artifact path for no
    # gain.
    # #285. Cap glibc arenas BEFORE the loops spawn threads -- `mallopt` only
    # governs arenas created after it returns, so this is worthless if it moves
    # later in main(). The trim proved allocator retention is real (1109.6MB
    # returned by trim vs -104.3MB by gc across 24 calls) and only halved the
    # ratchet; by the time the guard fires there is nothing left to hand back,
    # so the residual is fragmentation or live retention. This tests the first.
    # Imported at the call site, matching _diag_log_all_process_memory's own
    # pattern in this file: memory_observability pulls in psutil-adjacent paths
    # and a module-level import here would fail the whole worker on a machine
    # where that is unavailable, rather than degrading one diagnostic.
    try:
        from syndicate.features.shared.memory_observability import configure_malloc_arenas

        configure_malloc_arenas(2)
    except Exception as exc:  # noqa: BLE001 - a memory hint must never stop boot
        print(f"[refresh_worker] MALLOC_ARENA_SETUP_FAILED {type(exc).__name__}: {exc}", flush=True)
    # `#435`. Starts at BOOT, not around a suspect stage, because the stage is
    # not known -- that is the bug. Six kills sampled 2026-08-14/15 put the last
    # instrumented line at 100%, 99.6%, 99.1%, 100% and, twice, at 71.9% and
    # 22.7% seconds before death. The two low ones are multi-GB allocations
    # INSIDE a stage, invisible to boundary sampling, and they are the ones that
    # would name the allocator. A clock is the only thing that sees them.
    #
    # Unlike the tracemalloc block below this defaults ON: it costs one cgroup
    # read per tick and stays silent under the floor, whereas an opt-in
    # instrument needs an env write AND a deploy on Render, so it would arrive
    # one incident late. `SYNDICATE_MEMORY_WATCHDOG=0` turns it off with no code
    # change.
    try:
        from syndicate.features.shared.memory_observability import start_memory_watchdog

        start_memory_watchdog()
    except Exception as exc:  # noqa: BLE001 - an instrument must never stop boot
        print(f"[refresh_worker] MEMORY_WATCHDOG_SETUP_FAILED {type(exc).__name__}: {exc}", flush=True)
    # ####################################################################
    # `#435` 2026-08-15: DO NOT TURN THIS ON WHILE THE WATCHDOG IS THE
    # INSTRUMENT YOU ARE RELYING ON. MEASURED TWICE, AT TWO FRAME COUNTS:
    #
    #   tracing OFF   02:30-02:31   8 MEMORY_WATCHDOG samples per minute
    #   nframe=3      02:11-02:16   ZERO samples, then OOM at 02:16:41
    #   nframe=2      02:48-02:55   ZERO samples in 6.7 min, OOM at 02:47:54
    #
    # Both windows also carried a faster kill cadence (3-10 min against the
    # 16-22 min baseline). Tracing every allocation on this heap costs enough
    # that the sampling thread stops producing, so the cheap instrument that
    # DOES work is silenced by the expensive one that has never yet returned an
    # answer. Worse, the silence is indistinguishable from "no excursion
    # happened" -- it was read that way twice.
    #
    # If it is re-armed: expect no watchdog samples for the duration, do not
    # read that as calm, and close the window explicitly. The dump now closes it
    # automatically once it fires (`stop_allocation_tracing`), but it has not
    # fired yet in production.
    # ####################################################################
    #
    # `#423` step 2. Must start HERE, not at a periodic stage call: tracemalloc
    # only records allocations made after it starts, so a late start would miss
    # everything already resident and report a confident tiny number -- the same
    # failure mode as the gc census, reached a different way. Default OFF
    # (`SYNDICATE_TRACEMALLOC_DIAG`); it keeps a traceback per live allocation on
    # a process that hits its ceiling hourly.
    #
    # `#423`/`#435`: nframe=3, NOT 1, AND THIS LINE HAS BEEN WRONG IN PRODUCTION
    # THE WHOLE TIME. At one frame the top site comes back as `decoder.py:353` --
    # Python's own json module, measured at 491.3MB across 7,172,382 live
    # objects -- which names the ALLOCATOR and not the CALLER, i.e. "JSON
    # parsing" instead of "this read, from this caller". `#423` fixed that by
    # passing 3, and the fix landed on a lineage that never reached this
    # service: production ran `start_allocation_tracing(1)` and confirmed it in
    # its own boot log (`TRACEMALLOC_INIT {"nframe": 1}`, 2026-08-15 01:59:08Z).
    # Found by reading the deployed tree rather than `main` -- the same
    # main-vs-deployed divergence that has bitten this repo before.
    #
    # Three frames costs more memory per live allocation on a process already at
    # its ceiling. Accepted deliberately and temporarily: it is gated behind
    # `SYNDICATE_TRACEMALLOC_DIAG`, which is ON only while `#435` names the
    # allocator, and the dump now fires once per boot from the watchdog.
    try:
        from syndicate.features.shared.memory_observability import start_allocation_tracing

        # nframe=2 for THIS window, not 3. Three frames was `#423`'s answer on a
        # worker that was not simultaneously being measured; the 02:11-02:16
        # window showed the overhead is not free here (sampler starved, kill
        # cadence 3-10 min against 16-22). Two frames still names the CALLER --
        # which is the entire reason 1 was useless -- at a lower per-allocation
        # cost. The dump now also stops tracing the moment it has its answer, so
        # this is a window measured in seconds rather than until someone notices.
        start_allocation_tracing(2)
    except Exception as exc:  # noqa: BLE001 - a diagnostic must never stop boot
        print(f"[refresh_worker] TRACEMALLOC_SETUP_FAILED {type(exc).__name__}: {exc}", flush=True)
    _diag_log_all_process_memory("boot")
    assert_refresh_state_backend_ready(process_name="refresh-worker")
    _kalshi_auth_probe_at_boot()
    _kalshi_series_catalogue_at_boot()
    _mlb_roster_substrate_probe_at_boot()
    _bootstrap_soccer_player_seed_files()
    _bootstrap_soccer_schedule_seed_files()
    _bootstrap_soccer_history_seed_files()
    if str(os.environ.get("SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP") or "").strip().lower() in {"1", "true", "yes", "on"}:
        print("[refresh_worker] INTELLIGENCE_LOOP_ENABLED calling start_board_loop_for_refresh_worker()", flush=True)
        # Lane layer2-board-process-split: in-thread exactly as before unless SYNDICATE_BOARD_BUILD_PROCESS is on;
        # then the board loop runs in its own process (`pipeline/board_build_process.py` says what crosses and how).
        from pipeline.board_build_process import start_board_loop_for_refresh_worker

        loop_started = start_board_loop_for_refresh_worker(start_intelligence_state_background_loop)
        print(f"[refresh_worker] INTELLIGENCE_LOOP_START_RESULT started={loop_started}", flush=True)
    else:
        print("[refresh_worker] INTELLIGENCE_LOOP_DISABLED", flush=True)

    # LIVE-LENS LOOP, MOVED HERE FROM live-odds-worker.
    #
    # Its heavy piece is MLB's 120-sim-per-live-game Monte Carlo (vendored when measured; native since 2026-10-16), run
    # in-process with no batching. MEASURED 2026-08-08 with 13 MLB games live:
    #
    #     03:29:43   295.5MB   live_lens_tick_before_mlb
    #     03:30:02  1740.8MB   live_lens_tick_after_build_mlb   <- +1,445MB
    #                          killed 4 seconds later
    #
    # live-odds-worker is 2Gi with a ~700-900MB steady-state baseline, so a
    # 1.4GB build cannot fit there at ANY gate threshold -- and the cost scales
    # with the live slate, so it is worst exactly when the board matters most.
    # #124 already had to LOWER MLB's headroom gate because the correct value
    # (1800MB) was unsatisfiable on a 2Gi container; that was the squeeze
    # showing, and it was read as a gate-tuning problem.
    #
    # This is the same move made for the MLB SIM tick on 2026-07-20
    # (_mlb_sim_tick_owner_here), stopped one step short: the 4Gi service owns
    # the simulations, while the 2Gi service was left running a
    # ~1,560-simulation Monte Carlo.
    #
    # Ownership is the EXISTING env gate, not a new one -- SYNDICATE_ENABLE_
    # LIVE_LENS_LOOP already defaults False and start_live_lens_loop() returns
    # False when unset. Both services calling this is therefore safe by
    # construction: whichever has the flag runs it, and the flag must be
    # removed from live-odds-worker in the same change or BOTH will run it.
    try:
        _diag_log_all_process_memory("start_live_lens_loop_before")
        from syndicate.features.shared.live_lens_loop import start_live_lens_loop

        live_lens_started = start_live_lens_loop()
        print(f"[refresh_worker] LIVE_LENS_LOOP_START_RESULT started={live_lens_started}", flush=True)
        _diag_log_all_process_memory("start_live_lens_loop_after")
    except Exception as exc:
        print(f"[refresh_worker] LIVE_LENS_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)

    # Phase 1B M0 (lane `live-evidence-log`): keep every live re-sim / lens tick as an as-of row, because each
    # producer overwrites its own snapshot. Reads the shared store only; started here, in ONE role, so two
    # processes never append the same rows. `SYNDICATE_LIVE_EVIDENCE_LOG=off` turns it off.
    try:
        from syndicate.features.shared.live_evidence_log import start_live_evidence_loop

        print(f"[refresh_worker] LIVE_EVIDENCE_LOOP_START_RESULT started={start_live_evidence_loop()}", flush=True)
    except Exception as exc:
        print(f"[refresh_worker] LIVE_EVIDENCE_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)

    parser = argparse.ArgumentParser(description="Poll Syndicate refresh state and execute queued external-runner jobs.")
    parser.add_argument("--latest-manifest", default=str(_default_latest_manifest_path()))
    parser.add_argument("--worker-status", default=str(_default_worker_status_path()))
    parser.add_argument("--poll-seconds", type=float, default=_default_poll_seconds())
    parser.add_argument("--max-active-jobs", type=int, default=_default_max_active_jobs())
    parser.add_argument("--stuck-claim-timeout-minutes", type=int, default=_default_stuck_claim_timeout_minutes())
    parser.add_argument("--run-once", action="store_true")
    parser.add_argument("--max-iterations", type=int, default=0)
    args = parser.parse_args()

    latest_manifest_path = Path(str(args.latest_manifest or "").strip()).expanduser().resolve()
    worker_status_path = Path(str(args.worker_status or "").strip()).expanduser().resolve()
    poll_seconds = max(1.0, float(args.poll_seconds))
    max_active_jobs = max(1, int(args.max_active_jobs))
    stuck_claim_timeout_minutes = max(1, int(args.stuck_claim_timeout_minutes))
    max_iterations = max(0, int(args.max_iterations))

    iterations = 0
    while True:
        # MLB daily sim / look-ahead / evening-next-day sim: independent of
        # the queued-contract handling below, so it runs every poll cycle
        # regardless of what the if/elif chain decides. Each sub-decision
        # has its own interval gate (e.g. SYNDICATE_MLB_SIM_CHECK_INTERVAL_SECONDS),
        # so calling this every ~30s is cheap -- most calls are a no-op.
        # Ownership is controlled by SYNDICATE_ENABLE_MLB_DAILY_SIM_TRIGGER /
        # SYNDICATE_LOOK_AHEAD_ENABLED / SYNDICATE_MLB_EVENING_NEXT_DAY_SIM_ENABLED,
        # relocated here from live-odds-worker 2026-07-20 to isolate the
        # 1000-sim Monte Carlo job's memory footprint from that worker's
        # odds-refresh/SmartSim/live-lens load.
        # `#409` phase 2. Publish what this worker is doing, every cycle, so a
        # deployer can wait for idle instead of guessing. `in_flight` is set by
        # the code that LAUNCHES work, never inferred -- a deployer acting on an
        # inferred idle would be trusting a guess with a 23-minute build behind
        # it.
        _drain_hold = None
        try:
            from pipeline.intelligence_state import _mlb_sim_subprocess_running
            from syndicate.features.shared.deploy_drain import drain_hold_reason, publish_worker_state, set_in_flight

            _drain_hold = drain_hold_reason()
            set_in_flight("mlb_sim", bool(_mlb_sim_subprocess_running()))
            publish_worker_state("refresh-worker")
        except Exception as exc:
            # Deliberately NOT silent. If this fails no heartbeat is published,
            # the deployer reads the state as stale, and `read_worker_state`
            # returns "unknown" -> it blocks rather than deploying. That is the
            # safe direction, but a deployer blocked forever with no explanation
            # is its own outage, so say why.
            print(f"[refresh_worker] DRAIN_STATE_PUBLISH_FAILED {type(exc).__name__}: {exc}", flush=True)

        try:
            if _drain_hold:
                # Refuse to START a new sim while drained. An already-running
                # sim is NOT interrupted -- drain waits for work to finish, it
                # does not kill it.
                print(f"[refresh_worker] DRAIN_HOLD stage=mlb_sim_tick reason={_drain_hold}", flush=True)
            else:
                mlb_sim_meta = _run_mlb_sim_tick()
                if mlb_sim_meta:
                    print(f"[refresh_worker] MLB_SIM_TICK {json.dumps(mlb_sim_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] MLB_SIM_TICK_ERROR {type(exc).__name__}: {exc}", flush=True)
        _diag_log_all_process_memory("post_mlb_sim_tick")

        # Disk maintenance: compaction + retention, once per day. Same
        # relationship as the MLB sim tick above -- its own interval gate and its
        # own enable flag make all but one call a day a no-op, and every call a
        # no-op until SYNDICATE_DISK_MAINTENANCE_ENABLED is set. Placed AFTER the
        # sim tick deliberately: this worker peaks at 3.29 GB of its 4 GiB during
        # a sim (measured 2026-08-12, 125 OOM kills in 14 days), and the sweep
        # declines to run at all above 75% of the container limit rather than
        # competing with it. `#241` is the precedent for what periodic work costs
        # on this box.
        try:
            from syndicate.features.shared.disk_maintenance import run_disk_maintenance

            run_disk_maintenance()
        except Exception as exc:
            print(f"[refresh_worker] DISK_MAINTENANCE_ERROR {type(exc).__name__}: {exc}", flush=True)

        # Unconditional (not part of the claimed_count/elif chain below) so a
        # cycle that also claims a reconciliation-autorun turn still gets a
        # freshly-written actuals file first -- see _run_mlb_actuals_writer_tick.
        try:
            mlb_actuals_meta = _run_mlb_actuals_writer_tick()
            if mlb_actuals_meta:
                print(f"[refresh_worker] MLB_ACTUALS_TICK {json.dumps(mlb_actuals_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] MLB_ACTUALS_TICK_ERROR {type(exc).__name__}: {exc}", flush=True)

        # #322: the Layer 1 book grid. Unconditional for the same reason as the
        # ticks above -- web physically cannot pivot the shard, so this is the
        # only thing that makes that surface exist.
        try:
            book_grid_meta = _run_book_grid_artifact_tick()
            if book_grid_meta:
                print(f"[refresh_worker] BOOK_GRID_TICK {json.dumps(book_grid_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] BOOK_GRID_TICK_ERROR {type(exc).__name__}: {exc}", flush=True)

        # Unconditional, same reasoning as the actuals-writer tick above --
        # a one-off, self-disabling backfill (see
        # _run_mlb_betting_day_backfill_tick's own docstring) has no reason
        # to wait on the claimed_count/elif chain below.
        try:
            mlb_betting_day_backfill_meta = _run_mlb_betting_day_backfill_tick()
            if mlb_betting_day_backfill_meta:
                print(f"[refresh_worker] MLB_BETTING_DAY_BACKFILL {json.dumps(mlb_betting_day_backfill_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] MLB_BETTING_DAY_BACKFILL_ERROR {type(exc).__name__}: {exc}", flush=True)

        # Unconditional for the same reason as the tick above: it is interval-
        # gated internally and self-skips once its backlog is drained, so it has
        # no reason to wait on the claimed_count/elif chain below.
        try:
            wnba_postgame_meta = _run_wnba_postgame_producer_tick()
            if wnba_postgame_meta:
                print(f"[refresh_worker] WNBA_POSTGAME_PRODUCER {json.dumps(wnba_postgame_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] WNBA_POSTGAME_PRODUCER_ERROR {type(exc).__name__}: {exc}", flush=True)

        # NCAAF LIVE RE-SIM. Unconditional for the same reason as the ticks
        # above: interval-gated internally, and a live Saturday is exactly when
        # the claimed_count/elif chain below is busiest -- `#341` is the
        # precedent for an enabled, correctly-configured autorun that emitted
        # nothing for weeks because it never won a turn. The live board is the
        # one surface where losing the turn is losing the whole point.
        # HEARTBEAT RE-PUBLISHED IMMEDIATELY BEFORE THE BIGGEST SYNCHRONOUS
        # COST IN THIS LOOP, and the arithmetic is the reason.
        # `deploy_drain._HEARTBEAT_STALE_SECONDS` is 180 and the poll sleep is
        # 30, so the deployer treats this worker as UNKNOWN -- and HOLDS -- if
        # one iteration plus its sleep exceeds 180 s. The re-sim's own budget is
        # `NCAAF_LIVE_RESIM_BUDGET_SECONDS`, default 90; measured locally at
        # 90.97 s on a slate whose live games were early enough to be expensive.
        # Adding that to an iteration that already runs tens of seconds puts the
        # gap within reach of the bound. Publishing here restarts the clock in
        # front of the block instead of behind it, for the cost of one keyvalue
        # write per tick.
        #
        # DELIBERATELY NOT `set_in_flight`. That field is what makes a deployer
        # WAIT, and it exists for the 23-minute board build; a re-sim killed
        # mid-tick costs one tick and is rebuilt 180 s later. Marking it would
        # block deploys for up to half of every live Saturday to protect
        # something that does not need protecting.
        try:
            from syndicate.features.shared.deploy_drain import publish_worker_state

            publish_worker_state("refresh-worker")
        except Exception as exc:
            print(f"[refresh_worker] DRAIN_STATE_PUBLISH_FAILED stage=pre_ncaaf_live_resim {type(exc).__name__}: {exc}", flush=True)

        try:
            ncaaf_live_resim_meta = _run_ncaaf_live_resim_tick()
            if ncaaf_live_resim_meta:
                print(f"[refresh_worker] NCAAF_LIVE_RESIM {json.dumps(ncaaf_live_resim_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] NCAAF_LIVE_RESIM_ERROR {type(exc).__name__}: {exc}", flush=True)

        # NFL, immediately after NCAAF and in the same try-shape. Returns None
        # and logs nothing when `SYNDICATE_NFL_LIVE_RESIM` is unset, which is
        # the default -- so on an unflagged worker this costs one env read per
        # cycle and nothing else.
        try:
            nfl_live_resim_meta = _run_nfl_live_resim_tick()
            if nfl_live_resim_meta:
                print(f"[refresh_worker] NFL_LIVE_RESIM {json.dumps(nfl_live_resim_meta, sort_keys=True, default=str)}", flush=True)
        except Exception as exc:
            print(f"[refresh_worker] NFL_LIVE_RESIM_ERROR {type(exc).__name__}: {exc}", flush=True)

        # A pull that landed during the grid round or the live re-sims is priced now, not after the sleep
        # (todo #803; price-on-pull only, never a round).
        _book_grid_pull_check("after_live_resims")

        refresh_cycle = {"claimed_count": 0, "reclaimed_count": 0, "skipped_due_to_cap": 0}
        if _recover_stuck_claim(latest_manifest_path, timeout_minutes=stuck_claim_timeout_minutes):
            refresh_cycle["reclaimed_count"] = 1
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="recovered",
                detail=f"Recovered a stuck claimed refresh contract older than {stuck_claim_timeout_minutes} minutes.",
                ran_job=False,
                latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
                refresh_cycle=refresh_cycle,
            )

        if _recover_dead_active_contract(latest_manifest_path):
            refresh_cycle["reclaimed_count"] = max(1, int(refresh_cycle.get("reclaimed_count") or 0))
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="recovered",
                detail="Recovered a dead refresh contract and released the active-job cap.",
                ran_job=False,
                latest_manifest_state=str((_latest_manifest_payload(latest_manifest_path).get("state") or "")).strip().lower() or None,
                refresh_cycle=refresh_cycle,
            )

        # #311. This was a bare `if` followed by a separate `if
        # _has_pending_external_contract(...)`, and the throttle branch
        # `return`ed only under --run-once. In the long-running loop it fell
        # straight through and spawned anyway -- the cap was computed, reported
        # in the worker status as `throttled`, and then ignored. Making it the
        # leading branch of the existing chain is what actually enforces it:
        # at cap, nothing else in the cycle runs and control reaches the
        # poll sleep at the bottom.
        active_jobs, active_jobs_source = _resolve_active_job_count(latest_manifest_path)
        if _drain_gates_job_launch() and _drain_hold:
            # Lead `ncaaf-grid-build-speed` (2026-11-17): a drain acked at 23:30:26Z, then this chain launched a
            # NEW odds-refresh child ~30 s later, so preflight went HOLD and the drain never cleared. With the
            # switch on, a drained cycle starts nothing here; running jobs finish and queued contracts stay
            # queued for the next undrained cycle. Recovery above still runs. Default off (absent = off).
            print(f"[refresh_worker] DRAIN_HOLD stage=job_launch reason={_drain_hold} active={active_jobs}", flush=True)
            if args.run_once:
                return 0
        elif active_jobs >= max_active_jobs:
            refresh_cycle["skipped_due_to_cap"] = 1
            _mark_throttled_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                active_jobs=active_jobs,
                max_active_jobs=max_active_jobs,
            )
            print(
                f"[refresh_worker] JOB_CAP_THROTTLED active={active_jobs} max={max_active_jobs} "
                f"source={active_jobs_source}",
                flush=True,
            )
            if args.run_once:
                return 0
            # Lane `refresh-worker-odds-job-slot`: the cap bounds ODDS jobs; it
            # used to starve every autorun below it too (settlement, the NFL
            # pbp fetch) while any odds job ran -- ~80% of ticks on 2026-10-13
            # 15-16Z. These never start an odds job, so they cannot grow the
            # count the cap guards.
            _launch_cap_exempt_autorun(
                latest_manifest_path=latest_manifest_path,
                worker_status_path=worker_status_path,
                refresh_cycle=refresh_cycle,
            )
        elif _has_pending_external_contract(latest_manifest_path):
            refresh_cycle["claimed_count"] = 1
            _mark_claimed_external_contract(latest_manifest_path)
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="claimed",
                detail="Queued refresh contract detected; job runner launched asynchronously.",
                ran_job=False,
                refresh_cycle=refresh_cycle,
            )
            process = _spawn_pending_job(latest_manifest_path)
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="launched",
                detail="Queued refresh contract launched asynchronously.",
                ran_job=True,
                run_exit_code=None,
                latest_manifest_state=str((read_json_file(latest_manifest_path) or {}).get("state") or "").strip().lower() or None,
                launch_pid=int(getattr(process, "pid", 0) or 0) or None,
                refresh_cycle=refresh_cycle,
            )
            if args.run_once:
                return 0
        # `#341`: RECONCILIATION RUNS BEFORE THE REFRESH AUTORUNS, not after.
        #
        # It used to sit 6th in this exclusive chain, behind mlb_refresh,
        # weekly_sports and soccer_weekly. Every branch here is `elif`, so it
        # only got a turn on a tick where all three declined -- and during a
        # slate mlb_refresh keeps winning. The result: an autorun that is
        # ENABLED and correctly configured (RECONCILIATION_ENABLE_REFRESH_WORKER_
        # AUTORUN=true, interval 86400) emitted nothing for weeks.
        # `chunk_diagnostics` shows exists=false for 2026-07-17..08-04 and true
        # for 08-05 -- the signature of a job that gets a free tick occasionally
        # and is otherwise starved. `/api/portfolio/summary` read settled_count
        # 0 and avg_clv null the entire time.
        #
        # Safe to put first, and this is why rather than a hope: it is DAILY
        # GATED, so it wins at most one tick per 24h, and it runs INLINE rather
        # than launching a job -- it never held a job slot the refresh branches
        # were waiting for. Costing mlb_refresh one tick a day is not a
        # trade-off worth protecting; being mute for three weeks is.
        elif _launch_autorun_reconciliation(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_evaluation_settlement(
            # DIRECTLY BEHIND RECONCILIATION (`#504`), moved up from 13th of 14.
            #
            # `#341` rescued reconciliation from exactly this position and left
            # settlement in it, while seven NFL branches were later inserted
            # ABOVE settlement. So the job `#341` was ultimately trying to make
            # work -- the one that puts outcomes on the portfolio -- ended up
            # further back than the job it fixed.
            #
            # MEASURED 2026-08-22, which is why this is not a guess. Settlement
            # was enabled at 17:13Z and reached branch 13 exactly ONCE in 45
            # minutes, at 17:28:34.610Z -- 0.65ms after
            # `SOCCER_AUTORUN_SKIPPED reason=spacing_gate`. It got that tick by
            # coincidence. At 18:00:16.855Z the same chain stopped at branch 12:
            #
            #     SOCCER_UNIT_LAUNCHED league=la_liga unit=1/44 due=12 spacing_seconds=300
            #
            # 44 queued units at one per 300s, plus `mlb_refresh` (10th) which
            # this file already documents as winning "nearly every tick during a
            # slate". A forced 20-minute interval produced ZERO runs in ten
            # minutes, because the interval gate was never the blocker -- chain
            # position was. That attempt cost two restarts and bought nothing.
            #
            # SAFE THIS HIGH, on `#341`'s own two properties rather than on hope:
            # it is DAILY GATED (`_evaluation_settlement_should_run_now`, once
            # per Central day after 06:00), so it wins at most ONE tick per 24h;
            # and it runs INLINE rather than launching a job, so it never holds
            # a job slot the refresh branches are waiting for.
            #
            # WHERE IT DIFFERS FROM `#341`, and this is the honest caveat:
            # reconciliation is cheap, settlement is NOT. One tick a day it can
            # now block the loop during a slate while it reads ledger chunks
            # (95-332MB) and, if records actually settle, rewrites a whole chunk
            # per record. The 2026-08-22 pass cost ~40MB and 71s -- but it
            # settled ZERO records, so it never exercised the write path. The
            # bound that makes this acceptable is `EVALUATION_SETTLEMENT_LOOKBACK_DAYS`,
            # and `#256`'s claim-before-work means a death mid-pass advances the
            # epoch instead of hot-looping.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_accuracy_summary(
            # DIRECTLY BEHIND SETTLEMENT, because it scores what settlement
            # writes. Its target hour (7 Central) is one behind settlement's
            # (6), so on a normal day settlement wins a tick, finishes for the
            # day, and this wins a later one -- rather than the two racing for
            # the same tick and this one scoring a ledger that has not been
            # settled yet.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_ledger_projection():
            # DIRECTLY BEHIND THE ACCURACY SUMMARY, because it mirrors the same
            # ledger and the summary is the product while this is the transport.
            # Stated as a RELATIONSHIP rather than an ordinal: four comments in
            # this chain went stale by claiming a position, two of them claiming
            # the same one as each other.
            #
            # OFF unless `SYNDICATE_LEDGER_PROJECTION_INTERVAL_SECONDS` is set,
            # so inserting it here changes nothing until someone arms it.
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_pbp_fetch(
            # AHEAD OF EVERY NFL JOB THAT CONSUMES IT, and `#341` is why.
            #
            # Stated as a RELATIONSHIP, not an ordinal. This read "SECOND,
            # DIRECTLY BEHIND RECONCILIATION" and had been false since
            # `_launch_autorun_evaluation_settlement` was inserted above it. An
            # ordinal is wrong the moment anyone inserts higher, and FOUR
            # comments in this chain had gone stale exactly that way -- two of
            # them claiming the same slot as each other.
            #
            # It sat 6th of 8 and emitted NOTHING for the 10 minutes after its
            # first deploy. Not broken -- starved. `#341`'s comment above
            # already records the mechanism: every branch here is `elif`, so a
            # late entry only runs on a tick where every earlier one declines,
            # and during a slate `mlb_refresh` keeps winning. That comment was
            # written after reconciliation was mute FOR WEEKS while enabled and
            # correctly configured. `season_projections` (7th) went from 16
            # turns/hour to zero over the same window, which is the same
            # starvation, not a second bug.
            #
            # Safe this high for the same reasons `#341` gives: it is DAILY
            # gated, so it wins at most one tick per 24h. It launches a ~5s
            # subprocess rather than running inline, so unlike a sim it does not
            # hold a job slot the refresh branches are waiting on.
            #
            # It must also stay AHEAD of `_launch_autorun_season_projections`:
            # this fetches the only input those projections rate teams from
            # (`#441`). Producer before consumer -- pinned by a test.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_injuries_fetch(
            # DIRECTLY BEHIND THE PBP FETCH, AND AHEAD OF THE FANTASY ARTIFACT
            # THAT CONSUMES IT -- same `#341` starvation
            # reasoning as that branch's comment above: injuries data is
            # exactly as time-sensitive for the same sport, so it gets the
            # same priority tier rather than being appended at the end where
            # it can go mute for weeks while still enabled and correctly
            # configured. Also DAILY-ish gated (default 21600s interval, not
            # literally daily), so it wins at most a handful of ticks per day.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_roster_snapshot(
            # DIRECTLY BEHIND THE INJURIES FETCH -- same `#341`
            # starvation reasoning as the branches above: equally
            # time-sensitive for the same sport, same priority tier.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_depth_chart_snapshot(
            # DIRECTLY BEHIND THE ROSTER SNAPSHOT -- same reasoning.
            # No producer/consumer ordering is actually required between
            # these two (see the module comment above), but keeping them
            # adjacent keeps this chain's NFL block easy to reason about.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_news_capture(
            # AHEAD OF the fantasy artifact it feeds, and for the same reason the
            # artifact sits high: `#341` starvation. This one is six-hourly
            # rather than daily, so it wins at most four ticks a day, and it is
            # one HTTP GET.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_fantasy_artifact(
            # BEHIND EVERY INPUT IT READS. injuries, roster, depth and news all
            # produce what this consumes, so all four sit above it.
            #
            # This claimed "THIRD, directly behind the pbp fetch" -- the same
            # slot the INJURIES fetch claims in its own comment. Both could not
            # be true, and this was the one that was not: measured 2026-08-25,
            # this branch ran AHEAD of its own producers, so on a busy slate it
            # built projections from yesterday's injuries and news.
            #
            # Moving it down does NOT reopen `#341`. That starvation came from
            # sitting BELOW high-frequency branches; everything now above it here
            # is daily or six-hourly gated, so the whole NFL block needs about six
            # winning ticks a day out of ~2,880. `#341` is why it is not
            # lower. IT WAS TENTH ON ITS FIRST DEPLOY: the patch that added it
            # anchored on `season_projections` and inserted above THAT, which
            # put it below evaluation_settlement while the comment here still
            # said third. Twelve minutes after the deploy it had logged
            # nothing at all -- not even a SKIPPED line -- which is the exact
            # silence `#341` describes. Every branch in this chain is `elif`, so a late entry only
            # runs on a tick where every earlier one declines -- reconciliation
            # was mute FOR WEEKS that way, and `season_projections` went from 16
            # turns/hour to zero over the same window. Both were starvation, not
            # bugs.
            #
            # Safe this high for the same reasons the pbp fetch is: DAILY gated,
            # so it wins at most one tick per 24h, and it launches a subprocess
            # rather than running inline, so the poll loop is free again
            # immediately. It sits behind the pbp fetch specifically because it
            # CONSUMES what that job produces.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_game_injuries_fetch(
            # DIRECTLY BEHIND THE NFL PRODUCER BLOCK AND ITS FANTASY CONSUMER --
            # not between them. `test_nfl_roster_depth_autorun` pins roster at
            # injuries+1 and `test_nfl_fantasy_artifact_autorun` allows only the
            # artifact's own producers between pbp and it; this job feeds neither.
            # Still in the high NFL tier (`#341`): 600 s gated, fixture-window
            # gated, off by default.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_ncaaf_player_stats(
            # LAST OF THE DAILY-GATED INGESTION BRANCHES, and ABOVE
            # `_launch_autorun_mlb_refresh` on purpose -- `#341`. Every branch
            # here is `elif`, so anything below a high-frequency refresh runs on
            # no tick at all during a slate. Daily-gated and subprocess-launched,
            # so it costs at most one winning tick per 24h and holds no job slot.
            # DEFAULT OFF: with the flag absent this emits a rate-limited
            # SKIPPED line and declines, so the chain below is unaffected.
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_mlb_refresh(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_weekly_sports_refresh(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_soccer_weekly_refresh(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_season_projections(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_nfl_prop_projections(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif _launch_autorun_preseason_projections(
            latest_manifest_path=latest_manifest_path,
            worker_status_path=worker_status_path,
            refresh_cycle=refresh_cycle,
        ):
            if args.run_once:
                return 0
        elif args.run_once:
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="idle",
                detail="No queued external refresh contract was available.",
                ran_job=False,
                run_exit_code=None,
                latest_manifest_state=str((read_json_file(latest_manifest_path) or {}).get("state") or "").strip().lower() or None,
                refresh_cycle=refresh_cycle,
            )
            return 0

        iterations += 1
        if args.run_once:
            return 0
        if max_iterations and iterations >= max_iterations:
            _write_worker_status(
                worker_status_path=worker_status_path,
                latest_manifest_path=latest_manifest_path,
                state="idle",
                detail="Worker reached the configured max iterations.",
                ran_job=False,
                refresh_cycle=refresh_cycle,
            )
            return 0
        # Lane `heavy-build-memory-refusal`: exit (Render restarts the service)
        # when the heavy build has been refused many cycles in a row and nothing
        # a restart could kill is running. See `worker_recycle` for the rules.
        try:
            from syndicate.features.shared.worker_recycle import maybe_recycle

            if maybe_recycle(parent_pid=os.getpid()):
                return 0
        except Exception as exc:
            print(f"[refresh_worker] RECYCLE_CHECK_FAILED {type(exc).__name__}: {exc}", flush=True)
        # Looks for new live pulls while it sleeps (todo #803; `_sleep_reacting_to_live_pulls`).
        _sleep_reacting_to_live_pulls(poll_seconds)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[refresh_worker_fatal] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        print(traceback.format_exc(), file=sys.stderr, flush=True)
        raise