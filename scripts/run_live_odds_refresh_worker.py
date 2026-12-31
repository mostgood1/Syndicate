from __future__ import annotations

import argparse
import atexit
import gc
import random
import signal
import sys
import threading
import time
import json
from pathlib import Path

import os

try:
    import psutil
except Exception:
    psutil = None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared.live_refresh_loop import _live_refresh_loop_interval_seconds
from syndicate.features.shared.live_refresh_loop import _live_refresh_loop_interval_for_meta
from syndicate.features.shared.live_refresh_loop import _run_live_refresh_tick
from syndicate.features.shared.live_refresh_loop import _acquire_process_lock
from syndicate.features.shared.live_refresh_loop import _release_process_lock
from syndicate.features.shared.live_refresh_loop import _LIVE_REFRESH_LOOP_STOP
from syndicate.features.shared.live_refresh_loop import _wnba_has_live_game
from syndicate.features.shared.live_lens_loop import start_live_lens_loop
from syndicate.features.shared.refresh_state_store import assert_refresh_state_backend_ready
from syndicate.features.shared.refresh_state_store import read_json_file
from syndicate.features.shared.refresh_state_store import reports_root
from syndicate.features.shared.refresh_state_store import write_json_file
from syndicate.features.shared.memory_observability import log_all_process_memory
from syndicate.features.shared.memory_observability import log_runtime_memory
from syndicate.features.shared.ops_refresh import _active_sports_for_date
from syndicate.features.shared.ops_refresh import RefreshRunRefused
from syndicate.features.shared.ops_refresh import launch_refresh_run
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.mlb.live_lens_port.app_slice import start_live_lens_background_loop  # port of the vendored app slice (lane mlb-live-lens-native-p1)


# #148. Soccer's pregame steps (schedule/odds/props/picks --
# scripts/refresh_odds_sources.py's _build_soccer_steps, phases=("pregame",))
# depend on _run_live_refresh_tick's shared adaptive phase ever actually
# resolving to "pregame" -- but that phase is a single GLOBAL decision across
# ALL active sports (effective_phase = "live" the instant ANY sport anywhere
# has a live game), not per-sport. With MLB/WNBA/NBA running live games most
# evenings, soccer's own per-sport pregame-cadence window
# (_apply_pregame_sport_cadence, 8h) and the tick's global phase being
# genuinely "pregame" rarely coincide in practice -- confirmed live
# 2026-07-30: MLB's live game made effective_phase="live" while soccer was
# independently "due" for its own sweep, so soccer's pregame steps still got
# filtered out of that tick's launch entirely. That's why #137/#146's own
# workaround put a dedicated, unconditional autorun on refresh-worker instead
# (phase="all", bundling odds+props+schedule with the sim) -- but that made
# refresh-worker a second direct OddsAPI caller for soccer, the same
# violation class fixed for MLB in #139/#144.
#
# This is the real fix: an independent, soccer-scoped pregame trigger that
# never depends on the shared tick's cross-sport phase at all -- runs on its
# own cadence, calls launch_refresh_run(phase="pregame") directly, only ever
# covering schedule/odds/props/picks (odds ownership stays on
# live-odds-worker, where it belongs). refresh-worker's own autorun now
# requests phase="live" only, keeping just the sim (soccer_{league}_artifacts,
# phases=("pregame","live")) and live_state polling.
def _is_refresh_run_contention_error(exc: Exception) -> bool:
    """True when `exc` is `launch_refresh_run`'s "already active" mutex
    ValueError specifically -- i.e. NOTHING was actually attempted here,
    some OTHER job (often a protected in-flight sim) legitimately holds the
    shared "one refresh run active" slot right now.

    `#472`: both `_launch_autorun_soccer_pregame_refresh` and
    `_launch_autorun_wnba_pregame_refresh` used to write a fresh, full-
    interval-resetting epoch on EVERY exception here, contention included --
    conflating "we tried and it's genuinely too soon to try again" (a real
    completed attempt) with "we didn't get a turn" (contention says nothing
    about whether it's too soon). One lost race therefore cost the FULL
    cadence interval (4h default) instead of a short retry. Confirmed live
    2026-08-19: WNBA's autorun succeeded cleanly at ~4h intervals all day
    (01:24/05:24/09:29/13:35Z), then went 5+ hours dark the first time it
    collided with a chain of back-to-back MLB resims (`fingerprint_change`-
    triggered; the sim's own pid was observed switching mid-investigation,
    3311 -> 111, confirming it was genuinely still running, not a stuck
    zombie state). Distinguishing this class is what lets the caller skip
    the epoch-reset for contention only, so the very next tick (the
    worker's own short poll cadence, not this function's interval) retries
    again -- succeeding the moment the slot frees up rather than being
    locked out for up to a full cadence window over one race.
    TYPE FIRST, SUBSTRING ONLY AS A FALLBACK (2026-09-25). The substring test
    alone had a hole this docstring's own `#472` reasoning applies to squarely:
    `launch_refresh_run` also refuses with "A refresh run is already QUEUED for
    the external runner", which contains no "already active" -- so that
    contention was NOT recognised, and every caller below reset its full 4h
    cadence epoch over a lost race. Exactly the bug `#472` fixed for the other
    message.

    `RefreshRunRefused` covers both, and by construction covers only refusals
    raised BEFORE any work starts -- which is what makes skipping the epoch
    reset safe. A launch that DIED mid-flight is not one of these and must
    still cost an interval, because it may have started a sweep.
    """
    if isinstance(exc, RefreshRunRefused):
        return True
    return isinstance(exc, ValueError) and "already active" in str(exc)


def _soccer_pregame_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_SOCCER_PREGAME_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _soccer_pregame_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_SOCCER_PREGAME_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 14400)  # 4h -- matches refresh-worker's old cadence for this same work.
    except ValueError:
        value = 14400
    return max(1, value)


def _soccer_pregame_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "soccer_pregame_autorun_status.json"


def _soccer_active_for_date(date_str: str) -> bool:
    active = {item.strip().lower() for item in _active_sports_for_date(date_str).split(",") if item.strip()}
    return "soccer" in active


def _report_previous_soccer_pregame_run(last_status: dict) -> None:
    """Print the PREVIOUS run's per-step outcome to THIS worker's stdout (`#433`).

    WHY THIS EXISTS, and it is not a nice-to-have. Soccer game odds stopped
    being captured on 2026-08-10 and nobody saw an error for four days. Not
    because nothing was logged -- because of WHERE it was logged:

      * `launch_refresh_run` spawns the refresh detached with
        `stdout=DEVNULL, stderr=DEVNULL` (`ops_refresh.py`). Its comment says
        the child's output is "already captured to
        odds_refresh.json/odds_refresh.stderr.txt ... so there's no diagnostic
        value in inheriting them here." That is TRUE and, on this deployment,
        misleading: those files land on **live-odds-worker's own disk**, and
        Render gives the web service a DIFFERENT disk. So
        `/api/ops/odds-refresh/logs` returns `exists=False` from web forever --
        which reads as "no logs" and is really "wrong machine".
      * Render's log collector only captures a service's OWN stdout.

    The worker CAN read its own disk. So rather than inheriting the child's
    stdout -- which would push a full 50-step refresh, thousands of lines, into
    the log collector every 4 hours -- this reads the run artifact the child
    already wrote and emits ONE compact line per step plus a summary.

    Deliberately reports the PREVIOUS run, on the next tick. The launch is
    fire-and-forget by design (`ops_refresh.py` documents that making it
    blocking stalled this worker's tick loop and contributed to an OOM), so
    there is no point at which this function could wait for a result. Reading
    last tick's artifact costs nothing and cannot stall anything.

    Never raises: an observability side-effect must not be able to break the
    autorun it is describing -- the same rule `_append_soccer_book_quotes`
    follows, and the reason a failing shard append stayed silent.
    """
    try:
        artifacts_dir = str((last_status or {}).get("artifactsDir") or "").strip()
        stamp = str((last_status or {}).get("runStamp") or "").strip()
        if not artifacts_dir or (last_status or {}).get("reported"):
            return
        result_path = Path(artifacts_dir) / "odds_refresh.json"
        if not result_path.exists():
            # A launched run with no artifact is itself the finding: the child
            # died before writing anything. Say so -- silence here is what the
            # four-day outage looked like from outside.
            print(
                f"[live_odds_worker] SOCCER_PREGAME_RUN_NO_ARTIFACT stamp={stamp} "
                f"path={result_path} (child wrote nothing)",
                flush=True,
            )
            return
        payload = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
        results = payload.get("results") or []
        steps = []
        for entry in results if isinstance(results, list) else []:
            generation = (entry or {}).get("generation") or {}
            for step in generation.get("steps") or []:
                steps.append(step)
        ok_count = sum(1 for s in steps if s.get("ok") or s.get("return_code") == 0)
        failed = [s for s in steps if not (s.get("ok") or s.get("return_code") == 0)]
        print(
            f"[live_odds_worker] SOCCER_PREGAME_RUN_SUMMARY stamp={stamp} "
            f"steps={len(steps)} ok={ok_count} failed={len(failed)}",
            flush=True,
        )
        # Only the odds steps by name, plus every failure. The full 50-step list
        # every 4 hours is noise; the odds steps are the ones this outage was
        # about, and a failure anywhere is always worth a line.
        for step in steps:
            name = str(step.get("name") or "")
            is_odds = name.endswith("_odds")
            ok = bool(step.get("ok") or step.get("return_code") == 0)
            if is_odds or not ok:
                print(
                    f"[live_odds_worker] SOCCER_PREGAME_STEP name={name} ok={ok} "
                    f"rc={step.get('return_code')} skipped={step.get('skipped')}",
                    flush=True,
                )
    except Exception as exc:  # noqa: BLE001
        print(f"[live_odds_worker] SOCCER_PREGAME_RUN_SUMMARY_FAILED {type(exc).__name__}: {exc}", flush=True)


# PHASE 2 of the migration off the daily-update GHA cron. Phase 1 moved
# NFL/NCAAF/NCAAB to refresh-worker's weekly autorun (`render.yaml`); WNBA was
# never re-homed, so NOTHING called `refresh_wnba_oddsapi_props.main()` on any
# cadence. Measured 2026-08-17: `MAIN_ENTRY` 0 hits over 8h on BOTH workers, and
# `GAME_CARDS_CENSUS` 0 over ~2 days with the emitter confirmed present in both
# deployed SHAs. The GHA cron cannot cover it either -- it reads
# `RUN_FULL_PIPELINE` from `github.event.inputs`, which is empty on the
# `schedule` trigger, so full regeneration is manual-dispatch only.
#
# `phase="pregame"` IS LOAD-BEARING, NOT COPIED FROM SOCCER. This worker is 2GB
# and already carries WNBA SmartSim + live-lens load; `render.yaml` records sim
# workers cut to 1 and the WNBA sim count cut 500 -> 250 -> 100 fighting for that
# memory, against a WNBA refresh leg measured at ~1.3-1.5GB RSS. Pregame covers
# schedule/odds/props/picks and EXCLUDES the sim leg. A full-phase autorun here
# would OOM the service.
def _wnba_pregame_refresh_enabled() -> bool:
    # DEFAULT OFF. New periodic worker work is never free (`#241` caused a
    # production restart loop), and enabling it is a `render.yaml` change, which
    # is a deploy and therefore coordinator-owned.
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_WNBA_PREGAME_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _wnba_pregame_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_WNBA_PREGAME_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 14400)  # 4h, matching soccer's cadence for the same work.
    except ValueError:
        value = 14400
    return max(1, value)


def _wnba_pregame_refresh_lane() -> str:
    """An EXPLICIT lane, so this can never contend with the combined sweep.

    THE BUG THIS CLOSES, measured 2026-09-25 on live-odds-worker. This launch
    was the ONE autorun on this service that still passed no `lane=`, so it
    fell back to `_refresh_lane_key()` -- the shared `live-odds-worker` lane,
    which is the combined mlb/nhl/ncaaf sweep's lane. Its run (stamp
    20260925_212433) then held that mutex across two sweep attempts (21:24:58Z,
    21:26:24Z). NHL's pregame cadence is 7200s, so losing its slot cost it the
    whole interval: its collector produced nothing from 15:44:17Z and its board
    carried ZERO rows on a four-game night.

    Its three siblings on this service already do exactly this -- WNBA live
    (`_wnba_live_refresh_lane`), NCAAF lines, NFL lines -- and production runs
    two of these lanes concurrently as a matter of course (confirmed in a
    single fetch at 2026-09-25T22:13:53Z: `live-odds-worker` pid 6472 and
    `live-odds-worker-ncaaf-lines` pid 8532, both `running`).

    ON THE MEMORY QUESTION, because this container is 2GB and the split is what
    makes concurrency possible: the ~1.3-1.5GB RSS figure recorded above is the
    FULL phase. This autorun is `phase="pregame"`, which deliberately EXCLUDES
    the sim leg for exactly that reason. Measured during the concurrent window
    above, the container read 1,692-1,712MB of 2,048 but only 948-980MB
    UNRECLAIMABLE (46-48%) -- the rest is reclaimable page cache, so real
    headroom is ~1GB, not the ~340MB the `headroom` field reports. NOT MEASURED
    and stated so it is not cited as done: this autorun's own peak RSS.

    Overridable for tests / multi-instance setups, same as its siblings.
    """
    raw_value = str(os.environ.get("SYNDICATE_WNBA_PREGAME_REFRESH_LANE") or "").strip()
    return raw_value or "live-odds-worker-wnba-pregame"


def _wnba_pregame_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "wnba_pregame_autorun_status.json"


def _wnba_active_for_date(date_str: str) -> bool:
    active = {item.strip().lower() for item in _active_sports_for_date(date_str).split(",") if item.strip()}
    return "wnba" in active


def _report_previous_wnba_pregame_run(last_status: dict) -> None:
    """Print the PREVIOUS run's outcome to THIS worker's stdout.

    Same reason as `_report_previous_soccer_pregame_run` (`#433`): soccer odds
    stopped for FOUR DAYS with no visible error because `launch_refresh_run`
    spawns the child detached with stdout/stderr to DEVNULL, so the launch is
    otherwise the last thing anyone hears about the run. A silent WNBA autorun
    would reproduce exactly the invisibility this whole lane exists to fix.
    """
    if not last_status:
        return
    err = last_status.get("error")
    if err:
        print(f"[live_odds_worker] WNBA_PREGAME_AUTORUN_PREV date={last_status.get('date')} FAILED {err}", flush=True)
        return
    print(
        f"[live_odds_worker] WNBA_PREGAME_AUTORUN_PREV date={last_status.get('date')} "
        f"launched=ok runStamp={last_status.get('runStamp')} artifactsDir={last_status.get('artifactsDir')}",
        flush=True,
    )


def _launch_autorun_wnba_pregame_refresh() -> None:
    if not _wnba_pregame_refresh_enabled():
        return
    selected_date = central_today_iso()
    if not _wnba_active_for_date(selected_date):
        return
    status_path = _wnba_pregame_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    # BEFORE the cadence gate, for the same reason soccer does it: the gate
    # returns on most ticks, so reporting after it would surface the previous
    # run's outcome up to 4 hours late -- most of the way back to silence.
    _report_previous_wnba_pregame_run(last_status)
    if last_status and not last_status.get("reported"):
        try:
            write_json_file(status_path, {**last_status, "reported": True})
        except Exception:  # noqa: BLE001
            pass
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_wnba_pregame_refresh_interval_seconds()):
        return
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="wnba",
            phase="pregame",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode=str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MODE") or "full"),
            launch_mode="web_process",
            lane=_wnba_pregame_refresh_lane(),
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # Same fix as soccer's identical except-block, #472: preserve the
            # ORIGINAL epoch on contention instead of stamping a new one, so
            # one lost mutex race doesn't cost a full cadence window.
            write_json_file(status_path, {**last_status, "sports": "wnba", "date": selected_date, "error": f"{type(exc).__name__}: {exc}", "reported": False})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "wnba", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] WNBA_PREGAME_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    write_json_file(
        status_path,
        {
            "epoch": time.time(),
            "sports": "wnba",
            "date": selected_date,
            "artifactsDir": (result or {}).get("artifactsDir"),
            "runStamp": (result or {}).get("runStamp"),
            "reported": False,
        },
    )
    print(f"[live_odds_worker] WNBA_PREGAME_AUTORUN_LAUNCHED date={selected_date} phase=pregame", flush=True)


# `wnba-live-odds-capture-gap`, 2026-08-20. The pregame autorun above keeps
# WNBA's odds fresh before tip-off; nothing kept them fresh AFTER it, and that
# gap is what this fixes.
#
# ROOT CAUSE, confirmed live, not inferred. The general combined `phase=live`
# sweep (`live_refresh_loop.py`) launches `sports=mlb,wnba,soccer` together,
# once per tick (`SYNDICATE_LIVE_ODDS_REFRESH_INTERVAL_SECONDS`, default 60s).
# That combined run genuinely takes several minutes end to end (soccer alone
# runs `build_soccer_artifacts.py` sims), so almost every subsequent tick's
# `launch_refresh_run` collides with its OWN still-running prior launch and
# raises `ValueError: A refresh run is already active` -- confirmed directly
# in production logs, repeating every ~65-70s for 16+ minutes straight against
# a single service's own lane (`live-odds-worker`, pid 100 then pid 833).
# `_assert_no_active_refresh_run` is doing exactly its job; the tick cadence
# is just far shorter than the combined run's real duration, so the run that
# eventually DOES land almost never includes a completed WNBA leg -- WNBA's
# own fetch, when isolated (no mlb/soccer sharing the run), completes in
# under 400s every time it was tested.
#
# THE FIX IS ISOLATION, NOT A FASTER COMBINED RUN. An independent WNBA-only
# live trigger, same shape as the soccer/WNBA pregame autorons above:
#   - Its OWN cadence, long enough that a single WNBA-only run reliably
#     finishes before the next tick (measured mode=full WNBA-only duration:
#     ~368s; this uses a distinct, explicit refresh LANE so it can never
#     collide with the general combined sweep's lane even if both fire in
#     the same window -- `SYNDICATE_REFRESH_RUN_PER_SERVICE_LANES` is on in
#     production, so an explicit `lane=` string is honored directly).
#   - `mode="fast"`, not `"full"`. `refresh_wnba_oddsapi_props.py` runs its
#     OddsAPI snapshot fetch (the thing that actually writes book_quotes)
#     UNCONDITIONALLY; `mode="full"` additionally runs the SmartSim
#     prediction/edges/export pipeline (`if refresh_mode == "full": ...`),
#     which is real weight this needs to pay for repeatedly and does not.
#     `test_wnba_pregame_autorun.py`'s own warning -- "a full-phase autorun
#     here would OOM the service", against a refresh leg measured at
#     ~1.3-1.5GB RSS -- is exactly the risk `mode="fast"` avoids by never
#     entering that branch, which matters more here than for the pregame
#     autorun because this one is meant to repeat every few minutes for as
#     long as a game is live, not once per ~4h.
#   - Gated on `_wnba_has_live_game`, not merely "WNBA active today" (the
#     pregame gate's own check) -- there is nothing to refresh live-side
#     when nothing is live, and firing anyway would be pure waste.
def _wnba_live_refresh_enabled() -> bool:
    # DEFAULT OFF, same convention as every other autorun in this file --
    # new periodic worker work is never free (`#241`).
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_WNBA_LIVE_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _wnba_live_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_WNBA_LIVE_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        # 240s: comfortable margin over the measured mode=full standalone
        # duration (~368s is the UPPER bound this was measured against;
        # mode=fast skips the heaviest stage, so this is conservative, not
        # tight). Tunable without a code change once more data exists.
        value = int(raw_value or 240)
    except ValueError:
        value = 240
    return max(1, value)


def _wnba_live_refresh_lane() -> str:
    # Explicit and distinct from anything else, deliberately: this is what
    # keeps this launch from ever contending with the general combined
    # `phase=live` sweep's own (already self-colliding) lane. Overridable for
    # tests / multi-instance setups; the default is namespaced with the
    # service name it always runs on so a future reader does not need this
    # comment to know it is not shared.
    raw_value = str(os.environ.get("SYNDICATE_WNBA_LIVE_REFRESH_LANE") or "").strip()
    return raw_value or "live-odds-worker-wnba-live"


def _wnba_live_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "wnba_live_autorun_status.json"


def _report_previous_wnba_live_run(last_status: dict) -> None:
    """Same reason as `_report_previous_wnba_pregame_run` (`#433`): a launch
    that is fire-and-forget by design must still be OBSERVABLE, or a real
    failure here reproduces the exact silence this whole lane exists to fix.
    """
    if not last_status:
        return
    err = last_status.get("error")
    if err:
        print(f"[live_odds_worker] WNBA_LIVE_AUTORUN_PREV date={last_status.get('date')} FAILED {err}", flush=True)
        return
    print(
        f"[live_odds_worker] WNBA_LIVE_AUTORUN_PREV date={last_status.get('date')} "
        f"launched=ok runStamp={last_status.get('runStamp')} artifactsDir={last_status.get('artifactsDir')}",
        flush=True,
    )


def _launch_autorun_wnba_live_refresh() -> None:
    if not _wnba_live_refresh_enabled():
        return
    selected_date = central_today_iso()
    if not _wnba_has_live_game(selected_date):
        return
    status_path = _wnba_live_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    # BEFORE the cadence gate, same reason as every other autorun here:
    # reporting after it would surface the previous run's outcome up to a
    # full interval late.
    _report_previous_wnba_live_run(last_status)
    if last_status and not last_status.get("reported"):
        try:
            write_json_file(status_path, {**last_status, "reported": True})
        except Exception:  # noqa: BLE001
            pass
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_wnba_live_refresh_interval_seconds()):
        return
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="wnba",
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode="fast",
            launch_mode="web_process",
            lane=_wnba_live_refresh_lane(),
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # `#472`'s fix, same shape: preserve the ORIGINAL epoch on
            # contention so one lost mutex race costs a short retry, not a
            # full interval.
            write_json_file(status_path, {**last_status, "sports": "wnba", "date": selected_date, "error": f"{type(exc).__name__}: {exc}", "reported": False})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "wnba", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] WNBA_LIVE_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    write_json_file(
        status_path,
        {
            "epoch": time.time(),
            "sports": "wnba",
            "date": selected_date,
            "artifactsDir": (result or {}).get("artifactsDir"),
            "runStamp": (result or {}).get("runStamp"),
            "reported": False,
        },
    )
    print(f"[live_odds_worker] WNBA_LIVE_AUTORUN_LAUNCHED date={selected_date} phase=live mode=fast", flush=True)


# `ncaaf-live-cadence`, 2026-09-03. NCAAF PRICES ARE HOURS OLD ON A BOARD THAT
# CARRIES FIVE DAYS OF NCAAF GAMES, and the cause is not a slow run -- it is that
# NCAAF is only INVITED to a sweep once every two hours.
#
# MEASURED, not inferred, on 2026-09-03 (live-odds-worker logs + the served
# board + `ncaaf_source/tracking/book_quotes/*.state.json` read back from
# production):
#
#   * `ODDS_SWEEP_LAUNCHED` fires every ~90s and reads `sports=mlb,soccer` on
#     essentially every tick. NCAAF appears in exactly ONE launch between
#     17:09Z and 20:07Z: `sports=mlb,ncaaf,soccer` at 18:43:22Z.
#   * `PREGAME_CADENCE_DETAIL` names the gate and its number:
#     `ncaaf:marker_age_s=7042/interval_s=7200`. The 7200 comes from
#     `FIXTURE_CADENCE sport=ncaaf interval=7200 reason=near:4h_out` -- the
#     fixture-aware "near" tier, with `SYNDICATE_PREGAME_FIXTURE_AWARE_CADENCE`
#     true on this service.
#   * The observed gap was worse than the interval: last-seen stamps jump
#     **18:43:39Z -> 22:16:37Z, 3h33m**. NCAAF WAS launched at 20:43 (its marker
#     resets to `marker_age_s=89` one tick later) and no capture landed. Markers
#     are stamped BEFORE the launch by `#25`'s fail-closed rule, so a launch that
#     produces nothing costs a FULL interval -- at 7200s that is a 4-hour hole
#     from one lost run.
#   * The served board at 22:20:12Z: 4,644 of 5,928 NCAAF rows at
#     `quote_seen_age_seconds` 12,948s, scored `freshness_factor: 0.25`. The
#     h2h rows are the clean instrument -- a moneyline key carries no line, so it
#     is never orphaned by a line move, and 948 of 948 read the same 12,948s.
#
# THE FIX IS ISOLATION, AND THE REASON IS COST, NOT DURATION. This borrows the
# WNBA live autorun's shape below it, but not its diagnosis. WNBA's problem was a
# combined run colliding with itself; NCAAF's is that its cheap step is hostage
# to its expensive one. `refresh_odds_sources.py`'s NCAAF leg is three steps:
#
#     ncaaf_game_lines_oddsapi     ONE request. Billed per REQUEST at 3 credits
#                                  per region, and `SYNDICATE_LIVE_ODDS_GAME_LINE_REGIONS`
#                                  is `eu,us_ex` on this service, so `us,eu,us_ex`
#                                  = 9 credits. This is the step that writes the
#                                  prices the board reads.
#     ncaaf_player_props_oddsapi   ~130 events x 9 markets, billed per EVENT per
#                                  MARKET. Production `/api/ops/oddsapi/quota`
#                                  2026-09-03T22:50Z: ncaaf 113,843 calls for
#                                  9,495 credits -- cheap only because OddsAPI
#                                  returns nothing for most college events today.
#     ncaaf_lines_snapshot         the legacy bundle runner, which CANNOT run for
#                                  2026 (measured `STEP_FAIL` 2026-08-27).
#
# So this launches `mode="fast"`, which `RefreshStep.modes` now uses to drop the
# two expensive steps and keep the price capture. THE BUDGET, against the
# 5,000,000 cap (production read the same instant: `remaining 4,803,782`,
# `credits_per_hour 2,776`, `projected_30d_credits 1,998,715`):
#
#     300s cadence   12 runs/h x 9 credits = 108/h = 2,592/day
#     game-day gated (~4 of 7 days)         ~44,400 / 30 days
#     ALWAYS on, worst case                  77,760 / 30 days = 1.6% of the cap
#                                            and 3.9% on top of today's burn
#
# The cap is not the binding constraint at this cadence; the props step would
# have been (~1.7M/month at a 30-minute cadence on its own), which is exactly why
# it is excluded rather than throttled.
#
# ONE CALL REFRESHES EVERY DATE. `fetch_ncaaf_oddsapi_game_lines.py` takes
# whatever OddsAPI is quoting and shards each event by its OWN commence date, so
# a Thursday run also re-prices Saturday's slate. That is why the game-day gate
# below is not the narrowing it looks like.
#
# EXPLICIT, DISTINCT LANE, same reason WNBA's live autorun has one:
# `SYNDICATE_REFRESH_RUN_PER_SERVICE_LANES` is on in production, so an explicit
# `lane=` is honoured and this can never contend with the combined sweep's lane.
def _ncaaf_lines_refresh_enabled() -> bool:
    # DEFAULT OFF, the convention every autorun in this file uses. New periodic
    # worker work is never free (`#241` caused a production restart loop), and
    # this service was reading 96% of its 2,048MB with 81MB headroom on
    # 2026-09-03T22:24Z.
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_NCAAF_LINES_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _ncaaf_lines_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_NCAAF_LINES_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        # 300s. The run is one OddsAPI request plus an append to the date-sharded
        # quote log, so the margin over its own duration is large -- unlike
        # WNBA's 240s, which was fitted to a measured ~368s run. Deliberately not
        # 60s: the publish sweep re-streams whichever `book_quotes` shards
        # changed, and the 2026-09-05 shard alone is 22MB.
        value = int(raw_value or 300)
    except ValueError:
        value = 300
    return max(1, value)


def _ncaaf_lines_refresh_horizon_days() -> int:
    # 1 = today and tomorrow. Matches `WEEKLY_SPORTS_GAME_HORIZON_DAYS`' own
    # default and the Layer 2 shortlist horizon rather than this service's live
    # value of 7, because 7 would make this fire every hour of the season for
    # games four days out -- affordable, but it is periodic work on a service at
    # 96% memory and the prices that move are the ones near a kickoff.
    raw_value = str(os.environ.get("SYNDICATE_NCAAF_LINES_REFRESH_HORIZON_DAYS") or "").strip()
    try:
        return max(0, int(raw_value or 1))
    except ValueError:
        return 1


def _ncaaf_lines_refresh_lane() -> str:
    raw_value = str(os.environ.get("SYNDICATE_NCAAF_LINES_REFRESH_LANE") or "").strip()
    return raw_value or "live-odds-worker-ncaaf-lines"


def _ncaaf_lines_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "ncaaf_lines_autorun_status.json"


def _ncaaf_active_for_date(date_str: str) -> bool:
    active = {item.strip().lower() for item in _active_sports_for_date(date_str).split(",") if item.strip()}
    return "ncaaf" in active


def _ncaaf_has_games_within_horizon(date_str: str) -> bool:
    """Game-day gate, on the SAME predicate the ownership split already uses.

    `sport_has_games_within` is `live_refresh_loop._weekly_sport_claimed_by_fast_tick`'s
    implementation, and `#520` records what happens when a second copy of an
    ownership rule is grown next to the first. Nothing here decides ownership --
    this launch has its own lane -- but reusing the predicate means a schedule
    the rest of the system cannot read produces one answer, not two.

    `unknown_means_yes` is inherited: an unresolvable schedule over-captures at 9
    credits a run rather than going dark, and going dark is the failure this
    whole autorun exists to remove.
    """
    try:
        from syndicate.features.shared.schedule_adapter import sport_has_games_within

        return bool(sport_has_games_within("ncaaf", date_str, horizon_days=_ncaaf_lines_refresh_horizon_days()))
    except Exception:
        return True


def _report_previous_ncaaf_lines_run(last_status: dict) -> None:
    """Same reason as every other `_report_previous_*` here (`#433`): the launch
    is detached with stdout to DEVNULL, so without this the last thing anyone
    hears about a run is that it started.
    """
    if not last_status:
        return
    err = last_status.get("error")
    if err:
        print(f"[live_odds_worker] NCAAF_LINES_AUTORUN_PREV date={last_status.get('date')} FAILED {err}", flush=True)
        return
    print(
        f"[live_odds_worker] NCAAF_LINES_AUTORUN_PREV date={last_status.get('date')} "
        f"launched=ok runStamp={last_status.get('runStamp')} artifactsDir={last_status.get('artifactsDir')}",
        flush=True,
    )


def _launch_autorun_ncaaf_lines_refresh() -> None:
    if not _ncaaf_lines_refresh_enabled():
        return
    selected_date = central_today_iso()
    if not _ncaaf_active_for_date(selected_date):
        return
    if not _ncaaf_has_games_within_horizon(selected_date):
        return
    status_path = _ncaaf_lines_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    # BEFORE the cadence gate, same reason as every other autorun here.
    _report_previous_ncaaf_lines_run(last_status)
    if last_status and not last_status.get("reported"):
        try:
            write_json_file(status_path, {**last_status, "reported": True})
        except Exception:  # noqa: BLE001
            pass
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_ncaaf_lines_refresh_interval_seconds()):
        return
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="ncaaf",
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            # LOAD-BEARING, not copied from WNBA. `mode="fast"` is what drops
            # `ncaaf_player_props_oddsapi` (billed per event per market) and the
            # legacy bundle step, leaving the single 9-credit game-line request.
            # Without it this autorun would be the most expensive job on the
            # service instead of one of the cheapest.
            mode="fast",
            launch_mode="web_process",
            lane=_ncaaf_lines_refresh_lane(),
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # `#472`'s fix: preserve the ORIGINAL epoch on contention so one lost
            # mutex race costs a short retry rather than a full interval. That
            # rule matters more here than anywhere else in this file -- the
            # 3h33m hole this autorun exists to remove was itself a single lost
            # run charged at a full interval.
            write_json_file(status_path, {**last_status, "sports": "ncaaf", "date": selected_date, "error": f"{type(exc).__name__}: {exc}", "reported": False})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "ncaaf", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] NCAAF_LINES_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    write_json_file(
        status_path,
        {
            "epoch": time.time(),
            "sports": "ncaaf",
            "date": selected_date,
            "artifactsDir": (result or {}).get("artifactsDir"),
            "runStamp": (result or {}).get("runStamp"),
            "reported": False,
        },
    )
    print(
        f"[live_odds_worker] NCAAF_LINES_AUTORUN_LAUNCHED date={selected_date} phase=live mode=fast "
        f"lane={_ncaaf_lines_refresh_lane()} interval_s={_ncaaf_lines_refresh_interval_seconds()}",
        flush=True,
    )


# SOCCER LIVE, ITS OWN FAST LANE (lane `soccer-live-lane-priority`, 2026-10-10).
#
# Measured 10-10 11-14Z, EPL and Bundesliga in play: 86-87% of the loop's
# soccer-including sweeps were refused `lane_busy`, and the holders were the
# loop's OWN live sweeps (11-23 min each: artifacts for leagues not in play,
# nhl_oddsapi_refresh, ...). So an in-play soccer price was re-captured every
# 11-20 min, far past `opportunity_gate`'s 300 s observed ceiling, and every live
# soccer row went `dead` (10-09: 1,587 live props, 0 opportunity). Moving the
# pregame autorun off the shared lane (edb493a7) was necessary and not enough.
#
# This launches `phase=live mode=fast` soccer on its own lane while a match is in
# play. The soccer artifacts/history/players/rosters/picks/checklist steps are
# `modes=("full",)`, so the run is the in-play odds + props captures and the
# live-state poll -- seconds, and scoped to the events in play (single-digit
# Odds API calls per run, `_soccer_live_scope`). Both capture scripts append to
# the book_quotes tape themselves, so the board sees it without the full path.
#
# DEFAULT ON -- a deliberate, USER-APPROVED (2026-10-10) exception to this file's
# off-by-default convention for new periodic work (`#241`). That convention exists
# for memory pressure; this run is seconds of fetch scripts, and the local fleet
# derives role env only at `up`, so an env-gated default-off switch could not be
# turned on without restarting all three roles (cold board ~20 min).
# SYNDICATE_ENABLE_SOCCER_LIVE_REFRESH_AUTORUN=0 turns it off.
_SOCCER_LIVE_LEAGUES = (
    "epl", "la_liga", "bundesliga", "serie_a", "ligue_1", "mls",
    "eredivisie", "primeira_liga", "championship", "belgian_pro_league",
    # UEFA club competitions: in-play GAME odds only (refresh_odds_sources
    # gives them no live props step -- no model to price them against).
    "ucl", "uel", "uecl",
)


def _soccer_live_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_SOCCER_LIVE_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value not in {"0", "false", "no", "off"}


def _soccer_live_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_SOCCER_LIVE_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 120)
    except ValueError:
        value = 120
    return max(30, value)


def _soccer_live_refresh_lane() -> str:
    raw_value = str(os.environ.get("SYNDICATE_SOCCER_LIVE_REFRESH_LANE") or "").strip()
    return raw_value or "live-odds-worker-soccer-live"


def _soccer_live_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "soccer_live_autorun_status.json"


def _soccer_in_play_leagues(date_str: str) -> list[str]:
    """Leagues with a match IN PLAY now, from `live_state_<date>.json` -- the same
    signal `refresh_odds_sources._soccer_live_scope` scopes the run with. Any
    failure reads as none in play: the safe direction, since a wrong guess here
    costs credits."""
    try:
        from syndicate.features.soccer.sources import live_state_payload
    except Exception:  # noqa: BLE001
        return []
    leagues: list[str] = []
    for league in _SOCCER_LIVE_LEAGUES:
        try:
            payload = live_state_payload(league, date_str)
        except Exception:  # noqa: BLE001
            continue
        games = payload.get("games") if isinstance(payload, dict) else None
        if isinstance(games, dict) and games:
            leagues.append(league)
    return leagues


def _launch_autorun_soccer_live_refresh() -> None:
    if not _soccer_live_refresh_enabled():
        return
    selected_date = central_today_iso()
    in_play = _soccer_in_play_leagues(selected_date)
    if not in_play:
        return
    status_path = _soccer_live_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_soccer_live_refresh_interval_seconds()):
        return
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="soccer",
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode="fast",
            launch_mode="web_process",
            lane=_soccer_live_refresh_lane(),
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # The previous fast run is still going: keep the original epoch so the
            # next tick retries, rather than charging a full interval.
            write_json_file(status_path, {**last_status, "sports": "soccer", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "soccer", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] SOCCER_LIVE_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    write_json_file(
        status_path,
        {
            "epoch": time.time(),
            "sports": "soccer",
            "date": selected_date,
            "in_play_leagues": in_play,
            "artifactsDir": (result or {}).get("artifactsDir") or (result or {}).get("artifacts_dir"),
            "runStamp": (result or {}).get("runStamp") or (result or {}).get("run_stamp"),
        },
    )
    print(
        f"[live_odds_worker] SOCCER_LIVE_AUTORUN_LAUNCHED date={selected_date} phase=live mode=fast "
        f"lane={_soccer_live_refresh_lane()} in_play={','.join(in_play)} "
        f"interval_s={_soccer_live_refresh_interval_seconds()}",
        flush=True,
    )


# NBA LIVE, ITS OWN FAST LANE (lane `nba-live-board`, 2026-10-20; user: "layer 2 board isnt showing actuals for NBA live
# props or live sim projections ... this live data should feed kalshi/poly live bet decisions", then "Display + money on
# everything").
#
# Measured that afternoon with BOS @ DET in play: not one BOS @ DET quote (game or prop) had been seen in 15 minutes.
# Two causes, both fixed here:
#   * NBA's live capture rode the loop's shared live sweep (nba,nfl,ncaaf,soccer), which runs 10+ minutes and is
#     refused `lane_busy` meanwhile -- soccer's measured failure (`soccer-live-lane-priority`, above), now for NBA;
#   * the live phase runs `refresh_nba_oddsapi_props.py` WITHOUT `--force-refresh`, and its reuse gate
#     (`_existing_refresh_state`) has no age check, so a live run re-served the day's pregame snapshot.
# So this launches an NBA-only live run on its own lane, FORCED, every `SYNDICATE_NBA_LIVE_REFRESH_INTERVAL_SECONDS`
# (240) while `_nba_has_live_game` -- the fetcher's /events list includes games in progress.
#
# COST, stated: a forced pull fetches every NBA game left on the date (finished games drop off /events), about 20
# credits a game -- ~60 a pull on 10-20's 3 games, up to ~220 early on an 11-game night. At 240 s that is ~15 pulls an
# hour while any game is live. Scoping the pull to in-play games is the next saving (it needs the NBA snapshot to
# merge, not replace, a partial pull).
#
# DEFAULT ON -- user-approved 2026-10-20 ("Display + money on everything"), the same exception the soccer lane above
# records: the local fleet derives role env only at `up`, so a default-off switch could not be turned on without
# restarting every role. SYNDICATE_ENABLE_NBA_LIVE_REFRESH_AUTORUN=0 turns it off.
def _nba_live_refresh_enabled() -> bool:
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_NBA_LIVE_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value not in {"0", "false", "no", "off"}


def _nba_live_refresh_interval_seconds() -> int:
    # 60 s, was 240 (#811, lane `nba-live-pull-60s`, 2026-11-15): only the full-game lines repeat every minute -- the
    # fetcher's props clock (`SYNDICATE_NBA_IN_PLAY_PROPS_INTERVAL_SECONDS`, 240) keeps props and quarter/half lines
    # on the old cadence. SYNDICATE_NBA_LIVE_REFRESH_INTERVAL_SECONDS=240 restores the old cadence; the 60 s floor stays.
    raw_value = str(os.environ.get("SYNDICATE_NBA_LIVE_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 60)
    except ValueError:
        value = 60
    return max(60, value)


def _nba_live_refresh_lane() -> str:
    raw_value = str(os.environ.get("SYNDICATE_NBA_LIVE_REFRESH_LANE") or "").strip()
    return raw_value or "live-odds-worker-nba-live"


def _nba_live_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "nba_live_autorun_status.json"


def _nba_prior_slate_in_play() -> tuple[str | None, list[str]]:
    """`nba/live_lens.prior_slate_in_play`, never raising: (previous Central date, its games still in play)."""
    try:
        from syndicate.features.nba.live_lens import prior_slate_in_play

        return prior_slate_in_play()
    except Exception as exc:  # noqa: BLE001 -- the lane must keep running today's pulls
        print(f"[live_odds_worker] NBA_LIVE_AUTORUN_PRIOR_SLATE_ERROR {type(exc).__name__}: {exc}", flush=True)
        return None, []


def _launch_autorun_nba_live_refresh() -> None:
    if not _nba_live_refresh_enabled():
        return
    selected_date = central_today_iso()
    from syndicate.features.shared.live_refresh_loop import _nba_has_live_game

    prior_slate_games: list[str] = []
    if not _nba_has_live_game(selected_date):
        # #782: a game still in play at midnight Central is on the PREVIOUS date, which "is a game live today?"
        # never asks about, so its pulls stopped at the roll (11-11: last 05:59:52Z, OKC @ POR live to 06:30Z) and
        # the carryover board dead-laned every row of it. Inside the #776 re-sim's window, with the re-sim still
        # publishing that date's game In Progress, pull that DATE: the same forced in-play run it had at 23:59
        # (`--in-play-only` takes only games tipped within 3 h), filed under that date's shard.
        prior_date, prior_slate_games = _nba_prior_slate_in_play()
        if not (prior_date and prior_slate_games):
            return
        selected_date = prior_date
    status_path = _nba_live_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    if last_status and not last_status.get("reported"):
        err = last_status.get("error")
        print(f"[live_odds_worker] NBA_LIVE_AUTORUN_PREV date={last_status.get('date')} "
              + (f"FAILED {err}" if err else f"launched=ok runStamp={last_status.get('runStamp')}"), flush=True)
        try:
            write_json_file(status_path, {**last_status, "reported": True})
        except Exception:  # noqa: BLE001
            pass
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_nba_live_refresh_interval_seconds()):
        return
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="nba",
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode="fast",
            launch_mode="web_process",
            force_refresh=True,
            force_refresh_sports="nba",
            lane=_nba_live_refresh_lane(),
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # The previous run is still going: keep its epoch so the next tick retries rather than waiting a full interval.
            write_json_file(status_path, {**last_status, "sports": "nba", "date": selected_date,
                                          "error": f"{type(exc).__name__}: {exc}", "reported": False})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "nba", "date": selected_date,
                                          "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] NBA_LIVE_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    write_json_file(status_path, {"epoch": time.time(), "sports": "nba", "date": selected_date,
                                  "runStamp": (result or {}).get("runStamp") or (result or {}).get("run_stamp"),
                                  "reported": False})
    print(f"[live_odds_worker] NBA_LIVE_AUTORUN_LAUNCHED date={selected_date} phase=live mode=fast force=nba "
          f"lane={_nba_live_refresh_lane()} interval_s={_nba_live_refresh_interval_seconds()}"
          + (f" prior_slate_games={len(prior_slate_games)}" if prior_slate_games else ""), flush=True)


def _nfl_lines_refresh_enabled() -> bool:
    # DEFAULT OFF, this file's convention for new periodic work (`#241`).
    raw_value = str(os.environ.get("SYNDICATE_ENABLE_NFL_LINES_REFRESH_AUTORUN") or "").strip().lower()
    return raw_value in {"1", "true", "yes", "on"}


def _nfl_lines_refresh_interval_seconds() -> int:
    raw_value = str(os.environ.get("SYNDICATE_NFL_LINES_REFRESH_INTERVAL_SECONDS") or "").strip()
    try:
        value = int(raw_value or 300)
    except ValueError:
        value = 300
    return max(1, value)


def _nfl_lines_refresh_horizon_days() -> int:
    raw_value = str(os.environ.get("SYNDICATE_NFL_LINES_REFRESH_HORIZON_DAYS") or "").strip()
    try:
        return max(0, int(raw_value or 1))
    except ValueError:
        return 1


def _nfl_lines_refresh_lane() -> str:
    raw_value = str(os.environ.get("SYNDICATE_NFL_LINES_REFRESH_LANE") or "").strip()
    return raw_value or "live-odds-worker-nfl-lines"


def _nfl_lines_autorun_status_path() -> Path:
    return reports_root() / "refresh_status" / "latest" / "nfl_lines_autorun_status.json"


def _nfl_active_for_date(date_str: str) -> bool:
    active = {item.strip().lower() for item in _active_sports_for_date(date_str).split(",") if item.strip()}
    return "nfl" in active


def _nfl_has_games_within_horizon(date_str: str) -> bool:
    """Same predicate the ownership split uses; `unknown_means_yes` inherited."""
    try:
        from syndicate.features.shared.schedule_adapter import sport_has_games_within

        return bool(sport_has_games_within("nfl", date_str, horizon_days=_nfl_lines_refresh_horizon_days()))
    except Exception as exc:  # noqa: BLE001 -- an unreadable schedule over-captures rather than going dark
        print(f"[live_odds_worker] NFL_LINES_SCHEDULE_UNREADABLE {type(exc).__name__}: {exc}", flush=True)
        return True


def _report_previous_nfl_lines_run(last_status: dict) -> None:
    if not last_status:
        return
    err = last_status.get("error")
    if err:
        print(f"[live_odds_worker] NFL_LINES_AUTORUN_PREV date={last_status.get('date')} FAILED {err}", flush=True)
        return
    print(
        f"[live_odds_worker] NFL_LINES_AUTORUN_PREV date={last_status.get('date')} launched=ok "
        f"runStamp={last_status.get('runStamp')} artifactsDir={last_status.get('artifactsDir')}",
        flush=True,
    )


def _launch_autorun_nfl_lines_refresh() -> None:
    """NFL's twin of the NCAAF lines autorun (lane `live-inplay-board-cadence`).

    WHY NFL NEEDED ITS OWN LANE. Its in-play odds came only from the combined
    sweep, which runs `--sports mlb,wnba,ncaaf,soccer,...` `--mode full` and was
    MEASURED on 2026-09-19 at about an hour per pass, two passes overlapping. An
    in-play quote older than 300 s at grid build never reaches the board, so on
    that cadence NFL interval rows were stale before they were written.

    `mode="fast"` is what makes the cadence affordable, and it only became true
    for NFL in this same change: the step now passes `--mode` through, so a fast
    run fetches TEAM ODDS ONLY (plus this sport's configured segment markets,
    which `fetch_nfl_team_odds_local` appends to the shared quote log) and leaves
    player props -- the largest credit family on the platform -- to the full sweep.
    """
    if not _nfl_lines_refresh_enabled():
        return
    selected_date = central_today_iso()
    if not _nfl_active_for_date(selected_date):
        return
    if not _nfl_has_games_within_horizon(selected_date):
        return
    status_path = _nfl_lines_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    _report_previous_nfl_lines_run(last_status)
    if last_status and not last_status.get("reported"):
        try:
            write_json_file(status_path, {**last_status, "reported": True})
        except Exception:  # noqa: BLE001
            pass
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_nfl_lines_refresh_interval_seconds()):
        return
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="nfl",
            phase="live",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode="fast",
            launch_mode="web_process",
            lane=_nfl_lines_refresh_lane(),
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # `#472`: preserve the ORIGINAL epoch on contention, so one lost
            # mutex race costs a short retry rather than a full interval.
            write_json_file(status_path, {**last_status, "sports": "nfl", "date": selected_date, "error": f"{type(exc).__name__}: {exc}", "reported": False})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "nfl", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] NFL_LINES_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    write_json_file(
        status_path,
        {
            "epoch": time.time(),
            "sports": "nfl",
            "date": selected_date,
            "artifactsDir": (result or {}).get("artifactsDir"),
            "runStamp": (result or {}).get("runStamp"),
            "reported": False,
        },
    )
    print(
        f"[live_odds_worker] NFL_LINES_AUTORUN_LAUNCHED date={selected_date} phase=live mode=fast "
        f"lane={_nfl_lines_refresh_lane()} interval_s={_nfl_lines_refresh_interval_seconds()}",
        flush=True,
    )


def _soccer_pregame_refresh_lane() -> str | None:
    """The soccer pregame autorun's OWN refresh lane (lane `soccer-live-lane-priority`, 2026-10-09).

    It used to share the combined sweep's lane, and on the fleet a soccer pregame run
    took ~40 min of every 45 (`SYNDICATE_SOCCER_PREGAME_REFRESH_INTERVAL_SECONDS=2700`;
    10-09 17:57:16-18:36:55Z, 34 min of it `soccer_<league>_artifacts`). Every phase=live
    sweep in that window was refused `lane_busy` (118 refusals on 10-09), so in-play
    soccer quotes aged past the gate's 300 s observed ceiling and every live row went
    `dead`. Same shape as `_nfl_lines_refresh_lane`. The live props capture now MERGES
    into the pregame file (55655758), which is what makes the two safe to overlap.

    `SYNDICATE_SOCCER_PREGAME_REFRESH_LANE=combined` puts it back on the shared lane.
    """
    raw_value = str(os.environ.get("SYNDICATE_SOCCER_PREGAME_REFRESH_LANE") or "").strip()
    if raw_value.lower() in {"combined", "shared", "none"}:
        return None
    return raw_value or "live-odds-worker-soccer-pregame"


def _launch_autorun_soccer_pregame_refresh() -> None:
    if not _soccer_pregame_refresh_enabled():
        return
    selected_date = central_today_iso()
    if not _soccer_active_for_date(selected_date):
        return
    status_path = _soccer_pregame_autorun_status_path()
    last_status = read_json_file(status_path) or {}
    # BEFORE the cadence gate, deliberately. The gate returns on most ticks, so
    # reporting after it would emit the previous run's outcome only on the tick
    # that launches the NEXT one -- i.e. up to 4 hours late, which is most of
    # the way back to the silence this is fixing.
    _report_previous_soccer_pregame_run(last_status)
    if last_status and not last_status.get("reported"):
        # Mark reported so the summary is emitted once, not on every tick for
        # four hours. Written back with the rest of the record intact.
        try:
            write_json_file(status_path, {**last_status, "reported": True})
        except Exception:  # noqa: BLE001
            pass
    last_epoch = float((last_status or {}).get("epoch") or 0.0)
    if last_epoch > 0.0 and (time.time() - last_epoch) < float(_soccer_pregame_refresh_interval_seconds()):
        return
    lane = _soccer_pregame_refresh_lane()
    lane_kwargs = {"lane": lane} if lane else {}
    try:
        result = launch_refresh_run(
            date=selected_date,
            sports="soccer",
            phase="pregame",
            execution_mode="source",
            regions="us",
            skip_mirror=True,
            mode=str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MODE") or "full"),
            launch_mode="web_process",
            **lane_kwargs,
        )
    except Exception as exc:
        if _is_refresh_run_contention_error(exc):
            # Preserve the ORIGINAL epoch (from the last real success) rather
            # than stamping a new one -- see _is_refresh_run_contention_error.
            # Once that original interval elapses, every subsequent tick
            # retries again immediately instead of waiting out a second full
            # window earned by pure bad luck.
            write_json_file(status_path, {**last_status, "sports": "soccer", "date": selected_date, "error": f"{type(exc).__name__}: {exc}", "reported": False})
        else:
            write_json_file(status_path, {"epoch": time.time(), "sports": "soccer", "date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
        print(f"[live_odds_worker] SOCCER_PREGAME_AUTORUN_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    # `artifactsDir` and `runStamp` are what make the NEXT tick able to report
    # this run's outcome. Without them the summary has no artifact to read and
    # the launch is once again the last thing anyone hears about the run.
    write_json_file(
        status_path,
        {
            "epoch": time.time(),
            "sports": "soccer",
            "date": selected_date,
            "runStamp": result.get("run_stamp"),
            "artifactsDir": result.get("artifacts_dir"),
            "pid": result.get("pid"),
            "reported": False,
        },
    )
    print(
        f"[live_odds_worker] SOCCER_PREGAME_AUTORUN_LAUNCHED date={selected_date} "
        f"pid={result.get('pid')} stamp={result.get('run_stamp')} lane={lane or 'combined'}",
        flush=True,
    )


def _memory_trace_enabled() -> bool:
    return str(__import__("os").environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MEMORY_TRACE") or "").strip().lower() in {"1", "true", "yes", "on"}


def _rss_bytes() -> int | None:
    if psutil is None:
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            process = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x0400, False, os.getpid())
            if not process:
                return None
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            if ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        except Exception:
            try:
                with open("/proc/self/status", encoding="utf-8", errors="ignore") as handle:
                    for line in handle:
                        if line.startswith("VmRSS:"):
                            parts = line.split()
                            if len(parts) >= 2:
                                return int(parts[1]) * 1024
            except Exception:
                pass
            return None
        return None
    try:
        return int(psutil.Process().memory_info().rss)
    except Exception:
        try:
            with open("/proc/self/status", encoding="utf-8", errors="ignore") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            return int(parts[1]) * 1024
        except Exception:
            pass
        return None


def _largest_gc_object_summary() -> dict[str, object] | None:
    largest_size = -1
    largest_obj: object = None
    try:
        for obj in gc.get_objects():
            try:
                size = sys.getsizeof(obj)
            except Exception:
                continue
            if size <= largest_size:
                continue
            largest_size = size
            largest_obj = obj
    except Exception:
        return None
    if largest_size < 0:
        return None
    largest_type = type(largest_obj).__name__
    try:
        largest_len = len(largest_obj) if hasattr(largest_obj, "__len__") else None
    except Exception:
        largest_len = None
    payload: dict[str, object] = {"type": largest_type, "size_bytes": largest_size}
    if largest_len is not None:
        payload["len"] = largest_len
    # A container this big is a memory-spike smoking gun on its own, but "type
    # + len" alone isn't enough to trace it back to a call site. Sample its
    # shape so a future spike is identifiable straight from the log line
    # instead of needing another guess-and-deploy round to add this after
    # the fact.
    if largest_len and largest_len > 1000:
        try:
            if isinstance(largest_obj, (list, tuple)):
                sample = largest_obj[0]
                if isinstance(sample, dict):
                    payload["sample_keys"] = sorted(str(key) for key in sample.keys())[:20]
                else:
                    payload["sample_repr"] = repr(sample)[:200]
            elif isinstance(largest_obj, dict):
                keys = list(largest_obj.keys())
                payload["sample_keys"] = [str(key) for key in keys[:20]]
        except Exception:
            pass
    return payload


def _phase_memory_snapshot() -> dict[str, object]:
    return {
        "rss_bytes": _rss_bytes(),
        "largest_gc_object": _largest_gc_object_summary(),
    }


def _log_worker_memory(stage: str, **extra: object) -> None:
    if not _memory_trace_enabled():
        return
    payload: dict[str, object] = {
        "stage": stage,
        **extra,
    }
    payload.update(_phase_memory_snapshot())
    print(f"LIVE_ODDS_WORKER_MEMORY {json.dumps(payload, default=str, sort_keys=True)}", flush=True)


def _handle_stop(signum: int, _frame: object) -> None:
    # SAY WHICH SIGNAL STOPPED THE WORKER `[2026-10-02, lane layer2-freshness-1h]`.
    # On the fleet that day live-odds-worker exited cleanly mid-sleep at 17:52,
    # 17:58 and 18:03Z -- `loop_finally`, exit code 0, nothing else in the log --
    # and only this handler sets the stop event, so every one was a signal nobody
    # could attribute. Each costs ~6 min of odds capture (startup + supervisor
    # backoff). Never raises: a logging failure must not stop the stop.
    try:
        try:
            name = signal.Signals(signum).name
        except Exception:
            name = str(signum)
        print(
            f"[live_odds_worker] STOP_SIGNAL signal={name} pid={os.getpid()} ppid={os.getppid()} "
            f"utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
            flush=True,
        )
    except Exception:
        pass
    _LIVE_REFRESH_LOOP_STOP.set()


def _max_uptime_seconds() -> float | None:
    # Long-lived worker processes doing routine multi-sport file I/O every
    # tick accumulate page cache over hours of uptime that never gets
    # credited back (observed climbing from ~416MB to ~989MB container
    # memory in production with no single repeated expensive call to blame --
    # see docs/fix_notes_log.md). Render restarts the process on exit
    # regardless of exit code, so a periodic clean self-exit resets the
    # container's page cache to baseline instead of letting it climb
    # indefinitely toward another OOM kill. 0 or unset disables the restart.
    raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_WORKER_MAX_UPTIME_SECONDS") or "21600").strip()
    try:
        value = float(raw)
    except Exception:
        value = 21600.0
    if value <= 0:
        return None
    # +/-10% jitter so the restart doesn't land at the same wall-clock offset
    # every single day (which could otherwise coincide with a live game).
    jitter = value * random.uniform(-0.1, 0.1)
    return max(300.0, value + jitter)


def _memory_recycle_decision(
    *,
    rss_mb: float | None,
    uptime_seconds: float,
    children: list[int] | None,
    env: dict[str, str] | None = None,
) -> tuple[bool, str]:
    """(recycle, reason) for the live-odds role's declared RSS ceiling. Pure; never raises.

    `SYNDICATE_LOCAL_MEMORY_LIMIT_MB` is a declared Render-era budget that nothing enforced: the role ran
    580-1,220 MB over it (2026-11-29). DEFAULT OFF: `SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB` unset or <= 0
    means no behaviour change. When set, the loop restarts the role at the end of a tick (the uptime recycle's
    safe point) only when the whole tree is over that many MB, the process has been up at least
    `SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_MIN_UPTIME_SECONDS` (default 1800), and no child is alive. Unknown RSS
    or unknown children refuse.
    """
    source = os.environ if env is None else env
    try:
        threshold = float(str(source.get("SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB") or "").strip() or 0)
    except ValueError:
        threshold = 0.0
    if threshold <= 0:
        return False, "disabled"
    try:
        min_uptime = float(str(source.get("SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_MIN_UPTIME_SECONDS") or "").strip() or 1800)
    except ValueError:
        min_uptime = 1800.0
    if rss_mb is None:
        return False, "rss_unknown"
    if rss_mb < threshold:
        return False, "below_threshold"
    if uptime_seconds < min_uptime:
        return False, "min_uptime"
    if children is None:
        return False, "children_unknown"
    if children:
        return False, "children_running"
    return True, "recycle"


def _memory_recycle_check(uptime_seconds: float) -> bool:
    """Loop-side wrapper: reads the role's tree RSS and children, logs a held or fired decision. Never raises."""
    try:
        if not str(os.environ.get("SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB") or "").strip():
            return False
        from syndicate.features.shared.memory_observability import _local_process_tree_rss_bytes
        from syndicate.features.shared.worker_recycle import child_process_pids

        rss = _local_process_tree_rss_bytes()
        rss_mb = None if rss is None else rss / (1024 * 1024)
        recycle, reason = _memory_recycle_decision(
            rss_mb=rss_mb, uptime_seconds=uptime_seconds, children=child_process_pids(os.getpid())
        )
        if reason not in {"disabled", "below_threshold"}:
            tag = "MEMORY_RECYCLE_EXIT" if recycle else "MEMORY_RECYCLE_HELD"
            print(f"[live_odds_worker] {tag} reason={reason} rss_mb={rss_mb} uptime_s={int(uptime_seconds)}", flush=True)
        return recycle
    except Exception as exc:
        print(f"[live_odds_worker] MEMORY_RECYCLE_CHECK_FAILED {type(exc).__name__}: {exc}", flush=True)
        return False


def _run_tick() -> dict[str, object] | None:
    # #148: independent of the shared adaptive tick below (same relationship
    # as run_refresh_worker.py's own MLB sim tick, called every cycle
    # regardless of the queued-contract handling) -- its own interval gate
    # makes this a no-op on every call except when soccer's pregame refresh
    # is actually due, so calling it unconditionally here is cheap.
    try:
        _launch_autorun_soccer_pregame_refresh()
    except Exception as exc:
        print(f"[live_odds_worker] SOCCER_PREGAME_AUTORUN_ERROR {type(exc).__name__}: {exc}", flush=True)
    # Phase 2 (WNBA). Same shape and the same independence as soccer above: its
    # own interval gate makes this a no-op on every call except when due, and its
    # own try/except means a WNBA failure can never take down the soccer autorun
    # or the tick that follows.
    try:
        _launch_autorun_wnba_pregame_refresh()
    except Exception as exc:
        print(f"[live_odds_worker] WNBA_PREGAME_AUTORUN_ERROR {type(exc).__name__}: {exc}", flush=True)
    # `wnba-live-odds-capture-gap` and `ncaaf-live-cadence`: the two in-play
    # autoruns, each a no-op unless enabled, live/game-day and due, each in its
    # own try/except. Also called every ~30 s by the in-play capture thread
    # (`start_inplay_capture_loop`), under the same lock -- this call is what
    # keeps them running when that thread is switched off.
    _launch_inplay_capture_autoruns("loop")
    try:
        _log_worker_memory("tick_start")
        meta = _run_live_refresh_tick()
        _log_worker_memory("tick_end", ok=bool(meta.get("ok", False)), skipped=bool(meta.get("skipped")), error=meta.get("error"))
        print(f"LIVE ODDS REFRESH TICK: {meta.get('ok', False)}")
        if meta.get("skipped") or meta.get("error"):
            print(f"LIVE ODDS REFRESH SKIP/ERROR DETAIL: {meta.get('error')}", flush=True)
        return meta
    except Exception as exc:
        _log_worker_memory("tick_error", error=f"{type(exc).__name__}: {exc}")
        print(f"LIVE ODDS REFRESH ERROR: {exc}")
        return None


def _ncaaf_oddsapi_report_at_boot() -> None:
    """One-shot, OPT-IN: does the NCAAF team resolver survive contact with the
    REAL OddsAPI event list?

    `todo.md` `#558`. `scripts/fetch_ncaaf_oddsapi_game_lines.py` was built and
    proven entirely against a captured fixture -- the sandbox it was written in
    answers 403 to CONNECT for `api.the-odds-api.com`, so not one live call had
    ever been made. This service does reach OddsAPI (it fetches MLB and soccer
    lines every tick), which is why the check belongs here rather than in a
    checkout, and it is the same role `probe_exchange_markets.py` plays for the
    exchange clients.

    `--report` FETCHES BUT DOES NOT WRITE. One credit, no quote rows, so this
    can run before `SYNDICATE_ACTIVE_SPORTS` carries `ncaaf` and cannot leave a
    half-populated quote log behind if the resolver is wrong.

    THE READING IS `UNRESOLVED_TEAMS`, not the exit code. A school the resolver
    cannot place is a game whose card shows an empty market block -- which is
    indistinguishable on the board from "no book quoted it". This log line is
    the only place that difference is visible, which is the entire reason to
    spend a boot on it.

    **OFF BY DEFAULT, and meant to be turned off again.** Set
    `SYNDICATE_NCAAF_ODDSAPI_REPORT_ON_BOOT=1`, deploy, read the
    `[ncaaf_odds]` lines, then clear the flag. Nothing here raises past its own
    try/except: a diagnostic must never be able to stop this worker booting.
    """
    raw = str(os.environ.get("SYNDICATE_NCAAF_ODDSAPI_REPORT_ON_BOOT") or "").strip().lower()
    # THREE STATES, and the write one is spelled out rather than implied by a
    # truthy value. `#558`: the pregame sweep that would capture NCAAF runs on a
    # much slower cadence than the ~90s live loop, and this service was
    # restarted six times in one hour by other sessions -- each restart resetting
    # that slower timer before it came round. `write` runs the fetcher for real
    # so a capture can be OBSERVED rather than waited for; it is not a
    # replacement for the sweep, which remains the thing that keeps quotes fresh.
    if raw == "write":
        argv: list[str] = []
        mode = "write"
    elif raw in {"1", "true", "yes", "on"}:
        argv = ["--report"]
        mode = "report"
    else:
        # Says so out loud rather than returning in silence: when this runs the
        # question being asked is "did the flag reach this service", and a
        # silent no-op answers it identically to a probe that crashed.
        print("[live_odds_worker] NCAAF_ODDSAPI_REPORT_SKIPPED flag=off", flush=True)
        return
    try:
        from scripts.fetch_ncaaf_oddsapi_game_lines import main as _ncaaf_report_main

        print(f"[live_odds_worker] NCAAF_ODDSAPI_REPORT_START mode={mode}", flush=True)
        code = _ncaaf_report_main(argv)
        print(f"[live_odds_worker] NCAAF_ODDSAPI_REPORT_DONE mode={mode} exit={code}", flush=True)
    except Exception as exc:
        print(
            f"[live_odds_worker] NCAAF_ODDSAPI_REPORT_ERROR {type(exc).__name__}: {exc}",
            flush=True,
        )


def _kalshi_auth_probe_at_boot() -> None:
    """Can THIS service sign? Asked here because the answer is per-service.

    `refresh-worker` proving its credentials work says nothing about this
    worker: different service, different env block. And this is the one that
    places orders, so "can it sign" has to be answered before it is armed
    rather than discovered on the first submit -- where a 401 does not tell you
    whether the ORDER or the AUTH was rejected.

    Read-only: `probe_auth` asks for the balance. Nothing here can trade.
    """
    try:
        from syndicate.features.shared.kalshi_auth import probe_auth

        result = probe_auth()
        print(
            "[live_odds_worker] KALSHI_AUTH_PROBE"
            f" status={result.get('status')}"
            f" reason={result.get('reason')}"
            f" detail={result.get('detail')}"
            f" key_shape={result.get('key_shape')}"
            # Keys, never values.
            f" keys={result.get('keys')}"
            f" balance_present={result.get('balance_present')}",
            flush=True,
        )
    except Exception as exc:
        print(
            f"[live_odds_worker] KALSHI_AUTH_PROBE_ERROR {type(exc).__name__}: {exc}",
            flush=True,
        )


def _polymarket_us_auth_probe_at_boot() -> None:
    """Does the Polymarket US credential work, and what shape does a read take?

    THE ONLY EXCHANGE WE TRADE ON -- `api.polymarket.us`. A boot hook that pulled
    the GLOBAL on-chain venue for contrast was RETIRED 2026-08-27 (see the note
    above its former definition): nothing read it. The distinction still holds
    -- different host, different auth, different MONEY.

    Read-only: it asks for one market. Nothing here can place an order, and the
    probe reports the SHAPE that came back rather than parsing it -- the choice
    that caught Kalshi's ten wrong field names and its 100x price error before
    either reached an order.
    """
    try:
        from syndicate.features.shared.polymarket_us_auth import credentials_present, probe_auth

        if not credentials_present():
            # ABSENCE, NAMED. Distinct from a credential that exists and fails;
            # they need completely different responses and must never share a
            # line. Not an error -- the venue is simply not configured here.
            print(
                "[live_odds_worker] POLYMARKET_US_AUTH status=credentials_absent",
                flush=True,
            )
            return
        report = probe_auth()
        print(
            f"[live_odds_worker] POLYMARKET_US_AUTH ok={report.get('ok')}"
            f" base={report.get('base_url')}"
            f" payload_keys={report.get('payload_keys')}"
            f" row_keys={report.get('row_keys')}"
            f" count={report.get('count')}"
            f" reason={report.get('reason')}",
            flush=True,
        )
    except Exception as exc:
        # Type only, never the exception's full text -- a credential failure is
        # the one place a stack string can carry key material.
        print(
            f"[live_odds_worker] POLYMARKET_US_AUTH_FAILED {type(exc).__name__}",
            flush=True,
        )


def _print_param_probe(pm) -> None:
    """Which `/v1/markets` query params the venue honours. DIAGNOSTIC.

    Behind `SYNDICATE_POLYMARKET_US_PARAM_PROBE=1` because it costs ~25 signed
    calls and it has already answered its question: `closed=false` is the
    filter that reaches the current slate. Kept because the same technique
    settles the next unknown parameter cheaply.

    Read `control=` FIRST. Measured 2026-08-24T20:56:41Z it came back
    `ignored`, meaning this API silently discards unknown query params -- so
    every `ignored` verdict is uninformative and only `honoured` rows carry
    information. That is why the control exists.
    """
    params = pm.probe_market_query_params()
    print(
        f"[live_odds_worker] POLYMARKET_US_PARAMS status={params.get('status')}"
        f" control={params.get('control_outcome')}"
        f" ignored_is_meaningful={params.get('ignored_is_meaningful')}"
        f" honoured={params.get('honoured')}"
        f" rejected={params.get('rejected')}"
        f" baseline={params.get('baseline')}"
        f" reason={params.get('reason')}",
        flush=True,
    )
    for label, row in (params.get("results") or {}).items():
        if row.get("outcome") == "honoured":
            print(
                f"[live_odds_worker] POLYMARKET_US_PARAM_HIT {label}"
                f" query={row.get('query')!r} signature={row.get('signature')}",
                flush=True,
            )


def _polymarket_daily_book() -> None:
    """Write Polymarket's venue-native daily odds files. Never fatal.

    Reads the slate artifact that `persist_game_slate` just wrote, so this adds
    no venue traffic at all -- it is a second CONSUMER of one fetch, never a
    second caller.
    """
    try:
        from syndicate.features.shared.polymarket_us_markets import GAME_SLATE_ARTIFACT
        from syndicate.features.shared.refresh_state_store import read_json_file, reports_root
        from syndicate.features.shared.venue_daily_odds import (
            polymarket_daily_rows,
            record_venue_book,
        )

        payload = read_json_file(reports_root().joinpath(*GAME_SLATE_ARTIFACT)) or {}
        markets = payload.get("markets")
        if not isinstance(markets, list) or not markets:
            print("[live_odds_worker] POLYMARKET_DAILY_BOOK status=no_slate", flush=True)
            return
        # THE SLATE'S OWN STAMP, so a FROZEN FEED is distinguishable from a
        # flat market. Six consecutive daily-book lines on 2026-08-25 were
        # byte-identical while `persist_game_slate` was erroring every cycle --
        # the book read as "nothing moved" for an hour and the truth was
        # "nothing was fetched".
        report = record_venue_book(
            "polymarket",
            polymarket_daily_rows(markets),
            source_fetched_at=payload.get("fetched_at"),
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[live_odds_worker] POLYMARKET_DAILY_BOOK_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )
        return
    print(
        "[live_odds_worker] POLYMARKET_DAILY_BOOK"
        f" status={report.get('status')}"
        f" files={report.get('files')}"
        f" errors={report.get('file_errors')}"
        f" listed={report.get('listed')}"
        f" parsed={report.get('parsed')}"
        f" opened={report.get('opened')}"
        f" appended={report.get('appended')}"
        # THE COUNTERS THAT MAKE `appended=0` READABLE. Three different
        # problems with three different fixes -- no id, no price, nothing
        # moved -- and this line printed none of them, so an empty daily book
        # was unattributable for a whole day.
        f" unchanged={report.get('unchanged')}"
        f" unpriced={report.get('unpriced')}"
        f" no_id={report.get('skipped_no_id')}"
        # Non-zero means the FEED did not advance, so `unchanged` is not a
        # statement about the market.
        f" stale_source_files={report.get('stale_source_files')}"
        f" undated={report.get('undated')}"
        # Sports we do not model, counted by name. Polymarket's soccer league
        # codes surface here -- real markets in a sport we DO model, under
        # names we have not yet read.
        f" skipped={report.get('skipped_total')}"
        f" skipped_by_sport={report.get('skipped_by_sport')}"
        # BY FAMILY -- this is the number that says what a parser is still
        # owed, and `SPORTS_MARKET_TYPE_PROP` is a mixed bucket, so the family
        # is the venue's own type rather than anything inferred from it.
        f" unparsed={report.get('unparsed_by_family')}"
        # NO `depth_*` FIELDS HERE, DELIBERATELY, AND THIS IS THE REASON.
        # Kalshi's `DAILY_BOOK` line carries depth-capture counters
        # (`venue_daily_odds.format_depth_coverage`). This one does not,
        # because Polymarket supplies none of them: these rows are built
        # from `GAME_SLATE_ARTIFACT`, whose per-market shape is
        # `polymarket_us_markets._SLATE_STORAGE_FIELDS` (slug,
        # sportsMarketTypeV2, outcomes, outcomePrices, line, gameStartTime,
        # orderPriceMinTickSize, minimumTradeQty, orderable) -- no bid, no
        # size at touch, no volume, no open interest, no liquidity, and the
        # `_KEEP` trim upstream drops the rest first. `polymarket_daily_rows`
        # fills none of `DEPTH_FIELDS` for exactly that reason, and the
        # `bid_size`/`ask_size` capture added 2026-09-09 is Kalshi-only for the
        # same reason -- inventing a symmetric counter here would be a
        # fabricated number, not parity.
        #
        # `record_venue_book` still RETURNS the counters for this venue, and
        # they would read `absent == depth_points` on every field. Printing
        # that every 180 seconds would be a row of numbers restating a fact
        # about the fetch that this comment states once. If the slate ever starts
        # carrying depth, map it in `polymarket_daily_rows` and add
        # `format_depth_coverage(report)` here -- the report already has it.
        f" detail={report.get('detail')}",
        flush=True,
    )


def _polymarket_us_slate_refresh_tick() -> None:
    """Persist the Polymarket US game slate on a cadence, like Kalshi's.

    WHY A WRITER AT ALL. `venue_quote_adapters` reads ARTIFACTS, never venue
    APIs -- a second independent caller for one venue is a documented incident
    class here (`#139/#144` MLB, `#148` soccer). Kalshi already writes
    `intelligence/kalshi_markets.json` with its own `fetched_at`; OddsAPI
    writes `odds_history` shards. Polymarket had no equivalent, so its adapter
    refused by name on every cycle. This is that missing writer.

    Cadence is deliberate, not free: the slate costs ~33 signed calls (a
    binary-searched boundary plus ~18 pages). At the default 900s that is ~130
    calls an hour, against a venue whose rate limits nobody here has measured.

    THE ARTIFACT GOES OVER THE SHARED KEYVALUE BACKEND, not the HTTP
    allowlist. `write_json_file` under `reports/` is how `kalshi_markets.json`
    already crosses services (`artifact_publisher.py:35`'s own comment says so
    for `intelligence_state.json`), which is why this needs no
    HOT_ARTIFACT_PATTERNS entry -- and why the ~8MB ceiling applies instead.
    """
    import os

    if (os.environ.get("SYNDICATE_POLYMARKET_US_SLATE_REFRESH_ENABLED") or "1").strip().lower() in {"0", "false", "no", "off"}:
        return
    # LOWERED FROM 900s. THESE CALLS ARE FREE.
    #
    # Polymarket US is a direct API; unlike OddsAPI there is no per-call cost
    # to ration, so a 15-minute cadence was rationing a resource that is not
    # scarce. Exchange prices are also the freshest thing on the board -- they
    # move in-game, which is exactly when a 15-minute-old quote is worth least
    # and most likely to size a bet against a price nobody is showing.
    #
    # One cycle is ~37 requests (6-7 offset probes plus up to 30 pages), so
    # 180s is ~12 requests/minute sustained. That is comfortably inside what
    # this venue has tolerated and an order of magnitude below the burst that
    # drew Kalshi's http_429s.
    #
    # The floor drops to 60s so the override can go further when a slate is
    # worth watching closely; it stays a floor because the write is ~2.1MB and
    # an unbounded value here would put that on the keyvalue store in a loop.
    interval = _polymarket_us_slate_interval_seconds()

    # SINGLE-FLIGHT (lane `layer2-freshness-1h`, 2026-10-03). Two threads call
    # this -- the venue poll and the main loop -- and the gate below was a
    # check-then-set with no lock, so both could pass it and page the whole
    # catalogue at once. Measured on the fleet 02:45-04:08Z: 29 sweeps, 3 of
    # them under 90 s after the previous write -- a parallel duplicate of a
    # ~4-minute, ~156-page sweep. A caller that finds a sweep in flight returns
    # at once; the cadence is unchanged, so `execute_portfolio`'s 3x price-age
    # ceiling is unaffected.
    if not _POLYMARKET_SLATE_LOCK.acquire(blocking=False):
        return
    try:
        _polymarket_us_slate_refresh_locked(interval)
    finally:
        _POLYMARKET_SLATE_LOCK.release()


def _polymarket_us_slate_interval_seconds() -> int:
    """The slate writer's cadence: `SLATE_INTERVAL_SECONDS`, or the env override floored at 60 s.

    One resolver for the writer's own gate and for the main loop's due check
    (`_main_loop_polymarket_slate_step`), so the two can never disagree about
    when a sweep is due.
    """
    from syndicate.features.shared.polymarket_us_markets import SLATE_INTERVAL_SECONDS

    interval = SLATE_INTERVAL_SECONDS
    raw = str(os.environ.get("SYNDICATE_POLYMARKET_US_SLATE_INTERVAL_SECONDS") or "").strip()
    if raw:
        try:
            interval = max(60, int(raw))
        except ValueError:
            pass
    return interval


def _polymarket_us_slate_refresh_locked(interval: int) -> None:
    """The interval gate, the sweep and the write. Caller holds `_POLYMARKET_SLATE_LOCK`."""
    global _POLYMARKET_SLATE_LAST_RUN
    now = time.time()
    if _POLYMARKET_SLATE_LAST_RUN and (now - _POLYMARKET_SLATE_LAST_RUN) < interval:
        return
    _POLYMARKET_SLATE_LAST_RUN = now

    try:
        from syndicate.features.shared import polymarket_us_markets as pm
        from syndicate.features.shared.polymarket_us_auth import credentials_present

        if not credentials_present():
            print("[live_odds_worker] POLYMARKET_US_SLATE_WRITE status=credentials_absent", flush=True)
            return
        result = pm.persist_game_slate()
        print(
            f"[live_odds_worker] POLYMARKET_US_SLATE_WRITE status={result.get('status')}"
            f" written={result.get('written')} count={result.get('count')}"
            f" bytes={result.get('bytes')} headroom={result.get('headroom_bytes')}"
            f" truncated={result.get('truncated')}"
            # WHAT WE CHOSE NOT TO STORE, by date. Distinct from `truncated`,
            # which is what the VENUE had beyond our page budget. A slate that
            # dropped its far end silently makes the next
            # `market_unresolved_for_position` indistinguishable from the venue
            # not listing the market -- which is what happened on
            # `tsc-mlb-cin-sf-2026-08-25-7pt5` at 3:55 PM Central.
            f" fetched={result.get('fetched_count')}"
            f" dropped_for_size={result.get('dropped_for_size')}"
            f" dropped_by_date={result.get('dropped_by_date')}"
            f" kept_through={result.get('kept_through')}"
            f" game_types={result.get('game_types')}"
            f" reason={result.get('reason')}",
            flush=True,
        )
        # THE DAILY BOOK, from the SAME fetch. Capture-first: this records
        # every market the venue listed, including the 6,838
        # `market_type_not_a_game_line` and 1,064 segment rows the board join
        # refuses. They are already fetched and paid for; today they are
        # discarded without record, so an unparsed family is invisible rather
        # than counted.
        #
        # Reads the persisted slate rather than re-fetching -- becoming a
        # second independent caller of this venue is a documented incident
        # class in `venue_quote_adapters.py`.
        _polymarket_daily_book()
    except Exception as exc:  # noqa: BLE001 -- never fatal to the loop
        print(
            f"[live_odds_worker] POLYMARKET_US_SLATE_WRITE_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )


_POLYMARKET_SLATE_LAST_RUN: float = 0.0
_POLYMARKET_SLATE_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# THE MAIN LOOP'S SLATE CALL, OFF THE MAIN THREAD (todo #851, lane
# `polymarket-slate-off-odds-loop`).
#
# MEASURED 2026-11-19 (lane `live-odds-loop-attempt-spacing`), 482 main-loop
# iterations in the 00-05Z live windows of 11-15..11-18:
# - The slate sweep run synchronously HERE was 25.9% of all loop time. It took
#   92-233 s each time, and it was the larger part of 117 of the 125 iterations
#   with more than 120 s of post-tick work.
# - Every odds-sweep launch comes from this loop's odds tick (482 of 482), so
#   iteration length IS the odds-sweep attempt spacing: p50 100 s, p90 299 s.
# - The sweep is single-flight with the venue-poll thread, and
#   whichever thread finds it due pages the whole catalogue. This loop won 153
#   of 387 writes. On the other 234 its call returned at once and the order
#   below was priced off the last completed slate anyway.
#
# SWITCHED ON, a due sweep starts on a daemon thread and the loop goes straight
# on to the execution tick. The lock, the interval gate and the cadence are the
# writer's own and unchanged. The trade: an order placed on a pass where this
# loop would have run the sweep is priced off the previous completed slate
# (<= one interval plus one sweep old), still under `execute_portfolio`'s 3x
# ceiling (540 s by default), which fails closed by name (`POLYMARKET_ARTIFACT_STALE`;
# 0 such refusals 11-15..11-19).
#
# ABSENT = OFF = the inline call exactly as before. This is a betting change:
# it lands default-off and loads only in a betting-change window.
# ---------------------------------------------------------------------------
_POLYMARKET_SLATE_MAIN_LOOP_BACKGROUND_ENV = "SYNDICATE_POLYMARKET_SLATE_MAIN_LOOP_BACKGROUND"
_POLYMARKET_SLATE_BG_THREAD: threading.Thread | None = None


def _polymarket_slate_main_loop_background_enabled() -> bool:
    """On only for an explicit 1/true/yes/on. Absent or anything else = the inline call."""
    raw = str(os.environ.get(_POLYMARKET_SLATE_MAIN_LOOP_BACKGROUND_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _polymarket_slate_background_run() -> None:
    """The background thread's body: the writer itself, which never raises past its own guard."""
    try:
        _polymarket_us_slate_refresh_tick()
    except Exception as exc:  # noqa: BLE001 -- a daemon thread's exception is otherwise silent
        print(
            f"[live_odds_worker] POLYMARKET_SLATE_BACKGROUND_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )


def _main_loop_polymarket_slate_step() -> str:
    """The main loop's one slate call. Returns what it did: inline | background | in_flight | not_due.

    Off: `_polymarket_us_slate_refresh_tick()` on this thread, as before.
    On: nothing that pages the venue ever runs on this thread --
      * a sweep already running (this loop's previous background run, or the
        venue poll holding the lock) -> `in_flight`, and no second one;
      * the writer's own gate not yet due -> `not_due`, no thread started;
      * otherwise start the writer on a daemon thread and return `background`.
    The due check reads the same last-run stamp and interval the writer gates on,
    and the writer re-checks both under its lock, so a race costs one no-op thread.
    """
    global _POLYMARKET_SLATE_BG_THREAD

    if not _polymarket_slate_main_loop_background_enabled():
        _polymarket_us_slate_refresh_tick()
        return "inline"
    if _POLYMARKET_SLATE_BG_THREAD is not None and _POLYMARKET_SLATE_BG_THREAD.is_alive():
        return "in_flight"
    if _POLYMARKET_SLATE_LOCK.locked():
        return "in_flight"
    last = _POLYMARKET_SLATE_LAST_RUN
    if last and (time.time() - last) < _polymarket_us_slate_interval_seconds():
        return "not_due"
    thread = threading.Thread(
        target=_polymarket_slate_background_run,
        name="polymarket-slate-main-loop",
        daemon=True,
    )
    _POLYMARKET_SLATE_BG_THREAD = thread
    thread.start()
    print("[live_odds_worker] POLYMARKET_SLATE_MAIN_LOOP mode=background", flush=True)
    return "background"


def _polymarket_us_slate_probe_at_boot() -> None:
    """What the US venue actually lists for sport, by SHAPE.

    WHY THIS IS NOT THE RETIRED GLOBAL CATALOGUE PULL. That one pulled
    `gamma-api.polymarket.com` -- the GLOBAL, on-chain exchange. The funded
    account and the working credential are on `api.polymarket.us`. Pricing an
    edge on one book and filling it on the other is the "different money" error
    the auth modules were split in two to prevent, and at the odds layer it does
    not fail loudly: it produces plausible edges against prices that do not
    exist where the order lands.

    It stayed invisible because the global pull returned `count=100 sporting=0`
    on every cycle -- so no join was ever attempted, so nobody discovered the
    prices were from the wrong exchange.

    --------------------------------------------------------------------------
    THE SPORTS API ROUTES 404 ON THIS HOST. MEASURED, NOT ASSUMED.
    --------------------------------------------------------------------------

    2026-08-24T20:18:37Z, live-odds-worker `hvpj6`, ONE BOOT, ONE CREDENTIAL,
    0.6 seconds end to end:

        .602  GET /v1/markets                      ok=True, 29 row keys
        .752  GET /v2/leagues/mlb/events           http_404  code 5 NOT_FOUND
        .901  GET /v2/leagues/wnba/events          http_404
       38.100 GET /v2/leagues/nfl/events           http_404
       38.240 GET /v1/sports/teams/provider        http_404

    The three DOCUMENTED league slugs (`nfl`/`nba`/`mlb`) 404 identically to
    the four guessed ones, which rules out a bad slug: the ROUTE is absent. And
    a signed read of `/v1/markets` succeeding in the same second rules out the
    credential, the clock and the signature. The user-supplied Sports API docs
    describe a different host from the trading API.

    So this probe asks the route that EXISTS. `/v1/markets` carries
    `sportsMarketTypeV2`, `gameStartTime`, `orderPriceMinTickSize` and
    `minimumTradeQty` -- every field the join and the order need -- so the
    sporting slate is reachable by filtering it structurally, which is what
    `fetch_markets` does.

    The 404'd routes stay behind `SYNDICATE_POLYMARKET_US_SPORTS_PROBE=1`:
    diagnostic, not a standing feature. Re-probing a confirmed 404 on every
    boot is noise that would bury the line that matters, but deleting the call
    would lose the ability to re-check cheaply if the host is found.

    READ-ONLY, and it reports shapes rather than parsing them: the value
    vocabulary of `sportsMarketTypeV2` has still never been observed, and a
    guessed constant would return zero rows indistinguishably from a venue that
    lists no sport.
    """
    import os

    try:
        from syndicate.features.shared import polymarket_us_markets as pm
        from syndicate.features.shared.polymarket_us_auth import credentials_present

        if not credentials_present():
            print("[live_odds_worker] POLYMARKET_US_SLATE status=credentials_absent", flush=True)
            return

        # THE ROUTE THAT WORKS -- paged, and reporting SETTLED separately.
        #
        # The first run of this printed `sporting=500 of=500 orderable=500`,
        # which reads as a full healthy slate and was 500 NFL games that
        # finished nine months earlier, priced at certainty under
        # `active=true`. `live` is the only usable count; `duplicate_ids`
        # catches a venue that ignores `offset`, which is otherwise invisible
        # because every page simply looks full.
        catalogue = pm.fetch_markets(limit=500, max_pages=4)
        print(
            f"[live_odds_worker] POLYMARKET_US_CATALOGUE status={catalogue.get('status')}"
            f" sporting={catalogue.get('sporting')}"
            f" games={catalogue.get('games')} futures={catalogue.get('futures')}"
            f" game_types={catalogue.get('game_types')}"
            f" settled={catalogue.get('settled')} live={catalogue.get('live')}"
            f" rows={catalogue.get('total_rows')} pages={catalogue.get('pages')}"
            f" duplicate_ids={catalogue.get('duplicate_ids')}"
            f" orderable={catalogue.get('orderable')}"
            f" truncated={catalogue.get('truncated')}"
            f" window={catalogue.get('game_start_min')}..{catalogue.get('game_start_max')}"
            f" live_window={catalogue.get('live_start_min')}..{catalogue.get('live_start_max')}"
            f" types={catalogue.get('sports_market_types')}"
            f" market_types={catalogue.get('market_types')}"
            f" categories={catalogue.get('categories')}"
            f" statuses={catalogue.get('statuses')}"
            f" reason={catalogue.get('reason')}",
            flush=True,
        )
        # A SAMPLE OF THE LIVE ROWS, not the first rows -- the first rows are
        # exactly the settled ones that made the last run look healthy.
        live_sample = pm.fetch_markets(limit=500, max_pages=4, drop_settled=True)
        for row in (live_sample.get("markets") or [])[:5]:
            print(
                f"[live_odds_worker] POLYMARKET_US_MARKET"
                f" slug={row.get('slug')!r} type={row.get('sportsMarketTypeV2')!r}"
                f" start={row.get('gameStartTime')!r} outcomes={row.get('outcomes')!r}"
                f" prices={row.get('outcomePrices')!r}"
                f" tick={row.get('orderPriceMinTickSize')!r}"
                f" min_qty={row.get('minimumTradeQty')!r}"
                f" orderable={row.get('orderable')}"
                f" question={str(row.get('question'))[:90]!r}",
                flush=True,
            )

        # THE JOINABLE SLATE, swept whole -- there is no boundary to locate
        # (`todo.md` #559). The budget MUST match the writer's, and this line
        # is why: measured 2026-08-26T00:06:13Z, minutes after the sweep went
        # live, this diagnostic still carried `max_pages=30` and printed
        #
        #     POLYMARKET_US_GAMES games=4674 rows=15000 pages=30 truncated=True
        #
        # while `persist_game_slate` -- the call that actually writes the
        # artifact -- reported `count=17413 truncated=False` on the same boot.
        # 30 pages sufficed only while the scan started at offset ~21,000; a
        # sweep from 0 needs ~46. A diagnostic that under-reads its own subject
        # by 73% is the failure this whole audit is about, one layer in: a
        # number that looks like coverage and is a property of the reader.
        slate = pm.fetch_game_markets(limit=500, max_pages=200)
        print(
            f"[live_odds_worker] POLYMARKET_US_GAMES status={slate.get('status')}"
            f" start_offset={slate.get('start_offset')}"
            f" boundary_probes={slate.get('boundary_probes')}"
            f" monotonic={slate.get('boundary_monotonic')}"
            f" games={slate.get('games')} futures={slate.get('futures')}"
            f" rows={slate.get('total_rows')} pages={slate.get('pages')}"
            f" duplicate_ids={slate.get('duplicate_ids')}"
            f" truncated={slate.get('truncated')}"
            f" orderable={slate.get('orderable')}"
            f" game_types={slate.get('game_types')}"
            f" window={slate.get('game_start_min')}..{slate.get('game_start_max')}"
            f" reason={slate.get('reason')}",
            flush=True,
        )
        for row in (slate.get("markets") or [])[:6]:
            print(
                f"[live_odds_worker] POLYMARKET_US_GAME slug={row.get('slug')!r}"
                f" type={row.get('sportsMarketTypeV2')!r}"
                f" start={row.get('gameStartTime')!r}"
                f" outcomes={row.get('outcomes')!r} prices={row.get('outcomePrices')!r}"
                f" tick={row.get('orderPriceMinTickSize')!r}"
                f" question={str(row.get('question'))[:70]!r}",
                flush=True,
            )

        # WHERE do game markets live in the `closed=false` ordering?
        # games=0 across the first 2,000 rows, and moneylines are known to
        # exist here (the unfiltered query returns them). Deeper, or absent?
        # Samples ~8 offsets at 5 rows each rather than sweeping linearly.
        landscape = pm.probe_offset_landscape(
            # MEASURED 2026-08-24T21:26:36Z: game markets start around 16000
            # and the collection ends between 16000 and 32000. Sampling near
            # that boundary is worth more than another look at offset 0.
            offsets=(0, 8000, 12000, 16000, 18000, 20000, 24000, 28000),
        )
        print(
            f"[live_odds_worker] POLYMARKET_US_OFFSETS status={landscape.get('status')}"
            f" first_game_offset={landscape.get('first_game_offset')}"
            f" reason={landscape.get('reason')}",
            flush=True,
        )
        for offset, sample in (landscape.get("samples") or {}).items():
            print(
                f"[live_odds_worker] POLYMARKET_US_OFFSET at={offset} {sample}",
                flush=True,
            )

        # WHICH QUERY PARAMS DOES `/v1/markets` HONOUR?
        # ANSWERED 2026-08-24T20:56:41Z: `closed=false`. `fetch_markets` sends
        # it now, so this is behind a flag rather than ~25 signed calls a boot.
        if (os.environ.get("SYNDICATE_POLYMARKET_US_PARAM_PROBE") or "").strip() == "1":
            _print_param_probe(pm)

        # THE LEGACY `/v1` SPORTS ROUTES, which are NOT covered by the 404
        # above. Only `/v1/sports/teams/provider` was tested -- the `provider`
        # VARIANT -- and `/v1/sports` and `/v1/sports/teams` share the prefix
        # that works for `/v1/markets`. "That variant needs different
        # arguments" and "no sports data on this host" are different claims
        # with opposite consequences, so this asks rather than assuming.
        v1 = pm.probe_v1_sports_routes()
        for name, route in (v1.get("routes") or {}).items():
            print(
                f"[live_odds_worker] POLYMARKET_US_V1 route={name}"
                f" status={route.get('status')} count={route.get('count')}"
                f" payload_keys={route.get('payload_keys')}"
                f" row_keys={route.get('row_keys')}"
                f" reason={route.get('reason')}",
                flush=True,
            )

        if not (os.environ.get("SYNDICATE_POLYMARKET_US_SPORTS_PROBE") or "").strip() == "1":
            # See the docstring: confirmed 404, re-checkable on demand.
            print(
                "[live_odds_worker] POLYMARKET_US_SLATE status=skipped"
                " reason=sports_routes_404_on_this_host_measured_2026-08-24T20:18:37Z"
                " (set SYNDICATE_POLYMARKET_US_SPORTS_PROBE=1 to re-check)",
                flush=True,
            )
            return

        for sport in ("mlb", "wnba", "nfl"):
            slate = pm.fetch_league_slate(sport, limit=100, max_pages=3)
            print(
                f"[live_odds_worker] POLYMARKET_US_SLATE sport={sport}"
                f" status={slate.get('status')}"
                f" slug={slate.get('league_slug')} documented={slate.get('slug_documented')}"
                f" events={slate.get('event_count')} markets={slate.get('market_count')}"
                f" orderable={slate.get('orderable')}"
                f" no_markets={slate.get('events_without_markets')}"
                f" types={slate.get('sports_market_types')}"
                f" payload_keys={slate.get('payload_keys')}"
                f" event_keys={slate.get('event_keys')}"
                f" reason={slate.get('reason')}",
                flush=True,
            )
        teams = pm.fetch_teams("mlb")
        index = pm.team_alias_index(teams.get("teams") or [])
        print(
            f"[live_odds_worker] POLYMARKET_US_TEAMS status={teams.get('status')}"
            f" provider={teams.get('provider')} count={teams.get('count')}"
            f" aliases={len(index)} reason={teams.get('reason')}",
            flush=True,
        )
    except Exception as exc:
        print(
            f"[live_odds_worker] POLYMARKET_US_SLATE_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )


def _polymarket_spread_sign_audit_at_boot() -> None:
    """Which team does a Polymarket spread's sign belong to? Read-only, opt-in.

    Spreads are refused on every sport by name -- `execute_portfolio`'s
    `spread_side_needs_verified_team_mapping` and `venue_quote_adapters`'
    matching refusal -- because a spread's outcomes are signed numbers
    (`["-1.50","+1.50"]`) and name no team. That cost 1,519 quotes per cycle on
    2026-08-25.

    Two of the three facts needed to lift it are confirmed from production
    (the slug's `pos`/`neg` token labels `outcomes[0]`, 5 rows of 5; each
    fixture's ladder is symmetric about zero). The third -- home or away -- is
    not readable from any log line this worker emits, which is why this exists.

    Wrapped whole: a diagnostic that can stop the loop it is diagnosing is
    worse than no diagnostic.
    """
    try:
        from scripts.audit_polymarket_coverage import run_spread_audit_if_enabled

        run_spread_audit_if_enabled()
    except Exception as exc:  # noqa: BLE001
        print(
            f"[live_odds_worker] POLYMARKET_SPREAD_SIGN_AUDIT_FAILED"
            f" {type(exc).__name__}: {exc}",
            flush=True,
        )


def _polymarket_offset_boundary_probe_at_boot() -> None:
    """Probe a ladder of offsets below the live game-block boundary. Opt-in.

    Exists because two facts moved together on 2026-08-25 and only one of them
    can be true: `start_offset` jumped 12,142 -> 20,987 while `games` fell
    13,255 -> 7,936 on a scan reporting `truncated=False`, and MLB full-game
    spreads left the join's index entirely over the same window. Either the
    venue stopped listing them or our boundary search stopped seeing them --
    opposite fixes, and no log line distinguishes them.

    Wrapped whole: a diagnostic must not be able to stop the loop it diagnoses.
    """
    try:
        from scripts.audit_polymarket_coverage import run_offset_probe_if_enabled

        run_offset_probe_if_enabled()
    except Exception as exc:  # noqa: BLE001
        print(
            f"[live_odds_worker] POLYMARKET_OFFSET_BOUNDARY_PROBE_FAILED"
            f" {type(exc).__name__}: {exc}",
            flush=True,
        )


def _game_line_grade_audit_at_boot() -> None:
    """Print the raw facts behind each game-line verdict, once, for eyeballing.

    Game lines returned -16.4% on 79 bets at a 35.44% win rate while totals
    returned +24.03% -- and game lines are the ones this session's own code
    started grading hours earlier. A consistent sign inversion looks exactly
    like that, and passes every guard already in place.

    Boot-time and one-shot: this is a question being asked, not a monitor.
    """
    try:
        from datetime import date, timedelta

        from syndicate.features.shared.paper_settlement import audit_game_line_grades

        # Yesterday's slate is the one with settled game lines on it; today's
        # are mostly still in progress.
        for offset in (1, 0):
            audit_game_line_grades((date.today() - timedelta(days=offset)).isoformat())
    except Exception as exc:
        print(
            f"[live_odds_worker] GRADE_AUDIT_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )


# `_polymarket_catalogue_at_boot()` REMOVED 2026-08-27. It fetched the GLOBAL
# on-chain exchange (`gamma-api.polymarket.com`) on every boot, and nothing read
# the result.
#
# MEASURED, twice and independently: every boot logged
# `POLYMARKET_CATALOGUE status=ok count=100 sporting=0` -- 12 of 12 boots over
# 2026-08-26..27, zero sporting markets on any of them. `polymarket_us_markets`'
# own header records the same `count=100 sporting=0` from 2026-08-24 and states
# why it could never have fed an order: the global rows carry no
# `orderPriceMinTickSize` / `minimumTradeQty`.
#
# IT WAS THE WRONG EXCHANGE. The funded account and the working credential are
# on `api.polymarket.us`, which `portfolio_commit` already reads at ~17,300
# markets. Different exchange, different book, different money.
#
# ITS PURPOSE IS ALREADY SERVED. The docstring said the value was the QUESTION
# sample, to write a join from. That join exists -- `polymarket_board_join`,
# against the US slate -- and `_polymarket_us_slate_probe_at_boot()` below
# reports its shape at boot.
#
# THE LOG LINE WAS THE ACTIVE HARM, not the wasted fetch. `status=ok count=100`
# is what anyone grepping for Polymarket coverage finds first, and it describes
# an exchange we do not trade on. `6d520b03` fixed the pagination bug that
# capped it at 100, so it would have started reporting hundreds of rows per boot
# at 20 requests instead of 1 -- a bigger number, equally unusable, and more
# convincing.
#
# `scripts/probe_polymarket.py` remains for a manual look at the global
# exchange, so nothing diagnostic is lost.
#
# Found by lane `polymarket-catalogue-pagination` (session syndicate-f8), who
# correctly did not edit this file because this lane claims it. Verified here
# before removal: the boot hook was the only caller of
# `run_polymarket_odds_refresh`, and the 12 boot lines were re-read from the
# Render logs API rather than taken on report.
#
# `pipeline/polymarket_odds_refresh.py` still exists and still has tests, but
# now has NO production caller -- left in place deliberately rather than deleted
# on one lane's judgement.


def _kalshi_series_catalogue_at_boot() -> None:
    """Which series does Kalshi list -- now asked with a SIGNED read.

    The unauthenticated catalogue call returned `http_429` from both public
    hosts while an authenticated call succeeded in the same minute. `_get` now
    signs when a credential is present, so this is the same question asked from
    a quota we are actually entitled to.
    """
    try:
        from syndicate.features.shared.kalshi_client import discover_series, series_matching

        # Imported HERE, not inside the auto-registration `try` below. A name
        # bound inside a try is unbound on the except path, and that is exactly
        # how `BET_STATUS_FAILED` shipped a block that had never once executed.
        from syndicate.features.shared.kalshi_catalogue import sport_for_series

        report = discover_series()
        tickers = report.get("tickers") or []
        print(
            "[live_odds_worker] KALSHI_SERIES_CATALOGUE"
            f" status={report.get('status')}"
            f" count={report.get('count')}"
            f" container={report.get('container_key')}"
            f" payload_keys={report.get('payload_keys')}"
            f" row_keys={report.get('row_keys')}"
            f" errors={report.get('errors')}",
            flush=True,
        )
        if report.get("status") != "ok":
            # No per-sport lines on a failed catalogue: `n=0` would read as
            # "Kalshi does not list it" when the truth is "we could not ask".
            print(
                "[live_odds_worker] KALSHI_SPORT_UNKNOWN reason=catalogue_unavailable",
                flush=True,
            )
            return
        # TITLES, not just tickers. `KXWNBATEAMTOTAL` is legible; most are not,
        # and the question tonight is which of the 91 is a PLAYER PROP -- the
        # only shape that can be joined on (player, market, line) and graded
        # without an event mapping that does not exist. A ticker list cannot
        # answer that and a title list can.
        titled = report.get("titles") or {}
        # AUTO-REGISTER the player-prop series Kalshi lists. Four were
        # hand-written; the catalogue has 13,389, and every sport added by hand
        # is a sport somebody has to remember. Registered only when the TITLE
        # says "Player <stat>" AND `market_keys` resolves that stat for that
        # sport -- either alone is a guess.
        try:
            from syndicate.features.shared.kalshi_catalogue import (
                auto_series_from_catalogue,
                register_discovered,
            )

            discovered = auto_series_from_catalogue(titled)
            result = register_discovered(discovered)
            print(
                "[live_odds_worker] KALSHI_AUTO_SERIES"
                f" added={result.get('added')}"
                f" total_discovered={result.get('total_discovered')}",
                flush=True,
            )
        except Exception as exc:
            print(
                f"[live_odds_worker] KALSHI_AUTO_SERIES_ERROR {type(exc).__name__}: {exc}",
                flush=True,
            )

        # THE PROP CANDIDATES, MAPPED OR NOT. This is what tells us which
        # series to add for a new sport, and it prints the ones we CANNOT price
        # as well as the ones we can -- a list of only what already works
        # cannot distinguish "Kalshi does not list it" from "we have no
        # vocabulary for it", which is exactly how 317 NFL series sat behind
        # `classified_n=0`. Soccer can only surface here: Kalshi names those
        # series by COMPETITION, so there is no sport token to add until the
        # real prefixes have been seen.
        try:
            from syndicate.features.shared.kalshi_catalogue import prop_candidates

            candidates = prop_candidates(titled)
            unmapped = [c for c in candidates if not c.get("market")]
            print(
                f"[live_odds_worker] KALSHI_PROP_CANDIDATES n={len(candidates)}"
                f" mapped={len(candidates) - len(unmapped)} unmapped={len(unmapped)}",
                flush=True,
            )
            for cand in unmapped[:60]:
                print(
                    f"[live_odds_worker] KALSHI_PROP_UNMAPPED sport={cand.get('sport')}"
                    f" stat={cand.get('stat')!r} ticker={cand.get('ticker')}"
                    f" title={cand.get('title')!r}",
                    flush=True,
                )
        except Exception as exc:
            print(
                f"[live_odds_worker] KALSHI_PROP_CANDIDATES_ERROR {type(exc).__name__}: {exc}",
                flush=True,
            )

        # GAME-LINE SERIES, registered so they can be COUNTED. Registering is
        # not agreeing to bet them: `kalshi_board_join` keeps game lines behind
        # `SYNDICATE_KALSHI_GAME_LINES` and refuses an unresolved event by name.
        # This only makes totals, spreads, moneylines and their quarter/half and
        # alternate forms legible enough to measure.
        try:
            from syndicate.features.shared.kalshi_catalogue import (
                auto_game_series_from_catalogue,
                register_discovered,
            )

            game_found = auto_game_series_from_catalogue(titled)
            game_result = register_discovered(game_found)
            by_sport: dict[str, int] = {}
            for sport in game_found.values():
                by_sport[sport] = by_sport.get(sport, 0) + 1
            print(
                f"[live_odds_worker] KALSHI_GAME_SERIES found={len(game_found)}"
                f" added={len(game_result.get('added') or {})} by_sport={by_sport}",
                flush=True,
            )
        except Exception as exc:
            print(
                f"[live_odds_worker] KALSHI_GAME_SERIES_ERROR {type(exc).__name__}: {exc}",
                flush=True,
            )

        for token in ("WNBA",):
            found = series_matching([token], tickers)
            print(
                f"[live_odds_worker] KALSHI_SPORT {token} n={len(found)}",
                flush=True,
            )
            for ticker in found:
                print(
                    f"[live_odds_worker] KALSHI_SERIES {ticker} :: {str(titled.get(ticker) or '')[:70]}",
                    flush=True,
                )
        for token in ("NBA", "MLB", "NFL", "NHL"):
            # SUBSTRING MATCH, and the line says so. `KXWNBAPTS` contains
            # "NBA", so it appears under NBA here -- which read, in a log, as
            # the classifier having made exactly the mistake `_SPORT_TOKENS`
            # exists to prevent, and cost a diagnostic detour to disprove. The
            # classifier is `sport_for_series`; this is a catalogue census. A
            # diagnostic that cannot be told apart from the bug it is near is
            # worse than no diagnostic.
            found = series_matching([token], tickers)
            classified = [t for t in found if sport_for_series(t) == token.lower()]
            print(
                f"[live_odds_worker] KALSHI_SPORT {token}"
                f" ticker_substring_n={len(found)}"
                f" classified_n={len(classified)}"
                f" classified={classified[:12]}",
                flush=True,
            )
    except Exception as exc:
        print(
            f"[live_odds_worker] KALSHI_SERIES_CATALOGUE_ERROR {type(exc).__name__}: {exc}",
            flush=True,
        )


def _cancel_stale_enabled() -> bool:
    """Default ON. A stale resting order is not a neutral thing to leave: it
    cannot fill, and it blocks its own replacement. `off`/`0`/`false` disables."""
    raw = str(os.environ.get("SYNDICATE_EXECUTION_CANCEL_STALE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _live_ledger_at_boot() -> None:
    """Print every LIVE order the ledger holds, with the venue's own error.

    A BOOT DUMP RATHER THAN AN ENDPOINT, because the endpoint is not always
    reachable and a real position is not something to be unable to look at.
    Added 2026-08-24 after the first real order this system sent failed and the
    reason -- written to the ledger by `place_order` -- had no reader anywhere
    in the logs. Read-only, and bounded: live orders are capped per day by
    `execution_guard`, so this cannot become the 4.9GB log the shadow ledger
    once was.
    """
    try:
        from syndicate.features.shared.execution_ledger import LIVE, _load

        orders = [
            o
            for o in (_load().get("orders") or [])
            if str(o.get("mode") or "") == LIVE
        ]
    except Exception as exc:
        # An unreadable ledger is NOT "no live orders" and must never print as
        # one -- that is the same absence/failure confusion the live page
        # exists to keep apart.
        print(
            f"[live_odds_worker] LIVE_LEDGER_UNREADABLE {type(exc).__name__}: {exc}",
            flush=True,
        )
        return

    # CORRECT BEFORE REPORTING. Rows written before adapters declared
    # `venue_contacted` carry `failed` for orders that never left the process,
    # and `failed` charges the daily budget and can block the next live run.
    # Idempotent, so this is a no-op on every boot after the first.
    try:
        from syndicate.features.shared.execution_ledger import reclassify_presend_failures

        fixed = reclassify_presend_failures()
        if fixed.get("reclassified"):
            print(
                f"[live_odds_worker] LEDGER_RECLASSIFIED n={fixed.get('reclassified')}"
                f" orders={fixed.get('orders')}",
                flush=True,
            )
    except Exception as exc:
        print(
            f"[live_odds_worker] LEDGER_RECLASSIFY_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )

    # THEN ASK KALSHI WHAT IT ACTUALLY HOLDS. Reclassification above corrects
    # rows from what we KNOW happened locally; this corrects them from what the
    # VENUE says, which is the only account that can see a resting order fill
    # after we stopped watching it. Runs on this worker because this is where
    # the Kalshi credentials live and where the ledger is already being read.
    try:
        from syndicate.features.shared.execution_ledger import (
            reconcile_live_orders,
            repair_odds_unit_stakes,
        )

        # REPAIR BEFORE RECONCILING, so a stake stamped from AMERICAN ODDS is
        # corrected before `spent_today` feeds it to the guard on this tick.
        # Never raises -- a repair that could stop the reconcile pass would be
        # worse than the defect it cleans up.
        try:
            repaired = repair_odds_unit_stakes()
            if repaired.get("repaired"):
                print(
                    f"[live_odds_worker] LEDGER_ODDS_UNIT_REPAIR"
                    f" repaired={repaired.get('repaired')}"
                    f" before=${repaired.get('before')} after=${repaired.get('after')}"
                    f" skipped_ambiguous={repaired.get('skipped_ambiguous')}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001
            print(
                f"[live_odds_worker] LEDGER_ODDS_UNIT_REPAIR_FAILED"
                f" {type(exc).__name__}: {exc}",
                flush=True,
            )

        # BOTH VENUES. This called `reconcile_live_orders()` bare, and its
        # `venue` defaults to `"kalshi"` -- the same defect `execute_portfolio`
        # was fixed for on 2026-08-25 and which was left standing here. So the
        # PERIODIC pass, the one that exists precisely to catch a resting order
        # that fills after we stopped watching, never asked Polymarket
        # anything. Polymarket rows were only ever reconciled as a side effect
        # of a portfolio run happening to execute.
        #
        # Kalshi first and its result kept: the stale-cancel below is a VENUE
        # WRITE driven by `resting`, and widening what it acts on is a
        # different decision from widening what we read. Polymarket's pass runs
        # for its ledger corrections only.
        reconciled = reconcile_live_orders(venue="kalshi")
        try:
            reconcile_live_orders(venue="polymarket")
        except Exception as exc:
            print(
                f"[live_odds_worker] LEDGER_RECONCILE_FAILED venue=polymarket"
                f" {type(exc).__name__}: {exc}",
                flush=True,
            )

        # THEN PULL THE DEAD ONES OFF THE BOOK. Separate call, separate log,
        # because this is the only VENUE WRITE outside order placement -- a
        # read pass that quietly cancelled things would be the wrong shape to
        # run anywhere.
        #
        # Gated, and defaulting ON only because a resting order that has aged
        # out at a price the market has left behind cannot fill and holds its
        # own idempotency key hostage. `off` restores the old behaviour.
        if _cancel_stale_enabled() and reconciled.get("resting"):
            from syndicate.features.shared.execution_ledger import (
                cancel_stale_resting_orders,
            )

            cancel_stale_resting_orders(reconciled["resting"])

        if reconciled.get("changed"):
            # Re-read: the rows printed below are now stale by exactly the
            # corrections we just made, and a report of the pre-correction
            # state is worse than no report.
            orders = [
                o
                for o in (_load().get("orders") or [])
                if str(o.get("mode") or "") == LIVE
            ]
    except Exception as exc:
        print(
            f"[live_odds_worker] LEDGER_RECONCILE_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )

    print(f"[live_odds_worker] LIVE_LEDGER n={len(orders)}", flush=True)
    for order in orders[-25:]:
        print(
            f"[live_odds_worker] LIVE_LEDGER_ROW date={order.get('selected_date')}"
            f" status={order.get('status')} venue={order.get('venue')}"
            f" ticker={order.get('venue_ticker')}"
            f" sport={order.get('sport')} market={order.get('market')}"
            f" player={order.get('player_name')!r}"
            f" side={order.get('side')} line={order.get('line')}"
            f" price={order.get('requested_price')}"
            f" stake={order.get('requested_stake_dollars')}"
            f" fill_price={order.get('fill_price')}"
            f" outcome={order.get('outcome')}"
            f" error={order.get('error')!r}",
            flush=True,
        )


def _execution_interval_seconds() -> int:
    """How often to place, at most. Five minutes unless told otherwise.

    NOT the loop interval. This worker ticks as fast as 60s once a game is live,
    and a placer on that cadence would re-examine a plan far more often than the
    plan changes. The ledger refuses duplicates by key, so a faster cadence
    would cost nothing but noise -- but noise in the one log a person reads
    while money is moving is not free.
    """
    raw = os.environ.get("SYNDICATE_EXECUTION_INTERVAL_SECONDS")
    try:
        parsed = int(str(raw).strip())
    except (TypeError, ValueError):
        return 300
    return parsed if parsed > 0 else 300


_LAST_EXECUTION_AT: float | None = None


def _ledger_rebuild_tick() -> None:
    """Act on a venue-ledger rebuild REQUEST, if one is waiting. One file check.

    HERE because this process holds the venue credentials, and the rebuild reads
    both venues' settlement history (`venue_ledger_rebuild`'s docstring has
    why). Never raises: a diagnostic/repair path must not stop the placer.
    """
    try:
        from syndicate.features.shared.refresh_state_store import reports_root
        from syndicate.features.shared.venue_ledger_rebuild import process_rebuild_request

        result = process_rebuild_request(reports_root() / "intelligence")
        if result is None:
            return
        summary = result.get("summary") or {}
        print(
            "[live_odds_worker] LEDGER_REBUILD"
            f" mode={result.get('mode')} status={result.get('status')}"
            f" fetched={result.get('fetched')} rows={summary.get('rows')}"
            f" written={result.get('written')} skipped={result.get('skipped')}"
            f" errors={result.get('errors')}",
            flush=True,
        )
    except Exception as exc:
        print(f"[live_odds_worker] LEDGER_REBUILD_FAILED {type(exc).__name__}: {exc}", flush=True)


def _exit_tick(today: str) -> None:
    """Watch every open Kalshi position for a sell-before-settlement exit.

    `SYNDICATE_EXIT_MODE` is `paper` unless set `off` or `live`: paper sends
    nothing and records would-be exits plus each position's best bid, for the
    exit-vs-hold counterfactual. Never raises -- it shares a tick with the
    placer.
    """
    try:
        from syndicate.features.shared.execution_exits import exit_tick_line, run_exit_tick

        summary = run_exit_tick(today=today)
        if summary.get("status") != "off":
            print(exit_tick_line(summary), flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[live_odds_worker] EXIT_TICK_FAILED {type(exc).__name__}: {exc}", flush=True)


def _run_execution_tick() -> None:
    """Place today's committed plan, on this worker, on its own clock.

    WHY HERE. `execute_portfolio`'s own contract says live placement must never
    run inside `refresh-worker`: that service has 110 OOM kills on record and
    restarts mid-job, and a restart between submit and record is exactly what
    the ledger's write-ahead exists to survive rather than to invite. This
    worker is the other long-lived process, so this is where a live placer
    belongs.

    NOT `inline=True`. That flag makes `run_execution` refuse live mode
    structurally, which is correct on refresh-worker and would make this
    function silently pointless here.

    DARK BY DEFAULT and gated four separate ways before anything is sent:
    `SYNDICATE_EXECUTION_ENABLED`, then `SYNDICATE_EXECUTION_MODE=live`, then
    `SYNDICATE_EXECUTION_LIVE_ARMED`, then the caps and the kill switch inside
    `run_execution` itself. Absent any of them this is a no-op that costs one
    dict lookup, the same relationship as the disk-maintenance call above.
    """
    global _LAST_EXECUTION_AT

    try:
        from pipeline.execute_portfolio import execution_enabled

        if not execution_enabled():
            return

        now = time.monotonic()
        interval = _execution_interval_seconds()
        if _LAST_EXECUTION_AT is not None and (now - _LAST_EXECUTION_AT) < interval:
            return
        _LAST_EXECUTION_AT = now

        from pipeline.execute_portfolio import run_execution
        from syndicate.features.shared.timezone import central_today_iso

        # STAMP THE SWITCHES WHERE WEB CAN SEE THEM. They are env vars on THIS
        # process; the web service has none of them and reading its own env
        # reports `mode=paper armed=no` on a live, armed book. Written every
        # tick so `recorded_at` doubles as a heartbeat.
        try:
            from syndicate.features.shared.execution_ledger import record_execution_state

            record_execution_state(recorded_by="live-odds-worker")
        except Exception as exc:
            print(
                f"[live_odds_worker] EXECUTION_STATE_STAMP_FAILED {type(exc).__name__}: {exc}",
                flush=True,
            )

        # AND WHAT IS ACTUALLY IN THE ACCOUNTS. Same reason, same hop: the
        # credentials are env vars on THIS process and web has none of them, so
        # a balance can only reach the page by being stamped here.
        #
        # STAMPED IN THE SAME BREATH AS THE CAPS ABOVE deliberately -- the two
        # numbers a person compares are "what may I spend" and "what do I
        # have", and reading them minutes apart is how you conclude a cap is
        # safe against a balance that has since been drawn down.
        #
        # `print`, not `logger.info`: the latter never reaches Render's
        # collector on this service.
        try:
            from syndicate.features.shared.venue_balances import record_venue_balances

            _balances = record_venue_balances(recorded_by="live-odds-worker")
            print(
                "[live_odds_worker] VENUE_BALANCES "
                + " ".join(
                    f"{name}={row.get('status')}"
                    + (f":{row.get('dollars')}" if row.get("status") == "ok" else "")
                    for name, row in sorted((_balances.get("venues") or {}).items())
                ),
                flush=True,
            )
        except Exception as exc:
            # A balance is a nicety. It must never be able to stop the tick
            # that places orders.
            print(
                f"[live_odds_worker] VENUE_BALANCES_STAMP_FAILED {type(exc).__name__}: {exc}",
                flush=True,
            )

        # SETTLE FROM THE VENUE'S OWN RECORD, before placing anything.
        #
        # ORDER MATTERS AND THIS IS WHY IT RUNS FIRST: settling frees the day's
        # spend and closes positions, and `check_order` reads `spent_today` off
        # the ledger. Placing first would size tonight's slate against a book
        # that still counts yesterday's settled bets as open.
        #
        # Credentials live on THIS process, so this is the only place it can
        # run -- and it writes the execution ledger, which web must never do.
        try:
            from syndicate.features.shared.venue_settlement import settle_from_venue

            _settled = settle_from_venue()
            # EVERY COUNTER, not just the good one. `settled=0 awaiting=12` and
            # `settled=0 unjoinable=12` are opposite problems, and a line that
            # printed only the first number would read the same for both.
            #
            # **PRINT KEYS THAT EXIST.** This line carried `pnl_unattributed`
            # for as long as it has existed and NOTHING has ever produced that
            # key -- one grep hit repo-wide, and it was this print. So the
            # field read `pnl_unattributed=None` on every tick, which is
            # indistinguishable from a real zero. The counter was renamed
            # `pnl_derived` when several orders on one market stopped being
            # left with no number at all. A log line that names a dead key is
            # worse than one that omits it: it reports health on a field that
            # cannot go unhealthy.
            print(
                "[live_odds_worker] VENUE_SETTLEMENT "
                f"status={_settled.get('status')} settled={_settled.get('settled')} "
                f"already={_settled.get('already')} awaiting={_settled.get('awaiting')} "
                f"unjoinable={_settled.get('unjoinable')} "
                f"pnl_derived={_settled.get('pnl_derived')} "
                f"pnl_exceeded_own_fill={_settled.get('pnl_exceeded_own_fill')} "
                f"refused={_settled.get('refused')} errors={_settled.get('errors')} "
                f"by_venue={_settled.get('by_venue')} "
                f"unjoinable_split={_settled.get('unjoinable_split')}",
                flush=True,
            )
        except Exception as exc:
            print(
                f"[live_odds_worker] VENUE_SETTLEMENT_FAILED {type(exc).__name__}: {exc}",
                flush=True,
            )

        # SELF-HEAL (lane execution-alerts, user yes 2026-10-19): a Kalshi
        # unknown submit the venue lists under our key is resolved from the
        # venue's own statement, BEFORE placement so this tick's reconcile books
        # its fill. Polymarket ones stay for a human (no order route can show
        # them). Never blocks the placer.
        try:
            from syndicate.features.shared.execution_self_heal import auto_resolve_unknown_submits

            auto_resolve_unknown_submits()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] SELF_HEAL_FAILED {type(exc).__name__}: {exc}", flush=True)

        # THE EXIT PATH, after settlement so a graded position is no longer
        # watched. Paper by default -- see `execution_exits`.
        _exit_tick(central_today_iso())

        # THE VENUE-RESTRICTED PLAN, named explicitly. Without this the call
        # read the unrestricted plan and tried to place a soccer total and an
        # MLB spread on Kalshi (2026-08-24T00:34Z) -- positions priced at other
        # books, carrying no Kalshi ticker, that only the order builder stopped.
        # `run_execution` now refuses live mode without a scope, so this is the
        # explicit half of a guard that fails closed on both sides.
        #
        # A LIST, NOT ONE VENUE. This was read as a single string, so exactly
        # one venue could ever place -- Kalshi held the slot, and Polymarket US
        # could not transact no matter how complete its order path was. Comma
        # separated now, and one venue is still a list of one, so nothing
        # already configured changes meaning.
        #
        # RUN IN TURN, NOT POOLED. Each venue reads its OWN venue-restricted
        # plan (`read_portfolio_plan_for_venue`), because a position in
        # kalshi's plan is a claim that KALSHI quotes that market -- exactly
        # the category error `LIVE_WITHOUT_VENUE_SCOPE` refuses. One call per
        # venue is the only shape that keeps that true.
        #
        # ORDER IS THE CONFIGURED ORDER, and it is load-bearing whenever the
        # account-wide cap binds: the first venue listed gets first call on the
        # shared daily budget. Stated because it is a real allocation decision
        # hiding inside a string.
        venues = [
            part.strip().lower()
            for part in str(os.environ.get("SYNDICATE_EXECUTION_VENUE") or "").split(",")
            if part.strip()
        ]
        # `[None]` preserves the previous unscoped call exactly: live mode
        # refuses without a scope, and paper mode wants the unrestricted plan.
        # WHAT WOULD BUILD, BEFORE ANYTHING IS PLACED. Never submits -- see
        # `verify_order_paths`. Reported every cycle because the alternative
        # was learning the order path's state one slate at a time: six
        # sequential defects on 2026-08-25, each hidden behind the one before
        # it, each costing a real position we intended to hold. A per-market
        # verdict turns that into one reading.
        try:
            from pipeline.execute_portfolio import verify_order_paths

            checked = verify_order_paths(
                central_today_iso(), venues=tuple(venues) or ("kalshi", "polymarket")
            )
            for venue_name, detail in (checked.get("venues") or {}).items():
                print(
                    f"[live_odds_worker] ORDER_PATH venue={venue_name}"
                    f" status={detail.get('status')}"
                    f" positions={detail.get('positions')}"
                    f" markets={detail.get('markets')}"
                    f" examples={detail.get('examples')}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001 -- a diagnostic must never block a placer
            print(
                f"[live_odds_worker] ORDER_PATH_FAILED {type(exc).__name__}: {exc}",
                flush=True,
            )

        for venue in venues or [None]:
            result = run_execution(central_today_iso(), venue_scope=venue)
            print(
                "[live_odds_worker] EXECUTION"
                f" status={result.get('status')}"
                f" reason={result.get('reason')}"
                f" mode={result.get('mode')}"
                f" venue={result.get('venue')}"
                # The venue ASKED FOR, beside the venue the ledger recorded.
                # They differ when a venue has no plan, and "placed nothing
                # because there was no plan" must not read the same as "placed
                # nothing because the caps said no".
                f" scope={venue}"
                f" placed={result.get('placed')}"
                f" duplicates={result.get('duplicates')}"
                # Named refusals, so a cap that stopped a good slate and a plan
                # with nothing bettable never share a number.
                f" refused={result.get('refused')}"
                f" spent={result.get('spent')}"
                f" limits={result.get('limits')}",
                flush=True,
            )
    except Exception as exc:
        # A placer that raises must not take down the odds refresh this worker
        # exists for. Named, because a silent absence and a crashed placer are
        # different faults.
        print(
            f"[live_odds_worker] EXECUTION_ERROR {type(exc).__name__}: {exc}",
            flush=True,
        )


def _start_live_lens_reports() -> None:
    try:
        _log_worker_memory("start_live_lens_reports_before")
        start_live_lens_background_loop()
        _log_worker_memory("start_live_lens_reports_after")
    except Exception:
        _log_worker_memory("start_live_lens_reports_error")
        pass
    try:
        _log_worker_memory("start_live_lens_loop_before")
        start_live_lens_loop()
        _log_worker_memory("start_live_lens_loop_after")
    except Exception:
        _log_worker_memory("start_live_lens_loop_error")
        pass


def main() -> int:
    _log_worker_memory("startup", argv=list(sys.argv), pid=os.getpid())
    log_all_process_memory("startup", worker="run_live_odds_refresh_worker", pid=os.getpid(), argv=list(sys.argv))
    log_runtime_memory("startup", worker="run_live_odds_refresh_worker", pid=os.getpid(), argv=list(sys.argv))
    # Lane `live-odds-worker-oom`, 2026-09-12. Cap glibc arenas BEFORE anything
    # below starts a thread: `mallopt` only governs arenas created after it
    # returns. refresh-worker has done this since `#285`
    # (`run_refresh_worker.py`, `MALLOC_ARENA_INIT ... arenas 2`); this service
    # never did, and it is the one that OOMs. Measured 2026-09-12: 70
    # `oomKilled memoryLimit=2Gi` since 09-10, the parent (this process) holding
    # 1.0-1.3GB within ~10 min of boot. `MALLOC_ARENA_INIT` is the proof line.
    try:
        from syndicate.features.shared.memory_observability import configure_malloc_arenas

        configure_malloc_arenas(2)
    except Exception as exc:  # noqa: BLE001 - a memory hint must never stop boot
        print(f"[live_odds_worker] MALLOC_ARENA_SETUP_FAILED {type(exc).__name__}: {exc}", flush=True)
    assert_refresh_state_backend_ready(process_name="live-odds-worker")

    # THIS SERVICE BUILDS THE SOCCER ARTIFACTS, SO IT NEEDS SOCCER'S SEED FILES.
    #
    # `#145`/`#170`/`#361` fixed exactly this three times in
    # `scripts/run_refresh_worker.py`, and it came back a fourth time here
    # because the soccer sim moved to a service whose entrypoint never ran any
    # bootstrap. Measured 2026-08-15: `_launch_autorun_soccer_pregame_refresh`
    # below spawns `scripts/build_soccer_artifacts.py` on THIS worker (its PID
    # is in our own ALL_PROCESS_MEMORY payload at 02:25:48Z, matching the
    # `generated_at` on all four published recommendations files), and
    # `_load_player_rows` reads `players_*.csv` off THIS disk -- which is not
    # refresh-worker's, and which nothing seeded. Every published file carried
    # `player_props: 0`, so all 107 player-prop rows on the soccer board had no
    # projection while the committed CSVs sat correct and unread in git.
    #
    # Must run AFTER assert_refresh_state_backend_ready: it resolves the
    # destination through `refresh_state_store.data_root()`.
    #
    # Never fatal. Missing seeds degrade the sim; a seeder that can stop this
    # worker booting is strictly worse than the bug it fixes.
    try:
        from syndicate.features.soccer.seed_bootstrap import bootstrap_soccer_seed_files

        bootstrap_soccer_seed_files(log_prefix="live_odds_worker")
    except Exception as exc:
        print(
            f"[live_odds_worker] SOCCER_SEED_BOOTSTRAP_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )

    # Streamed in-play venue quotes (lane portfolio-monitor 2026-12-06): Kalshi +
    # Polymarket US market-data websockets, published to one keyvalue document
    # that readers overlay only under SYNDICATE_VENUE_WS_OVERLAY. This switch
    # (SYNDICATE_VENUE_WS_QUOTES) is absent = off; never fatal.
    try:
        from syndicate.features.shared.venue_ws_quotes import start_venue_ws_quotes

        print(f"[live_odds_worker] VENUE_WS_QUOTES {start_venue_ws_quotes()}", flush=True)
    except Exception as exc:  # noqa: BLE001 - a stream must never stop boot
        print(f"[live_odds_worker] VENUE_WS_QUOTES_FAILED {type(exc).__name__}", flush=True)

    # #57: the intelligence board build can now be hosted here instead of on
    # refresh-worker, where it no longer fits alongside the MLB sim in 2GB.
    # This service runs neither the sim nor the intelligence pipeline today,
    # which is why it is the candidate.
    #
    # Gated by the same env var refresh-worker uses, so exactly one service
    # owns the loop -- two owners would recompute the same state concurrently
    # and put the collision back, just on a different box.
    #
    # The risk here is different from refresh-worker's: this service's own
    # odds refresh can spawn WNBA SmartSim and is documented spiking to
    # ~1.3-1.5GB. The pipeline defers to an in-flight refresh for that reason
    # (see _odds_refresh_in_flight in pipeline/intelligence_state.py).
    if str(os.environ.get("SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP") or "").strip().lower() in {"1", "true", "yes", "on"}:
        print("[live_odds_worker] INTELLIGENCE_LOOP_ENABLED calling start_intelligence_state_background_loop()", flush=True)
        try:
            from pipeline.intelligence_state import start_intelligence_state_background_loop

            loop_started = start_intelligence_state_background_loop()
            print(f"[live_odds_worker] INTELLIGENCE_LOOP_START_RESULT started={loop_started}", flush=True)
        except Exception as exc:
            # Must not stop this worker doing its actual job.
            print(f"[live_odds_worker] INTELLIGENCE_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)
    else:
        print("[live_odds_worker] INTELLIGENCE_LOOP_DISABLED", flush=True)
    parser = argparse.ArgumentParser(description="Run the Syndicate live odds refresh worker loop.")
    parser.add_argument("--run-once", action="store_true")
    args = parser.parse_args()

    def _emit_exit_memory() -> None:
        log_all_process_memory("before_exit", worker="run_live_odds_refresh_worker", pid=os.getpid())
        log_runtime_memory("before_exit", worker="run_live_odds_refresh_worker", pid=os.getpid())

    atexit.register(_emit_exit_memory)

    try:
        signal.signal(signal.SIGTERM, _handle_stop)
        signal.signal(signal.SIGINT, _handle_stop)
    except Exception:
        pass

    if not _acquire_process_lock():
        _log_worker_memory("lock_unavailable")
        print("LIVE ODDS REFRESH WORKER SKIPPED: lock_unavailable")
        return 0

    _start_live_lens_reports()

    try:
        interval_seconds = max(5, int(_live_refresh_loop_interval_seconds()))
    except Exception:
        interval_seconds = 60

    if args.run_once:
        try:
            _log_worker_memory("run_once_start", interval_seconds=interval_seconds)
            _run_tick()
            return 0
        finally:
            _log_worker_memory("run_once_finally")
            _release_process_lock()

    loop_started_at = time.monotonic()
    max_uptime_seconds = _max_uptime_seconds()
    recycled_for_uptime = False

    try:
        # FIRST, deliberately. Every comment below this block is about a
        # probe that never ran because something above it returned early;
        # nothing can be above this one.
        _ncaaf_oddsapi_report_at_boot()
        _kalshi_auth_probe_at_boot()
        _kalshi_series_catalogue_at_boot()
        # BEFORE the catalogue's early returns could ever swallow it -- placing
        # a probe after another probe's `return` is how the auth check went
        # three restarts without running.
        _live_ledger_at_boot()
        # `_polymarket_catalogue_at_boot()` WAS HERE and is retired -- see the
        # note above its former definition. The US probes do the job it was
        # written for, against the exchange our money is actually on.
        _polymarket_us_auth_probe_at_boot()
        # THE SLATE PROBE, WRITER, SLATE AUDITS AND VENUE POLL RUN ON A
        # BACKGROUND THREAD, IN THAT ORDER -- see `start_venue_boot_then_poll`.
        # They used to run here, synchronously, before the main loop: on the
        # fleet 2026-10-02 23:09Z restart the probe and the writer each paged
        # the full ~78k-row catalogue (23:09:14-23:14:01 and 23:14:05-23:17:59),
        # so the first odds sweep waited until 23:22:16Z and pregame rows aged
        # out of the 1h gate after every restart.
        start_venue_boot_then_poll()
        # In-play capture on its own clock too -- see `start_inplay_capture_loop`.
        start_inplay_capture_loop()
        # In-game fast exit loop (paper) -- see `start_fast_exit_loop`.
        start_fast_exit_loop()
        # Lines-only pregame pass (default OFF: SYNDICATE_PREGAME_LINES_PASS) -- no thread and no request while off.
        try:
            from syndicate.features.shared.pregame_lines_pass import start_pregame_lines_pass_loop

            start_pregame_lines_pass_loop()
        except Exception as exc:  # noqa: BLE001 - never stop boot
            print(f"[live_odds_worker] PREGAME_LINES_PASS_START_FAILED {type(exc).__name__}", flush=True)
        _game_line_grade_audit_at_boot()
        _log_worker_memory("loop_start", interval_seconds=interval_seconds, max_uptime_seconds=max_uptime_seconds)
        while not _LIVE_REFRESH_LOOP_STOP.is_set():
            _log_worker_memory("loop_tick_begin", interval_seconds=interval_seconds)
            meta = _run_tick()
            # Disk maintenance: compaction + retention, once per day, AFTER the
            # tick rather than during it. Its own interval gate and its own
            # enable flag make this a no-op on every call but one per day, and a
            # no-op entirely until SYNDICATE_DISK_MAINTENANCE_ENABLED is set --
            # so calling it unconditionally here is cheap, the same relationship
            # as the soccer pregame autorun above. See `#241` for why periodic
            # work on this worker is never free.
            try:
                from syndicate.features.shared.disk_maintenance import run_disk_maintenance

                run_disk_maintenance()
            except Exception as exc:
                print(f"[live_odds_worker] DISK_MAINTENANCE_ERROR {type(exc).__name__}: {exc}", flush=True)
            # THE SLATE WRITER BELONGS IN THE LOOP, and was called only at boot.
            #
            # MEASURED 2026-08-25: POLYMARKET_US_SLATE_WRITE at 22:33:57Z
            # (instance c2727), then nothing until 00:13:15Z -- on a NEW
            # instance. 99 minutes on a 900s cadence should be ~6 writes; it
            # was one. Every write in the record is a fresh-boot write, because
            # `_POLYMARKET_SLATE_LAST_RUN` is per-process and resets to 0.0.
            #
            # The interval gate inside the function was never wrong; it simply
            # never got a second chance to run, so the artifact went as stale as
            # the worker was long-lived. That reads as a cadence in the log
            # (writes DO appear, with plausible gaps) which is why it survived.
            #
            # THIS IS NOW A MONEY PATH. `execute_portfolio._polymarket_resolve_
            # market` prices real orders off this artifact and, by its own
            # docstring, logs staleness rather than bounding it. A boot-only
            # writer means an order priced off a slate of unbounded age.
            #
            # Called BEFORE the execution tick so an order placed this pass is
            # priced from the freshest slate this pass can get. With
            # SYNDICATE_POLYMARKET_SLATE_MAIN_LOOP_BACKGROUND on (todo #851) a due
            # sweep runs on its own thread instead, so it no longer holds up the
            # next odds sweep; off (absent) = the inline call, as before.
            _main_loop_polymarket_slate_step()
            _run_execution_tick()
            _ledger_rebuild_tick()
            # Use the adaptive interval (900s idle/pregame, 60s once a game is
            # actually live -- see _live_refresh_loop_interval_for_meta) rather
            # than the fixed base interval. Sleeping a fixed 60s regardless of
            # phase meant every pregame tick relaunched the full predict-date +
            # SmartSim pipeline before the previous attempt could possibly
            # finish (confirmed taking 20-30+ minutes cold), so the cold-start
            # WNBA/MLB slate could never complete -- each attempt got cut off
            # ~60-70s in as the next tick's launch collided with it.
            try:
                sleep_seconds = _live_refresh_loop_interval_for_meta(meta) if meta is not None else interval_seconds
            except Exception:
                sleep_seconds = interval_seconds
            uptime_seconds = time.monotonic() - loop_started_at
            if max_uptime_seconds is not None and uptime_seconds >= max_uptime_seconds:
                recycled_for_uptime = True
                _log_worker_memory("loop_recycle_for_uptime", uptime_seconds=uptime_seconds, max_uptime_seconds=max_uptime_seconds)
                print(f"LIVE ODDS REFRESH WORKER RECYCLING after {uptime_seconds:.0f}s uptime to reset accumulated page cache", flush=True)
                break
            if _memory_recycle_check(uptime_seconds):
                recycled_for_uptime = True
                _log_worker_memory("loop_recycle_for_memory", uptime_seconds=uptime_seconds)
                print("LIVE ODDS REFRESH WORKER RECYCLING over its declared RSS ceiling", flush=True)
                break
            _log_worker_memory("loop_sleep", interval_seconds=sleep_seconds)
            # ON THE STOP EVENT, not time.sleep: `_handle_stop` sets it, and a
            # caught signal does not cut a time.sleep short (PEP 475). Measured
            # 2026-10-02 on the local fleet: SIGTERM at ~16:38:30Z, exit at
            # 16:53:25Z -- the rest of a 900s idle sleep. The same wait the
            # live-refresh background loop already uses.
            _LIVE_REFRESH_LOOP_STOP.wait(sleep_seconds)
    finally:
        _log_worker_memory("loop_finally", recycled_for_uptime=recycled_for_uptime)
        _release_process_lock()

    return 0



# Redeploy trigger, 2026-08-20 13:2xZ: SYNDICATE_ENABLE_WNBA_LIVE_REFRESH_AUTORUN
# was set on the live service dashboard; a restart alone does not re-inject env
# vars on Render, so this comment-only change exists to produce a genuinely new,
# non-redundant commit for the redeploy that actually picks it up.

# ---------------------------------------------------------------------------
# THE VENUE POLL LOOP -- exchange prices on their OWN clock
# ---------------------------------------------------------------------------

_VENUE_POLL_THREAD = None
_VENUE_POLL_STOP = threading.Event()

DEFAULT_VENUE_POLL_INTERVAL_SECONDS = 60
MIN_VENUE_POLL_INTERVAL_SECONDS = 30


def venue_poll_interval_seconds() -> int:
    """How often the venue poll fetches. Floored, never zero.

    The floor is not timidity: Kalshi has already answered this platform with
    `http_429`s once, and an unpaced loop against a venue that rate-limits is
    the failure `kalshi_odds_refresh.request_spacing_seconds` exists to
    prevent. A bad value falls back to the default rather than to 0, the same
    gate both venue refreshers already document.
    """
    raw = str(os.environ.get("SYNDICATE_VENUE_POLL_INTERVAL_SECONDS") or "").strip()
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_VENUE_POLL_INTERVAL_SECONDS
    if parsed <= 0:
        return DEFAULT_VENUE_POLL_INTERVAL_SECONDS
    return max(MIN_VENUE_POLL_INTERVAL_SECONDS, parsed)


def _venue_poll_tick() -> None:
    """One pass: Kalshi's markets, then Polymarket's slate.

    EACH VENUE IS ISOLATED. One venue being unreachable must cost that venue's
    refresh and not the other's -- the two are independent feeds and a shared
    `except` would let a Kalshi outage silently stop Polymarket updating, which
    is indistinguishable from Polymarket having nothing to say.

    NEITHER CALL IS FORCED. Both refreshers self-pace -- Kalshi per SERIES off
    shared state (`_due_series`), Polymarket off its own interval -- so polling
    more often than they refresh costs a state read and returns. That is what
    makes this loop safe to run at 60s against refreshers whose own intervals
    are longer, and it is why this does NOT pass `force=True`: forcing would
    bypass exactly the per-series clock that keeps us inside the venue's rate
    limits.
    """
    try:
        from pipeline.kalshi_odds_refresh import run_kalshi_odds_refresh

        result = run_kalshi_odds_refresh()
        print(
            f"[venue_poll] KALSHI status={result.get('status')}"
            f" markets={len(result.get('markets') or [])}"
            f" reason={result.get('reason')}",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 -- one venue must not cost the other
        print(f"[venue_poll] KALSHI_FAILED {type(exc).__name__}: {exc}", flush=True)

    # PRINTED ON SUCCESS TOO, and the asymmetry it fixes is not cosmetic. This
    # used to print only on FAILURE, so the `[venue_poll]` family showed a
    # KALSHI line every tick and nothing for Polymarket -- and a Polymarket half
    # that had silently stopped would have produced output identical to one
    # working perfectly. The question "did BOTH venues refresh?" could only be
    # answered by leaving this log family for `POLYMARKET_US_SLATE_WRITE`, which
    # is the slate's own line and not guaranteed to exist on a tick the slate
    # decides to skip.
    #
    # A diagnostic family that cannot report one of the two things it covers is
    # the instrument-blindness this session hit four separate times.
    try:
        _polymarket_us_slate_refresh_tick()
        print("[venue_poll] POLYMARKET ok", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[venue_poll] POLYMARKET_FAILED {type(exc).__name__}: {exc}", flush=True)


def _venue_poll_background_loop() -> None:
    interval = venue_poll_interval_seconds()
    print(f"[venue_poll] STARTED interval_seconds={interval}", flush=True)
    while not _VENUE_POLL_STOP.is_set():
        started = time.monotonic()
        try:
            _venue_poll_tick()
        except Exception as exc:  # noqa: BLE001 -- a tick must never kill the loop
            print(f"[venue_poll] TICK_FAILED {type(exc).__name__}: {exc}", flush=True)
        # Re-read each pass so the cadence can be changed without a restart
        # taking the whole worker down with it.
        interval = venue_poll_interval_seconds()
        elapsed = time.monotonic() - started
        _VENUE_POLL_STOP.wait(max(1.0, interval - elapsed))


def _venue_boot_sequence() -> None:
    """The Polymarket boot work, in order, then the venue poll. Runs off the main thread.

    WRITER FIRST, then the shape probe. `_polymarket_us_slate_refresh_tick` stamps
    `_POLYMARKET_SLATE_LAST_RUN` on entry, so once it has started the main loop's
    own per-pass call returns at its interval gate instead of paging the whole
    catalogue synchronously (~4 min). The probe only reports shape and reads the
    venue, not the artifact, so its order does not matter to anything after it.

    THE SLATE AUDITS FOLLOW THE WRITER, as they always did: they read the slate
    artifact, so running them earlier would measure the previous cycle's book.
    Both are inert unless their `*_ON_BOOT` flag is set (see each function).

    THE VENUE POLL STARTS LAST so its first tick finds the boot writers' state
    rather than racing them -- the reason it used to start after them in `main`.

    Each step is isolated: one failing must not cost the poll that follows.
    """
    for step in (
        _polymarket_us_slate_refresh_tick,
        _polymarket_us_slate_probe_at_boot,
        _polymarket_spread_sign_audit_at_boot,
        _polymarket_offset_boundary_probe_at_boot,
    ):
        try:
            step()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] VENUE_BOOT_STEP_FAILED step={step.__name__} {type(exc).__name__}: {exc}", flush=True)
    if start_venue_poll_loop():
        print(
            f"[live_odds_worker] VENUE_POLL_STARTED interval_seconds={venue_poll_interval_seconds()}",
            flush=True,
        )


def start_venue_boot_then_poll() -> bool:
    """Start `_venue_boot_sequence` on a daemon thread. Returns whether it started."""
    thread = threading.Thread(target=_venue_boot_sequence, name="venue-boot", daemon=True)
    thread.start()
    print("[live_odds_worker] VENUE_BOOT_STARTED (slate writer, probe, audits, then the venue poll)", flush=True)
    return True


def start_venue_poll_loop() -> bool:
    """Start the venue poll on its own thread. Returns whether it started.

    WHY A THREAD AND NOT ANOTHER CALL IN THE MAIN LOOP -- the whole point.
    Both venue refreshes already ride the main loop, and that loop is ADAPTIVE:
    `_live_refresh_loop_interval_for_meta` returns the IDLE interval (~900s)
    whenever no game is live. So a venue tick placed there can only run every
    ~900s while idle no matter what its own interval says, and the interval
    variables read as levers that do nothing. Measured 2026-08-27: polymarket
    slate ages of 428s and 828s against a 180s self-pace, and kalshi at 1,250s.

    That idle interval is CORRECT for what it guards -- expensive per-sport
    work nobody needs when nothing is live. Exchange prices are the opposite
    kind of thing: free to fetch, and moving continuously whether or not a game
    is live, because tomorrow's lookahead lines are where a CLV grade's OPENING
    prices come from. They do not belong behind that gate.

    DEFAULT ON, and deliberately: a poll that ships switched off is a poll that
    silently never runs, which is the failure this file has had twice by its
    own comments. It runs in ONE process -- this script is the live-odds-worker
    entrypoint and nothing else imports it -- so default-on cannot fan out
    across services. `SYNDICATE_VENUE_POLL_ENABLED=0` stops it without a code
    change.
    """
    global _VENUE_POLL_THREAD

    if str(os.environ.get("SYNDICATE_VENUE_POLL_ENABLED") or "1").strip().lower() in {"0", "false", "no", "off"}:
        print("[venue_poll] DISABLED by SYNDICATE_VENUE_POLL_ENABLED", flush=True)
        return False
    if _VENUE_POLL_THREAD is not None and _VENUE_POLL_THREAD.is_alive():
        return False
    _VENUE_POLL_STOP.clear()
    _VENUE_POLL_THREAD = threading.Thread(
        target=_venue_poll_background_loop,
        name="syndicate-venue-poll",
        daemon=True,
    )
    _VENUE_POLL_THREAD.start()
    return True


# ---------------------------------------------------------------------------
# IN-PLAY CAPTURE ON ITS OWN CLOCK (lane `live-inplay-board-cadence`).
#
# MEASURED 2026-09-19: the NCAAF lines autorun launched once per main-loop pass,
# and a pass took 2-10 min (18:02-18:31Z: 4.4, 2.1, 8.4, 10.4 min; the Polymarket
# slate write and the execution tick fill most of it). The interval knob was a
# lever that did nothing: the median gap between launches was 535 s at 300 s and
# 532 s at 150 s. An in-play quote older than 300 s at grid build never reaches
# the board, so the pass length decided which live rows existed.
#
# The venue poll above had the same defect and the same fix. The launchers
# already self-pace (enable flag, liveness/game-day gate, interval gate, per-lane
# mutex), so a 30 s tick costs a status-file read and returns unless a run is
# due. ONE LOCK with the main loop's call, so the two can never both pass the
# same interval gate and double-launch. DEFAULT ON for the venue poll's reason:
# one process, and a thread shipped off is a thread that never runs.
# `SYNDICATE_INPLAY_CAPTURE_THREAD=off` returns to once per pass.
# ---------------------------------------------------------------------------
_INPLAY_LAUNCH_LOCK = threading.Lock()
_INPLAY_CAPTURE_STOP = threading.Event()
_INPLAY_CAPTURE_THREAD = None
DEFAULT_INPLAY_CAPTURE_TICK_SECONDS = 30
MIN_INPLAY_CAPTURE_TICK_SECONDS = 10


def inplay_capture_thread_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_INPLAY_CAPTURE_THREAD") or "").strip().lower()
    return raw not in {"0", "false", "no", "off", "disabled"}


def inplay_capture_tick_seconds() -> int:
    raw = str(os.environ.get("SYNDICATE_INPLAY_CAPTURE_TICK_SECONDS") or "").strip()
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_INPLAY_CAPTURE_TICK_SECONDS
    if parsed <= 0:
        return DEFAULT_INPLAY_CAPTURE_TICK_SECONDS
    return max(MIN_INPLAY_CAPTURE_TICK_SECONDS, parsed)


def _launch_inplay_capture_autoruns(source: str) -> None:
    """Both in-play autoruns, once, under the shared lock. Each is isolated:
    a WNBA failure can never cost the NCAAF launch, or the reverse."""
    with _INPLAY_LAUNCH_LOCK:
        try:
            _launch_autorun_wnba_live_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] WNBA_LIVE_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        try:
            _launch_autorun_ncaaf_lines_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] NCAAF_LINES_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        try:
            _launch_autorun_soccer_live_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] SOCCER_LIVE_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        try:
            _launch_autorun_nba_live_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] NBA_LIVE_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        # NCAAB's 240 s in-play lane (lane ncaab-board-slate; user-approved loan of this file, 2026-11-02).
        try:
            from syndicate.features.ncaab.inplay_lane import launch_autorun_ncaab_live_refresh

            launch_autorun_ncaab_live_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] NCAAB_LIVE_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        # WNCAAB's in-play lane (lane wncaab-module; user-approved loan of this file, 2026-11-02).
        try:
            from syndicate.features.ncaab.inplay_lane import launch_autorun_wncaab_live_refresh

            launch_autorun_wncaab_live_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] WNCAAB_LIVE_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        try:
            _launch_autorun_nfl_lines_refresh()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] NFL_LINES_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)
        # NHL's in-play player props on their own clock (lane nhl-inplay-props-drop): before this, they rode
        # only the shared live sweep, slower than the overlay's 300 s window. Absent = OFF (it spends credits).
        try:
            from syndicate.features.nhl.inplay_props_lane import launch_autorun_nhl_inplay_props

            launch_autorun_nhl_inplay_props()
        except Exception as exc:  # noqa: BLE001
            print(f"[live_odds_worker] NHL_INPLAY_PROPS_AUTORUN_ERROR source={source} {type(exc).__name__}: {exc}", flush=True)


def _inplay_capture_background_loop() -> None:
    print(f"[inplay_capture] STARTED tick_seconds={inplay_capture_tick_seconds()}", flush=True)
    while not _INPLAY_CAPTURE_STOP.is_set() and not _LIVE_REFRESH_LOOP_STOP.is_set():
        try:
            _launch_inplay_capture_autoruns("thread")
        except Exception as exc:  # noqa: BLE001 -- a tick must never kill the loop
            print(f"[inplay_capture] TICK_FAILED {type(exc).__name__}: {exc}", flush=True)
        # Re-read each pass, so the cadence can change without a restart.
        _INPLAY_CAPTURE_STOP.wait(inplay_capture_tick_seconds())


def start_inplay_capture_loop() -> bool:
    """Start the in-play capture thread. Returns whether it started."""
    global _INPLAY_CAPTURE_THREAD

    if not inplay_capture_thread_enabled():
        print("[inplay_capture] DISABLED by SYNDICATE_INPLAY_CAPTURE_THREAD", flush=True)
        return False
    if _INPLAY_CAPTURE_THREAD is not None and _INPLAY_CAPTURE_THREAD.is_alive():
        return False
    _INPLAY_CAPTURE_STOP.clear()
    _INPLAY_CAPTURE_THREAD = threading.Thread(
        target=_inplay_capture_background_loop,
        name="syndicate-inplay-capture",
        daemon=True,
    )
    _INPLAY_CAPTURE_THREAD.start()
    return True


# ---------------------------------------------------------------------------
# IN-GAME FAST EXIT LOOP (lane in-game-trading, stage 1).
#
# The exit check rides the placer's execution tick (300 s, measured 5-15 min
# apart). In play Kalshi re-prices every ~11 s, so this thread marks every
# in-play Kalshi position every SYNDICATE_EXIT_FAST_LOOP_SECONDS (default 15)
# with the slow tick's own rule. A triggered LIVE position is handed to the slow
# tick's own `run_exit_tick` (same switches, caps and place_exit; serialised by
# `execution_exits.EXIT_STATE_LOCK`). It follows SYNDICATE_EXIT_MODE unless
# SYNDICATE_EXIT_FAST_LOOP=paper (mark only) or =off. User decision 2026-10-21
# ("Exits + tiny entries live"). Its own thread, so it never delays placement.
# ---------------------------------------------------------------------------
_FAST_EXIT_STOP = threading.Event()
_FAST_EXIT_THREAD = None


def _fast_exit_background_loop() -> None:
    from syndicate.features.shared.execution_exits_fast import FastExitLoop, fast_loop_mode, fast_loop_seconds
    from syndicate.features.shared.timezone import central_today_iso

    from syndicate.features.shared.inplay_entries_live import LiveEntryPlacer
    from syndicate.features.shared.inplay_entries_paper import ENTRY_SPORTS, PaperEntryLoop

    loop = FastExitLoop(today_fn=central_today_iso)
    # In-game ENTRY rule: the paper loop decides and records (no order path,
    # test-enforced); each NEWLY booked entry goes to LiveEntryPlacer, which places
    # it ONLY with SYNDICATE_INPLAY_ENTRIES=on AND the executor live + armed
    # (user decision 2026-10-23: 1 contract, IOC, $50/day). Off by default.
    # All sports (user 2026-10-23, "turn it on for all sports"): NHL, NBA, NFL, NCAAF, MLB; spreads, totals, h2h.
    # College C3 / C4r (todo #830) ride along but are skipped every pass unless SYNDICATE_INPLAY_COLLEGE_RULES
    # is paper or live (absent = off: no ESPN, OddsAPI or Kalshi calls for them).
    from syndicate.features.shared.execution_college_live_rules import COLLEGE_ENTRY_SPORTS

    entries = PaperEntryLoop(today_fn=central_today_iso, on_book=LiveEntryPlacer(today_fn=central_today_iso),
                             sports=ENTRY_SPORTS + COLLEGE_ENTRY_SPORTS)
    print(f"[execution_exits_fast] STARTED mode={fast_loop_mode()} interval_s={fast_loop_seconds():.0f}", flush=True)
    while not _FAST_EXIT_STOP.is_set() and not _LIVE_REFRESH_LOOP_STOP.is_set():
        try:
            loop.step()
        except Exception as exc:  # noqa: BLE001 -- a pass must never kill the loop
            print(f"[execution_exits_fast] PASS_FAILED {type(exc).__name__}: {exc}"[:400], flush=True)
            loop.state = None  # re-read the document next pass rather than write a stale copy
        try:
            entries.step()
        except Exception as exc:  # noqa: BLE001 -- paper measurement must never touch the exit loop
            # HOST ONLY: an OddsAPI URL carries the apiKey, so the full URL must never be printed.
            from urllib.parse import urlparse

            host = urlparse(str(getattr(exc, "url", None) or getattr(exc, "filename", None) or "")).netloc or "?"
            print(f"[inplay_entries_paper] PASS_FAILED {type(exc).__name__}: {exc} host={host}"[:400], flush=True)
            entries.doc = None
        _FAST_EXIT_STOP.wait(fast_loop_seconds())


def start_fast_exit_loop() -> bool:
    """Start the fast exit thread unless SYNDICATE_EXIT_FAST_LOOP turns it off. Returns whether it started."""
    global _FAST_EXIT_THREAD

    from syndicate.features.shared.execution_exits_fast import FAST_OFF, fast_loop_mode

    if fast_loop_mode() == FAST_OFF:
        print("[execution_exits_fast] OFF (SYNDICATE_EXIT_FAST_LOOP=off)", flush=True)
        return False
    if _FAST_EXIT_THREAD is not None and _FAST_EXIT_THREAD.is_alive():
        return False
    _FAST_EXIT_STOP.clear()
    _FAST_EXIT_THREAD = threading.Thread(target=_fast_exit_background_loop, name="syndicate-fast-exit", daemon=True)
    _FAST_EXIT_THREAD.start()
    return True


if __name__ == "__main__":
    raise SystemExit(main())
