from __future__ import annotations

from collections import Counter
import base64
import calendar
import hashlib
import json
import logging
import os
import threading
import time
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from datetime import date
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from typing import Any, Mapping

from syndicate.features.shared.single_flight import SingleFlight
from syndicate.features.shared import combined_board_shared_copy
from syndicate.features.shared.branch_profiler import profile_branch
from flask import Flask
from flask import current_app

from pipeline.intelligence_entrypoint import run_routed_intelligence_pipeline
from pipeline.intelligence_pipeline import run_intelligence_pipeline
from syndicate.features.shared.opportunity_signals import american_price
from syndicate.features.intelligence import build_intelligence_status
from syndicate.features.intelligence import build_intelligence_overview
from syndicate.features.intelligence import _build_board_dictionary
from syndicate.features.intelligence import _balanced_recommendation_order
from syndicate.features.intelligence import candidate_identity_key
from syndicate.features.intelligence import collect_candidates_with_fallback_merge
# `#387` streaming cutover: collection, advanced-context rows and the tracked-
# file list are now driven PER SPORT inside `_build_candidate_pool`, so the
# hydrated overview can be released between sports.
from syndicate.features.intelligence import collect_candidates
from syndicate.features.intelligence import _advanced_input_rows_for_sport
from syndicate.features.intelligence import _tracked_repo_files
from syndicate.features.intelligence import _apply_candidate_tier_penalty
from syndicate.features.intelligence import _greedy_low_correlation_selection
from syndicate.features.intelligence import _query_preferences
from syndicate.features.intelligence import rank_global_recommendations
from syndicate.features.intelligence import _shard_key_from_context_label
from syndicate.features.intelligence_board import build_intelligence_board_contract
from syndicate.features.intelligence_board import dedupe_recommendation_items
from syndicate.features.intelligence.signals.normalization import _numeric_hint
from syndicate.features.intelligence.signals.normalization import _safe_text
from syndicate.features.shared.intelligence_contracts import resolve_candidate_game_date
from syndicate.features.shared.market_id import attach_market_id
from syndicate.features.shared.odds_control_plane import load_odds_history_payload_for_sport
from syndicate.features.shared.odds_control_plane import odds_history_roots_for_sport
from syndicate.features.shared.odds_control_plane import odds_history_paths_for_sport
from syndicate.features.shared.odds_control_plane import resolve_current_shard_key
from syndicate.features.shared.coverage_report_artifact import publish_coverage_report
from syndicate.features.shared.refresh_state_store import KeyValuePayloadTooLarge
from syndicate.features.shared.refresh_state_store import read_json_file
from syndicate.features.shared.refresh_state_store import reports_root
from syndicate.features.shared.refresh_state_store import write_json_file
from syndicate.features.shared.source_roots import repo_root_from
from syndicate.features.shared.timezone import central_now
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.shared.timezone import normalize_timestamped_payload
from syndicate.features.mlb.sources import available_daily_summary_dates as mlb_available_daily_summary_dates
from syndicate.features.nba.sources import available_dates as nba_available_dates
from syndicate.features.ncaab.sources import available_dates as ncaab_available_dates
from syndicate.features.nhl.sources import available_dates as nhl_available_dates
from syndicate.features.wnba.sources import available_dates as wnba_available_dates


REPO_ROOT = repo_root_from(__file__)
STATE_PATH = reports_root() / "intelligence" / "query_state_cache.json"
BOARD_SNAPSHOT_PATH = reports_root() / "intelligence" / "board_snapshot.json"
STATUS_CACHE_PATH = reports_root() / "intelligence" / "status_response_cache.json"
INTELLIGENCE_STATE_PATH = reports_root() / "intelligence" / "intelligence_state.json"
INTELLIGENCE_HISTORY_PATH = reports_root() / "intelligence" / "intelligence_state_history.jsonl"
LIVE_PIPELINE_LAST_SUCCESSFUL_PATH = reports_root() / "intelligence" / "live_pipeline_last_successful.json"
logger = logging.getLogger(__name__)
_INTELLIGENCE_EXECUTION_GUARD = threading.RLock()
_INTELLIGENCE_LAST_RUN_STARTED_AT: float = 0.0
_INTELLIGENCE_LAST_RUN_FINISHED_AT: float = 0.0
_INTELLIGENCE_LAST_RUN_KEY: str | None = None
_INTELLIGENCE_GUARD_OWNER = threading.local()


def _supported_intelligence_dates() -> list[str]:
    dates: set[str] = set()
    for loader in (
        mlb_available_daily_summary_dates,
        nba_available_dates,
        wnba_available_dates,
        ncaab_available_dates,
        nhl_available_dates,
    ):
        try:
            for value in loader():
                text = str(value or "").strip()
                if len(text) != 10:
                    continue
                try:
                    date.fromisoformat(text)
                except Exception:
                    continue
                dates.add(text)
        except Exception:
            continue
    return sorted(dates)


def _next_supported_intelligence_date(current_date: str | None) -> str | None:
    reference = str(current_date or "").strip() or central_today_iso()
    try:
        reference_date = date.fromisoformat(reference)
    except Exception:
        return None
    future_dates = [value for value in _supported_intelligence_dates() if date.fromisoformat(value) > reference_date]
    return future_dates[0] if future_dates else None


def _board_window_days() -> int:
    raw = _env_int("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS", 3)
    return max(1, min(7, raw))


def _board_window_candidate_dates(today: str | None = None) -> list[str]:
    """The raw today..today+N-1 window (see _board_window_days), with no
    per-sport availability filtering. Shared by the build side
    (_default_board_window_dates, which then intersects with
    _supported_intelligence_dates()) and the read side
    (read_combined_intelligence_response), which deliberately does NOT
    filter -- see that function's use of this helper for why.
    """
    reference = str(today or "").strip() or central_today_iso()
    try:
        reference_date = date.fromisoformat(reference)
    except Exception:
        return [reference]
    window_days = _board_window_days()
    return [(reference_date + timedelta(days=offset)).isoformat() for offset in range(window_days)]


def _default_board_window_dates(today: str | None = None) -> list[str]:
    """Which dates the background loop should proactively keep warm for the
    combined cross-date board (see #93's follow-up: the single-date "latest
    slot" model is what let rollover corrupt a shared key). Always includes
    today even if it isn't in _supported_intelligence_dates() yet (artifacts
    can post after the loop starts for the day) so today's own slot is never
    silently dropped from the watch set. Days after today are intersected
    with _supported_intelligence_dates() so no cycle is wasted computing a
    date nothing has published a schedule for.

    Deliberately daily/near-daily sports only (mlb, nba, wnba, ncaab, nhl --
    whatever _supported_intelligence_dates() covers). NFL/NCAAF are
    week-scoped, not date-scoped, and soccer's available-date probe is
    per-league -- conflating either into this rolling day-window would be
    the wrong shape for them. Tracked as a separate follow-up
    (_default_week_scoped_dates, not yet implemented) rather than bolted on
    here.

    This filtered/build-only view is intentionally NOT what
    read_combined_intelligence_response uses (see _board_window_candidate_dates)
    -- #110: _supported_intelligence_dates() reads each sport's own local
    on-disk "published schedule" artifacts (e.g. wnba_available_dates()
    scanning data/processed/game_cards_*.csv), which is a narrower, slower-
    to-populate signal than what a sport's board build actually needs to
    produce real candidates. On the read side that narrowness cost a full
    day of "Tomorrow" showing empty even after refresh-worker had already
    built and published a real N-candidate board for that date on every
    sport this touches -- the per-date read already degrades gracefully to
    0 candidates on a miss (_read_single_date_response_for_combining), so
    gating the attempt at all only threw away a result that already existed.
    """
    reference = str(today or "").strip() or central_today_iso()
    candidate_dates = _board_window_candidate_dates(today)
    supported = set(_supported_intelligence_dates())
    return [value for value in candidate_dates if value == reference or value in supported]


# `layer2-prior-date-live-carryover`. THE BOARD WINDOW ABOVE STARTS AT CENTRAL
# TODAY, SO A GAME STILL IN PLAY AT MIDNIGHT LOSES ITS BOARD.
#
# Measured on refresh-worker 2026-09-13: `BOARD_WINDOW_QUEUED date=2026-09-12`
# last fired at 04:56:07Z; from 05:00:08Z only 2026-09-13 was queued, and
# `LAYER2_FAST_REFRESH date=2026-09-12` never ran after 04:58:57Z. NMS @ HAW
# (kickoff 11:05 PM CT) was still being played, and
# `/api/board/layer2-shortlist?date=2026-09-12` kept serving that build's 28
# `live` rows -- six games, five already final -- for eight more hours.
#
# QUEUING THE PRIOR DATE IS NOT THE FIX. `_watched_payload_eviction_reason`
# refuses it as `stale_date` for a real reason: a full publication of a rolled-
# over date once replaced the served board with an empty one (2026-07-25). The
# carryover rebuilds ONLY the Layer 2 shortlist, through
# `_refresh_layer2_shortlist_only` -- no candidate pool, no latest key, no
# portfolio commit -- and only while that date's last build still had something
# live, so the last rebuild is the first one that finds nothing in play.
_LAYER2_CARRYOVER_DEFAULT_MAX_HOURS = 6.0


def _layer2_carryover_max_hours() -> float:
    """Hours past Central midnight the prior date may keep rebuilding. 0 disables.

    Default 6: a Hawaii kickoff (11 PM CT) is final by ~2:30 AM CT, which leaves
    room for overtime and delays while bounding the cost -- the fast path
    measured 133-182 s PER BUILD on 2026-09-13, not the 14-27 s its own
    2026-08-14 docstring records.
    """
    raw = str(os.environ.get("SYNDICATE_LAYER2_CARRYOVER_MAX_HOURS") or "").strip()
    if not raw:
        return _LAYER2_CARRYOVER_DEFAULT_MAX_HOURS
    try:
        value = float(raw)
    except ValueError:
        return _LAYER2_CARRYOVER_DEFAULT_MAX_HOURS
    return max(0.0, min(value, 23.0))


def _layer2_fast_kalshi_capture(selected_date: str, shortlist: dict[str, Any] | None) -> str:
    """Kalshi quote capture on the fast path, from the CACHED markets artifact.

    WHY (lane `kalshi-nfl-quote-gap`, 2026-09-13). `_capture_kalshi_quotes` was
    reachable only through the heavy build's `join_to_board` call. refresh-worker
    refused that build 403 times (09-12 21:34Z .. 09-13 16:14Z,
    `MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint`, 1,900 MB floor vs
    ~1,810 MB headroom) while this fast path rebuilt the board 13-51 times an
    hour -- so no Kalshi quote was captured for ANY sport for ~16 h, and the NFL
    grid served Kalshi prices observed at 09-12 21:20Z into Sunday afternoon.

    CACHED ONLY. The venue loop owns fetching (~120 s on refresh-worker); calling
    `run_kalshi_odds_refresh` here could add venue calls and network time to the
    path that exists because it is cheap. Same shortlist rows the heavy path
    joins (`build_layer2_shortlist`), so the capture is the same capture.

    A STALE ARTIFACT IS REFUSED, not captured. `append_book_quotes` stamps
    `captured_at` now, so re-capturing hours-old markets would present old venue
    prices as freshly observed -- worse than the gap this closes.

    Never raises. Returns a short status for the `LAYER2_FAST_REFRESH` line, so
    "captured", "skipped because stale" and "failed" read apart in production.
    """
    if not _env_bool("SYNDICATE_LAYER2_FAST_KALSHI_CAPTURE", default=True):
        return "disabled"
    rows = (shortlist or {}).get("rows") or []
    if not rows:
        return "no_rows"
    started = time.time()
    try:
        from pipeline.kalshi_odds_refresh import (
            _seconds_since,
            join_to_board,
            markets_artifact_path,
            markets_from_state,
        )
        from syndicate.features.shared.refresh_state_store import read_json_file as _read_state

        state = _read_state(markets_artifact_path()) or {}
        age = _seconds_since(state.get("fetched_at")) if isinstance(state, dict) else None
        max_age = max(60, _env_int("SYNDICATE_LAYER2_FAST_KALSHI_MAX_AGE_SECONDS", 900))
        if age is None or age > max_age:
            return f"stale_markets:{'unknown' if age is None else int(age)}s"
        markets = markets_from_state(state)
        del state
        if not markets:
            return "no_markets"
        join_to_board(markets, list(rows), selected_date=str(selected_date or ""))
        return f"joined:{len(markets)}:{round(time.time() - started, 1)}s"
    except Exception as exc:
        return f"failed:{type(exc).__name__}"


def _board_build_kalshi_inline() -> bool:
    """Whether the board build runs the Kalshi refresh + board join itself.

    "1"/"0" force it; unset = only when `venue_odds_loop` is NOT running in this
    process (then nothing else would refresh Kalshi or capture its quotes).
    Lane `web-restart-healthz` `[2026-10-07]`.
    """
    raw = str(os.environ.get("SYNDICATE_BOARD_BUILD_KALSHI_INLINE") or "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    try:
        from pipeline.venue_odds_loop import venue_odds_loop_running

        return not venue_odds_loop_running()
    except Exception:
        return True


def _layer2_today_refresh_seconds() -> int:
    """Max age of TODAY's Layer 2 shortlist before the loop refreshes it first. 0 = off.

    Lane `web-restart-healthz` `[2026-10-07]`, user decision ("go ahead with #1"):
    today's shortlist was written only mid-way through each FULL board build (10-80
    min on 10-07), plus around the hourly next-day build. The shortlist-only path
    (`_refresh_layer2_shortlist_only`, ~90 s on the fleet) now also runs at the top
    of any loop iteration that finds today's older than this. Default 300 s.
    """
    return max(0, _env_int("SYNDICATE_LAYER2_TODAY_REFRESH_SECONDS", 300))


def _layer2_fast_refresh_min_interval_seconds() -> int:
    """The fast path's per-date rate limit. One definition for both callers."""
    return max(60, _env_int("SYNDICATE_LAYER2_FAST_REFRESH_SECONDS", 300))


def _shortlist_live_signal(shortlist: Any) -> dict[str, Any]:
    """How much of a built shortlist was in play: live rows and live chips.

    A row counts when EITHER `game_state` or `game.state` says live -- both are
    published and either can be the one a consumer reads. `chips_live` is None
    when the build carried no chip count (no chips built, or an older producer):
    unknown, reported as unknown, and contributing nothing to the decision.
    """
    live_rows = 0
    rows = shortlist.get("rows") if isinstance(shortlist, Mapping) else None
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, Mapping):
            continue
        game = row.get("game") if isinstance(row.get("game"), Mapping) else {}
        states = {
            str(row.get("game_state") or "").strip().lower(),
            str(game.get("state") or "").strip().lower(),
        }
        if "live" in states:
            live_rows += 1
    chips_live = shortlist.get("chips_live") if isinstance(shortlist, Mapping) else None
    if isinstance(chips_live, bool) or not isinstance(chips_live, int):
        chips_live = None
    return {"live_rows": live_rows, "chips_live": chips_live}


def _state_backend_kind() -> str:
    value = str(os.environ.get("SYNDICATE_REFRESH_STATE_BACKEND") or "filesystem").strip().lower()
    if value in {"redis", "keyvalue", "valkey"}:
        return "keyvalue"
    return "filesystem"


def _env_int(name: str, default: int) -> int:
    raw = str(os.environ.get(name) or "").strip()
    if not raw:
        return int(default)
    try:
        return int(raw)
    except Exception:
        return int(default)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = str(os.environ.get(name) or "").strip().lower()
    if not raw:
        return bool(default)
    return raw in {"1", "true", "t", "yes", "y", "on"}


def _candidate_has_price(candidate: Mapping[str, Any]) -> bool:
    """A candidate with no bettable price is not an actionable opportunity.
    classify_candidate deliberately accepts projection-only candidates
    (has_projection OR has_odds), which is right for the pool -- a sim-only
    signal is still real information on a sport lane -- but the board's
    top_opportunities/recommendations surfaces are specifically "best
    betting opportunities", and an unpriced card there is unactionable
    (confirmed live 2026-08-02: 12 NFL cards published with odds/edge/EV
    all blank). Unpriced candidates stay in by_sport, flagged, so sport
    views keep the signal."""
    odds = candidate.get("odds")
    if isinstance(odds, bool):
        return False
    if isinstance(odds, (int, float)):
        return True
    return str(odds or "").strip() not in {"", "-", "None"}


def _default_unbounded_candidate_cap() -> int:
    # 2026-08-02: a live 9-game Sunday slate combined with MLB's props
    # pipeline finally producing real data (a separate fix earlier the same
    # session) pushed a single day's candidate pool past 380. An "unlimited"
    # (no explicit `limit` in the request payload) top_opportunities/
    # recommendations response serialized to ~30MB -- blowing past both the
    # 8MB keyvalue write ceiling (refresh_state_store._keyvalue_max_bytes)
    # AND the artifact-publish fallback's own effective limit (measured
    # ~19.6MB before the connection drops -- see write_intelligence_state's
    # _write_state_payload docstring). Every persistence fallback failed on
    # every cycle, confirmed live via KEYVALUE_WRITE_REJECTED (30-33MB
    # against an 8MB ceiling) and STATE_PUBLISHED_AS_ARTIFACT published=False
    # in refresh-worker's own logs -- so the shared board froze at
    # snapshot_generated_at=17:15:43Z (the last snapshot small enough to
    # persist) for 3+ hours, even though refresh-worker kept computing a
    # correct, fresh, real board every ~6 minutes the whole time. The web
    # service can only ever see what's actually persisted (it never computes
    # its own board), so a board that cannot be written might as well not
    # exist for every reader.
    #
    # Capping the "give me everything" default -- not any caller's explicit
    # `limit` -- keeps the persisted/served board small enough to actually
    # reach readers. `candidate_count` in the response still reports the
    # TRUE total pool size (len(candidates), never capped), so this never
    # hides how much real data exists -- it only bounds what gets
    # serialized. No UI this repo serves renders anywhere close to this many
    # cards at once.
    return max(1, _env_int("SYNDICATE_INTELLIGENCE_DEFAULT_CANDIDATE_CAP", 150))


def _default_unbounded_by_sport_cap() -> int:
    # by_sport is deliberately NOT limited by `limit_value` (see the "full
    # ranked pool, not the sport-scoped/limited slice" comment at each call
    # site) so a global top-N request never makes a sport look thinner than
    # it really is. On a slate this large that means by_sport alone measured
    # ~6MB, comparable to top_opportunities/recommendations combined -- so
    # capping only those two is not sufficient on its own. Larger than
    # _default_unbounded_candidate_cap's default since it applies PER SPORT,
    # not to the flat combined list.
    return max(1, _env_int("SYNDICATE_INTELLIGENCE_DEFAULT_BY_SPORT_CAP", 60))


def _stable_payload(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(payload)
    normalized.pop("user_profile", None)
    normalized.pop("force_refresh", None)
    return normalized


def _payload_key(payload: dict[str, Any]) -> str:
    canonical = json.dumps(_stable_payload(payload), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _utc_from_epoch(epoch_seconds: float) -> str | None:
    if epoch_seconds <= 0.0:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch_seconds))


def _timestamp_age_seconds(timestamp: str | None) -> float | None:
    value = str(timestamp or "").strip()
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=None)
        try:
            epoch = time.mktime(parsed.timetuple())
        except Exception:
            return None
    else:
        epoch = parsed.timestamp()
    return max(0.0, time.time() - float(epoch))


def _selected_date_from_payload(payload: dict[str, Any] | None) -> str | None:
    current = dict(payload or {})
    return str(current.get("date") or current.get("selected_date") or "").strip() or None


def intelligence_pipeline_busy() -> bool:
    """True while the board build is actively computing in THIS process.

    The other half of #55. Deferring the pipeline to a resident sim is not
    enough on its own: at boot the pipeline starts first and the sim fires
    ~5s later, so the pipeline's own check sees no sim and both run anyway.
    That is exactly what happened in production on 2026-07-25 --
    `pipeline_defers=0` while the worker OOM-looped.

    The two guards together produce strict alternation rather than overlap,
    and neither can starve the other: each waits only for a finite run of the
    other to end.

    Reads the service's execution guard because that is the lock the
    background loop actually holds while computing. The module-level
    _INTELLIGENCE_EXECUTION_GUARD is a different, effectively unused lock --
    nothing acquires it, so _intelligence_guard_is_busy() would always say
    False and silently disable this protection.
    """
    guard = getattr(_INTELLIGENCE_STATE_SERVICE, "_execution_guard", None)
    try:
        return bool(guard is not None and guard.locked())
    except Exception:
        return False


def _defer_to_mlb_sim_enabled() -> bool:
    return _env_bool("SYNDICATE_INTELLIGENCE_DEFER_TO_MLB_SIM", default=True)


def _mlb_sim_subprocess_running() -> bool:
    """True while an MLB daily-sim subprocess is resident on this worker.

    #55: the sim (~1.1GB) and this pipeline both run on refresh-worker, and
    together they exceed the 2GB container. On 2026-07-25 that produced an
    OOM crash loop -- the sim fires ~5s after every boot inside the tip-off
    window, the board build is already running, and the instance dies about
    once a minute.

    Deferring the SIM to the pipeline would not have fixed it: the sim runs
    ~15 minutes while this loop wakes every ~60s, so avoiding a simultaneous
    START just moves the collision a minute later. The bound has to be this
    way round -- the pipeline yields for as long as a sim is resident.

    The cost is real and worth stating: the board can go up to a sim's
    duration without recomputing. It serves last-known-good state meanwhile,
    which is a degraded board rather than no board -- and the alternative
    measured in production is a worker that OOMs before either finishes.

    Mirrors the existing protection in the other direction: the odds refresh
    already defers to a resident sim via the same helper.
    """
    if not _defer_to_mlb_sim_enabled():
        return False
    try:
        from syndicate.features.shared.live_refresh_loop import _mlb_daily_sim_process_still_running

        return bool(_mlb_daily_sim_process_still_running())
    except Exception:
        # Never let this check be the reason the board stops updating.
        return False


def _odds_refresh_in_flight() -> bool:
    """True while this service has an odds-refresh run in flight.

    #57: the board build is moving off refresh-worker (where it no longer
    fits alongside the MLB sim) onto live-odds-worker. That box's own hazard
    is different -- its odds refresh can spawn WNBA SmartSim and is
    documented spiking to ~1.3-1.5GB in the same 2048MB container
    (live_refresh_loop.py). Stacking the board build on top of that is the
    same mistake that caused today's outage, just relocated.

    is_refresh_run_active() is deliberately conservative: a false negative
    means occasional stacking, which is what happens today anyway, while a
    false positive would stall the board indefinitely.

    NOTE: this signal alone must never gate the build -- see
    _board_build_deferral_reason for why it starves without a bound.
    """
    # Defaults OFF as of the 2026-07-25 refresh-worker upgrade to 4GB. This
    # branch only ever existed because the board build had been pushed onto a
    # 2GB live-odds-worker alongside its odds refresh, and it caused more harm
    # than it prevented: the refresh there is effectively continuous, so the
    # deferral starved the board completely (8 defers / 13 iterations, zero
    # candidates) until it was bounded.
    #
    # At 4GB the arithmetic no longer justifies it: board build ~1479MB peak
    # plus an odds-refresh tree ~532MB is ~2.0GB, comfortably inside the
    # container. The SIM deferral (#55) stays on, because sim ~1674MB plus
    # board ~1479MB is ~3.2GB before the refresh tree and genuinely does not
    # fit.
    #
    # Kept rather than deleted, with its bound intact, so it can be switched
    # back on if the board build ever has to share a 2GB box again.
    if not _env_bool("SYNDICATE_INTELLIGENCE_DEFER_TO_ODDS_REFRESH", default=False):
        return False
    try:
        from syndicate.features.shared.ops_refresh import is_refresh_run_active

        return bool(is_refresh_run_active())
    except Exception:
        return False


# How many consecutive odds-refresh deferrals before the board build stops
# waiting politely and checks whether it can actually run.
_MAX_CONSECUTIVE_ODDS_REFRESH_DEFERS = 5

# Bounds the wait on a RESIDENT SIM. Separate constant from the odds one
# because the two hazards have different durations: a sim run is long
# (~15 min) but chains, so a slightly larger bound still bounds it.
_MAX_CONSECUTIVE_SIM_DEFERS = 5


def _board_build_deferral_reason(*, consecutive_odds_defers: int, consecutive_sim_defers: int = 0) -> str | None:
    """Why this iteration should skip the board build, or None to run it.

    The two hazards are NOT symmetric, and treating them as if they were is
    what took the board down on 2026-07-25 after it moved to
    live-odds-worker:

    - An MLB sim is FINITE (~15 min) and occasional, so waiting for one
      always terminates. Deferring to it needs no bound.
    - An odds refresh on this host is effectively CONTINUOUS -- the tick runs
      every 60s and a refresh regularly outruns it, which is why
      "a refresh run is already active" appears on consecutive ticks. So
      "defer while a refresh is in flight" degenerates into "never run":
      measured 8 deferrals across 13 iterations with candidate_count 0 and
      snapshot_generated_at never set.

    So the odds-refresh wait is bounded. Past the bound the build stops
    treating "a refresh exists" as disqualifying and asks the question that
    actually matters -- is there memory for this right now -- because the
    refresh's footprint varies enormously by sport and phase (a soccer odds
    pull is nothing like a WNBA SmartSim leg).

    Returning None means run. Starvation is now impossible from the
    odds-refresh branch: either headroom is sufficient and it runs, or the
    box genuinely cannot host it and that is a capacity fact worth logging
    rather than hiding behind an unbounded wait.
    """
    # `#409` phase 2 -- CHECKED FIRST, AND DELIBERATELY NOT BOUNDED LIKE THE
    # HAZARDS BELOW.
    #
    # The two hazards below are bounded because they are conditions the build
    # must eventually push through: an odds refresh is near-continuous, so an
    # unbounded wait degenerates into "never run". A drain is the opposite --
    # it is a request to STOP starting builds so a deploy can land on an idle
    # worker, and pushing through it after N defers would defeat the entire
    # mechanism.
    #
    # What stops a drain starving the board is not a defer count but the flag's
    # own expiry: `deploy_drain` writes `expires_at` into the payload and
    # `drain_active()` ignores it past that, so a deployer that crashes mid-drain
    # cannot silence the board for longer than the TTL. The bound lives in the
    # data, not in this counter.
    #
    # Measured cost of not having this, 2026-08-12: three deploys inside 25
    # minutes each killed an in-flight build, leaving the served board ~35
    # minutes stale.
    try:
        from syndicate.features.shared.deploy_drain import drain_hold_reason

        drain_reason = drain_hold_reason()
        if drain_reason:
            return drain_reason
    except Exception:
        # A drain check that fails must not stop the board building. Same
        # direction as `drain_active()`'s own except: for the WORKER, unknown
        # means "not draining".
        pass
    if _mlb_sim_subprocess_running():
        if _env_bool("SYNDICATE_BOARD_BUILD_FORCE_DESPITE_SIM"):
            # Explicit force lever, off by default. Added 2026-07-27 to test
            # #108's fallback live: the bounded wait below is correct for
            # normal operation, but a same-session test needs a build to run
            # NOW, on refresh-worker's own healthy 4GB (not the memory-tight
            # web service), rather than waiting out up to 5 defer cycles.
            print("[intelligence_state] BOARD_BUILD_FORCED_DESPITE_SIM env_override=SYNDICATE_BOARD_BUILD_FORCE_DESPITE_SIM", flush=True)
            return None
        # BOUNDED, after getting this wrong three times. The original comment
        # here claimed a sim is "finite (~15 min) and occasional, so waiting
        # for one always terminates". The first half is true and the second is
        # not: live_refresh_loop.py's own comment states that "sims chain
        # back-to-back for hours on a live slate", so a resident sim is a
        # near-continuous condition, not an occasional one.
        #
        # Measured consequence: DEFERRED_BOARD_BUILD reason=
        # sim_subprocess_resident on 17 consecutive cycles with no
        # CANDIDATE_POOL_READY at all -- the board build simply stopped
        # running, which is the third time this session that an unbounded wait
        # on a near-continuous producer was mistaken for a safe one.
        #
        # Same bound as the other two: past the limit, ask the question that
        # matters. At 4GB there is room -- sim ~1674MB plus board ~1479MB is
        # ~3.2GB of 4096MB -- which is exactly the headroom the upgrade bought,
        # so the answer is usually yes.
        if consecutive_sim_defers < _MAX_CONSECUTIVE_SIM_DEFERS:
            return "sim_subprocess_resident"
        if _board_build_has_memory_headroom():
            print(
                f"[intelligence_state] BOARD_BUILD_PROCEEDING_DESPITE_SIM defers={consecutive_sim_defers}",
                flush=True,
            )
            return None
        return "sim_subprocess_resident_and_no_headroom"
    if not _odds_refresh_in_flight():
        return None
    if consecutive_odds_defers < _MAX_CONSECUTIVE_ODDS_REFRESH_DEFERS:
        return "odds_refresh_in_flight"
    if _board_build_has_memory_headroom():
        return None
    return "odds_refresh_in_flight_and_no_headroom"


def _board_build_has_memory_headroom() -> bool:
    """Real measured headroom, not a proxy. None/unmeasurable counts as
    insufficient -- this is the branch that overrides a safety wait, so it
    must not override on a guess.
    """
    try:
        from syndicate.features.shared.memory_observability import memory_headroom_snapshot

        snapshot = memory_headroom_snapshot(_board_build_min_headroom_bytes())
        return bool(snapshot and snapshot.get("sufficient"))
    except Exception:
        return False


def _board_build_min_headroom_bytes() -> int:
    # 900MB: the build was measured idling ~700MB and spiking past 1479MB on
    # a live slate, so anything under this is not a real window.
    raw = str(os.environ.get("SYNDICATE_BOARD_BUILD_MIN_HEADROOM_MB") or "").strip()
    try:
        megabytes = int(raw or 900)
    except ValueError:
        megabytes = 900
    return max(128, megabytes) * 1024 * 1024


def _watched_payload_eviction_reason(payload: dict[str, Any] | None, today_iso: str) -> str | None:
    """Why this watched payload should be dropped from the replay queue
    instead of being recomputed forever, or None to keep it.

    _watched_payloads survives restarts through the shared store, and
    _background_loop re-queues any entry whose snapshot is stale -- so an
    entry that can never produce a useful result is not merely useless, it
    recomputes every interval and clobbers self._latest_key with its empty
    response for every other caller.

    Two such entries exist:

    - "limit": no real caller sends one anymore (see intelligence.html's
      intelligenceQueryPayload); a leftover from an old queued request
      (e.g. scripts/run_refresh_odds_job.py's since-fixed hardcoded
      limit:10) replays a truncated response indefinitely. See
      _snapshot_limit_matches.
    - an older "date": recomputes against artifacts that have since rolled
      over and yields zero candidates. This took down the entire Layer 2
      board on 2026-07-25, where every sport reported context_label
      2026-07-24 and generated=0 in ~0.004ms -- an instant no-data bail --
      while MLB had 15 games and a fresh sim that same day.

    Strictly-older only: a payload with no date is the legitimate "today"
    default (see get_latest_intelligence_cached_response), and a
    future-dated one is a real look-ahead request.
    """
    current = dict(payload or {})
    if current.get("limit") is not None:
        return "stale_limit"
    payload_date = _selected_date_from_payload(current)
    if payload_date and _is_iso_date_only(payload_date):
        if payload_date < today_iso:
            return f"stale_date:{payload_date}"
        # #65. Future dates were originally kept on the reasoning that one is
        # "a real look-ahead request". That is only true when look-ahead is
        # actually enabled, and it is off in production -- so a stray
        # future-dated payload was being processed instead, and it is the
        # reason the board served nothing all evening.
        #
        # What it does: after ~19:00 CT a payload dated TOMORROW gets built.
        # Tomorrow has a schedule but no odds and no sim artifacts yet (soccer
        # reported data_health=missing, MLB generated=0 off 15 dashboard
        # games), so every candidate produced for it lacks both odds and
        # projection and is correctly rejected by classify_candidate as
        # missing_projection_or_odds. Generation looked healthy, 16 candidates
        # survived every filter, and the pool still came out empty -- which is
        # #64's symptom with this as its cause.
        #
        # Only evicted while look-ahead is disabled, so enabling it restores
        # the original behaviour deliberately rather than by accident.
        if payload_date > today_iso and not _look_ahead_board_builds_enabled():
            return f"future_date:{payload_date}"
    return None


# Serialized-bytes budget for the snapshots section of the STATE_PATH payload.
# The store's ceiling is 8MB for the WHOLE payload; queue fields are ~1.5KB, so
# 6MB leaves real headroom for the wrapper and for estimation error (sizes here
# are measured with the same json.dumps the store uses, but on the pre-wrapped
# entries).
_PERSISTED_SNAPSHOTS_BUDGET_BYTES = 6 * 1024 * 1024


_QUERY_STATE_LAYER2_OMITTED_KEY = "omitted_from_query_state_cache"


def _query_state_persist_response(response: Any) -> Any:
    """A snapshot response as STATE_PATH stores it: `layer2_shortlist` omitted.

    Lane `query-state-cache-oversize`. Measured on the fleet 2026-10-09: the
    shortlist was 40,805,534 of a response's 42,396,873 raw bytes (96%), which
    compresses to ~5.36MB per snapshot against ~215KB without it. The cache
    holds one snapshot per board-window date (2-3), so every write that day
    was refused at 11.7-13.5MB and fell back to `_budgeted_snapshots_payload`,
    whose RAW-byte budget cannot keep even one 42MB snapshot: 546 of 546
    fallbacks wrote `kept_full=0`, i.e. a cache with no response at all.

    The shortlist is not lost: `write_layer2_shortlist` already persists it per
    date as its own artifact, and every served Layer 2 surface reads it through
    `read_layer2_shortlist(date)`, never off this response. What stays is a
    marker with the date and row count, deliberately WITHOUT a `rows` key, so a
    consumer that wrongly reaches for rows here gets None rather than an empty
    list that reads like "the gate rejected everything".

    The in-memory snapshot is untouched; only the persisted copy changes.
    """
    if not isinstance(response, dict):
        return response
    shortlist = response.get("layer2_shortlist")
    if not isinstance(shortlist, dict) or shortlist.get(_QUERY_STATE_LAYER2_OMITTED_KEY):
        return response
    rows = shortlist.get("rows")
    cards = shortlist.get("cards")
    marker = {
        _QUERY_STATE_LAYER2_OMITTED_KEY: True,
        "read_from": "read_layer2_shortlist",
        "selected_date": shortlist.get("selected_date") or response.get("selected_date"),
        "rows_count": len(rows) if isinstance(rows, list) else None,
        "cards_count": len(cards) if isinstance(cards, list) else None,
    }
    return {**response, "layer2_shortlist": marker}


def _budgeted_snapshots_payload(snapshots_payload: dict[str, dict[str, Any]], latest_key: str | None) -> dict[str, dict[str, Any]]:
    """The snapshots section trimmed to fit the keyvalue ceiling.

    Full responses are kept newest-first (the latest key always first) until
    the budget is spent; every remaining entry keeps its metadata but has
    response set to None. _load_persisted_state_locked skips response-less
    entries, so the cost of being trimmed is exactly "this key recomputes
    after a reboot instead of warm-starting" -- while the entry's key/payload/
    computed_at survive for anything that only needs to know the snapshot
    existed.

    Deterministic on purpose: the same input always trims the same way, so a
    payload that fits today cannot flap in and out of the fallback as dict
    order shifts.
    """
    ordered_keys = list(snapshots_payload.keys())
    # OrderedDict appends newest last; walk newest-first, latest key up front.
    priority = [key for key in ([latest_key] if latest_key in snapshots_payload else [])]
    priority += [key for key in reversed(ordered_keys) if key != latest_key]
    spent = 0
    keep_full: set[str] = set()
    for key in priority:
        entry = snapshots_payload.get(key)
        if not isinstance(entry, dict):
            continue
        try:
            entry_bytes = len(json.dumps(entry, default=str))
        except Exception:
            continue
        if spent + entry_bytes > _PERSISTED_SNAPSHOTS_BUDGET_BYTES and keep_full:
            continue
        if spent + entry_bytes > _PERSISTED_SNAPSHOTS_BUDGET_BYTES:
            # Not even the single newest entry fits; nothing keeps a response.
            break
        spent += entry_bytes
        keep_full.add(key)
    trimmed: dict[str, dict[str, Any]] = {}
    for key, entry in snapshots_payload.items():
        if not isinstance(entry, dict):
            continue
        if key in keep_full:
            trimmed[key] = entry
        else:
            trimmed[key] = {**entry, "response": None}
    return trimmed


def _empty_board_protection_window_seconds() -> int:
    raw = str(os.environ.get("SYNDICATE_EMPTY_BOARD_PROTECTION_SECONDS") or "").strip()
    try:
        value = int(raw or 1800)
    except ValueError:
        value = 1800
    return max(0, value)


# Root-caused live 2026-08-08 (#286): the guard below could not see a good
# board that was TOO BIG FOR KEYVALUE -- which is exactly when a board is good.
#
# `read_json_file` consults the keyvalue store ONLY on the keyvalue backend
# (the same trap _read_state_payload and _read_single_date_response_for_combining
# each already name in their own docstrings). A rich board serializes to ~27MB
# against an 8.4MB ceiling, so _write_state_payload diverts it to the artifact
# transport and the keyvalue copy keeps whatever small payload it last held --
# an empty one. The next empty cycle then asked keyvalue "is there a good board
# for this date?", got the stale empty copy back, read candidate_count 0, and
# failed open. The empty write proceeded, keyvalue stayed empty, and every
# subsequent empty write was permitted for the same reason. Self-perpetuating.
#
# Measured on refresh-worker 2026-08-08 14:52Z-21:12Z: STATE_PERSIST_BEGIN
# candidate_count=0 on 80 of 100 persists, STATE_WRITE_SKIPPED_EMPTY_OVER_GOOD
# on ZERO of them -- including 21:08 and 21:12, three and seven minutes after a
# 511-candidate board was written at 21:05, well inside the 1800s window.
#
# The fix is an in-process record rather than a wider read. This module has
# exactly one production writer (_background_loop, refresh-worker), so the
# writing process always knows what it last wrote, for free. Re-reading the
# 27MB artifact here would be correct and unaffordable: the empty-write path is
# reached precisely when the box is under memory pressure (that is why the pass
# came back empty), and a json.loads of that payload is the worst allocation to
# add at that moment. The keyvalue read stays as the cross-process fallback for
# the first cycle after a restart, when there is no in-process record yet.
_LAST_GOOD_BOARD_WRITES: "OrderedDict[str, tuple[str, int]]" = OrderedDict()
_LAST_GOOD_BOARD_WRITES_LOCK = threading.Lock()
_LAST_GOOD_BOARD_WRITES_MAX = 8


def _record_good_board_write(selected_date: str, candidate_count: int, written_at: str) -> None:
    """Remember that this process just persisted a populated board for a date."""
    date_key = str(selected_date or "").strip()
    if not date_key or candidate_count <= 0:
        return
    with _LAST_GOOD_BOARD_WRITES_LOCK:
        _LAST_GOOD_BOARD_WRITES[date_key] = (str(written_at or _utc_now()), int(candidate_count))
        _LAST_GOOD_BOARD_WRITES.move_to_end(date_key)
        while len(_LAST_GOOD_BOARD_WRITES) > _LAST_GOOD_BOARD_WRITES_MAX:
            _LAST_GOOD_BOARD_WRITES.popitem(last=False)


def _last_good_board_write(selected_date: str) -> tuple[str, int] | None:
    with _LAST_GOOD_BOARD_WRITES_LOCK:
        return _LAST_GOOD_BOARD_WRITES.get(str(selected_date or "").strip())


# Tail size for the history probe below. The entries are a handful of fields
# plus `top_opportunity_names`, so a few KB covers the last record comfortably
# while staying nowhere near the cost this function exists to avoid.
_HISTORY_TAIL_PROBE_BYTES = 65536


def _last_board_write_from_history(selected_date: str) -> tuple[str, int] | None:
    """The last write recorded for a date, read from that date's history JSONL.

    The restart-safe middle tier between the in-process record and the
    keyvalue read. `write_latest_intelligence_state` appends an entry here on
    every successful write (`_intelligence_state_history_entry`: candidate_count,
    selected_date, updated_at), with a plain local-disk append that is
    **independent of both transports** -- so unlike the keyvalue copy it does
    not go blind the moment a board is too large for the store, and unlike the
    artifact copy it costs a few KB to consult instead of a 27MB json.loads on
    a process that is already short of memory.

    Reads the LAST entry, not the last non-empty one, on purpose: if the most
    recent write for this date was itself empty then the board has already been
    replaced and there is nothing left for the guard to protect.

    Returns None on anything unexpected -- the caller fails open by design.
    """
    try:
        path = _intelligence_state_daily_paths(str(selected_date or "").strip())["history"]
        if not path.is_file():
            return None
        size = path.stat().st_size
        if size <= 0:
            return None
        with path.open("rb") as handle:
            if size > _HISTORY_TAIL_PROBE_BYTES:
                handle.seek(-_HISTORY_TAIL_PROBE_BYTES, os.SEEK_END)
            tail = handle.read()
        for raw_line in reversed(tail.decode("utf-8", errors="replace").splitlines()):
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except Exception:
                # A partial first line is expected when the tail seek lands
                # mid-record; a partial LAST line would mean a torn append,
                # and skipping it just falls through to the next tier.
                continue
            if not isinstance(entry, dict):
                continue
            recorded_date = str(entry.get("selected_date") or "").strip()
            if recorded_date and recorded_date != str(selected_date or "").strip():
                continue
            written_at = str(entry.get("updated_at") or entry.get("last_updated") or "").strip()
            if not written_at:
                return None
            return written_at, int(entry.get("candidate_count") or 0)
    except Exception:
        return None
    return None


def _empty_write_would_clobber_good_board(incoming: dict[str, Any]) -> bool:
    """True when writing this empty state would erase a populated board that
    is still recent enough to trust.

    Fails OPEN on any doubt -- if the existing state cannot be read or its age
    cannot be established, the write proceeds. A guard that blocks writes on
    ambiguity would be a much worse failure than the one it prevents: it could
    freeze the board permanently.
    """
    window = _empty_board_protection_window_seconds()
    if window <= 0:
        return False
    try:
        selected_date = str(incoming.get("selected_date") or "").strip()
        if not selected_date:
            return False
        # In-process record first: it is free, and it is the only source that
        # sees a board written through the artifact transport. See the comment
        # above this function for why the keyvalue read alone cannot.
        remembered = _last_good_board_write(selected_date)
        if remembered is not None:
            remembered_at, remembered_count = remembered
            if remembered_count > 0:
                age_seconds = _timestamp_age_seconds(remembered_at)
                if age_seconds is not None and 0 <= age_seconds < window:
                    return True
        # Second tier: the history JSONL. Survives a restart, and is written
        # through neither transport, so it still sees a board the keyvalue read
        # below cannot. Only consulted when the in-process record is absent or
        # already stale, so the steady-state path stays a dict lookup.
        historical = _last_board_write_from_history(selected_date)
        if historical is not None:
            historical_at, historical_count = historical
            if historical_count > 0:
                age_seconds = _timestamp_age_seconds(historical_at)
                if age_seconds is not None and 0 <= age_seconds < window:
                    return True
        existing = read_json_file(_intelligence_state_daily_paths(selected_date)["state"])
        if not isinstance(existing, dict):
            return False
        if str(existing.get("selected_date") or "").strip() != selected_date:
            # A different date's board is not this one's to protect.
            return False
        if int(existing.get("candidate_count") or 0) <= 0:
            return False
        # Reuses the module's existing helper rather than adding a second ISO
        # parser: it already handles the naive-timestamp case these payloads
        # sometimes carry.
        age_seconds = _timestamp_age_seconds(existing.get("state_last_updated") or existing.get("last_updated"))
        if age_seconds is None:
            return False
        return 0 <= age_seconds < window
    except Exception:
        return False


def _look_ahead_board_builds_enabled() -> bool:
    # Same flag the refresh loop's look-ahead uses, read here so the two
    # cannot disagree about whether building a future date is intended.
    return _env_bool("SYNDICATE_LOOK_AHEAD_ENABLED", default=False)


def _is_iso_date_only(value: str | None) -> bool:
    """True only for a bare YYYY-MM-DD. The length check matters: on 3.11
    date.fromisoformat also accepts fuller ISO forms, and callers here rely
    on the value being lexicographically comparable to central_today_iso().
    """
    text = str(value or "").strip()
    if len(text) != 10:
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True

def _requested_sport_from_payload(payload: dict[str, Any] | None) -> str | None:
    current = dict(payload or {})
    return str(current.get("sport") or current.get("selected_sport") or current.get("sport_slug") or "").strip().lower() or None


def _response_has_sport_data(response: dict[str, Any] | None, requested_sport: str | None) -> bool:
    if not requested_sport or requested_sport == "all":
        return True
    current = dict(response or {})
    by_sport = current.get("by_sport")
    if isinstance(by_sport, Mapping) and by_sport:
        # by_sport reflects the true full pool (see _intelligence_state_candidate_count),
        # so when present it's authoritative: absence/emptiness for the
        # requested sport means this particular cached response genuinely
        # doesn't cover it, not that the sport itself has no data anywhere.
        entries = by_sport.get(requested_sport)
        return isinstance(entries, list) and len(entries) > 0
    # Legacy/older snapshot shapes without by_sport at all -- don't block on
    # sport in that case, only date-match as before (avoids regressing
    # responses that predate by_sport being populated).
    return True


def _snapshot_sport(snapshot: "IntelligenceSnapshot") -> str | None:
    payload = dict(snapshot.payload or {}) if isinstance(snapshot.payload, dict) else {}
    for key in ("sport", "selected_sport", "sport_slug"):
        value = str(payload.get(key) or "").strip().lower()
        if value:
            return value
    response = dict(snapshot.response or {}) if isinstance(snapshot.response, dict) else {}
    for key in ("top_opportunities", "recommendations"):
        entries = response.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            value = str(entry.get("sport") or entry.get("sport_slug") or entry.get("source_sport") or "").strip().lower()
            if value:
                return value
    board_contract = response.get("board_contract")
    if isinstance(board_contract, dict):
        cards = board_contract.get("cards")
        if isinstance(cards, list):
            for card in cards:
                if not isinstance(card, Mapping):
                    continue
                value = str(card.get("sport") or card.get("sport_slug") or "").strip().lower()
                if value:
                    return value
    return None


def _snapshot_limit_matches(snapshot: "IntelligenceSnapshot", payload: dict[str, Any]) -> bool:
    # A background job (e.g. scripts/run_refresh_odds_job.py) queuing its own
    # payload with a different "limit" than the frontend's own request used
    # to be able to win the self._latest_key fallback race below and clobber
    # every other caller's response with its own truncated recommendations
    # list, even though the two payloads were never asking for the same
    # thing. date/sport already gate this fallback; limit should too.
    def _limit_of(source: dict[str, Any] | None) -> int | None:
        raw = dict(source or {}).get("limit")
        try:
            return int(raw) if raw is not None and str(raw).strip() else None
        except (TypeError, ValueError):
            return None

    requested_limit = _limit_of(payload)
    snapshot_limit = _limit_of(snapshot.payload if isinstance(snapshot.payload, dict) else None)
    return requested_limit == snapshot_limit


def _snapshot_matches_payload(snapshot: "IntelligenceSnapshot", payload: dict[str, Any]) -> bool:
    requested_date = _selected_date_from_payload(payload)
    snapshot_date = _selected_date_from_payload(snapshot.payload if isinstance(snapshot.payload, dict) else None)
    if requested_date and snapshot_date and snapshot_date != requested_date:
        return False
    requested_sport = _requested_sport_from_payload(payload)
    if not requested_sport or requested_sport == "all":
        return True
    snapshot_sport = _snapshot_sport(snapshot)
    return snapshot_sport == requested_sport


def _selected_date_from_response(response: dict[str, Any] | None) -> str | None:
    current = dict(response or {})
    nested = current.get("response") if isinstance(current.get("response"), dict) else {}
    nested = dict(nested or {})
    for key in ("selected_date", "date"):
        value = str(nested.get(key) or current.get(key) or "").strip()
        if value:
            return value
    return None


def _effective_snapshot_date(snapshot: "IntelligenceSnapshot") -> str | None:
    """The date a snapshot actually represents, for matching against a request.

    Confirmed live 2026-07-27, two distinct shapes of the same underlying
    bug: the background loop's own recurring "default" query -- the one
    that keeps the board fresh for plain "today" requests -- can, with
    look-ahead enabled (SYNDICATE_LOOK_AHEAD_ENABLED, the deliberate "show
    tomorrow's slate when today has none" behavior), internally resolve to
    TOMORROW's date instead of today's -- observed: every sport's
    context_label read 2026-07-28 in one cycle. This can happen (a) with no
    explicit "date" field in the stored payload at all (a dateless payload
    is, per _stale_snapshot_reason's docstring, "the legitimate 'today'
    default"), or (b) -- confirmed separately, after fixing (a) alone did
    not clear the production symptom -- with an EXPLICIT payload date that
    itself claims "2026-07-27" while the response it's paired with actually
    computed "2026-07-28". Every date-match guard used to trust the stored
    payload's nominal date (explicit or absent) as authoritative; this let
    a look-ahead-shifted cycle silently stand in for an explicit same-day
    request, serving tomorrow's (WNBA-only) board in place of today's
    (all-sport) one for hours.

    So the response's own computed selected_date is checked FIRST, not the
    payload's claim -- the payload cannot be trusted to describe what was
    actually computed. Only falls back to the payload's date when the
    response itself doesn't expose one (a genuinely unknown case, not the
    common one).
    """
    response_date = _selected_date_from_response(snapshot.response if isinstance(snapshot.response, dict) else None)
    if response_date is not None:
        return response_date
    return _selected_date_from_payload(snapshot.payload if isinstance(snapshot.payload, dict) else None)


def _snapshot_matches_requested_date(snapshot: "IntelligenceSnapshot", requested_date: str | None) -> bool:
    """True unless the snapshot's real content is a KNOWN, DIFFERENT date.

    Thin wrapper around _effective_snapshot_date for the direct-hit
    branches of read_latest_response, which -- unlike the latest_key
    fallback below -- never checked the snapshot's date against the
    request at all (any non-stale hit returned immediately).
    """
    if requested_date is None:
        return True
    effective_date = _effective_snapshot_date(snapshot)
    return effective_date is None or effective_date == requested_date


def _utc_timestamp_string(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except Exception:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _board_contract_cards(state: dict[str, Any] | None) -> list[dict[str, Any]]:
    current = dict(state or {})
    sources: list[Mapping[str, Any]] = []

    def _collect(board_contract: Mapping[str, Any] | None) -> None:
        if not isinstance(board_contract, Mapping):
            return
        cards = board_contract.get("cards")
        if isinstance(cards, list) and cards:
            sources.extend(item for item in cards if isinstance(item, Mapping))
            return
        for key in ("top_overall", "live", "pregame"):
            items = board_contract.get(key)
            if isinstance(items, list):
                sources.extend(item for item in items if isinstance(item, Mapping))

    _collect(current.get("board_contract") if isinstance(current.get("board_contract"), Mapping) else None)
    if not sources:
        _collect(current.get("boardContract") if isinstance(current.get("boardContract"), Mapping) else None)

    # #29. This had its own copy of the same broken dedup key as
    # intelligence_board._recommendation_sources -- id/name/market parts joined
    # with `if part`, so empty components collapsed the key instead of holding
    # position and the full candidate (carries recommendation_id) could never
    # match the reduced blotter row (does not). One shared implementation now,
    # so the two cannot drift apart again.
    return [dict(item) for item in dedupe_recommendation_items(sources)]


def _apply_freshness_recompute(container: dict[str, Any]) -> dict[str, Any]:
    """Rebuild every freshness verdict in `container`, top level and nested. `#334`.

    Written third-time-lucky as a helper because I had already inlined this loop
    twice (in `_decorate_response_with_state_meta` and `_expand_persisted_state`)
    and both were on paths the status route does not take.

    Six blocks in the served payload: `state_meta`, `freshness`,
    `state_freshness`, plus the `status.*` copies that come from the nested
    `response`. Idempotent, so it is safe where several of these run in sequence.
    """
    for key in ("state_meta", "freshness", "state_freshness"):
        block = container.get(key)
        if isinstance(block, dict) and block.get("computed_at"):
            container[key] = _recomputed_freshness_block(block)
    nested = container.get("response")
    if isinstance(nested, dict):
        updated = dict(nested)
        changed = False
        for key in ("state_meta", "freshness", "state_freshness"):
            block = updated.get(key)
            if isinstance(block, dict) and block.get("computed_at"):
                updated[key] = _recomputed_freshness_block(block)
                changed = True
        if changed:
            container["response"] = updated
    return container


def _promote_board_contract_cards(state: dict[str, Any] | None) -> dict[str, Any]:
    current = dict(state or {})
    # #334, FOURTH ATTEMPT, and the last three failed the same way: each fixed a
    # real path that the status route does not take.
    #
    #   bfda258c  _decorate_response_with_state_meta   -- a decorator this route
    #                                                     never calls
    #   dec70d40  _expand_persisted_state              -- the SNAPSHOT path's
    #                                                     choke point; the board
    #                                                     snapshot reader is only
    #                                                     a FALLBACK and is skipped
    #                                                     entirely while
    #                                                     candidate_count > 0
    #
    # Traced by the oversight lane against the deployed code: `/api/intelligence/status`
    # -> `read_latest_intelligence_state` -> `read_latest_intelligence_state_response`
    # (`:5549`) -> the service -> `_promote_board_contract_cards`. That is FOUR
    # readers of the same state, and the one actually serving was in none of the
    # sets I patched.
    #
    # **So this goes in the only function ALL of them pass through.** Eight call
    # sites, every response-returning path, verified by enumeration rather than
    # by picking the next plausible one -- which is the `#327` lesson (enumerate
    # the producers) applied to readers instead.
    #
    # At the TOP, deliberately: there is an early `return current` two lines
    # below when a payload carries no cards, and a stale board with no cards is
    # exactly the case that most needs an honest verdict.
    #
    # The name does not advertise this. That is a real cost and I am taking it
    # knowingly: renaming would mean touching eight call sites, and missing one
    # is precisely the failure being fixed. The alternative -- one more
    # plausible-looking patch -- has now been wrong three times.
    current = _apply_freshness_recompute(current)
    cards = _board_contract_cards(current)
    if not cards:
        return current

    live_cards = [dict(item) for item in cards if bool(item.get("is_live")) or str(item.get("lane") or "").strip().lower() == "live"]

    if not isinstance(current.get("top_opportunities"), list) or not current.get("top_opportunities"):
        current["top_opportunities"] = [dict(item) for item in cards]

    if not isinstance(current.get("recommendations"), list) or not current.get("recommendations"):
        current["recommendations"] = [dict(item) for item in cards]

    if not isinstance(current.get("by_sport"), dict) or not current.get("by_sport"):
        by_sport: dict[str, list[dict[str, Any]]] = {}
        for item in cards:
            sport_key = str(item.get("sport") or item.get("sport_slug") or "unknown").strip().lower() or "unknown"
            by_sport.setdefault(sport_key, []).append(dict(item))
        current["by_sport"] = by_sport

    if not isinstance(current.get("top_live_opportunities"), list) or not current.get("top_live_opportunities"):
        current["top_live_opportunities"] = [dict(item) for item in live_cards]

    analysis = current.get("analysis") if isinstance(current.get("analysis"), dict) else None
    if isinstance(analysis, dict):
        analysis = dict(analysis)
        if not isinstance(analysis.get("recommendations"), list) or not analysis.get("recommendations"):
            analysis["recommendations"] = [dict(item) for item in cards]
        if not isinstance(analysis.get("picks"), list) or not analysis.get("picks"):
            analysis["picks"] = [dict(item) for item in cards]
        if not isinstance(analysis.get("top_live_opportunities"), list) or not analysis.get("top_live_opportunities"):
            analysis["top_live_opportunities"] = [dict(item) for item in live_cards]
        current["analysis"] = analysis

    response = current.get("response") if isinstance(current.get("response"), dict) else None
    if isinstance(response, dict):
        response = dict(response)
        if not isinstance(response.get("top_opportunities"), list) or not response.get("top_opportunities"):
            response["top_opportunities"] = [dict(item) for item in cards]
        if not isinstance(response.get("recommendations"), list) or not response.get("recommendations"):
            response["recommendations"] = [dict(item) for item in cards]
        if not isinstance(response.get("top_live_opportunities"), list) or not response.get("top_live_opportunities"):
            response["top_live_opportunities"] = [dict(item) for item in live_cards]
        if isinstance(analysis, dict):
            response["analysis"] = analysis
        current["response"] = response

    return current


def _intelligence_state_candidate_count(state: dict[str, Any] | None) -> int:
    current = dict(state or {})
    # by_sport is built from the full ranked candidate pool BEFORE any
    # per-request sport-scoping or limit slicing is applied (see
    # _compute_response/_compute_board_publication_response), so its total is
    # the only field here that reflects true pool size. Confirmed live
    # 2026-07-21: a persisted snapshot had by_sport.mlb with 181 candidates
    # but top_opportunities/recommendations sliced to 10 (whatever limit that
    # particular cached request happened to carry) -- checking
    # top_opportunities first silently overwrote the real 181 with a
    # request-specific display count every time this ran (on every read AND
    # write), which is the actual mechanism behind the "stuck at 10" board.
    by_sport_total = 0
    by_sport = current.get("by_sport")
    if isinstance(by_sport, Mapping) and by_sport:
        # #337. A MEMBER-ALIASED by_sport is a dict, not a list, and the old
        # `isinstance(items, list)` sum scored it ZERO -- which drops straight
        # through to the `top_opportunities` fallback below and returns the
        # REQUEST-CAPPED display count as if it were the true pool. That is the
        # 2026-07-21 "stuck at 10" bug described above, reintroduced by #317's
        # compaction at a different scale, by me.
        #
        # Measured on production 2026-08-10:
        #   21:03:42  CANDIDATE_POOL_READY count=203
        #   21:06:38  STATE_PERSIST_BEGIN candidate_count=150   <- _default_candidate_cap()
        # and reproduced locally: 203 before compaction, 150 after, 203 after
        # expansion.
        #
        # Intermittent, which is why it survived review: `_compact_member_lists`
        # keeps the verbatim list whenever any element is not byte-identical to
        # a `recommendations` member, so a pool of 187 aliased on some cycles
        # and not others -- the count was right three times and wrong once.
        #
        # Counting the stored indices is exact: the alias is positional and one
        # index is one member, so this needs no expansion and cannot disagree
        # with what expansion would produce.
        for items in by_sport.values():
            if isinstance(items, list):
                by_sport_total += len(items)
            elif isinstance(items, Mapping) and items.get(_MEMBER_ALIAS_KEY):
                indices = items.get(_MEMBER_ALIAS_INDICES)
                if isinstance(indices, list):
                    by_sport_total += len(indices)
    opportunities = current.get("top_opportunities")
    opportunities_total = len([item for item in opportunities if isinstance(item, Mapping)]) if isinstance(opportunities, list) else 0
    # Take whichever is larger rather than strictly preferring by_sport: in
    # real responses by_sport is always >= top_opportunities (it's built
    # before any per-request sport-scoping/limit slice is applied), but
    # falling back to max() here also tolerates hand-built/legacy state
    # shapes where that invariant doesn't hold, without reintroducing the
    # original bug of trusting a request-scoped slice as the true total.
    # #337, second cause. THE FIELD ALREADY ON THE PAYLOAD IS A SOURCE TOO, and
    # ignoring it is how a CORRECT count gets replaced by a wrong one.
    #
    # `_normalize_intelligence_state_payload:1277` calls this and then assigns
    # the result unconditionally, so whatever this returns overwrites
    # `candidate_count` on every read AND write. The board publication path had
    # already computed the right answer -- traced statically and confirmed live:
    #
    #   21:37:15  CANDIDATE_POOL_READY   count=239
    #   21:37:15  CANDIDATES_SERIALIZED  count=239 unpriced=16   <- len(candidates), :4908
    #   21:42:34  STATE_PERSIST_BEGIN    candidate_count=150     <- after this function
    #
    # `candidates` is NOT sliced at `:4901`/`:5207` (the `[:opportunity_limit]`
    # slice applies to `sport_scoped_candidates`, a different variable), so
    # `response_candidate_count = len(candidates)` is the true pool and the
    # response carried 239. This function then recomputed from
    # `max(by_sport, top_opportunities)`, never looked at the 239 sitting beside
    # it, and returned the request-capped 150.
    #
    # **The resolver is a FALLBACK being used as an AUTHORITY.** Trusting the
    # field instead would reintroduce 2026-07-21 (field said 10, by_sport said
    # 181), so the safe move is the SAME max() this function already applies
    # between its two internal sources, extended to the field:
    #
    #   2026-07-21:  field 10  vs resolved 181  -> 181   (still fixed)
    #   2026-08-10:  field 239 vs resolved 150  -> 239   (fixed)
    #
    # Monotone, so it cannot make either case worse. It is deliberately NOT a
    # blanket "trust the field": a stale or hand-built payload carrying an
    # inflated count would still be capped by... nothing, which is the one
    # direction this does not protect. Accepted knowingly -- an over-count from
    # a payload that also carries fewer candidates is not a shape anything in
    # this pipeline produces, and the alternative has now broken the board twice.
    existing_field = current.get("candidate_count")
    try:
        existing_total = int(existing_field) if existing_field is not None else 0
    except (TypeError, ValueError):
        existing_total = 0
    existing_total = max(0, existing_total)
    if by_sport_total > 0 or opportunities_total > 0 or existing_total > 0:
        return max(by_sport_total, opportunities_total, existing_total)
    recommendations = current.get("recommendations")
    if isinstance(recommendations, list) and recommendations:
        return len([item for item in recommendations if isinstance(item, Mapping)])
    board_cards = _board_contract_cards(current)
    if board_cards:
        return len(board_cards)
    return 0


def _pipeline_row_counts(rows: list[dict[str, Any]] | list[Mapping[str, Any]] | None) -> dict[str, int]:
    materialized = [row for row in rows or [] if isinstance(row, Mapping)]
    live_count = sum(1 for row in materialized if bool(row.get("is_live")))
    total = len(materialized)
    return {
        "total": total,
        "live": live_count,
        "pregame": max(0, total - live_count),
    }


def _item_latest_timestamp(item: Mapping[str, Any] | None) -> datetime | None:
    # Local port of syndicate.blueprints.intelligence._response_item_latest_timestamp.
    # _latest_item_timestamp below called that name directly without ever
    # importing it -- a NameError that only fires when the row list is
    # non-empty, i.e. exactly when the board has live games/props to
    # summarize. Confirmed live 2026-07-25 as the exception that failed
    # every board publication and (via _background_loop's silent except)
    # replaced a fully computed board with an empty one. Defined here rather
    # than imported because syndicate.blueprints.intelligence imports this
    # module, so importing it back would be circular.
    current = dict(item or {})
    candidates: list[str] = []
    for key in ("last_updated", "updated_at", "computed_at", "latestComputedAt", "timestamp", "generated_at", "odds_refreshed_at"):
        value = str(current.get(key) or "").strip()
        if value:
            candidates.append(value)

    movement = current.get("movement") if isinstance(current.get("movement"), Mapping) else None
    if isinstance(movement, Mapping):
        for key in ("last_updated", "updated_at", "computed_at", "timestamp", "generated_at"):
            value = str(movement.get(key) or "").strip()
            if value:
                candidates.append(value)

    movement_history = current.get("movement_history") if isinstance(current.get("movement_history"), list) else None
    if isinstance(movement_history, list) and movement_history:
        tail = movement_history[-1] if isinstance(movement_history[-1], Mapping) else None
        if isinstance(tail, Mapping):
            for key in ("timestamp", "last_updated", "updated_at", "computed_at", "generated_at"):
                value = str(tail.get(key) or "").strip()
                if value:
                    candidates.append(value)

    parsed_values: list[datetime] = []
    for raw_value in candidates:
        normalized = raw_value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except Exception:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed_values.append(parsed.astimezone(timezone.utc))
    if not parsed_values:
        return None
    return max(parsed_values)


def _latest_item_timestamp(rows: list[dict[str, Any]] | list[Mapping[str, Any]] | None) -> str | None:
    latest_timestamp = None
    latest_epoch = -1.0
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        timestamp_value = _item_latest_timestamp(row)
        if timestamp_value is None:
            continue
        try:
            epoch_value = timestamp_value.timestamp()
        except Exception:
            continue
        if epoch_value > latest_epoch:
            latest_epoch = epoch_value
            latest_timestamp = timestamp_value
    if latest_timestamp is None:
        return None
    return latest_timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _live_pipeline_has_activity(live_pipeline: dict[str, Any] | None) -> bool:
    current = dict(live_pipeline or {})
    numeric_keys = ("live_games", "live_props", "live_prop_items", "live_odds_game_ids", "live_candidates", "live_recommendations", "board_live_count", "top_live_opportunities")
    return any(int(current.get(key) or 0) > 0 for key in numeric_keys)


def _load_last_successful_live_pipeline() -> dict[str, Any] | None:
    payload = read_json_file(LIVE_PIPELINE_LAST_SUCCESSFUL_PATH)
    return dict(payload) if isinstance(payload, dict) else None


def _normalize_intelligence_state_payload(state: dict[str, Any] | None) -> dict[str, Any] | None:
    current = dict(state or {})
    if not current:
        return None
    current = _promote_board_contract_cards(current)
    live_pipeline = current.get("live_pipeline") if isinstance(current.get("live_pipeline"), dict) else {}
    if not isinstance(live_pipeline, dict):
        live_pipeline = {}
    last_successful_live_pipeline = _load_last_successful_live_pipeline()
    if last_successful_live_pipeline and not live_pipeline.get("last_successful_live_cycle"):
        live_pipeline["last_successful_live_cycle"] = dict(last_successful_live_pipeline)
    current["live_pipeline"] = live_pipeline
    candidate_count = _intelligence_state_candidate_count(current)
    current["candidate_count"] = candidate_count
    nested_response = current.get("response") if isinstance(current.get("response"), dict) else None
    if isinstance(nested_response, dict):
        nested_response = dict(nested_response)
        nested_response["candidate_count"] = candidate_count
        if live_pipeline:
            nested_response["live_pipeline"] = dict(live_pipeline)
        current["response"] = nested_response
    return current


def _freshness_status_from_age(age_seconds: float | None, sla_seconds: int) -> str:
    if age_seconds is None:
        return "unknown"
    return "fresh" if age_seconds <= float(sla_seconds) else "stale"


def _recomputed_freshness_block(block: dict[str, Any], *, sla_seconds: int | None = None) -> dict[str, Any]:
    """Rebuild the time-derived verdict of a freshness block from its own `computed_at`. `#334`.

    A freshness verdict is only meaningful at the moment it is read. This one
    was computed at write time and persisted with the payload, so it reported
    `age_seconds: 0.14` on a board 2,679 seconds old.

    Only `age_seconds`/`freshness_status`/`is_fresh` are rebuilt. `computed_at`,
    `source_fingerprint` and `run_key` describe the snapshot and are preserved:
    the aim is to stop the verdict lying, not to relabel the data.
    """
    computed_at = block.get("computed_at")
    sla = block.get("freshness_sla_seconds")
    try:
        sla = int(sla)
    except (TypeError, ValueError):
        sla = None
    if not sla:
        sla = int(sla_seconds if sla_seconds is not None else _env_int("SYNDICATE_INTELLIGENCE_REFRESH_INTERVAL_SECONDS", 30))
    age_seconds = _timestamp_age_seconds(computed_at)
    status = _freshness_status_from_age(age_seconds, sla)
    return {
        **block,
        "age_seconds": age_seconds,
        "freshness_sla_seconds": sla,
        "freshness_status": status,
        # `unknown` must not read as healthy -- an unparseable timestamp gives
        # age None, and False is the honest answer there.
        "is_fresh": status == "fresh",
    }


def _snapshot_state_meta(snapshot: "IntelligenceSnapshot | None", *, source: str | None = None, run_key: str | None = None, sla_seconds: int | None = None) -> dict[str, Any]:
    if snapshot is None:
        return {
            "source": source,
            "computed_at": None,
            "age_seconds": None,
            "freshness_sla_seconds": int(sla_seconds or 0),
            "freshness_status": "unknown",
            "is_fresh": False,
            "source_fingerprint": None,
            "run_key": run_key,
            "last_run_started_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_STARTED_AT),
            "last_run_finished_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_FINISHED_AT),
        }
    age_seconds = _timestamp_age_seconds(snapshot.computed_at)
    freshness_sla_seconds = int(sla_seconds if sla_seconds is not None else _env_int("SYNDICATE_INTELLIGENCE_REFRESH_INTERVAL_SECONDS", 30))
    freshness_status = _freshness_status_from_age(age_seconds, freshness_sla_seconds)
    return {
        "source": source,
        "computed_at": snapshot.computed_at,
        "age_seconds": age_seconds,
        "freshness_sla_seconds": freshness_sla_seconds,
        "freshness_status": freshness_status,
        "is_fresh": freshness_status == "fresh",
        "source_fingerprint": snapshot.source_fingerprint,
        "run_key": run_key or snapshot.key,
        "last_run_started_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_STARTED_AT),
        "last_run_finished_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_FINISHED_AT),
    }


def _decorate_response_with_state_meta(response: dict[str, Any] | None, snapshot: "IntelligenceSnapshot | None", *, source: str | None = None, run_key: str | None = None, sla_seconds: int | None = None) -> dict[str, Any] | None:
    current = dict(response or {})
    if not current:
        return None
    if snapshot is None:
        computed_at = str(current.get("state_last_updated") or current.get("last_updated") or current.get("updated_at") or "").strip() or None
        age_seconds = _timestamp_age_seconds(computed_at)
        freshness_sla_seconds = int(sla_seconds if sla_seconds is not None else _env_int("SYNDICATE_INTELLIGENCE_REFRESH_INTERVAL_SECONDS", 30))
        freshness_status = _freshness_status_from_age(age_seconds, freshness_sla_seconds)
        state_meta = {
            "source": source,
            "computed_at": computed_at,
            "age_seconds": age_seconds,
            "freshness_sla_seconds": freshness_sla_seconds,
            "freshness_status": freshness_status,
            "is_fresh": freshness_status == "fresh",
            "source_fingerprint": current.get("source_fingerprint"),
            "run_key": run_key,
            "last_run_started_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_STARTED_AT),
            "last_run_finished_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_FINISHED_AT),
        }
    else:
        state_meta = _snapshot_state_meta(snapshot, source=source, run_key=run_key, sla_seconds=sla_seconds)
    current.setdefault("state_meta", state_meta)
    current.setdefault("freshness", dict(current.get("state_meta") or {}))
    current.setdefault("state_freshness", dict(current.get("state_meta") or {}))
    # #334. THE SETDEFAULTS ABOVE ARE WHY A 44-MINUTE-STALE BOARD REPORTED
    # `fresh`. `state_meta` is persisted INTO the snapshot payload (see
    # `_intelligence_board_snapshot_payload`, which copies it), so on every
    # subsequent read `setdefault` finds the stored block already present,
    # keeps it, and discards the one just computed. The verdict is therefore
    # frozen at the instant the snapshot was built and can never age.
    #
    # Measured on production 2026-08-10T17:31:44Z:
    #
    #     snapshot_generated_at  16:47:05Z     TRUE age 2679s (44.7 min)
    #     freshness.age_seconds  0.142836...   <- the time the block took to build
    #     freshness_sla_seconds  60            freshness_status "fresh"
    #
    # 44x over its own SLA and self-reporting healthy, replicated across all
    # three blocks and their `status.*` copies. An instrument that ANSWERS
    # rather than errs -- the same class as `#327`'s invisible stage and
    # `#324`'s `unknown`-reads-as-clear, and the third such find tonight.
    #
    # Recomputed from each block's OWN `computed_at`, so a payload assembled
    # from several sources keeps each part's real age rather than inheriting
    # one. Non-time fields (`source_fingerprint`, `run_key`, `computed_at`)
    # are preserved untouched: only the derived verdict is rebuilt.
    current = _apply_freshness_recompute(current)
    current.setdefault("state_last_updated", str(current.get("state_last_updated") or current.get("last_updated") or current.get("updated_at") or (snapshot.computed_at if snapshot else "")).strip() or None)
    current.setdefault("source_fingerprint", snapshot.source_fingerprint if snapshot is not None else current.get("source_fingerprint"))
    return current


def _intelligence_state_daily_suffix(selected_date: str | None = None) -> str:
    value = str(selected_date or "").strip() or central_today_iso()
    return value.replace("-", "_")


def _intelligence_state_daily_paths(selected_date: str | None = None) -> dict[str, Path]:
    """selected_date should be the CONTENT's own represented date, not the
    wall-clock day of writing -- passing none defaults to wall-clock today,
    which is correct for every pre-#93-follow-up caller (they all read/write
    today's own state). write_latest_intelligence_state now passes the
    response's actual selected_date explicitly: before this parameter
    existed, a today+1/today+2 board-window cycle (see
    _ensure_default_board_window_watched) would write its content into
    TODAY's daily file just because that's when it happened to run, silently
    mixing two different dates' data into one file -- the same corruption
    class #93 fixed for the in-memory snapshot key, reappearing here on disk.
    """
    suffix = _intelligence_state_daily_suffix(selected_date)
    base_dir = reports_root() / "intelligence"
    return {
        "state": base_dir / f"intelligence_state_{suffix}.json",
        "history": base_dir / f"intelligence_state_history_{suffix}.jsonl",
        "board_snapshot": base_dir / f"board_snapshot_{suffix}.json",
    }


def _intelligence_state_daily_candidates() -> dict[str, list[Path]]:
    base_dir = reports_root() / "intelligence"
    return {
        "state": [path for path in sorted(base_dir.glob("intelligence_state_*.json"), reverse=True) if path.is_file()],
        "history": [path for path in sorted(base_dir.glob("intelligence_state_history_*.jsonl"), reverse=True) if path.is_file()],
        "board_snapshot": [path for path in sorted(base_dir.glob("board_snapshot_*.json"), reverse=True) if path.is_file()],
    }


def _intelligence_board_snapshot_payload(state: dict[str, Any], *, selected_date: str | None = None) -> dict[str, Any]:
    normalized = dict(state or {})
    response_selected_date = str(normalized.get("selected_date") or normalized.get("date") or selected_date or "").strip() or None
    return {
        "updated_at": _utc_now(),
        "snapshot_generated_at": normalized.get("snapshot_generated_at") or normalized.get("state_last_updated") or normalized.get("last_updated") or _utc_now(),
        "selected_date": response_selected_date,
        "candidate_count": int(normalized.get("candidate_count") or 0),
        "response": dict(normalized),
        "state_meta": dict(normalized.get("state_meta") or {}),
        "board_contract": normalized.get("board_contract") if isinstance(normalized.get("board_contract"), dict) else None,
    }


SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE_FLAG = "SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE"
SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE_SHADOW_COMPARE_FLAG = "SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE_SHADOW_COMPARE"


def canonical_board_state_enabled() -> bool:
    return _env_bool(SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE_FLAG, default=False)


SYNDICATE_BOARD_L2A_ENABLED_FLAG = "SYNDICATE_BOARD_L2A_ENABLED"


def _consume_sport_segment_log_threshold_sec() -> float:
    """Only sports SLOWER than this print their consume segments.

    Seven of eight sports consume in well under a second; soccer was ~360s in
    the same pass. A blanket print would add eight lines a build to a channel
    already carrying ~125 lines/minute, for the two that matter.
    """
    raw = str(os.environ.get("SYNDICATE_CONSUME_SPORT_SEGMENT_LOG_SEC") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    return 10.0


def legacy_candidate_pool_enabled() -> bool:
    """Whether the worker still builds the LEGACY intelligence candidate pool.

    ONE LIST (lane intelligence-evidence-coverage; user 2026-10-07: "we
    shouldnt have seperate lists being generated", then "continue with ...
    retiring the legacy build"). The Layer 2 shortlist is the pick list; the
    legacy collection (`collect_candidates*`, ~120-656 s per build, `#602`)
    feeds no order and, with L2A on, no served board row except 22 single-book
    steam rows the 10-02 decision ("NOTHING should reference just a single
    book") had already replaced with Layer 2's consensus `steam` flag.

    DEFAULT ON (absent = keep building): retiring it is
    `SYNDICATE_LEGACY_CANDIDATE_POOL=0`. INTERLOCK: it stays ON whenever
    `board_l2a_fallback_enabled()` is off, because the combined board then
    serves ONLY legacy rows and retiring the pool would empty it.
    """
    raw = str(os.environ.get("SYNDICATE_LEGACY_CANDIDATE_POOL") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return not board_l2a_fallback_enabled()
    return True


def board_l2a_fallback_enabled() -> bool:
    """Whether the board may fall back to persisted L2-A cards (`#268`).

    **DEFAULT OFF, AND THE DEFAULT IS THE POINT.** With this off the served
    payload must be byte-identical to before, which is a test rather than a
    hope -- "additive" code that changes the default path is exactly the failure
    this gate exists to prevent.

    Turning it ON is gated on `#268`'s four release conditions, not on the
    wiring existing. The measured reason: the board template reads 70 fields per
    row and ~40 of them have no source on an L2-A row, so a card built from one
    renders leaner than a legacy card. That is a product decision, not a
    deployment one.
    """
    return _env_bool(SYNDICATE_BOARD_L2A_ENABLED_FLAG, default=False)


def _layer2_fallback_recommendations(
    requested_dates: Sequence[str],
    *,
    vintages: list[str] | None = None,
    dated_vintages: dict[str, str] | None = None,
    lookahead_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Persisted L2-A cards for these dates, shaped like a merged candidate.

    Reads the artifact the WORKER already wrote (`layer2_rows_to_board_cards`
    runs inside the shortlist build) rather than translating rows here. Two
    reasons, and the second is the one that bites:

      * `_recommendation_card` owns the card contract; emitting a second shape
        here would be a parallel contract that can disagree with it (rule 7).
      * a card derived at serve time is recorded NOWHERE, so settlement has no
        record of what was recommended -- `todo.md` mistake #3.

    Returns [] on any failure. A fallback that raises is worse than one that
    declines, because it would take down the board it exists to fill.

    `vintages`, when given, collects each shortlist's own `written_at` -- an OUT
    PARAMETER rather than a second return value on purpose (`#563`). The
    alternative was a second read of these artifacts to date them, and the
    shortlist measured 5,166,721 bytes on 2026-08-26; re-reading five megabytes
    per request to answer "how old is this" would cost more than the staleness
    it reports. The signature stays keyword-only and defaulted so every existing
    caller and test is untouched.

    `dated_vintages`, when given, records the same stamp under its DATE, on the
    same "this date put cards on the board" condition (lane
    `board-today-freshness`). `vintages` alone cannot say which date is old:
    measured 2026-09-17, the board read "stale" off tomorrow's 48-minute-old
    shortlist while today's was 13 minutes old, and nothing in the response
    could tell the two apart.

    `lookahead_report`, when given, is filled by `_drop_lookahead_duplicate_game_cards`
    (lane `layer2-lookahead-live-dedupe`): how many cards a later board date carried
    for a game an earlier one already does, and were dropped.
    """
    cards: list[dict[str, Any]] = []
    for requested_date in requested_dates or ():
        try:
            shortlist = read_layer2_shortlist(requested_date)
        except Exception:
            continue
        if not isinstance(shortlist, Mapping):
            continue
        # `#603`, SECOND PATH. Same rule as the combined read: a date sets the
        # board's age only if it PUT ROWS ON IT. This appended `written_at` for
        # any date whose shortlist merely EXISTED, before knowing whether it
        # yielded a single card -- so an empty shortlist for a date nobody is
        # building could pin `computed_at` exactly as the main path did. Fixing
        # only the main path would have moved the defect here and looked fixed.
        _cards_before = len(cards)
        _stamp = (
            str(shortlist.get("written_at") or "").strip()
            if vintages is not None or dated_vintages is not None
            else ""
        )
        for card in shortlist.get("cards") or []:
            if not isinstance(card, Mapping):
                continue
            tagged = dict(card)
            tagged["game_date"] = resolve_candidate_game_date(tagged, fallback=requested_date)
            tagged["source_board_date"] = requested_date
            tagged.setdefault("sport", tagged.get("sport_slug"))
            _normalize_card_edge_units(tagged)
            _backfill_layer2_board_columns(tagged)
            cards.append(tagged)
        # IN-PLAY OVERLAY (lane `live-inplay-board-cadence`, user 2026-09-19 "Build
        # it, deploy ASAP"). Never raises: a missing, stale or unreadable overlay
        # leaves this date's shortlist cards exactly as they were.
        try:
            _merge_inplay_overlay(cards, requested_date, start=_cards_before)
        except Exception as exc:  # noqa: BLE001
            print(f"[intelligence_state] INPLAY_OVERLAY_MERGE_FAILED date={requested_date} {type(exc).__name__}: {exc}", flush=True)
        # NOTE the granularity: this counts cards this DATE contributed, before
        # `_prune_decided_layer2_cards` below runs across the whole list. A date
        # whose every card is later pruned still counts here -- it did put rows
        # on the board, and they were removed for being DECIDED, not for being
        # absent.
        if _stamp and len(cards) > _cards_before:
            if vintages is not None:
                vintages.append(_stamp)
            if dated_vintages is not None:
                dated_vintages[str(requested_date)] = _stamp
        elif vintages is not None and _stamp:
            print(
                f"[intelligence_state] LAYER2_VINTAGE_IGNORED date={requested_date} "
                f"stamp={_stamp} reason=no_cards",
                flush=True,
            )
    # ONE GAME, ONE BOARD (lane `layer2-lookahead-live-dedupe`, todo `#779`). Before the
    # restate, so a look-ahead copy is never turned live: no build's live join ever saw it.
    # Never raises -- a failed dedupe leaves the board exactly as it was before this lane.
    try:
        report = _drop_lookahead_duplicate_game_cards(cards)
        if lookahead_report is not None:
            lookahead_report.update(report)
    except Exception as exc:  # noqa: BLE001
        print(f"[intelligence_state] LAYER2_LOOKAHEAD_DEDUPE_FAILED {type(exc).__name__}: {exc}", flush=True)
    # `#367`: after the per-card work, because it needs the whole list to build
    # one scoreboard index instead of one lookup per card. Never raises -- a
    # scoreboard blip must leave the board stale, not empty.
    try:
        restated = _refresh_layer2_live_state(cards, requested_dates)
        if restated:
            print(f"[intelligence_state] LAYER2_LIVE_RESTATED cards={restated} of {len(cards)}", flush=True)
        # `#392`: inside the same guard, because pruning depends on the `actual`
        # the restate just derived -- if the restate failed there is nothing to
        # decide against and the board must stay stale rather than lose rows.
        _prune_decided_layer2_cards(cards)
    except Exception as exc:  # noqa: BLE001
        print(f"[intelligence_state] LAYER2_LIVE_RESTATE_FAILED {type(exc).__name__}: {exc}", flush=True)
    return cards


def _lookahead_game_identity(card: Mapping[str, Any]) -> tuple[str, str, str] | None:
    """`(sport, event_id, kind)`, or None when the card names no event.

    The odds EVENT id, never the team pair: both boards are built from the same quote
    store, so the same game carries the same id on every date (measured 2026-11-10: 137 of
    137 look-ahead NCAAB/WNCAAB rows matched today's board by `event_id`), while a team
    pair can be two games (`shared/doubleheader.py`). A card with no id is never dropped.
    """
    event_id = str(card.get("event_id") or "").strip()
    if not event_id:
        return None
    sport = str(card.get("sport") or card.get("sport_slug") or "").strip().lower()
    kind = str(card.get("kind") or card.get("candidate_type") or "").strip().lower()
    return sport, event_id, kind


def _drop_lookahead_duplicate_game_cards(cards: list[dict[str, Any]]) -> dict[str, Any]:
    """ONE GAME, ONE BOARD: a look-ahead board's copy of an EARLIER date's game is dropped.

    Lane `layer2-lookahead-live-dedupe` (todo `#779`, lead 2026-11-09 from
    `live-display-other-sports`). The combined board reads one Layer 2 shortlist per window
    date (today .. today+2), and a later date's shortlist can carry TODAY's games:
    `select_shortlist`'s horizon has no LOWER bound, and the NCAAB quote shard for a date
    holds whatever the capture for that date saw. Measured 2026-11-10 19:51Z: the 11-11
    NCAAB shortlist (written 19:26Z) was 274 rows, ALL of them tonight's 11-10 games.

    A card is dropped when BOTH hold:
      * its game's own date (`game_date`) is before the board date it came from, and
      * an earlier board date carries the same game (sport, event id, kind).

    NOT the other direction. A week sport's game sits on several boards BEFORE its own date
    (a Saturday NCAAF game on the Tuesday and Wednesday boards: 84 football rows on
    2026-11-10). Those are pregame-only duplicates -- by the game's own day the earlier
    boards have left the window -- so they never reach the live case this lane is about,
    and they are left as they were (a lead, not this change).

    The board's own dedupe (`intelligence_board.dedupe_recommendation_items`) drops only an
    identical LINE. A look-ahead copy at another line survives -- 131 NCAAB + 6 WNCAAB rows
    that evening, the same projection at an older line (UCF over 150.5 vs today's 151.5,
    edge 20.4), 114 of them with a model edge. Once the game tips, `_refresh_layer2_live_state`
    turns those cards live, but no build's live join ever saw them: later dates are rebuilt at
    most once per SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS and were pregame
    when built. 2026-11-09 23:09Z: Marshall @ Ohio State, two live unders from the 11-10
    board with the pregame projection 161.4, pregame edges 6.05 / 3.97, no live number.

    WHY DROP, NOT JOIN OR BLANK. The game's own-date board is its freshest copy: today's is
    rebuilt every pass, gets the live join and the in-play overlay. A joined look-ahead copy
    would still be up to an hour old and a second row for one game; a blanked one would
    still be a second, older selection of the same game beside the fresh one, bypassing its
    per-game cap. So the copy goes, pregame as well as live.

    Per KIND (game / prop), so a later board's props for a game whose earlier board seats
    no props are kept: only a duplicate is removed, never a game's only rows of a kind. A
    card with no resolvable `game_date` or no event id is kept.
    Display only: the shortlist rows, the portfolio plans and orders never read these cards.

    Mutates `cards` in place; returns the counts, and prints them when anything was dropped.
    """
    earliest: dict[tuple[str, str, str], str] = {}
    for card in cards:
        identity = _lookahead_game_identity(card)
        board_date = str(card.get("source_board_date") or "").strip()
        if identity is None or not board_date:
            continue
        seen = earliest.get(identity)
        if seen is None or board_date < seen:
            earliest[identity] = board_date
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for card in cards:
        identity = _lookahead_game_identity(card)
        board_date = str(card.get("source_board_date") or "").strip()
        game_date = str(card.get("game_date") or "").strip()[:10]
        if (
            identity is not None
            and board_date
            and len(game_date) == 10
            and game_date < board_date
            and earliest.get(identity, board_date) < board_date
        ):
            dropped.append(card)
        else:
            kept.append(card)
    by_sport_date: dict[str, int] = {}
    games: set[tuple[str, str]] = set()
    with_model_edge = 0
    for card in dropped:
        sport, event_id, _kind = _lookahead_game_identity(card) or ("", "", "")
        key = f"{sport}|{card.get('source_board_date')}"
        by_sport_date[key] = by_sport_date.get(key, 0) + 1
        games.add((sport, event_id))
        edge = card.get("model_edge_pct")
        if isinstance(edge, (int, float)) and not isinstance(edge, bool) and edge != 0:
            with_model_edge += 1
    report = {
        "rows_dropped": len(dropped),
        "games": len(games),
        "rows_dropped_with_model_edge": with_model_edge,
        "by_sport_board_date": by_sport_date,
    }
    if dropped:
        cards[:] = kept
        print(
            f"[intelligence_state] LAYER2_LOOKAHEAD_DEDUPED rows={len(dropped)} games={len(games)} "
            f"with_model_edge={with_model_edge} by_sport_board_date={by_sport_date}",
            flush=True,
        )
    return report


def _merge_inplay_overlay(cards: list[dict[str, Any]], requested_date: str, *, start: int = 0) -> dict[str, int]:
    """Replace this date's in-play shortlist cards with the book-grid overlay's.

    Lane `live-inplay-board-cadence`. The shortlist is rewritten about every ~12
    min; the overlay (`book_grid_artifact.inplay_overlay_cards`) every grid tick
    (~2-3 min), holding only in-play rows whose price passed the board's own live
    observation ceiling (300 s). A card is REPLACED by an overlay card with the
    same game, market, segment and player (`inplay_overlay_identity`), whatever
    its line or side, so a moved line cannot leave its old price beside the new
    one. Overlay cards with no shortlist counterpart are ADDED, which is how
    interval rows reach the board between shortlist builds.

    Only `cards[start:]` (this date's cards) is touched. Overlay cards get the
    same per-card treatment as shortlist cards above, so the live restate and
    decided-market pruning below see them the same way.
    """
    from syndicate.features.shared.book_grid_artifact import inplay_overlay_cards, inplay_overlay_identity

    overlay, report = inplay_overlay_cards(requested_date)
    if not overlay:
        return {"replaced": 0, "added": 0}
    keys = {inplay_overlay_identity(card) for card in overlay}
    date_cards = cards[start:]
    kept = [card for card in date_cards if inplay_overlay_identity(card) not in keys]
    replaced = len(date_cards) - len(kept)
    for card in overlay:
        tagged = dict(card)
        tagged["game_date"] = resolve_candidate_game_date(tagged, fallback=requested_date)
        tagged["source_board_date"] = requested_date
        tagged.setdefault("sport", tagged.get("sport_slug"))
        _normalize_card_edge_units(tagged)
        _backfill_layer2_board_columns(tagged)
        kept.append(tagged)
    cards[start:] = kept
    print(
        f"[intelligence_state] INPLAY_OVERLAY_MERGED date={requested_date} overlay_cards={len(overlay)} "
        f"replaced={replaced} added={len(overlay) - replaced} newest_written_at={report.get('newest_written_at')} "
        f"sports={report.get('sports')}",
        flush=True,
    )
    return {"replaced": replaced, "added": len(overlay) - replaced}


def _restate_in_web_request() -> bool:
    """True inside a Flask request, unless SYNDICATE_LAYER2_RESTATE_INLINE_ON_WEB says
    to build inline there anyway. The worker's loop has no request context."""
    if str(os.environ.get("SYNDICATE_LAYER2_RESTATE_INLINE_ON_WEB") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    try:
        from flask import has_request_context

        return bool(has_request_context())
    except Exception:
        return False


#: Sports where one team pair cannot play on consecutive days, so a chip filed
#: under an ADJACENT date (ESPN's date for a late kickoff) is still the card's
#: game. Everything else (MLB series, NHL home-and-home) must match exactly.
_RESTATE_ADJACENT_DATE_SPORTS = frozenset({"nfl", "ncaaf", "soccer"})


def _refresh_layer2_live_state(
    cards: list[dict[str, Any]],
    requested_dates: Sequence[str],
    *,
    attach_actual: bool = True,
) -> int:
    """Re-state L2-A cards against the CURRENT scoreboard (`#367`).

    `is_live`, `lane` and `market_state` are stamped when the worker writes the
    shortlist and never move again. Measured 2026-08-11 23:41Z: all 258 cards
    said `is_live: false, lane: pregame` while five MLB games were in the third
    inning or later, because the artifact was written at 22:38Z when they were
    all still pregame. The board's State column is gated on that field, so it
    could not show a live game at any hour.

    Joined on the SPORT + FULL-NAME PAIR, which is the same key `#365` measured
    at 18 of 18 -- and deliberately not on ids, which overlap 0 of 27 because
    chips carry statsapi ids while L2-A rows carry OddsAPI event ids.

    `build_game_chips` is the same call `/api/board/game-chips` serves and it
    holds its own TTL cache, so this is a dict lookup per card after the first
    hit rather than fresh IO per request.

    WHAT THIS CANNOT FILL, so nobody reads a still-blank column as a failure of
    this function: the LIVE column renders `item.live_projection`, which L2-A
    rows do not carry at all -- that is live-aware projection work, not state.
    Fixing state alone would have left that column blank, which is exactly the
    kind of half-fix that reads as "shipped and didn't work".

    Returns the number of cards actually re-stated, so a zero is visible rather
    than silent.
    """
    if not cards:
        return 0
    try:
        from syndicate.features.shared.game_chip_scoreboard import build_game_chips
    except Exception:
        build_game_chips = None  # the worker-published chips below can still restate

    sports = sorted({str(card.get("sport") or card.get("sport_slug") or "").strip().lower() for card in cards} - {""})
    if not sports:
        return 0

    # JOIN ON THE CANONICAL KEY, NOT THE RAW NAME.
    #
    # This joined chip `away.name`/`home.name` to card `away_team`/`home_team` by
    # exact lowercase equality. The two come from DIFFERENT FEEDS and NCAAF spells
    # them differently, so the lookup missed on every row, `continue` fired, and
    # the lane was never restated.
    #
    # MEASURED on production 2026-09-04T00:35Z, with 9 of 11 NCAAF chips reading
    # `state=live` and carrying real scores (MAS 27-7, AKR 3-28, BET 0-38):
    #
    #     sport   rows    (market_state, lane)
    #     mlb    3,100    (live, live) 104        <- names happen to match exactly
    #     ncaaf  6,240    (live, pregame) 184     <- EVERY live row stuck pregame
    #
    #     chip away.name        card away_team
    #     "Akron"               "Akron Zips"
    #     "Colorado"            "Colorado Buffaloes"
    #     "Massachusetts"       "UMass Minutemen"
    #     "San Francisco Giants"  "San Francisco Giants"   <- why MLB worked
    #
    # So NCAAF live lines could not reach the live board no matter how fresh the
    # quotes were -- which is a SEPARATE defect from the pregame cadence fixed
    # the same night, and was hidden behind it.
    #
    # `chip_join_key` is the canonical key added 2026-09-03 for exactly this two-
    # feeds-spell-it-differently case, and `chipForGame` in the template already
    # joins on it client-side. Both sides ALSO publish it directly now
    # (`chip["away"]["key"]`, `card["away_key"]`, measured 11/11 and 88/88), so
    # the published value is preferred and the function is the fallback -- one
    # rule, two places to read it from, and no third name comparison invented
    # here.
    #
    # THE RAW NAME IS KEPT AS A SECOND KEY, not replaced. A sport whose key is
    # None (no registry entry) must keep working exactly as before; narrowing
    # this join while widening it would trade one silent miss for another.
    from syndicate.features.shared.team_aliases import chip_join_key

    def _keys(sport: str, side: Any, published: Any) -> list[str]:
        """Every key this side may be found under, best first."""
        out: list[str] = []
        pub = str(published or "").strip().lower()
        if pub:
            out.append(pub)
        name = str(side or "").strip().lower()
        if name:
            try:
                canon = chip_join_key(sport, name)
            except Exception:
                canon = None
            if canon and str(canon).strip().lower() not in out:
                out.append(str(canon).strip().lower())
            if name not in out:
                out.append(name)
        return out

    # THE WORKER-PUBLISHED CHIPS, NOT ONLY AN IN-PROCESS BUILD
    # (nfl-live-props-board-lane, 2026-09-15).
    #
    # `/api/board/game-chips` serves `read_game_chips(date)` -- the artifact the
    # worker publishes (`#545`) -- and only builds inline when that artifact is
    # stale. This restate only ever called `build_game_chips` in-process, which
    # on web yields MLB chips but not live NFL ones. Measured 2026-09-15
    # ~02:20Z with DEN @ KC live (Q3): the endpoint served the chip `state live`
    # from `source worker_artifact`; the board restated 798 of 2,718 L2-A cards,
    # 387 MLB cards `is_live True` and 0 NFL, and every DEN @ KC prop was served
    # watchlist / `no_game_state`.
    #
    # Same rule as the endpoint: a FRESH artifact is authoritative and the inline
    # build fills what it lacks; a stale or undateable artifact only fills what
    # the inline build lacks. `setdefault` below makes "first indexed wins".
    try:
        max_artifact_age = float(os.environ.get("SYNDICATE_LAYER2_RESTATE_CHIP_ARTIFACT_MAX_AGE_SECONDS") or 600)
    except (TypeError, ValueError):
        max_artifact_age = 600.0
    wanted_sports = set(sports)

    def _published_chips(requested_date: str) -> tuple[list[Mapping[str, Any]], bool]:
        try:
            payload = read_game_chips(str(requested_date))
        except Exception:
            return [], False
        if not (isinstance(payload, Mapping) and isinstance(payload.get("chips"), list)):
            return [], False
        chips_out = [
            chip for chip in payload["chips"]
            if isinstance(chip, Mapping) and str(chip.get("sport") or "").strip().lower() in wanted_sports
        ]
        fresh = False
        stamp = str(payload.get("written_at") or "").strip()
        if stamp:
            try:
                written = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if written.tzinfo is None:
                    written = written.replace(tzinfo=timezone.utc)
                fresh = (datetime.now(timezone.utc) - written).total_seconds() <= max_artifact_age
            except ValueError:
                fresh = False
        return chips_out, fresh

    # KEYED BY THE CHIP'S DATE, NOT THE PAIR ALONE (lane `layer2-restate-series-date`).
    #
    # This indexed every requested date's chips under `(sport, away, home)`,
    # first indexed wins, and looked a card up by the pair only. An MLB series
    # plays the same pair on consecutive days, so tomorrow's game took TODAY's
    # chip. Measured on the served board 2026-09-21 ~22:25Z: the worker wrote
    # all 36 rows of 09-22 TOR @ BAL as `pregame` / `opportunity`; the board
    # served them `market_state live`, and the serve-time re-gate set them `dead`
    # (a pregame price fails the live rules). Once today's game is final the same
    # join stamps tomorrow `final`, and `attach_actual` hands it today's score.
    # The same class as `board_enrichment.attach_live_game_state_from_lens`'s
    # THIRD GUARD (2026-09-03), in a function that guard never covered.
    #
    # A chip's date is the date it was requested for (chips carry a start time
    # but no slate date). A card's is its `game_date`, the kickoff's Central
    # date on every served card (measured 1,906 of 1,906 with a kickoff), and
    # `commence_time` when that is absent.
    # A LIST OF GAMES PER (sport, date, pair), not one chip. A doubleheader
    # puts two games on one date and pair; indexing one chip (first wins) gave
    # both halves' cards game 1's state and SCORE -- measured 2026-09-22, TB @
    # NYY -- and `_attach_layer2_live_actual` then graded game 2's totals rows
    # on game 1's runs and pruned them as decided. Chips are deduplicated on the
    # GAME (id, start, matchup), so the worker-published and inline copies of
    # one game stay one candidate and the preferred source (listed first)
    # keeps precedence exactly as `setdefault` gave it.
    index: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    pair_dates: dict[tuple[str, str, str], set[str]] = {}

    def _chip_identity(chip: Mapping[str, Any]) -> tuple[str, str, str]:
        return (
            str(chip.get("game_key") or ""),
            str(chip.get("start_time_utc") or ""),
            str(chip.get("matchup") or ""),
        )

    def _index_chip(chip: Mapping[str, Any], chip_date: str) -> None:
        sport = str(chip.get("sport") or "").strip().lower()
        away_side = (chip.get("away") or {})
        home_side = (chip.get("home") or {})
        aways = _keys(sport, away_side.get("name"), away_side.get("key"))
        homes = _keys(sport, home_side.get("name"), home_side.get("key"))
        if not (sport and aways and homes):
            return
        identity = _chip_identity(chip)
        for a in aways:
            for h in homes:
                slot = index.setdefault((sport, chip_date, a, h), [])
                if all(_chip_identity(known) != identity for known in slot):
                    slot.append(chip)
                pair_dates.setdefault((sport, a, h), set()).add(chip_date)

    # INSIDE A WEB REQUEST, THE PUBLISHED CHIPS ONLY. The inline build is the
    # worker's job: in a request it fanned out over every sport (with live ESPN /
    # StatsAPI fetches) for EVERY requested date, even when the worker's chips
    # were fresh, and then ranked the published ones first anyway. Measured on
    # the fleet 2026-10-08 in a fresh process: ~65-80% of a cold
    # /api/syndicate/query (47.9 s live, over ask_bar.js's 45 s abort; warm
    # 2.6-3.2 s). Stale published chips still restate; a date with none is left
    # as the worker wrote it -- "stale, not empty", this function's own rule.
    # SYNDICATE_LAYER2_RESTATE_INLINE_ON_WEB=1 restores the inline build on web.
    inline_allowed = build_game_chips is not None and not _restate_in_web_request()
    for requested_date in requested_dates or ():
        chip_date = str(requested_date).strip()[:10]
        published, published_fresh = _published_chips(str(requested_date))
        inline: list[Mapping[str, Any]] = []
        if inline_allowed:
            try:
                inline = list(build_game_chips(str(requested_date), list(sports)) or [])
            except Exception:
                inline = []
        ordered = (published + inline) if published_fresh else (inline + published)
        for chip in ordered:
            if isinstance(chip, Mapping):
                _index_chip(chip, chip_date)
    if not index:
        return 0

    from syndicate.features.shared.timezone import central_date_from_iso

    def _card_date(card: Mapping[str, Any]) -> str | None:
        text = str(card.get("game_date") or "").strip()[:10]
        if len(text) == 10:
            return text
        resolved = central_date_from_iso(card.get("commence_time"))
        return resolved.isoformat() if resolved is not None else None

    def _adjacent(day: str) -> list[str]:
        try:
            anchor = date.fromisoformat(day)
        except ValueError:
            return []
        return [(anchor + timedelta(days=step)).isoformat() for step in (-1, 1)]

    def _chip_for(sport: str, card_date: str | None, a: str, h: str) -> list[Mapping[str, Any]]:
        if card_date is None:
            # UNKNOWN IS NOT A LICENCE TO PICK A DATE. Only a pair that appears on
            # exactly one requested date is unambiguous; a series pair is not.
            dates = pair_dates.get((sport, a, h)) or set()
            return list(index.get((sport, next(iter(dates)), a, h)) or ()) if len(dates) == 1 else []
        chips = list(index.get((sport, card_date, a, h)) or ())
        if not chips and sport in _RESTATE_ADJACENT_DATE_SPORTS:
            # Football chips live on ESPN's date, and a pair cannot meet on
            # consecutive days in these sports, so an adjacent date is still
            # this game. Nearest first; both are one day away.
            for day in _adjacent(card_date):
                chips = list(index.get((sport, day, a, h)) or ())
                if chips:
                    break
        return chips

    from syndicate.features.shared.doubleheader import MAX_SAME_GAME_GAP_SECONDS, pick_by_start_time

    restated = 0
    for card in cards:
        sport = str(card.get("sport") or card.get("sport_slug") or "").strip().lower()
        card_date = _card_date(card)
        candidates: list[Mapping[str, Any]] = []
        for a in _keys(sport, card.get("away_team"), card.get("away_key")):
            for h in _keys(sport, card.get("home_team"), card.get("home_key")):
                candidates = _chip_for(sport, card_date, a, h)
                if candidates:
                    break
            if candidates:
                break
        if not candidates:
            continue
        # THE CARD'S OWN GAME among the pair's games that date: nearest start to
        # the card's `commence_time`. Two it cannot separate restate nothing --
        # the card keeps the state it was built with rather than the other
        # half's (see `shared/doubleheader.py`).
        _game = card.get("game") if isinstance(card.get("game"), Mapping) else {}
        chip, _pick = pick_by_start_time(
            candidates,
            card.get("commence_time") or _game.get("start_time_utc"),
            start_of=lambda c: c.get("start_time_utc"),
            max_gap_seconds=MAX_SAME_GAME_GAP_SECONDS if sport == "mlb" else None,
        )
        if not chip:
            continue
        state = str(chip.get("state") or "").strip().lower()
        # The re-gate (`opportunity_gate.annotate`) reads state TEXT before
        # `is_live`, and `game_state_of` resolves empty text to `pregame`, so a
        # restated row with no text was gated on pregame rules and labelled
        # `market_state: pregame` (nfl-live-props-board-lane). Fill the text only
        # when the row carries none; richer text a sport already set is kept.
        has_state_text = bool(
            str(card.get("game_state") or card.get("status_display") or card.get("status_context") or "").strip()
        )
        if state == "live":
            card["is_live"] = True
            card["lane"] = "live"
            card["market_state"] = "live"
            if not has_state_text:
                card["status_context"] = "live"
            _withhold_pregame_probability_on_live_card(card)
            _withhold_pregame_edge_on_restated_card(card, "live")
            restated += 1
        elif state in {"final", "post", "completed"}:
            card["is_live"] = False
            card["lane"] = "final"
            card["market_state"] = "final"
            if not has_state_text:
                card["status_context"] = "final"
            _withhold_pregame_edge_on_restated_card(card, "final")
            restated += 1
        # `attach_actual=False` is the combined board restating its STATE rows
        # (nfl-live-props-board-lane): state fields only. Deriving `actual` marks
        # rows `decided`, and pruning decided rows stays the L2-A fallback path's job.
        if attach_actual:
            _attach_layer2_live_actual(card, chip)
    return restated


def _probability_withheld_sports() -> frozenset[str]:
    """The BUILD's own set (`board_enrichment.LIVE_PROBABILITY_WITHHELD_SPORTS`), read rather than copied.

    This module kept its own copy, `{"nfl", "ncaaf"}`. NCAAB + WNCAAB joined the build's set on 2026-11-03 (user "Yes,
    blank it") and the copy never followed, so a men's or women's college card restated live HERE kept the pregame
    Win% that the next build withholds (lane restate-live-edge-withhold, 2026-11-11). One set, one place.
    """
    from syndicate.features.shared.board_enrichment import LIVE_PROBABILITY_WITHHELD_SPORTS

    return LIVE_PROBABILITY_WITHHELD_SPORTS


def _card_is_live_aware(card: Mapping[str, Any]) -> bool:
    """A live re-sim priced this card (the flag on the card, or on its projection where a card carries one)."""
    projection = card.get("projection") if isinstance(card.get("projection"), Mapping) else {}
    return bool(card.get("live_aware")) or bool(projection.get("live_aware"))


def _withhold_pregame_edge_on_restated_card(card: dict[str, Any], state: str) -> None:
    """A card this serve-time join turns live (or final) gets the build's live-EDGE rule (`#340`, every sport).

    `board_enrichment._enforce_live_edge_policy` clears the model edge on every live or final row whose projection is
    not live-aware (`live_edge_policy.live_edge_unavailable_reason`): "a pregame projection cannot be priced against a
    live market". A card the build wrote while its game was still PREGAME is priced, legitimately, against a pregame
    line; this join then restates it live from the scoreboard chip, and nothing re-applied that rule, so the card
    served its pregame `model_edge_pct` -- and the "sim agrees / disagrees" verdict read off it -- on a live game until
    the next build. Measured on the served board 2026-11-11 00:41:23Z: 24 live NHL props on FLA @ CBJ (puck drop
    00:40:00Z) carried `model_edge_pct` 1.81-6.89 from the 00:38Z build, quotes 74 min to 6 h old (lane
    restate-live-edge-withhold).

    Same outcome as the build, card-shaped: `model_edge_pct` (and `model_edge_pct_raw` / `model_ev_pct`, which are the
    same opinion) go to None, the pregame values are kept beside them as `sim_*` for anyone auditing, and the sim's
    verdict becomes "unpriced" -- reason `live` (the page reads "sim, pregame") or, on a final game, `other`, which is
    what the build's `_sim_unpriced_reason` gives a settled market. The projection itself stays: the policy withholds
    the NUMBER, never the model's view. A live-aware card keeps everything.

    NOT re-scored here. The card keeps the `score` (and lane order) its build computed, which can include the pregame
    edge term, until the next build replaces it; the serve-time re-gate still dead-lanes a quote > 900 s unchanged.
    Re-ranking at serve time is a separate decision.
    """
    if _card_is_live_aware(card) or card.get("model_edge_pct") is None:
        return
    from syndicate.features.shared.live_edge_policy import live_edge_unavailable_reason

    for key in ("model_edge_pct", "model_edge_pct_raw", "model_ev_pct"):
        value = card.get(key)
        if value is not None:
            card.setdefault(f"sim_{key}", value)
            card[key] = None
    card["model_edge_withheld_reason"] = live_edge_unavailable_reason({"game": {"state": state}})
    if card.get("sim_view") not in (None, "none", "unpriced"):
        card["sim_view"] = "unpriced"
        card["sim_unpriced_reason"] = "live" if state == "live" else "other"
        for key in ("sim_line_gap", "sim_view_basis", "sim_disagreement_pct"):
            card.pop(key, None)


def _withhold_pregame_probability_on_live_card(card: dict[str, Any]) -> None:
    """A card the scoreboard turns live HERE gets the build's pregame-probability rule (lane live-winpct-blank).

    The build withholds a pregame sim probability on in-play NFL / NCAAF / NCAAB / WNCAAB rows (`board_enrichment.
    _withhold_pregame_probability`, user decisions "Blank the live Win%" and, for college basketball, "Yes, blank it"),
    but a card written while its game was still
    pregame is restated live by this serve-time join and kept its Win% until the next build. Measured 10-25: at 12:14
    PM CT 501 of 648 live NFL cards carried `model_probability` and "Our sim has"; at 3:10 PM DEN @ ARI rendered
    "SIM: 55%" five minutes after kickoff. Same outcome as the build, card-shaped: the probability moves to
    `sim_model_probability`, the card is labelled `pregame_on_live` (the page reads "pregame proj"), and the sim's
    verdict becomes "sim, pregame" -- never an agree / disagree / contradicts read against an in-play line. A live-aware
    card (a live re-sim) and every other sport are left as they are. The pregame EDGE is a separate rule that applies
    to every sport: `_withhold_pregame_edge_on_restated_card`."""
    sport = str(card.get("sport") or card.get("sport_slug") or "").strip().lower()
    if sport not in _probability_withheld_sports() or card.get("live_aware") or card.get("pregame_on_live"):
        return
    card["pregame_on_live"] = True
    probability = card.get("model_probability")
    if probability is not None:
        card.setdefault("sim_model_probability", probability)
        card["model_probability"] = None
    if card.get("sim_view") not in (None, "none"):
        card["sim_view"] = "unpriced"
        card["sim_unpriced_reason"] = "live"
        for key in ("sim_line_gap", "sim_view_basis", "sim_disagreement_pct"):
            card.pop(key, None)
    # The explainer was written at build time from the pregame probability ("Our sim has X at Y%; the no-vig market
    # says Z%."): that sentence goes; the rest of the paragraph stays.
    detail = card.get("detail")
    if isinstance(detail, str) and detail.startswith("Our sim has "):
        import re

        card["detail"] = re.sub(r"^Our sim has [^;]*; the no-vig market[^;]*? says \d+(?:\.\d+)?%\.\s*", "", detail,
                                count=1).strip() or None


def _prune_decided_layer2_cards(cards: list[dict[str, Any]]) -> int:
    """Drop rows `#392` marked as already settled. Returns how many went.

    Separate from the marking so the count is reportable: a board that shrinks
    must say which rule shrank it, the same reason `#373` exposed
    `rows_implausible_book` rather than trimming quietly.
    """
    decided = [card for card in cards if card.get("decided")]
    if not decided:
        return 0
    cards[:] = [card for card in cards if not card.get("decided")]
    print(
        f"[intelligence_state] LAYER2_DECIDED_PRUNED count={len(decided)} "
        f"example={(decided[0].get('decided_reason') or '')[:80]}",
        flush=True,
    )
    return len(decided)


def _attach_layer2_live_actual(card: dict[str, Any], chip: Mapping[str, Any]) -> None:
    """The ACTUAL column, derived from the live score (`#367`).

    `displayLiveActual` reads `item.actual`, which no L2-A row carries. The chip
    does carry both sides' scores, and for a game market the actual outcome IS a
    function of them -- so this is a derivation, not an invention.

    Only for markets where the mapping is unambiguous:
      totals   -> combined score
      spreads  -> home margin, which is the quantity a spread is settled on
    h2h has no numeric actual to show, and props are settled on a player stat the
    scoreboard does not carry, so both are left alone rather than given a number
    that means something else.
    """
    if str(card.get("kind") or "").strip().lower() != "game":
        return
    if card.get("actual") is not None:
        return
    # FULL-GAME CARDS ONLY (lane layer2-live-segment-actuals, 2026-10-25). The chip score is the GAME's: on a q3 / h2
    # total it is a number about something else. A started period's own score arrives as the card's `actual` from
    # `segment_actuals`; a period not started (or not yet stamped) stays blank. The 10-25 live read caught this filling
    # NOT-STARTED NFL periods with the full-game score (12:49 PM CT 13 of 13) -- and `_mark_layer2_decided` then pruned
    # them as settled (1:34 PM: 11 of 14 gone; "total already reached: 39 scored vs line 9.5" on a q3 9.5).
    segment = str(card.get("segment") or "full").strip().lower()
    if segment not in ("full", "full_game", "game"):
        return

    def _score(side: str) -> float | None:
        raw = (chip.get(side) or {}).get("score")
        if raw is None or isinstance(raw, bool):
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    away, home = _score("away"), _score("home")
    if away is None or home is None:
        return
    market = str(card.get("market") or "").strip().lower()
    if market.startswith("totals"):
        card["actual"] = away + home
    elif market.startswith("spreads"):
        card["actual"] = home - away
    _mark_layer2_decided(card)


# `#392` -- A TOTAL WHOSE LINE IS ALREADY PASSED IS NOT AN OPPORTUNITY.
#
# Reported from a screenshot 2026-08-12: `BAL @ MIN`, bottom of the 5th, 9 runs
# already scored, and the board was quoting
#
#     Over  14.5 totals  +120  EV +3.7%  ACTUAL 9   (needs 6 more in 4 innings)
#     Under 10.5 totals  -120  EV +4.6%  ACTUAL 9   (needs at most 1 more)
#
# **THE NUMBER WAS ALREADY ON THE ROW.** `ACTUAL` rendered 9 in the served
# payload; the join worked. Nothing compared it to `line`, so a bet that had
# already settled kept a +EV badge and a board slot.
#
# Only `over` is decidable this way. `actual >= line` means the over has WON and
# the under has LOST -- both are settled, so the market leaves the board. The
# converse is NOT true: `actual < line` decides nothing, because the game can
# still go either way, and treating it as "under is winning" would be exactly
# the kind of confident-wrong signal this is removing.
#
# Deliberately marks rather than deletes: the ledger still needs the row for S6,
# and a silently vanished row is indistinguishable from one that was never
# priced. `_prune_decided_layer2_cards` does the removal at the display edge.
def _mark_layer2_decided(card: dict[str, Any]) -> None:
    actual = card.get("actual")
    line = card.get("line")
    if actual is None or line is None:
        return
    if not str(card.get("market") or "").strip().lower().startswith("totals"):
        # Spreads settle on a margin that can still swing in either direction
        # while the game is live, so `actual` vs `line` does not decide them.
        return
    try:
        actual_value, line_value = float(actual), float(line)
    except (TypeError, ValueError):
        return
    if actual_value >= line_value:
        card["decided"] = True
        card["decided_reason"] = (
            f"total already reached: {actual_value:g} scored vs line {line_value:g}"
        )


def _backfill_layer2_board_columns(card: dict[str, Any]) -> None:
    """Fill the board columns from a card written before `#366` shipped.

    Same lesson as `#364` part two, one hour later: fixing the producer does not
    repair the artifact already on disk, and the worker rebuilds the shortlist
    roughly every 25 minutes. Without this the columns stay blank until then.

    `setdefault` throughout, so a card built by the FIXED producer is never
    overwritten by a re-derivation here -- the producer is the authority and this
    is only a backfill.

    Limited on purpose to what a persisted card actually carries. `quote` and
    `score` are on the card, so Fair/EV/Confidence/Score/Age can all be
    recovered. `projection` is NOT -- it lives on the shortlist row and never
    made it onto the card -- so PROJECTED stays blank here and returns only when
    the worker rebuilds. Deriving it from something else would be inventing a
    number, which is worse than an empty cell.
    """
    quote = card.get("quote") if isinstance(card.get("quote"), Mapping) else {}
    score = card.get("score_breakdown") if isinstance(card.get("score_breakdown"), Mapping) else {}
    if not isinstance(score, Mapping) or not score:
        score = card.get("score") if isinstance(card.get("score"), Mapping) else {}

    def _num(value: Any) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    fair_probability = _num(quote.get("fair_probability"))
    if fair_probability is not None and card.get("fair_price") is None:
        # Delegated to the owner of this concept rather than kept inline. This
        # was an INLINE copy of the 2%-98% clamp -- no `def`, so the board-engine
        # audit's count of 42 probability sites never saw it, and it was the
        # producer behind the one misprice Tier 3a confirmed in production
        # (mlb totals under, fair_probability 0.992056, published -4900 against
        # a correct -12488). See
        # `.syndicate/audit_2026-08-15_probability_differential.md`.
        #
        # `american_price` refuses a probability outside (0, 1) instead of
        # clamping it, so the key is left ABSENT rather than set to a wrong
        # number -- which is what the rest of this backfill already does for
        # everything it cannot recover honestly.
        fair_price = american_price(fair_probability)
        if fair_price is not None:
            card["fair_price"] = fair_price

    ev_pct = _num(card.get("ev_pct"))
    if ev_pct is not None:
        card.setdefault("ev_vs_fair_pct", ev_pct)

    # THIS BACKFILL PUT THE BOOK COUNT BACK IN THE `Win%` COLUMN.
    #
    # `layer2_board._layer2_board_columns` sets `confidence` to the side-correct
    # MODEL PROBABILITY and deliberately leaves it ABSENT where there is no
    # model -- it carries a long comment and a user screenshot explaining why
    # ("Win% 100%" meant "five or more books quote this market", read by a
    # bettor as a certainty). `setdefault` then fired on EXACTLY the rows that
    # blanking had just protected, because those are the only rows where the key
    # is absent. A backfill downstream of a deliberate blank re-creates the
    # defect the blank removed, and it does it silently.
    #
    # MEASURED on the served board 2026-09-03: Akron @ Wake Forest `Over 50.5`,
    # no projection, `confidence 1.0` identical to `book_confidence 1.0` --
    # `Win% 100%` on a row the sim has never priced. Two more on the same
    # screenshot at 0.85 and 1.0.
    #
    # `book_confidence` is still carried, under its OWN name, so nothing is
    # lost: the score breakdown keeps every term it had and any surface that
    # genuinely wants book breadth can read the field that means book breadth.
    # `intelligence_evaluation` reads `confidence` as a fallback for
    # `model_probability` (`:2152`), so leaving this in was also feeding a book
    # count to the evaluator as if it were a probability.
    confidence = _num(score.get("book_confidence"))
    if confidence is not None:
        card.setdefault("book_confidence", confidence)

    composite = _num(score.get("score"))
    if composite is not None:
        card.setdefault("board_score", composite)
        card.setdefault("board_score_components", dict(score))

    book_age = _num(quote.get("book_age_seconds"))
    if book_age is not None:
        card.setdefault("book_age_seconds", book_age)


def _normalize_card_edge_units(card: dict[str, Any]) -> None:
    """Force `edge` to a FRACTION, whatever the artifact happens to hold (`#364`).

    `#364` fixed the producer, and that was not enough: these cards are BAKED
    into the shortlist artifact by the worker, so every card written before the
    fix keeps its percent-unit `edge` until the worker next rebuilds. Measured
    2026-08-11 — the fix went live at 23:06:59Z and the served artifact was still
    the 22:38:33Z one, so the board kept rendering "163.3%" for a 1.63% edge with
    the corrected code already deployed. **A producer-side fix does not repair
    data already on disk.**

    IDEMPOTENT, which is what makes it safe to run alongside the producer fix:
    the discriminator is `edge == ev_pct`, i.e. the two fields agree in
    magnitude, which only happens when the percent value was copied across. A
    card already carrying a fraction has `edge * 100 == ev_pct` and is left
    alone, so this cannot double-convert once the worker catches up.

    Only touches rows that HAVE both fields and disagree in the specific way the
    defect produces. Anything else is passed through untouched, because an
    unrecognised shape is not a licence to rewrite someone's number.
    """
    edge = card.get("edge")
    ev_pct = card.get("ev_pct")
    if not isinstance(edge, (int, float)) or isinstance(edge, bool):
        return
    if not isinstance(ev_pct, (int, float)) or isinstance(ev_pct, bool):
        return
    if ev_pct == 0:
        return
    # Already a fraction (producer-side fix applied): leave it.
    if abs(edge * 100.0 - ev_pct) < 1e-6:
        return
    # The defect's signature: edge was assigned ev_pct verbatim.
    if abs(edge - ev_pct) < 1e-9:
        card["edge"] = ev_pct / 100.0


def canonical_board_state_shadow_compare_enabled() -> bool:
    # Separate from the serving flag above: lets an operator watch
    # canonical-vs-legacy comparison logs in production (migration step 4's
    # validation window) while the legacy cascade still serves every real
    # request -- i.e. "shadow-compare without serving it yet", per the
    # rebuild plan. Turning this on alone never changes what a user sees.
    return _env_bool(SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE_SHADOW_COMPARE_FLAG, default=False)


SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_FLAG = "SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED"


def intelligence_ledger_recording_enabled() -> bool:
    # Dark-launched the same way SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE
    # was: off by default so a first deploy can be verified (via
    # /api/ops/evaluation-settlement/status) before being trusted to write on
    # every board-state rebuild. Root-caused 2026-08-03 (todo.md, "Settlement
    # item 3b"): _build_intelligence_board_state below never called
    # record_prediction/record_recommendation at all, so the evaluation
    # ledger has been empty in production since the canonical path took over
    # -- reliability multipliers, dynamic thresholds, and policy promotion
    # have had zero history to work with the whole time.
    return _env_bool(SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_FLAG, default=False)


def _intelligence_board_state_path(selected_date: str) -> Path:
    # One file per date -- an O(1) lookup by construction, unlike
    # _intelligence_state_daily_candidates() above, which has to glob every
    # board_snapshot_*.json under reports/intelligence/ and sort by filename
    # to find "the latest one". Callers that don't know the date should use
    # read_latest_intelligence_board_state()/the pointer file below instead.
    suffix = str(selected_date or "").strip().replace("-", "_") or _intelligence_state_daily_suffix()
    return reports_root() / "intelligence" / f"board_state_{suffix}.json"


def _intelligence_board_state_latest_pointer_path() -> Path:
    return reports_root() / "intelligence" / "board_state_latest_pointer.json"


def _layer2_shortlist_path(selected_date: str) -> Path:
    suffix = str(selected_date or "").strip().replace("-", "_") or _intelligence_state_daily_suffix()
    return reports_root() / "intelligence" / f"layer2_shortlist_{suffix}.json"


def _layer2_shortlist_shard_path(selected_date: str, sport: str, generation: str | None = None) -> Path:
    """One key per sport. **The 8MB ceiling is PER KEY, and that is the point.**

    A single combined key makes every sport compete for one budget: measured
    2026-08-31, three active sports (mlb, ncaaf, soccer) held 1,180 rows in
    5,806,147 bytes -- 69.2% of the ceiling at 4,920 bytes/row. The 400/sport
    cap was sized on ~1.0 KB/row, which understates the real figure by 4.8x, so
    a six-sport slate computes to ~11.8MB and an eight-sport one to ~15.7MB.

    That does NOT break the board -- `_shed_rows_to_fit_keyvalue` drops the
    lowest-ranked rows and stamps what it dropped. What it does is make the
    configured cap a lie: at six sports the guard sheds roughly half, so 400
    silently becomes ~200 and one sport's slate shrinks another's. Sharding
    gives each its own 8MB, so the cap means what it says.
    """
    suffix = str(selected_date or "").strip().replace("-", "_") or _intelligence_state_daily_suffix()
    # Imported HERE: `re` is not a module-level import in this file, and a
    # NameError inside the WRITE path would take the board down for a filename.
    # Caught by running the helper rather than reading it.
    import re as _re

    token = _re.sub(r"[^a-z0-9]+", "_", str(sport or "").strip().lower()).strip("_") or "unknown"
    # `generation` (lane `layer2-shard-generations`): a build-scoped key, so a new
    # build never overwrites the shards the current index points at.
    gen = f"__g{generation}" if generation else ""
    return reports_root() / "intelligence" / f"layer2_shortlist_{suffix}__{token}{gen}.json"


def _layer2_combined_keeps_rows() -> bool:
    """Does the COMBINED key still carry the rows? Default YES, deliberately.

    THE ONLY DANGEROUS PART OF SHARDING IS THE ORDER OF TWO DEPLOYS. If the
    writer stops filling the combined key before every reader can merge shards,
    the board serves nothing -- a self-inflicted outage in exchange for
    headroom nobody is short of yet.

    So the default writes BOTH: shards land and are verifiable while the
    combined key keeps working exactly as before, which is a no-op for every
    reader. Flipping this to `0` is what actually unlocks the headroom, and it
    is an env flip rather than a deploy, so it is reversible in seconds if the
    merge is wrong.
    """
    raw = str(os.environ.get("SYNDICATE_LAYER2_COMBINED_ROWS") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _layer2_shortlist_cards_shard_path(selected_date: str, sport: str, generation: str | None = None) -> Path:
    """One CARDS key per sport, beside the rows shard for the same sport.

    WHY CARDS NEEDED SPLITTING AT ALL, measured 2026-08-31. Sharding the rows
    moved only PART of the payload. `cards` is built one-per-row
    (`layer2_shortlist.py:1643`, `layer2_rows_to_board_cards(rows_for_cards)`),
    so the combined key kept scaling with exactly the quantity the per-sport cap
    raises -- ~2,020 bytes/row, measured across two builds:

        1634 rows -> combined 3,754,595 B
        4552 rows -> combined 9,648,192 B   REFUSED (ceiling 8,388,608)

    That is what capped the whole board at ~3,600 rows no matter how much room
    the rows shards had, and what `_shed_rows_to_fit_keyvalue` was already
    reporting as `SHORTLIST_SHED_IMPOSSIBLE` -- "the payload is over the ceiling
    WITHOUT any rows" -- while naming this exact fix: move `cards`/`openings` to
    their own keys. Shedding rows could never help, because it does not shrink
    the cards.

    Per SPORT rather than one cards sidecar, for the reason the rows shards are:
    a single sidecar just moves the shared budget somewhere else and the ceiling
    stays global (~3,900 rows at this size). Per-sport gives cards the same 8MB
    each that the rows already have.
    """
    suffix = str(selected_date or "").strip().replace("-", "_") or _intelligence_state_daily_suffix()
    import re as _re

    token = _re.sub(r"[^a-z0-9]+", "_", str(sport or "").strip().lower()).strip("_") or "unknown"
    gen = f"__g{generation}" if generation else ""
    return reports_root() / "intelligence" / f"layer2_shortlist_{suffix}__cards__{token}{gen}.json"


def _layer2_combined_keeps_cards() -> bool:
    """Does the COMBINED key still carry `cards`? Default YES, deliberately.

    Same two-deploy hazard as `_layer2_combined_keeps_rows`, and the same
    answer. `cards` has REAL consumers -- `_collect_layer2_cards` tags and
    merges them across dates (`intelligence_state.py:1625`) and the board
    endpoint reports `cards_present` -- so a writer that stops filling the
    combined key before every reader can hydrate the shards would serve a board
    with no cards and no error.

    So the default writes BOTH. Flipping `SYNDICATE_LAYER2_CARDS_INLINE=0` is
    what unlocks the headroom, and it is an env flip rather than a deploy.
    """
    raw = str(os.environ.get("SYNDICATE_LAYER2_CARDS_INLINE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _shard_rows_by_sport(rows: list[Any]) -> dict[str, dict[str, list[Any]]]:
    """`{sport -> {rows, positions}}`, carrying each row's GLOBAL INDEX.

    POSITIONS, NOT A RE-SORT. The board is RANKED, and concatenating shards
    sport-by-sport would silently reorder it -- the top of the board would
    become "all of mlb, then all of soccer" rather than the best rows. Re-sorting
    on the reader would mean re-deriving the ranking key, and a second sort that
    disagrees with the first is the same class of defect as a second decoder.
    Storing the index makes the merge exact and independent of how rows were
    ranked.
    """
    buckets: dict[str, dict[str, list[Any]]] = {}
    for index, row in enumerate(rows):
        sport = ""
        if isinstance(row, Mapping):
            # `sport_slug` as a fallback because this now buckets CARDS as well
            # as rows, and a card carries its sport under either name -- see
            # `_collect_layer2_cards`, which itself does
            # `tagged.setdefault("sport", tagged.get("sport_slug"))`. Without the
            # fallback every card would bucket to "unknown", which is not a
            # crash: it is ONE key holding the whole board's cards, i.e. exactly
            # the shared budget this split exists to remove, silently.
            sport = str(row.get("sport") or row.get("sport_slug") or "").strip().lower()
        bucket = buckets.setdefault(sport or "unknown", {"rows": [], "positions": []})
        bucket["rows"].append(row)
        bucket["positions"].append(index)
    return buckets


def write_layer2_shortlist(selected_date: str, shortlist: dict[str, Any]) -> dict[str, Any] | None:
    """Persist L2-A as its OWN artifact, independent of the canonical migration.

    WHY IT IS NOT JUST A KEY ON THE BOARD STATE. It is carried there too, but
    the board state is written only when `canonical_board_state_enabled()` or
    the shadow-compare flag is on -- BOTH default False -- and measured on
    production 2026-08-08 `read_intelligence_board_state` returns None for
    every date. Meanwhile the board actually serves from
    `combined_board_window`. So a shortlist that lived only on the board state
    would be built correctly, threaded through three hops correctly, and
    deposited in a file nothing writes and nothing reads.

    Its own artifact removes that dependency: L2-A does not need a migration
    someone else owns to finish before it can be served. The board-state key
    stays so that when the canonical path does land, L2-A is already carried.

    Goes through refresh_state_store's `write_json_file` (keyvalue-backed) for
    the same reason everything else shared does: refresh-worker writes it, web
    reads it, and Render gives each service its own disk.
    """
    normalized_date = str(selected_date or "").strip()
    if not normalized_date:
        return None
    payload = dict(shortlist or {})
    payload["selected_date"] = normalized_date
    payload["written_at"] = _utc_now()

    keeps_rows = _layer2_combined_keeps_rows()
    if keeps_rows:
        # STATUS QUO while the combined key is still the one being read. The
        # shed must happen BEFORE sharding so the shards describe exactly what
        # the combined key holds -- two different row sets under one
        # `written_at` is the ambiguity this whole change is meant to remove.
        payload = _shed_rows_to_fit_keyvalue(payload)

    # BUILD-SCOPED SHARDS (lane `layer2-shard-generations`, 2026-10-07). Shards
    # used to be overwritten IN PLACE, one sport at a time, ~25-30 s before this
    # index -- so every read in that window merged two builds by position and
    # served the previous build's counters under the new `written_at` (fleet
    # 10-07 18:51:49Z: `LAYER2_SHARD_MERGE rows=3934/5359`, soccer + wnba still
    # on the 17:08 build). Each build now writes under its own generation and
    # the index is the ONLY thing that points at it, so the index write is the
    # flip: a read sees the old build whole, or the new one whole.
    generation = None
    previous_index: dict[str, Any] | None = None
    if _layer2_shard_generations_enabled():
        generation = f"{time.time_ns():x}"
        try:
            previous_index = read_json_file(_layer2_shortlist_path(normalized_date))
        except Exception:  # noqa: BLE001
            previous_index = None

    key_sizes: dict[str, int] = {}
    rows = payload.get("rows") or []
    shards = _write_layer2_shards(normalized_date, payload, rows, sizes=key_sizes, generation=generation)

    # CARDS ARE THE OTHER HALF OF THE PAYLOAD, and the half that actually capped
    # the board. They are built one-per-row, so the combined key scaled at
    # ~2,020 bytes/row even with `rows: []` -- which is why `per_sport=3000`
    # refused at 9,648,192 bytes and why shedding rows could not help
    # (`SHORTLIST_SHED_IMPOSSIBLE`). Sharding rows alone moved the ceiling by
    # almost nothing; this is the change that removes it.
    cards = payload.get("cards") or []
    card_shards = _write_layer2_card_shards(normalized_date, payload, cards, sizes=key_sizes, generation=generation)

    combined = dict(payload)
    if shards:
        combined["shards"] = sorted(shards)
        combined["shard_row_total"] = len(rows)
    if card_shards:
        combined["card_shards"] = sorted(card_shards)
        combined["card_total"] = len(cards)
    history: list[dict[str, Any]] = []
    if generation and (shards or card_shards):
        # The two generations a reader may still be using: this one, and the
        # one the PREVIOUS index pointed at (a read that fetched that index a
        # moment ago is still reading its shards). Everything older is dropped
        # after the flip. A previous index with no generation is the in-place
        # (legacy) layout, kept for exactly one more build so a process still
        # on the old code never reads an empty board.
        combined["shard_generation"] = generation
        history.append({"generation": generation, "shards": sorted(shards), "card_shards": sorted(card_shards)})
        if isinstance(previous_index, Mapping) and (previous_index.get("shards") or previous_index.get("card_shards")):
            prev_gen = previous_index.get("shard_generation") or None
            combined["shard_generation_previous"] = prev_gen
            history.append({
                "generation": prev_gen,
                "shards": list(previous_index.get("shards") or []),
                "card_shards": list(previous_index.get("card_shards") or []),
            })
        combined["shard_generation_history"] = history
    if card_shards and not _layer2_combined_keeps_cards():
        combined["cards"] = []
    if shards and not keeps_rows:
        # THE HEADROOM UNLOCK, and the only step that can empty a board that
        # cannot merge shards. Guarded by the env flag, which defaults to
        # keeping the rows, so this line does not run until somebody turns it on
        # having SEEN the shards land.
        combined["rows"] = []
    # Measured on the COMBINED dict as it will actually be written, and on the
    # shard sizes the writers reported -- one number per KEY, because a key is
    # the unit the store refuses.
    _warn_if_layer2_keys_near_ceiling(combined, key_sizes, rows=len(rows), cards=len(cards))
    try:
        write_json_file(_layer2_shortlist_path(normalized_date), combined)
    except Exception:
        # THE SHARDS ARE ALREADY ON DISK AND THE INDEX IS NOT. Say so here, at
        # the point it becomes true -- the caller only reports that a write
        # failed, which reads like "the board is stale" and is not what
        # happened on 2026-08-31. `_merge_layer2_shards` now serves the shards
        # rather than truncating to the stale total, so this is a DEGRADED
        # state (current rows, stale sidecar counters), not a corrupt one.
        if history:
            # Nothing points at this generation, so the board is the previous
            # build, whole -- STALE, not mixed. Drop the orphaned keys.
            print(
                f"[intelligence_state] LAYER2_INDEX_WRITE_FAILED date={normalized_date}"
                f" generation={generation} -- the previous build is still served whole;"
                " dropping this build's unreferenced shards.",
                flush=True,
            )
            _delete_layer2_shard_generation(normalized_date, history[0])
        elif shards:
            print(
                f"[intelligence_state] LAYER2_INDEX_BEHIND_SHARDS date={normalized_date}"
                f" shards={sorted(shards)} shard_row_total={len(rows)}"
                " -- the shard set advanced and the combined write did NOT."
                " The merge will serve the shards and log LAYER2_SHARD_INDEX_STALE.",
                flush=True,
            )
        raise
    if history and isinstance(previous_index, Mapping):
        keep = {entry.get("generation") for entry in history}
        for entry in previous_index.get("shard_generation_history") or []:
            if isinstance(entry, Mapping) and entry.get("generation") not in keep:
                _delete_layer2_shard_generation(normalized_date, entry)
    if shards and keeps_rows:
        _shadow_verify_layer2_shards(normalized_date, combined, rows)
    return payload


def _layer2_shard_generations_enabled() -> bool:
    """Build-scoped shard keys (lane `layer2-shard-generations`). Default ON.

    `SYNDICATE_LAYER2_SHARD_GENERATIONS=0` is the kill switch: the writer goes back
    to the in-place keys, and every reader still reads both layouts (the index says
    which). Turning it off leaves the last generation's keys in the store until it
    is turned back on; that is the cost of a rollback that cannot empty the board.
    """
    raw = str(os.environ.get("SYNDICATE_LAYER2_SHARD_GENERATIONS") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _delete_layer2_shard_generation(selected_date: str, entry: Mapping[str, Any]) -> None:
    """Delete one generation's row and card shards. Never raises.

    `generation: None` is the legacy in-place layout. A failed delete leaves a key
    behind, which costs store space and nothing else -- no index points at it.
    """
    from syndicate.features.shared import refresh_state_store as _store

    gen = entry.get("generation") or None
    deleted = 0
    for sport in entry.get("shards") or []:
        try:
            _store.delete_text_file(
                _layer2_shortlist_shard_path(selected_date, sport, generation=gen)
                if gen else _layer2_shortlist_shard_path(selected_date, sport)
            )
            deleted += 1
        except Exception:  # noqa: BLE001
            pass
    for sport in entry.get("card_shards") or []:
        try:
            _store.delete_text_file(
                _layer2_shortlist_cards_shard_path(selected_date, sport, generation=gen)
                if gen else _layer2_shortlist_cards_shard_path(selected_date, sport)
            )
            deleted += 1
        except Exception:  # noqa: BLE001
            pass
    print(
        f"[intelligence_state] LAYER2_SHARD_GENERATION_DROPPED date={selected_date}"
        f" generation={gen or 'legacy'} keys={deleted}",
        flush=True,
    )


def _row_identity(row: Any) -> tuple:
    """A cheap per-row fingerprint for the shadow compare.

    DELIBERATELY NOT `json.dumps(row)`. The board is ~5MB and this worker runs
    at 95%+ of its container memory; serialising every row twice to prove an
    ordering property would risk the OOM it is meant to protect against. These
    five fields identify a row uniquely enough to catch what can actually go
    wrong here -- a row in the WRONG PLACE, or MISSING -- which is exactly what
    a position-based merge can get wrong.

    STATED LIMIT: this cannot catch a row whose CONTENT changed while its key
    stayed the same. That is not a failure mode of the merge -- shards store the
    same row objects the combined key holds -- so it is out of scope rather than
    overlooked.
    """
    if not isinstance(row, Mapping):
        return ("_",)
    return (
        str(row.get("sport") or ""),
        str(row.get("event_id") or ""),
        str(row.get("market") or ""),
        str(row.get("side") or ""),
        str(row.get("line") or ""),
    )


def _shadow_verify_layer2_shards(
    selected_date: str, combined: Mapping[str, Any], rows: list[Any]
) -> None:
    """Merge the shards back and prove they reproduce the board EXACTLY.

    WHY THIS RUNS BEFORE THE CUTOVER RATHER THAN AFTER. `read_layer2_shortlist`
    only merges when the combined key arrives empty, so until the flag flips the
    merge path is never exercised on real data -- its only evidence is a unit
    test against an in-memory store. Flipping and watching would mean finding out
    in production, on the main page, with a mis-ordered or short board as the
    symptom. This does the same reconstruction against the SAME rows that were
    just written and compares, changing nothing.

    Reports the FIRST divergence with its index, not a count. "1,180 rows and
    933 matched" says a number; "index 412 is soccer where mlb was expected"
    says which shard to look at.

    Never raises. A verifier that can break the write it verifies is the defect
    it is checking for, one layer out.
    """
    if str(os.environ.get("SYNDICATE_LAYER2_SHARD_SHADOW") or "").strip().lower() in {"0", "false", "no", "off"}:
        return
    try:
        probe = dict(combined)
        probe["rows"] = []
        merged = _merge_layer2_shards(selected_date, probe, list(shards_of(combined)))
        got = merged.get("rows") or []
        if len(got) != len(rows):
            print(
                f"[intelligence_state] LAYER2_SHARD_SHADOW MISMATCH date={selected_date}"
                f" merged={len(got)} expected={len(rows)}"
                f" missing_shards={merged.get('shards_missing')}"
                " -- DO NOT set SYNDICATE_LAYER2_COMBINED_ROWS=0",
                flush=True,
            )
            return
        for index, (a, b) in enumerate(zip(got, rows)):
            if _row_identity(a) != _row_identity(b):
                print(
                    f"[intelligence_state] LAYER2_SHARD_SHADOW MISMATCH date={selected_date}"
                    f" first_divergence_at={index} merged={_row_identity(a)}"
                    f" expected={_row_identity(b)}"
                    " -- DO NOT set SYNDICATE_LAYER2_COMBINED_ROWS=0",
                    flush=True,
                )
                return
        print(
            f"[intelligence_state] LAYER2_SHARD_SHADOW OK date={selected_date}"
            f" rows={len(got)} shards={merged.get('shards_loaded')}"
            " -- the merge reproduces the board exactly",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[intelligence_state] LAYER2_SHARD_SHADOW_FAILED {exc!r}", flush=True)


def shards_of(payload: Mapping[str, Any]) -> list[str]:
    """The sports a combined payload advertises, or `[]`."""
    value = payload.get("shards")
    return [str(x) for x in value] if isinstance(value, list) else []


def _write_layer2_shards(
    selected_date: str, payload: Mapping[str, Any], rows: list[Any],
    sizes: dict[str, int] | None = None, generation: str | None = None,
) -> list[str]:
    """One key per sport. Returns the sports actually written.

    NEVER RAISES, and returns `[]` on any failure. A shard write that throws
    would take down the COMBINED write beside it, which is the artifact
    everything currently reads -- turning an optimisation into an outage. The
    caller only advertises `shards` when this returns a non-empty list, so a
    partial failure degrades to exactly today's behaviour.
    """
    if not rows:
        return []
    try:
        from syndicate.features.shared.refresh_state_store import _keyvalue_max_bytes

        ceiling = int(_keyvalue_max_bytes()) or 0
    except Exception:  # noqa: BLE001
        ceiling = 0
    written: list[str] = []
    try:
        buckets = _shard_rows_by_sport(rows)
        for sport, bucket in sorted(buckets.items()):
            shard = {
                "selected_date": str(payload.get("selected_date") or selected_date),
                "written_at": payload.get("written_at"),
                "sport": sport,
                "rows": bucket["rows"],
                # The GLOBAL index of each row, so the merge restores the
                # board's ranking exactly instead of re-deriving it.
                "positions": bucket["positions"],
            }
            if ceiling:
                # PER-SHARD TRIM, so one enormous sport cannot cost another its
                # rows. Rows and positions are trimmed TOGETHER -- dropping one
                # without the other would silently misplace every row after it.
                #
                # The size is hoisted into a variable rather than recomputed in
                # the `while` header. Identical number of `json.dumps` calls,
                # but the final one is now REPORTABLE -- which is what lets the
                # size warning measure keys that are actually written instead of
                # a payload that has not been written as one key since sharding.
                measured = len(json.dumps(shard, default=str))
                while measured > int(ceiling * 0.95) and shard["rows"]:
                    shard["rows"] = shard["rows"][:-1]
                    shard["positions"] = shard["positions"][:-1]
                    measured = len(json.dumps(shard, default=str))
                if sizes is not None:
                    sizes[f"rows:{sport}"] = measured
                if not shard["rows"]:
                    print(
                        f"[intelligence_state] LAYER2_SHARD_EMPTIED sport={sport}"
                        f" -- a single sport did not fit {ceiling}; its rows are"
                        " NOT in the shard set",
                        flush=True,
                    )
                    continue
                dropped = len(bucket["rows"]) - len(shard["rows"])
                if dropped:
                    print(
                        f"[intelligence_state] LAYER2_SHARD_TRIMMED sport={sport}"
                        f" kept={len(shard['rows'])} dropped={dropped}",
                        flush=True,
                    )
            if generation:
                shard["generation"] = generation
            write_json_file(
                _layer2_shortlist_shard_path(selected_date, sport, generation=generation)
                if generation else _layer2_shortlist_shard_path(selected_date, sport),
                shard,
            )
            written.append(sport)
    except Exception as exc:  # noqa: BLE001
        print(
            f"[intelligence_state] LAYER2_SHARD_WRITE_FAILED {exc!r}"
            " -- falling back to the combined key alone",
            flush=True,
        )
        if generation and written:
            # No index will name this generation; drop what it wrote.
            _delete_layer2_shard_generation(selected_date, {"generation": generation, "shards": written})
        return []
    print(
        f"[intelligence_state] LAYER2_SHARDS_WRITTEN sports={written}"
        f" rows={len(rows)} combined_keeps_rows={_layer2_combined_keeps_rows()}",
        flush=True,
    )
    return written


def _write_layer2_card_shards(
    selected_date: str, payload: Mapping[str, Any], cards: list[Any],
    sizes: dict[str, int] | None = None, generation: str | None = None,
) -> list[str]:
    """One CARDS key per sport. Returns the sports actually written.

    NEVER RAISES, and returns `[]` on any failure -- the same contract as
    `_write_layer2_shards`, for the same reason: the caller only drops `cards`
    from the combined key when this returns a non-empty list, so a partial
    failure degrades to exactly today's behaviour rather than to a board with no
    cards.
    """
    if not cards:
        return []
    try:
        from syndicate.features.shared.refresh_state_store import _keyvalue_max_bytes

        ceiling = int(_keyvalue_max_bytes()) or 0
    except Exception:  # noqa: BLE001
        ceiling = 0
    written: list[str] = []
    try:
        buckets = _shard_rows_by_sport(cards)
        for sport, bucket in sorted(buckets.items()):
            shard = {
                "selected_date": str(payload.get("selected_date") or selected_date),
                "written_at": payload.get("written_at"),
                "sport": sport,
                "cards": bucket["rows"],
                "positions": bucket["positions"],
            }
            if ceiling:
                measured = len(json.dumps(shard, default=str))
                while measured > int(ceiling * 0.95) and shard["cards"]:
                    shard["cards"] = shard["cards"][:-1]
                    shard["positions"] = shard["positions"][:-1]
                    measured = len(json.dumps(shard, default=str))
                if sizes is not None:
                    sizes[f"cards:{sport}"] = measured
                if not shard["cards"]:
                    print(
                        f"[intelligence_state] LAYER2_CARD_SHARD_EMPTIED sport={sport}"
                        f" -- a single sport's cards did not fit {ceiling}",
                        flush=True,
                    )
                    continue
                dropped = len(bucket["rows"]) - len(shard["cards"])
                if dropped:
                    print(
                        f"[intelligence_state] LAYER2_CARD_SHARD_TRIMMED sport={sport}"
                        f" kept={len(shard['cards'])} dropped={dropped}",
                        flush=True,
                    )
            if generation:
                shard["generation"] = generation
            write_json_file(
                _layer2_shortlist_cards_shard_path(selected_date, sport, generation=generation)
                if generation else _layer2_shortlist_cards_shard_path(selected_date, sport),
                shard,
            )
            written.append(sport)
    except Exception as exc:  # noqa: BLE001
        print(
            f"[intelligence_state] LAYER2_CARD_SHARD_WRITE_FAILED {exc!r}"
            " -- falling back to cards on the combined key",
            flush=True,
        )
        if generation and written:
            _delete_layer2_shard_generation(selected_date, {"generation": generation, "card_shards": written})
        return []
    print(
        f"[intelligence_state] LAYER2_CARD_SHARDS_WRITTEN sports={written}"
        f" cards={len(cards)} combined_keeps_cards={_layer2_combined_keeps_cards()}",
        flush=True,
    )
    return written


def _hydrate_layer2_cards(selected_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Put `cards` back on a payload whose combined key no longer carries them.

    PRECEDENCE MATCHES THE ROWS: cards already on the combined key WIN, so a new
    reader against an old writer is unaffected and an old reader against a new
    writer still finds cards inline until the flag is flipped.

    Sizing follows the same rule the rows merge learned the hard way on
    2026-08-31: the slot count comes from the SHARDS, never from a total on the
    combined key that a refused write may have frozen. `card_total` is used only
    when it is LARGER, so a missing shard still leaves its hole.
    """
    shards = payload.get("card_shards")
    if payload.get("cards") or not isinstance(shards, list) or not shards:
        return payload

    index_total = payload.get("card_total")
    index_total = int(index_total) if isinstance(index_total, int) and index_total >= 0 else 0
    collected: list[tuple[list[Any], list[Any]]] = []
    loaded: list[str] = []
    missing: list[str] = []
    for sport in shards:
        name = str(sport or "").strip().lower()
        if not name:
            continue
        # The index names its generation; no generation = the legacy in-place keys.
        _gen = payload.get("shard_generation") or None
        shard = read_json_file(
            _layer2_shortlist_cards_shard_path(selected_date, name, generation=_gen)
            if _gen else _layer2_shortlist_cards_shard_path(selected_date, name)
        )
        if not isinstance(shard, dict) or not isinstance(shard.get("cards"), list):
            missing.append(name)
            continue
        items = shard.get("cards") or []
        positions = shard.get("positions")
        if not isinstance(positions, list) or len(positions) != len(items):
            missing.append(name)
            continue
        collected.append((items, positions))
        loaded.append(name)

    high = max(
        (int(p) for _items, positions in collected for p in positions
         if isinstance(p, int) and not isinstance(p, bool) and p >= 0),
        default=-1,
    )
    total = max(index_total, high + 1)
    slots: list[Any] = [None] * total
    overflow = 0
    for items, positions in collected:
        for card, position in zip(items, positions):
            if isinstance(position, int) and not isinstance(position, bool) and 0 <= position < total:
                slots[position] = card
            else:
                overflow += 1
    merged = [card for card in slots if card is not None]

    if missing or overflow or len(merged) != total:
        print(
            f"[intelligence_state] LAYER2_CARD_SHARD_MERGE date={selected_date}"
            f" loaded={loaded} missing={missing} cards={len(merged)}/{total}"
            f" unplaceable={overflow}",
            flush=True,
        )
    out = dict(payload)
    out["cards"] = merged
    out["cards_from_shards"] = True
    out["card_shards_loaded"] = loaded
    out["card_shards_missing"] = missing
    return out


def _shed_rows_to_fit_keyvalue(payload: dict[str, Any]) -> dict[str, Any]:
    """Drop the lowest-ranked rows until the payload fits. `#525`.

    WHAT THIS REPLACES, and why it is not merely nicer. Above
    `_keyvalue_max_bytes` (8 MB) `write_json_file` raises
    `KeyValuePayloadTooLarge`, and BOTH call sites of `write_layer2_shortlist`
    catch it and return (`intelligence_state.py:3609`, `:4970`). So the worker
    keeps running, keeps rebuilding, keeps failing to persist -- and the board
    serves its LAST SUCCESSFUL shortlist indefinitely, growing staler every
    cycle, with one log line as the only symptom.

    That is the worst available failure for this system. A crash restarts; a
    refusal that is caught does not. And it presents as "the board is stale",
    which is the same symptom as a dozen unrelated causes -- the shape that cost
    this repo weeks before.

    A SMALLER BOARD IS ALWAYS BETTER THAN A FROZEN ONE. The rows are already
    ranked, so shedding from the tail costs the least valuable rows first and
    keeps the board fresh and honest. `#525`'s total budget should mean this
    never fires; it exists because "should" is not a guarantee and the calendar
    is not under our control.

    NEVER SILENT. What was dropped is stamped onto the payload, so a reader and
    the API see a shed board as a shed board rather than as a thin slate.

    Never raises: if anything here fails, hand back the original payload and let
    the store's own refusal stand -- degrading the degradation path into a hard
    failure would be strictly worse than the bug it fixes.
    """
    try:
        from syndicate.features.shared.refresh_state_store import _keyvalue_max_bytes

        ceiling = int(_keyvalue_max_bytes())
        rows = payload.get("rows")
        if not isinstance(rows, list) or not rows:
            return payload
        size = len(json.dumps(payload, default=str))
        if size < ceiling:
            return payload

        original = len(rows)
        # Headroom, not the exact ceiling: the store measures its own encoding
        # and a payload that fits by ten bytes here is a payload that fails
        # there. 5% buys the difference without costing a meaningful number of
        # rows at this size.
        target = int(ceiling * 0.95)
        # Everything except the rows. Measured once rather than re-serialised
        # per step: `cards`, `openings` and the coverage payloads are a large
        # fixed cost and re-encoding them inside a loop is how a rescue path
        # becomes the reason the tick times out.
        without = dict(payload)
        without["rows"] = []
        base = len(json.dumps(without, default=str))
        per_row = max(1, (size - base) // max(1, original))
        keep = max(0, (target - base) // per_row)

        # `base >= target`, NOT `keep >= original`. The first cut used the latter
        # and a test caught it immediately: with a 5,035-byte fixed cost against
        # a 950-byte target, `keep` computes to 0, `0 >= 1` is False, and the
        # rescue path shed the board to ZERO ROWS -- turning "frozen but
        # populated" into "fresh and empty", which is worse and is the exact
        # silently-empty failure this file guards against everywhere else.
        if base >= target or keep >= original:
            # The fixed cost alone is over the ceiling, so no number of rows
            # helps. Say that explicitly -- it needs a different fix (move
            # `cards`/`openings` to their own keys) and must not read as a
            # shed that did not work.
            print(
                f"[intelligence_state] SHORTLIST_SHED_IMPOSSIBLE size_bytes={size} "
                f"ceiling={ceiling} non_row_bytes={base} rows={original} "
                f"-- the payload is over the ceiling WITHOUT any rows; shedding cannot help",
                flush=True,
            )
            return payload

        payload = dict(payload)
        payload["rows"] = rows[:keep]
        payload["rows_shed_for_keyvalue"] = {
            "dropped": original - keep,
            "kept": keep,
            "original": original,
            "measured_bytes": size,
            "ceiling_bytes": ceiling,
            "target_bytes": target,
            "bytes_per_row": per_row,
        }
        print(
            f"[intelligence_state] SHORTLIST_SHED_TO_FIT original={original} kept={keep} "
            f"dropped={original - keep} size_bytes={size} ceiling={ceiling} "
            f"bytes_per_row={per_row} -- a smaller board beats a frozen one",
            flush=True,
        )
        return payload
    except Exception as exc:  # noqa: BLE001 - see the docstring's last paragraph
        print(
            f"[intelligence_state] SHORTLIST_SHED_FAILED error={type(exc).__name__}: {exc}",
            flush=True,
        )
        return payload


# WARN AT 75% OF ONE KEY'S CEILING, not 50%.
#
# RAISED 0.5 -> 0.75 `[user decision, 2026-09-01]`, together with the per-sport
# cap going 1000 -> 2000. Measured against REAL production rows, a full
# three-sport slate at 2000/sport puts every shard at ~55% of the ceiling:
#
#     per_sport=2000   worst key cards:soccer 4,629,408 B = 55.2%
#     combined                                       220 B =  0.0%
#
# At the old 50% threshold that is a warning on EVERY BUILD, permanently, on a
# board that is completely healthy. **That is the exact failure this instrument
# was just rebuilt to remove** -- its predecessor cried `pct=122.5` on a healthy
# board until nobody could read it as signal. A guard that always fires has the
# same information content as one that never does.
#
# 75% still leaves real room to act: the per-shard trim starts discarding rows at
# 95%, so a key crossing 75% has ~20 points of headroom, and at ~2,320 bytes/row
# that is roughly 700 more rows in that sport before anything is dropped.
_LAYER2_KEY_WARN_FRACTION = 0.75


def _warn_if_layer2_keys_near_ceiling(
    combined: Mapping[str, Any],
    shard_sizes: Mapping[str, int],
    rows: int,
    cards: int,
) -> None:
    """Warn on the size of each key ACTUALLY WRITTEN, and name the right lever.

    REPLACES `_warn_if_shortlist_near_keyvalue_ceiling`, which measured the
    whole payload -- rows, cards and all -- as though it were one key. That was
    true when it was written and stopped being true when the board was sharded,
    and the stale version was actively misleading in BOTH directions:

        healthy board 2026-08-31 18:54Z   pct=93.3   rows=1600   ALARM, nothing wrong
        the build that broke it 18:25Z    pct=237.9  rows=4552   right, for the wrong key

    Its advice was also backwards after the cards split: at `pct=93.3` it said
    "lower SYNDICATE_LAYER2_ROWS_PER_SPORT" while the actual combined key was
    a few hundred KB and the cap was not the constraint.

    THE RULE THIS ENCODES: a size instrument must measure the unit the store
    refuses -- one KEY -- not the object the code happens to hold. The store
    raises per key; there is no ceiling on "the payload".

    Never raises: an instrument that can break the write it measures is worse
    than no instrument.
    """
    try:
        from syndicate.features.shared.refresh_state_store import _keyvalue_max_bytes

        ceiling = int(_keyvalue_max_bytes())
        if not ceiling:
            return
        combined_bytes = len(json.dumps(combined, default=str))
    except Exception:  # noqa: BLE001
        return

    keys = dict(shard_sizes or {})
    keys["combined"] = combined_bytes
    over = {k: v for k, v in keys.items() if v > int(ceiling * _LAYER2_KEY_WARN_FRACTION)}
    if not over:
        return

    worst_key = max(over, key=lambda k: over[k])
    worst = over[worst_key]
    # THE LEVER DEPENDS ON WHICH KEY IS BIG, which is the whole point of
    # measuring them separately. Naming the wrong knob is how the previous
    # version sent a reader toward lowering a cap that was not binding.
    if worst_key == "combined":
        if combined.get("cards"):
            lever = "set SYNDICATE_LAYER2_CARDS_INLINE=0 -- the combined key still carries cards"
        elif combined.get("rows"):
            lever = "set SYNDICATE_LAYER2_COMBINED_ROWS=0 -- the combined key still carries rows"
        else:
            lever = (
                "the combined key is large WITHOUT rows or cards -- some other field scales;"
                " find it before lowering any cap, a row cap will not shrink this"
            )
    else:
        kind, _, sport = worst_key.partition(":")
        lever = (
            f"lower SYNDICATE_LAYER2_ROWS_PER_SPORT -- {sport}'s {kind} shard is the"
            " biggest key, and a per-sport cap is what bounds it"
        )
    print(
        f"[intelligence_state] LAYER2_KEY_LARGE worst={worst_key} bytes={worst} "
        f"ceiling={ceiling} pct={round(100.0 * worst / ceiling, 1)} "
        f"rows={rows} cards={cards} per_sport_limit={combined.get('per_sport_limit')} "
        f"keys={{{', '.join(f'{k}={v}' for k, v in sorted(keys.items()))}}} "
        f"-- {lever}",
        flush=True,
    )

def read_layer2_shortlist(selected_date: str | None) -> dict[str, Any] | None:
    """The combined key, with per-sport shards merged back in when it has none.

    ORDER OF PRECEDENCE IS DELIBERATE: rows on the combined key WIN. While the
    writer still fills it (the default), this function behaves exactly as it did
    before and the shards are dead weight being proven. Only when the combined
    key arrives empty -- which one env flag causes -- does the merge run.

    That ordering is what makes the two deploys safe in either sequence: a new
    reader against an old writer reads rows and ignores shards; an old reader
    against a new writer still reads rows, because the writer keeps filling them
    until somebody flips the flag.
    """
    normalized_date = str(selected_date or "").strip()
    if not normalized_date:
        return None
    payload = read_json_file(_layer2_shortlist_path(normalized_date))
    if not isinstance(payload, dict):
        return None
    # BEFORE the rows early-return, not after. `cards` and `rows` are split
    # independently, so a payload can carry rows inline while its cards live in
    # shards. Hydrating only on the shard path would leave `cards` empty on
    # exactly the configuration that is live today (rows sharded, cards inline
    # -> flipped later), and `cards_present` would read 0 with nothing raised.
    payload = _hydrate_layer2_cards(normalized_date, payload)
    if payload.get("rows"):
        return payload
    shards = payload.get("shards")
    if not isinstance(shards, list) or not shards:
        return payload
    return _merge_layer2_shards(normalized_date, payload, shards)


def _merge_layer2_shards(
    selected_date: str, payload: dict[str, Any], shards: list[Any]
) -> dict[str, Any]:
    """Rebuild the ranked row list from per-sport shards.

    BY POSITION, NOT BY CONCATENATION. Each shard carries the GLOBAL index of
    every row it holds, so the board's ranking is restored exactly. Appending
    shard after shard would order the board "all of one sport, then all of the
    next" -- which looks populated, reads plausibly, and is wrong in the one
    way this board must never be wrong.

    A MISSING OR UNREADABLE SHARD COSTS ITS OWN ROWS AND NOTHING ELSE. Its
    positions simply stay empty and are compacted out, so the remaining rows
    keep their relative order. The shortfall is REPORTED rather than inferred
    from a count, because "this sport is quiet today" and "this sport's key did
    not load" are different facts.
    """
    index_total = payload.get("shard_row_total")
    index_total = int(index_total) if isinstance(index_total, int) and index_total >= 0 else 0
    index_stamp = payload.get("written_at")

    # READ EVERY SHARD BEFORE SIZING THE BOARD. The slot count used to come
    # from `shard_row_total` alone -- a field on the COMBINED key, which is a
    # SEPARATE write, and one that can refuse after the shards have landed.
    #
    # MEASURED 2026-08-31; it corrupted production for ~29 minutes.
    # `_write_layer2_shards` runs BEFORE `write_json_file(combined)` and there
    # is no rollback. At `per_sport=3000` the shards advanced to a 4,552-row
    # board and the combined write refused (9,648,192 > 8,388,608), leaving the
    # index frozen at `shard_row_total=1635`. Every position at or above 1635
    # then failed `position < total` and was counted as `overflow`: 2,917 rows
    # discarded, INCLUDING EVERY NCAAF ROW, on a board that reported itself
    # healthy. It repeated every cycle and did not self-heal, because each
    # rebuild re-wrote the shards and the combined write refused again.
    #
    # A refused write must leave the board STALE, never WRONG. The shards are
    # the newer and complete copy, so they -- not the index that failed to keep
    # up with them -- decide how many slots exist.
    collected: list[tuple[str, list[Any], list[Any], Any]] = []
    loaded: list[str] = []
    missing: list[str] = []
    for sport in shards:
        name = str(sport or "").strip().lower()
        if not name:
            continue
        # Lane `layer2-shard-generations`: read the generation THIS index names,
        # never "whatever the per-sport key holds now". No generation = legacy.
        _gen = payload.get("shard_generation") or None
        shard = read_json_file(
            _layer2_shortlist_shard_path(selected_date, name, generation=_gen)
            if _gen else _layer2_shortlist_shard_path(selected_date, name)
        )
        if not isinstance(shard, dict) or not isinstance(shard.get("rows"), list):
            missing.append(name)
            continue
        rows = shard.get("rows") or []
        positions = shard.get("positions")
        if not isinstance(positions, list) or len(positions) != len(rows):
            # A shard we cannot place is not a shard we guess at.
            missing.append(name)
            continue
        collected.append((name, rows, positions, shard.get("written_at")))
        loaded.append(name)

    # The highest global position any shard actually claims. `index_total` still
    # wins when it is LARGER: a missing shard leaves a real hole, and shrinking
    # the declared size to hide it would be the same silent-truncation bug in
    # the other direction. `isinstance(p, bool)` is excluded because bool is an
    # int in Python and `True` would place a row at index 1.
    shard_high = max(
        (int(p) for _, _, positions, _ in collected for p in positions
         if isinstance(p, int) and not isinstance(p, bool) and p >= 0),
        default=-1,
    )
    total = max(index_total, shard_high + 1)
    index_is_stale = shard_high + 1 > index_total
    stale_stamps = sorted({
        str(stamp) for _, _, _, stamp in collected
        if stamp and index_stamp and str(stamp) != str(index_stamp)
    })

    slots: list[Any] = [None] * total
    overflow = 0
    for _name, rows, positions, _stamp in collected:
        for row, position in zip(rows, positions):
            if isinstance(position, int) and not isinstance(position, bool) and 0 <= position < total:
                slots[position] = row
            else:
                overflow += 1
    merged = [row for row in slots if row is not None]

    if index_is_stale or stale_stamps:
        # Its own line, and loud: this is the signature of a combined write that
        # refused after the shards landed. Nothing else produces it.
        print(
            f"[intelligence_state] LAYER2_SHARD_INDEX_STALE date={selected_date}"
            f" index_total={index_total} shard_total={shard_high + 1}"
            f" index_written_at={index_stamp!r} shard_written_at={stale_stamps}"
            " -- serving the SHARDS; the combined write did not keep up."
            " Rows are current; the sidecar counters on this payload are not.",
            flush=True,
        )
    if missing or overflow or len(merged) != total:
        print(
            f"[intelligence_state] LAYER2_SHARD_MERGE date={selected_date}"
            f" loaded={loaded} missing={missing} rows={len(merged)}/{total}"
            f" unplaceable={overflow}",
            flush=True,
        )
    out = dict(payload)
    out["rows"] = merged
    out["rows_from_shards"] = True
    out["shards_loaded"] = loaded
    out["shards_missing"] = missing
    out["shard_index_stale"] = bool(index_is_stale or stale_stamps)
    if stale_stamps:
        # Date the rows by the shards they came from. Leaving the index's older
        # `written_at` here is what made the corrupted board UNFALSIFIABLE: it
        # reported 18:02:05Z while serving 18:25 rows, so a watcher keyed on
        # `written_at` -- which is how this board is verified after every deploy
        # -- could not see that the rows had changed at all.
        out["written_at"] = stale_stamps[-1]
        out["index_written_at"] = index_stamp
    return out


def _game_chips_path(selected_date: str) -> Path:
    suffix = str(selected_date or "").strip().replace("-", "_") or _intelligence_state_daily_suffix()
    return reports_root() / "intelligence" / f"game_chips_{suffix}.json"


def write_game_chips(selected_date: str, chips: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Publish the live-scoreboard chips the WORKER built, for the WEB to read.

    `#545`. THE CHIP BUILD IS NOT LIGHT AND IT WAS RUNNING IN A REQUEST.
    `build_game_chips` fans out over every sport, and for soccer over every
    league, calling `build_cards_page_context` per league -- and `#545` widened
    that to two matchdays per league to cover the board's forward horizon, so it
    is now twenty card-context builds for soccer alone. The architecture rule is
    explicit that the web service reads precomputed artifacts and does not
    compute; a per-request fan-out of that size is exactly what it forbids, and
    the widening is what made it untenable rather than merely wrong.

    Same transport as the shortlist beside it (`write_json_file`, keyvalue
    backed) and for the same reason: refresh-worker writes, web reads, and
    Render gives each service its own disk so a file cannot be shared.

    Small enough not to need the shortlist's shedding guard -- 210 soccer chips
    measured at ~90 KB against an 8 MB ceiling -- but the count is stamped so a
    reader can tell a thin build from a stale one WITHOUT having to diff two
    payloads.
    """
    normalized_date = str(selected_date or "").strip()
    if not normalized_date:
        return None
    payload = {
        "selected_date": normalized_date,
        "written_at": _utc_now(),
        "chips": list(chips or []),
        "chip_count": len(chips or []),
    }
    write_json_file(_game_chips_path(normalized_date), payload)
    if game_chips_disk_archive_enabled():
        try:
            write_json_file(_game_chips_archive_path(normalized_date), payload)
        except Exception as exc:  # noqa: BLE001 -- the archive must never cost the live publish
            print(f"GAME_CHIPS_ARCHIVE_WRITE_FAILED date={normalized_date} error={exc!r}", flush=True)
    return payload


GAME_CHIPS_DISK_ARCHIVE_ENV = "SYNDICATE_GAME_CHIPS_DISK_ARCHIVE"


def game_chips_disk_archive_enabled() -> bool:
    """Absent = on. `off`: no archive write and no archive read (the old behaviour exactly)."""
    return str(os.environ.get(GAME_CHIPS_DISK_ARCHIVE_ENV) or "").strip().lower() not in {"off", "0", "false", "no"}


def _game_chips_archive_path(selected_date: str) -> Path:
    """Disk copy of `_game_chips_path` (`refresh_state_store._KEYVALUE_EXCLUDED_PATH_MARKERS`): no 10-day TTL."""
    suffix = str(selected_date or "").strip().replace("-", "_")
    return reports_root() / "intelligence" / "game_chips_archive" / f"game_chips_{suffix}.json"


def read_game_chips(selected_date: str | None) -> dict[str, Any] | None:
    """The published chips for a date: the keyvalue copy, else (once its 10-day TTL has dropped it) the disk
    archive. The keyvalue copy always wins while it exists, so a recent date reads exactly what it did before."""
    normalized_date = str(selected_date or "").strip()
    if not normalized_date:
        return None
    payload = read_json_file(_game_chips_path(normalized_date))
    if isinstance(payload, dict):
        return payload
    if not game_chips_disk_archive_enabled():
        return None
    try:
        archived = read_json_file(_game_chips_archive_path(normalized_date))
    except Exception:  # noqa: BLE001
        return None
    return archived if isinstance(archived, dict) else None


def write_intelligence_board_state(state: dict[str, Any]) -> dict[str, Any] | None:
    normalized = dict(state or {})
    selected_date = str(normalized.get("selected_date") or "").strip()
    if not selected_date:
        return None
    write_json_file(_intelligence_board_state_path(selected_date), normalized)
    write_json_file(
        _intelligence_board_state_latest_pointer_path(),
        {"selected_date": selected_date, "updated_at": _utc_now()},
    )
    return normalized


def read_intelligence_board_state(selected_date: str | None) -> dict[str, Any] | None:
    normalized_date = str(selected_date or "").strip()
    if not normalized_date:
        return None
    payload = read_json_file(_intelligence_board_state_path(normalized_date))
    return payload if isinstance(payload, dict) else None


def _canonical_board_state_ledger_fingerprint_path() -> Path:
    return reports_root() / "intelligence" / "canonical_board_state_ledger_fingerprints.json"


def _canonical_board_state_last_recorded_fingerprint(selected_date: str) -> str | None:
    payload = read_json_file(_canonical_board_state_ledger_fingerprint_path())
    if not isinstance(payload, dict):
        return None
    value = str(payload.get(selected_date) or "").strip()
    return value or None


def _record_canonical_board_state_ledger_fingerprint(selected_date: str, fingerprint: str) -> None:
    payload = read_json_file(_canonical_board_state_ledger_fingerprint_path())
    stored = dict(payload) if isinstance(payload, dict) else {}
    stored[selected_date] = fingerprint
    write_json_file(_canonical_board_state_ledger_fingerprint_path(), stored)


def _count_nonblank_lines(path: Path) -> int:
    """Non-blank lines in `path`, read one line at a time (constant memory)."""
    with open(path, encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def _pool_from_layer2_shortlist(candidate_pool: Mapping[str, Any], selected_date: str) -> dict[str, Any]:
    """The candidate pool with its candidates replaced by the date's Layer 2 cards.

    Used only when the legacy pool is retired. Without it the per-date state
    would carry 0 candidates, which (a) `write_latest_intelligence_state`'s
    empty-over-good guard refuses for up to 30 min, freezing the state, and
    (b) triggers the rollover probe -- a whole second build for tomorrow --
    on every dateless cycle. Cards are kept for games on `selected_date`
    (US Eastern), the same today-only rule the legacy state had (`#353`).
    """
    pool = dict(candidate_pool or {})
    try:
        from syndicate.features.shared.layer2_ledger import eastern_game_date

        shortlist = read_layer2_shortlist(selected_date) or {}
        cards = [
            dict(card)
            for card in (shortlist.get("cards") or [])
            if isinstance(card, Mapping) and eastern_game_date(card) == selected_date
        ]
    except Exception as exc:
        print(f"[intelligence_state] LAYER2_POOL_READ_FAILED date={selected_date} error={type(exc).__name__}: {exc}", flush=True)
        cards = []
    pool["candidates"] = cards
    pool["candidate_count"] = len(cards)
    pool["pick_list_source"] = "layer2_shortlist"
    print(f"[intelligence_state] STATE_FROM_LAYER2 date={selected_date} cards={len(cards)}", flush=True)
    return pool


def maybe_record_layer2_board_to_evaluation_ledger(selected_date: str) -> dict[str, Any] | None:
    """Record the Layer 2 shortlist's picks for `selected_date` (first sightings only).

    Off unless `SYNDICATE_LEDGER_RECORD_LAYER2` is truthy -- see
    `syndicate/features/shared/layer2_ledger.py` for why each card is reshaped
    (MLB StatsAPI pk, same-date only, one record per pick per date). Never
    raises: a failure here must not cost the legacy recording below it.
    """
    try:
        from syndicate.features.shared import layer2_ledger

        if not layer2_ledger.recording_enabled():
            return None
        shortlist = read_layer2_shortlist(selected_date) or {}
        cards = [card for card in (shortlist.get("cards") or []) if isinstance(card, Mapping)]
        mlb_index = None
        if any(str(card.get("sport") or "").lower() == "mlb" for card in cards):
            from syndicate.features.shared.bet_status_mlb import _schedule_index

            mlb_index = _schedule_index(selected_date)
        records, counts = layer2_ledger.first_sightings(
            cards, selected_date, reports_root=reports_root(), mlb_index=mlb_index
        )
        if records:
            from syndicate.features.shared.intelligence_evaluation import build_intelligence_evaluation_bundle

            build_intelligence_evaluation_bundle(
                query={
                    "question": "layer2 board state",
                    "selected_date": selected_date,
                    "sport": "all",
                    "query_type": "layer2_board_state",
                },
                response={"recommendations": records, "selected_date": selected_date},
                persist=True,
                include_history_analytics=False,
            )
            layer2_ledger.mark_recorded(records, selected_date, reports_root=reports_root())
        print(
            f"[intelligence_state] LAYER2_LEDGER_RECORDED date={selected_date} "
            + " ".join(f"{key}={value}" for key, value in counts.items()),
            flush=True,
        )
        return counts
    except Exception as exc:
        print(f"[intelligence_state] LAYER2_LEDGER_RECORD_FAILED date={selected_date} error={type(exc).__name__}: {exc}", flush=True)
        return None


def maybe_record_board_state_to_evaluation_ledger(state: dict[str, Any]) -> dict[str, Any] | None:
    """Persist a board-state response's current recommendations to the
    evaluation ledger, gated on source_fingerprint rather than called
    unconditionally on every rebuild.

    Shared by BOTH call sites that actually run in production: the
    canonical per-date board state (_build_intelligence_board_state,
    behind SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE, which uses the
    "ranked_all" key) and the legacy per-payload queue processed by
    _background_loop's main pending_keys drain (_compute_board_publication_response,
    which uses "recommendations"/"top_opportunities" instead) -- confirmed
    2026-08-03 that the legacy path is what actually runs in production
    right now (the canonical flag is off), and that NEITHER path called
    any evaluation-ledger function before this, despite the standalone
    run_intelligence_query in syndicate/features/intelligence.py (which
    does) never being called from anywhere reachable in production either.

    Both record_prediction and record_recommendation mint their ledger
    identity from a content hash of the full recommendation payload (incl.
    live odds/edge/probability), so calling them unconditionally on every
    board-state rebuild -- which happens far more often than the underlying
    source data actually changes -- would mint a fresh "new" pending row
    almost every cycle purely from ordinary price drift, not a real change
    in what was recommended. source_fingerprint only changes when the
    underlying manifest/odds-history signature actually changes, so gating
    on it here matches the old run_intelligence_query path's implicit
    behavior: that path only recorded on a genuine cache-miss recompute,
    never on a cached re-read of an unchanged response.
    """
    if not intelligence_ledger_recording_enabled():
        return None
    selected_date = str(state.get("selected_date") or "").strip()
    # ONE LIST (lane intelligence-evidence-coverage): the Layer 2 board's own
    # picks, recorded alongside the legacy pool for a comparison window. Its own
    # gate (first sighting per pick per date), because the shortlist changes
    # independently of the legacy `source_fingerprint` checked below.
    if selected_date:
        maybe_record_layer2_board_to_evaluation_ledger(selected_date)
    if not legacy_candidate_pool_enabled():
        # The state's picks ARE the Layer 2 shortlist now; recording them here
        # too would put every pick in the ledger twice under two identities.
        return None
    fingerprint = str(state.get("source_fingerprint") or "").strip()
    if not selected_date or not fingerprint:
        return None
    if _canonical_board_state_last_recorded_fingerprint(selected_date) == fingerprint:
        return None

    recommendations_source = state.get("ranked_all") or state.get("recommendations") or state.get("top_opportunities") or []
    recommendations = [item for item in recommendations_source if isinstance(item, Mapping)]
    try:
        from syndicate.features.shared.intelligence_evaluation import build_intelligence_evaluation_bundle

        bundle = build_intelligence_evaluation_bundle(
            query={
                "question": "canonical board state",
                "selected_date": selected_date,
                "sport": "all",
                "query_type": "board_state",
            },
            response={"recommendations": recommendations, "selected_date": selected_date},
            persist=True,
            # THIS CALLER DOES NOT READ THEM. Its purpose is the `persist=True`
            # side effect -- recording board state to the ledger. It then checks
            # `if not recommendations` and returns; `bundle["history"]` and
            # `bundle["performance_analytics"]` are never touched below.
            #
            # Named by stack dump 2026-08-17 03:48Z: this call chain WAS the
            # allocator, in two frames (`_latest_by_recommendation_id` over the
            # 830MB chunk stream, and `_aggregate_performance_rows`). It ran on
            # every board cycle at ~49.7s and ~1.3GB to produce `sample_size=0`
            # and `reliability_multiplier=1.0` for a result that is discarded.
            #
            # `persist` does NOT cover the analytics -- it flows only to
            # `record_prediction` and the recommendation/portfolio-event writers
            # -- so skipping them cannot change what reaches the ledger, which is
            # the whole point of this call.
            include_history_analytics=False,
        )
    except Exception as exc:
        print(f"[intelligence_state] BOARD_STATE_LEDGER_RECORD_FAILED selected_date={selected_date} error={type(exc).__name__}: {exc}", flush=True)
        return None

    # Only stamp the fingerprint when something was actually recorded. The
    # stamp is a "this (date, fingerprint) is handled" marker that the guard
    # at the top of this function uses to skip re-recording -- so stamping
    # after a zero-recommendation cycle would permanently suppress retry for
    # that fingerprint, turning a transient empty board into a silent, self-
    # concealing gap in the ledger. Leaving it unstamped costs one repeated
    # bundle build on the next cycle and lets the next non-empty board
    # recover on its own.
    if not recommendations:
        print(
            f"[intelligence_state] BOARD_STATE_LEDGER_SKIPPED_EMPTY selected_date={selected_date} "
            f"fingerprint={fingerprint[:12]} (not stamping -- will retry next cycle)",
            flush=True,
        )
        return bundle

    _record_canonical_board_state_ledger_fingerprint(selected_date, fingerprint)
    # `recommendation_count` below is the INPUT list length, not what landed.
    # That distinction cost real diagnosis time on 2026-08-04: the log showed
    # healthy non-zero counts every couple of minutes while settlement kept
    # reporting total_recommendation_records: 0, and the log was read as
    # proof that records were being written. It is not --
    # _append_evaluation_ledger_record early-returns on identity dedupe
    # BEFORE writing, silently, so a non-zero input count is compatible with
    # nothing being persisted at all. `landed` reads the chunk back off disk
    # so the two can never be conflated again.
    #
    # STREAMED, NOT read_text().splitlines(). That held the whole day's chunk
    # plus a list of its lines at once: +512 / +561 MB of anon for ~2 s at
    # 12,723 / 13,617 lines on 2026-09-21, growing with the chunk through the
    # slate, once per board cycle -- and refresh-worker was oomKilled inside
    # this window at 04:08:47Z 09-22 (deploys.md, lane refresh-worker-oom-0922).
    # A log count is not worth half a gigabyte.
    landed: int | str = "unknown"
    try:
        from syndicate.features.shared.intelligence_evaluation import DEFAULT_LEDGER_PATH
        from syndicate.features.shared.intelligence_evaluation import _ledger_chunk_path

        chunk_path = _ledger_chunk_path(DEFAULT_LEDGER_PATH, selected_date)
        if chunk_path.exists():
            landed = _count_nonblank_lines(chunk_path)
        else:
            landed = 0
    except Exception as exc:
        landed = f"error:{type(exc).__name__}"
    print(
        f"[intelligence_state] BOARD_STATE_LEDGER_RECORDED selected_date={selected_date} "
        f"recommendation_count={len(recommendations)} chunk_lines_on_disk={landed}",
        flush=True,
    )
    return bundle


def read_latest_intelligence_board_state() -> dict[str, Any] | None:
    pointer = read_json_file(_intelligence_board_state_latest_pointer_path())
    pointer_date = str(pointer.get("selected_date") or "").strip() if isinstance(pointer, dict) else ""
    if pointer_date:
        state = read_intelligence_board_state(pointer_date)
        if state is not None:
            return state
    # Pointer missing/stale (e.g. nothing has ever been written yet, or the
    # pointer file itself was lost) -- today's date is the only reasonable
    # guess left, matching every other "no explicit date" default in this
    # module (see central_today_iso() usage elsewhere).
    return read_intelligence_board_state(central_today_iso())


def slice_intelligence_board_state_for_request(
    state: dict[str, Any] | None,
    *,
    sport: str | None = "all",
    limit: int | None = None,
) -> dict[str, Any]:
    # Pure function: the canonical per-date state is always built unsliced
    # (every covered sport, full ranked_all) -- sport/limit narrowing for a
    # specific request happens only here, at read time, never before
    # persistence. Replaces the sport/limit-slicing logic that used to be
    # duplicated inline in _compute_response and
    # _compute_board_publication_response.
    normalized_state = dict(state or {})
    requested_sport = str(sport or "all").strip().lower() or "all"
    by_sport = dict(normalized_state.get("by_sport") or {})
    ranked_all = [item for item in (normalized_state.get("ranked_all") or []) if isinstance(item, Mapping)]
    sport_scoped = ranked_all if requested_sport == "all" else [item for item in by_sport.get(requested_sport, []) if isinstance(item, Mapping)]

    if limit is None:
        top_opportunities = list(sport_scoped)
    else:
        try:
            limit_value = int(limit)
        except Exception:
            limit_value = None
        if limit_value is None:
            top_opportunities = list(sport_scoped)
        else:
            opportunity_limit = max(limit_value, 1) if sport_scoped else max(limit_value, 0)
            top_opportunities = sport_scoped[:opportunity_limit]

    response = dict(normalized_state)
    # `#632`: ONE set of row objects, not two. These two keys carried
    # INDEPENDENT deep copies of the same rows -- `[dict(item) for item in
    # top_opportunities]` evaluated twice -- so every response and every cache
    # entry paid for the rows twice over.
    #
    # THE LISTS STAY DISTINCT (`list(rows)`), only the row dicts are shared:
    # list-level mutation on one key cannot then disturb the other, and a list of
    # N pointers costs ~8 bytes per row against a full dict per row.
    #
    # Safe because NOTHING mutates a response row in place. Checked by a scripted
    # search over `pipeline/` and `syndicate/` for loops over either key that
    # assign into the item: exactly one hit,
    # `syndicate/features/intelligence.py:11092`, and that is a LOCAL
    # `recommendations` inside `run_intelligence_query` -- upstream of this
    # function, mutating candidates before they are ever response rows. Every
    # other use of both keys is a whole-list reassignment.
    rows = [dict(item) for item in top_opportunities]
    response["top_opportunities"] = rows
    response["recommendations"] = list(rows)
    return response


def _intelligence_state_read_path(artifact_name: str, fallback_path: Path) -> Path:
    daily_paths = _intelligence_state_daily_paths()
    daily_candidates = _intelligence_state_daily_candidates().get(artifact_name, [])
    for path in [daily_paths.get(artifact_name), *daily_candidates, fallback_path]:
        if isinstance(path, Path) and path.exists() and path.is_file():
            return path
    return fallback_path


def _intelligence_state_history_entry(state: dict[str, Any]) -> dict[str, Any]:
    response = state.get("response") if isinstance(state.get("response"), dict) else {}
    top_opportunities = response.get("top_opportunities") if isinstance(response, dict) and isinstance(response.get("top_opportunities"), list) else state.get("top_opportunities")
    opportunity_names = [str(item.get("name") or item.get("selection") or item.get("pick") or "").strip() for item in top_opportunities or [] if isinstance(item, Mapping)]
    opportunity_names = [name for name in opportunity_names if name]
    return normalize_timestamped_payload({
        "updated_at": _utc_now(),
        "last_updated": str(state.get("last_updated") or response.get("last_updated") or "").strip() or None,
        "selected_date": str(state.get("selected_date") or response.get("selected_date") or response.get("date") or "").strip() or None,
        "candidate_count": _intelligence_state_candidate_count(state),
        "top_opportunity_names": opportunity_names,
        "board_contract_schema": str((response.get("board_contract") or state.get("board_contract") or {}).get("schema") or "").strip() or None if isinstance((response.get("board_contract") or state.get("board_contract") or {}), dict) else None,
    })


def _is_intelligence_state_payload_valid(state: dict[str, Any] | None) -> bool:
    current = dict(state or {})
    if not current:
        return False
    if any(key in current for key in ("top_opportunities", "by_sport", "analysis", "portfolio", "parlays")):
        return True
    if _board_contract_cards(current):
        return True
    nested_response = current.get("response") if isinstance(current.get("response"), dict) else None
    if isinstance(nested_response, dict) and any(key in nested_response for key in ("top_opportunities", "by_sport", "analysis", "portfolio", "parlays")):
        return True
    if _board_contract_cards(nested_response if isinstance(nested_response, dict) else None):
        return True
    return False


# Marker left in place of response.analysis when it is byte-identical to the
# top-level analysis, so _expand_persisted_state can restore it on read.
_ANALYSIS_ALIAS_MARKER = {"__alias_of__": "analysis"}


def _alias_marker(target: str) -> dict[str, str]:
    return {"__alias_of__": target}


# #43/#66. The same generalisation, applied to the candidate list rather than
# analysis. Production composition of a rejected 26,397,826-byte payload:
#
#   board_contract         3,592,276   (of which cards 3,591,228)
#   by_sport               3,527,200
#   top_opportunities      3,527,179
#   recommendations        3,527,179
#   top_live_opportunities 3,314,088
#
# i.e. the candidate list stored about five times over. Verified against a real
# persisted payload: top_live_opportunities is BYTE-IDENTICAL to
# recommendations, and every board_contract.cards row appears verbatim in
# recommendations with an identical field set. response.top_opportunities and
# response.top_live_opportunities duplicate their top-level twins the same way.
#
# top_opportunities and by_sport are NOT byte-identical (they were 88,057 and
# 88,076 against recommendations' 89,534 on the sample) so they are deliberately
# left alone -- the equality guard below would skip them anyway. A wrong board
# beats a small one.
_CANDIDATE_ALIAS_TOP_LEVEL = ("top_live_opportunities",)
_CANDIDATE_ALIAS_RESPONSE = ("top_opportunities", "top_live_opportunities", "recommendations")

_MEMBER_ALIAS_KEY = "__alias_members_of__"
_MEMBER_ALIAS_INDICES = "__indices__"


def _member_alias(target: str, indices: list[int]) -> dict[str, Any]:
    """A list whose every element is an element of `target`, stored as positions.

    The equality aliases above collapse a list that IS another list. `by_sport`
    is the other shape: each sport holds a SUBSET of `recommendations`, so it
    never matches byte-for-byte and the existing rules correctly skip it -- and
    it was the single largest thing left in the payload at 5,606,951 bytes of
    the 12.1MB that survived them (measured 2026-08-09 23:29:11Z).

    Positions rather than ids because `recommendations` is an ordered list the
    reader already holds in full, so an index is exact and needs no key to be
    stable. Falls back to storing the list verbatim the moment any element is
    not found -- a wrong board beats a small one, the same rule as everywhere
    else in this function.
    """
    return {_MEMBER_ALIAS_KEY: target, _MEMBER_ALIAS_INDICES: indices}


def _compact_member_lists(
    container: Mapping[str, Any], source_blobs: dict[str, int], *, min_bytes: int
) -> dict[str, Any]:
    """Replace each list-of-members with its index list, where every element matches."""
    out: dict[str, Any] = {}
    for key, value in container.items():
        if not isinstance(value, list) or not value:
            out[key] = value
            continue
        blob = json.dumps(value, sort_keys=True, default=str)
        if len(blob) < min_bytes:
            out[key] = value
            continue
        indices: list[int] = []
        for item in value:
            position = source_blobs.get(json.dumps(item, sort_keys=True, default=str))
            if position is None:
                indices = []
                break
            indices.append(position)
        out[key] = _member_alias("recommendations", indices) if indices else value
    return out


def _compact_member_lists_in_place(
    container: dict[str, Any], source_blobs: dict[str, int], keys: tuple[str, ...], *, min_bytes: int
) -> dict[str, Any]:
    """Member-alias BARE LISTS held directly on `container`.

    `_compact_member_lists` handles a dict-of-lists (`by_sport`). This handles
    the sibling shape -- a list sitting on the container itself, like
    `top_live_opportunities`. Same guards: only collapses when every element is
    found, and leaves anything below _ALIAS_MIN_BYTES alone.
    """
    wrapped = _compact_member_lists(
        {key: container[key] for key in keys if key in container},
        source_blobs,
        min_bytes=min_bytes,
    )
    if not wrapped:
        return container
    return {**container, **wrapped}


def _expand_member_lists(container: Mapping[str, Any], recommendations: Any) -> dict[str, Any]:
    """Inverse of `_compact_member_lists`. Tolerates un-aliased payloads."""
    source = recommendations if isinstance(recommendations, list) else []
    out: dict[str, Any] = {}
    for key, value in container.items():
        if isinstance(value, Mapping) and value.get(_MEMBER_ALIAS_KEY) == "recommendations":
            indices = value.get(_MEMBER_ALIAS_INDICES)
            if isinstance(indices, list) and all(isinstance(i, int) and 0 <= i < len(source) for i in indices):
                out[key] = [source[i] for i in indices]
                continue
            # Indices we cannot honour: hand back an empty list rather than the
            # marker, so a consumer sees "no rows" instead of a dict where it
            # expects a list. Should be unreachable -- both sides ship together.
            out[key] = []
            continue
        out[key] = value
    return out


def _alias_source_recommendations(state: Mapping[str, Any]) -> Any:
    """The candidate list every alias in this module resolves against.

    TWO PAYLOAD SHAPES REACH HERE AND ONLY ONE HAS A TOP-LEVEL
    `recommendations`:

      intelligence_state.json   {recommendations: [...], response: {...}, ...}
      board_snapshot.json       {response: {recommendations: [...]}, ...}
                                  ^ built by _intelligence_board_snapshot_payload,
                                    which nests the whole state under `response`
                                    and emits NO top-level recommendations

    Measured on production 2026-08-10 00:28:03Z: the board snapshot was
    23,217,383 bytes with `top_opportunities=4708684 recommendations=4708684
    board_contract=4708370 by_sport=4427991` -- every object still FULL SIZE.
    `state.get("recommendations")` was None, so `recommendations_blob` was the
    4-byte string "null", which is below _ALIAS_MIN_BYTES, so every alias in
    this function was skipped. Three separate compaction commits, all correct,
    all inert on this payload.

    The unit tests did not catch it because the fixtures were written with a
    top-level `recommendations` -- the shape the code wanted rather than the
    shape production emits.
    """
    top_level = state.get("recommendations")
    if isinstance(top_level, list) and top_level:
        return top_level
    response = state.get("response")
    if isinstance(response, Mapping):
        nested = response.get("recommendations")
        if isinstance(nested, list) and nested:
            return nested
    return top_level


def _compact_state_for_persist(state: dict[str, Any]) -> dict[str, Any]:
    """Shrink the state before it crosses the keyvalue boundary.

    Root cause of #43. The board computed 222 candidates correctly every
    cycle and then lost them here: this payload reached 8.9MB compact
    (16.9MB on disk, 393k lines) and Redis answered a SET that size with
    "Connection closed by server". The retry is sound -- it clears the
    client cache and reconnects -- but a fresh connection cannot fix an
    oversized value, so it failed twice and the whole build was discarded.
    Nothing upstream was broken, which is why every other signal looked
    healthy while candidate_count sat at 0.

    Two reductions, both provably lossless for readers:

    - response.analysis is BYTE-IDENTICAL to the top-level analysis
      (verified against production state). Storing both doubled the largest
      object in the payload. It is replaced with an alias marker and
      restored on read, so consumers still see state["response"]["analysis"].
    - analysis.evaluation_record.recommendations is 1.98MB and has NO
      reader: nothing in syndicate/ or pipeline/ accesses it. The fields
      that are consumed (artifact_metadata for date resolution, metrics,
      history) are kilobytes and are kept. It is also handed wholesale into
      ask_the_syndicate's LLM prompt pack, where 1.98MB of recommendations
      would be actively harmful.

    Together these take the payload from ~8.9MB to ~2.4MB.
    """
    compact = dict(state or {})
    analysis = compact.get("analysis")

    if isinstance(analysis, dict):
        record = analysis.get("evaluation_record")
        if isinstance(record, dict) and "recommendations" in record:
            trimmed_record = {k: v for k, v in record.items() if k != "recommendations"}
            analysis = {**analysis, "evaluation_record": trimmed_record}
            compact["analysis"] = analysis

    response = compact.get("response")
    if isinstance(response, dict) and "analysis" in response:
        same = json.dumps(response.get("analysis"), sort_keys=True, default=str) == json.dumps(
            state.get("analysis"), sort_keys=True, default=str
        )
        # Only alias when they genuinely match. If they ever diverge, keeping
        # the real value is correct -- a wrong board beats a small one.
        compact["response"] = {
            **response,
            "analysis": dict(_ANALYSIS_ALIAS_MARKER) if same else response.get("analysis"),
        }

    # #43/#66: collapse the duplicate candidate lists. Same equality guard as
    # above -- alias only what provably matches, byte for byte.
    alias_source = _alias_source_recommendations(state)
    recommendations_blob = json.dumps(alias_source, sort_keys=True, default=str)

    # An alias marker is ~26 bytes, so aliasing a small or empty list makes the
    # payload BIGGER. Measured: every quiet-slate payload on disk grew by 33
    # bytes before this guard, because an empty top_live_opportunities matches
    # an empty recommendations. Only collapse duplicates worth collapsing.
    _ALIAS_MIN_BYTES = 4096
    recommendations_worth_aliasing = len(recommendations_blob) >= _ALIAS_MIN_BYTES

    def _matches_recommendations(value: Any) -> bool:
        if not recommendations_worth_aliasing:
            return False
        return json.dumps(value, sort_keys=True, default=str) == recommendations_blob

    for key in _CANDIDATE_ALIAS_TOP_LEVEL:
        if key in compact and _matches_recommendations(compact.get(key)):
            compact[key] = _alias_marker("recommendations")

    nested = compact.get("response")
    if isinstance(nested, dict):
        updated = dict(nested)
        # #317. THE SOURCE MUST SURVIVE. On the board-snapshot shape the alias
        # source IS `response["recommendations"]` (there is no top-level one),
        # and that key is in _CANDIDATE_ALIAS_RESPONSE -- so aliasing it would
        # replace the very list every other alias resolves against, and
        # expansion would restore all of them from a marker. Measured: every
        # field round-tripped to a wrong value while leaving no marker behind,
        # which is the failure mode that looks like success.
        source_is_nested = not (isinstance(state.get("recommendations"), list) and state.get("recommendations"))
        for key in _CANDIDATE_ALIAS_RESPONSE:
            if source_is_nested and key == "recommendations":
                continue
            if key in updated and _matches_recommendations(updated.get(key)):
                updated[key] = _alias_marker("recommendations")
        compact["response"] = updated

    board_contract = compact.get("board_contract")
    if isinstance(board_contract, dict) and _matches_recommendations(board_contract.get("cards")):
        compact["board_contract"] = {**board_contract, "cards": _alias_marker("recommendations")}

    # #317. `board_contract` is stored TWICE -- once at the top level and again
    # inside `response` -- and only the top-level copy was ever reduced. Measured
    # on the 27,638,247-byte payload that keyvalue refused 2026-08-09 20:09:16Z:
    # board_contract = 6,333,444 at the top level and a SECOND 6,333,444-byte
    # copy beside `response`. The rule above could not reach it, and the
    # `response.analysis` rule right at the top of this function already
    # established that a nested duplicate of a top-level object is the shape to
    # look for -- this is the same shape, one key over, and it was simply never
    # written.
    #
    # Same equality guard as everywhere else in this function: alias only what
    # provably matches byte for byte, because a wrong board beats a small one.
    #
    # Compared on the ORIGINAL `state`, deliberately, NOT on `compact`. By this
    # point the top-level copy may already have had its `cards` aliased while
    # the nested twin has not, so comparing the reduced forms would never match
    # and this rule would silently never fire -- the exact failure mode of a
    # guard that looks right and is inert. If the two were identical on the way
    # in, the nested one is a duplicate; the reader restores it from whatever
    # the top-level copy expands to.
    original_response = state.get("response") if isinstance(state, dict) else None
    # #317. by_sport, the largest object the equality rules cannot reach.
    # Built once and reused for both the top-level and nested copies.
    source_list = alias_source
    if isinstance(source_list, list) and len(recommendations_blob) >= _ALIAS_MIN_BYTES:
        source_blobs = {
            json.dumps(item, sort_keys=True, default=str): position
            for position, item in enumerate(source_list)
        }
        # #317. `by_sport` is a dict-of-lists; `top_live_opportunities` is a
        # bare list of the same members. Measured 2026-08-10 01:18:31Z with the
        # equality aliases finally firing: top_opportunities 8,019,382 -> 35 and
        # board_contract gone, but top_live_opportunities still 5,924,760 --
        # it is a SUBSET of recommendations, so byte-equality can never collapse
        # it and only member-aliasing can.
        for holder_key in ("by_sport",):
            holder = compact.get(holder_key)
            if isinstance(holder, Mapping):
                compact[holder_key] = _compact_member_lists(holder, source_blobs, min_bytes=_ALIAS_MIN_BYTES)
        compact = _compact_member_lists_in_place(compact, source_blobs, ("top_live_opportunities",), min_bytes=_ALIAS_MIN_BYTES)
        nested = compact.get("response")
        if isinstance(nested, Mapping):
            updated_nested = dict(nested)
            if isinstance(nested.get("by_sport"), Mapping):
                updated_nested["by_sport"] = _compact_member_lists(
                    nested["by_sport"], source_blobs, min_bytes=_ALIAS_MIN_BYTES
                )
            updated_nested = _compact_member_lists_in_place(
                updated_nested, source_blobs, ("top_live_opportunities",), min_bytes=_ALIAS_MIN_BYTES
            )
            compact["response"] = updated_nested

    nested_response = compact.get("response")
    if isinstance(nested_response, dict) and isinstance(original_response, dict) and "board_contract" in original_response:
        top_blob = json.dumps(state.get("board_contract"), sort_keys=True, default=str)
        nested_blob = json.dumps(original_response.get("board_contract"), sort_keys=True, default=str)
        # The alias marker is ~30 bytes; aliasing a trivially small contract
        # makes the payload bigger, the same trap _ALIAS_MIN_BYTES guards above.
        if top_blob == nested_blob and len(nested_blob) >= _ALIAS_MIN_BYTES:
            compact["response"] = {
                **nested_response,
                "board_contract": _alias_marker("board_contract"),
            }

    return compact


_COMPRESSED_VALUE_KEY = "__compressed__"
_COMPRESSED_VALUE_CODEC = "zlib-b64-v1"
_COMPRESSED_VALUE_DATA = "data"
_COMPRESSED_VALUE_BYTES = "raw_bytes"

# Below this, the ~120-byte envelope plus base64's 33% expansion is not worth
# paying, and small payloads were never the problem. The same reasoning as
# _ALIAS_MIN_BYTES, one order of magnitude up.
_COMPRESS_MIN_BYTES = 262_144
# Measured on reports/intelligence/board_snapshot_2026_07_08.json (18,593,396
# bytes, a real full-slate snapshot):
#   level 1  ->  2,091,338  ( 8.9x)   98ms compress   37ms decompress
#   level 3  ->  1,795,518  (10.4x)  104ms            34ms
#   level 6  ->  1,323,380  (14.0x)  214ms            31ms
#   level 9  ->  1,243,760  (14.9x)  825ms            32ms
# 6 is the knee: 9 costs 4x the CPU for 6% more ratio. 214ms on a ~4-minute
# cycle is not a cost worth optimising against; headroom is.
_COMPRESS_LEVEL = 6


def _compress_oversized_values(payload: dict[str, Any]) -> dict[str, Any]:
    """Deflate the individually-large top-level values. THE structural fix for #317.

    Every previous cut at this was an alias: find two objects that are the same
    object and store one. That worked -- 31.4MB -> ~13MB across five commits --
    and then ran out of things to dedupe, because what remains is not duplicated.
    Measured on the refresh-worker at 2026-08-10T01:25:29Z, one deploy short of
    the last alias landing:

        board_snapshot.json  response=13,176,875  board_contract=7,101,446
          under response:    recommendations=7,028,263  top_live_opportunities=5,950,386
                             by_sport=185,633  top_opportunities=35

    `recommendations` is 7.03MB and is the SOURCE every alias resolves against,
    so it can never itself be aliased; the top-level `board_contract` holds
    `cards`, which is a different shape from a candidate and so never matches
    byte-for-byte. Two irreducible ~7MB objects against an 8,388,608 ceiling
    that CANNOT be raised (~9MB closes the Redis connection). Aliasing harder
    has nothing left to bite on, and a richer slate breaches the cap on
    `recommendations` alone.

    So stop arguing with the size and change what crosses the wire. These are
    thousands of homogeneous records with a shared key vocabulary -- the single
    most compressible thing JSON produces. Measured 14.0x on a real snapshot,
    20.6x on a smaller one. The 14.35MB projected payload lands at ~1.0MB, which
    leaves room for a 6x richer slate rather than the 1.2x the last alias bought.

    Lossless, and that matters more than the ratio: "a wrong board beats a small
    one" is the rule the rest of this module is built on, and every alias rule
    had to reason about whether two objects were provably identical before it
    could fire. Compression needs no such proof.

    Top-level values only, and only the big ones, DELIBERATELY:
      * `_state_payload_timestamp` reads `state_last_updated`/`last_updated`/
        `snapshot_generated_at` off the top level, and `_read_state_payload`
        picks keyvalue-vs-artifact by comparing them. Compressing the whole
        payload would blind that freshness comparison and it would silently
        start preferring the wrong transport.
      * `KEYVALUE_PAYLOAD_COMPOSITION` stays legible -- it keeps naming the same
        objects, now at their on-wire size, which is the line this lane has used
        as its discriminator throughout.
    """
    if not isinstance(payload, dict):
        return payload
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if not isinstance(value, (dict, list)) or not value:
            out[key] = value
            continue
        blob = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
        if len(blob) < _COMPRESS_MIN_BYTES:
            out[key] = value
            continue
        try:
            packed = base64.b64encode(zlib.compress(blob.encode("utf-8"), _COMPRESS_LEVEL)).decode("ascii")
        except Exception as exc:  # noqa: BLE001
            # A codec failure must never cost a board. Keep the real value and
            # let the size guard do whatever it would have done anyway.
            print(f"[intelligence_state] STATE_COMPRESS_FAILED key={key} {type(exc).__name__}: {exc}", flush=True)
            out[key] = value
            continue
        out[key] = {
            _COMPRESSED_VALUE_KEY: _COMPRESSED_VALUE_CODEC,
            _COMPRESSED_VALUE_BYTES: len(blob),
            _COMPRESSED_VALUE_DATA: packed,
        }
    return out


_DECODE_SKIPPED_KEY = "decode_skipped_by_reader"


def _skipped_decode_marker(key: str, envelope: Mapping[str, Any]) -> dict[str, Any]:
    """What a skipped value reads as: the shortlist's documented "not here" marker
    (`_query_state_persist_response`), deliberately WITHOUT `rows` / `cards`, so a
    consumer that wrongly reaches for them gets None rather than an empty list."""
    return {
        _QUERY_STATE_LAYER2_OMITTED_KEY: True,
        _DECODE_SKIPPED_KEY: True,
        "read_from": "read_layer2_shortlist" if key == "layer2_shortlist" else None,
        "raw_bytes": envelope.get(_COMPRESSED_VALUE_BYTES),
    }


def _decompress_oversized_values(payload: dict[str, Any], skip_keys: tuple[str, ...] = ()) -> dict[str, Any] | None:
    """Inverse of `_compress_oversized_values`. Returns None if it cannot honour
    the payload, which is the whole point of the codec tag.

    `skip_keys` are left ENCODED and replaced by `_skipped_decode_marker`: for a
    reader that never uses them (see `_combined_read_skip_keys`). The codec is
    still checked first, so an unknown codec refuses the payload as before.

    An UNKNOWN codec must produce NOTHING, not a best effort. A reader that
    hands back the envelope dict where a list of candidates belongs gives every
    downstream consumer a board-shaped object full of nulls -- the failure mode
    that looks like success, which this lane has now hit twice (once inside
    `_compact_state_for_persist`, once across services; see `#320`). An empty
    board is the documented-correct degraded state and is visible in one line.
    """
    if not isinstance(payload, dict):
        return payload
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if not (isinstance(value, Mapping) and _COMPRESSED_VALUE_KEY in value):
            out[key] = value
            continue
        codec = value.get(_COMPRESSED_VALUE_KEY)
        if codec != _COMPRESSED_VALUE_CODEC:
            print(
                f"[intelligence_state] STATE_FORMAT_UNSUPPORTED key={key} codec={codec!r} "
                f"reader_supports={_COMPRESSED_VALUE_CODEC!r} effect=payload_refused",
                flush=True,
            )
            return None
        if key in skip_keys:
            out[key] = _skipped_decode_marker(key, value)
            print(
                f"[intelligence_state] STATE_DECODE_SKIPPED key={key} "
                f"raw_bytes={value.get(_COMPRESSED_VALUE_BYTES)} encoded_chars={len(value.get(_COMPRESSED_VALUE_DATA) or '')}",
                flush=True,
            )
            continue
        try:
            raw = zlib.decompress(base64.b64decode(value.get(_COMPRESSED_VALUE_DATA) or ""))
            out[key] = json.loads(raw.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(
                f"[intelligence_state] STATE_DECOMPRESS_FAILED key={key} {type(exc).__name__}: {exc} "
                f"effect=payload_refused",
                flush=True,
            )
            return None
    return out


def _board_snapshot_persist_payload(
    state: dict[str, Any],
    *,
    selected_date: str | None = None,
    latest_key: str | None = None,
) -> dict[str, Any]:
    """Build AND compact the board-snapshot payload. The one place that does it.

    #317, and this extraction is the item's real deliverable. There are two
    board-snapshot write sites -- `write_latest_intelligence_state` and the
    background loop's `_persist_locked` -- and the live loop reaches
    board_snapshot through the second one. Every fix to this payload has had to
    be made twice, each time discovered only after a production deploy proved
    the first one inert:

      * `#105` gave `_write_state_payload`'s size fallback to the first site;
        the second kept calling `write_json_file` raw until 2026-07-27.
      * `#317` gave `_compact_state_for_persist` to the first site in FOUR
        commits, all of which shipped and all of which changed nothing, because
        the loop never runs that function. The tell was in
        `KEYVALUE_PAYLOAD_COMPOSITION`: `top_opportunities` and
        `recommendations` byte-identical in size and neither aliased is the
        signature of compaction never having RUN, not of it running and failing.

    The comment at the second site asked, in as many words, that a third fix
    extract the pair instead of patching the site again. This is the third fix.

    `latest_key` is threaded through because `_persist_locked` wraps the payload
    with it and `write_latest_intelligence_state` does not -- the only
    difference between the two sites, and now the only argument.
    """
    payload = _intelligence_board_snapshot_payload(state, selected_date=selected_date)
    if latest_key is not None:
        payload = {"latest_key": latest_key, **payload}
    return _compact_state_for_persist(payload)


def _expand_persisted_state(state: dict[str, Any] | None, *, skip_keys: tuple[str, ...] = ()) -> dict[str, Any] | None:
    """Restore response.analysis from its alias marker. Inverse of
    _compact_state_for_persist, so every existing consumer is unaffected.
    Tolerates un-aliased payloads written before this change.
    """
    if not isinstance(state, dict):
        return state
    # #317. Decompress FIRST: the alias markers this function resolves live
    # inside the values `_compress_oversized_values` packed, so every rule below
    # would find nothing to do on a compressed payload and return it untouched.
    state = _decompress_oversized_values(state, skip_keys)
    if not isinstance(state, dict):
        return None
    expanded = dict(state)
    # #317. Must mirror _compact_state_for_persist EXACTLY: the board snapshot
    # payload has no top-level `recommendations`, so resolving only there would
    # restore every alias to None -- silently emptying a board that had just
    # been written correctly.
    recommendations = _alias_source_recommendations(expanded)
    marker = _alias_marker("recommendations")

    for key in _CANDIDATE_ALIAS_TOP_LEVEL:
        if expanded.get(key) == marker:
            expanded[key] = recommendations

    board_contract = expanded.get("board_contract")
    if isinstance(board_contract, dict) and board_contract.get("cards") == marker:
        expanded["board_contract"] = {**board_contract, "cards": recommendations}

    # #317. Rebuild by_sport's member lists from their stored positions. Runs
    # BEFORE the response block below so both copies resolve against the same
    # already-restored `recommendations`.
    if isinstance(expanded.get("by_sport"), Mapping):
        expanded["by_sport"] = _expand_member_lists(expanded["by_sport"], recommendations)
    expanded = {**expanded, **_expand_member_lists(
        {k: expanded[k] for k in ("top_live_opportunities",) if k in expanded}, recommendations
    )}

    response = expanded.get("response")
    if isinstance(response, dict):
        restored = dict(response)
        if restored.get("analysis") == _ANALYSIS_ALIAS_MARKER:
            restored["analysis"] = expanded.get("analysis")
        for key in _CANDIDATE_ALIAS_RESPONSE:
            if restored.get(key) == marker:
                restored[key] = recommendations
        # #317. Restored from `expanded`, not `state`, and deliberately AFTER the
        # top-level board_contract has had its own `cards` alias resolved above --
        # otherwise response.board_contract would come back still carrying an
        # unresolved marker where a reader expects the card list.
        if restored.get("board_contract") == _alias_marker("board_contract"):
            restored["board_contract"] = expanded.get("board_contract")
        if isinstance(restored.get("by_sport"), Mapping):
            restored["by_sport"] = _expand_member_lists(restored["by_sport"], recommendations)
        restored = {**restored, **_expand_member_lists(
            {k: restored[k] for k in ("top_live_opportunities",) if k in restored}, recommendations
        )}
        expanded["response"] = restored

    # #334, SECOND ATTEMPT. The first fix went into
    # `_decorate_response_with_state_meta` and shipped INERT, because the route
    # that serves `/api/intelligence/status` does not call it -- it calls
    # `_decorate_intelligence_board_snapshot_response`, a different decorator,
    # and hands back the persisted blocks untouched. Measured on the deployed
    # web at 18:2xZ: a board 436.4 seconds old reporting `fresh` on all six
    # blocks, with three sub-values microseconds apart (0.071745 / 0.071749 /
    # 0.071753) -- the signature of one write-time computation persisted, not
    # of a read-time one failing.
    #
    # **I fixed a decorator instead of the read path, which is the third time
    # tonight the error was "the code is present somewhere" rather than "the
    # path producing the observation is complete".** So this goes HERE, in the
    # one function every persisted read already funnels through (established
    # for `#317`/`#322`: board_snapshot, state, and the ops diagnostics all
    # call it), rather than in whichever decorator a given route happens to use.
    # The `_decorate_response_with_state_meta` fix stays -- the recompute is
    # idempotent, and it still covers responses built without a persisted read.
    expanded = _apply_freshness_recompute(expanded)

    return expanded


def _read_query_state_payload(*, include_snapshots: bool = True) -> dict[str, Any] | None:
    """Read `STATE_PATH` (query_state_cache.json), undoing `#322`'s compression.

    `include_snapshots=False` drops the `snapshots` key BEFORE decompressing it,
    which is the point of the flag rather than a micro-optimisation:
    `_sync_persisted_queue_locked` wants three small queue dicts and nothing
    else, and `snapshots` is 33MB of every snapshot's full response. Inflating
    and parsing that to read `pending_keys` would be a self-inflicted cost on a
    hot path -- and note it is a cost the code paid BEFORE this change too, by
    parsing the full 33MB JSON on every queue sync.
    """
    payload = read_json_file(STATE_PATH)
    if not isinstance(payload, dict):
        return payload
    if not include_snapshots:
        payload = {key: value for key, value in payload.items() if key != "snapshots"}
    return _decompress_oversized_values(payload)


def _write_query_state_payload(payload: dict[str, Any]) -> None:
    """Write `STATE_PATH` compressed. `#322`.

    Deliberately lets `KeyValuePayloadTooLarge` propagate: `_persist_locked`
    catches it to fall back to `_budgeted_snapshots_payload`, and that fallback
    stays. Compression is the first line, the deterministic trim is the second.
    Measured pre-change on the refresh-worker 2026-08-10T01:25:26Z:
    `snapshots=33,017,421` against an 8,388,608 ceiling, with a single snapshot
    (`399c2dc4...`) holding 33,017,351 of it.
    """
    write_json_file(STATE_PATH, _compress_oversized_values(payload))


def expand_persisted_state(state: dict[str, Any] | None) -> dict[str, Any] | None:
    """Public entry point for `_expand_persisted_state`.

    #317/#320. A persisted board state is compacted (aliases) and compressed on
    the way out, so a raw `read_json_file(BOARD_SNAPSHOT_PATH)` no longer
    resembles a board -- and three ops diagnostics were doing exactly that.
    Measured on production 2026-08-10T02:10Z, minutes after the fix landed:
    `/api/ops/board-snapshot/inspect` reported `recommendation_count: 0` for the
    same board `/api/intelligence/status` reported as 150.

    That is worse than no diagnostic. This lane's whole history is people
    reading a number off an instrument that could not see the thing it was
    pointed at, and a triage endpoint that reports 0 for a healthy board would
    have sent the next session hunting a transport bug that had just been fixed.
    Exported rather than inlined so there is one expansion implementation, not a
    second one in the blueprint that can drift from this one.
    """
    return _expand_persisted_state(state)


def _state_payload_timestamp(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("state_last_updated", "last_updated", "snapshot_generated_at"):
        value = str(payload.get(key) or "").strip()
        if value:
            return value
    return ""


def _build_span_enter(label: str, selected_date: str | None) -> float | None:
    """Open a BUILD_SPAN and return a start mark for `_build_span_exit`. `#567`.

    WHY A SECOND SPAN HELPER EXISTS BESIDE `_build_candidate_pool`'s own
    `_span`: that one wraps a CALLABLE, which is the right shape for the three
    calls it already covers and the wrong shape for an inline block. Wrapping
    the manifest/odds-history loop in a callable (or a `with`) would reindent
    it, and a reindent of a loop nobody has measured is exactly the diff that
    hides a real change inside whitespace. ENTER/EXIT as two statements
    measures the same span with no reindent at all.

    ENTER/EXIT PAIRS, not a completion line, for the reason `_span`'s own
    docstring gives: a hang leaves the ENTER with no EXIT, and that is what
    NAMES the call. A completion-only log goes silent for the whole span
    exactly as the code does today.

    `print`, not `logger.info`: logger.info does not reach Render's collector
    (CLAUDE.md), which is why `_log_stage_timing("candidate_building", ...)`
    has been running for months and appears in zero production log lines.
    That silent stage is one of the two this helper exists to open up.

    NEVER RAISES, and returns None rather than a time on a broken clock. An
    instrument must not be able to kill the build it measures -- the same rule
    `_timed_candidate_pool` states, and it is stated again here because the
    first draft of that function got it wrong in exactly this way (clocks read
    outside the guard) and shipped a test documenting the flaw.
    """
    try:
        print(f"[intelligence_state] BUILD_SPAN_ENTER stage={label} date={selected_date}", flush=True)
    except Exception:
        pass
    try:
        return time.monotonic()
    except Exception:
        return None


def _build_span_exit(label: str, started: float | None) -> None:
    """Close a BUILD_SPAN opened by `_build_span_enter`. Never raises. `#567`.

    `time.monotonic`, not `time.time` as the older `_span` uses: this measures
    a DURATION, and a wall clock adjusted mid-span reports a duration that
    never happened. Reported as `elapsed_s=unknown` rather than as a plausible
    number when the clock was unreadable at ENTER -- an absent reading is
    recoverable, an invented one is not.

    A span that ends via `return` (the memory-abort guards inside the manifest
    loop each return early) leaves its ENTER unclosed. That is deliberate and
    reads correctly: those guards print their own reason first, so a dangling
    ENTER beneath a `MEMORY_GUARD_ABORT` line is the abort, not a hang.
    """
    try:
        if started is None:
            print(f"[intelligence_state] BUILD_SPAN_EXIT stage={label} elapsed_s=unknown", flush=True)
            return
        print(
            f"[intelligence_state] BUILD_SPAN_EXIT stage={label} "
            f"elapsed_s={round(time.monotonic() - started, 2)}",
            flush=True,
        )
    except Exception:
        pass


def _timed_candidate_pool(build, *args) -> Any:
    """Run the candidate-pool build and report WALL vs CPU. `#567`.

    THE ONE QUESTION THIS ANSWERS: is the board build SLOW, or is it WAITING?
    Those have opposite fixes and nothing on this service currently separates
    them.

    WHY THIS EXISTS RATHER THAN ANOTHER READING OF THE LOGS. Every estimate of
    where the board build's time goes has been taken from the GAP BETWEEN two
    log lines, and on 2026-08-25 that method produced three wrong answers in one
    session: "12.5 s per soccer league-week" (really 0.17 s -- the gap was
    everything happening between two builds, not the build), "the per-sport
    window will change nothing" (it took seven minutes off), and a memory
    emergency read off a page-cache-inclusive percentage. A gap measures
    ELAPSED WALL TIME ON A SHARED WORKER, which is not the same quantity as the
    cost of the thing that happens to bracket it.

    WALL MINUS CPU IS THE WHOLE POINT. Measured on `-427jr` 2026-08-26, the
    9m34s "candidate pool" window contained per-sport `live_lens_tick_*` cycles,
    NFL `board_contract_*` cycles, `artifact_publisher` pull traffic, and a
    ~350 MB `refresh_odds_sources.py --soccer-leagues <one league>` CHILD
    PROCESS -- while the board's own identifiable work in the same window was
    ~55 s of MLB card contexts plus soccer contexts that are now 89.5% memoised.
    If `cpu_s` is a small fraction of `wall_s`, the board is not slow, it is
    queued behind the rest of the worker, and every fix aimed at making the
    board cheaper is aimed at the wrong thing.

    `time.process_time()` is CPU time for THIS process only. A child process
    (the odds refresh) burning a core does NOT appear in it -- which is exactly
    what makes the wall/CPU gap readable as contention rather than hidden work.

    Never changes the result and never raises: on any failure the build's own
    value is returned and the line is skipped. A timer that can break a board
    build is worse than no timer.
    """
    # READ THE CLOCKS DEFENSIVELY. A first draft read them bare, before the
    # try -- so a clock that raised would have killed the board build to
    # protect a log line, which is the exact inversion this function's last
    # paragraph forbids. Caught here rather than pinned by a test.
    try:
        started_wall: float | None = time.monotonic()
        started_cpu: float | None = time.process_time()
    except Exception:  # noqa: BLE001 - telemetry must never cost the build
        started_wall = started_cpu = None
    ok = True
    try:
        return build(*args)
    except BaseException:
        ok = False
        raise
    finally:
        try:
            if started_wall is None or started_cpu is None:
                raise RuntimeError("clock unavailable at start")
            wall = time.monotonic() - started_wall
            cpu = time.process_time() - started_cpu
            # `off_cpu_pct` is the fraction of the build spent NOT executing
            # Python in this process -- IO, GIL contention, child processes,
            # the scheduler. High means "waiting", low means "computing".
            off_cpu_pct = round(100.0 * (1.0 - (cpu / wall)), 1) if wall > 0 else None
            print(
                f"[intelligence_state] BOARD_BUILD_TIMING wall_s={wall:.1f} "
                f"cpu_s={cpu:.1f} off_cpu_pct={off_cpu_pct} ok={ok}",
                flush=True,
            )
        except Exception:  # noqa: BLE001 - telemetry must never cost the build
            pass


_KEYVALUE_NOT_READ = object()


def _read_state_payload(
    path: Path,
    *,
    skip_keys: tuple[str, ...] = (),
    keyvalue_payload: Any = _KEYVALUE_NOT_READ,
) -> dict[str, Any] | None:
    """Read the board state from the keyvalue store or the published artifact.

    #43. The write side diverts oversized payloads to the artifact transport
    because the keyvalue store cannot carry them (15.5MB measured against an
    8.4MB ceiling). This is the matching read: on the keyvalue backend
    read_json_file consults the store ONLY, so without this the worker
    publishes an artifact nobody reads.

    Both sources are consulted and the FRESHER one wins, rather than preferring
    either. Preferring the store would keep serving a small stale board over a
    fresh large one -- which is the bug being fixed. Preferring the file would
    do the reverse the moment the payload shrinks back under the ceiling and
    the store resumes being authoritative.

    RETURNS THE EXPANDED PAYLOAD (lane `state-read-expand-choke-point`,
    2026-09-15). The writer compacts (`_compact_state_for_persist`) and
    compresses (`_write_state_payload`), so the raw bytes are not a board, and
    expansion used to be each caller's job. One caller forgot:
    `_read_single_date_response_for_combining` read member-aliased `by_sport`
    raw and dropped every per-date state row from the combined board -- 374
    candidates persisted for 09-14, 0 shown, for an unknown number of weeks.
    Expanding here, once, after the fresher copy is chosen, makes a caller
    that forgets impossible rather than caught. The timestamp comparison above
    reads top-level scalars, which neither compaction nor compression touches,
    so choosing before expanding is safe and expands only the winner.

    `keyvalue_payload`: a caller that has ALREADY read the store copy passes it, so the
    store is not read twice (todo `#880`, `_read_state_payload_for_combining`). Omitted,
    this reads it as before.
    """
    if keyvalue_payload is _KEYVALUE_NOT_READ:
        keyvalue_payload = read_json_file(path)
    disk_payload: dict[str, Any] | None = None
    try:
        if path.is_file():
            candidate = json.loads(path.read_text(encoding="utf-8-sig"))
            disk_payload = candidate if isinstance(candidate, dict) else None
    except Exception as exc:  # noqa: BLE001
        print(f"[intelligence_state] STATE_DISK_READ_FAILED path={path.name} error={type(exc).__name__}: {exc}", flush=True)

    chosen = keyvalue_payload
    if disk_payload is not None and keyvalue_payload is None:
        print(f"[intelligence_state] STATE_READ_FROM_ARTIFACT path={path.name} reason=no_keyvalue_copy", flush=True)
        chosen = disk_payload
    elif disk_payload is not None:
        keyvalue_at = _state_payload_timestamp(keyvalue_payload)
        disk_at = _state_payload_timestamp(disk_payload)
        if disk_at > keyvalue_at:
            print(
                f"[intelligence_state] STATE_READ_FROM_ARTIFACT path={path.name} "
                f"artifact_at={disk_at} keyvalue_at={keyvalue_at}",
                flush=True,
            )
            chosen = disk_payload
    return _expand_persisted_state(chosen, skip_keys=skip_keys) if isinstance(chosen, dict) else chosen


def read_intelligence_state() -> dict[str, Any] | None:
    path = _intelligence_state_read_path("state", INTELLIGENCE_STATE_PATH)
    print("[INTELLIGENCE STATE READ]", {"path": str(path)})
    payload = _read_state_payload(path)
    normalized = _normalize_intelligence_state_payload(payload if isinstance(payload, dict) else None)
    if not _is_intelligence_state_payload_valid(normalized):
        print("[INTELLIGENCE STATE READ]", {"path": str(path), "valid": False, "candidate_count": 0})
        return None
    print("[INTELLIGENCE STATE READ]", {"path": str(path), "valid": True, "candidate_count": int(normalized.get("candidate_count") or 0)})
    return normalized


def _write_state_payload(path: Path, persisted: dict[str, Any]) -> None:
    """Write the board state, falling back to the artifact transport when it is
    too large for the keyvalue store.

    #43. The keyvalue store is a coordination channel and cannot carry this:
    production measured 15,532,051 bytes for 150 candidates against an
    8,388,608 ceiling, and the ceiling cannot simply be raised -- the store
    closes the connection above roughly 9MB, which is what made this present as
    an unrelated ConnectionError for hours. Deduplication did not close the gap
    either: the payload is five near-copies of the candidate list, and they are
    differently enriched (`recommendations` carries 7 fields the others lack and
    4 whose values differ), so they cannot be aliased losslessly.

    So the bulk goes the way the architecture already says bulk should go --
    worker writes an artifact, web reads it. That path routinely moves tens of
    megabytes and has no ceiling problem.

    The keyvalue write is still attempted first, so every payload small enough
    keeps its existing, faster path and nothing changes for quiet slates.

    #317. Compression happens HERE and only here, so both transports carry the
    same bytes and `_read_state_payload`'s keyvalue-vs-artifact freshness
    comparison keeps working (it reads top-level timestamp scalars, which
    `_compress_oversized_values` deliberately leaves in the clear). Doing it at
    the two call sites instead would have been the third time a fix had to be
    applied twice in this file -- see `_board_snapshot_persist_payload`.
    """
    persisted = _compress_oversized_values(persisted)
    try:
        write_json_file(path, persisted)
        return
    except KeyValuePayloadTooLarge as exc:
        print(f"[intelligence_state] STATE_TOO_LARGE_FOR_KEYVALUE path={path.name} falling_back_to_artifact: {exc}", flush=True)

    try:
        from syndicate.features.shared.artifact_publisher import publish_hot_artifact
        from syndicate.features.shared.refresh_state_store import _atomic_write_text

        path.parent.mkdir(parents=True, exist_ok=True)
        # Compact, NOT indent=2. Measured against the publish endpoint: 14.70MB
        # publishes in 1.5s, 19.61MB drops the connection. This payload is
        # ~15.5MB compact, so indenting it (~+70%) would push the artifact over
        # the transport limit -- failing for precisely the payload the fallback
        # exists to carry. Nothing reads this file by eye.
        _atomic_write_text(path, json.dumps(persisted, separators=(",", ":")))
        published = publish_hot_artifact(path)
        print(
            f"[intelligence_state] STATE_PUBLISHED_AS_ARTIFACT path={path.name} published={published}",
            flush=True,
        )
        if not published:
            # #286. `published=False` is a total failure of this fallback, not a
            # detail: the keyvalue write was already refused, so nothing crossed
            # to web at all. Measured 2026-08-08 18:57Z-21:14Z: board_snapshot.json
            # and board_snapshot_<date>.json published=False on 92 of 92 attempts
            # (SKIP_NOT_ALLOWLISTED -- neither is in HOT_ARTIFACT_PATTERNS, while
            # intelligence_state.json is), and every one of them read as an
            # ordinary success line. Say it in words the next reader will grep.
            print(
                f"[intelligence_state] STATE_ARTIFACT_FALLBACK_REFUSED path={path.name} "
                f"reason=publish_hot_artifact_returned_false "
                f"effect=payload_did_not_cross_to_other_services",
                flush=True,
            )
    except Exception as exc:  # noqa: BLE001
        # Never re-raise: the caller's whole cycle is discarded on an exception
        # here, which is precisely the failure mode #43 is about.
        print(f"[intelligence_state] STATE_ARTIFACT_FALLBACK_FAILED path={path.name} error={type(exc).__name__}: {exc}", flush=True)


def write_intelligence_state(state: dict[str, Any]) -> dict[str, Any] | None:
    return write_latest_intelligence_state(state)


def write_latest_intelligence_state(state: Any) -> dict[str, Any] | None:
    if hasattr(state, "to_dict") and callable(getattr(state, "to_dict")):
        state = state.to_dict()
    normalized = normalize_timestamped_payload(_normalize_intelligence_state_payload(state if isinstance(state, dict) else None))
    if not _is_intelligence_state_payload_valid(normalized):
        logger.info("STATE WRITTEN", extra={"written": False, "candidate_count": 0})
        print("[intelligence_state] STATE_WRITE_SKIPPED_INVALID_PAYLOAD", flush=True)
        return None
    requested_sport = str(normalized.get("requested_sport") or "all").strip().lower() or "all"
    if requested_sport != "all":
        # This is the ONLY writer of the canonical, cross-user board files
        # (INTELLIGENCE_STATE_PATH/BOARD_SNAPSHOT_PATH and their dated
        # variants -- the latter read AHEAD of the global fallback by
        # _intelligence_state_read_path). _compute_board_publication_response
        # filters top_opportunities/recommendations down to one sport when a
        # caller passes sport != "all" (a user on the intelligence page with
        # one sport tab selected, or the per-tab force_refresh queued at
        # blueprints/intelligence.py:1843-1847) -- it does NOT filter
        # candidate_count, so the "don't overwrite a good board with an
        # empty one" guard above cannot catch this. Persisting that filtered
        # response here would silently replace the real combined board with
        # a single-sport slice for every reader. Confirmed live as the
        # WNBA-only board serve in todo.md #6; the leading suspect for MLB
        # props vanishing from the board while candidate generation upstream
        # stayed healthy. The caller still gets its own filtered response
        # back -- it just never becomes what everyone else's board reads.
        print(
            f"[intelligence_state] STATE_PERSIST_SKIPPED_SPORT_SCOPED sport={requested_sport} "
            f"date={normalized.get('selected_date')}",
            flush=True,
        )
        return normalized
    candidate_count = int(normalized.get("candidate_count") or 0)
    if candidate_count <= 0 and _empty_write_would_clobber_good_board(normalized):
        # Observed 2026-07-26: one cycle produced 84 candidates and a later
        # cycle building TOMORROW's date produced 0 (every candidate rejected
        # as missing_projection_or_odds, because tomorrow has a schedule but no
        # odds or sim artifacts yet) and overwrote the good board with the
        # empty one. Net effect: a working board replaced by nothing.
        #
        # This is the same failure class as #8, where an exception handler
        # published a hardcoded empty board over a good one. #65 removes the
        # cause by refusing to build future dates; this refuses the SYMPTOM, so
        # any future source of an empty build cannot erase a populated board.
        #
        # Bounded by staleness on purpose: an empty board is legitimately
        # correct at the end of a slate, so refusing forever would freeze a
        # stale board instead. Past the window the empty write proceeds.
        print(
            f"[intelligence_state] STATE_WRITE_SKIPPED_EMPTY_OVER_GOOD "
            f"date={normalized.get('selected_date')} incoming=0",
            flush=True,
        )
        return None
    logger.info("INTELLIGENCE STATE PERSIST BEFORE", extra={"candidate_count": candidate_count})
    print(f"[intelligence_state] STATE_PERSIST_BEGIN candidate_count={candidate_count}", flush=True)
    # #93 follow-up. daily_paths must be keyed by THIS content's own date, not
    # wall-clock today: with the board-window watch set proactively computing
    # today+1/today+2 (_ensure_default_board_window_watched), a call for
    # tomorrow's content landing here on a call made "today" used to write
    # into intelligence_state_<today>.json purely because of when it ran --
    # silently mixing two different dates' data into the file every reader of
    # "today's daily file" trusts. The GLOBAL, no-date files
    # (INTELLIGENCE_STATE_PATH/BOARD_SNAPSHOT_PATH) are reserved for today's
    # own board specifically -- many callers read them with no date at all,
    # so a future date must never become "latest" there; it stays reachable
    # only through its own dated file.
    content_date = str(normalized.get("selected_date") or "").strip()
    today_iso = central_today_iso()
    represents_today_or_dateless = (not content_date) or content_date == today_iso
    daily_paths = _intelligence_state_daily_paths(content_date or today_iso)
    state_meta = dict(normalized.get("state_meta") or {})
    live_pipeline = dict(normalized.get("live_pipeline") or {})
    # #317. Compacted for the SAME reason `persisted` is, and it was not.
    # `_compact_state_for_persist` was wired into the state payload below and
    # never into this one, so board_snapshot crossed the keyvalue boundary
    # carrying every duplicate the state payload had already shed. Measured on
    # production 2026-08-09 23:29:11Z, one cycle after the board_contract alias
    # deployed:
    #
    #   board_snapshot.json  size_bytes=31,433,352  max_bytes=8,388,608   (3.7x)
    #     under=response  top_opportunities 6,423,157
    #                     recommendations   6,423,157
    #                     board_contract    6,420,391
    #                     by_sport          5,606,951
    #                     top_live_opps     2,279,021
    #
    # Three of those five are the SAME candidate list, and the alias rules that
    # collapse them had simply never been applied to this payload. That is why
    # the board built 259 candidates at 23:22:08Z and served zero: computed
    # correctly, refused at the transport, every cycle.
    #
    # Note this is additive to the sibling write's compaction, not a substitute:
    # they are different payloads (`_intelligence_board_snapshot_payload` reshapes
    # `normalized`), so each needs its own pass.
    board_snapshot_payload = _board_snapshot_persist_payload(normalized)
    # #43: shrink before crossing the keyvalue boundary. Redis closed the
    # connection on the full ~8.9MB payload, discarding a correctly computed
    # board every cycle. See _compact_state_for_persist.
    persisted = _compact_state_for_persist(normalized)
    if represents_today_or_dateless:
        _write_state_payload(INTELLIGENCE_STATE_PATH, persisted)
    _write_state_payload(daily_paths["state"], persisted)
    history_entry = _intelligence_state_history_entry(normalized)
    INTELLIGENCE_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with INTELLIGENCE_HISTORY_PATH.open("a", encoding="utf-8") as history_file:
        history_file.write(json.dumps(history_entry, sort_keys=True, ensure_ascii=False, default=str))
        history_file.write("\n")
    daily_paths["history"].parent.mkdir(parents=True, exist_ok=True)
    with daily_paths["history"].open("a", encoding="utf-8") as history_file:
        history_file.write(json.dumps(history_entry, sort_keys=True, ensure_ascii=False, default=str))
        history_file.write("\n")
    # #105 follow-up, confirmed live 2026-07-27: unlike the state payload two
    # writes above, this called write_json_file directly -- no keyvalue-too-
    # large fallback at all. A genuinely rich board (84 candidates, 10.18MB
    # serialized) hit the keyvalue ceiling here, raised uncaught, and
    # _background_loop's generic exception handler treated the whole cycle
    # as run_failed, discarding a correctly computed board. _write_state_payload
    # already exists and is proven for exactly this (#43); it was just never
    # wired in for board_snapshot specifically.
    if represents_today_or_dateless:
        _write_state_payload(BOARD_SNAPSHOT_PATH, board_snapshot_payload)
    _write_state_payload(daily_paths["board_snapshot"], board_snapshot_payload)
    if _live_pipeline_has_activity(live_pipeline):
        live_pipeline["generated_at"] = str(live_pipeline.get("generated_at") or state_meta.get("computed_at") or normalized.get("snapshot_generated_at") or _utc_now()).strip() or _utc_now()
        write_json_file(LIVE_PIPELINE_LAST_SUCCESSFUL_PATH, live_pipeline)
    logger.info("INTELLIGENCE STATE PERSIST AFTER", extra={"candidate_count": candidate_count})
    logger.info("STATE WRITTEN", extra={"written": True, "candidate_count": int(normalized.get("candidate_count") or 0)})
    # #286. Recorded AFTER the writes, so only a board that actually reached a
    # transport is protected. The timestamp is the payload's own, not
    # wall-clock now, so the protection window measures the age of the DATA the
    # guard is protecting rather than the age of this bookkeeping entry.
    if candidate_count > 0:
        _record_good_board_write(
            content_date or today_iso,
            candidate_count,
            str(normalized.get("state_last_updated") or normalized.get("last_updated") or _utc_now()),
        )
    return normalized


def _intelligence_guard_is_busy() -> bool:
    return bool(getattr(_INTELLIGENCE_GUARD_OWNER, "depth", 0)) or _INTELLIGENCE_EXECUTION_GUARD._is_owned()  # type: ignore[attr-defined]


def acquire_intelligence_execution_guard() -> bool:
    acquired = _INTELLIGENCE_EXECUTION_GUARD.acquire(blocking=False)
    if acquired:
        _INTELLIGENCE_GUARD_OWNER.depth = int(getattr(_INTELLIGENCE_GUARD_OWNER, "depth", 0)) + 1
    return acquired


def release_intelligence_execution_guard() -> None:
    depth = int(getattr(_INTELLIGENCE_GUARD_OWNER, "depth", 0))
    if depth > 0:
        _INTELLIGENCE_GUARD_OWNER.depth = depth - 1
        _INTELLIGENCE_EXECUTION_GUARD.release()


def intelligence_guard_last_run_state() -> dict[str, Any]:
    return {
        "last_run_started_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_STARTED_AT),
        "last_run_finished_at": _utc_from_epoch(_INTELLIGENCE_LAST_RUN_FINISHED_AT),
        "last_run_key": _INTELLIGENCE_LAST_RUN_KEY,
        "busy": _intelligence_guard_is_busy(),
    }


def _update_intelligence_guard_run_state(*, key: str | None = None, started_at: float | None = None, finished_at: float | None = None) -> None:
    global _INTELLIGENCE_LAST_RUN_STARTED_AT
    global _INTELLIGENCE_LAST_RUN_FINISHED_AT
    global _INTELLIGENCE_LAST_RUN_KEY
    if started_at is not None:
        _INTELLIGENCE_LAST_RUN_STARTED_AT = float(started_at)
    if finished_at is not None:
        _INTELLIGENCE_LAST_RUN_FINISHED_AT = float(finished_at)
    if key is not None:
        _INTELLIGENCE_LAST_RUN_KEY = key


def get_latest_intelligence_cached_response(payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    normalized_payload = payload or {"question": "top edges today", "date": central_today_iso()}
    service = _INTELLIGENCE_STATE_SERVICE
    response = service.read_latest_response(normalized_payload, force_refresh=False)
    return _promote_board_contract_cards(response) if isinstance(response, dict) else response


def _get_cached_or_latest_response(payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    return get_latest_intelligence_cached_response(payload)


def _log_stage_timing(stage_name: str, duration_ms: float) -> None:
    """A completed stage's wall time, on the ONLY channel Render actually keeps.

    `print`, not `logger.info`, and the swap is the whole point of this
    function existing in its current form.

    MEASURED 2026-08-27, refresh-worker: a search of the Render logs API for
    `duration_ms` returns ONLY `[INTEL_TRACE]` lines (a different, already-print
    emitter) and a search for `board_publication` returns only the
    print-based CALLING/READY/RETURNED lines. This function's own payload -- a
    bare `{"duration_ms": ..., "stage": ...}` -- appears ZERO times. It has been
    called on every board build for months and has never produced a production
    log line, exactly as the comments at `_build_span_enter` and
    `candidate_building` both say.

    WHAT THAT COST: board-build compute measured 614-782s that night, of which
    the print-based `build_intelligence_overview` span accounted for 259-290s.
    The other ~350s -- more than half the cycle -- was attributable to nothing,
    because the four stages that would have named it (`candidate_building`,
    `board_publication`, `response_building`, `request_total`) all reported
    through here.

    The `[intelligence_state] STAGE_TIMING` prefix matches every other
    diagnostic in this module so one grep finds them together, and the fields
    are `key=value` rather than JSON for the same reason -- the surrounding
    lines are read by eye far more often than they are parsed.

    BOTH CHANNELS, and the logger call is NOT vestigial. `logger.info` is
    kept because `test_compute_response_reuses_source_cache_until_state_changes`
    asserts that `data_ingestion` appears among the LOGGED stages -- it captures
    the logger, not stdout. Dropping it turned that assertion into
    `'data_ingestion' not found in []`. The test encodes a real intent (stage
    timings must be observable to something), so the fix is to add the channel
    that reaches production, not to delete the one a test already depends on.

    NEVER RAISES. A timing line must not be able to kill the build it measures;
    that is the same rule `_build_span_enter` states for itself.
    """
    try:
        logger.info(json.dumps({"stage": stage_name, "duration_ms": round(duration_ms, 3)}, sort_keys=True, default=str))
    except Exception:
        pass
    try:
        print(
            f"[intelligence_state] STAGE_TIMING stage={stage_name} "
            f"duration_ms={round(float(duration_ms), 3)}",
            flush=True,
        )
    except Exception:
        pass


# #327. These three were the ORIGINAL of a pair, and the copy in
# scripts/run_refresh_worker.py silently lacked the persist half -- so the
# highest-memory stage on the service (`post_mlb_sim_tick`, max 1867.4MB) never
# reached the ring buffer that exists to catch exactly that. Extracted into
# syndicate/features/shared/memory_observability.py so there is one
# implementation; these remain as thin shims because `syndicate/blueprints/ops.py`
# imports `_diag_memory_dump_path` from this module by name.


def _diag_memory_dump_path() -> Path:
    from syndicate.features.shared.memory_observability import process_memory_checkpoint_path

    return process_memory_checkpoint_path()


def _diag_dump_checkpoint_to_disk(stage: str, payload: dict[str, Any]) -> None:
    from syndicate.features.shared.memory_observability import dump_process_memory_checkpoint

    dump_process_memory_checkpoint(stage, payload)


def _diag_log_all_process_memory(stage: str) -> None:
    from syndicate.features.shared.memory_observability import log_and_persist_process_memory

    log_and_persist_process_memory(stage)


# Treat this as a circuit breaker: check real, cheap (single cgroup file read,
# not full process enumeration) headroom before each expensive stage and bail
# out to an empty-but-valid pool (never cached -- see the `if
# pool["candidate_count"] > 0` cache guard below) the moment it's not safe,
# instead of letting the OS kill the whole process. A skipped cycle is far
# cheaper than a crash loop: the process stays warm and the next cycle gets a
# fresh attempt after this one's allocations are released.
#
# The floor must be the cost of the stage being guarded, not a round number.
# 900MB was set when refresh-worker's limit was 2GB and the largest measured
# stage transition was 350-450MB. Both changed: the container is 4GiB, and the
# stage this guard sits directly in front of -- build_intelligence_overview
# with force_refresh=True, skip_game_hydration=False -- has a TRANSIENT peak of
# ~1.9GB, which the end-of-stage sample cannot see because most of it is
# released again.
#
# Measured on refresh-worker 2026-08-07 across four boots (OOM-killed at 4GiB
# every ~3 minutes, 21 kills):
#   stage                     anon RSS
#   boot                          85MB
#   build_candidate_pool_start   302-2202MB   (ratchets across cycles in a boot)
#   post_pull_hot_artifacts     1638-2866MB
#   ...then the overview pass runs and container memory reaches 4096.0MB
# One instrumented cycle in full: post_pull 2223MB container -> soccer
# board_contract 4096.0MB -> back to 2091MB. A ~1873MB transient against a
# 900MB floor, so the guard cleared it every time and the kernel did not.
#
# This bounds the damage; it does not make the pass cheaper. Why the overview
# needs ~1.9GB, and why anon ratchets from 302MB to 2.8GB across cycles within
# a single boot, are both still open -- see docs/ai_context/todo.md.
_MIN_SAFE_MEMORY_HEADROOM_BYTES = 1900 * 1024 * 1024


def _release_freed_memory_to_os(reason: str) -> dict[str, Any] | None:
    # Import inside the call, matching every other memory_observability use in
    # this module: this is instrumentation-shaped code and must not turn an
    # import problem into a dead board loop.
    try:
        from syndicate.features.shared.memory_observability import release_freed_memory_to_os

        return release_freed_memory_to_os(reason)
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        print(f"[intelligence_state] MALLOC_TRIM_FAILED reason={reason} {type(exc).__name__}: {exc}", flush=True)
        return None


# THE LAYER 2 SHORTLIST'S OWN FLOOR. Deliberately NOT the 1900MB above.
#
# `_MIN_SAFE_MEMORY_HEADROOM_BYTES` is sized for build_intelligence_overview's
# ~1.9GB transient, and its own comment states the rule this constant follows:
# "the floor must be the cost of the stage being guarded, not a round number."
# The Layer 2 shortlist does not run that stage. It reads book-quote shards,
# builds a grid, enriches and ranks -- and its cost was measured rather than
# assumed, on refresh-worker 2026-08-14 across the four builds that completed
# between 14:43 and 14:51Z (post_candidate_building -> post_layer2_shortlist):
#
#     14:44:04 -> 14:44:31   27s   2126.9 -> 2154.2MB container   +27.3MB
#     14:46:27 -> 14:46:53   26s   2001.6 -> 2072.6MB             +71.1MB
#     14:48:33 -> 14:48:47   14s   2106.6 -> 2287.7MB            +181.2MB   (2 sports)
#     14:50:30 -> 14:50:57   27s   2115.8 -> 2185.3MB             +69.5MB
#
# COVERAGE, stated in the same sentence as the number because a partial
# measurement is a different answer and not a smaller one: four builds, one
# 8-minute window, one boot, sports mlb/nfl/soccer/wnba (the 14:48 sample is
# soccer/wnba only). It does NOT cover an October 7-sport slate. The span also
# INCLUDES the manifest loop that precedes the shortlist call, so it
# over-attributes rather than under-attributes -- the safe direction.
#
# 600MB is the largest observed delta (181MB) carried at ~3.3x margin. The
# margin is deliberately generous in RATIO and still small in ABSOLUTE terms,
# because the two errors are not symmetric: too high only costs board
# freshness on a cycle that was already refusing, while too low costs an OOM
# kill that takes the sims and every other loop in this process with it.
# `#241` is on record as a worker whose added periodic work caused a
# production restart loop. Raise this, never lower it, without a measurement
# that covers a wider slate than the four builds above.
_LAYER2_MIN_SAFE_HEADROOM_BYTES = 600 * 1024 * 1024


def _abort_if_memory_critical(stage: str, floor_bytes: int, *, token: str = "MEMORY_GUARD_ABORT") -> bool:
    """Shared guard body. `floor_bytes` is the cost of the stage being guarded.

    Split out of `_abort_build_candidate_pool_if_memory_critical` so a cheap
    stage can be gated on a cheap floor. The line carries `floor_mb` so a
    reader can tell WHICH guard refused -- with two floors live, a bare
    `MEMORY_GUARD_ABORT stage=...` no longer identifies the threshold that
    fired, and the whole point of the split is that they disagree.

    `token` IS A CROSS-LANE CONTRACT, NOT A FORMATTING CHOICE.
    `MEMORY_GUARD_ABORT` is a COUNTED quantity elsewhere in this repo: `#417`'s
    verification criterion (`.syndicate/lanes.md`, still open and unowned when
    this was written) is literally "count `MEMORY_GUARD_ABORT` on
    refresh-worker since 2026-08-13T18:05:38Z -- aborts ~0 with the board still
    building = the fix holds." A second guard emitting the same token under a
    DIFFERENT floor would have added its refusals to that count and read as
    that fix failing worse than it does. `scripts/diagnose_sim_pipeline.py` and
    `scripts/diagnose_betting_pipeline.py` match it by regex alternation and
    would have been skewed the same way.

    So: a new guard gets its OWN token, and the existing counter keeps
    measuring exactly what it measured before. Adding `floor_mb=` to the
    existing line is safe by the same audit -- every consumer matches the token
    by alternation, none parses positionally.
    """
    try:
        from syndicate.features.shared.memory_observability import memory_headroom_snapshot

        snapshot = memory_headroom_snapshot(floor_bytes)
    except Exception as exc:
        print(f"[intelligence_state] MEMORY_GUARD_CHECK_FAILED stage={stage} {type(exc).__name__}: {exc}", flush=True)
        return False
    if snapshot is None or snapshot.get("sufficient", True):
        return False
    print(
        f"[intelligence_state] {token} stage={stage} "
        f"floor_mb={floor_bytes // (1024 * 1024)} snapshot={snapshot}",
        flush=True,
    )
    try:
        import gc

        gc.collect()
    except Exception:
        pass
    return True


def _abort_build_candidate_pool_if_memory_critical(stage: str) -> bool:
    refused = _abort_if_memory_critical(stage, _MIN_SAFE_MEMORY_HEADROOM_BYTES)
    if refused:
        # Lane `heavy-build-memory-refusal`: EVERY heavy-build guard feeds the
        # self-restart count, not only `pre_source_state_fingerprint`. On
        # 2026-09-16 22:08-23:06Z builds passed that first guard and were refused
        # mid-build (`post_pull_hot_artifacts`, `post_collect_candidates_with_
        # fallback_merge`), which the count never saw, so the board stayed 60+
        # minutes stale with no recycle. The reset is `note_heavy_build_completed`
        # at the end of `_build_candidate_pool`. Recording must never change the
        # build's own path.
        try:
            from syndicate.features.shared.worker_recycle import note_heavy_build_refused

            note_heavy_build_refused(stage)
        except Exception:
            pass
    return refused



def _refresh_wnba_boxscores(selected_date: str, *, holds_ungraded_wnba: bool = False) -> None:
    """Produce the WNBA final boxscore artifact for `selected_date`, if needed.

    PER-DATE SKIP FIRST (lane wnba-boxscore-polling-per-date, 2026-11-17). A date
    the WNBA schedule lists NO game on is not asked about. In the offseason this
    pass asked web `final_player_boxscore?count_only=1` for today AND yesterday on
    every run, ~550-770 requests a day, all for slates with nothing on them. The
    decision is the DATE's (`wnba_slate_verdict`), never the sport's or season's:
      * an UNKNOWN schedule asks web exactly as before, and says why;
      * `holds_ungraded_wnba` -- the ledger holds an ungraded WNBA order on this
        date, which is evidence the slate HAD games -- always asks, and a schedule
        that disagrees is printed by name rather than believed.

    PLACED BESIDE `settle_orders` DELIBERATELY. `wnba_source/data/processed/
    boxscores_<date>.csv` is the only source that can tell WNBA settlement a
    game is OVER, and it had NO PRODUCER AT ALL -- every caller of the vendor's
    fetcher lived inside `vendor/*_betting_repo/` (deleted 2026-10-20), while
    `scripts/artifact_freshness.py:67` monitored the family for three months
    with nothing behind it. Coverage stopped 2026-05-24. A producer that lives
    somewhere else from its consumer is exactly how that happens, so this one
    does not.

    WHY SETTLEMENT NEEDS IT: `bet_status_wnba` hardcodes `is_final=False`
    because the LIVE box carries no game status, so an over that never crosses
    its line can never decide and ONLY WINNING OVERS SETTLE. Measured
    2026-08-25: Sonia Citron 1 rebound against over 3.5 and Georgia Amoore 3
    assists against over 3.5 are losses that can never be recorded, while
    Natasha Mack's over 7.5 graded within minutes.

    REBUILDS ONLY WHEN THE SLATE HAS MOVED. One scoreboard call says how many
    games are final; if the artifact already covers that many, nothing is
    fetched. That matters because this runs on every settlement pass (~3 min):
    a slate that finishes through the evening is picked up as each game ends,
    and a finished slate costs one cheap call thereafter rather than a full
    refetch forever.

    NEVER RAISES. Settlement failing because a producer failed would be a worse
    outcome than the gap this closes.
    """
    try:
        from scripts.build_wnba_boxscores import (
            artifact_relative_path,
            build_date,
            fetch_via_web,
            web_base_url,
        )
        from syndicate.features.shared.refresh_state_store import (
            data_root,
            read_text_file,
        )

        # THROUGH WEB, NOT ESPN. This ran here against ESPN directly first and
        # every attempt came back the same way:
        #
        #   WNBA_BOXSCORES_SCOREBOARD_FAILED date=2026-08-25
        #     HTTPError: HTTP Error 403: Forbidden
        #
        # ESPN refuses Render's egress; the identical call from a laptop
        # returned 3 games and 66 rows. Web is NOT refused --
        # `WNBA_LIVE_BOX_CAPTURED date=2026-08-25 games=3 players=66` is the
        # live capture making this hop successfully -- which is why
        # `capture_wnba_live_player_box.py` calls web rather than ESPN, and why
        # this does too.
        #
        # `count_only` is one scoreboard call and no per-event fetches, so the
        # every-3-minute gate stays cheap.
        try:
            from syndicate.features.wnba.slate_schedule import wnba_slate_verdict

            slate = wnba_slate_verdict(selected_date)
        except Exception as exc:  # noqa: BLE001 -- UNKNOWN: ask web, as before
            slate = None
            print(
                f"[intelligence_state] WNBA_BOXSCORES_SLATE_UNKNOWN date={selected_date}"
                f" reason=verdict_failed {type(exc).__name__}: {exc} -- asking web",
                flush=True,
            )
        if slate is not None and slate.skip:
            if not holds_ungraded_wnba:
                print(
                    f"[intelligence_state] WNBA_BOXSCORES_COUNT_SKIPPED date={selected_date}"
                    f" {slate.log_fields()} -- no request to web",
                    flush=True,
                )
                return
            print(
                f"[intelligence_state] WNBA_BOXSCORES_SCHEDULE_DISAGREES date={selected_date}"
                f" {slate.log_fields()} ledger=ungraded_wnba_orders -- asking web",
                flush=True,
            )
        elif slate is not None and slate.unknown:
            print(
                f"[intelligence_state] WNBA_BOXSCORES_SLATE_UNKNOWN date={selected_date}"
                f" {slate.log_fields()} -- asking web",
                flush=True,
            )
        base_url = web_base_url()
        try:
            final_games = int(
                (fetch_via_web(base_url, selected_date, count_only=True) or {}).get("games") or 0
            )
        except Exception as exc:  # noqa: BLE001
            print(
                f"[intelligence_state] WNBA_BOXSCORES_COUNT_FAILED"
                f" date={selected_date} base={base_url} {type(exc).__name__}: {exc}",
                flush=True,
            )
            return
        if not final_games:
            return

        covered = 0
        existing = read_text_file(data_root() / artifact_relative_path(selected_date))
        if existing:
            rows = [line for line in str(existing).splitlines()[1:] if line.strip()]
            covered = len({line.split(",", 1)[0].strip() for line in rows})
        if covered >= final_games:
            return

        print(
            f"[intelligence_state] WNBA_BOXSCORES_REBUILD date={selected_date}"
            f" final_games={final_games} covered={covered}",
            flush=True,
        )
        build_date(selected_date, base_url=base_url)
    except Exception as exc:  # noqa: BLE001
        print(
            f"[intelligence_state] WNBA_BOXSCORES_FAILED date={selected_date}"
            f" {type(exc).__name__}: {exc}",
            flush=True,
        )


def _profile_stage(stage_name: str, callback, *args, **kwargs):
    started_at = time.perf_counter()
    try:
        return callback(*args, **kwargs)
    finally:
        _log_stage_timing(stage_name, (time.perf_counter() - started_at) * 1000.0)


@dataclass
class IntelligenceSnapshot:
    key: str
    payload: dict[str, Any]
    response: dict[str, Any]
    computed_at: str
    source_fingerprint: str


class IntelligenceStateService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._execution_guard = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._running = False
        self._interval_seconds = max(10, _env_int("SYNDICATE_INTELLIGENCE_REFRESH_INTERVAL_SECONDS", 30))
        self._wait_timeout_seconds = 30
        self._max_snapshots = max(5, _env_int("SYNDICATE_INTELLIGENCE_MAX_SNAPSHOTS", 12))
        self._snapshots: OrderedDict[str, IntelligenceSnapshot] = OrderedDict()
        self._watched_payloads: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # #93 follow-up: which dates _ensure_default_board_window_watched has
        # queued and when, so today can be re-queued every cycle (matching
        # the pre-existing single-date-default cadence) while today+1/today+2
        # are throttled to SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS
        # -- near-future candidate pools change far less between odds ticks
        # than today's live-game state does, so re-building them every
        # interval would be pure multiplication of an already OOM-sensitive
        # call, not a real freshness gain. Process-local by design: a restart
        # simply re-queues everything on the next iteration, same as today.
        self._board_window_last_queued_at: dict[str, float] = {}
        self._pending_keys: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # Separate from _watched_payloads/_pending_keys above (which are keyed
        # by a hash of the whole request payload, incl. free-text "question" --
        # see _payload_key). This is the additive, date-only-keyed registry for
        # the canonical board-state rebuild (SYNDICATE_INTELLIGENCE_CANONICAL_BOARD_STATE),
        # deliberately not merged into the payload-keyed queue above.
        self._watched_board_dates: OrderedDict[str, str] = OrderedDict()
        # Confirmed live 2026-07-22: _build_intelligence_board_state
        # (sport="all", no limit -- the maximally broad request by design)
        # can run past 10 minutes for a single date. It used to be called
        # inline at the top of _background_loop, so that entire duration
        # also blocked the SAME loop's legacy queue processing -- the thing
        # that keeps the real, currently-served board fresh. Tracks the
        # one background drain thread so _drain_one_watched_board_date_async
        # can run it off the main loop without ever risking two overlapping
        # canonical builds.
        self._board_state_drain_thread: threading.Thread | None = None
        self._candidate_pools: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # How many full pools to keep. The default is `_max_snapshots`, i.e. the
        # behaviour this cache always had. Lane heavy-build-child-process sets it
        # low on refresh-worker to test whether this cache is what the main
        # process keeps after builds (19.7 MB of JSON per 09-14 pool, measured).
        self._candidate_pool_cache_max = max(1, _env_int("SYNDICATE_CANDIDATE_POOL_CACHE_MAX", self._max_snapshots))
        # Serialized size per cached pool, for CANDIDATE_POOL_CACHE only. Lane
        # heavy-build-child-process, hypothesis H-cache: the pool cache is
        # trimmed by COUNT, and nothing records what those entries weigh.
        self._candidate_pool_json_bytes: dict[str, int] = {}
        self._source_fingerprints: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._latest_key: str | None = None
        self._last_run_started_at: float = 0.0
        self._last_run_finished_at: float = 0.0
        self._last_run_key: str | None = None
        self._loaded_from_disk = False
        # Rate-limit stamp for the Layer 2 fast path. Set by BOTH the fast path
        # and the full build's own shortlist write, so a healthy cycle that
        # already produced a shortlist does not immediately get a second one --
        # the point is board age, not two independent schedules.
        # `#632`: PER DATE, not per instance. This was a single float, and the
        # loop drains one payload -- one DATE -- per iteration, so a heavy build
        # for 2026-09-07 silenced the fast path for 2026-09-08 and vice versa.
        # MEASURED on refresh-worker 2026-09-08: `LAYER2_FAST_REFRESH` appears
        # ZERO times in 2h26m of logs while `GAME_CHIPS_PUBLISHED` appears 18
        # times, because heavy builds alternated the two dates every 10-20 min
        # and kept the shared clock permanently fresh. The fast path was inert.
        self._layer2_fast_refresh_at: dict[str, float] = {}
        # `layer2-prior-date-live-carryover`: per DATE, how much of it was still
        # in play at its last shortlist build (`_shortlist_live_signal`). This
        # is what lets a date that has rolled out of the board window keep
        # rebuilding while a game on it is live. Process-local on purpose: after
        # a restart the entry is absent, which the carryover reads as UNKNOWN and
        # answers with one build to learn, not with silence.
        self._layer2_live_signal: dict[str, dict[str, Any]] = {}
        self._layer2_carryover_last_logged: tuple[str, str] | None = None
        self._app: Flask | None = None

    def _artifact_signature(self, relative_path: str | None) -> dict[str, Any]:
        path_text = str(relative_path or "").strip()
        if not path_text:
            return {"path": "", "exists": False, "size": None, "mtime_ns": None}
        path = Path(path_text)
        if not path.is_absolute():
            path = REPO_ROOT / path
        try:
            stat_result = path.stat()
        except OSError:
            return {"path": path_text, "exists": False, "size": None, "mtime_ns": None}
        return {
            "path": path_text,
            "exists": True,
            "size": int(stat_result.st_size),
            "mtime_ns": int(stat_result.st_mtime_ns),
        }

    def _sport_manifest_signature(self, sport_slug: str, selected_date: str | None = None) -> dict[str, Any]:
        manifest_path = reports_root() / "manifests" / f"{str(sport_slug or '').strip().lower()}.json"
        signature = self._artifact_signature(str(manifest_path))
        manifest = read_json_file(manifest_path)
        if isinstance(manifest, dict):
            signature.update(
                {
                    "sport": str(manifest.get("sport") or "").strip().lower(),
                    "last_updated": str(manifest.get("last_updated") or "").strip(),
                    "status": str(manifest.get("status") or "").strip().lower(),
                    "artifact_path_count": len(manifest.get("artifact_paths") or []) if isinstance(manifest.get("artifact_paths"), list) else 0,
                }
            )
        signature["odds_history"] = self._odds_history_signature(sport_slug, selected_date)
        return signature

    def _odds_history_signature(self, sport_slug: str, selected_date: str | None = None) -> dict[str, Any]:
        shard_key = resolve_current_shard_key(sport_slug, selected_date or central_today_iso())
        candidate_paths = self._odds_history_paths_for_sport(sport_slug, shard_key)
        active_path: Path | None = None
        active_payload: dict[str, Any] | None = None
        for candidate_path in candidate_paths:
            payload = read_json_file(candidate_path)
            if isinstance(payload, dict):
                active_path = candidate_path
                active_payload = payload
                break

        if active_payload is None:
            return {
                "path": None,
                "exists": False,
                "payload_hash": None,
                "updated_at": None,
                "market_count": 0,
            }

        canonical_payload = json.dumps(active_payload, sort_keys=True, separators=(",", ":"), default=str)
        markets = active_payload.get("markets") if isinstance(active_payload.get("markets"), dict) else {}
        market_count = len(markets) if isinstance(markets, dict) else 0
        return {
            "path": str(active_path) if active_path is not None else None,
            "exists": True,
            "payload_hash": hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest(),
            "updated_at": str(active_payload.get("updated_at") or "").strip() or None,
            "market_count": int(market_count),
        }

    def _layer2_fast_refresh_seen(self, selected_date: str) -> float:
        """When this DATE last had a shortlist refresh, heavy or fast. `#632`."""
        stamps = getattr(self, "_layer2_fast_refresh_at", None)
        if not isinstance(stamps, dict):
            # Tolerate the pre-`#632` float across a hot reload rather than
            # raising: an unreadable stamp must read as "never refreshed", which
            # is the SAFE direction here (it permits a refresh, it cannot skip
            # one).
            return 0.0
        try:
            return float(stamps.get(str(selected_date or ""), 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def _mark_layer2_fast_refresh(self, selected_date: str, when: float) -> None:
        """Record a refresh for ONE date, and keep the map bounded. `#632`."""
        key = str(selected_date or "").strip()
        if not key:
            return
        stamps = getattr(self, "_layer2_fast_refresh_at", None)
        if not isinstance(stamps, dict):
            stamps = {}
            self._layer2_fast_refresh_at = stamps
        stamps[key] = float(when)
        # The board window is a handful of dates; this cannot grow without
        # bound, but a long-lived worker crossing many midnights would still
        # accumulate. Drop the oldest rather than let a date map outlive its
        # usefulness.
        if len(stamps) > 16:
            for stale_key in sorted(stamps, key=lambda k: stamps[k])[:len(stamps) - 16]:
                stamps.pop(stale_key, None)

    def _note_layer2_live_signal(self, selected_date: str, shortlist: Any) -> dict[str, Any]:
        """Remember how much of THIS date was live at its last good build."""
        signal = _shortlist_live_signal(shortlist)
        key = str(selected_date or "").strip()
        if not key:
            return signal
        signals = getattr(self, "_layer2_live_signal", None)
        if not isinstance(signals, dict):
            signals = {}
            self._layer2_live_signal = signals
        signals[key] = {**signal, "at": time.time()}
        if len(signals) > 16:
            for stale_key in sorted(signals, key=lambda k: signals[k].get("at") or 0.0)[: len(signals) - 16]:
                signals.pop(stale_key, None)
        return signal

    def _layer2_carryover_decision(self, now: datetime | None = None) -> tuple[str | None, str, dict[str, Any]]:
        """(prior date to rebuild or None, reason, detail for the log line).

        Rebuilds while the prior date's LAST build had live rows or live chips.
        No build of that date in this process (a restart) is UNKNOWN and earns
        one build to learn -- the permissive answer here costs one build, while
        the other answer is exactly the frozen board this exists to prevent.
        """
        moment = now or central_now()
        prior = (moment.date() - timedelta(days=1)).isoformat()
        midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        hours = (moment - midnight).total_seconds() / 3600.0
        max_hours = _layer2_carryover_max_hours()
        detail: dict[str, Any] = {"date": prior, "hours_since_roll": round(hours, 2), "max_hours": max_hours}
        if max_hours <= 0:
            return None, "disabled", detail
        if hours >= max_hours:
            return None, "past_cap", detail
        signals = getattr(self, "_layer2_live_signal", None)
        signal = signals.get(prior) if isinstance(signals, dict) else None
        if not isinstance(signal, Mapping):
            return prior, "unknown_since_restart", detail
        detail["live_rows"] = signal.get("live_rows")
        detail["chips_live"] = signal.get("chips_live")
        if int(signal.get("live_rows") or 0) > 0 or int(signal.get("chips_live") or 0) > 0:
            return prior, "live_at_last_build", detail
        return None, "nothing_live_at_last_build", detail

    def _log_layer2_carryover(
        self, prior: str, decision: str, reason: str, detail: Mapping[str, Any], *, once: bool
    ) -> None:
        """One line per (date, decision, reason) change when `once`; always otherwise.

        The carryover is consulted on EVERY loop pass (~30 s when idle), so a line
        per pass would bury the lines that matter. Both branches still log -- a
        skip nobody can see cannot be told apart from a carryover never wired.
        """
        key = (str(prior or ""), f"{decision}:{reason}")
        if once and getattr(self, "_layer2_carryover_last_logged", None) == key:
            return
        self._layer2_carryover_last_logged = key
        extras = " ".join(f"{name}={value}" for name, value in detail.items() if name != "date")
        print(
            f"[intelligence_state] LAYER2_CARRYOVER date={prior} decision={decision} reason={reason} {extras}".rstrip(),
            flush=True,
        )

    def _maybe_carry_over_prior_date_layer2(self) -> dict[str, Any] | None:
        """Rebuild the PRIOR Central date's Layer 2 shortlist while a game on it is live.

        Called once per background-loop pass. Never queues a payload (see
        `_LAYER2_CARRYOVER_DEFAULT_MAX_HOURS` for why not). Checks the fast path's
        own rate limit BEFORE any IO, then yields to a deploy drain, a resident
        MLB sim and a board build holding the execution guard -- and holds that
        guard itself while building, so the MLB sim launcher sees the pipeline
        busy exactly as it does for a board build.
        """
        prior, reason, detail = self._layer2_carryover_decision()
        if prior is None:
            self._log_layer2_carryover(str(detail.get("date") or ""), "skip", reason, detail, once=True)
            return None
        last = self._layer2_fast_refresh_seen(prior)
        if last and (time.time() - last) < _layer2_fast_refresh_min_interval_seconds():
            self._log_layer2_carryover(prior, "wait", "rate_limited", detail, once=True)
            return None
        hold: str | None = None
        try:
            from syndicate.features.shared.deploy_drain import drain_hold_reason

            hold = drain_hold_reason() or None
        except Exception:
            hold = None
        if hold is None and _mlb_sim_subprocess_running():
            hold = "sim_subprocess_resident"
        if hold is not None:
            self._log_layer2_carryover(prior, "wait", str(hold), detail, once=True)
            return None
        if not self._execution_guard.acquire(blocking=False):
            self._log_layer2_carryover(prior, "wait", "board_build_in_flight", detail, once=True)
            return None
        started = time.time()
        try:
            shortlist = self._refresh_layer2_shortlist_only(prior)
        finally:
            self._execution_guard.release()
        if shortlist is None:
            # Refused by its own floor or failed; the fast path names which.
            self._log_layer2_carryover(prior, "wait", "fast_path_declined", detail, once=True)
            return None
        signal = _shortlist_live_signal(shortlist)
        self._log_layer2_carryover(
            prior,
            "built",
            reason,
            {
                **detail,
                "rows": len(shortlist.get("rows") or []),
                "live_rows_now": signal.get("live_rows"),
                "chips_live_now": signal.get("chips_live"),
                "elapsed_s": round(time.time() - started, 2),
            },
            once=False,
        )
        return shortlist

    def _refresh_today_layer2_on_cadence(self) -> str:
        """Refresh TODAY's Layer 2 shortlist at the top of a loop tick when it is stale.

        Lane `web-restart-healthz` `[2026-10-07]`, user decision ("go ahead with #1").
        Today's shortlist used to be written only mid-way through each full board
        build (10-80 min on the fleet that day) and around the hourly next-day
        build. This runs the same shortlist-only path (~90 s) whenever today's is
        older than SYNDICATE_LAYER2_TODAY_REFRESH_SECONDS (default 300; 0 = off),
        with the same holds as the carry-over path: deploy drain, a resident MLB
        sim, and the execution guard taken NON-blocking (a build in flight wins).
        The fast path keeps its own rate limit and memory floor.

        Returns "yes" / "no" / "fresh" / "held:<why>" / "disabled". Never raises.
        One `LAYER2_TODAY_CADENCE` line when it acts or is held, none when fresh.
        """
        try:
            limit = _layer2_today_refresh_seconds()
            if limit <= 0:
                return "disabled"
            today = central_today_iso()
            seen = self._layer2_fast_refresh_seen(today)
            age = (time.time() - seen) if seen else None
            if age is not None and age < limit:
                return "fresh"
            hold: str | None = None
            try:
                from syndicate.features.shared.deploy_drain import drain_hold_reason

                hold = drain_hold_reason() or None
            except Exception:
                hold = None
            if hold is None and _mlb_sim_subprocess_running():
                hold = "sim_subprocess_resident"
            if hold is None and not self._execution_guard.acquire(blocking=False):
                hold = "board_build_in_flight"
            elif hold is None:
                started = time.time()
                try:
                    shortlist = self._refresh_layer2_shortlist_only(today)
                finally:
                    self._execution_guard.release()
                ran = "yes" if shortlist is not None else "no"
                print(
                    f"[intelligence_state] LAYER2_TODAY_CADENCE today={today} ran={ran} "
                    f"age_before_s={'none' if age is None else format(age, '.0f')} limit_s={limit} "
                    f"elapsed_s={time.time() - started:.1f}",
                    flush=True,
                )
                return ran
            print(
                f"[intelligence_state] LAYER2_TODAY_CADENCE today={today} ran=held reason={hold} "
                f"age_before_s={'none' if age is None else format(age, '.0f')} limit_s={limit}",
                flush=True,
            )
            return f"held:{hold}"
        except Exception as exc:  # pragma: no cover - must never take the loop down
            print(f"[intelligence_state] LAYER2_TODAY_CADENCE_FAILED error={type(exc).__name__}: {exc}", flush=True)
            return "no"

    def _refresh_today_layer2_around_next_day_build(self, build_date: str | None, phase: str) -> str:
        """Write TODAY's Layer 2 shortlist right before and right after a NEXT-DAY board build.

        Lane `layer2-today-next-day-starvation`, option A (user 2026-09-18).

        WHY. This loop builds one board date per pass, and today's shortlist is
        normally written at the END of a today build. A next-day build that lands
        in that interval stretches the gap by its whole duration. Measured on
        refresh-worker: 18 of 23 gaps over 25 min between today's writes had a
        next-day build inside (floor 1200 s, 09-16/17), and a floor of 3600 s
        left 17 (09-17/18, `deploys.md` 2026-09-18 18:12Z) because each next-day
        build got longer (median 10 -> 19 min, up to 39). Throttling next-day
        builds does not help; writing today's shortlist around them does.

        HOW. `before`: only if today's shortlist (heavy or fast, per
        `_layer2_fast_refresh_seen`) is at least
        SYNDICATE_LAYER2_AROUND_NEXT_DAY_MIN_AGE_SECONDS old (default 600) -- a
        today build that just finished needs no second write. `after`:
        unconditional; the fast path's own minimum interval and its
        `LAYER2_GUARD_SKIP` memory floor still decide. Both yield to a deploy
        drain. The caller holds the execution guard, so the MLB sim launcher sees
        the pipeline busy, exactly as for the build itself.

        Returns "yes" / "no" (the fast path declined or failed) / "skipped" /
        "not_next_day". Never raises. One `LAYER2_AROUND_NEXT_DAY` line per
        next-day phase. Off: SYNDICATE_LAYER2_AROUND_NEXT_DAY_ENABLED=0.
        """
        try:
            today = central_today_iso()
            build = str(build_date or "").strip()
            # ISO dates compare as strings; only a date AFTER today is a next-day build.
            if not build or build <= today:
                return "not_next_day"
            seen = self._layer2_fast_refresh_seen(today)
            age = (time.time() - seen) if seen else None
            reason = ""
            if not _env_bool("SYNDICATE_LAYER2_AROUND_NEXT_DAY_ENABLED", default=True):
                reason = "disabled"
            elif phase == "before" and age is not None and age < max(
                0, _env_int("SYNDICATE_LAYER2_AROUND_NEXT_DAY_MIN_AGE_SECONDS", 600)
            ):
                reason = "fresh"
            else:
                try:
                    from syndicate.features.shared.deploy_drain import drain_hold_reason

                    hold = drain_hold_reason() or None
                except Exception:
                    hold = None
                if hold:
                    reason = f"drain:{hold}"
            if reason:
                ran = "skipped"
            else:
                shortlist = self._refresh_layer2_shortlist_only(today)
                ran = "yes" if shortlist is not None else "no"
            print(
                f"[intelligence_state] LAYER2_AROUND_NEXT_DAY phase={phase} today={today} build_date={build} "
                f"age_s={'none' if age is None else format(age, '.0f')} ran={ran}"
                + (f" reason={reason}" if reason else ""),
                flush=True,
            )
            return ran
        except Exception as exc:  # pragma: no cover - must never take the loop down
            print(f"[intelligence_state] LAYER2_AROUND_NEXT_DAY_FAILED phase={phase} error={type(exc).__name__}: {exc}", flush=True)
            return "no"

    def _refresh_layer2_shortlist_only(self, selected_date: str | None) -> dict[str, Any] | None:
        """Rebuild and persist JUST the Layer 2 shortlist, off the heavy path.

        WHY THIS EXISTS -- measured on refresh-worker 2026-08-14, 11:39-14:39Z,
        live commit `2e4e2544` re-read in the same run:

            146  MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint
              5  completed board builds

        96.7% of board cycles were refused before doing any work at all, by a
        guard sized for `build_intelligence_overview`. The longest stretch with
        no `LAYER2_SHORTLIST` line was **104.7 minutes** (12:44:20 -> 14:29:00Z).
        That is the stale board: rows whose games had started, still served,
        because the process that would have dropped them never ran.

        THE SHORTLIST DOES NOT READ WHAT THAT GUARD PROTECTS. It needs the date
        and the sports with a manifest -- not `overview`, not the candidate
        pool, not `_collect_candidates`. The strongest evidence is production's
        own: on 3 of those 5 completed builds the Layer 1 pool returned
        `count=0` while `LAYER2_SHORTLIST` returned 256 rows from 13,665
        opportunities on the same cycle.

        WHAT THIS IS NOT. It does not lower either existing floor and it does
        not run the overview. The expensive path stays refused exactly as often
        as before; this only stops the cheap path being refused WITH it.

        THE PULL IS NOT OPTIONAL. `read_book_quotes` reads this service's own
        disk, and the quotes are captured by live-odds-worker -- so without
        `pull_hot_artifacts` the shortlist would rebuild on schedule against
        prices that never move, which is a WORSE failure than a stale board
        because it looks fresh. Confirmed in `artifact_publisher`: book_quotes
        reach this worker only through that call's explicit path list.

        Never raises. Returns the shortlist it wrote, or None if it did not run.
        """
        normalized_date = str(selected_date or "").strip()
        if not normalized_date:
            return None
        if not _env_bool("SYNDICATE_LAYER2_FAST_REFRESH_ENABLED", default=True):
            return None
        # WORKER-ONLY, enforced by the same authority `_build_candidate_pool`
        # uses rather than a second copy of the test. `_compute_board_publication_
        # response` has TWO callers -- the background loop AND
        # `run_intelligence_query`, which does execute in a live request on web
        # when the loop flag is off (it is: `SYNDICATE_ENABLE_INTELLIGENCE_STATE_
        # BACKGROUND_LOOP=false` on the live web service). Without this, a web
        # request that happened to hit the memory-guard branch would pull
        # artifacts and rebuild a shortlist inside a 2GB container with an OOM
        # history -- the exact shape of `#98`.
        #
        # Caught, not propagated: this method's contract is that it never
        # raises, and a refusal here is a correct skip rather than a failure of
        # the publication it sits inside.
        try:
            from syndicate.features.shared.request_path_guard import refuse_if_compute_in_request_path

            refuse_if_compute_in_request_path("layer2_fast_refresh")
        except Exception as exc:
            print(f"[intelligence_state] LAYER2_FAST_REFRESH_SKIPPED reason={type(exc).__name__}", flush=True)
            return None
        # Rate limit, in front of the memory guard rather than behind it: the
        # loop tick is ~71s and the shortlist stage measured 14-27s, so an
        # ungated fast path would run at a ~30% duty cycle on a worker that is
        # already the memory-constrained service. At the 300s default it is
        # ~8%, which is comfortably below the 498.7s/3h (4.6%) the Layer 1
        # collection was already spending, and still caps board age at ~5min
        # against the 104.7min measured.
        min_interval = _layer2_fast_refresh_min_interval_seconds()
        now = time.time()
        last = self._layer2_fast_refresh_seen(normalized_date)
        if last and (now - last) < min_interval:
            return None
        # ITS OWN floor, not the overview's. See _LAYER2_MIN_SAFE_HEADROOM_BYTES.
        _release_freed_memory_to_os("pre_layer2_fast_refresh_guard")
        # Own token -- see `_abort_if_memory_critical`. `#417`'s open
        # verification counts bare `MEMORY_GUARD_ABORT` and must not pick this
        # guard's refusals up as that guard's.
        if _abort_if_memory_critical(
            "layer2_fast_refresh", _LAYER2_MIN_SAFE_HEADROOM_BYTES, token="LAYER2_GUARD_SKIP"
        ):
            return None
        self._mark_layer2_fast_refresh(normalized_date, now)
        started = time.time()
        try:
            from syndicate.features.shared.artifact_publisher import pull_hot_artifacts

            pull_hot_artifacts(date_str=normalized_date)
        except Exception as exc:
            # Same contract as the heavy path's pull: a network blip means this
            # cycle reads slightly older quotes, not that the board stops.
            print(f"[intelligence_state] LAYER2_FAST_PULL_FAILED error={exc}", flush=True)
        try:
            from pipeline.layer2_shortlist import build_layer2_shortlist

            manifests = self._available_sport_manifests(normalized_date)
            shortlist = build_layer2_shortlist(normalized_date, list(manifests.keys()))
        except Exception as exc:
            print(f"[intelligence_state] LAYER2_FAST_REFRESH_FAILED error={type(exc).__name__}: {exc}", flush=True)
            return None
        try:
            write_layer2_shortlist(normalized_date, shortlist)
        except Exception as exc:
            print(f"[intelligence_state] LAYER2_FAST_REFRESH_WRITE_FAILED error={exc}", flush=True)
            return None
        # ON THE SUCCESS PATH, not only the failure path. The ledger records a
        # deploy whose only discriminator was emitted inside an abort branch,
        # so a working fix left it permanently silent and "working" and "never
        # ran" produced identical evidence. `rows` and `considered` here are
        # what makes this path's liveness readable, and they are what the
        # verification query counts.
        # AFTER the write, so a slow or failing join can never cost the board its
        # rebuild. Lane `kalshi-nfl-quote-gap`: this path is what runs when the
        # heavy build is refused, and Kalshi capture used to live only there.
        _kalshi_capture = _layer2_fast_kalshi_capture(normalized_date, shortlist)
        _live_signal = self._note_layer2_live_signal(normalized_date, shortlist)
        print(
            f"[intelligence_state] LAYER2_FAST_REFRESH date={normalized_date} "
            f"rows={len(shortlist.get('rows') or [])} "
            f"live_rows={_live_signal.get('live_rows')} chips_live={_live_signal.get('chips_live')} "
            f"considered={shortlist.get('opportunities_considered')} "
            f"before_board_date={shortlist.get('rows_before_board_date')} "
            f"sports={shortlist.get('active_sports')} "
            f"kalshi_capture={_kalshi_capture} "
            f"elapsed_s={round(time.time() - started, 2)}",
            flush=True,
        )
        _diag_log_all_process_memory("post_layer2_fast_refresh")
        _release_freed_memory_to_os("post_layer2_fast_refresh")
        return shortlist

    def _available_sport_manifests(self, selected_date: str | None) -> OrderedDict[str, dict[str, Any]]:
        # Root-caused 2026-07-25: this only ever reads sport.get("slug") below,
        # but was calling build_intelligence_status -- which, unlike this
        # method's other overview call sites, was never given
        # skip_game_hydration=True, so it ran a full home-page card hydration
        # pass (both lanes, every sport) just to list sport slugs. Confirmed
        # live: this was the dominant cost of the ~3-minute gap between
        # _build_candidate_pool's post_candidate_building and
        # post_pool_assembled checkpoints, called on every single manifest
        # loop even after the source-fingerprint and simulation-context fixes
        # landed. Same fix shape as _source_state_fingerprint's own
        # build_intelligence_status calls.
        overview = _profile_stage("data_ingestion", build_intelligence_overview, selected_date=selected_date, force_refresh=False, skip_game_hydration=True)
        manifests: OrderedDict[str, dict[str, Any]] = OrderedDict()
        # #288. A sport dropped here contributes nothing to the pool, and the
        # loop in _build_candidate_pool that consumes this dict is the ONLY
        # place candidates are matched to a sport -- so a candidate whose sport
        # has no manifest is discarded with no iteration ever touching it.
        #
        # That was invisible. "This sport has no manifest" and "this sport has
        # no games" produced the identical observable: absent from by_sport,
        # zero candidates, no warning. Measured 2026-08-08, twelve consecutive
        # scoring cycles carried only mlb/soccer/wnba out of eight configured
        # sports, and establishing WHY for each of the other five took a
        # cross-provider audit that this one line would have shortcut.
        #
        # One line per build, only when something is actually skipped -- not
        # one per sport, and nothing at all on a fully-manifested slate.
        skipped: list[str] = []
        for sport in overview if isinstance(overview, list) else []:
            if not isinstance(sport, dict):
                continue
            sport_slug = str(sport.get("slug") or "").strip().lower()
            if not sport_slug or sport_slug in manifests:
                continue
            manifest_path = reports_root() / "manifests" / f"{sport_slug}.json"
            manifest = read_json_file(manifest_path)
            if not isinstance(manifest, dict):
                skipped.append(sport_slug)
                continue
            manifests[sport_slug] = manifest
        if skipped:
            print(
                f"[intelligence_state] MANIFEST_GATE_SKIPPED_SPORTS date={selected_date} "
                f"skipped={','.join(sorted(skipped))} kept={','.join(manifests.keys()) or '-'}",
                flush=True,
            )
        return manifests

    @staticmethod
    def _merge_candidate_pools(candidate_pools: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        for sport_candidates in candidate_pools.values():
            for candidate in sport_candidates:
                if isinstance(candidate, Mapping):
                    merged.append(dict(candidate))
        return sorted(merged, key=lambda candidate: _numeric_hint(candidate.get("score")) or 0.0, reverse=True)

    @staticmethod
    def _candidate_numeric_value(candidate: dict[str, Any], *keys: str) -> float | None:
        for key in keys:
            value = candidate.get(key)
            if value is None or isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                return float(value)
            text = str(value).strip()
            if not text:
                continue
            try:
                return float(text.replace("%", ""))
            except Exception:
                continue
        return None

    @staticmethod
    def _candidate_timestamp_value(candidate: dict[str, Any]) -> float | None:
        for key in ("updated_epoch", "timestamp_epoch"):
            value = candidate.get(key)
            if isinstance(value, (int, float)):
                return float(value)
            try:
                text = str(value or "").strip()
                if text:
                    return float(text)
            except Exception:
                pass
        for key in ("updated_at", "last_updated", "last_updated_at", "timestamp", "generated_at", "created_at"):
            text = str(candidate.get(key) or "").strip()
            if not text:
                continue
            normalized = text.replace("Z", "+00:00")
            try:
                return datetime.fromisoformat(normalized).timestamp()
            except Exception:
                continue
        return None

    @classmethod
    def _rank_fallback_candidates(cls, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        def sort_key(candidate: dict[str, Any]) -> tuple[float, float, float, float]:
            score = cls._candidate_numeric_value(
                candidate,
                "score",
                "adjusted_score",
                "source_summary_score",
                "ev_current",
                "expected_value",
                "normalized_edge",
                "edge",
            )
            confidence = cls._candidate_numeric_value(
                candidate,
                "confidence",
                "model_probability",
                "implied_probability",
            )
            timestamp = cls._candidate_timestamp_value(candidate)
            return (
                1.0 if score is not None else 0.0,
                float(score or 0.0),
                float(confidence or 0.0),
                float(timestamp or 0.0),
            )

        return sorted((dict(candidate) for candidate in candidates if isinstance(candidate, Mapping)), key=sort_key, reverse=True)

    def _odds_history_roots_for_sport(self, sport_slug: str) -> list[Path]:
        return odds_history_roots_for_sport(sport_slug)

    def _odds_history_paths_for_sport(self, sport_slug: str, shard_key: str) -> list[Path]:
        return odds_history_paths_for_sport(sport_slug, shard_key)

    def _load_odds_history_payload_for_sport(self, sport_slug: str, shard_key: str) -> dict[str, Any] | None:
        return load_odds_history_payload_for_sport(sport_slug, shard_key)

    @staticmethod
    def _odds_history_market_states(payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
        if not isinstance(payload, dict):
            return {}
        markets = payload.get("markets")
        if isinstance(markets, dict) and markets:
            return {str(key): value for key, value in markets.items() if isinstance(value, dict)}
        states: dict[str, dict[str, Any]] = {}
        for key, value in payload.items():
            if key in {"sport", "date", "updated_at", "history_limit", "markets"}:
                continue
            if isinstance(value, dict) and isinstance(value.get("history"), list):
                states[str(key)] = value
        return states

    def _odds_history_payloads_by_sport(self, overview: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        payloads: dict[str, dict[str, Any]] = {}
        for sport in overview:
            if not isinstance(sport, dict):
                continue
            slug = str(sport.get("slug") or "").strip().lower()
            if not slug or slug in payloads:
                continue
            shard_key = _shard_key_from_context_label(slug, str(sport.get("context_label") or ""))
            payload = self._load_odds_history_payload_for_sport(slug, shard_key)
            if isinstance(payload, dict):
                payloads[slug] = payload
        return payloads

    def _source_state_fingerprint_from_status(self, status: dict[str, Any], selected_date: str | None) -> str:
        refresh_status = status.get("refresh_status") if isinstance(status.get("refresh_status"), dict) else {}
        refresh_manifest = refresh_status.get("refresh_status", {}).get("manifest") if isinstance(refresh_status.get("refresh_status"), dict) else {}
        refresh_runtime = refresh_status.get("refresh_status", {}).get("runtime") if isinstance(refresh_status.get("refresh_status"), dict) else {}
        refresh_artifacts = refresh_status.get("refresh_status", {}).get("artifacts") if isinstance(refresh_status.get("refresh_status"), dict) else {}
        sports_payload: list[dict[str, Any]] = []
        for sport in status.get("sports") if isinstance(status.get("sports"), list) else []:
            if not isinstance(sport, dict):
                continue
            artifact_signatures = []
            for artifact in sport.get("artifacts") if isinstance(sport.get("artifacts"), list) else []:
                if not isinstance(artifact, dict):
                    continue
                artifact_signatures.append(
                    {
                        "label": str(artifact.get("label") or "").strip(),
                        **self._artifact_signature(str(artifact.get("path") or "").strip()),
                        "tracked": bool(artifact.get("tracked")),
                        "inside_repo": bool(artifact.get("inside_repo")),
                    }
                )
            advanced_signatures = []
            for advanced_input in sport.get("advanced_inputs") if isinstance(sport.get("advanced_inputs"), list) else []:
                if not isinstance(advanced_input, dict):
                    continue
                advanced_signatures.append(
                    {
                        "label": str(advanced_input.get("label") or "").strip(),
                        **self._artifact_signature(str(advanced_input.get("path") or "").strip()),
                        "exists": bool(advanced_input.get("exists")),
                        "tracked": bool(advanced_input.get("tracked")),
                        "inside_repo": bool(advanced_input.get("inside_repo")),
                    }
                )
            sports_payload.append(
                {
                    "slug": str(sport.get("slug") or "").strip().lower(),
                    "name": str(sport.get("name") or "").strip(),
                    "context_label": str(sport.get("context_label") or "").strip(),
                    "data_health": str(sport.get("data_health") or "").strip(),
                    "active_today": bool(sport.get("active_today")),
                    "tracked_ready": bool(sport.get("tracked_ready")),
                    "advanced_ready": bool(sport.get("advanced_ready")),
                    "advanced_gate": sport.get("advanced_gate") if isinstance(sport.get("advanced_gate"), dict) else {},
                    "data_warnings": [str(item).strip() for item in (sport.get("data_warnings") or []) if str(item).strip()],
                    "artifacts": artifact_signatures,
                    "advanced_inputs": advanced_signatures,
                    "odds_history": self._odds_history_signature(str(sport.get("slug") or "")),
                }
            )
        payload = {
            "selected_date": status.get("selected_date") or selected_date,
            "refresh_run": {
                "run_stamp": refresh_manifest.get("runStamp") if isinstance(refresh_manifest, dict) else None,
                "state": refresh_manifest.get("state") if isinstance(refresh_manifest, dict) else None,
                "finished_at": refresh_manifest.get("finishedAt") if isinstance(refresh_manifest, dict) else None,
                "runtime_state": refresh_runtime.get("state") if isinstance(refresh_runtime, dict) else None,
                "runtime_detail": refresh_runtime.get("detail") if isinstance(refresh_runtime, dict) else None,
                "artifacts": {
                    key: {
                        "exists": bool(value.get("exists")),
                        "path": str(value.get("path") or ""),
                        "size": value.get("size"),
                        "payload_hash": hashlib.sha256(json.dumps(value.get("payload"), sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest() if value.get("payload") is not None else None,
                    }
                    for key, value in refresh_artifacts.items()
                    if isinstance(value, dict)
                },
            },
            "tracked_summary": status.get("tracked_summary") if isinstance(status.get("tracked_summary"), dict) else {},
            "advanced_summary": status.get("advanced_summary") if isinstance(status.get("advanced_summary"), dict) else {},
            "readiness_gate": status.get("readiness_gate") if isinstance(status.get("readiness_gate"), dict) else {},
            "sport_manifests": [
                self._sport_manifest_signature(str(sport.get("slug") or ""), selected_date)
                for sport in sports_payload
                if isinstance(sport, dict) and str(sport.get("slug") or "").strip()
            ],
            "sports": sports_payload,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _load_cached_status_payload(self, selected_date: str | None) -> dict[str, Any] | None:
        payload = read_json_file(STATUS_CACHE_PATH)
        if not isinstance(payload, dict):
            return None
        if str(payload.get("selected_date") or "").strip() != str(selected_date or "").strip():
            return None
        try:
            cached_at = float(payload.get("cached_at") or 0.0)
        except Exception:
            return None
        if cached_at <= 0.0 or (time.time() - cached_at) > float(self._interval_seconds):
            return None
        status = payload.get("status")
        return dict(status) if isinstance(status, dict) else None

    def _source_state_stamp(self, selected_date: str | None) -> str:
        sports = []
        if self._app is not None:
            with self._app.app_context():
                sports = current_app.config.get("SYNDICATE_SPORTS", [])
        if not sports:
            manifests_root = reports_root() / "manifests"
            if manifests_root.exists():
                sports = [
                    {"slug": path.stem}
                    for path in sorted(manifests_root.glob("*.json"))
                    if path.is_file()
                ]
        payload = {
            "selected_date": str(selected_date or "").strip(),
            "sports": [],
        }
        for sport in sports if isinstance(sports, list) else []:
            if not isinstance(sport, dict):
                continue
            slug = str(sport.get("slug") or "").strip().lower()
            if not slug:
                continue
            payload["sports"].append({"slug": slug, **self._sport_manifest_signature(slug, selected_date)})
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _source_state_fingerprint(self, selected_date: str | None) -> str:
        cache_key = self._source_state_stamp(selected_date)
        with self._condition:
            cached_fingerprint = self._source_fingerprints.get(cache_key)
            if cached_fingerprint is not None and (time.time() - float(cached_fingerprint[0])) <= float(self._interval_seconds):
                return str(cached_fingerprint[1])

        status = self._load_cached_status_payload(selected_date)
        if status is None:
            # skip_game_hydration=True: this status build only feeds
            # _source_state_fingerprint_from_status below, which reads each
            # sport's artifacts/advanced_inputs (computed separately inside
            # build_intelligence_status's own loop) -- never
            # dashboard_games/home_rails from the raw overview, so it's safe
            # to skip that expensive game/prop hydration here. Root-caused
            # 2026-07-24: this unconditional call was confirmed live to
            # single-handedly exceed the refresh-worker's 2GB memory limit.
            if self._app is not None:
                with self._app.app_context():
                    status = _profile_stage("data_ingestion", build_intelligence_status, selected_date=selected_date, force_refresh=False, skip_game_hydration=True)
            else:
                status = _profile_stage("data_ingestion", build_intelligence_status, selected_date=selected_date, force_refresh=False, skip_game_hydration=True)

        # PUBLISH THE COVERAGE REPORT HERE, and only here, because this is the
        # one place in the system that already holds a built status. The web
        # service cannot build one: `build_intelligence_status` is the call
        # measured above to exceed a 2GB service on its own, and web is also
        # 2GB. So `/intelligence/status` reads what this writes, and renders a
        # degraded state when nothing has been written yet.
        #
        # Sound from THIS call site specifically, despite `skip_game_hydration=
        # True`: the published projection carries artifacts, advanced_inputs,
        # advanced_gate, readiness_gate and the two summaries -- all computed in
        # build_intelligence_status's own loop or from `overview`'s slug/name/
        # active_today, never from the hydrated dashboard_games/home_rails that
        # the flag skips. Adding a field to the projection that DOES need
        # hydration would silently publish an empty one from here.
        #
        # Cost added is a projection plus one keyvalue write; no computation.
        # publish_coverage_report never raises -- a coverage page must not be
        # able to take down the loop that produces the boards.
        publish_coverage_report(status if isinstance(status, dict) else {}, str(selected_date or ""))

        status_fingerprint = self._source_state_fingerprint_from_status(status if isinstance(status, dict) else {}, selected_date)
        fingerprint = hashlib.sha256(f"{cache_key}:{status_fingerprint}".encode("utf-8")).hexdigest()
        with self._condition:
            self._source_fingerprints[cache_key] = (time.time(), fingerprint)
            self._source_fingerprints.move_to_end(cache_key)
            self._trim_ordered_dict(self._source_fingerprints, self._max_snapshots)
        return fingerprint

    def _candidate_pool_key(self, selected_date: str | None, source_fingerprint: str) -> str:
        payload = {
            "selected_date": str(selected_date or "").strip(),
            "source_fingerprint": str(source_fingerprint or "").strip(),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _candidate_id(self, candidate: dict[str, Any]) -> str:
        # Delegates to the standalone syndicate.features.intelligence.candidate_identity_key
        # so collect_candidates_with_fallback_merge can dedupe/union candidates
        # without needing a service instance. Kept as a thin wrapper so
        # existing callers/tests referencing self._candidate_id keep working.
        return candidate_identity_key(candidate)

    def _candidate_raw_inputs(self, candidate: dict[str, Any]) -> dict[str, Any]:
        return {
            key: candidate.get(key)
            for key in (
                "event_id",
                "game_pk",
                "sport",
                "sport_slug",
                "candidate_type",
                "market",
                "market_key",
                "selection",
                "pick",
                "line",
                "odds",
                "matchup",
                "player_name",
                "name",
                "team",
                "status_display",
                "status_context",
                "game_state",
                "timestamp",
                "updated_at",
                "live_projection",
                "live_total",
                "actual",
            )
        }

    def _candidate_precomputed_features(self, candidate: dict[str, Any]) -> dict[str, Any]:
        return {
            "simulation": candidate.get("simulation") if isinstance(candidate.get("simulation"), dict) else None,
            "market_context": candidate.get("market_context") if isinstance(candidate.get("market_context"), dict) else None,
            "market_data": candidate.get("market_data") if isinstance(candidate.get("market_data"), dict) else None,
            "market_fit": candidate.get("market_fit") if isinstance(candidate.get("market_fit"), dict) else None,
            "historical_profile": candidate.get("historical_profile") if isinstance(candidate.get("historical_profile"), dict) else None,
            "sport_profile": candidate.get("sport_profile") if isinstance(candidate.get("sport_profile"), dict) else None,
            "performance_context": candidate.get("performance_context") if isinstance(candidate.get("performance_context"), dict) else None,
            "advanced_gate": candidate.get("advanced_gate") if isinstance(candidate.get("advanced_gate"), dict) else None,
            "advanced_context": [dict(item) for item in (candidate.get("advanced_context") or []) if isinstance(item, dict)],
            "advanced_inputs": [dict(item) for item in (candidate.get("advanced_inputs") or []) if isinstance(item, dict)],
        }

    def _candidate_preliminary_scores(self, candidate: dict[str, Any]) -> dict[str, Any]:
        return {
            "score": candidate.get("score"),
            "adjusted_score": candidate.get("adjusted_score"),
            "source_summary_score": candidate.get("source_summary_score"),
            "edge": candidate.get("edge"),
            "adjusted_edge": candidate.get("adjusted_edge"),
            "ev_current": candidate.get("ev_current"),
            "ev_delta": candidate.get("ev_delta"),
            "confidence": candidate.get("confidence"),
            "model_probability": candidate.get("model_probability"),
            "implied_probability": candidate.get("implied_probability"),
        }

    @staticmethod
    def _stage_row_counts(rows: list[dict[str, Any]] | list[Mapping[str, Any]] | None) -> dict[str, int]:
        materialized = [row for row in rows or [] if isinstance(row, Mapping)]
        live_count = sum(1 for row in materialized if bool(row.get("is_live")))
        total = len(materialized)
        return {
            "total": total,
            "live": live_count,
            "pregame": max(0, total - live_count),
        }

    @staticmethod
    def _overview_live_summary(overview: Any) -> list[dict[str, Any]]:
        """Per-sport live COUNTS, so the pool need not retain the hydrated overview.

        `_build_candidate_pool` used to embed every sport's FULLY HYDRATED
        overview in the pool it returns -- `dashboard_games`, `home_rails`,
        `prop_opportunities`, the lot -- which was then cached up to
        `_max_snapshots` (12) deep and JSON round-tripped on every build AND
        every cache hit. Its only consumer is `_live_pipeline_summary`, and that
        function reads it for exactly the five values computed here: two counts,
        a distinct-id count, an existence flag derived from those, and one
        timestamp.

        Retaining megabytes of hydrated cards to recompute five integers is the
        `pointer, not payload` rule this file already applies to
        `odds_history_shard_key` two hundred lines below, applied to the other
        big payload on the same dict.

        It is also a PREREQUISITE, not just a saving: the handoff's
        architectural fix turns the overview's peak from SUM-across-sports into
        MAX-of-one-sport by releasing each sport before the next hydrates. That
        is impossible while anything downstream holds the whole list alive, and
        this was the last thing that did.

        Computed here rather than in the consumer so it is derived from the LIVE
        overview at build time -- the whole point is that the hydrated rows are
        gone by the time the consumer runs.
        """
        summary: list[dict[str, Any]] = []
        for row in overview or []:
            if not isinstance(row, Mapping):
                continue
            home_rails = row.get("home_rails") if isinstance(row.get("home_rails"), dict) else {}
            live_block = home_rails.get("live") if isinstance(home_rails.get("live"), dict) else {}
            live_items = [item for item in (live_block.get("items") or []) if isinstance(item, Mapping)]
            dashboard_games = row.get("dashboard_games") if isinstance(row.get("dashboard_games"), list) else []
            live_games = [game for game in dashboard_games if isinstance(game, Mapping) and bool(game.get("is_live"))]
            summary.append(
                {
                    "slug": _safe_text(row.get("slug"), "sport").lower(),
                    "live_games": len(live_games),
                    "live_prop_items": len(live_items),
                    "live_odds_game_ids": len(
                        {
                            str(item.get("game_id") or item.get("event_id") or item.get("id") or "").strip()
                            for item in live_items
                            if str(item.get("game_id") or item.get("event_id") or item.get("id") or "").strip()
                        }
                    ),
                    # Computed over the SAME concatenation the consumer used, so
                    # the value is identical rather than merely similar.
                    "live_mirror_timestamp": _latest_item_timestamp([*live_games, *live_items]),
                }
            )
        return summary

    def _live_pipeline_summary(
        self,
        *,
        candidate_pool: dict[str, Any],
        candidates: list[dict[str, Any]],
        top_candidates: list[dict[str, Any]],
        top_opportunities: list[dict[str, Any]],
        board_contract: dict[str, Any],
        selected_date: str | None,
        sport: str | None,
    ) -> dict[str, Any]:
        # Prefer the compact summary. FALL BACK to deriving it from a hydrated
        # `overview`, because `run_intelligence_query` embeds the whole pool in
        # a response that gets PERSISTED -- a snapshot written before this
        # change still carries the old shape, and reading it must not silently
        # produce zeros. Absent-and-unknown is not the same as measured-zero,
        # which is the failure this file's own ledger keeps recording.
        summary_rows = candidate_pool.get("overview_summary")
        if not isinstance(summary_rows, list):
            summary_rows = self._overview_live_summary(candidate_pool.get("overview") or [])
        overview_by_slug = {
            _safe_text(row.get("slug"), "sport").lower(): row
            for row in summary_rows
            if isinstance(row, Mapping)
        }
        sport_slugs = sorted({*overview_by_slug.keys(), *{str(candidate.get("sport") or candidate.get("sport_slug") or "").strip().lower() for candidate in candidates if str(candidate.get("sport") or candidate.get("sport_slug") or "").strip()}})
        sport_slugs = [slug for slug in sport_slugs if slug]
        by_sport: dict[str, dict[str, Any]] = {}
        board_cards = board_contract.get("cards") if isinstance(board_contract.get("cards"), list) else []

        for sport_slug in sport_slugs:
            sport_summary = overview_by_slug.get(sport_slug) or {}
            # Counts now, not the rows they were counted from. A sport absent
            # from the summary reads as 0/0, exactly as an absent overview row
            # did before.
            live_games_count = int(sport_summary.get("live_games") or 0)
            live_items_count = int(sport_summary.get("live_prop_items") or 0)
            live_odds_game_ids = int(sport_summary.get("live_odds_game_ids") or 0)
            live_mirror_timestamp = sport_summary.get("live_mirror_timestamp")
            sport_candidates = [row for row in candidates if _safe_text(row.get("sport") or row.get("sport_slug"), "").lower() == sport_slug]
            sport_ranked = [row for row in top_candidates if _safe_text(row.get("sport") or row.get("sport_slug"), "").lower() == sport_slug]
            sport_selected = [row for row in top_opportunities if _safe_text(row.get("sport") or row.get("sport_slug"), "").lower() == sport_slug]
            sport_board = [card for card in board_cards if isinstance(card, Mapping) and _safe_text(card.get("sport") or card.get("sport_slug"), "").lower() == sport_slug]
            by_sport[sport_slug] = {
                "live_games": live_games_count,
                "live_props": live_items_count,
                "live_prop_items": live_items_count,
                "live_odds_game_ids": live_odds_game_ids,
                "live_candidates": sum(1 for row in sport_candidates if bool(row.get("is_live"))),
                "live_recommendations": sum(1 for row in sport_selected if bool(row.get("is_live"))),
                "board_live_count": sum(1 for row in sport_board if bool(row.get("is_live"))),
                "top_live_opportunities": sum(1 for row in sport_selected if bool(row.get("is_live"))),
                "live_mirror_exists": bool(live_games_count or live_items_count),
                "live_mirror_timestamp": live_mirror_timestamp,
            }

        live_games = sum(item["live_games"] for item in by_sport.values())
        live_props = sum(item["live_props"] for item in by_sport.values())
        live_prop_items = sum(item["live_prop_items"] for item in by_sport.values())
        live_odds_game_ids = sum(item["live_odds_game_ids"] for item in by_sport.values())
        live_candidates = sum(item["live_candidates"] for item in by_sport.values())
        live_recommendations = sum(item["live_recommendations"] for item in by_sport.values())
        board_live_count = int((board_contract.get("board_summary") or {}).get("live_count") or sum(item["board_live_count"] for item in by_sport.values()))
        top_live_opportunities = sum(1 for row in top_opportunities if bool(row.get("is_live")))
        live_mirror_exists = any(item["live_mirror_exists"] for item in by_sport.values())
        live_mirror_timestamp = max((str(item.get("live_mirror_timestamp") or "") for item in by_sport.values()), default="") or None
        current_pipeline = {
            "generated_at": _utc_now(),
            "sport": _safe_text(sport, "all") or "all",
            "selected_date": _safe_text(selected_date, central_today_iso()),
            "live_games": live_games,
            "live_props": live_props,
            "live_prop_items": live_prop_items,
            "live_odds_game_ids": live_odds_game_ids,
            "live_candidates": live_candidates,
            "live_recommendations": live_recommendations,
            "board_live_count": board_live_count,
            "top_live_opportunities": top_live_opportunities,
            "live_mirror_exists": live_mirror_exists,
            "live_mirror_timestamp": live_mirror_timestamp,
            "stage_counts": {
                "raw_candidates": self._stage_row_counts(candidates),
                "ranked_candidates": self._stage_row_counts(top_candidates),
                "selected_recommendations": self._stage_row_counts(top_opportunities),
                "board_payload": self._stage_row_counts(board_cards),
            },
            "by_sport": by_sport,
        }
        last_successful_live_pipeline = _load_last_successful_live_pipeline()
        if _live_pipeline_has_activity(current_pipeline):
            current_pipeline["last_successful_live_cycle"] = dict(current_pipeline)
        elif last_successful_live_pipeline:
            current_pipeline["last_successful_live_cycle"] = last_successful_live_pipeline
        return current_pipeline

    def _serialize_candidate(self, candidate: Any) -> dict[str, Any]:
        if hasattr(candidate, "to_dict"):
            try:
                payload = candidate.to_dict()
                if isinstance(payload, Mapping):
                    candidate_payload = dict(payload)
                else:
                    candidate_payload = {}
            except Exception:
                candidate_payload = {}
        elif isinstance(candidate, Mapping):
            candidate_payload = dict(candidate)
        else:
            return {}

        if not candidate_payload:
            return {}

        sport_slug = str(candidate_payload.get("sport_slug") or candidate_payload.get("sport") or candidate_payload.get("league") or "").strip().lower()
        if sport_slug:
            candidate_payload.setdefault("sport_slug", sport_slug)
            candidate_payload.setdefault("sport", sport_slug)

        candidate_type = str(candidate_payload.get("candidate_type") or candidate_payload.get("type") or candidate_payload.get("kind") or "").strip().lower()
        if candidate_type:
            candidate_payload.setdefault("candidate_type", candidate_type)

        market = str(candidate_payload.get("market") or candidate_payload.get("market_type") or candidate_payload.get("market_name") or candidate_payload.get("prop") or candidate_payload.get("label") or "").strip()
        if market:
            candidate_payload.setdefault("market", market)
            candidate_payload.setdefault("market_type", market)

        selection = str(candidate_payload.get("selection") or candidate_payload.get("pick") or candidate_payload.get("side") or candidate_payload.get("choice") or "").strip()
        if selection:
            candidate_payload.setdefault("selection", selection)

        entity = str(candidate_payload.get("entity") or candidate_payload.get("player_name") or candidate_payload.get("player") or candidate_payload.get("team") or candidate_payload.get("subject") or candidate_payload.get("name") or "").strip()
        if entity:
            candidate_payload.setdefault("entity", entity)
            candidate_payload.setdefault("player_name", candidate_payload.get("player_name") or candidate_payload.get("player") or entity)
            candidate_payload.setdefault("name", candidate_payload.get("name") or entity)

        odds = candidate_payload.get("odds") or candidate_payload.get("odds_current") or candidate_payload.get("odds_display")
        if odds is not None and str(odds).strip():
            candidate_payload.setdefault("odds", odds)

        line = candidate_payload.get("line") or candidate_payload.get("market_line") or candidate_payload.get("prop_line")
        if line is not None and str(line).strip():
            candidate_payload.setdefault("line", line)

        subject_key = str(candidate_payload.get("subject_key") or candidate_payload.get("player_name") or candidate_payload.get("name") or candidate_payload.get("entity") or "").strip().lower()
        if subject_key:
            candidate_payload.setdefault("subject_key", subject_key)

        market_key = str(candidate_payload.get("market_key") or candidate_payload.get("market") or candidate_payload.get("selection") or "").strip().lower()
        if market_key:
            candidate_payload.setdefault("market_key", market_key)

        return candidate_payload

    @staticmethod
    def _empty_candidate_pool(selected_date: str | None, source_fingerprint: str) -> dict[str, Any]:
        # Deliberately not cached by the caller (candidate_count == 0 skips
        # the `if pool["candidate_count"] > 0` cache-write below), so a
        # memory-guard abort never poisons a later, healthier cycle.
        return {
            "selected_date": selected_date,
            "source_fingerprint": source_fingerprint,
            "overview": [],
            "candidate_count": 0,
            "candidate_pools": {},
            "global_pool": [],
            "candidates": [],
            # Present-but-empty, not absent: a reader that has to distinguish
            # "no Layer 2 today" from "this build aborted" gets the same shape
            # either way, and an abort is already visible via candidate_count 0.
            "layer2_shortlist": {"rows": []},
        }

    @classmethod
    def _memory_guard_aborted_pool(cls, selected_date: str | None, source_fingerprint: str, stage: str) -> dict[str, Any]:
        """The empty pool, marked with the guard stage that refused this build.

        The mark is what lets the caller tell a REFUSED build from an honestly
        empty one, and run the cheap Layer 2 refresh after a refusal (see
        `_refresh_layer2_after_build_abort`). An honestly empty pool carries no
        mark, so it never triggers that refresh.
        """
        pool = cls._empty_candidate_pool(selected_date, source_fingerprint)
        pool["memory_guard_abort_stage"] = str(stage)
        return pool

    def _refresh_layer2_after_build_abort(self, selected_date: str | None, candidate_pool: dict[str, Any]) -> None:
        """Run the cheap Layer 2 shortlist refresh when the heavy build was refused MID-BUILD.

        WHY (lane `heavy-build-memory-refusal`, measured on refresh-worker
        2026-09-16). `_refresh_layer2_shortlist_only` exists so a memory-guard
        refusal does not take the served shortlist down with the heavy build,
        but it was only called from the `pre_source_state_fingerprint` refusal.
        A build that passes that first guard and is refused further in returned
        an empty pool and skipped the shortlist entirely. Today's shortlist
        `LAYER2_SHORTLIST date=2026-09-16` was written at 22:03Z and not again
        until a first-guard refusal ran the fast path at 23:12Z -- 69 minutes --
        while three builds in between were refused at `post_pull_hot_artifacts`
        (22:23:04Z) and `post_collect_candidates_with_fallback_merge` (22:48:30Z,
        22:55:37Z). The combined board's age is that shortlist's age.

        The fast path keeps its own floor (`LAYER2_GUARD_SKIP`) and its own
        minimum interval, so this cannot run it more often or under less memory
        than the first-guard branch already does. Never raises.
        """
        stage = candidate_pool.get("memory_guard_abort_stage") if isinstance(candidate_pool, dict) else None
        if not stage:
            return
        try:
            shortlist = self._refresh_layer2_shortlist_only(selected_date)
        except Exception as exc:  # pragma: no cover - the fast path never raises; defensive
            shortlist = None
            print(f"[intelligence_state] LAYER2_REFRESH_AFTER_BUILD_ABORT_FAILED error={type(exc).__name__}", flush=True)
        print(
            f"[intelligence_state] LAYER2_REFRESH_AFTER_BUILD_ABORT date={selected_date} stage={stage} "
            f"ran={'yes' if shortlist is not None else 'no'}",
            flush=True,
        )

    @staticmethod
    def _attach_board_stakes(global_pool: list[dict[str, Any]]) -> None:
        """Attach a fractional-Kelly suggested stake to each candidate.

        `compute_bet_size` (real Kelly, correlation-aware sizing beside it in
        bankroll_manager) existed but was reachable only from
        run_intelligence_query's response builder -- the published board
        hardcoded `"portfolio": {}`, so the served board showed edges with
        no notion of how much they were worth.

        Deliberately conservative: quarter Kelly by default, shrunk again by
        how much settled evidence the candidate's sport actually has. Most
        markets currently have zero settled bets (settlement was only just
        enabled) and several probability models are explicitly not
        backtested, so anything near full Kelly would be indefensible. The
        shrinkage factors ride along on the payload so the number can be
        inspected rather than taken on faith.
        """
        from syndicate.features.bankroll_manager import compute_board_stake

        sample_size_by_sport: dict[str, int] = {}
        for candidate in global_pool:
            if not isinstance(candidate, dict):
                continue
            sport_slug = str(candidate.get("sport_slug") or candidate.get("sport") or "").strip().lower()
            if sport_slug not in sample_size_by_sport:
                sample_size = 0
                try:
                    profile = candidate.get("historical_profile")
                    if isinstance(profile, Mapping):
                        sample_size = int(_numeric_hint(profile.get("sample_size")) or 0)
                except Exception:
                    sample_size = 0
                sample_size_by_sport[sport_slug] = sample_size
            try:
                candidate["stake"] = compute_board_stake(
                    candidate,
                    settled_sample_size=sample_size_by_sport.get(sport_slug, 0),
                )
            except Exception:
                # A sizing failure must never drop a real opportunity off
                # the board -- the candidate simply ships without a stake.
                continue

    @staticmethod
    def _attach_adjusted_scores(global_pool: list[dict[str, Any]], selected_date: str | None = None) -> None:
        """Annotate the pool with the shared recommendation engine's
        adjusted_score (reliability multipliers, ROI/calibration weighting,
        movement/CLV signals, policy weights -- see
        recommendation_engine.rank_recommendations). Before this, that
        ranker had NO production caller: the served board ranked on the
        bare `score` (edge x confidence - tier penalty) and several hundred
        lines of tested scoring logic were computed nowhere.

        Annotation only -- the candidates' own odds/edge/confidence fields
        are left exactly as the pool built them; only the ranking inputs
        (adjusted_score + provenance) are merged back, keyed by
        candidate_id. evaluation_records is passed explicitly (bounded
        window, oversized chunks skipped) so no code path here can trigger
        _load_records_from_ledger's full-history read -- the historical
        ledger still contains multi-GB chunk files. Best-effort by design:
        any failure leaves the pool un-annotated and the ranking falls back
        to `score`.

        Also the one place in the live board-build path that sees BOTH the
        published and rejected halves of a ranking pass in the same call --
        rank_candidates' rejected_sink collects what filter_candidates
        turned away (learning-loop Stage 2's deferred other half), and
        shadow_candidate_ledger.record_shadow_candidates samples a bounded
        slice of it. Off by default (SYNDICATE_SHADOW_CANDIDATE_LEDGER_ENABLED);
        a no-op call when disabled, same as every other flag-gated autorun
        in this codebase."""
        try:
            from syndicate.features.intelligence import rank_candidates
            # The ranker's 14-day history. `load_recent_evaluation_records` skipped
            # every daily chunk over 64 MB and kept whole records, so on
            # 2026-09-16 it read 2 of 14 days (lane board-eval-reader-chunk-ceiling).
            # This reader streams every day and keeps only the settled records'
            # ranking fields, which bounds memory by record count, not file size.
            from syndicate.features.shared.ranking_records import load_recent_ranking_records

            evaluation_records = load_recent_ranking_records(days=14)
            rejected_sink: list[dict[str, Any]] = []
            ranked_rows = rank_candidates(global_pool, evaluation_records=evaluation_records, rejected_sink=rejected_sink)
            if rejected_sink:
                try:
                    from syndicate.features.shared.shadow_candidate_ledger import record_shadow_candidates

                    shadow_result = record_shadow_candidates(rejected_sink, selected_date=str(selected_date or ""))
                    if not shadow_result.get("skipped"):
                        print(f"[intelligence_state] SHADOW_CANDIDATES_RECORDED {shadow_result}", flush=True)
                except Exception as exc:
                    print(f"[intelligence_state] SHADOW_CANDIDATE_RECORD_FAILED error={type(exc).__name__}: {exc}", flush=True)
            rows_by_candidate_id: dict[str, Mapping[str, Any]] = {}
            for row in ranked_rows:
                if not isinstance(row, Mapping):
                    continue
                candidate_id = str(row.get("candidate_id") or "").strip()
                if candidate_id:
                    rows_by_candidate_id[candidate_id] = row
            attached = 0
            for candidate in global_pool:
                if not isinstance(candidate, dict):
                    continue
                row = rows_by_candidate_id.get(str(candidate.get("candidate_id") or "").strip())
                if row is None or row.get("adjusted_score") is None:
                    continue
                candidate["adjusted_score"] = row.get("adjusted_score")
                for key in ("decision_strategy", "performance_multiplier", "movement_signal", "clv_signal"):
                    if row.get(key) is not None:
                        candidate[key] = row.get(key)
                attached += 1
            print(
                f"[intelligence_state] ADJUSTED_SCORES_ATTACHED count={attached} pool={len(global_pool)} evaluation_records={len(evaluation_records)}",
                flush=True,
            )
        except Exception as exc:
            print(f"[intelligence_state] ADJUSTED_SCORE_ATTACH_FAILED error={exc}", flush=True)

    def _build_candidate_pool(self, selected_date: str | None, source_fingerprint: str) -> dict[str, Any]:
        cache_key = self._candidate_pool_key(selected_date, source_fingerprint)
        with self._condition:
            cached_pool = self._candidate_pools.get(cache_key)
            if cached_pool is not None:
                return json.loads(json.dumps(cached_pool, default=str))

        # #56/#98/#109: hard structural gate, not another per-caller patch --
        # a cache HIT above is a cheap read and always allowed regardless of
        # caller; only a genuine miss reaching the actual heavy build below
        # is refused when in a live web request on a hosted deployment. No
        # exceptions, including the admin-gated ops.py debug endpoint --
        # #98's OOM incident was exactly that endpoint doing exactly this.
        from syndicate.features.shared.request_path_guard import refuse_if_compute_in_request_path

        refuse_if_compute_in_request_path("_build_candidate_pool")

        # 2026-07-20: this process's own Render disk doesn't have the sport
        # artifacts build_intelligence_overview below is about to read --
        # live-odds-worker (or an on-demand web request) writes them to a
        # different, unshared disk. Only publish_hot_artifact's push
        # (worker -> web) existed before; pull the same allowlist back down
        # here so this computation has fresh data instead of silently
        # reading nothing every time. Best-effort/never-raises by design, so
        # a network blip just means this cycle reads stale local data.
        _diag_log_all_process_memory("build_candidate_pool_start")
        # SPANNED: this is the cross-service HTTP block (worker <- web). It is
        # the one region expected to be OFF-CPU, so its span is what separates
        # "waiting on web" from the CPU-bound remainder.
        _pull_mark = _build_span_enter("pull_hot_artifacts", selected_date)
        # #285. Trim BEFORE the guard reads, never after: the guard's verdict is
        # the only thing in this function that consumes the number, so a trim
        # that runs afterwards changes nothing this cycle. All three trims in
        # this function are placed immediately in front of a guard for that
        # reason, and the ordering is pinned in tests/test_malloc_trim_release.py
        # because a late trim logs an identical-looking healthy release.
        #
        # This first one is the anti-ratchet. It releases everything freed since
        # the previous cycle -- by this loop, by the live-lens loop, by the MLB
        # sim tick, by every other thread sharing this process's heap -- and
        # that accumulated arena high-water mark is what `#290` measured
        # crossing the overview floor 15-20 minutes after each boot and never
        # coming back. Measured 2026-08-09 21:04-21:20Z: this process sat flat
        # at 1408-1502MB RSS across six cycles in which the overview never once
        # ran, against an 85MB boot baseline. A plateau, not a slope -- which is
        # the shape a high-water mark has and a leak does not.
        _release_freed_memory_to_os("pre_build_candidate_pool_start_guard")
        if _abort_build_candidate_pool_if_memory_critical("build_candidate_pool_start"):
            return self._memory_guard_aborted_pool(selected_date, source_fingerprint, "build_candidate_pool_start")
        try:
            from syndicate.features.shared.artifact_publisher import pull_hot_artifacts

            pull_hot_artifacts(date_str=selected_date)
        except Exception as exc:
            print(f"[intelligence_state] PULL_HOT_ARTIFACTS_FAILED error={exc}", flush=True)
        # #250: this checkpoint exists to SPLIT the two pulls, because the gap
        # between build_candidate_pool_start and post_pull_hot_artifacts is
        # currently the single largest unattributed allocation on this worker
        # and cannot be blamed on either call without it. Measured 2026-08-07
        # on a cold boot: 171MB -> 1629MB anon in six seconds, across BOTH
        # pulls. Neither reads a whole file into memory by inspection -- the
        # bulk /export returned artifacts_received=0, and the odds_history
        # transport streams 1MB chunks straight to disk -- so the obvious
        # suspects are already weak and a finer sample is the only honest way
        # to name the real one. Costs one cgroup file read per cycle.
        _diag_log_all_process_memory("post_pull_hot_artifacts_bulk_only")

        # odds_history rides a separate, streamed transport: a real MLB shard
        # is ~51MB against pull_hot_artifacts' 24MB whole-response budget, so
        # the bulk pull above can never deliver it -- it either truncates
        # before reaching it (and, because the watermark only advances on a
        # complete response, truncates at the same place every cycle) or
        # returns it whole and OOMs a 2GB web instance. Confirmed live
        # 2026-08-04: web held 3,436 MLB markets while all 354 MLB board
        # candidates rendered history_points=0 here, with WNBA (34 markets,
        # comfortably inside the budget) showing movement normally the whole
        # time. Without this the join below is correct and starved: replaying
        # production's own candidates against production's own history matched
        # 330/354.
        try:
            from syndicate.features.shared.artifact_publisher import pull_odds_history_artifacts

            pulled = pull_odds_history_artifacts(date_str=selected_date)
            print(f"[intelligence_state] PULL_ODDS_HISTORY date={selected_date} written={pulled}", flush=True)
        except Exception as exc:
            print(f"[intelligence_state] PULL_ODDS_HISTORY_FAILED error={exc}", flush=True)
        _build_span_exit("pull_hot_artifacts", _pull_mark)
        _diag_log_all_process_memory("post_pull_hot_artifacts")
        # #285, second trim. The guard that has actually been starving the board
        # is not this one -- it is `_overview_headroom_exhausted`, which fires
        # per-sport INSIDE build_intelligence_overview below, and it fired on
        # `next_sport=mlb sports_done=0` for 23 of the 24 zero-candidate cycles
        # measured 19:55-21:12Z. This call site is the last point before that
        # guard runs, so it is the one that decides whether MLB is allowed to
        # hydrate at all.
        #
        # Not redundant with the trim at the top: both pulls above have just
        # released their transport buffers. Worth stating what this has to
        # close, because it is smaller than the floor arithmetic suggests --
        # the worker process was at 1034.1MB RSS on the one cycle that built
        # 590 candidates and 1493.9MB on the plateau that builds none. 465MB.
        _release_freed_memory_to_os("pre_overview_headroom_guard")
        if _abort_build_candidate_pool_if_memory_critical("post_pull_hot_artifacts"):
            return self._memory_guard_aborted_pool(selected_date, source_fingerprint, "post_pull_hot_artifacts")

        # `#387` CUTOVER: PEAK IS NOW MAX-OF-ONE-SPORT, NOT SUM-OF-EIGHT.
        #
        # This used to bind the whole hydrated overview to `overview` and hold
        # it for the rest of the function. `build_intelligence_overview`'s own
        # comment records the cost -- every sport held simultaneously, MLB alone
        # +2.9GB -- and the measured excursion that crosses the 4GiB ceiling is
        # `post_pull 2223MB -> board_contract 4096.0MB -> back to 2091MB`.
        #
        # Now each sport is consumed and RELEASED before the next hydrates.
        # Everything the old code took from the whole list is accumulated here
        # per sport instead, and each accumulator is small:
        #   candidates          - `collect_candidates` already works on a
        #                         one-sport list (ops.py does exactly this)
        #   odds_history_by_sport, advanced_by_sport, overview_summary
        #                       - all per-sport dicts/lists already
        #
        # `preferences` moves ABOVE the stream because collection needs it per
        # sport and it does not depend on the overview at all.
        preferences = _profile_stage(
            "query_preferences",
            _query_preferences,
            "top edges today",
            mode="recommendation",
            sport="all",
            timing="all",
            include_props=True,
            include_games=True,
        )
        streamed_candidates: list[dict[str, Any]] = []
        odds_history_by_sport: dict[str, dict[str, Any]] = {}
        advanced_by_sport: dict[str, list[dict[str, Any]]] = {}
        overview_summary: list[dict[str, Any]] = []
        summary_parts: list[str] = []
        tracked_repo_files = _tracked_repo_files()

        def _consume_sport(sport_row: dict[str, Any]) -> None:
            # THIS IS WHERE SOCCER'S COST ACTUALLY IS, and it took a profiler
            # pointed at the WRONG region to establish it. `[2026-08-29]`
            #
            # `OVERVIEW_SPORT_BEGIN`..`END` for soccer brackets exactly three
            # things: `_build_sport_overview`, this consumer, and a memory log.
            # Measured on refresh-worker, hydrated passes:
            #
            #     soccer bracket        452.97s (1fbc7a62)  ->  362.76s (da2de430)
            #     _build_sport_overview  10.95s   (2.4%)    ->    3.22s   (0.9%)
            #
            # So ~99% of soccer is HERE, not in building its overview. A day of
            # this lane's hypotheses aimed at soccer's cards/props code were
            # aimed at 1-2% of the number. The `sport_branch is 98%` figure that
            # sent everyone there was 98% OF `_build_sport_overview`'s OWN
            # elapsed -- a share carried across two different denominators.
            #
            # TWO INSTRUMENTS, deliberately, because they answer different
            # questions and have different lifetimes:
            #   - the cProfile below names the LEAF, costs 1.3-2x, and is meant
            #     to be turned off again;
            #   - `CONSUME_SPORT_SEGMENTS` names WHICH OF THE FOUR CALLS, costs
            #     four `monotonic()` reads, and stays. Without it, disarming the
            #     profiler returns this region to being unmeasured, which is the
            #     state that let it hide behind `_build_sport_overview` for a day.
            slug = _safe_text(sport_row.get("slug"), "sport").lower()
            with profile_branch(
                "SYNDICATE_CONSUME_SPORT_PROFILE", slug, label="consume_sport"
            ):
                _consume_sport_body(sport_row, slug)

        def _consume_sport_body(sport_row: dict[str, Any], slug: str) -> None:
            _t0 = time.monotonic()
            summary_parts.append(
                f"{slug}:g={len(sport_row.get('dashboard_games') or [])},r={len(sport_row.get('home_rails') or [])}"
            )
            overview_summary.extend(self._overview_live_summary([sport_row]))
            _t_summary = time.monotonic()
            try:
                odds_history_by_sport.update(self._odds_history_payloads_by_sport([sport_row]))
            except Exception as exc:
                print(f"[intelligence_state] STREAM_ODDS_HISTORY_FAILED sport={slug} {type(exc).__name__}: {exc}", flush=True)
            _t_odds = time.monotonic()
            try:
                advanced_by_sport[slug] = _advanced_input_rows_for_sport(sport_row, tracked_repo_files)
            except Exception as exc:
                print(f"[intelligence_state] STREAM_ADVANCED_ROWS_FAILED sport={slug} {type(exc).__name__}: {exc}", flush=True)
            _t_advanced = time.monotonic()
            _collected = 0
            try:
                _rows = (collect_candidates([sport_row], preferences, odds_history_by_sport) or []) if legacy_candidate_pool_enabled() else []
                _collected = len(_rows)
                streamed_candidates.extend(_rows)
            except Exception as exc:
                # One sport failing to collect must not lose the other seven --
                # the old whole-list call had the same all-or-nothing hazard and
                # this is strictly better, but say so rather than swallowing.
                print(f"[intelligence_state] STREAM_COLLECT_FAILED sport={slug} {type(exc).__name__}: {exc}", flush=True)
            _t_end = time.monotonic()
            try:
                _total = _t_end - _t0
                if _total >= _consume_sport_segment_log_threshold_sec():
                    print(
                        f"[intelligence_state] CONSUME_SPORT_SEGMENTS sport={slug} "
                        f"total_s={round(_total, 2)} "
                        f"summary_s={round(_t_summary - _t0, 2)} "
                        f"odds_history_s={round(_t_odds - _t_summary, 2)} "
                        f"advanced_s={round(_t_advanced - _t_odds, 2)} "
                        f"collect_s={round(_t_end - _t_advanced, 2)} "
                        f"candidates={_collected}",
                        flush=True,
                    )
            except Exception:
                pass

        # RETURN VALUE IS KEPT AND USED AS A FALLBACK, deliberately.
        #
        # A caller (or a test double) that ignores `consumer=` and just returns
        # the list would otherwise stream ZERO sports and silently build an
        # empty pool -- a total board outage presenting as "no candidates
        # today", which is the failure mode this repo has chased more than once.
        # ~30 tests patch `build_intelligence_overview` with a plain
        # `return_value`, and production may yet grow a caller that does the
        # same. Consuming a returned list when nothing was streamed makes the
        # cutover correct under BOTH shapes instead of trusting every caller to
        # have been updated. Costs nothing on the streamed path, where the
        # returned list is empty by construction.
        returned = None
        # `#567`. THE BIGGEST SINGLE BLOCK IN THE BUILD, AND IT HAD NO LOG LINE.
        # Measured 2026-08-26 on the first build after boot: 313 SECONDS between
        # the last sport exiting the loop below and `post_build_overview`, out of
        # a 747.8s build. It was invisible because the only timing on it goes
        # through `_profile_stage` -> logger.info, which does not reach Render's
        # collector -- so this stage has been timed all along and read by nobody.
        # For scale: all eight sports' candidate GENERATION is 47s of that same
        # build. Anyone optimising generation is optimising 6% of the function.
        #
        # THE SPAN MUST ENCLOSE **BOTH** BRANCHES BELOW, and the first version of
        # it did not. It wrapped only the `self._app is not None` branch and
        # closed before the `if not summary_parts:` fallback -- which is the
        # branch that actually runs here, as the comment on it has said all
        # along: "refresh-worker never has self._app set ... so this branch runs
        # on every worker cycle." Deployed 05:09:45Z and it read
        # `elapsed_s=0.0` while the sport loop ran 17 seconds LATER, outside the
        # span. An instrument reporting 0.0 for the most expensive stage in the
        # function is worse than no instrument, because 0.0 looks like an answer.
        # Closing after both branches is what makes the reading independent of
        # which service is running it.
        _overview_mark = _build_span_enter("build_intelligence_overview", selected_date)
        if self._app is not None:
            try:
                with self._app.app_context():
                    returned = _profile_stage(
                        "data_ingestion", build_intelligence_overview,
                        selected_date=selected_date, force_refresh=True, consumer=_consume_sport,
                    )
            except RuntimeError:
                summary_parts.clear()
                returned = None
        if not summary_parts and isinstance(returned, list) and returned:
            print(
                f"[intelligence_state] OVERVIEW_STREAM_FELL_BACK_TO_LIST sports={len(returned)}",
                flush=True,
            )
            for _row in returned:
                if isinstance(_row, Mapping):
                    _consume_sport(dict(_row))
            returned = None
        if not summary_parts:
            # refresh-worker never has self._app set (see
            # start_intelligence_state_background_loop in
            # scripts/run_refresh_worker.py, no app passed), so this branch runs
            # on every worker cycle. Unchanged apart from streaming.
            returned = _profile_stage(
                "data_ingestion", build_intelligence_overview,
                selected_date=selected_date, force_refresh=True, consumer=_consume_sport,
            )
            if not summary_parts and isinstance(returned, list) and returned:
                print(
                    f"[intelligence_state] OVERVIEW_STREAM_FELL_BACK_TO_LIST sports={len(returned)}",
                    flush=True,
                )
                for _row in returned:
                    if isinstance(_row, Mapping):
                        _consume_sport(dict(_row))
            returned = None
        # Closed only HERE, after every branch that can build the overview. The
        # list-fallbacks are inside the span on purpose: they re-consume rows
        # this stage produced, so their cost is the overview's cost.
        _build_span_exit("build_intelligence_overview", _overview_mark)
        # `overview` is deliberately NOT rebound to the rows. Anything below
        # that still needs the whole list is a bug this cutover must surface,
        # not paper over.
        overview = None
        # `#336`. INSTRUMENT, NOT A FIX. The board stopped rebuilding for 68+
        # minutes with `CANDIDATE_POOL_READY count=0` while `LAYER2_SHORTLIST`
        # reported `considered=6072` in the same second, and nothing between
        # those two lines said which population died.
        #
        # `print`, not `logger.info`, and that is load-bearing rather than
        # style: this function's own comment at the `CANDIDATE_POOL_READY` site
        # records, measured, that `logger.info`/`_log_stage_timing` never reach
        # Render's log collector from this process. Everything inside this build
        # was traced that way, which is exactly why the stage that matters has
        # been unreadable all evening.
        #
        # `dashboard_games` and `home_rails` specifically because
        # `_collect_candidates` reads those two keys off each sport dict --
        # see `build_intelligence_overview`'s own `skip_game_hydration`
        # warning. An overview with 4 sports and empty rails is a DIFFERENT
        # fault from an overview with 0 sports, and the count alone cannot
        # tell them apart.
        try:
            _sport_summary = " ".join(summary_parts)
            print(
                f"[intelligence_state] BOARD_OVERVIEW_READY date={selected_date} "
                f"sports={len(summary_parts)} {_sport_summary}",
                flush=True,
            )
        except Exception as _summary_exc:
            # Never let an instrument take down the build it is measuring.
            print(
                f"[intelligence_state] BOARD_OVERVIEW_SUMMARY_FAILED {type(_summary_exc).__name__}: {_summary_exc}",
                flush=True,
            )
        _diag_log_all_process_memory("post_build_overview")
        # #285, third trim -- the one that matters on a cycle that SUCCEEDS.
        # MLB's hydrated overview costs +2531MB anon (this file's own 2026-08-07
        # measurement, 478MB -> 3009MB across the pass) and most of that is
        # scratch that Python frees as each sport finishes. `overview` itself
        # stays live and is not touched by this. Without a trim here the freed
        # scratch stays resident for the ~3 minutes until the next cycle's
        # top-of-loop trim, and everything else sharing this process -- the MLB
        # sim tick every ~32s, the live-lens loop, every child spawn -- has to
        # fit underneath it. That window is where the OOM kills happened.
        _release_freed_memory_to_os("post_build_overview_guard")
        if _abort_build_candidate_pool_if_memory_critical("post_build_overview"):
            return self._memory_guard_aborted_pool(selected_date, source_fingerprint, "post_build_overview")
        # `#376`: THE ONLY UNOBSERVED SPAN IN THIS FUNCTION, and the build has
        # been dying inside it since 2026-08-12 01:39:38Z.
        #
        # `BOARD_OVERVIEW_READY` prints above and `BOARD_RAW_CANDIDATES` below,
        # with three calls and no instrumentation between them -- so two hours of
        # investigation produced "it stops somewhere in here" and nothing finer.
        # Five causes were eliminated against that silence (dead thread, import
        # error, loop ownership, the rebuild interval, and the memory guard at
        # :4113, which logs and never fired); none of them could be confirmed or
        # denied from inside the span itself.
        #
        # ENTER/EXIT PAIRS, not a single completion line. A hang leaves the ENTER
        # with no EXIT, which is what names the call -- a completion-only log
        # would go silent for the whole span exactly as it does today. Elapsed on
        # the EXIT so a SLOW call is distinguishable from a STUCK one, since the
        # earlier reading of this build was a 77-minute cycle, not a dead one.
        #
        # `print`, not `logger.info`: logger.info does not reach Render's
        # collector (CLAUDE.md), which is why every diagnostic here is a print.
        def _span(label: str, fn, *args, **kwargs):
            print(f"[intelligence_state] BUILD_SPAN_ENTER stage={label} date={selected_date}", flush=True)
            started = time.time()
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:  # noqa: BLE001
                # BaseException on purpose: a hang killed by a supervisor arrives
                # as KeyboardInterrupt/SystemExit, and those are precisely the
                # cases this exists to catch. Re-raised untouched.
                print(
                    f"[intelligence_state] BUILD_SPAN_RAISED stage={label} "
                    f"elapsed_s={round(time.time() - started, 2)} {type(exc).__name__}: {exc}",
                    flush=True,
                )
                raise
            print(
                f"[intelligence_state] BUILD_SPAN_EXIT stage={label} "
                f"elapsed_s={round(time.time() - started, 2)}",
                flush=True,
            )
            return result

        # `preferences` and `odds_history_by_sport` are built during the stream above.
        # collect_candidates_with_fallback_merge (syndicate/features/intelligence.py)
        # is the shared collect-with-fallback entry point extracted from this
        # function so run_intelligence_query gets the same
        # thin-pool/empty-pool fallback-and-merge behavior instead of only
        # this board-publication path having it. apply_edge_filter mirrors
        # this path's own SYNDICATE_BOARD_APPLY_EDGE_FILTER toggle (default
        # on) -- a kill-switch for the edge-quality gate without a code
        # revert if published-candidate volume drops more than expected.
        # `#602` PROFILE HOOK ON THE STAGE THAT IS NOW THE LARGEST. `[2026-08-29]`
        #
        # With soccer's `collect_s` fixed (363s -> 80.5s bracket, `_normalized_
        # market_text` precompiled + memoized), the per-build ranking changed:
        #
        #     build_intelligence_overview         177.34 s   (was 257-1158)
        #     candidate_collection_with_fallback  282.67 s   <- now the largest
        #     layer2_shortlist_build              137.04 s
        #
        # 282.67s sits INSIDE this stage's own historical 119-656s range, so it
        # is NOT known to have changed -- one sample of a quantity that varied 5x
        # on its own says nothing. That is exactly why this gets a profiler and
        # not a hypothesis: the last three guesses about where board time goes
        # were all wrong, and the profiler was right three times running.
        #
        # Note this stage ALSO consumes `streamed_candidates`, which
        # `_consume_sport` already produced -- so some of what it does is a
        # second pass over rows this build has already touched. Whether that is
        # the cost or a red herring is a question for the reading, not for me.
        #
        # OFF by default: `SYNDICATE_CANDIDATE_COLLECTION_PROFILE=all` (or a
        # date). ~1.3-2x on a 280s stage is 90-280s added, so this is a
        # turn-on-read-turn-off diagnostic, never telemetry.
        if not legacy_candidate_pool_enabled():
            print(
                f"[intelligence_state] LEGACY_POOL_SKIPPED date={selected_date} "
                "(SYNDICATE_LEGACY_CANDIDATE_POOL=0; the state is filled from the Layer 2 shortlist)",
                flush=True,
            )
        with profile_branch(
            "SYNDICATE_CANDIDATE_COLLECTION_PROFILE",
            str(selected_date or "all"),
            label="candidate_collection",
        ):
            raw_candidates = [] if not legacy_candidate_pool_enabled() else _span(
                "candidate_collection_with_fallback",
                _profile_stage,
                "candidate_collection_with_fallback",
                collect_candidates_with_fallback_merge,
                # None, not the rows: the rare thin-pool/empty-pool fallbacks
                # re-hydrate for themselves when handed None, so they still work
                # without every cycle carrying eight sports just in case.
                None,
                preferences,
                odds_history_by_sport,
                precollected_candidates=streamed_candidates,
                advanced_by_sport=advanced_by_sport,
                selected_date=selected_date,
                apply_edge_filter=_env_bool("SYNDICATE_BOARD_APPLY_EDGE_FILTER", default=True),
                # `#385`: driven by the SAME predicate that sets
                # `layer2_is_primary` further down, not a second flag that could
                # drift out of step with it. When Layer 2 owns the board, refilling
                # the legacy pool costs ~580s per build and contributes 0 rows.
                apply_empty_pool_fallback=not board_l2a_fallback_enabled(),
                )
        _diag_log_all_process_memory("post_collect_candidates_with_fallback_merge")
        if _abort_build_candidate_pool_if_memory_critical("post_collect_candidates_with_fallback_merge"):
            return self._memory_guard_aborted_pool(selected_date, source_fingerprint, "post_collect_candidates_with_fallback_merge")

        # `#336`, second half of the split. With BOARD_OVERVIEW_READY above,
        # these two numbers localise the zero to one of three places:
        #   overview empty          -> ingestion, upstream of this function
        #   overview full, raw 0    -> collect_candidates_with_fallback_merge
        #   raw > 0, kept 0         -> the Mapping filter, i.e. a shape change
        # The third is reported separately because a silent type mismatch here
        # would otherwise look identical to the collector returning nothing.
        try:
            _raw_count = len(raw_candidates) if isinstance(raw_candidates, list) else -1
        except Exception:
            _raw_count = -1
        raw_candidates = [candidate for candidate in raw_candidates if isinstance(candidate, Mapping)]
        print(
            f"[intelligence_state] BOARD_RAW_CANDIDATES date={selected_date} "
            f"returned={_raw_count} kept={len(raw_candidates)}",
            flush=True,
        )

        # LAYER 2 IS TODAY ONLY (`#353`), and this is the BOARD path -- which is
        # why the filter lives here and not in
        # `collect_candidates_with_fallback_merge`.
        #
        # I put it in that shared collector first, and a `run_intelligence_query`
        # test found the mistake: the collector also serves ad-hoc questions, and
        # "best MLS bets this weekend" must NOT be filtered to today. The
        # today-only rule is a property of the BOARD, not of candidate
        # collection. Same code, one layer too low, and the failing test was
        # telling me exactly that rather than being an inconvenience.
        #
        # Measured on the served board 2026-08-11 before this: 123 candidates,
        # 91 for fixtures 4-13 days out, 32 with no date at all, ZERO for that
        # day. `selected_date` was already threaded through and never applied,
        # because no candidate carried a field it could be applied to.
        if selected_date:
            try:
                from syndicate.features.shared.candidate_slate_filter import (
                    stamp_and_filter_candidates_to_slate,
                )

                slated, slate_coverage = stamp_and_filter_candidates_to_slate(
                    raw_candidates, selected_date=selected_date
                )
                _dropped = slate_coverage.get("dropped") or {}
                print(
                    f"[intelligence_state] CANDIDATE_SLATE_FILTER date={selected_date} "
                    f"considered={slate_coverage.get('considered')} kept={slate_coverage.get('kept')} "
                    f"no_slate={_dropped.get('no_slate_for_sport')} "
                    f"not_today={_dropped.get('joined_not_today')} "
                    f"no_match={_dropped.get('chips_present_no_match')}"
                    + (f" unfiltered={slate_coverage.get('unfiltered_reason')}" if slate_coverage.get("unfiltered_reason") else ""),
                    flush=True,
                )
                raw_candidates = slated
            except Exception:
                # NEVER let the filter empty the board on its own failure. A
                # crash here would be indistinguishable from "no games today",
                # which is the confusion this whole change exists to end.
                print(
                    "[intelligence_state] CANDIDATE_SLATE_FILTER_FAILED "
                    f"date={selected_date} -- keeping candidates unfiltered",
                    flush=True,
                )
        # `#567`: `_log_stage_timing` below is logger.info and reaches Render's
        # collector zero times, so this loop -- which serialises, scores and
        # market-id-stamps EVERY candidate -- has never appeared in a production
        # log. Opened here so the 181s between the collection span and
        # `CANDIDATE_POOL_READY` can be split between this and the manifest join.
        _candidate_build_mark = _build_span_enter("candidate_building", selected_date)
        candidate_build_started_at = time.perf_counter()
        candidate_entries: list[dict[str, Any]] = []
        for candidate in raw_candidates:
            candidate_entry = self._serialize_candidate(candidate)
            if not candidate_entry:
                continue
            _apply_candidate_tier_penalty(candidate_entry)
            candidate_entry["candidate_id"] = self._candidate_id(candidate_entry)
            candidate_entry["raw_inputs"] = self._candidate_raw_inputs(candidate_entry)
            candidate_entry["precomputed_features"] = self._candidate_precomputed_features(candidate_entry)
            candidate_entry["preliminary_scores"] = self._candidate_preliminary_scores(candidate_entry)
            candidate_entry["source_fingerprint"] = source_fingerprint
            candidate_entry = attach_market_id(
                candidate_entry,
                sport=candidate_entry.get("sport_slug") or candidate_entry.get("sport"),
                # #117: matchup ("CLE @ CIN") is identical for both games of a
                # same-day doubleheader, so it must never outrank an actual
                # per-game identifier. gamePk/game_id come before matchup here
                # -- previously matchup was tried first, which silently merged
                # two distinct games' odds-history identity the moment
                # event_id was empty on the candidate (confirmed live
                # 2026-07-28: a live game's candidate carried the other,
                # not-yet-started game's 21-hour-stale pregame odds).
                event_id=candidate_entry.get("event_id") or candidate_entry.get("gamePk") or candidate_entry.get("game_id") or candidate_entry.get("matchup"),
                market_type=candidate_entry.get("market_type") or candidate_entry.get("market") or candidate_entry.get("selection") or candidate_entry.get("period"),
                entity=candidate_entry.get("entity") or candidate_entry.get("player_name") or candidate_entry.get("player") or candidate_entry.get("team") or candidate_entry.get("selection"),
                line=candidate_entry.get("line") or candidate_entry.get("market_line") or candidate_entry.get("prop_line"),
            )
            candidate_entries.append(candidate_entry)
        _log_stage_timing("candidate_building", (time.perf_counter() - candidate_build_started_at) * 1000.0)
        _build_span_exit("candidate_building", _candidate_build_mark)
        _diag_log_all_process_memory("post_candidate_building")
        if _abort_build_candidate_pool_if_memory_critical("post_candidate_building"):
            return self._memory_guard_aborted_pool(selected_date, source_fingerprint, "post_candidate_building")

        # `#567`, the other half of the unattributed 181s. This loop reloads a
        # per-sport odds-history payload and joins it against every candidate.
        # `_load_odds_history_payload_for_sport` is the specific suspect and it
        # is timed PER SPORT below, because the shards are wildly uneven: the
        # 2026-08-26 build read soccer shards of 7.4MB (2,547 entries), 3.97MB
        # and 2.16MB while nba/nhl/ncaab read nothing at all. A single total for
        # the loop would average that away and need a second deploy to recover,
        # which is the round trip this instrumentation exists to avoid.
        _manifest_mark = _build_span_enter("manifest_odds_history_join", selected_date)
        _history_load_seconds: dict[str, float] = {}
        manifests = self._available_sport_manifests(selected_date)
        candidate_pools: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
        manifest_shard_keys = {sport_slug: resolve_current_shard_key(sport_slug, selected_date) for sport_slug in manifests}
        for sport_slug, manifest in (manifests.items() if legacy_candidate_pool_enabled() else ()):
            if _abort_build_candidate_pool_if_memory_critical(f"manifest_loop_sport={sport_slug}"):
                return self._memory_guard_aborted_pool(selected_date, source_fingerprint, f"manifest_loop_sport={sport_slug}")
            try:
                _history_mark: float | None = time.monotonic()
            except Exception:
                _history_mark = None
            odds_history_payload = self._load_odds_history_payload_for_sport(sport_slug, manifest_shard_keys[sport_slug])
            if _history_mark is not None:
                try:
                    _history_load_seconds[sport_slug] = time.monotonic() - _history_mark
                except Exception:
                    pass
            odds_history_markets = self._odds_history_market_states(odds_history_payload)
            sport_candidates: list[dict[str, Any]] = []
            for candidate in candidate_entries:
                candidate_sport = str(candidate.get("sport_slug") or candidate.get("sport") or "").strip().lower()
                if candidate_sport != sport_slug:
                    continue
                sport_candidate = dict(candidate)
                sport_candidate["sport_manifest_last_updated"] = str(manifest.get("last_updated") or "").strip() or None
                sport_candidate["sport_manifest_status"] = str(manifest.get("status") or "").strip() or None
                sport_candidate["sport_manifest_artifact_paths"] = [str(path).strip() for path in (manifest.get("artifact_paths") or []) if str(path).strip()] if isinstance(manifest.get("artifact_paths"), list) else []
                sport_candidate["sport_manifest_metadata"] = dict(manifest.get("metadata") or {}) if isinstance(manifest.get("metadata"), dict) else {}
                market_id = str(sport_candidate.get("market_id") or "").strip()
                history_state = odds_history_markets.get(market_id) if market_id else None
                if history_state:
                    history_rows = history_state.get("history") if isinstance(history_state.get("history"), list) else []
                    sport_candidate["delta_line"] = history_state.get("delta_line")
                    sport_candidate["movement"] = history_state.get("movement")
                    sport_candidate["last_updated"] = history_state.get("last_updated")
                    sport_candidate["odds_history"] = {
                        "market_id": market_id,
                        "last_line": history_state.get("last_line"),
                        "last_odds": history_state.get("last_odds"),
                        "delta_line": history_state.get("delta_line"),
                        "movement": history_state.get("movement"),
                        "last_updated": history_state.get("last_updated"),
                        "recent_trend": history_rows[-3:],
                    }
                sport_candidates.append(sport_candidate)
            if not sport_candidates:
                continue
            candidate_pools[sport_slug] = sport_candidates

        global_pool = self._merge_candidate_pools(candidate_pools)
        if not candidate_pools:
            global_pool = []
        # Per-sport, sorted by cost, so the worst shard NAMES ITSELF instead of
        # being inferred from the total. Wrapped whole: a reporting line must
        # never be able to take down the build it reports on.
        try:
            _slowest = sorted(_history_load_seconds.items(), key=lambda kv: kv[1], reverse=True)
            print(
                "[intelligence_state] ODDS_HISTORY_LOAD_SECONDS "
                f"total_s={round(sum(_history_load_seconds.values()), 2)} "
                f"sports={len(_history_load_seconds)} "
                + " ".join(f"{slug}={round(seconds, 2)}" for slug, seconds in _slowest),
                flush=True,
            )
        except Exception:
            pass
        _build_span_exit("manifest_odds_history_join", _manifest_mark)

        # Effectively-decided live props get one last pass here, on the final
        # merged pool, because this is the only point where every field is
        # stamped. _apply_candidate_state_guard also runs at collect time and
        # inside score_candidate, but `model_probability` is populated later
        # than both -- confirmed live 2026-08-03: a live MLB prop published
        # model_probability 0.98 to the board with state_invalid never set,
        # because both earlier guard passes saw None. Filtering here also
        # keeps candidate_count honest, since it is derived just below.
        if global_pool:
            from syndicate.features.intelligence import _candidate_prop_outcome_decided

            undecided_pool: list[dict[str, Any]] = []
            decided_removed = 0
            for candidate in global_pool:
                if not isinstance(candidate, Mapping):
                    undecided_pool.append(candidate)
                    continue
                outcome = None
                try:
                    outcome = _candidate_prop_outcome_decided(dict(candidate))
                except Exception:
                    outcome = None
                if outcome is None:
                    undecided_pool.append(candidate)
                    continue
                decided_removed += 1
            if decided_removed:
                print(
                    f"[intelligence_state] DECIDED_LIVE_PROPS_REMOVED count={decided_removed} date={selected_date}",
                    flush=True,
                )
            global_pool = undecided_pool

        # Layer 2 Phase 4. Annotate (never suppress -- explicit user call)
        # candidates that are effectively the same bet stacked across
        # multiple markets, e.g. the CLE@CIN doubleheader screenshot that
        # started this thread: 5 markets on one game shown as if 5
        # independent opportunities. Runs once on the final merged,
        # deduped board -- not per-sport-pool -- so it sees the exact set a
        # reader would.
        if global_pool:
            from syndicate.features.correlation_engine import attach_board_correlation_flags

            attach_board_correlation_flags(global_pool)
            self._attach_board_stakes(global_pool)
            # Runs inside this fingerprint-cached build (once per data
            # change), NOT per publication -- rank_recommendations walks
            # odds-history/market-feature state per candidate and was
            # previously never called on the board path at all, leaving the
            # served ranking at raw edge x confidence.
            self._attach_adjusted_scores(global_pool, selected_date)
            # Strictly after _attach_adjusted_scores: the exposure pass ranks
            # legs within a game by adjusted_score to decide which one keeps
            # its full stake, so it must not run before that score exists.
            try:
                from syndicate.features.bankroll_manager import apply_exposure_budgets

                exposure_summary = apply_exposure_budgets(global_pool)
                if exposure_summary.get("adjusted_groups"):
                    print(
                        f"[intelligence_state] EXPOSURE_BUDGETS_APPLIED groups={exposure_summary.get('groups')} "
                        f"adjusted={exposure_summary.get('adjusted_groups')} cap={exposure_summary.get('game_exposure_cap')}",
                        flush=True,
                    )
            except Exception as exc:
                print(f"[intelligence_state] EXPOSURE_BUDGETS_FAILED error={exc}", flush=True)

        # LAYER 2 SHORTLIST -- built here, persisted with the pool, read by web.
        #
        # Layer 2 had been building its own candidate pool while Layer 1 built a
        # much better one, and they disagreed badly (measured 2026-08-07, MLB):
        # L1 carried 2,726 priced market instances / 1,221 prop rows, L2 carried
        # 229 game candidates and 18 prop rows. Starved, not stale -- and props
        # are where the sim differentiates and where 95.5% of OddsAPI spend goes.
        #
        # ADDITIVE, deliberately. This does not replace `candidates`/`global_pool`
        # above: every existing consumer keeps the pool it has, and Layer 2 lands
        # beside it under its own key. A board that already works must not be
        # taken down by a new ranker on its first night.
        #
        # Scoped to `manifests` -- the sports this build already resolved. All
        # eight are never active at once (4 today, 7 at the October peak), so
        # this never widens the set of shards read, and by this point
        # _collect_candidates has already paid the first-read cost for each of
        # them (postmortem §1.1d: first read is the whole cost, repeats are free).
        layer2_shortlist: dict[str, Any] = {}
        # SPANNED because it was inside the 305s that `board_publication`
        # accounted for and no named stage did. See `_log_stage_timing`.
        _layer2_mark = _build_span_enter("layer2_shortlist_build", selected_date)
        try:
            from pipeline.layer2_shortlist import build_layer2_shortlist

            layer2_shortlist = build_layer2_shortlist(str(selected_date or ""), list(manifests.keys()))
            print(
                f"[intelligence_state] LAYER2_SHORTLIST date={selected_date} "
                f"rows={len(layer2_shortlist.get('rows') or [])} "
                f"considered={layer2_shortlist.get('opportunities_considered')} "
                # THE ADMISSION PAIR, and they are only interpretable TOGETHER --
                # this file's own rule (`rows_implausible_book`, `#373`, `#381`,
                # `#397`): a count without the rule that produced it cannot be
                # judged. `admitted_by_blend` is rows the blended score put on
                # the board that raw EV would have cut, so **zero means the
                # 2026-08-22 scoring change is INERT**.
                #
                # Logged here rather than only on the artifact because the
                # artifact and `/api/board/layer2-shortlist` are both
                # unreachable from a session without HTTP access to the web
                # host, which is the state every read tonight was taken in. An
                # instrument nobody can reach is the same failure `#373` fixed
                # one hop earlier, and it cost three investigations there.
                f"below_floor={layer2_shortlist.get('rows_below_value_floor')} "
                f"admitted_by_blend={layer2_shortlist.get('rows_admitted_by_blend')} "
                # EVERY OTHER DROP COUNTER, because `rows=0 considered=8694
                # below_floor=0` was unreadable without them. MEASURED
                # 2026-08-24 23:02Z: 8,694 opportunities became zero rows while
                # the only two counters on this line both said zero, so the
                # board looked broken when the rows may simply have aged out of
                # a finished slate.
                #
                # `select_shortlist` ALREADY computes and returns all of these
                # -- `rows_beyond_horizon`, `rows_stale_kickoff`,
                # `rows_beyond_quote_age`, `rows_implausible_book`,
                # `rows_uninformative_ev`,
                # `rows_beyond_game_cap`. Nothing new is counted here; they were
                # simply never printed, so eight rules trimmed silently.
                #
                # That is the exact failure `layer2_board.py`'s own comments
                # name three separate times (`#373`, `#391`, `#397`): "a rule
                # that trims silently is a rule nobody can tell apart from a
                # thin slate". The counters shipped with their rules as that
                # discipline requires; the LOG LINE never caught up.
                f"beyond_horizon={layer2_shortlist.get('rows_beyond_horizon')} "
                # The lower date bound (todo #779): an earlier Central date's games, dropped from this date's board.
                f"before_board_date={layer2_shortlist.get('rows_before_board_date')} "
                f"before_board_date_by_sport={layer2_shortlist.get('rows_before_board_date_by_sport')} "
                f"stale_kickoff={layer2_shortlist.get('rows_stale_kickoff')} "
                f"beyond_quote_age={layer2_shortlist.get('rows_beyond_quote_age')} "
                f"implausible_book={layer2_shortlist.get('rows_implausible_book')} "
                f"uninformative_ev={layer2_shortlist.get('rows_uninformative_ev')} "
                f"on_unmeasured_model={layer2_shortlist.get('rows_on_unmeasured_model')} "
                f"beyond_game_cap={layer2_shortlist.get('rows_beyond_game_cap')} "
                f"sports={layer2_shortlist.get('active_sports')} "
                # PER-SPORT SERVED COUNTS. `rows` above is the total, and every
                # drop counter is summed across sports -- so on 2026-09-10 soccer
                # fell from 853 served rows to 77 between two cycles and nothing
                # in this line could say which sport lost them or when. One dict,
                # counted from the rows already in hand; no extra work.
                f"served_by_sport={dict(sorted(Counter(str((r or {}).get('sport')) for r in (layer2_shortlist.get('rows') or [])).items()))}",
                flush=True,
            )
        except Exception as exc:
            layer2_shortlist = {"rows": [], "error": f"{type(exc).__name__}: {exc}"}
            print(f"[intelligence_state] LAYER2_SHORTLIST_FAILED error={exc}", flush=True)
        # Persisted as its OWN artifact, not only as a key on the board state.
        # The board state is written only under the canonical-migration flags,
        # both of which default False and are off in production -- so this write
        # is what actually makes L2-A readable by web. See write_layer2_shortlist.
        try:
            write_layer2_shortlist(str(selected_date or ""), layer2_shortlist)
            # Share the rate-limit stamp with the fast path. A full build that
            # just wrote a GOOD shortlist IS a refresh; without this the fast
            # path would fire again moments later on the next refused cycle and
            # pay the pull twice for the same board age.
            #
            # `error` checked explicitly: the branch above writes an errored
            # empty payload too, and stamping on that would silence the fast
            # path for a full interval precisely when it is the only thing left
            # that could rebuild the board. A failure must not look like a
            # refresh.
            if not layer2_shortlist.get("error"):
                # `#632`: stamp THIS DATE only. Sharing one clock across dates
                # is what made the fast path inert -- see the field's own
                # comment. The reasoning below still holds WITHIN a date.
                self._mark_layer2_fast_refresh(str(selected_date or ""), time.time())
                # `layer2-prior-date-live-carryover`: the carryover decides from
                # the last GOOD build of a date, whichever path produced it.
                self._note_layer2_live_signal(str(selected_date or ""), layer2_shortlist)
        except Exception as exc:
            print(f"[intelligence_state] LAYER2_SHORTLIST_WRITE_FAILED error={exc}", flush=True)
        _build_span_exit("layer2_shortlist_build", _layer2_mark)
        _diag_log_all_process_memory("post_layer2_shortlist")

        # PORTFOLIO COMMIT + PAPER EXECUTION, immediately after the shortlist
        # they derive from. Both are dark by default.
        #
        # **DELIBERATELY NOT IN `run_refresh_worker`'s AUTORUN CHAIN**, and the
        # reason is `#341`/`#504`. That chain is an exclusive `elif`, and its
        # own comment states the only shape that is safe to put near the front:
        # DAILY-GATED (wins at most one tick per 24h) and INLINE (never holds a
        # job slot). The commit job is neither — it must re-run whenever the
        # shortlist changes, which is every few minutes. Put at the front it
        # would steal ticks from the refresh branches; put at the back it would
        # starve exactly as settlement did, reaching its branch once in 45
        # minutes by coincidence.
        #
        # It is not an independent refresh job at all — it is a DERIVATION of
        # the artifact written three lines above. So it belongs here, where its
        # input is already in hand and it cannot contend for a slot it does not
        # need.
        #
        # COST is bounded and small: it re-reads one artifact this process just
        # wrote and sizes at most `max_positions` rows (12 by default). That
        # matters on a worker measured at 88–96% of 4GiB all evening, which is
        # also why it is wrapped — a sizing failure must never take down the
        # board build that just succeeded.
        try:
            # ONE HTTP CALL PER BOOT, guarded and non-fatal. Answers what
            # Kalshi actually lists, which OddsAPI's game-lines-only feed cannot.
            try:
                from pipeline.kalshi_discovery import run_kalshi_discovery

                run_kalshi_discovery()
            except Exception as exc:
                print(f"[intelligence_state] KALSHI_DISCOVERY_FAILED error={exc}", flush=True)

            # KALSHI'S OWN PRICES. `run_kalshi_odds_refresh` owns the interval
            # and serves the cached markets in between, so this call is a CACHE
            # READ whenever something else has kept the artifact warm.
            #
            # `[2026-08-27]` THE COMMENT THIS REPLACES SAID "hourly by default"
            # AND THAT WAS WRONG IN A LOAD-BEARING WAY. The constant is
            # `DEFAULT_REFRESH_INTERVAL_SECONDS = 120`; 3600 is the DORMANT
            # interval for series with no live slate. Worse, the sentence after
            # it -- "the board build's ~3min period ... has no business deciding
            # how often we hit a different venue" -- described an intent the
            # code did not implement: this was the ONLY production caller, so
            # the board build's period WAS the Kalshi cadence, and measured
            # 680-874s that night rather than the ~3min the comment assumed.
            #
            # `pipeline/venue_odds_loop.py` now refreshes both venues on their
            # own cadence. This call is deliberately LEFT IN PLACE: it
            # self-gates, so with the loop enabled it costs a cache read, and
            # `join_to_board` below still needs the markets in hand. Then joined
            # to the shortlist to produce the first Kalshi coverage number that
            # is actually about Kalshi.
            #
            # The refresh also records each price into the Kalshi-native
            # history, which is where tomorrow's lookahead lines become the
            # OPENING prices a CLV grade needs -- those exist days before the
            # OddsAPI board carries the slate at all.
            kalshi_markets: list = []
            # NOT ON THE BOARD'S CRITICAL PATH WHILE THE VENUE LOOP RUNS -- lane
            # `web-restart-healthz` `[2026-10-07]`, user decision. Measured on the
            # fleet 10-07: `kalshi_odds_refresh` 37-115 s (not the cache read the
            # comment above assumed) + `kalshi_board_join` 10-100 s, every build,
            # AFTER the shortlist and BEFORE the save. `venue_odds_loop` already
            # owns the refresh cadence and now also runs the join (with its quote
            # capture + board demand) for today and the next two days -- see
            # `venue_odds_loop.kalshi_board_coverage_interval_seconds`.
            # SYNDICATE_BOARD_BUILD_KALSHI_INLINE: "1" always inline (old
            # behaviour), "0" never, unset = inline only if the loop is NOT running.
            if not _board_build_kalshi_inline():
                print("[intelligence_state] KALSHI_INLINE_SKIPPED reason=venue_odds_loop_running", flush=True)
            else:
                try:
                    from pipeline.kalshi_odds_refresh import join_to_board, run_kalshi_odds_refresh

                    _kalshi_refresh_mark = _build_span_enter("kalshi_odds_refresh", selected_date)
                    odds = run_kalshi_odds_refresh()
                    _build_span_exit("kalshi_odds_refresh", _kalshi_refresh_mark)
                    kalshi_markets = odds.get("markets") or []
                    # `layer2_shortlist["rows"]`, NOT a bare `rows` -- there is no
                    # such name here, and the NameError would have been swallowed by
                    # the except below and printed as KALSHI_ODDS_FAILED. My bug
                    # wearing Kalshi's name is exactly the confusion this whole
                    # thread has been untangling.
                    shortlist_rows = (layer2_shortlist or {}).get("rows") or []
                    if kalshi_markets and shortlist_rows:
                        # SPANNED SEPARATELY FROM THE REFRESH ABOVE. They are
                        # different quantities -- the refresh is a venue read that
                        # may return cached, the join is O(markets x rows) CPU over
                        # ~6,000 x ~1,300. A single span over both would report a
                        # cache hit and a full join as the same number.
                        _kalshi_join_mark = _build_span_enter("kalshi_board_join", selected_date)
                        join_to_board(
                            kalshi_markets,
                            list(shortlist_rows),
                            selected_date=str(selected_date or ""),
                        )
                        _build_span_exit("kalshi_board_join", _kalshi_join_mark)
                except Exception as exc:
                    print(f"[intelligence_state] KALSHI_ODDS_FAILED error={exc}", flush=True)

            from pipeline.portfolio_commit import run_portfolio_commit

            # THIS SPAN CONTAINS THE ENTIRE POLYMARKET PATH, and that is a
            # limitation to read it with, not a naming accident.
            #
            # `polymarket` appears NOWHERE in this module. Kalshi gets a refresh
            # and a join at board-build level (spanned separately above);
            # Polymarket's equivalent work lives inside `run_portfolio_commit`,
            # which calls `join_polymarket_to_board`. That join INDEXES ~8,973
            # markets against ~1,335 board rows (measured 2026-08-27:
            # `POLYMARKET_BOARD_JOIN markets=17376 indexed=8973 board_rows=1335
            # matched=52`), so it is a credible candidate for the largest single
            # CPU item inside this span -- and this span cannot tell you that.
            #
            # NOT SPLIT BECAUSE BOTH FILES ARE CLAIMED BY OTHER OPEN LANES
            # (checked 2026-08-28): `pipeline/portfolio_commit.py` by
            # `portfolio-decision-and-execution`, and
            # `syndicate/features/shared/polymarket_board_join.py` by
            # `open-bet-live-status`. Splitting it is a one-line span for
            # whichever of them touches it next.
            #
            # SO: if `portfolio_commit` comes back large, the Polymarket join is
            # the first thing to look inside it for, and the second is the
            # Kalshi-only `_venue_price_resolver` that builds off the whole
            # board-join. Do not read a large number here as "committing is
            # slow".
            _commit_mark = _build_span_enter("portfolio_commit", selected_date)
            commit_result = run_portfolio_commit(str(selected_date or ""))
            _build_span_exit("portfolio_commit", _commit_mark)
            if commit_result.get("status") == "ok":
                totals = (commit_result.get("plan") or {}).get("totals") or {}
                print(
                    f"[intelligence_state] PORTFOLIO_COMMIT date={selected_date} "
                    f"positions={totals.get('positions')} "
                    f"staked=${totals.get('staked_dollars')} "
                    f"sim_share={totals.get('sim_share_of_staked')}",
                    flush=True,
                )
                # PAPER EXECUTION ONLY, and `inline=True` ENFORCES that rather
                # than trusting configuration: `execution_ledger`'s own docstring
                # says the placer must never run inside `refresh-worker`, which
                # has 110 OOM kills on record and restarts mid-job. Paper cannot
                # double-spend, so the harness that generates Stage C's evidence
                # is safe here; going live has to move to its own service, and
                # this call refuses rather than letting configuration decide.
                from pipeline.execute_portfolio import paper_build_batch
                from pipeline.execute_portfolio import run_execution

                # ONE PAPER-LEDGER WRITE FOR THE WHOLE BUILD (lane portfolio-monitor 2026-12-08,
                # `SYNDICATE_PAPER_BUILD_BATCH`, default off = a no-op block): the unrestricted, paper2
                # and ladder runs share one batch, written once at the block's exit -- including on a raise.
                with paper_build_batch():
                    exec_result = run_execution(str(selected_date or ""), inline=True)
                    if exec_result.get("status") == "ok":
                        print(
                            f"[intelligence_state] PORTFOLIO_EXECUTED date={selected_date} "
                            f"mode={exec_result.get('mode')} placed={exec_result.get('placed')} "
                            f"duplicates={exec_result.get('duplicates')} "
                            f"skipped={exec_result.get('skipped')}",
                            flush=True,
                        )
                    elif exec_result.get("reason") not in {"disabled", "no_plan"}:
                        print(
                            f"[intelligence_state] PORTFOLIO_EXECUTE_SKIPPED "
                            f"status={exec_result.get('status')} reason={exec_result.get('reason')}",
                            flush=True,
                        )

                    # PAPER2 -- the same placer against the venue-restricted plan,
                    # booked under its own `venue` so the two books never merge.
                    # Placed SECOND and in its own try/except: the unrestricted
                    # portfolio is the one that matters, and a comparison must never
                    # be able to break the thing it is comparing against.
                    for venue_scope, venue_plan in (commit_result.get("venue_plans") or {}).items():
                        if not (venue_plan or {}).get("positions"):
                            # Nothing cleared the gates at this venue's prices. That
                            # is an ANSWER (see VENUE_SCOPE / PAPER2_PLAN_WRITTEN),
                            # not a failure, and it needs no order.
                            continue
                        try:
                            paper2_result = run_execution(
                                str(selected_date or ""), inline=True, venue_scope=venue_scope
                            )
                            if paper2_result.get("status") == "ok":
                                print(
                                    f"[intelligence_state] PAPER2_EXECUTED date={selected_date} "
                                    f"venue={paper2_result.get('venue')} "
                                    f"placed={paper2_result.get('placed')} "
                                    f"duplicates={paper2_result.get('duplicates')} "
                                    f"skipped={paper2_result.get('skipped')}",
                                    flush=True,
                                )
                            elif paper2_result.get("reason") not in {"disabled", "no_plan"}:
                                print(
                                    f"[intelligence_state] PAPER2_EXECUTE_SKIPPED "
                                    f"venue={venue_scope} status={paper2_result.get('status')} "
                                    f"reason={paper2_result.get('reason')}",
                                    flush=True,
                                )
                        except Exception as exc:
                            # Per venue, so one venue's failure cannot cost the
                            # others' orders.
                            print(
                                f"[intelligence_state] PAPER2_EXECUTE_FAILED "
                                f"venue={venue_scope} error={exc}",
                                flush=True,
                            )

                    # THE PAPER LADDER -- paper only, after paper2 and in its own guard
                    # per venue (lane paper-alongside-live; `paper_ladder`). `book="ladder"`
                    # is refused in live mode inside `run_execution`, so this can only
                    # ever write `paper:<venue>:ladder` rows.
                    for venue_scope, ladder_plan in (commit_result.get("ladder_plans") or {}).items():
                        if not (ladder_plan or {}).get("positions"):
                            continue
                        try:
                            ladder_result = run_execution(
                                str(selected_date or ""), inline=True, venue_scope=venue_scope, book="ladder"
                            )
                            print(
                                f"[intelligence_state] PAPER_LADDER_EXECUTED date={selected_date} "
                                f"venue={ladder_result.get('venue') or venue_scope} "
                                f"status={ladder_result.get('status')} reason={ladder_result.get('reason')} "
                                f"placed={ladder_result.get('placed')} "
                                f"duplicates={ladder_result.get('duplicates')} "
                                f"skipped={ladder_result.get('skipped')} refused={ladder_result.get('refused')}",
                                flush=True,
                            )
                        except Exception as exc:
                            print(
                                f"[intelligence_state] PAPER_LADDER_EXECUTE_FAILED "
                                f"venue={venue_scope} error={exc}",
                                flush=True,
                            )
            # GRADE WHAT IS ALREADY DECIDED. Runs regardless of whether a commit
            # happened this cycle -- yesterday's bets settle long after
            # yesterday's plan stopped being written, and gating grading on a
            # fresh commit is how `settled_count` stays 0 forever.
            #
            # TODAY AND YESTERDAY, because a night game finishes after midnight
            # UTC and its orders are filed under the previous slate date
            # (`#370`, again). Cheap to repeat: a graded order is skipped before
            # the resolver is asked, so a re-run costs no feed lookups.
            try:
                from datetime import date as _date
                from datetime import timedelta as _timedelta

                from syndicate.features.shared.paper_settlement import (
                    dates_needing_settlement,
                    settle_orders,
                )

                _today = str(selected_date or "").strip()
                _dates = [_today]
                try:
                    _dates.append(
                        (_date.fromisoformat(_today) - _timedelta(days=1)).isoformat()
                    )
                except ValueError:
                    pass
                # THE FIRST TWO ARE UNCONDITIONAL; THE REST ARE STRAGGLERS.
                #
                # Today and yesterday run whether or not anything is ungraded on
                # them, because a game that has just finished must not wait a
                # tick. Everything else is asked FROM THE LEDGER -- see
                # `dates_needing_settlement` -- and on a healthy book that list
                # is empty and this costs nothing.
                #
                # WHY IT IS NEEDED AT ALL: two days is a window a bet can fall
                # out of. Measured 2026-08-28: two FILLED WNBA totals on
                # 2026-08-26 were still ungraded with a working WNBA resolver,
                # because nothing had asked about that slate since the 27th and
                # nothing ever would again. The same trap catches every row that
                # becomes gradeable late -- a resolver shipping for a sport that
                # had none (soccer `#547`, NFL and NCAAF all landed that way), a
                # feed backfilling, or the 24h venue grace pushing a late game
                # past the end of its own second day.
                _stragglers = dates_needing_settlement(today=_today)
                _straggler_sports = {
                    str(e.get("date")): set(e.get("sports") or []) for e in _stragglers
                }
                for _entry in _stragglers:
                    _date_text = str(_entry.get("date") or "")
                    if _date_text and _date_text not in _dates:
                        _dates.append(_date_text)
                if len(_dates) > 2:
                    print(
                        "[intelligence_state] SETTLEMENT_STRAGGLERS "
                        f"dates={_dates[2:]} "
                        f"detail={[(e['date'], e['orders'], e['sports']) for e in _stragglers if e['date'] in _dates[2:]]}",
                        flush=True,
                    )
                from syndicate.features.shared.paper_settlement import (
                    report_settlement_pnl,
                    settlement_pnl_once_enabled,
                )

                _pnl_once = settlement_pnl_once_enabled()
                for _settle_date in _dates:
                    if not _settle_date:
                        continue
                    # THE BOXSCORE REFRESH IS THE EXPENSIVE HALF, so a straggler
                    # date only gets one when it actually holds an ungraded WNBA
                    # row. Today and yesterday keep it unconditionally -- a slate
                    # in progress has rows arriving that the ledger cannot know
                    # about yet. `#241`: periodic worker work is never free.
                    #
                    # `holds_ungraded_wnba` is the ledger's evidence that the slate
                    # HAD WNBA games; it overrules a schedule that lists none
                    # (lane wnba-boxscore-polling-per-date).
                    _holds_wnba = "wnba" in _straggler_sports.get(_settle_date, set())
                    if _settle_date in _dates[:2] or _holds_wnba:
                        _refresh_wnba_boxscores(_settle_date, holds_ungraded_wnba=_holds_wnba)
                    settle_orders(_settle_date, report_pnl=not _pnl_once)
                # ONE P&L report for every date settled above (`SYNDICATE_SETTLEMENT_PNL_ONCE`,
                # off when absent): one history load and one all-time sum per build, not per date.
                if _pnl_once:
                    report_settlement_pnl([d for d in _dates if d])
            except Exception as exc:
                print(f"[intelligence_state] SETTLEMENT_FAILED error={exc}", flush=True)

            # ROWS THE RECORD CAP MOVED OUT UNGRADED (`#744`, lane
            # `paper-evicted-grading`). `settle_orders` reads only the live
            # document; this grades archive-only paper rows with the same
            # resolver. DEFAULT OFF (`SYNDICATE_PAPER_ARCHIVED_GRADING`), at most
            # hourly, bounded to 14 days / 6 slates, behind its own memory token.
            try:
                from syndicate.features.shared.paper_settlement import maybe_settle_archived

                maybe_settle_archived(
                    today=str(selected_date or "").strip(),
                    guard=lambda: _abort_if_memory_critical(
                        "archived_settlement", 300 * 1024 * 1024, token="ARCHIVED_SETTLEMENT_GUARD_SKIP"
                    ),
                )
            except Exception as exc:
                print(f"[intelligence_state] ARCHIVED_SETTLEMENT_FAILED error={type(exc).__name__}: {exc}", flush=True)

            # THE LEARNING LOOP: per-cell min_ev proposals from what just
            # settled. Once a day (its own gate), never raises, and in the
            # default `shadow` mode it changes nothing the commit reads.
            try:
                from syndicate.features.shared.min_ev_tuner import maybe_run_nightly

                maybe_run_nightly()
            except Exception as exc:
                print(f"[intelligence_state] MIN_EV_TUNER_HOOK_FAILED error={exc}", flush=True)

            if commit_result.get("reason") not in {"disabled", "no_shortlist"} and commit_result.get("status") != "ok":
                # `disabled` and `no_shortlist` are the expected quiet states and
                # would be pure noise every cycle. Anything else is a real
                # refusal and must be readable.
                print(
                    f"[intelligence_state] PORTFOLIO_COMMIT_SKIPPED "
                    f"status={commit_result.get('status')} reason={commit_result.get('reason')}",
                    flush=True,
                )
        except Exception as exc:
            print(f"[intelligence_state] PORTFOLIO_COMMIT_FAILED error={exc}", flush=True)

        # DECISION RECORD, SHADOW (`#709` step 2, lane `decision-record-shadow`). One
        # record per board line, written to disk beside the shortlist, then compared
        # with the plans the commit above just wrote. NOTHING READS IT for placement,
        # sizing or the board. After the commit so the agreement compares the same
        # tick's plans; its own guard so it can never cost the build anything but time.
        # `SYNDICATE_DECISION_RECORD=off` stops it. Measured cost: ~13.6 MB of records
        # per 2,000 rows, transient; the floor is several times that, with its OWN token
        # so no other guard's counter moves (`_abort_if_memory_critical`'s docstring).
        try:
            from syndicate.features.shared.decision_record import run_shadow

            if not _abort_if_memory_critical(
                "decision_record", 300 * 1024 * 1024, token="DECISION_RECORD_GUARD_SKIP"
            ):
                run_shadow(str(selected_date or ""), layer2_shortlist)
        except Exception as exc:
            print(f"[intelligence_state] DECISION_RECORD_FAILED error={type(exc).__name__}: {exc}", flush=True)

        pool = {
            "selected_date": selected_date,
            "source_fingerprint": source_fingerprint,
            # POINTER, NOT PAYLOAD -- the same contract `odds_history_shard_key`
            # follows below, applied to the other big object on this dict.
            #
            # This used to be `[dict(item) for item in overview ...]`: every
            # sport's FULLY HYDRATED overview, cached up to `_max_snapshots`
            # (12) deep and JSON round-tripped on every build and every cache
            # hit. `_live_pipeline_summary` is its only consumer and reads it
            # for five derived values per sport, all computed here instead.
            #
            # Dropping it is also what makes the handoff's SUM -> MAX overview
            # fix possible at all: a per-sport overview cannot be released
            # before the next one hydrates while this dict holds the whole list.
            "overview_summary": overview_summary,
            "candidate_count": len(global_pool),
            "layer2_shortlist": layer2_shortlist,
            "candidate_pools": {
                sport_slug: {
                    "sport": sport_slug,
                    "last_updated": str(manifest.get("last_updated") or "").strip() or None,
                    "status": str(manifest.get("status") or "").strip() or None,
                    "artifact_paths": [str(path).strip() for path in (manifest.get("artifact_paths") or []) if str(path).strip()] if isinstance(manifest.get("artifact_paths"), list) else [],
                    "metadata": dict(manifest.get("metadata") or {}) if isinstance(manifest.get("metadata"), dict) else {},
                    "candidate_count": len(candidate_pools.get(sport_slug, [])),
                    "candidates": candidate_pools.get(sport_slug, []),
                    # Pointer, not payload (see manifest.py's publish_sport_manifest
                    # for the same contract): nothing downstream ever read a full
                    # embedded odds_history copy here -- individual candidates
                    # already carry their own market-scoped odds_history slice
                    # (set above, from the same shard load at line ~1552). This
                    # used to load and embed the ENTIRE sport odds-history
                    # payload a second time, which then got cached up to
                    # _max_snapshots deep and JSON-round-tripped on every read --
                    # the dominant memory driver once odds-history grew ~100x.
                    "odds_history_shard_key": manifest_shard_keys.get(sport_slug),
                }
                for sport_slug, manifest in manifests.items()
                if sport_slug in candidate_pools
            },
            "global_pool": global_pool,
            "candidates": global_pool,
        }
        _diag_log_all_process_memory("post_pool_assembled")
        if pool["candidate_count"] > 0:
            # 2026-07-20: only cache non-empty pools. This cache has no
            # staleness check on the read side (see _build_candidate_pool
            # above), keyed on (selected_date, source_fingerprint) -- and
            # source_fingerprint doesn't change for hours at a time when
            # odds-history data is quiet, so a single empty computation
            # early in a long-running worker's life (e.g. right after
            # restart, before manifests/artifacts existed yet) would get
            # cached and then served for the rest of the day even once the
            # underlying data was fine, since nothing ever invalidates it.
            # Confirmed in production: refresh-worker kept publishing a
            # zero-candidate board for hours while the same computation,
            # run fresh on a freshly-restarted process, produced 72 real
            # candidates. Not caching empty results means a bad early read
            # just gets retried next cycle instead of sticking forever.
            self._cache_candidate_pool(cache_key, pool)
        serialized_pool = json.dumps(pool, default=str)
        self._log_candidate_pool_cache(selected_date, cache_key, serialized_pool, cached=pool["candidate_count"] > 0)
        # Every guard in this build passed: the only reset of the self-restart
        # count (lane `heavy-build-memory-refusal`).
        try:
            from syndicate.features.shared.worker_recycle import note_heavy_build_completed

            note_heavy_build_completed()
        except Exception:
            pass
        return json.loads(serialized_pool)

    def _cache_candidate_pool(self, cache_key: str, pool: dict[str, Any]) -> None:
        """Store a built pool, keeping only the newest `_candidate_pool_cache_max` entries."""
        with self._condition:
            self._candidate_pools[cache_key] = pool
            self._candidate_pools.move_to_end(cache_key)
            self._trim_ordered_dict(self._candidate_pools, self._candidate_pool_cache_max)

    def _log_candidate_pool_cache(self, selected_date: str | None, cache_key: str, serialized_pool: str, *, cached: bool) -> None:
        """Print what the candidate-pool cache weighs after this build.

        Lane heavy-build-child-process, hypothesis H-cache: refresh-worker keeps
        ~2.2 GB after its first full build, and this cache holds up to
        `_max_snapshots` full pools trimmed by count only. `pool_json_bytes` is the
        length of the serialization the return path already does (ASCII, since
        `ensure_ascii` is on, so characters == bytes). JSON bytes undercount live
        Python objects, so read it as a lower bound. Instrumentation must never
        break a build, so it swallows its own failures.
        """
        try:
            pool_json_bytes = len(serialized_pool)
            with self._condition:
                sizes = self._candidate_pool_json_bytes
                if cached:
                    sizes[cache_key] = pool_json_bytes
                for stale_key in [key for key in sizes if key not in self._candidate_pools]:
                    del sizes[stale_key]
                entries = len(self._candidate_pools)
                cache_json_bytes = sum(sizes.values())
            print(
                f"[intelligence_state] CANDIDATE_POOL_CACHE date={selected_date} cached={cached} "
                f"entries={entries} limit={self._candidate_pool_cache_max} pool_json_bytes={pool_json_bytes} "
                f"cache_json_bytes={cache_json_bytes}",
                flush=True,
            )
        except Exception as exc:
            print(f"[intelligence_state] CANDIDATE_POOL_CACHE_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)

    def start(self, app: Flask | None = None) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            if app is not None:
                self._app = app
            self._load_persisted_state_locked()
            self._stop.clear()
            self._thread = threading.Thread(target=self._background_loop, name="syndicate-intelligence-state-loop", daemon=True)
            self._thread.start()
            self._running = True
            latest_snapshot = self._snapshots.get(self._latest_key or "") if self._latest_key else None
            if not self._snapshots or latest_snapshot is None or self._is_stale(latest_snapshot):
                self._enqueue_locked(self._default_payload())
                # 2026-07-20: _enqueue_locked only updates in-memory state.
                # _background_loop's very first iteration calls
                # _sync_persisted_queue_locked(), which overwrites
                # self._pending_keys/self._watched_payloads FROM the shared
                # store -- so this boot-time enqueue was getting silently
                # wiped before the loop thread ever got a chance to process
                # it, unless the store already happened to have a matching
                # entry. Confirmed in production: a freshly restarted
                # refresh-worker with an empty/stale persisted queue never
                # computed anything at all until manually re-queued from an
                # external request. Persist immediately so the loop's first
                # sync reads this entry back instead of losing it.
                self._persist_locked()
            return True

    def status(self, *, force_refresh: bool = True) -> dict[str, Any]:
        with self._lock:
            self._sync_persisted_state_locked(force=force_refresh)
            latest_snapshot = self._snapshots.get(self._latest_key or "") if self._latest_key else None
            latest_age_seconds = self._snapshot_age_seconds(latest_snapshot)
            freshness_sla_seconds = int(self._interval_seconds)
            return {
                "enabled": True,
                "intervalSeconds": int(self._interval_seconds),
                "waitTimeoutSeconds": int(self._wait_timeout_seconds),
                "threadAlive": bool(self._thread is not None and self._thread.is_alive()),
                "running": bool(self._running),
                "latestKey": self._latest_key,
                "cachedSnapshots": len(self._snapshots),
                "cachedCandidatePools": len(self._candidate_pools),
                "latestComputedAt": latest_snapshot.computed_at if latest_snapshot else None,
                "latestSourceFingerprint": latest_snapshot.source_fingerprint if latest_snapshot else None,
                "latestSnapshotAgeSeconds": latest_age_seconds,
                "lastRunStartedAt": _utc_from_epoch(self._last_run_started_at),
                "lastRunFinishedAt": _utc_from_epoch(self._last_run_finished_at),
                "lastRunKey": self._last_run_key,
                "freshnessSlaSeconds": freshness_sla_seconds,
                "freshnessStatus": "fresh" if latest_age_seconds is not None and latest_age_seconds <= freshness_sla_seconds else "stale",
                "isFresh": bool(latest_age_seconds is not None and latest_age_seconds <= freshness_sla_seconds),
            }

    def get_response(self, payload: dict[str, Any], *, refresh: bool = False, wait: bool = True, force_refresh: bool = True) -> dict[str, Any] | None:
        normalized_payload = self._normalize_payload(payload)
        key = _payload_key(normalized_payload)
        with self._condition:
            self._sync_persisted_state_locked(force=force_refresh)
            self._watched_payloads[key] = normalized_payload
            self._watched_payloads.move_to_end(key)
            self._trim_ordered_dict(self._watched_payloads, self._max_snapshots)
            snapshot = self._snapshots.get(key)
            if refresh or snapshot is None:
                self._enqueue_locked(normalized_payload)
            elif self._is_stale(snapshot):
                self._enqueue_locked(normalized_payload)
            if snapshot is not None and not refresh and not self._is_stale(snapshot):
                return _decorate_response_with_state_meta(dict(snapshot.response), snapshot, source="worker", run_key=snapshot.key, sla_seconds=self._interval_seconds)
            if wait:
                self._condition.wait_for(lambda: key in self._snapshots and not self._is_stale(self._snapshots[key]), timeout=self._wait_timeout_seconds)
            snapshot = self._snapshots.get(key)
            if snapshot is not None:
                return _decorate_response_with_state_meta(dict(snapshot.response), snapshot, source="worker", run_key=snapshot.key, sla_seconds=self._interval_seconds)
            if self._latest_key and self._latest_key in self._snapshots:
                latest_snapshot = self._snapshots[self._latest_key]
                return _decorate_response_with_state_meta(dict(latest_snapshot.response), latest_snapshot, source="worker", run_key=latest_snapshot.key, sla_seconds=self._interval_seconds)
        return None

    def read_latest_response(
        self,
        payload: dict[str, Any] | None = None,
        *,
        force_refresh: bool = True,
        allow_latest_fallback: bool = False,
    ) -> dict[str, Any] | None:
        normalized_payload = self._normalize_payload(payload or self._default_payload())
        key = _payload_key(normalized_payload)
        requested_date = _selected_date_from_payload(normalized_payload)
        requested_sport = _requested_sport_from_payload(normalized_payload)
        with self._lock:
            # 2026-07-19: this in-process self._snapshots cache is per-process
            # (web service vs refresh-worker each hold their own), so on a
            # process that doesn't compute snapshots itself (the web service,
            # SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP=false), a hit
            # here used to return unconditionally -- once populated for a given
            # key (e.g. at process start), it was served forever, even hours
            # stale, because nothing ever re-synced from the shared persisted
            # store for that exact key again. Confirmed in production: the
            # default board query stayed frozen on a snapshot from before a
            # same-day candidate-classification fix landed, for 3+ hours after
            # the fix was live and refresh-worker was producing fresh
            # snapshots the whole time. Now falls through to
            # _sync_persisted_state_locked() below when the local copy is
            # stale, same threshold _enqueue_locked already uses to decide
            # whether a snapshot needs recomputing.
            snapshot = self._snapshots.get(key)
            if snapshot is not None and not self._is_stale(snapshot) and _snapshot_matches_requested_date(snapshot, requested_date):
                return dict(snapshot.response)
            if requested_sport and requested_sport != "all":
                for candidate_snapshot in reversed(list(self._snapshots.values())):
                    if _snapshot_matches_payload(candidate_snapshot, normalized_payload) and not self._is_stale(candidate_snapshot):
                        return dict(candidate_snapshot.response)
            if self._latest_key and self._latest_key in self._snapshots:
                latest_snapshot = self._snapshots[self._latest_key]
                latest_date = _effective_snapshot_date(latest_snapshot)
                latest_sport = _snapshot_sport(latest_snapshot)
                if (
                    not self._is_stale(latest_snapshot)
                    and (allow_latest_fallback or requested_date is None or latest_date is None or latest_date == requested_date)
                    and _snapshot_limit_matches(latest_snapshot, normalized_payload)
                ):
                    if not requested_sport or requested_sport == "all" or latest_sport == requested_sport:
                        return dict(latest_snapshot.response)
            if requested_sport and requested_sport != "all":
                self._sync_persisted_state_locked(force=force_refresh)
                for candidate_snapshot in reversed(list(self._snapshots.values())):
                    if _snapshot_matches_payload(candidate_snapshot, normalized_payload):
                        return dict(candidate_snapshot.response)
                return None
            self._sync_persisted_state_locked(force=force_refresh)
            snapshot = self._snapshots.get(key)
            if snapshot is not None and _snapshot_matches_requested_date(snapshot, requested_date):
                return dict(snapshot.response)
            latest_snapshot = self._snapshots.get(self._latest_key or "") if self._latest_key else None
            if latest_snapshot is not None:
                latest_date = _effective_snapshot_date(latest_snapshot)
                latest_sport = _snapshot_sport(latest_snapshot)
                if (
                    (allow_latest_fallback or requested_date is None or latest_date is None or latest_date == requested_date)
                    and _snapshot_limit_matches(latest_snapshot, normalized_payload)
                ):
                    if not requested_sport or requested_sport == "all" or latest_sport == requested_sport:
                        return dict(latest_snapshot.response)
            return None

    def queue_refresh(self, payload: dict[str, Any]) -> str:
        normalized_payload = self._normalize_payload(payload)
        with self._condition:
            self._watched_payloads[_payload_key(normalized_payload)] = normalized_payload
            self._trim_ordered_dict(self._watched_payloads, self._max_snapshots)
            key = self._enqueue_locked(normalized_payload)
            self._persist_locked()
            return key

    def _default_payload(self) -> dict[str, Any]:
        return {
            "question": "top edges today",
            "date": central_today_iso(),
            "mode": "live",
            "sport": "all",
            "timing": "",
            "include_props": True,
            "include_games": True,
            "force_refresh": True,
        }

    def _ensure_default_board_window_watched(self) -> None:
        """Proactively keeps a small, bounded set of upcoming dates warm
        (see _default_board_window_dates) instead of relying on the single
        dateless "default" payload plus reactive rollover-on-thin, which is
        what let a look-ahead-shifted compute silently corrupt the shared
        "today" key (#93). Every date here is queued with an EXPLICIT date,
        so each gets its own stable, never-overwritten storage key -- there
        is no ambiguity left for a rollover to exploit.

        today is re-queued every call (same cadence the single-date default
        already had). today+1/today+2 are throttled to
        SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS so watching
        a 3-day window costs roughly "1 today-cadence build + a slow trickle
        of up to 2 more", not a flat 3x multiply of _build_candidate_pool
        calls every cycle -- this repo has a real OOM history around that
        function.
        """
        today = central_today_iso()
        # DEFAULT 300 -> 1800. A THROTTLE FINER THAN ITS OWN CALLER'S PERIOD IS
        # NOT A THROTTLE.
        #
        # The docstring above promises today+1/today+2 cost "a slow trickle",
        # not "a flat 3x multiply". 300s could never deliver that, because this
        # function is called once per iteration of `_background_loop` and that
        # loop's period is LONGER than 300s in every regime measured.
        #
        # MEASURED, refresh-worker `277062cd`, 2026-08-27 12:55-16:03Z, pairing
        # CALLING_COMPUTE -> RETURNED_FROM_COMPUTE:
        #     cheap iteration   ~150s compute + ~64s wait  = ~214s
        #     real iteration    674-783s (overview actually ran)
        # So by the time the loop comes back around, the 300s window has always
        # already expired and today+1 is re-queued essentially every pass. The
        # observed BUILD_SPAN_ENTER sequence is a clean 1:1 alternation --
        #     13:50 today · 13:54 today+1 · 13:58 today · 14:02 today+1 · ...
        # -- so TODAY'S board, the one anything is actually priced off, was
        # rebuilt at HALF the loop rate for the whole window.
        #
        # 1800s is chosen against the SLOWEST measured period, not the fastest:
        # at 783s it still gates (1800 > 783), and at the 214s cheap cadence
        # today+1 falls to roughly one pass in eight. Today's share of
        # iterations goes ~50% -> ~88%.
        #
        # Next-day boards do not need better than half-hourly: their quotes are
        # hours old by construction, and QUOTE_AGE_SERVED on the same worker
        # read seen_p50=4285s (71 min) for TODAY. A next-day rebuild every 30
        # minutes is still far finer than the data underneath it changes.
        #
        # Left env-overridable and NOT added to render.yaml on purpose -- a
        # render.yaml push fires `blueprint_sync`, which applies to production
        # regardless of autoDeploy and rewrites the whole env block (CLAUDE.md).
        # A default change ships with an ordinary code deploy instead.
        slow_refresh_seconds = max(30, _env_int("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS", 1800))
        now = time.time()
        for window_date in _default_board_window_dates(today):
            throttled = window_date != today
            last_queued_at = self._board_window_last_queued_at.get(window_date)
            elapsed = None if last_queued_at is None else now - last_queued_at
            if throttled and elapsed is not None and elapsed < slow_refresh_seconds:
                # DECLINE TELEMETRY `#631`. NOTHING on this path emitted anything,
                # which made the one question anyone asks of this knob --
                # "does the floor actually CLIP?" -- unobservable in production.
                # The only downstream signal is BUILD_SPAN_ENTER, and a build span
                # cannot separate a CLIPPED ENQUEUE from a capacity-limited build:
                # a lane read build gaps on 2026-09-02, concluded "the throttle
                # BINDS", and was wrong on both the floor value and the inference.
                #
                # BOTH branches log on purpose. A GATED count without the ADMITTED
                # count is a count, not a rate, and this repo has a standing rule
                # about exactly that. The pair gives the clip rate directly.
                #
                # Bounded: one line per window date per loop pass (~214s cheap
                # cadence), so <= ~34 lines/hour at a 2-date window.
                print(
                    f"[intelligence_state] BOARD_WINDOW_QUEUE_GATED date={window_date} "
                    f"elapsed_s={elapsed:.1f} floor_s={slow_refresh_seconds}",
                    flush=True,
                )
                continue
            print(
                f"[intelligence_state] BOARD_WINDOW_QUEUED date={window_date} "
                f"throttled={'yes' if throttled else 'no'} "
                f"elapsed_s={'none' if elapsed is None else format(elapsed, '.1f')} "
                f"floor_s={slow_refresh_seconds}",
                flush=True,
            )
            payload = self._default_payload()
            payload["date"] = window_date
            self.queue_refresh(payload)
            self._board_window_last_queued_at[window_date] = now
        # Drop tracking for dates that have aged out of the window (e.g. a
        # slate that finished and rolled off yesterday) so this dict does not
        # grow without bound across days.
        current_window = set(_default_board_window_dates(today))
        for stale_date in [tracked for tracked in self._board_window_last_queued_at if tracked not in current_window]:
            self._board_window_last_queued_at.pop(stale_date, None)

    def _sync_persisted_state_locked(self, *, force: bool = True) -> None:
        self._load_persisted_state_locked(force=force or _state_backend_kind() == "keyvalue")

    def _normalize_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(payload or {})
        normalized.pop("user_profile", None)
        normalized.pop("force_refresh", None)
        if not str(normalized.get("question") or "").strip():
            normalized["question"] = "top edges today"
        if not str(normalized.get("date") or normalized.get("selected_date") or "").strip():
            normalized["date"] = central_today_iso()
        normalized.setdefault("mode", "live")
        normalized.setdefault("sport", "all")
        normalized["force_refresh"] = True
        return normalized

    def _enqueue_locked(self, payload: dict[str, Any]) -> str:
        key = _payload_key(payload)
        snapshot = self._snapshots.get(key)
        if snapshot is not None and not self._is_stale(snapshot):
            return key
        if key in self._pending_keys:
            self._pending_keys[key] = payload
            self._pending_keys.move_to_end(key)
            return key
        if self._last_run_key == key and self._last_run_finished_at > 0.0 and (time.time() - self._last_run_finished_at) < float(self._interval_seconds):
            return key
        self._pending_keys[key] = payload
        self._pending_keys.move_to_end(key)
        self._trim_ordered_dict(self._pending_keys, self._max_snapshots)
        self._condition.notify_all()
        return key

    def _background_loop(self) -> None:
        loop_started_at = time.time()
        logger.info("BACKGROUND_LOOP_START", extra={"elapsed_ms": 0.0})
        print("[intelligence_state] BACKGROUND_LOOP_START", flush=True)
        # Bounds how long the odds-refresh hazard may hold off the build; see
        # _board_build_deferral_reason. Local to the loop, so a restart starts
        # the count fresh rather than inheriting a stale wait.
        consecutive_odds_refresh_defers = 0
        consecutive_sim_defers = 0
        while not self._stop.is_set():
            iteration_started_at = time.time()
            # Temporary diagnostic (see _diag_log_all_process_memory): every
            # _build_candidate_pool checkpoint went silent for the full
            # ~30s gap before the last several OOM crashes, meaning this
            # loop may never be reaching that call at all on a fresh boot
            # (e.g. sitting in the condition.wait() below with an empty
            # _pending_keys). This unconditional print on every iteration
            # -- to stdout, not the memory helper's stderr, in case that's
            # a factor -- settles whether the thread is genuinely idle or
            # actually working. Remove once resolved.
            print(f"[intelligence_state] LOOP_ITERATION pending_keys={len(self._pending_keys)} watched_payloads={len(self._watched_payloads)}", flush=True)
            # `#632`. PUBLISH THE SCOREBOARD CHIPS ON THEIR OWN CADENCE.
            #
            # Chips were written once per `build_layer2_shortlist`, so their
            # cadence WAS the heavy board build's. Measured on refresh-worker
            # 2026-09-08, per date (the endpoint reads exactly one --
            # `central_today_iso()`): consecutive `GAME_CHIPS_PUBLISHED` ran a
            # **24.1 minute median, range 12.6-32.2**, against the endpoint's
            # 120 s freshness threshold. So `/api/board/game-chips` served
            # `source=inline_artifact_stale` on 5 of 5 probes and ran the
            # per-sport fan-out inline on essentially every request.
            #
            # HERE, at the top of the tick, because this is the only point that
            # runs on EVERY iteration regardless of what the board build is
            # doing -- and the chips depend on none of that work
            # (`layer2_shortlist.py` says so in its own comment).
            #
            # The call is cheap when it refuses: interval-gated (120 s default,
            # 60 s floor) before it touches memory or providers, and it never
            # raises. `#241` is why the gates live in the callee rather than
            # here -- added periodic worker work caused a restart loop once.
            #
            # IT NEEDS ITS OWN THREAD, and that was MEASURED, not assumed. This
            # tick fires every **1-18 minutes, median ~15** -- it blocks on the
            # board build and on its own condition wait -- so publishing from
            # here would inherit the very cadence being fixed. `ensure_publisher_thread`
            # is idempotent, so this tick merely BOOTSTRAPS a thread that then
            # runs on its own 120 s clock; nothing else needs to know about a
            # new lifecycle.
            try:
                from syndicate.features.shared.game_chip_publisher import (
                    ensure_publisher_thread,
                )

                ensure_publisher_thread()
            except Exception as _chip_pub_exc:
                print(
                    "[intelligence_state] CHIP_PUBLISH_TICK_FAILED "
                    f"error={type(_chip_pub_exc).__name__}: {_chip_pub_exc}",
                    flush=True,
                )
            # TODAY'S LAYER 2 ON ITS OWN CADENCE (lane `web-restart-healthz`): here,
            # before the next full build starts, so today's shortlist is never
            # older than ~one full build + the limit. Never raises.
            self._refresh_today_layer2_on_cadence()
            # #93 follow-up. Independent of the canonical board-state flags
            # below -- this seeds the legacy _watched_payloads queue (the
            # storage that's actually live in production) with an explicit
            # per-date payload for each date in the board window, so "today"
            # never again shares a key with a look-ahead-shifted compute.
            # NOT wrapped in `with self._condition` here: it calls
            # self.queue_refresh() internally, which acquires the condition
            # itself -- self._lock is a plain, non-reentrant threading.Lock,
            # so nesting the two would deadlock this thread against itself.
            #
            # #95 follow-up. This call was UNGUARDED for its first several
            # hours in production -- confirmed live 2026-07-27: self._latest_key
            # sat frozen at one specific pre-fix computed_at for roughly an
            # hour, through several redeploys and with no in-flight sim or
            # odds-refresh deferral bound explaining it. An uncaught
            # exception here (this call was only ever exercised against
            # mocks in tests, never real production data/timing) would
            # silently kill this entire background thread on every restart
            # -- explaining why nothing ever recomputed no matter how long
            # the wait. Every other per-iteration step in this loop already
            # follows "a failure here must never kill the loop" (see
            # _persist_locked's own docstring); this call was the one gap.
            try:
                self._ensure_default_board_window_watched()
            except Exception as exc:
                print(f"[intelligence_state] BOARD_WINDOW_WATCH_FAILED {type(exc).__name__}: {exc}", flush=True)
                try:
                    import traceback

                    print(f"[intelligence_state] BOARD_WINDOW_WATCH_TRACEBACK {traceback.format_exc()}", flush=True)
                except Exception:
                    pass
            # `layer2-prior-date-live-carryover`. After the window watch, so the
            # prior date is judged on the same Central clock that just dropped it
            # from the window. Wrapped for the reason the call above is: a failure
            # here must never kill this loop.
            try:
                self._maybe_carry_over_prior_date_layer2()
            except Exception as exc:
                print(f"[intelligence_state] LAYER2_CARRYOVER_FAILED {type(exc).__name__}: {exc}", flush=True)
            if canonical_board_state_enabled() or canonical_board_state_shadow_compare_enabled():
                # Additive dual-write during the migration-step-2 validation
                # window: drains _watched_board_dates and writes the new
                # canonical board_state_*.json alongside the legacy
                # board_snapshot_*.json/intelligence_state_*.json writes
                # below. Gated by either flag, not just the serving one --
                # shadow-compare's whole point is to observe what canonical
                # WOULD produce without serving it, which requires this
                # write step to actually run. Confirmed live 2026-07-22:
                # with only shadow-compare on, dates got queued (queue side
                # already checked either flag) but never drained/written
                # here (this check used to be serving-flag-only), so
                # shadow-compare could never see anything but
                # "canonical_miss" -- the read side (_load_canonical_board_response)
                # already checked either flag correctly; only this write
                # gate was inconsistent with it.
                # Runs off the main loop entirely (see
                # _drain_one_watched_board_date_async/_board_state_drain_thread) --
                # confirmed live 2026-07-22 that _build_intelligence_board_state
                # can run past 10 minutes for a single date, and calling it
                # inline here used to block this same loop's legacy queue
                # processing below for that whole duration.
                self._drain_one_watched_board_date_async()
            payload_to_process: dict[str, Any] | None = None
            with self._condition:
                self._sync_persisted_queue_locked()
                if not self._pending_keys:
                    evictable_keys: dict[str, str] = {}
                    today_iso = central_today_iso()
                    for key, watched_payload in list(self._watched_payloads.items()):
                        # See _watched_payload_eviction_reason for why an
                        # entry can be unreplayable, and why letting one sit
                        # here is actively harmful rather than merely wasteful.
                        eviction_reason = _watched_payload_eviction_reason(watched_payload, today_iso)
                        if eviction_reason is not None:
                            evictable_keys[key] = eviction_reason
                            continue
                        snapshot = self._snapshots.get(key)
                        if snapshot is None or self._is_stale(snapshot):
                            self._pending_keys[key] = watched_payload
                    for key in evictable_keys:
                        self._watched_payloads.pop(key, None)
                        self._snapshots.pop(key, None)
                        self._pending_keys.pop(key, None)
                        if self._latest_key == key:
                            self._latest_key = None
                    if evictable_keys:
                        # print, not logger.info -- logger output does not reach
                        # Render's log collector, which is how the stale-date
                        # replay stayed invisible for a full day.
                        print(
                            f"[intelligence_state] EVICTED_WATCHED_PAYLOADS today={today_iso} "
                            f"{json.dumps(evictable_keys, sort_keys=True)}",
                            flush=True,
                        )
                        self._persist_locked()
                    self._trim_ordered_dict(self._pending_keys, self._max_snapshots)
                if self._pending_keys:
                    _, payload_to_process = self._pending_keys.popitem(last=False)
                else:
                    self._condition.wait(timeout=self._interval_seconds)
                    continue
            if payload_to_process is None:
                continue
            # Checked at the point of USE, not only during queue maintenance.
            # The eviction sweep above sits inside `if not self._pending_keys`,
            # so it only runs when the queue is EMPTY -- and production is
            # never empty (observed pending_keys=3, watched_payloads=4). That
            # is why the #65 future-date eviction shipped and then never fired
            # once: the payload was popped straight past the sweep that was
            # supposed to remove it. Guarding here cannot be bypassed by a
            # backlog.
            unbuildable = _watched_payload_eviction_reason(payload_to_process, central_today_iso())
            if unbuildable is not None:
                key = _payload_key(payload_to_process)
                print(f"[intelligence_state] SKIPPED_UNBUILDABLE_PAYLOAD reason={unbuildable} key={key}", flush=True)
                with self._condition:
                    # Drop it from BOTH maps, or _sync_persisted_queue_locked
                    # re-reads it from the shared store next iteration and this
                    # becomes a hot loop that never computes anything.
                    self._watched_payloads.pop(key, None)
                    self._pending_keys.pop(key, None)
                    self._snapshots.pop(key, None)
                    if self._latest_key == key:
                        self._latest_key = None
                    self._persist_locked()
                continue
            guard_acquired = False
            run_failed = False
            run_started_at = time.time()
            print(f"[intelligence_state] LOOP_POPPED_PAYLOAD key={_payload_key(payload_to_process)}", flush=True)
            # #55: yield the container to a resident MLB sim. Re-queue rather
            # than drop -- this payload still needs computing, just not while
            # 1.1GB of sim is resident in a 2GB container.
            deferral_reason = _board_build_deferral_reason(
                consecutive_odds_defers=consecutive_odds_refresh_defers,
                consecutive_sim_defers=consecutive_sim_defers,
            )
            if deferral_reason == "sim_subprocess_resident":
                consecutive_sim_defers += 1
            elif deferral_reason == "odds_refresh_in_flight":
                consecutive_odds_refresh_defers += 1
            elif deferral_reason is None:
                # Reset only on an actual run: a sim deferral must not clear
                # the odds counter, or alternating hazards would hold it
                # below the bound forever and reintroduce the starvation.
                consecutive_odds_refresh_defers = 0
                consecutive_sim_defers = 0
            if deferral_reason is not None:
                # Deliberately NOT named DEFERRED_TO_MLB_SIM: this fires for
                # the odds-refresh case too, and a sim-specific name would
                # send whoever greps it on 2026-07-25's wrong trail again.
                print(f"[intelligence_state] DEFERRED_BOARD_BUILD reason={deferral_reason}", flush=True)
                with self._condition:
                    self._pending_keys[_payload_key(payload_to_process)] = payload_to_process
                    self._pending_keys.move_to_end(_payload_key(payload_to_process))
                    self._trim_ordered_dict(self._pending_keys, self._max_snapshots)
                    self._condition.wait(timeout=float(self._interval_seconds))
                continue
            # #81. Everything from guard acquisition to the end of this
            # iteration runs under a finally that releases the guard. The
            # release used to be a plain statement AFTER the persist: when
            # _persist_locked raised KeyValuePayloadTooLarge on 2026-07-27,
            # the thread died AND kept the guard, so intelligence_pipeline_busy()
            # read locked() forever and the MLB sim launcher deferred against
            # a pipeline that no longer existed. The persist itself no longer
            # raises (c342f0d0), but the class survives anywhere in the
            # snapshot-install stretch -- a finally is the structural fix.
            try:
                try:
                    guard_acquired = self._execution_guard.acquire(blocking=False)
                    print(f"[intelligence_state] GUARD_ACQUIRE_RESULT acquired={guard_acquired}", flush=True)
                    if not guard_acquired:
                        with self._condition:
                            self._pending_keys[_payload_key(payload_to_process)] = payload_to_process
                            self._pending_keys.move_to_end(_payload_key(payload_to_process))
                            self._trim_ordered_dict(self._pending_keys, self._max_snapshots)
                            self._condition.wait(timeout=min(1.0, float(self._interval_seconds)))
                        continue
                    logger.info("WORKER RUN", extra={"payload_key": _payload_key(payload_to_process)})
                    logger.info("BACKGROUND_LOOP_PRE_BOARD_PUBLISH", extra={"elapsed_ms": round((time.time() - iteration_started_at) * 1000.0, 3)})
                    self._refresh_today_layer2_around_next_day_build(str(payload_to_process.get("date") or payload_to_process.get("selected_date") or ""), "before")
                    print("[intelligence_state] CALLING_COMPUTE_BOARD_PUBLICATION_RESPONSE", flush=True)
                    state = self._compute_board_publication_response(payload_to_process)
                    print("[intelligence_state] RETURNED_FROM_COMPUTE_BOARD_PUBLICATION_RESPONSE", flush=True)
                    # This is the path actually live in production (see
                    # maybe_record_board_state_to_evaluation_ledger's own
                    # docstring) -- the canonical board-state drain above
                    # calls the same function for its own path, but that one
                    # is currently flag-gated off.
                    maybe_record_board_state_to_evaluation_ledger(state)
                    logger.info("BACKGROUND_LOOP_POST_BOARD_PUBLISH", extra={"elapsed_ms": round((time.time() - iteration_started_at) * 1000.0, 3)})
                    logger.info("BACKGROUND_LOOP_PRE_PERSIST", extra={"elapsed_ms": round((time.time() - iteration_started_at) * 1000.0, 3)})
                    written_state = write_latest_intelligence_state(state)
                    logger.info("BACKGROUND_LOOP_POST_PERSIST", extra={"elapsed_ms": round((time.time() - iteration_started_at) * 1000.0, 3)})
                    if written_state is None:
                        response = {
                            "ok": False,
                            "error": "invalid worker state",
                            "response": {},
                            "top_opportunities": [],
                            "by_sport": {},
                            "analysis": None,
                        }
                    else:
                        response = dict(written_state)
                except Exception as exc:
                    # Root-caused 2026-07-25: this handler swallowed the only
                    # evidence that anything went wrong. It logged nothing at
                    # all, then built a hardcoded zero-candidate response which
                    # the code below unconditionally installs as self._latest_key
                    # -- so a throw anywhere in _compute_board_publication_response
                    # silently replaced a good, fully-computed board with an empty
                    # one, every single cycle, and the only externally visible
                    # symptom was "board shows 0 candidates". Confirmed live: the
                    # checkpoint prints showed pool/serialize/rank all succeeding
                    # with 67-71 candidates, then BUILDING_LIVE_PIPELINE_SUMMARY,
                    # then nothing -- no BOARD_PUBLICATION_RESPONSE_READY, no
                    # error -- straight to the persist of an empty snapshot.
                    print(f"[intelligence_state] BOARD_PUBLICATION_FAILED {type(exc).__name__}: {exc}", flush=True)
                    try:
                        import traceback

                        print(f"[intelligence_state] BOARD_PUBLICATION_TRACEBACK {traceback.format_exc()}", flush=True)
                    except Exception:
                        pass
                    run_failed = True
                    response = {
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "response": {},
                        "top_opportunities": [],
                        "by_sport": {},
                        "analysis": None,
                    }
                # #93. _compute_board_publication_response's rollover path
                # (see its own comment: "committed" when today's candidate
                # pool is transiently empty and tomorrow's beats it) mutates
                # ITS OWN LOCAL request_payload/selected_date to the rollover
                # date, but returns that as `response` -- it never told this
                # caller. Storing under _payload_key(payload_to_process)
                # unconditionally means a payload that asked for "today"
                # gets ITS OWN key overwritten with tomorrow's content the
                # instant rollover fires, corrupting the one slot every
                # plain "today" request reads. Confirmed live 2026-07-27:
                # this is what actually served a WNBA-only, 2026-07-28
                # response for an explicit date=2026-07-27 request, even
                # after the read-side date guards below were fixed and
                # deployed -- those correctly refused to serve it, but had
                # nothing valid left to fall back to, since every rollover
                # cycle kept clobbering the only "today" snapshot that
                # existed. Re-deriving the storage key from the response's
                # own selected_date keeps a rolled-over response reachable
                # (still stored, under tomorrow's real key, and still
                # eligible to become self._latest_key below) without ever
                # overwriting a different date's slot.
                # Success or failure: a next-day build just held the loop, so
                # today's shortlist is written again before anything else runs.
                self._refresh_today_layer2_around_next_day_build(str(payload_to_process.get("date") or payload_to_process.get("selected_date") or ""), "after")
                response_date = str(response.get("selected_date") or "").strip() if isinstance(response, dict) else ""
                request_date = str(payload_to_process.get("date") or payload_to_process.get("selected_date") or "").strip()
                effective_payload = dict(payload_to_process)
                if response_date and response_date != request_date:
                    effective_payload["date"] = response_date
                snapshot = IntelligenceSnapshot(
                    key=_payload_key(effective_payload),
                    payload=effective_payload,
                    response=response,
                    computed_at=_utc_now(),
                    source_fingerprint=str(response.get("source_fingerprint") or response.get("latestSourceFingerprint") or "") if isinstance(response, dict) else "",
                )
                with self._condition:
                    # A run that raised (see the except above) produces a
                    # hardcoded zero-candidate response. Publishing that -- both
                    # by replacing this key's previous good snapshot and by
                    # taking over self._latest_key, which every board read
                    # resolves through -- is what silently replaced a fully
                    # computed 67-candidate board with an empty one on every
                    # cycle. Keep serving the last good result instead; the next
                    # cycle retries from scratch either way. Same "don't regress
                    # published state on a transient failure" rule already
                    # applied to the rollover decision in
                    # _compute_board_publication_response and to the
                    # candidate-pool cache in _build_candidate_pool.
                    #
                    # #100 follow-up, confirmed live 2026-07-27: this guard
                    # only covered `run_failed` (a raised exception). A cycle
                    # that completes WITHOUT raising but legitimately computes
                    # zero candidates -- observed live right after a concurrent
                    # deploy's restart, when refresh-worker's own artifact/
                    # cache state was still catching up -- was not run_failed,
                    # so it sailed past this check and silently overwrote a
                    # real 6-candidate snapshot with an empty one; the OR
                    # clause below (`self._latest_key == snapshot.key`, true
                    # for every recompute of the persistent "today" key) then
                    # promoted it too, since the data was already gone by that
                    # point. Widened to cover both: any cycle -- failed or
                    # merely empty -- must not erase an existing non-empty
                    # snapshot for the same key.
                    previous_snapshot = self._snapshots.get(snapshot.key)
                    previous_count = _intelligence_state_candidate_count(previous_snapshot.response) if previous_snapshot is not None and isinstance(previous_snapshot.response, dict) else 0
                    snapshot_count = _intelligence_state_candidate_count(response) if isinstance(response, dict) else 0
                    if (run_failed or snapshot_count <= 0) and previous_count > 0:
                        print(
                            f"[intelligence_state] SNAPSHOT_UPDATE_SKIPPED_AFTER_FAILURE key={snapshot.key} kept_candidate_count={previous_count} run_failed={run_failed} new_snapshot_count={snapshot_count}",
                            flush=True,
                        )
                    else:
                        self._snapshots[snapshot.key] = snapshot
                        self._snapshots.move_to_end(snapshot.key)
                        existing_latest = self._snapshots.get(self._latest_key or "") if self._latest_key else None
                        existing_latest_count = _intelligence_state_candidate_count(existing_latest.response) if existing_latest is not None and isinstance(existing_latest.response, dict) else 0
                        # #93 follow-up: Phase 1's board-window watch set means
                        # this loop now legitimately processes several distinct
                        # dates' payloads in the same run (today, today+1,
                        # today+2), each already stored under its own stable
                        # key above. self._latest_key is what every DATELESS
                        # read resolves through -- promoting it to "whichever
                        # date this loop iteration happened to process" would
                        # make it flip-flop between today/tomorrow/day-after
                        # depending on processing order, reintroducing the
                        # exact ambiguity #93 fixed via a different path.
                        # self._latest_key must only ever represent today (or a
                        # genuinely dateless payload) -- a future date is only
                        # ever reachable through its own explicit key.
                        effective_date = str(effective_payload.get("date") or effective_payload.get("selected_date") or "").strip()
                        represents_today_or_dateless = (not effective_date) or effective_date == central_today_iso()
                        # self._latest_key also drives _persist_locked's own,
                        # fallback-free write of BOARD_SNAPSHOT_PATH below --
                        # a sport-scoped payload (e.g. a user's single-sport
                        # tab on the intelligence page) produces a snapshot
                        # whose top_opportunities/recommendations are
                        # filtered to one sport (_compute_board_publication_
                        # response), but whose candidate_count still reflects
                        # the FULL pool -- so snapshot_count alone cannot
                        # detect it. Never let it become "the board".
                        effective_sport = str(effective_payload.get("sport") or "all").strip().lower() or "all"
                        if effective_sport != "all":
                            print(
                                f"[intelligence_state] LATEST_KEY_PROMOTION_SKIPPED_SPORT_SCOPED key={snapshot.key} sport={effective_sport}",
                                flush=True,
                            )
                        elif not represents_today_or_dateless:
                            print(
                                f"[intelligence_state] LATEST_KEY_PROMOTION_SKIPPED_NON_TODAY key={snapshot.key} date={effective_date}",
                                flush=True,
                            )
                        elif snapshot_count > 0 or existing_latest_count <= 0 or self._latest_key == snapshot.key:
                            self._latest_key = snapshot.key
                        else:
                            print(
                                f"[intelligence_state] LATEST_KEY_PROMOTION_SKIPPED key={snapshot.key} snapshot_count={snapshot_count} existing_latest_count={existing_latest_count}",
                                flush=True,
                            )
                    self._last_run_key = snapshot.key
                    self._last_run_started_at = run_started_at
                    self._last_run_finished_at = time.time()
                    self._trim_ordered_dict(self._snapshots, self._max_snapshots)
                    self._persist_locked()
                    self._condition.notify_all()
                    self._condition.wait(timeout=self._interval_seconds)
            finally:
                if guard_acquired:
                    self._execution_guard.release()

    def _compute_board_publication_response(self, payload: dict[str, Any]) -> dict[str, Any]:
        request_started_at = time.perf_counter()
        request_payload = dict(payload)
        # #94 follow-up. See the matching comment/fix in _compute_response --
        # captured before selected_date resolves below, used to gate the
        # rollover trigger. Every payload _ensure_default_board_window_watched
        # queues now carries an explicit date (today's own included), so
        # this trigger firing for one of them is exactly the "internally
        # substitutes tomorrow for an explicit today request" bug confirmed
        # live 2026-07-27.
        payload_had_explicit_date = bool(str(payload.get("date") or payload.get("selected_date") or "").strip())
        question = str(request_payload.get("question") or "").strip() or "top edges today"
        selected_date = str(request_payload.get("date") or request_payload.get("selected_date") or "").strip() or None
        requested_sport = str(request_payload.get("sport") or "all").strip().lower() or "all"
        limit = request_payload.get("limit")
        try:
            limit_value = int(limit) if limit is not None and str(limit).strip() else None
        except Exception:
            limit_value = None

        # Root-caused 2026-07-24: this is the *actual* earliest expensive
        # step, upstream of every _build_candidate_pool checkpoint and guard
        # added earlier today. _source_state_fingerprint calls (via
        # _load_cached_status_payload returning None on a fresh boot, before
        # self._source_fingerprints has anything cached) the full, expensive
        # build_intelligence_status() -- unconditionally, on every single
        # call. Confirmed live: the crash consistently happens after
        # "CALLING_COMPUTE_BOARD_PUBLICATION_RESPONSE" prints but before ANY
        # _build_candidate_pool checkpoint ever fires, meaning this call is
        # where the memory actually goes. Same guard pattern as
        # _build_candidate_pool below.
        print("[intelligence_state] CALLING_SOURCE_STATE_FINGERPRINT", flush=True)
        _diag_log_all_process_memory("pre_source_state_fingerprint")
        # #257, KEPT as standing insurance rather than live instrumentation.
        #
        # This is the highest point in the process where a runaway floor is
        # visible before any expensive stage runs. During the 2026-08-07 outage
        # this checkpoint read 2508MB on a boot that started at 275MB -- 2.2GB
        # already resident, upstream of _source_state_fingerprint, upstream of
        # _build_candidate_pool, and upstream of every guard shipped that day
        # (#249/#250/#251/#252/#254 all sit downstream of it, which is why none
        # of them moved the floor).
        #
        # It fires only above 1200MB and is capped at 4 per process, so on a
        # healthy worker (steady state 380-870MB after #253) it never runs. It
        # cost nothing and it never fired during the window that resolved the
        # incident -- which is exactly why it is worth keeping: eight mechanisms
        # were reasoned from source that day and all eight were wrong, and this
        # is the one thing that asks the process instead of the code.
        #
        # The per-step MEM_STEP checkpoints from the same change were removed
        # once they had answered; they were instrumentation, this is a smoke
        # detector.
        try:
            from syndicate.features.shared.memory_observability import log_heap_census

            log_heap_census("pre_source_state_fingerprint", min_container_mb=1200.0)
        except Exception:
            pass
        # A refusal here feeds the self-restart count inside the guard itself
        # (lane `heavy-build-memory-refusal`); a pass here resets nothing, because
        # the build can still be refused further in.
        _heavy_build_refused = _abort_build_candidate_pool_if_memory_critical("pre_source_state_fingerprint")
        if _heavy_build_refused:
            # THE REFUSAL IS SPLIT HERE, and this is the whole change.
            #
            # This guard refuses the Layer 1 pool build, correctly -- it is
            # sized for `build_intelligence_overview` and that stage really can
            # take the process over 4GiB. What it must NOT keep doing is taking
            # the Layer 2 shortlist down with it: that is the board web serves,
            # it does not run the overview, and its own cost measured 14-27s
            # and +27..181MB against this guard's 1900MB floor.
            #
            # Measured consequence of NOT splitting it (11:39-14:39Z 2026-08-14):
            # 146 refusals here against 5 completed builds, and a 104.7-minute
            # stretch in which the shortlist was never rebuilt -- so the board
            # kept serving rows for games that had already started.
            #
            # `ok: False` is preserved deliberately. This response still failed
            # to produce a Layer 1 pool and must not be read as a successful
            # publication; the shortlist reaches web through
            # `write_layer2_shortlist`'s own artifact (see its docstring), and
            # is carried on the response only so a caller that has one can see
            # it without a second read.
            layer2_shortlist = self._refresh_layer2_shortlist_only(selected_date)
            return _decorate_response_with_state_meta(
                {
                    "ok": False,
                    "error": "memory_guard_abort",
                    "top_opportunities": [],
                    "recommendations": [],
                    "by_sport": {},
                    "selected_date": selected_date,
                    "candidate_count": 0,
                    "layer2_shortlist": layer2_shortlist or {"rows": []},
                    # Distinguishes "the fast path ran" from "it was rate
                    # limited or refused by its own floor" -- without this the
                    # two are the same empty rows list, which is the failure
                    # mode this file's own ledger keeps recording.
                    "layer2_fast_refresh_ran": layer2_shortlist is not None,
                },
                None,
                source="worker",
                run_key=_payload_key(request_payload),
                sla_seconds=self._interval_seconds,
            ) or {}
        source_fingerprint = self._source_state_fingerprint(selected_date)
        print("[intelligence_state] RETURNED_FROM_SOURCE_STATE_FINGERPRINT", flush=True)
        cache_key = _payload_key(request_payload)
        logger.info("BETTING_BOARD_PUBLISH_START", extra={"selected_date": selected_date, "question": question})

        candidate_pool = _timed_candidate_pool(self._build_candidate_pool, selected_date, source_fingerprint)
        self._refresh_layer2_after_build_abort(selected_date, candidate_pool)
        if not legacy_candidate_pool_enabled():
            candidate_pool = _pool_from_layer2_shortlist(candidate_pool, selected_date)
        candidate_pool_count = int(candidate_pool.get("candidate_count") or 0)
        # 2026-07-25: everything below this point (through the final return)
        # was only ever traced via logger.info/_log_stage_timing -- confirmed
        # those calls never reach Render's log collector for this process
        # (zero occurrences across hours of pulled logs, unlike the plain
        # print() checkpoints elsewhere in this file, which always show up).
        # That made this whole stretch invisible: _build_candidate_pool's own
        # post_pool_assembled print was firing, but nothing downstream of it
        # ever printed again, so a hang or slow spot here was indistinguishable
        # from one anywhere else in the function. Bounding it with plain
        # prints to find out which part it actually is.
        print(f"[intelligence_state] CANDIDATE_POOL_READY date={selected_date} count={candidate_pool_count}", flush=True)
        if candidate_pool_count <= 0 and selected_date == central_today_iso() and not payload_had_explicit_date:
            rollover_date = _next_supported_intelligence_date(selected_date)
            if rollover_date and rollover_date != selected_date:
                # print, not logger.info: BETTING_BOARD_PUBLISH_DATE below
                # records the same decision but never reaches Render's log
                # collector (#37), so from production logs there has been no
                # way to tell today's build from the probe that follows it.
                # Both halves emit their own overview_counts/artifact_status/
                # candidate_generation traces carrying context_label, so the
                # label cannot discriminate them and a tail of the logs shows
                # only the probe. That ambiguity has now been misread into
                # three separate investigations (#65, #68, #78). These two
                # prints bracket the probe explicitly so the next reader does
                # not have to infer it from ordering.
                print(
                    f"[intelligence_state] ROLLOVER_PROBE_BEGIN today={selected_date} probing={rollover_date}",
                    flush=True,
                )
                rollover_fingerprint = self._source_state_fingerprint(rollover_date)
                rollover_pool = self._build_candidate_pool(rollover_date, rollover_fingerprint)
                rollover_count = int(rollover_pool.get("candidate_count") or 0)
                # 2026-07-20: only actually commit to the rollover if it
                # produced more than today did -- otherwise a merely
                # transient zero for today (e.g. an artifact-pull hiccup on
                # this one cycle, not "today's slate is over") permanently
                # switches the published board to tomorrow's date, which is
                # guaranteed to also be zero since tomorrow hasn't started
                # yet, and nothing here ever switches back to today even
                # once today's real data becomes available on a later
                # cycle. Confirmed in production: today had real WNBA/MLB
                # games the whole time; a single zero reading rolled the
                # board over to a permanently-empty tomorrow.
                print(
                    f"[intelligence_state] ROLLOVER_PROBE_END probed={rollover_date} "
                    f"probe_count={rollover_count} today_count={candidate_pool_count} "
                    f"committed={rollover_count > candidate_pool_count}",
                    flush=True,
                )
                if rollover_count > candidate_pool_count:
                    logger.info("BETTING_BOARD_PUBLISH_DATE", extra={"requested_date": selected_date, "selected_date": rollover_date, "rollover": True})
                    selected_date = rollover_date
                    request_payload["date"] = rollover_date
                    source_fingerprint = rollover_fingerprint
                    cache_key = _payload_key(request_payload)
                    candidate_pool = rollover_pool
                    candidate_pool_count = rollover_count

        logger.info("BETTING_BOARD_PUBLISH_DATE", extra={"requested_date": str(payload.get("date") or payload.get("selected_date") or "").strip() or None, "selected_date": selected_date, "candidate_count": candidate_pool_count})
        candidates = [self._serialize_candidate(candidate) for candidate in candidate_pool.get("candidates") if isinstance(candidate, Mapping)]
        unpriced_candidate_count = 0
        for candidate in candidates:
            if not _candidate_has_price(candidate):
                candidate["unpriced"] = True
                unpriced_candidate_count += 1
        print(
            f"[intelligence_state] CANDIDATES_SERIALIZED count={len(candidates)} unpriced={unpriced_candidate_count}",
            flush=True,
        )

        if candidate_pool.get("pick_list_source") == "layer2_shortlist":
            from syndicate.features.intelligence_layer2_view import _board_score

            ranked_candidates = sorted(
                candidates,
                key=lambda item: -(_board_score(item) if _board_score(item) is not None else float("-inf")),
            )
        else:
            ranked_candidates = _profile_stage("candidate_scoring", _balanced_recommendation_order, candidates)
        print(f"[intelligence_state] CANDIDATES_RANKED count={len(ranked_candidates)}", flush=True)
        if ranked_candidates:
            top_candidates = [dict(candidate) for candidate in ranked_candidates if isinstance(candidate, Mapping)]
        elif candidates:
            top_candidates = self._rank_fallback_candidates(candidates)
        else:
            top_candidates = []

        # Group by sport from the full ranked pool (not the sport-scoped/
        # limited slice below) so by_sport always reflects true per-sport
        # availability, even when the request asks for one specific sport.
        # Each sport's list is capped (see _default_unbounded_by_sport_cap)
        # so a dominant sport on a busy day cannot alone blow the persisted
        # payload past the keyvalue/artifact-publish ceilings -- true counts
        # stay available via response_candidate_count/candidate_count below.
        by_sport_cap = _default_unbounded_by_sport_cap()
        by_sport: dict[str, list[dict[str, object]]] = {}
        for recommendation in top_candidates:
            sport_key = str(recommendation.get("sport") or recommendation.get("sport_slug") or "unknown").strip().lower() or "unknown"
            bucket = by_sport.setdefault(sport_key, [])
            if len(bucket) < by_sport_cap:
                bucket.append(dict(recommendation))

        # _build_candidate_pool always builds a sport="all" pool (it's cached
        # by date only, not by sport), so without this the requested "sport"
        # filter was applied nowhere: a request for sport=nba or sport=wnba
        # silently got back the same MLB-dominated global ranking as
        # sport=mlb or sport=all. Confirmed live in production: sport=nba and
        # sport=wnba queries returned identical MLB-tagged candidates.
        sport_scoped_candidates = top_candidates if requested_sport == "all" else by_sport.get(requested_sport, [])

        # See _candidate_has_price: unpriced candidates stay in by_sport
        # (flagged) but never occupy a top_opportunities/recommendations
        # slot -- those surfaces are actionable betting opportunities only.
        actionable_candidates = [candidate for candidate in sport_scoped_candidates if not candidate.get("unpriced")]

        if limit_value is None:
            # See _default_unbounded_candidate_cap: an unbounded default on a
            # busy day serializes to tens of MB and fails every persistence
            # fallback, freezing the board readers actually see. Explicit
            # limits from a caller are never touched here.
            top_opportunities = list(actionable_candidates)[: _default_unbounded_candidate_cap()]
        else:
            opportunity_limit = max(int(limit_value), 1) if actionable_candidates else max(int(limit_value), 0)
            top_opportunities = actionable_candidates[:opportunity_limit]

        response_last_updated = _utc_now()
        response_candidate_count = len(candidates)
        response: dict[str, Any] = {
            "ok": True,
            "top_opportunities": top_opportunities,
            "recommendations": [dict(item) for item in top_opportunities],
            "by_sport": by_sport,
            "analysis": None,
            "portfolio": {},
            "parlays": [],
            "selected_date": selected_date,
            "requested_sport": requested_sport,
            "state_last_updated": response_last_updated,
            "last_updated": response_last_updated,
            "snapshot_generated_at": response_last_updated,
            "candidate_count": response_candidate_count,
            "unpriced_candidate_count": unpriced_candidate_count,
            # Exposed so _background_loop's legacy _pending_keys processing
            # (the path actually live in production -- see
            # maybe_record_board_state_to_evaluation_ledger's own docstring)
            # can gate evaluation-ledger recording on it without recomputing
            # it a second time; already reflects any rollover-date
            # substitution above since that branch reassigns this same
            # local variable.
            "source_fingerprint": source_fingerprint,
        }
        print("[intelligence_state] BUILDING_BOARD_CONTRACT", flush=True)
        response["board_contract"] = build_intelligence_board_contract(response)
        print("[intelligence_state] BUILDING_LIVE_PIPELINE_SUMMARY", flush=True)
        response["live_pipeline"] = self._live_pipeline_summary(
            candidate_pool=candidate_pool,
            candidates=candidates,
            top_candidates=top_candidates,
            top_opportunities=top_opportunities,
            board_contract=response["board_contract"],
            selected_date=selected_date,
            sport=str(request_payload.get("sport") or "all").strip().lower() or "all",
        )
        # Carried explicitly from the pool. Every layer between the pool and the
        # served board builds an EXPLICIT key list rather than passing keys
        # through -- so a new key added to the pool reaches nothing unless it is
        # named at each hop. Discovered before deploying rather than after: the
        # shortlist would have been built on the worker, persisted in the pool,
        # and been invisible on the board, which reads
        # _build_intelligence_board_state's output.
        response["layer2_shortlist"] = candidate_pool.get("layer2_shortlist") or {"rows": []}
        response = _decorate_response_with_state_meta(dict(response), None, source="worker", run_key=cache_key, sla_seconds=self._interval_seconds) or dict(response)
        _log_stage_timing("board_publication", (time.perf_counter() - request_started_at) * 1000.0)
        logger.info("BETTING_BOARD_PUBLISH_COMPLETE", extra={"selected_date": selected_date, "candidate_count": response_candidate_count, "snapshot_generated_at": response_last_updated})
        print(
            f"[intelligence_state] BOARD_PUBLICATION_RESPONSE_READY "
            f"selected_date={selected_date} candidate_count={response_candidate_count}",
            flush=True,
        )
        return response

    def _build_intelligence_board_state(self, selected_date: str | None) -> dict[str, Any]:
        # Canonical, per-date, unsliced board state (migration step 2). Built
        # on top of _compute_board_publication_response with sport="all" and
        # no limit -- exactly what that method already computes internally
        # before it (re-)applies a per-request sport/limit slice -- so this
        # doesn't duplicate the candidate-pool/ranking/rollover logic, only
        # the shape of what gets persisted. covered_sports/by_sport are
        # widened to include every sport this pool considered, even ones with
        # zero candidates, which _compute_board_publication_response's own
        # by_sport does not: it only contains sports that actually produced
        # candidates (see _build_candidate_pool's candidate_pools dict, which
        # skips a sport entirely via `if not sport_candidates: continue`).
        base_response = self._compute_board_publication_response(
            {"date": selected_date, "sport": "all", "question": "top edges today"}
        )
        resolved_date = str(base_response.get("selected_date") or selected_date or central_today_iso()).strip() or central_today_iso()
        covered_sports = sorted(self._available_sport_manifests(resolved_date).keys())
        by_sport = {sport_slug: list(candidates) for sport_slug, candidates in dict(base_response.get("by_sport") or {}).items()}
        for sport_slug in covered_sports:
            by_sport.setdefault(sport_slug, [])
        return {
            "selected_date": resolved_date,
            "source_fingerprint": self._source_state_fingerprint(resolved_date),
            "computed_at": _utc_now(),
            "candidate_count": int(base_response.get("candidate_count") or 0),
            "covered_sports": covered_sports,
            "by_sport": by_sport,
            "ranked_all": [dict(item) for item in (base_response.get("top_opportunities") or []) if isinstance(item, Mapping)],
            "board_contract": base_response.get("board_contract"),
            "live_pipeline": base_response.get("live_pipeline"),
            "state_meta": base_response.get("state_meta"),
            # Second hop of the same explicit-key chain (see the matching
            # comment in _compute_board_publication_response). This dict is the
            # persisted artifact web reads via read_intelligence_board_state,
            # and slice_intelligence_board_state_for_request does
            # `dict(normalized_state)`, so once the key is here it survives to
            # the response. Named rather than passed through, deliberately: an
            # artifact that silently absorbs whatever the pool happens to carry
            # is how a 75MB payload got embedded twice.
            "layer2_shortlist": base_response.get("layer2_shortlist") or {"rows": []},
        }

    def queue_board_state_refresh(self, selected_date: str | None = None) -> str:
        # Separate from queue_refresh()/_watched_payloads below -- see the
        # _watched_board_dates comment in __init__. Collapses however many
        # distinct sport-scoped/question-scoped payloads requested a refresh
        # for the same date into one watched date.
        #
        # Persisted immediately (mirroring queue_refresh below), not just
        # held in memory: the web service (SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP=false)
        # is where real requests queue a date, but refresh-worker (=true) is
        # the process whose _background_loop actually drains and writes
        # canonical board state -- two separate processes, two separate
        # IntelligenceStateService instances. Confirmed live 2026-07-22:
        # queuing on web never reached refresh-worker's in-memory
        # _watched_board_dates at all until this was persisted through the
        # same shared STATE_PATH store _sync_persisted_queue_locked already
        # re-reads every background-loop iteration.
        normalized_date = str(selected_date or "").strip() or central_today_iso()
        with self._condition:
            self._watched_board_dates[normalized_date] = normalized_date
            self._watched_board_dates.move_to_end(normalized_date)
            self._trim_ordered_dict(self._watched_board_dates, self._max_snapshots)
            self._persist_locked()
            self._condition.notify_all()
        return normalized_date

    def _drain_one_watched_board_date_async(self) -> None:
        # Never block _background_loop's own legacy queue processing on
        # this -- see the _board_state_drain_thread comment in __init__.
        # Skips launching a second drain while one is already running
        # rather than queueing up overlapping canonical builds; the next
        # loop iteration will try again, and _watched_board_dates isn't
        # touched by this check so nothing queued is lost in the meantime.
        with self._condition:
            existing_thread = self._board_state_drain_thread
            if existing_thread is not None and existing_thread.is_alive():
                return
            thread = threading.Thread(
                target=self._drain_one_watched_board_date_marked,
                name="syndicate-board-state-drain",
                daemon=True,
            )
            self._board_state_drain_thread = thread
            thread.start()

    def _drain_one_watched_board_date_marked(self) -> None:
        """`#632`: the drain, marked so per-request memory attribution excludes it.

        THIS is where the intelligence-state work allocates -- the loop itself
        only decides whether to launch it, and the build runs on this separate
        `syndicate-board-state-drain` thread. Marking the loop would have marked
        the wrong thread.

        Wrapped at the THREAD TARGET rather than inside the function so the
        marking cannot be skipped by an early return, and so a raise still clears
        the counter through `background_work`'s `finally`. A leaked counter would
        make every later request read as background-contended and attribution
        would fall silently to zero -- the instrument would go blind while still
        emitting.
        """
        from syndicate.features.shared.memory_observability import background_work

        with background_work():
            self._drain_one_watched_board_date()

    def _drain_one_watched_board_date(self) -> None:
        selected_date: str | None = None
        with self._condition:
            if self._watched_board_dates:
                selected_date, _ = self._watched_board_dates.popitem(last=False)
                # Persist the pop immediately -- otherwise the next
                # _sync_persisted_queue_locked() call (top of every
                # _background_loop iteration) re-reads the still-stale
                # persisted copy and resurrects the date this process just
                # drained, redraining it every single iteration forever.
                self._persist_locked()
        if not selected_date:
            return
        try:
            state = self._build_intelligence_board_state(selected_date)
            write_intelligence_board_state(state)
            logger.info("BOARD_STATE_WRITTEN", extra={"selected_date": selected_date, "candidate_count": state.get("candidate_count")})
            maybe_record_board_state_to_evaluation_ledger(state)
        except Exception as exc:
            logger.info("BOARD_STATE_DRAIN_FAILED", extra={"selected_date": selected_date, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[intelligence_state] BOARD_STATE_DRAIN_FAILED selected_date={selected_date} error={exc}", flush=True)

    def _compute_response(self, payload: dict[str, Any], *, force_refresh: bool = False) -> dict[str, Any]:
        request_started_at = time.perf_counter()
        request_payload = dict(payload)
        # #94 follow-up. Captured before selected_date is resolved below, and
        # BEFORE this dict is mutated by a rollover -- see its use at the
        # rollover trigger. Confirmed live 2026-07-27: an EXPLICIT
        # date=2026-07-27 request (via force_refresh) got served WNBA-only,
        # 2026-07-28 content, because the rollover trigger only checked
        # "does the resolved date equal today", never "did the caller ask
        # for a specific date on purpose" -- so a single transient empty
        # read for today (plausible under the heavy concurrent MLB-sim load
        # this evening) silently substituted tomorrow's slate for an
        # explicit request, not just the dateless default. Under the #94
        # board-window redesign this trigger is now fully obsolete for any
        # caller that carries a date -- today and tomorrow are already
        # independently tracked and computed by _ensure_default_board_window_watched,
        # so there is no longer a legitimate reason for "today"'s own cycle
        # to internally substitute tomorrow's content.
        payload_had_explicit_date = bool(str(payload.get("date") or payload.get("selected_date") or "").strip())
        question = str(request_payload.get("question") or "").strip() or "top edges today"
        selected_date = str(request_payload.get("date") or request_payload.get("selected_date") or "").strip() or None
        requested_sport = str(request_payload.get("sport") or "all").strip().lower() or "all"
        limit = request_payload.get("limit")
        try:
            limit_value = int(limit) if limit is not None and str(limit).strip() else None
        except Exception:
            limit_value = None

        source_fingerprint = self._source_state_fingerprint(selected_date)
        cache_key = _payload_key(request_payload)
        logger.info("BETTING_BOARD_REFRESH_START", extra={"selected_date": selected_date, "force_refresh": bool(force_refresh), "question": question})
        with self._condition:
            snapshot = self._snapshots.get(cache_key)
            if not force_refresh and snapshot is not None and snapshot.source_fingerprint == source_fingerprint and not self._is_stale(snapshot):
                _log_stage_timing("request_total", (time.perf_counter() - request_started_at) * 1000.0)
                return dict(snapshot.response)

        # #56/#98/#109: hard structural gate -- a cache hit above is a cheap
        # read and always allowed; only a genuine miss reaching the actual
        # heavy compute below is refused when in a live web request on a
        # hosted deployment. See request_path_guard.refuse_if_compute_in_request_path.
        from syndicate.features.shared.request_path_guard import refuse_if_compute_in_request_path

        refuse_if_compute_in_request_path("_compute_response")

        guard_acquired = self._execution_guard.acquire(blocking=False)
        if not guard_acquired:
            with self._condition:
                snapshot = self._snapshots.get(cache_key)
                if snapshot is not None:
                    _log_stage_timing("request_total", (time.perf_counter() - request_started_at) * 1000.0)
                    return _decorate_response_with_state_meta(dict(snapshot.response), snapshot, source="worker", run_key=snapshot.key, sla_seconds=self._interval_seconds)
                if self._latest_key and self._latest_key in self._snapshots:
                    _log_stage_timing("request_total", (time.perf_counter() - request_started_at) * 1000.0)
                    latest_snapshot = self._snapshots[self._latest_key]
                    return _decorate_response_with_state_meta(dict(latest_snapshot.response), latest_snapshot, source="worker", run_key=latest_snapshot.key, sla_seconds=self._interval_seconds)
            return {"ok": False, "error": "intelligence worker busy", "response": {}, "top_opportunities": [], "by_sport": {}, "analysis": None}

        try:
            with self._condition:
                self._last_run_key = cache_key
                self._last_run_started_at = time.time()

            candidate_pool = _timed_candidate_pool(self._build_candidate_pool, selected_date, source_fingerprint)
            self._refresh_layer2_after_build_abort(selected_date, candidate_pool)
            candidate_pool_count = int(candidate_pool.get("candidate_count") or 0)
            if candidate_pool_count <= 0 and selected_date == central_today_iso() and not payload_had_explicit_date:
                rollover_date = _next_supported_intelligence_date(selected_date)
                if rollover_date and rollover_date != selected_date:
                    rollover_fingerprint = self._source_state_fingerprint(rollover_date)
                    rollover_pool = self._build_candidate_pool(rollover_date, rollover_fingerprint)
                    rollover_count = int(rollover_pool.get("candidate_count") or 0)
                    # See the matching comment in _compute_board_publication_response:
                    # only commit to the rollover if it actually beats today,
                    # otherwise a transient zero for today permanently pins
                    # the board to a guaranteed-empty tomorrow.
                    if rollover_count > candidate_pool_count:
                        logger.info("BETTING_BOARD_REFRESH_DATE", extra={"requested_date": selected_date, "selected_date": rollover_date, "rollover": True})
                        selected_date = rollover_date
                        request_payload["date"] = rollover_date
                        source_fingerprint = rollover_fingerprint
                        cache_key = _payload_key(request_payload)
                        candidate_pool = rollover_pool
                        candidate_pool_count = rollover_count
            logger.info("BETTING_BOARD_REFRESH_DATE", extra={"requested_date": str(payload.get("date") or payload.get("selected_date") or "").strip() or None, "selected_date": selected_date, "candidate_count": candidate_pool_count})
            candidates = [self._serialize_candidate(candidate) for candidate in candidate_pool.get("candidates") if isinstance(candidate, Mapping)]

            ranked_candidates = _profile_stage("candidate_scoring", _balanced_recommendation_order, candidates)
            if ranked_candidates:
                top_candidates = [dict(candidate) for candidate in ranked_candidates if isinstance(candidate, Mapping)]
            elif candidates:
                top_candidates = self._rank_fallback_candidates(candidates)
            else:
                top_candidates = []

            # Each sport's list is capped (see _default_unbounded_by_sport_cap
            # and the matching comment in _compute_board_publication_response)
            # so a dominant sport on a busy day cannot alone blow the
            # persisted payload past the keyvalue/artifact-publish ceilings.
            by_sport_cap = _default_unbounded_by_sport_cap()
            by_sport: dict[str, list[dict[str, object]]] = {}
            for recommendation in top_candidates:
                sport_key = str(recommendation.get("sport") or recommendation.get("sport_slug") or "unknown").strip().lower() or "unknown"
                bucket = by_sport.setdefault(sport_key, [])
                if len(bucket) < by_sport_cap:
                    bucket.append(dict(recommendation))

            # See the matching comment in _compute_board_publication_response:
            # _build_candidate_pool always builds a sport="all" pool, so
            # without this the requested sport filter was never actually
            # applied to the flat recommendations/top_opportunities list.
            sport_scoped_candidates = top_candidates if requested_sport == "all" else by_sport.get(requested_sport, [])

            if limit_value is None:
                # See _default_unbounded_candidate_cap.
                top_opportunities = list(sport_scoped_candidates)[: _default_unbounded_candidate_cap()]
            else:
                opportunity_limit = max(int(limit_value), 1) if sport_scoped_candidates else max(int(limit_value), 0)
                top_opportunities = sport_scoped_candidates[:opportunity_limit]

            response_build_started_at = time.perf_counter()
            if self._app is not None:
                with self._app.app_context():
                    analysis_result = run_routed_intelligence_pipeline(request_payload)
            else:
                analysis_result = run_routed_intelligence_pipeline(request_payload)
            if hasattr(analysis_result, "to_dict"):
                analysis = analysis_result.to_dict()
            elif isinstance(analysis_result, dict):
                analysis = dict(analysis_result)
            else:
                analysis = {}

            analysis_recommendations = analysis.get("recommendations") if isinstance(analysis.get("recommendations"), list) else []
            if not any(isinstance(item, dict) for item in analysis_recommendations):
                fallback_recommendations = [self._serialize_candidate(item) for item in top_opportunities if isinstance(item, Mapping)]
                if fallback_recommendations:
                    analysis["recommendations"] = fallback_recommendations
                    if not isinstance(analysis.get("picks"), list) or not analysis.get("picks"):
                        analysis["picks"] = [self._serialize_candidate(item) for item in fallback_recommendations]
                    if not isinstance(analysis.get("top_live_opportunities"), list) or not analysis.get("top_live_opportunities"):
                        analysis["top_live_opportunities"] = [self._serialize_candidate(item) for item in fallback_recommendations]

            response: dict[str, Any] = {
                "ok": True,
                "top_opportunities": top_opportunities,
                "by_sport": by_sport,
                "analysis": analysis,
                "candidate_pool": candidate_pool,
                "selected_date": selected_date,
            }
            # The engine's recommendations reflect the question's own
            # preferences (plus-money-only, explicit limit, market filters);
            # the candidate pool does not. Set them here so
            # _promote_board_contract_cards' fill-when-empty guard leaves
            # them alone -- otherwise every query response serves the
            # unfiltered pool at top level and the query contract only
            # survives on the nested analysis.
            analysis_recommendations = [dict(item) for item in (analysis.get("recommendations") or []) if isinstance(item, dict)]
            if analysis_recommendations:
                # An explicit limit param caps what the caller is served; the
                # no-param board default stays uncapped by design ("the board
                # should show every real candidate" -- see
                # run_intelligence_query's correlation-cap removal note).
                if limit_value is not None:
                    analysis_recommendations = analysis_recommendations[: max(int(limit_value), 0)]
                response["recommendations"] = analysis_recommendations
            # Same promotion, for the same reason: run_routed_intelligence_pipeline's
            # post-processing (_build_structured_response) sets this on the
            # analysis result, but nothing copied it up to the query
            # response's own top level -- callers reading
            # response["structured_response"] (the summary/key_factors/
            # risks/confidence bundle) always saw an absent key.
            analysis_structured_response = analysis.get("structured_response")
            if isinstance(analysis_structured_response, dict) and analysis_structured_response:
                response["structured_response"] = dict(analysis_structured_response)
            response_last_updated = _utc_now()
            response_candidate_count = len(candidates)
            response["state_last_updated"] = response_last_updated
            response["last_updated"] = response_last_updated
            response["snapshot_generated_at"] = response_last_updated
            response["candidate_count"] = response_candidate_count
            if analysis:
                analysis["state_last_updated"] = response_last_updated
                analysis["last_updated"] = response_last_updated
                analysis["snapshot_generated_at"] = response_last_updated
                analysis["candidate_count"] = response_candidate_count
                response["response"] = analysis
            board_payload = dict(response)
            board_payload["board"] = _build_board_dictionary(ranked_candidates)
            response["board_contract"] = build_intelligence_board_contract(board_payload)
            response["live_pipeline"] = self._live_pipeline_summary(
                candidate_pool=candidate_pool,
                candidates=candidates,
                top_candidates=top_candidates,
                top_opportunities=top_opportunities,
                board_contract=response["board_contract"],
                selected_date=selected_date,
                sport=str(request_payload.get("sport") or "all").strip().lower() or "all",
            )
            response = _promote_board_contract_cards(response)
            _log_stage_timing("response_building", (time.perf_counter() - response_build_started_at) * 1000.0)
            response = _decorate_response_with_state_meta(dict(response), None, source="worker", run_key=cache_key, sla_seconds=self._interval_seconds) or dict(response)
            logger.info("BETTING_BOARD_REFRESH_CANDIDATE_COUNT", extra={"selected_date": selected_date, "candidate_count": response_candidate_count})
            persist_on_request_path = not _env_bool("SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP", default=False)
            with self._condition:
                snapshot = IntelligenceSnapshot(
                    key=cache_key,
                    payload=dict(request_payload),
                    response=dict(response),
                    computed_at=_utc_now(),
                    source_fingerprint=source_fingerprint,
                )
                self._snapshots[snapshot.key] = snapshot
                self._snapshots.move_to_end(snapshot.key)
                self._latest_key = snapshot.key
                self._last_run_finished_at = time.time()
                self._trim_ordered_dict(self._snapshots, self._max_snapshots)
                if persist_on_request_path:
                    logger.info("before _persist_locked", extra={"candidate_count": response_candidate_count})
                    self._persist_locked()
                    logger.info("after _persist_locked", extra={"candidate_count": response_candidate_count})
                else:
                    logger.info("COMPUTE_RESPONSE PERSIST DEFERRED", extra={"candidate_count": response_candidate_count})
            _log_stage_timing("request_total", (time.perf_counter() - request_started_at) * 1000.0)
            logger.info("before return", extra={"candidate_count": response_candidate_count})
            logger.info("BETTING_BOARD_REFRESH_COMPLETE", extra={"selected_date": selected_date, "candidate_count": response_candidate_count, "snapshot_generated_at": response_last_updated})
            return response
        finally:
            if guard_acquired:
                self._execution_guard.release()

    def _is_stale(self, snapshot: IntelligenceSnapshot) -> bool:
        try:
            computed_at = time.strptime(snapshot.computed_at, "%Y-%m-%dT%H:%M:%SZ")
            # 2026-07-20: time.mktime() interprets its struct_time argument
            # as LOCAL time -- but computed_at is a "...Z"-suffixed UTC
            # timestamp (see _utc_now()), and every service here runs with
            # TZ=America/Chicago. That mismatch made computed_epoch land
            # ~5-6 hours ahead of the true value, so
            # time.time() - computed_epoch came out deeply negative and
            # never crossed _interval_seconds -- every snapshot silently
            # read as "fresh" for ~5-6 hours after it was actually computed,
            # regardless of the configured interval. Confirmed in
            # production: this is very likely why refresh-worker's own
            # stale-snapshot re-queue check never fired, and why an
            # earlier staleness fix on the read side (345dd3d3) didn't
            # actually resolve serving hours-old snapshots -- the
            # staleness check itself was broken. calendar.timegm()
            # interprets the struct_time as UTC, matching how it was built.
            computed_epoch = calendar.timegm(computed_at)
        except Exception:
            return True
        return (time.time() - computed_epoch) >= self._interval_seconds

    @staticmethod
    def _snapshot_age_seconds(snapshot: IntelligenceSnapshot | None) -> float | None:
        if snapshot is None:
            return None
        try:
            computed_at = time.strptime(snapshot.computed_at, "%Y-%m-%dT%H:%M:%SZ")
            computed_epoch = calendar.timegm(computed_at)
        except Exception:
            return None
        return round(max(0.0, time.time() - computed_epoch), 3)

    @staticmethod
    def _trim_ordered_dict(items: OrderedDict[str, Any], limit: int) -> None:
        while len(items) > limit:
            items.popitem(last=False)

    def _load_persisted_state_locked(self, *, force: bool = False) -> None:
        if self._loaded_from_disk and not force and _state_backend_kind() != "keyvalue":
            return
        if force or _state_backend_kind() == "keyvalue":
            self._snapshots.clear()
            self._latest_key = None
            self._watched_payloads.clear()
            self._pending_keys.clear()
            self._watched_board_dates.clear()
        payload = _read_query_state_payload()
        self._loaded_from_disk = True
        if not isinstance(payload, dict):
            return
        snapshots = payload.get("snapshots")
        if isinstance(snapshots, dict):
            for key, raw_snapshot in snapshots.items():
                if not isinstance(raw_snapshot, dict):
                    continue
                response = raw_snapshot.get("response")
                if not isinstance(response, dict):
                    continue
                snapshot = IntelligenceSnapshot(
                    key=str(key),
                    payload=dict(raw_snapshot.get("payload") or {}),
                    response=dict(response),
                    computed_at=str(raw_snapshot.get("computed_at") or _utc_now()),
                    source_fingerprint=str(raw_snapshot.get("source_fingerprint") or ""),
                )
                self._snapshots[snapshot.key] = snapshot
        watched_payloads = payload.get("watched_payloads")
        if isinstance(watched_payloads, dict):
            for key, raw_payload in watched_payloads.items():
                if not isinstance(raw_payload, dict):
                    continue
                self._watched_payloads[str(key)] = dict(raw_payload)
            self._trim_ordered_dict(self._watched_payloads, self._max_snapshots)
        pending_keys = payload.get("pending_keys")
        if isinstance(pending_keys, dict):
            for key, raw_payload in pending_keys.items():
                if not isinstance(raw_payload, dict):
                    continue
                self._pending_keys[str(key)] = dict(raw_payload)
            self._trim_ordered_dict(self._pending_keys, self._max_snapshots)
        watched_board_dates = payload.get("watched_board_dates")
        if isinstance(watched_board_dates, dict):
            for key, raw_date in watched_board_dates.items():
                self._watched_board_dates[str(key)] = str(raw_date)
            self._trim_ordered_dict(self._watched_board_dates, self._max_snapshots)
        self._latest_key = str(payload.get("latest_key") or "").strip() or (next(reversed(self._snapshots)) if self._snapshots else None)

    def _sync_persisted_queue_locked(self) -> None:
        # #322: queue fields only. `snapshots` is 33MB and nothing below reads it.
        payload = _read_query_state_payload(include_snapshots=False)
        if not isinstance(payload, dict):
            return
        watched_payloads = payload.get("watched_payloads")
        if isinstance(watched_payloads, dict):
            self._watched_payloads.clear()
            for key, raw_payload in watched_payloads.items():
                if not isinstance(raw_payload, dict):
                    continue
                self._watched_payloads[str(key)] = dict(raw_payload)
            self._trim_ordered_dict(self._watched_payloads, self._max_snapshots)
        pending_keys = payload.get("pending_keys")
        if isinstance(pending_keys, dict):
            self._pending_keys.clear()
            for key, raw_payload in pending_keys.items():
                if not isinstance(raw_payload, dict):
                    continue
                self._pending_keys[str(key)] = dict(raw_payload)
            self._trim_ordered_dict(self._pending_keys, self._max_snapshots)
        watched_board_dates = payload.get("watched_board_dates")
        if isinstance(watched_board_dates, dict):
            self._watched_board_dates.clear()
            for key, raw_date in watched_board_dates.items():
                self._watched_board_dates[str(key)] = str(raw_date)
            self._trim_ordered_dict(self._watched_board_dates, self._max_snapshots)

    def _persist_locked(self) -> None:
        print(f"[intelligence_state] PERSIST_LOCKED_BEGIN latest_key={self._latest_key} snapshot_count={len(self._snapshots)}", flush=True)
        latest_snapshot = self._snapshots.get(self._latest_key or "") if self._latest_key else None
        latest_key_to_write = self._latest_key
        snapshots_payload = {
            key: {
                "key": snapshot.key,
                "payload": snapshot.payload,
                "response": _query_state_persist_response(snapshot.response),
                "computed_at": snapshot.computed_at,
                "source_fingerprint": snapshot.source_fingerprint,
            }
            for key, snapshot in self._snapshots.items()
        }
        if not self._snapshots:
            # This process's own in-memory view has no real computed
            # snapshots -- e.g. a freshly booted worker (a deploy, or
            # gunicorn respawning a crashed/timed-out worker) whose
            # boot-time _load_persisted_state_locked() call raced with, or
            # simply hasn't yet synced, a sibling process's (refresh-worker)
            # already-persisted state. STATE_PATH is a single shared
            # key/file across every process, so blindly writing an empty
            # "snapshots"/"latest_key" here -- which start() does
            # unconditionally on every boot to make its own boot-time queue
            # enqueue durable -- was confirmed in production to wipe a
            # perfectly good board the instant any worker restarted,
            # independent of whether refresh-worker itself was healthy.
            # Preserve whatever the shared store currently has instead of
            # regressing it to empty; the queue-related fields below still
            # get written from this process's own state either way.
            # #322: must decompress. A raw read here would see the envelope
            # instead of a snapshots dict, fail the isinstance check below, and
            # write this booting process's EMPTY snapshots over a sibling's good
            # board -- precisely the regression the comment above exists to
            # prevent. `_read_query_state_payload` returns None rather than a
            # half-understood payload, which fails the same check safely.
            existing = _read_query_state_payload()
            existing_snapshots = existing.get("snapshots") if isinstance(existing, dict) else None
            if isinstance(existing_snapshots, dict) and existing_snapshots:
                snapshots_payload = existing_snapshots
                latest_key_to_write = existing.get("latest_key")
                existing_latest = snapshots_payload.get(latest_key_to_write) if latest_key_to_write else None
                if isinstance(existing_latest, dict) and isinstance(existing_latest.get("response"), dict):
                    latest_snapshot = IntelligenceSnapshot(
                        key=str(existing_latest.get("key") or latest_key_to_write),
                        payload=dict(existing_latest.get("payload") or {}),
                        response=dict(existing_latest.get("response") or {}),
                        computed_at=str(existing_latest.get("computed_at") or _utc_now()),
                        source_fingerprint=str(existing_latest.get("source_fingerprint") or ""),
                    )
        payload = {
            "latest_key": latest_key_to_write,
            "updated_at": _utc_now(),
            "watched_payloads": dict(self._watched_payloads),
            "pending_keys": dict(self._pending_keys),
            "watched_board_dates": dict(self._watched_board_dates),
            "snapshots": snapshots_payload,
        }
        # 2026-07-27: the first genuinely populated board killed the worker's
        # background loop THREAD, right here. 27 real candidates made each
        # snapshot's response ~4.6MB; this payload carries every snapshot's
        # full response (snapshots=10,896,866 bytes for 7 of them, per
        # KEYVALUE_PAYLOAD_COMPOSITION), the store's #60 guard raised
        # KeyValuePayloadTooLarge -- loudly and correctly -- and nothing here
        # caught it. The exception escaped _background_loop, the thread died,
        # the board froze on its 00:04:13Z snapshot, AND the execution guard
        # (acquired at the top of the loop body, released after this returns,
        # not in a finally) stayed held, so the MLB sim launcher deferred on
        # intelligence_pipeline_busy against a pipeline that no longer
        # existed. Exactly the failure #43's closure flagged as
        # deployed-but-unproven.
        #
        # Two rules, both enforced below:
        # - a persist failure must NEVER propagate: durability here is
        #   best-effort by design (the queue fields exist for cross-process
        #   visibility, the snapshots for reboot warm-start), and every
        #   caller -- the loop, the eviction sweep, request-path queueing --
        #   is worse off dead than un-persisted for one cycle;
        # - when the payload is the problem, shrink it deterministically
        #   rather than give up: full responses newest-first within a byte
        #   budget, metadata-only beyond it. _load_persisted_state_locked
        #   already skips entries whose response is not a dict, so a stripped
        #   entry degrades to "recompute that key after a reboot", nothing
        #   else changes.
        #
        # #322: compression is now the FIRST line and the trim is the second.
        # Measured 2026-08-10T01:25:26Z, this write was refused every cycle at
        # snapshots=33,017,421 against 8,388,608, so the trim below was running
        # constantly and every trimmed entry is a key that must be recomputed
        # after a reboot. Compressing first means the trim fires only when a
        # state is genuinely enormous rather than merely rich. It is KEPT, not
        # replaced -- compression buys ~17x, not infinity.
        try:
            _write_query_state_payload(payload)
        except KeyValuePayloadTooLarge:
            payload["snapshots"] = _budgeted_snapshots_payload(snapshots_payload, latest_key_to_write)
            try:
                _write_query_state_payload(payload)
                print(
                    f"[intelligence_state] STATE_PERSIST_TRIMMED latest_key={latest_key_to_write} "
                    f"kept_full={sum(1 for entry in payload['snapshots'].values() if isinstance(entry.get('response'), dict))} "
                    f"of={len(payload['snapshots'])}",
                    flush=True,
                )
            except Exception as exc:
                # Even latest-only did not fit (or the store failed outright).
                # The in-memory board still serves; say so and survive.
                print(f"[intelligence_state] STATE_PERSIST_FAILED {type(exc).__name__}: {exc}", flush=True)
        except Exception as exc:
            print(f"[intelligence_state] STATE_PERSIST_FAILED {type(exc).__name__}: {exc}", flush=True)
        if latest_snapshot is not None:
            try:
                # #93 follow-up: keyed by latest_snapshot's OWN date (matching
                # write_latest_intelligence_state's fix), not wall-clock today
                # -- self._latest_key should only ever reach here already
                # representing today-or-dateless (see the promotion guard in
                # _background_loop), but deriving the path from the actual
                # content rather than assuming is the same hardening either way.
                latest_snapshot_date = str(latest_snapshot.payload.get("date") or latest_snapshot.payload.get("selected_date") or "").strip() or None
                daily_paths = _intelligence_state_daily_paths(latest_snapshot_date)
                latest_response = dict(latest_snapshot.response or {}) if isinstance(latest_snapshot.response, dict) else {}
                # _write_state_payload, not a raw write_json_file: this write
                # had no size fallback at all until now -- every cycle where
                # the real board_snapshot payload (measured 10.47MB on a full
                # slate) exceeded the 8MB keyvalue ceiling just failed here
                # with nothing persisted, silently freezing board_snapshot.json
                # at whatever last happened to fit. write_latest_intelligence_
                # state's own board_snapshot write already uses this same
                # helper (#105); this path -- reached via _persist_locked, not
                # that function -- was the one still missing it.
                # #317. THIS is the write that actually runs on the live loop,
                # and it was the one still uncompacted. Four commits added
                # aliasing to `write_latest_intelligence_state`'s board_snapshot
                # write at :2249 and every one of them was inert, because the
                # background loop reaches board_snapshot through _persist_locked
                # instead. Measured 2026-08-10 01:01:18Z on the deploy that
                # supposedly fixed this:
                #
                #   board_contract 8,073,892 | top_live_opportunities 8,072,869
                #   top_opportunities 8,019,382 | recommendations 8,019,382
                #   by_sport 4,531,059                       total 30,137,809
                #
                # top_opportunities and recommendations byte-identical in size
                # and neither aliased -- the signature of compaction never
                # having run, not of it running and failing.
                #
                # The comment above records the same lesson one layer down:
                # this path was ALSO the last to get _write_state_payload's size
                # fallback. Two independent fixes have now had to be applied
                # here separately after being applied at :2249 first. If a third
                # is ever needed, extract the pair into one helper rather than
                # patching this site again.
                #
                # A third was needed (compression, #317). Extracted, as asked --
                # this site and its sibling now build the payload through the
                # SAME function, so the next fix cannot land on one and miss the
                # other. See `_board_snapshot_persist_payload`.
                compacted_board_snapshot = _board_snapshot_persist_payload(
                    latest_response,
                    selected_date=latest_snapshot_date,
                    latest_key=latest_snapshot.key,
                )
                _write_state_payload(BOARD_SNAPSHOT_PATH, compacted_board_snapshot)
                _write_state_payload(daily_paths["board_snapshot"], compacted_board_snapshot)
            except Exception as exc:
                # _write_state_payload itself never raises (it swallows and
                # logs its own ARTIFACT_FALLBACK_FAILED) -- this remains as a
                # backstop against anything upstream of it (e.g. building
                # board_snapshot_payload itself) so a persist problem still
                # cannot take the thread down.
                print(f"[intelligence_state] BOARD_SNAPSHOT_PERSIST_FAILED {type(exc).__name__}: {exc}", flush=True)


_INTELLIGENCE_STATE_SERVICE = IntelligenceStateService()


def start_intelligence_state_background_loop(app: Flask | None = None) -> bool:
    """Start the board loop, and alongside it the venue price loop.

    THE VENUE LOOP IS HOSTED HERE, and that is a deliberate second choice. Its
    natural home is a worker entrypoint, but on 2026-08-27 both were claimed by
    other open lanes -- `scripts/run_refresh_worker.py` by
    `exchange-markets-api-integration` and
    `scripts/run_live_odds_refresh_worker.py` by `open-bet-live-status` -- and
    editing across a lane is not worth a nicer import site. This function is
    already the single place the refresh-worker turns background work on, so
    the behaviour is right even if the address is borrowed.

    It is a SEPARATE THREAD on purpose. The whole point is that venue price
    refresh stops being gated by the board build's 680-874s period; starting it
    from inside the board loop would reproduce exactly the coupling this is
    meant to remove.

    Returns the BOARD loop's result unchanged -- every existing caller reads it
    as "did the board loop start", and quietly widening that to mean "did both
    start" would let a disabled venue loop read as a failed board loop.
    """
    started = _INTELLIGENCE_STATE_SERVICE.start(app)
    try:
        from pipeline.venue_odds_loop import start_venue_odds_loop

        start_venue_odds_loop()
    except Exception as exc:
        # A venue loop that cannot start must never take the board loop with
        # it. Same rule every other optional subsystem on this worker follows.
        print(f"[intelligence_state] VENUE_ODDS_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)
    return started


def queue_intelligence_state_refresh(payload: dict[str, Any]) -> str:
    return _INTELLIGENCE_STATE_SERVICE.queue_refresh(payload)


def queue_board_state_refresh(selected_date: str | None = None) -> str:
    return _INTELLIGENCE_STATE_SERVICE.queue_board_state_refresh(selected_date)


def get_latest_intelligence_state_response(payload: dict[str, Any], *, refresh: bool = False, wait: bool = True, force_refresh: bool = True) -> dict[str, Any] | None:
    return _INTELLIGENCE_STATE_SERVICE.read_latest_response(payload, force_refresh=force_refresh)


def get_intelligence_state_response(payload: dict[str, Any], *, refresh: bool = False, wait: bool = True, force_refresh: bool = True) -> dict[str, Any] | None:
    return _INTELLIGENCE_STATE_SERVICE.get_response(payload, refresh=refresh, wait=wait, force_refresh=force_refresh)


def compute_intelligence_state_response(payload: dict[str, Any], *, force_refresh: bool = True) -> dict[str, Any] | None:
    return _INTELLIGENCE_STATE_SERVICE._compute_response(payload, force_refresh=force_refresh)


def read_latest_intelligence_state_response(
    payload: dict[str, Any] | None = None,
    *,
    force_refresh: bool = True,
    allow_latest_fallback: bool = False,
) -> dict[str, Any] | None:
    response = _INTELLIGENCE_STATE_SERVICE.read_latest_response(
        payload,
        force_refresh=force_refresh,
        allow_latest_fallback=allow_latest_fallback,
    )
    return _promote_board_contract_cards(response) if isinstance(response, dict) else response


_COMBINED_INTELLIGENCE_RESPONSE_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
# Lane `live-inplay-board-cadence`: the newest in-play overlay mtime each cached
# board was built against. The overlay changes every grid tick (~2-3 min), but
# the board above is cached for SYNDICATE_INTELLIGENCE_COMBINED_BOARD_CACHE_SECONDS
# (180 s on web), which added up to 3 min to every in-play price. A newer overlay
# file now refuses the cache hit, after `inplay_overlay_cache_min_age_seconds()`.
_COMBINED_OVERLAY_MTIME_BY_KEY: dict[tuple[Any, ...], float] = {}
# Lever 1 of the same lane `[2026-09-21, user decision "yes start on lever 1"]`: the
# expiry above only takes effect when a REQUEST arrives, so a new overlay waited for
# the next visitor (~56 s per gunicorn worker measured on 2026-09-20) and that
# visitor then paid a 5-18 s rebuild. The warmer below rebuilds a board someone is
# WATCHING as soon as a newer overlay lands. It is per process: each worker keeps its
# own cache, and each warms only the keys its own requests created.
_COMBINED_BOARD_ACTIVE_KEYS: dict[tuple[Any, ...], float] = {}
_COMBINED_BOARD_ACTIVE_WINDOW_SECONDS = 600.0
_COMBINED_BOARD_WARMER_LOCK = threading.Lock()
_COMBINED_BOARD_WARMER_STARTED = False
# `#632`: one rebuild at a time for a given key. NOT a cache -- the store above
# stays exactly as it is, because its bound is ROW COUNT and this cache measured
# 37.50 MB while obeying its 32-entry cap. A generic entry-capped cache would
# reintroduce that. The lease is 90 s: longer than the 18 s worst rebuild, short
# enough that a builder which dies without releasing delays the key rather than
# wedging it.
_COMBINED_INTELLIGENCE_SINGLE_FLIGHT = SingleFlight(lease_seconds=90.0)
# How far past the TTL a value may be served WHILE A REBUILD IS IN FLIGHT. In
# practice the served value is at most TTL + rebuild (~33 s) old; this is the
# outer guard, not the expected age.
_COMBINED_BOARD_STALE_TTL_MULTIPLE = 10.0
_COMBINED_INTELLIGENCE_RESPONSE_CACHE_MAX_ENTRIES = 32
# `#632`: THE ENTRY COUNT WAS THE WRONG DIMENSION. This cache measured
# **37.50 MB** on a live worker while obeying its 32-entry cap, because entry
# size varies by orders of magnitude with slate size -- a cap that cannot see
# bytes cannot bound them.
#
# Row count is the proxy, and it is O(1). Per-insert SIZING was measured and
# rejected: an accurate deep walk costs 228 ms on a 3,000-row payload; a cheap
# truncated walk reported 11.31 MB as 1.44 MB (an 8x under-report, which would
# admit huge entries while believing them small); `json.dumps` costs 70-174 ms
# AND allocates a multi-MB transient string on a service that is OOMing.
_COMBINED_INTELLIGENCE_RESPONSE_CACHE_MAX_ROWS = 4000


def _combined_intelligence_cache_limit(env_key: str, default: int) -> int:
    raw_value = str(os.environ.get(env_key) or "").strip()
    if not raw_value:
        return default
    try:
        parsed = int(raw_value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _combined_intelligence_cache_rows(payload: Any) -> int:
    if not isinstance(payload, Mapping):
        return 0
    return len(payload.get("top_opportunities") or ())


def _prune_combined_intelligence_response_cache() -> None:
    """Evict oldest-first until BOTH bounds hold. `#632`.

    A LOOP, because the previous eviction popped exactly ONE entry per insert:
    a cache that got over budget by more than one entry could never catch up,
    and nothing reported that it was over.

    ALWAYS KEEPS ONE ENTRY. Without that floor a single slate larger than the
    row budget would be evicted immediately after every insert, turning the
    cache into a permanent miss and making every request rebuild the board --
    which costs far more than the memory it saves.
    """
    cache = _COMBINED_INTELLIGENCE_RESPONSE_CACHE
    max_entries = _combined_intelligence_cache_limit(
        "SYNDICATE_INTELLIGENCE_CACHE_MAX_ENTRIES",
        _COMBINED_INTELLIGENCE_RESPONSE_CACHE_MAX_ENTRIES)
    max_rows = _combined_intelligence_cache_limit(
        "SYNDICATE_INTELLIGENCE_CACHE_MAX_ROWS",
        _COMBINED_INTELLIGENCE_RESPONSE_CACHE_MAX_ROWS)
    while len(cache) > 1:
        rows = sum(_combined_intelligence_cache_rows(value[1]) for value in cache.values())
        if len(cache) <= max_entries and rows <= max_rows:
            return
        oldest_key = min(cache, key=lambda key: cache[key][0])
        cache.pop(oldest_key, None)


def _combined_board_overlay_state(
    requested_dates: list[str],
    cached: tuple[float, dict[str, Any]] | None,
    cache_key: tuple[Any, ...],
) -> tuple[float, bool]:
    """(newest overlay mtime now, whether it expires `cached`).

    Compares file mtimes with the mtime the entry was BUILT against, captured
    before the build read any overlay, so an overlay landing mid-build still
    expires the entry on the next request. Any failure keeps the plain TTL.
    """
    try:
        from syndicate.features.shared.book_grid_artifact import (
            inplay_overlay_cache_expiry_enabled,
            inplay_overlay_cache_min_age_seconds,
            newest_inplay_overlay_mtime,
        )

        if not inplay_overlay_cache_expiry_enabled():
            return 0.0, False
        newest = newest_inplay_overlay_mtime(requested_dates)
        min_age = inplay_overlay_cache_min_age_seconds()
    except Exception as exc:  # noqa: BLE001 -- a failed check must never cost the board
        print(f"[intelligence_state] COMBINED_BOARD_OVERLAY_CHECK_FAILED {type(exc).__name__}: {exc}", flush=True)
        return 0.0, False
    if cached is None:
        return newest, False
    expired = newest > _COMBINED_OVERLAY_MTIME_BY_KEY.get(cache_key, 0.0) and (time.time() - cached[0]) >= min_age
    return newest, expired


def combined_board_overlay_warmer_state() -> tuple[bool, str]:
    """(enabled, why). ON by default only on a hosted deployment, which is web in practice:
    every caller of `read_combined_intelligence_response` is a web route, and the warmer
    starts lazily from that function. OFF in tests and local runs unless asked for.
    `SYNDICATE_COMBINED_BOARD_OVERLAY_WARMER=off` is the kill switch."""
    raw = str(os.environ.get("SYNDICATE_COMBINED_BOARD_OVERLAY_WARMER") or "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True, "env_on"
    if raw in {"0", "false", "no", "off"}:
        return False, "env_off"
    try:
        from syndicate.features.shared.request_path_guard import hosted_signal

        signal = hosted_signal()
    except Exception:  # noqa: BLE001 -- unknown is not hosted; the default stays off
        signal = None
    return (True, f"hosted:{signal}") if signal else (False, "not_hosted")


def _combined_board_overlay_warmer_interval_seconds() -> float:
    return max(1.0, float(_env_int("SYNDICATE_COMBINED_BOARD_OVERLAY_WARMER_INTERVAL_SECONDS", 5)))


def _note_combined_board_request(cache_key: tuple[Any, ...]) -> None:
    """A request watched this board: keep it warm for the next window, and make sure the warmer runs."""
    _COMBINED_BOARD_ACTIVE_KEYS[cache_key] = time.time()
    _ensure_combined_board_overlay_warmer()


def _warm_combined_board_overlays_once(now: float | None = None) -> list[dict[str, Any]]:
    """Rebuild every recently watched board whose in-play overlay is newer than its build.

    The decision is `_combined_board_overlay_state`'s, unchanged -- including the
    `inplay_overlay_cache_min_age_seconds` floor, which bounds rebuilds per key -- so the
    warmer does the SAME rebuilds a request would have done, only without waiting for the
    request. It goes through `read_combined_intelligence_response` itself, so the
    single-flight still holds: a request arriving mid-rebuild is served the previous board.
    """
    now = time.time() if now is None else now
    warmed: list[dict[str, Any]] = []
    for cache_key, last_seen in list(_COMBINED_BOARD_ACTIVE_KEYS.items()):
        if now - last_seen > _COMBINED_BOARD_ACTIVE_WINDOW_SECONDS:
            _COMBINED_BOARD_ACTIVE_KEYS.pop(cache_key, None)
            continue
        cached = _COMBINED_INTELLIGENCE_RESPONSE_CACHE.get(cache_key)
        if cached is None:
            continue
        newest, expired = _combined_board_overlay_state(list(cache_key[0]), cached, cache_key)
        if not expired:
            if _combined_board_ttl_prewarm_due(cached, now):
                _prewarm_combined_board_ttl(cache_key, cached, now, warmed)
            continue
        started = time.time()
        try:
            read_combined_intelligence_response(list(cache_key[0]), sport=cache_key[1], limit=cache_key[2], _warm=True)
        except Exception as exc:  # noqa: BLE001 -- a failed warm leaves the request path as it was
            print(f"[intelligence_state] COMBINED_BOARD_OVERLAY_WARM_FAILED {type(exc).__name__}: {exc}", flush=True)
            continue
        rebuilt = _COMBINED_INTELLIGENCE_RESPONSE_CACHE.get(cache_key)
        record = {
            "dates": len(cache_key[0]),
            "sport": cache_key[1],
            "overlay_age_s": round(started - newest, 1),
            "build_s": round(time.time() - started, 2),
            "rebuilt": bool(rebuilt is not None and rebuilt[0] >= started),
        }
        # `overlay_age_s` is how long after the newest overlay landed this rebuild STARTED --
        # the web half of the move-to-served gap that the warmer exists to shrink.
        print(
            f"[intelligence_state] COMBINED_BOARD_OVERLAY_WARMED dates={record['dates']} sport={record['sport']} "
            f"overlay_age_s={record['overlay_age_s']} build_s={record['build_s']} rebuilt={record['rebuilt']}",
            flush=True,
        )
        warmed.append(record)
    return warmed


def _combined_board_ttl_prewarm_lead_seconds() -> float:
    """`SYNDICATE_COMBINED_BOARD_TTL_PREWARM_SECONDS`: rebuild a watched board this many
    seconds BEFORE its TTL lapses. Absent, 0 or unreadable = off (today's behaviour).

    Lane `board-memory-owner`, measured on Amyn's tab 2026-12-07 22:45Z-12-08 01:24Z:
    9 of 85 browser polls (11%) were a cold rebuild (median 4.1 s, max 6.6 s), and all
    249 rebuilds in that window logged `own=expired` -- the per-worker TTL (180 s on
    fleet web), not an overlay. The tab polls every ~59 s, so roughly every third poll
    lands just past the TTL and pays the rebuild. This moves that rebuild onto the
    warmer thread, ahead of the poll. Clamped to half the TTL so it can never turn the
    cache into a rebuild loop.
    """
    try:
        lead = float(str(os.environ.get("SYNDICATE_COMBINED_BOARD_TTL_PREWARM_SECONDS") or "0").strip() or 0)
    except ValueError:
        return 0.0
    if lead != lead or lead <= 0:  # NaN or off
        return 0.0
    return min(lead, _combined_board_response_cache_ttl_seconds() / 2.0)


def _combined_board_ttl_prewarm_due(cached: tuple[float, dict[str, Any]], now: float) -> bool:
    lead = _combined_board_ttl_prewarm_lead_seconds()
    if lead <= 0:
        return False
    return (now - cached[0]) >= _combined_board_response_cache_ttl_seconds() - lead


def _prewarm_combined_board_ttl(
    cache_key: tuple[Any, ...],
    cached: tuple[float, dict[str, Any]],
    now: float,
    warmed: list[dict[str, Any]],
) -> None:
    """Rebuild one watched board ahead of its TTL. Through `read_combined_intelligence_response`
    with `_force=True`, so the single flight and the shared copy behave exactly as they do for
    a request: a newer copy from the other worker is ADOPTED instead of rebuilt, and a request
    arriving mid-rebuild is served the board it would have been served anyway."""
    started = time.time()
    try:
        read_combined_intelligence_response(
            list(cache_key[0]), sport=cache_key[1], limit=cache_key[2], _warm=True, _force=True
        )
    except Exception as exc:  # noqa: BLE001 -- a failed warm leaves the request path as it was
        print(f"[intelligence_state] COMBINED_BOARD_TTL_PREWARM_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    rebuilt = _COMBINED_INTELLIGENCE_RESPONSE_CACHE.get(cache_key)
    record = {
        "dates": len(cache_key[0]),
        "sport": cache_key[1],
        "reason": "ttl",
        "age_s": round(now - cached[0], 1),
        "build_s": round(time.time() - started, 2),
        "rebuilt": bool(rebuilt is not None and rebuilt[0] > cached[0]),
    }
    print(
        f"[intelligence_state] COMBINED_BOARD_TTL_PREWARMED dates={record['dates']} sport={record['sport']} "
        f"age_s={record['age_s']} build_s={record['build_s']} rebuilt={record['rebuilt']}",
        flush=True,
    )
    warmed.append(record)


def _combined_board_overlay_warmer_loop() -> None:
    interval = _combined_board_overlay_warmer_interval_seconds()
    while True:
        time.sleep(interval)
        try:
            _warm_combined_board_overlays_once()
        except Exception as exc:  # noqa: BLE001 -- the loop must outlive any one pass
            print(f"[intelligence_state] COMBINED_BOARD_OVERLAY_WARMER_ERROR {type(exc).__name__}: {exc}", flush=True)


def _ensure_combined_board_overlay_warmer() -> None:
    global _COMBINED_BOARD_WARMER_STARTED
    if _COMBINED_BOARD_WARMER_STARTED:
        return
    with _COMBINED_BOARD_WARMER_LOCK:
        if _COMBINED_BOARD_WARMER_STARTED:
            return
        _COMBINED_BOARD_WARMER_STARTED = True
        enabled, why = combined_board_overlay_warmer_state()
        if not enabled:
            print(f"[intelligence_state] COMBINED_BOARD_OVERLAY_WARMER_OFF pid={os.getpid()} reason={why}", flush=True)
            return
        threading.Thread(target=_combined_board_overlay_warmer_loop, name="combined-board-overlay-warmer", daemon=True).start()
        print(
            f"[intelligence_state] COMBINED_BOARD_OVERLAY_WARMER_STARTED pid={os.getpid()} "
            f"interval_s={_combined_board_overlay_warmer_interval_seconds():.0f} "
            f"window_s={_COMBINED_BOARD_ACTIVE_WINDOW_SECONDS:.0f} armed_by={why}",
            flush=True,
        )


def _combined_board_overlay_min_age_seconds() -> float:
    """The overlay floor `_combined_board_overlay_state` applies, for a shared copy. A failed
    read returns 0, the strict direction: any newer overlay then refuses the copy."""
    try:
        from syndicate.features.shared.book_grid_artifact import inplay_overlay_cache_min_age_seconds

        return float(inplay_overlay_cache_min_age_seconds())
    except Exception:  # noqa: BLE001
        return 0.0


def _combined_board_install_copy(cache_key: tuple[Any, ...], copy: Any) -> dict[str, Any]:
    """Put another worker's copy in THIS worker's cache under ITS build stamp and overlay, so
    every later freshness decision here is the one the builder's own cache would make."""
    _COMBINED_INTELLIGENCE_RESPONSE_CACHE[cache_key] = (copy.built_at, copy.payload)
    _COMBINED_OVERLAY_MTIME_BY_KEY[cache_key] = copy.overlay_mtime
    _prune_combined_intelligence_response_cache()
    for stale_key in [key for key in _COMBINED_OVERLAY_MTIME_BY_KEY if key not in _COMBINED_INTELLIGENCE_RESPONSE_CACHE]:
        _COMBINED_OVERLAY_MTIME_BY_KEY.pop(stale_key, None)
    return dict(copy.payload)


def _combined_board_try_shared_copy(
    cache_key: tuple[Any, ...],
    cached: tuple[float, dict[str, Any]] | None,
    overlay_mtime: float,
    ttl_seconds: float,
    *,
    warm: bool,
) -> tuple[dict[str, Any] | None, Any]:
    """(board to serve, None) or (None, build lease or None). Lane `board-read-cold-share`.

    Runs only with `SYNDICATE_COMBINED_BOARD_SHARED_COPY` on, in the thread that owns this
    key's in-process rebuild, so a worker loads a copy at most once per miss. In order:
      1. ADOPT another worker's copy that is newer than ours and fresh by our own TTL and
         overlay rules (`COMBINED_BOARD_SHARED_ADOPTED`).
      2. Take the cross-worker build lease; the caller builds and publishes.
      3. Another live worker holds the lease: serve the newest copy <= TTL x 10 old, shared or
         ours, the same rule the in-process single flight applies between threads
         (`COMBINED_BOARD_SHARED_SERVED_STALE`). With nothing that young, build, as before.
    """
    shared = combined_board_shared_copy
    now = time.time()
    own_built_at = cached[0] if cached is not None else None
    own = "empty" if cached is None else "expired"
    started = time.perf_counter()
    copy = shared.adopt_fresh(
        cache_key, newer_than=own_built_at, newest_overlay=overlay_mtime, ttl_s=ttl_seconds,
        overlay_min_age_s=_combined_board_overlay_min_age_seconds(), now=now,
    )
    if copy is not None:
        print(
            f"[intelligence_state] COMBINED_BOARD_SHARED_ADOPTED pid={os.getpid()} from_pid={copy.from_pid} "
            f"age_s={now - copy.built_at:.1f} load_s={time.perf_counter() - started:.2f} rows={copy.rows} "
            f"own={own} warm={int(warm)}",
            flush=True,
        )
        return _combined_board_install_copy(cache_key, copy), None
    lease = shared.acquire_lease(cache_key, now=now)
    if lease is not None:
        print(f"[intelligence_state] COMBINED_BOARD_SHARED_BUILD pid={os.getpid()} own={own} warm={int(warm)}", flush=True)
        return None, lease
    if not shared.held_elsewhere(cache_key, now=now):
        return None, None  # no usable directory or lease file: build, as before
    max_age = ttl_seconds * _COMBINED_BOARD_STALE_TTL_MULTIPLE
    stale = shared.stale_copy(cache_key, newer_than=own_built_at, max_age_s=max_age, now=now)
    if stale is not None:
        print(
            f"[intelligence_state] COMBINED_BOARD_SHARED_SERVED_STALE pid={os.getpid()} source=shared "
            f"from_pid={stale.from_pid} age_s={now - stale.built_at:.1f} "
            f"load_s={time.perf_counter() - started:.2f} own={own} warm={int(warm)}",
            flush=True,
        )
        return _combined_board_install_copy(cache_key, stale), None
    if cached is not None and now - cached[0] <= max_age:
        print(
            f"[intelligence_state] COMBINED_BOARD_SHARED_SERVED_STALE pid={os.getpid()} source=own "
            f"age_s={now - cached[0]:.1f} own={own} warm={int(warm)}",
            flush=True,
        )
        return dict(cached[1]), None
    print(f"[intelligence_state] COMBINED_BOARD_SHARED_BUILD pid={os.getpid()} own={own} warm={int(warm)} "
          f"lease=elsewhere_no_copy", flush=True)
    return None, None


def _combined_board_response_cache_ttl_seconds() -> float:
    return max(1.0, float(_env_int("SYNDICATE_INTELLIGENCE_COMBINED_BOARD_CACHE_SECONDS", 15)))


def _combined_board_stale_after_seconds() -> float:
    """How old the oldest input may be before the board is not fresh. `#563`.

    Default 900 s, matching `_STATE_STALE_SECONDS` on the live-portfolio banner
    rather than inventing a second threshold -- two surfaces disagreeing about
    what "stale" means is how a page and a health check start telling different
    stories about one system.

    Chosen against the measured cadence, not picked round: boot-to-first-publish
    is ~21 minutes under a restart, but a HEALTHY worker republishes inside ~10,
    so 15 minutes clears normal operation and catches the 20-54 minute freezes
    of 2026-08-25 without flapping in between.
    """
    return max(1.0, float(_env_int("SYNDICATE_INTELLIGENCE_BOARD_STALE_AFTER_SECONDS", 900)))


def _combined_board_next_day_stale_after_seconds() -> float:
    """How old a LATER window date's input may be before the board is not fresh.

    Default 4500 s = the refresh-worker's next-day floor
    (SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS, 3600 on the fleet)
    + the 900 s first-date limit for the build itself. Its own knob because web
    does not carry the worker's floor in its env. Never below the first-date limit.
    Lane `web-restart-healthz` `[2026-10-07]`.
    """
    return max(_combined_board_stale_after_seconds(),
               float(_env_int("SYNDICATE_INTELLIGENCE_BOARD_NEXT_DAY_STALE_AFTER_SECONDS", 4500)))


def _optional_int(value: Any) -> int | None:
    """An int when the value is one, else None -- never 0 for "unreadable".

    Lane `combined-board-rows-unreadable-tripwire`: `stored_candidate_count`
    distinguishes "the payload stored zero" from "nothing could be read", so a
    missing or malformed field must not collapse to 0.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip()) if value is not None and str(value).strip() else None
    except (TypeError, ValueError):
        return None


def _by_sport_shape(value: Any) -> str:
    """Name the shape a persisted `by_sport` arrived in, for one log line.

    `compressed` (a `_compress_oversized_values` envelope), `aliased` (any
    member list replaced by a `_compact_member_lists` marker), `lists` (plain,
    readable), `empty`, `absent`, or the type name. Lane
    `combined-board-rows-unreadable-tripwire`.
    """
    if value is None:
        return "absent"
    if not isinstance(value, Mapping):
        return type(value).__name__
    if not value:
        return "empty"
    if _COMPRESSED_VALUE_KEY in value:
        return "compressed"
    if any(isinstance(item, Mapping) and _MEMBER_ALIAS_KEY in item for item in value.values()):
        return "aliased"
    if all(isinstance(item, list) for item in value.values()):
        return "lists"
    return "mixed"


# THE COMBINED READ LEAVES THE LAYER 2 SHORTLIST ENCODED (lane `web-silent-worker-kills`, 2026-11-20).
# The day state carries the full Layer 2 shortlist, compressed: 11-21's was 5.2 MB of base64 and 39.9 MB
# of JSON. Every cold combined-board read decoded it with ONE `json.loads`, and nothing on that path reads
# it -- `read_combined_intelligence_response` uses each date's `by_sport`, `candidate_count` and stamps,
# and its Layer 2 fallback reads the standalone artifact through `read_layer2_shortlist(date)`. The
# fleet's stall dumps (16:08:10Z and 17:04Z 11-20) named exactly that `json.loads` holding the GIL 40+ s
# in a web request thread, so the worker's main loop could not heartbeat (the 11-17 silent kills were
# the same request past 60 s). Switch `SYNDICATE_COMBINED_READ_SKIP_LAYER2_SHORTLIST`: absent = skip;
# 0 / false / no / off = decode it as before.
_COMBINED_READ_SKIP_ENV = "SYNDICATE_COMBINED_READ_SKIP_LAYER2_SHORTLIST"


def _combined_read_skip_keys() -> tuple[str, ...]:
    raw = str(os.environ.get(_COMBINED_READ_SKIP_ENV) or "").strip().lower()
    return () if raw in {"0", "false", "no", "off"} else ("layer2_shortlist",)


# THE COMBINED READ DECODES EACH DAY STATE ONCE PER FILE VERSION (todo `#880`, lane
# `web-request-stall-fix`, child of `board-memory-owner`). Default OFF.
#
# MEASURED ON THE FLEET 2026-11-29 (deploys.md 2026-11-30 13:47:29Z): 6 web `WORKER TIMEOUT` kills,
# 1:53-2:49 PM CST, stalls up to 60.67 s. Two stall dumps put a board request thread, and in one the
# overlay warmer, inside `json.loads` in `_decompress_oversized_values`, reached from
# `_read_single_date_response_for_combining` -> `_read_state_payload`. That read runs for EVERY window
# date on EVERY combined rebuild: each cache key (dates, sport, limit) rebuilds on its own every
# `SYNDICATE_INTELLIGENCE_COMBINED_BOARD_CACHE_SECONDS` (15 s), the warmer rebuilds on overlay moves,
# and each gunicorn worker does all of it separately. The file changes only when refresh-worker
# writes it, so the same bytes were decoded again and again, each decode allocating millions of
# objects in a 1.4-1.5 GB heap and pulling full collections into the request.
#
# With the switch on, a worker decodes a date's state once per (file identity, store-copy stamp)
# and keeps ONLY what the combined read uses: `by_sport` (capped at 60 rows a sport by the writer),
# `candidate_count` and the three stamp keys, after the same candidate-count gate as before. The
# rest of the payload (the recommendation copies, analysis, response) is dropped at once, so the
# resident cost is the by_sport rows, which the combined cache already holds references into.
# Each call gets fresh dict and list shells; the row dicts are shared, and the combine loop copies
# every row (`dict(item)`) before it changes anything.
#
# Switch `SYNDICATE_COMBINED_READ_DECODE_MEMO`: 1 / true / yes / on = memo; absent or anything
# else = decode on every read, as before. Proof line: `COMBINED_READ_MEMO_MISS` (one per decode,
# with the hits served since the previous one).
_COMBINED_READ_MEMO_ENV = "SYNDICATE_COMBINED_READ_DECODE_MEMO"
_COMBINED_READ_MEMO_MAX_ENTRIES = 16
_COMBINED_READ_MEMO_KEEP_KEYS = ("candidate_count", "state_last_updated", "last_updated", "snapshot_generated_at")
_COMBINED_READ_MEMO: "OrderedDict[str, tuple[tuple[Any, ...], dict[str, Any] | None]]" = OrderedDict()
_COMBINED_READ_MEMO_LOCK = threading.Lock()
_COMBINED_READ_MEMO_STATS: dict[str, int] = {"hits": 0, "misses": 0, "hits_since_miss": 0}


def _combined_read_memo_enabled() -> bool:
    raw = str(os.environ.get(_COMBINED_READ_MEMO_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _state_file_identity(path: Path) -> tuple[int, int, int] | None:
    """(mtime_ns, size, inode) of the on-disk copy, or None when there is none. The writer
    replaces the file, so a new version is a new identity."""
    try:
        st = path.stat()
    except OSError:
        return None
    return (int(st.st_mtime_ns), int(st.st_size), int(getattr(st, "st_ino", 0) or 0))


def _slim_for_combining(payload: dict[str, Any]) -> dict[str, Any]:
    """What `read_combined_intelligence_response` reads from a date's state, and nothing else."""
    slim: dict[str, Any] = {key: payload[key] for key in _COMBINED_READ_MEMO_KEEP_KEYS if key in payload}
    if "by_sport" in payload:
        slim["by_sport"] = payload["by_sport"]
    return slim


def _fresh_shells(slim: dict[str, Any] | None) -> dict[str, Any] | None:
    """New outer dict, new by_sport dict, new lists; the row dicts themselves are shared."""
    if slim is None:
        return None
    out = dict(slim)
    by_sport = slim.get("by_sport")
    if isinstance(by_sport, Mapping):
        out["by_sport"] = {k: (list(v) if isinstance(v, list) else v) for k, v in by_sport.items()}
    return out


def _read_state_payload_for_combining(path: Path, skip_keys: tuple[str, ...]) -> dict[str, Any] | None:
    """The day state the combined read uses, gated on a positive candidate count. Switch off:
    exactly the old read. Switch on: decoded once per (file identity, store stamp) per worker."""
    if not _combined_read_memo_enabled():
        on_disk = _read_state_payload(path, skip_keys=skip_keys)
        return on_disk if isinstance(on_disk, dict) and _intelligence_state_candidate_count(on_disk) > 0 else None

    file_identity = _state_file_identity(path)
    keyvalue_payload = read_json_file(path)
    keyvalue_stamp = _state_payload_timestamp(keyvalue_payload) if isinstance(keyvalue_payload, dict) else None
    memo_key = (file_identity, keyvalue_payload is not None, keyvalue_stamp, tuple(skip_keys))
    path_key = str(path)
    with _COMBINED_READ_MEMO_LOCK:
        entry = _COMBINED_READ_MEMO.get(path_key)
        if entry is not None and entry[0] == memo_key:
            _COMBINED_READ_MEMO.move_to_end(path_key)
            _COMBINED_READ_MEMO_STATS["hits"] += 1
            _COMBINED_READ_MEMO_STATS["hits_since_miss"] += 1
            return _fresh_shells(entry[1])

    started = time.monotonic()
    on_disk = _read_state_payload(path, skip_keys=skip_keys, keyvalue_payload=keyvalue_payload)
    gated = on_disk if isinstance(on_disk, dict) and _intelligence_state_candidate_count(on_disk) > 0 else None
    slim = _slim_for_combining(gated) if gated is not None else None
    del on_disk, gated
    decode_s = time.monotonic() - started
    with _COMBINED_READ_MEMO_LOCK:
        _COMBINED_READ_MEMO[path_key] = (memo_key, slim)
        _COMBINED_READ_MEMO.move_to_end(path_key)
        while len(_COMBINED_READ_MEMO) > _COMBINED_READ_MEMO_MAX_ENTRIES:
            _COMBINED_READ_MEMO.popitem(last=False)
        _COMBINED_READ_MEMO_STATS["misses"] += 1
        hits_since = _COMBINED_READ_MEMO_STATS["hits_since_miss"]
        _COMBINED_READ_MEMO_STATS["hits_since_miss"] = 0
        totals = (_COMBINED_READ_MEMO_STATS["hits"], _COMBINED_READ_MEMO_STATS["misses"])
    print(
        f"[intelligence_state] COMBINED_READ_MEMO_MISS path={path.name} pid={os.getpid()} "
        f"decode_s={decode_s:.2f} file_bytes={file_identity[1] if file_identity else None} "
        f"kept={'none' if slim is None else 'by_sport'} hits_since_last_miss={hits_since} "
        f"hits_total={totals[0]} misses_total={totals[1]}",
        flush=True,
    )
    return _fresh_shells(slim)


def _read_single_date_response_for_combining(selected_date: str) -> dict[str, Any] | None:
    """One date's already-computed response, read-only. Consults both the
    in-memory snapshot the background loop already holds (cheapest -- exactly
    what _ensure_default_board_window_watched populates) and that date's own
    on-disk file, and returns whichever is FRESHER by its own recorded
    timestamp -- the same "consult both, fresher wins" reasoning
    _read_state_payload already uses for its keyvalue-vs-artifact split.

    Before this, the in-memory snapshot was trusted unconditionally forever
    once merely non-empty -- no age check at all. Confirmed live 2026-07-29:
    web's own in-memory copy for today stayed pinned on a ~1 AM, zero-MLB-
    prop snapshot for 7+ hours after refresh-worker had already computed and
    published a fresh 98-candidate/61-MLB-prop state to web's own disk --
    web simply never looked at the newer file again for that date, because
    "some candidates" (however stale) always satisfied the only check this
    function made. Never computes anything -- see
    read_combined_intelligence_response's own docstring for why that
    invariant matters; this still only compares two already-computed
    sources.
    """
    payload = _INTELLIGENCE_STATE_SERVICE._default_payload()
    payload["date"] = selected_date
    normalized = _INTELLIGENCE_STATE_SERVICE._normalize_payload(payload)
    key = _payload_key(normalized)
    snapshot = _INTELLIGENCE_STATE_SERVICE._snapshots.get(key)
    in_memory = (
        dict(snapshot.response)
        if snapshot is not None and isinstance(snapshot.response, dict) and _intelligence_state_candidate_count(snapshot.response) > 0
        else None
    )
    # _read_state_payload, not read_json_file directly: on the keyvalue
    # backend, read_json_file only ever consults the keyvalue store, and
    # today's state (18.8MB observed) is well over its 8MB write ceiling --
    # confirmed live via STATE_TOO_LARGE_FOR_KEYVALUE/falling_back_to_artifact
    # in refresh-worker's own logs the same morning this function's other
    # bug was fixed. A plain read_json_file here would see nothing at all
    # for any oversized date, masked until now only because the in-memory
    # snapshot was (wrongly) never treated as stale. _read_state_payload
    # already checks both the store and the on-disk artifact file.
    #
    # EXPANDED BEFORE THE GATE (lane `combined-board-state-rows-lost`,
    # 2026-09-15). The writer stores this payload compacted -- `by_sport`
    # member-aliased by `_compact_state_for_persist`, large values compressed
    # by `_write_state_payload` -- and read raw, the combine loop's
    # `isinstance(items, list)` skipped every entry while the scalar
    # `candidate_count` still held this gate open. So every date arrived DATED
    # AND ROWLESS. Measured: refresh-worker persisted 374/275/259 candidates for
    # 09-14 and 14 for 09-15, web read those exact payloads (stamps equal to the
    # second) and logged `COMBINED_BOARD_VINTAGE_IGNORED reason=no_rows` for
    # each, and `by_date` read 0 on every date. `read_intelligence_state`
    # already expanded; this was the one reader of this file that did not.
    # The expansion now lives INSIDE `_read_state_payload` (lane
    # `state-read-expand-choke-point`), so no caller of it can forget again.
    # todo `#880`: the read and its gate go through one helper, which with
    # `SYNDICATE_COMBINED_READ_DECODE_MEMO` on decodes once per file version.
    on_disk = _read_state_payload_for_combining(
        _intelligence_state_daily_paths(selected_date)["state"], _combined_read_skip_keys()
    )

    if in_memory is None:
        return on_disk
    if on_disk is None:
        return in_memory
    if _state_payload_timestamp(on_disk) > _state_payload_timestamp(in_memory):
        return on_disk
    return in_memory


def read_combined_intelligence_response(
    dates: list[str] | None = None,
    *,
    sport: str = "all",
    limit: int | None = None,
    _warm: bool = False,
    _force: bool = False,
) -> dict[str, Any]:
    """Unions several already-computed per-date responses into one cross-date
    board -- the read-side half of #93's follow-up: the default board is
    everything currently relevant across sports and dates, and date becomes
    a filter, not the primary query key.

    Hard invariant: this function NEVER calls _build_candidate_pool or any
    other compute path. It only reads what _ensure_default_board_window_watched
    (in the background loop) has already built. _build_candidate_pool is
    expensive enough to have caused production OOM kills; calling it
    synchronously per request, per date, would multiply that risk exactly
    the way this whole redesign is trying to avoid.

    #110: the default window here deliberately uses the UNFILTERED
    _board_window_candidate_dates, not _default_board_window_dates. The
    latter intersects with _supported_intelligence_dates(), a per-sport
    "has a published schedule artifact" check that's a fine build-side
    optimization (don't waste a compute cycle on a date nothing has a
    schedule for) but is the wrong gate for reading -- it can lag behind a
    date that refresh-worker has *already* built and published a real board
    for (confirmed: WNBA's 2026-07-28 board built 36 candidates while
    wnba_available_dates() still didn't list that date). A read attempt is
    cheap and already degrades gracefully to 0 candidates on a miss via
    _read_single_date_response_for_combining, so there is no cost to always
    attempting every date in the window here, for every sport.
    """
    requested_dates = [str(value).strip() for value in (dates or _board_window_candidate_dates()) if str(value or "").strip()]
    if not requested_dates:
        requested_dates = [central_today_iso()]
    cache_key = (tuple(sorted(requested_dates)), str(sport or "all").strip().lower(), limit)
    if not _warm:
        # Only a REQUEST marks a board as watched; the warmer's own call must not keep
        # a board warm that nobody has asked for in the last window.
        _note_combined_board_request(cache_key)
    ttl_seconds = _combined_board_response_cache_ttl_seconds()
    cached = _COMBINED_INTELLIGENCE_RESPONSE_CACHE.get(cache_key)
    overlay_mtime, overlay_expired = _combined_board_overlay_state(requested_dates, cached, cache_key)
    # `_force`: only the warmer's TTL prewarm passes it, to rebuild a board shortly
    # before it would expire. Everything after this check is unchanged for it.
    if cached is not None and (time.time() - cached[0]) < ttl_seconds and not _force:
        if not overlay_expired:
            return dict(cached[1])
        print(f"[intelligence_state] COMBINED_BOARD_OVERLAY_EXPIRED age_s={time.time() - cached[0]:.1f}", flush=True)

    # `#632`: the read above and the write at the bottom of this function had
    # NOTHING between them, so N concurrent misses each started their own 5-18
    # second rebuild. Web has 8 request slots (WEB_CONCURRENCY=2 x
    # GUNICORN_THREADS=4) and one expiry could put every one of them into the
    # same work, leaving `/healthz` nowhere to run. 32.5% of requests exceed the
    # 5 s health-check budget, and that -- not memory -- is what restarts this
    # instance: 35 `server_failed` events, zero `evicted=True`.
    #
    # Compounding it, the TTL defaults to 15 s while the rebuild costs 5-18 s,
    # so past ~15 s the entry is stale the moment it is written and the cache
    # stops existing in any useful sense.
    #
    # One caller rebuilds. The others serve the previous value IMMEDIATELY when
    # there is one, and only block when there is genuinely nothing to serve.
    # Waiting is the worse option where a value exists: it still holds the
    # thread for the length of the rebuild, and the health check does not care
    # whether a thread is computing or blocked.
    owns_rebuild, rebuild_done = _COMBINED_INTELLIGENCE_SINGLE_FLIGHT.begin(cache_key)
    if not owns_rebuild:
        if cached is not None and (time.time() - cached[0]) <= ttl_seconds * _COMBINED_BOARD_STALE_TTL_MULTIPLE:
            print(f"[intelligence_state] COMBINED_BOARD_SERVED_STALE age_s={time.time() - cached[0]:.1f}", flush=True)
            return dict(cached[1])
        rebuild_done.wait(timeout=max(30.0, ttl_seconds * 4))
        cached = _COMBINED_INTELLIGENCE_RESPONSE_CACHE.get(cache_key)
        if cached is not None:
            return dict(cached[1])
        # The in-flight rebuild failed or timed out. Fall through and build --
        # returning nothing to a caller that asked for a board is worse than
        # doing the work twice.

    # Lane `board-read-cold-share` (rail monitor I-28). Each gunicorn worker keeps its own
    # copy of this board, and the memory guard recycles workers ~14 times an hour on a live
    # evening. So on 11-18 5-11 PM CST, 69 of 75 cold `board_read`s (92%) were a NEW worker
    # building a board the other worker already held (`scripts/rail_monitor/coldread_attrib.py`).
    # With the switch on, adopt another worker's copy if it is fresh by this cache's own rules,
    # or serve the newest copy while another worker rebuilds, before building here.
    # Absent switch: skipped, and nothing touches the filesystem.
    shared_lease = None
    if combined_board_shared_copy.enabled():
        served, shared_lease = _combined_board_try_shared_copy(cache_key, cached, overlay_mtime, ttl_seconds, warm=_warm)
        if served is not None:
            _COMBINED_INTELLIGENCE_SINGLE_FLIGHT.finish(cache_key)
            return served

    merged_recommendations: list[dict[str, Any]] = []
    by_date_summary: dict[str, dict[str, Any]] = {}
    covered_sports: set[str] = set()

    # `#563`. Every artifact this board is assembled from, dated. See the
    # `state_meta` block at the bottom of this function for why an ASSERTED
    # freshness was the defect.
    artifact_vintages: list[str] = []
    # `board-today-freshness`: the same stamps, kept under their date. Two maps
    # rather than one because a date can have both a state payload and a
    # shortlist, and the served block names which one set the date's age.
    state_vintages_by_date: dict[str, str] = {}
    layer2_vintages_by_date: dict[str, str] = {}

    for requested_date in requested_dates:
        date_response = _read_single_date_response_for_combining(requested_date)
        if date_response is None:
            # `stored_candidate_count` None, not 0: nothing was read, which is a
            # different fact from a payload that stored zero.
            by_date_summary[requested_date] = {"candidate_count": 0, "stored_candidate_count": None, "covered_sports": []}
            print(f"[intelligence_state] COMBINED_BOARD_STATE_DATE_MISS date={requested_date}", flush=True)
            continue
        # `#603` DEFERRED: a date sets the board's age only if it PUT ROWS ON IT.
        # `[2026-08-29]` -- appended after the row loop below, not here.
        date_stamp = _state_payload_timestamp(date_response)
        date_by_sport = date_response.get("by_sport") if isinstance(date_response.get("by_sport"), dict) else {}
        date_candidate_count = 0
        date_covered_sports: set[str] = set()
        for sport_key, items in date_by_sport.items():
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, Mapping):
                    continue
                tagged = dict(item)
                tagged["game_date"] = resolve_candidate_game_date(tagged, fallback=requested_date)
                tagged["source_board_date"] = requested_date
                tagged.setdefault("sport", sport_key)
                merged_recommendations.append(tagged)
                date_candidate_count += 1
                date_covered_sports.add(str(sport_key))
                covered_sports.add(str(sport_key))
        # THE STORED COUNT BESIDE THE ROWS READ (lane
        # `combined-board-rows-unreadable-tripwire`, 2026-09-15).
        #
        # `candidate_count` above counts the rows THIS READER got out of
        # `by_sport`. `stored_candidate_count` is the scalar the WRITER stored in
        # the same payload. They are two instruments on one object, and a
        # payload that says "I have candidates" while yielding no rows is a
        # READER defect by construction -- the gate in
        # `_read_single_date_response_for_combining` has already required a
        # positive count to get here.
        #
        # That exact contradiction hid the combined board's missing state rows
        # for weeks: `by_date` read 0 while refresh-worker persisted 374, and a
        # session recorded "production has no state rows" from the served
        # payload, which carried only the reader's number. The log line below
        # names the shape `by_sport` actually arrived in, so the next occurrence
        # is diagnosed from one line instead of a day.
        #
        # `stored > rows` IS NORMAL AND IS NOT THIS DEFECT. The writer stores the
        # full pool as `candidate_count` but caps each `by_sport` list at
        # `_default_unbounded_by_sport_cap()` (60, `SYNDICATE_INTELLIGENCE_DEFAULT_BY_SPORT_CAP`).
        # Measured on web `da268e07` 2026-09-15 15:38Z: 09-15 stored 113, rows
        # 111, with La Liga at exactly 60 served state rows. Only `rows == 0`
        # with `stored > 0` is unreadable, which is why the line fires there
        # and nowhere else.
        stored_candidate_count = _optional_int(date_response.get("candidate_count"))
        by_date_summary[requested_date] = {
            "candidate_count": date_candidate_count,
            "stored_candidate_count": stored_candidate_count,
            "covered_sports": sorted(date_covered_sports),
        }
        if date_candidate_count == 0 and (stored_candidate_count or 0) > 0:
            print(
                f"[intelligence_state] COMBINED_BOARD_STATE_ROWS_UNREADABLE date={requested_date} "
                f"stored={stored_candidate_count} rows=0 stamp={date_stamp or 'none'} "
                f"by_sport_shape={_by_sport_shape(date_response.get('by_sport'))}",
                flush=True,
            )
        # `#603`. THE BOARD'S AGE IS THE AGE OF THE DATA IT IS ACTUALLY SHOWING.
        #
        # THE BUG THIS FIXES, measured 2026-08-29. `computed_at` is the OLDEST
        # contributing stamp, and it was collected for every date that had a
        # stored payload -- INCLUDING ONE THE BUILDER HAD CORRECTLY DECIDED NOT
        # TO BUILD. `_default_board_window_dates` intersects future dates with
        # `_supported_intelligence_dates()`, so with
        # `SCHEDULE_RECONCILE_CHECK date=2026-08-30 scheduled_games=0` and
        # `BETTING_PAYLOAD_READ date=2026-08-30 exists=False`, tomorrow was not
        # built all day -- while this read side, which "deliberately does NOT
        # filter", kept handing tomorrow's hours-old stamp to `computed_at`.
        #
        # So the displayed age was pinned by a date carrying NO ROWS, and no
        # amount of making builds faster could ever move it. Three config
        # attempts and two verified performance fixes (soccer 363s -> 80.5s)
        # all failed to shift that number, because none of them was about it.
        #
        # WHY `date_candidate_count > 0` AND NOT AN AVAILABILITY FILTER.
        # Filtering the requested DATES by `_supported_intelligence_dates()`
        # would have been the obvious fix and it regresses a known case: WNBA's
        # 2026-07-28 board built 36 real candidates while `wnba_available_dates()`
        # still did not list that date, which is exactly why the read side does
        # not filter. Gating on ROWS keeps that board AND its vintage -- 36 rows
        # is a real board and its age is real -- while an empty date, which shows
        # the user nothing, can no longer make the board read stale.
        #
        # A stale date that IS showing rows still counts, deliberately. That is
        # not a miss; it is the honest reading.
        if date_stamp and date_candidate_count > 0:
            artifact_vintages.append(date_stamp)
            state_vintages_by_date[requested_date] = date_stamp
        elif date_stamp:
            print(
                f"[intelligence_state] COMBINED_BOARD_VINTAGE_IGNORED date={requested_date} "
                f"stamp={date_stamp} reason=no_rows",
                flush=True,
            )

    # build_intelligence_board_contract does the real, date-agnostic ranking
    # (publication_priority/coverage_score/advanced_ready/score/edge/
    # confidence -- no date component); feeding it the raw merged candidates
    # here, THEN deriving by_sport/top_opportunities/recommendations from its
    # sorted+deduped cards via _promote_board_contract_cards, keeps every
    # exposed list in one single, consistently-ordered representation
    # instead of maintaining two independently-sorted copies.
    # #268: ADDITIVE FALLBACK, never a replacement. Only when the legacy pool
    # produced nothing at all -- measured 2026-08-08, `ranked_all` was [] on
    # every date while the L2-A artifact held 115 ranked rows, so the board
    # rendered empty beside a full shortlist nothing read. The legacy pool takes
    # precedence the instant it produces a single candidate, so fixing it
    # automatically retires this path rather than requiring a revert.
    #
    # Fed in BEFORE `build_intelligence_board_contract` on purpose: the
    # normaliser owns ranking, dedupe and the card contract, so L2-A rows are
    # translated to fit the board rather than the board rewritten to fit L2-A.
    # That is what preserves the existing formatting.
    # nfl-live-props-board-lane (2026-09-15). RESTATE THE STATE ROWS TOO, BEFORE
    # THE FIRST CONTRACT BUILD.
    #
    # State rows are appended above and the L2-A fallback cards below them, and
    # `dedupe_recommendation_items` keeps the FIRST copy of a pick. So a state
    # row written before kickoff -- never restated, because only the fallback
    # cards ran through `_refresh_layer2_live_state` -- shadowed the
    # live-restated card for the same prop, and the serve-time re-gate demoted
    # the survivor (`no_game_state` -> watchlist), which the page's default
    # Opportunity lane hides.
    #
    # Measured 2026-09-15 ~01:50Z with DEN @ KC live: the Layer 2 API served 113
    # live NFL props; this board served the game's 25 props as watchlist /
    # unknown, and restated 0 NFL cards live (MLB 209, whose state rows already
    # carried live state).
    #
    # Same scoreboard, same join; state fields only (`attach_actual=False`).
    # Never raises: a scoreboard blip must leave the board stale, not empty.
    if merged_recommendations:
        try:
            _state_rows_restated = _refresh_layer2_live_state(
                merged_recommendations, requested_dates, attach_actual=False
            )
            if _state_rows_restated:
                print(
                    f"[intelligence_state] COMBINED_STATE_LIVE_RESTATED rows={_state_rows_restated} "
                    f"of {len(merged_recommendations)}",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001
            print(f"[intelligence_state] COMBINED_STATE_LIVE_RESTATE_FAILED {type(exc).__name__}: {exc}", flush=True)
    layer2_fallback_used = 0
    contract_input = {"recommendations": merged_recommendations}
    board_contract = build_intelligence_board_contract(contract_input)
    combined = _promote_board_contract_cards({"board_contract": board_contract})

    # #308. Gated on the PROMOTED BOARD being empty, not the merged pool.
    #
    # This was `if not merged_recommendations`, on the stated reasoning that
    # "the legacy pool takes precedence the instant it produces a single
    # candidate". That encoded an assumption about HOW the pool fails -- by
    # producing nothing -- and it does not. Measured 2026-08-09 on
    # /intelligence: candidate_count 156, recommendations [],
    # layer2_fallback_rows ABSENT. The pool was full, the board was empty, and
    # the guard read "pool healthy, stand down" at exactly the wrong moment. A
    # guard whose trigger encodes an assumption about the failure mode is only
    # as good as that assumption.
    #
    # `#363`: L2-A IS THE BOARD NOW, NOT A FALLBACK. User direction, 2026-08-11:
    # "layer 2 page is the main page replacement but ultimately I want to keep
    # the main page just replace the board (keep the compact scoreboard in tact
    # as well as the selectors)."
    #
    # So the gate below is no longer "is the legacy board empty". It is "does
    # L2-A have rows", and they are merged on every request. The scoreboard and
    # the selectors are untouched by this: `renderGameCards` and
    # `renderFilterTabs` read the same date-filtered item list they always did
    # (`intelligence.html:1971-1976`), so they keep working off whatever the
    # board carries.
    #
    # WHAT THIS COSTS, stated because `board_l2a_fallback_enabled`'s own
    # docstring calls it a product decision and this is the moment it gets made:
    # "the board template reads 70 fields per row and ~40 of them have no source
    # on an L2-A row, so a card built from one renders leaner than a legacy
    # card." Leaner cards are now the default board, deliberately.
    #
    # Still routed through `build_intelligence_board_contract` rather than
    # appended to the output, which is what keeps ranking, dedupe and the card
    # shape owned by the normaliser -- so a legacy pool that recovers merges with
    # L2-A instead of racing it, and neither one has to be rewritten to fit the
    # other. The empty-board condition it used to carry is gone, not inverted:
    # `#308` (legacy pool at zero) is now a separate question from what the
    # board shows, which is the point of the change.
    # Captured BEFORE the merge below, and this is load-bearing for `#308`.
    # `candidate_count` is stamped after the extend, so once L2-A merges on every
    # request it can never again say anything about the legacy pool -- it would
    # report a healthy number while the pool sat at zero. That is the exact trap
    # `#308`'s own monitor fell into. This keeps the pool independently readable.
    legacy_candidate_count = len(merged_recommendations)
    legacy_rows_withheld = 0
    lookahead_report: dict[str, Any] = {}
    if board_l2a_fallback_enabled():
        fallback_cards = _layer2_fallback_recommendations(
            requested_dates,
            vintages=artifact_vintages,
            dated_vintages=layer2_vintages_by_date,
            lookahead_report=lookahead_report,
        )
        if fallback_cards:
            # LEGACY PROP AND GAME ROWS LEAVE THE BOARD ONCE LAYER 2 HAS ROWS (lane
            # `layer2-row-parity`, user decision 2026-09-15 "Server-side").
            #
            # Measured on the served board 2026-09-15 15:25Z: 58 of 3,070 rows came
            # from the legacy candidate pool, and 16 of its 39 MLB props were the
            # SAME BET as a Layer 2 row with contradictory numbers (Kyle Freeland
            # over 11.5 outs: legacy "edge 43.3%", Layer 2 EV -5.1%). Their
            # sparklines were wrong-side on MLB unders and wrong-game on 6 of 14
            # soccer rows. Layer 2 cards now carry the headshot, explainer and
            # movement those rows had, so the duplicates add only contradictions.
            #
            # Withheld here rather than at the pool so `legacy_candidate_count`
            # above still reads the pool's own size (`#308`), and only when
            # `fallback_cards` is non-empty, so a Layer 2 outage still shows the
            # legacy board instead of nothing. Steam rows (`candidate_type` steam)
            # are a different signal with no Layer 2 twin and are kept.
            kept = [
                item
                for item in merged_recommendations
                if str(item.get("source") or "") == "layer2_shortlist"
                or str(item.get("candidate_type") or "").strip().lower() not in {"prop", "game"}
            ]
            legacy_rows_withheld = len(merged_recommendations) - len(kept)
            merged_recommendations[:] = kept
            # Re-promote through the SAME contract rather than appending to the
            # output: the normaliser owns ranking, dedupe and the card shape, so
            # L2-A rows are translated to fit the board instead of the board
            # being rewritten to fit L2-A. That is what preserves the existing
            # formatting, and it is why this re-enters the pipeline here rather
            # than pushing cards straight onto `combined`.
            merged_recommendations.extend(fallback_cards)
            layer2_fallback_used = len(fallback_cards)
            board_contract = build_intelligence_board_contract({"recommendations": merged_recommendations})
            combined = _promote_board_contract_cards({"board_contract": board_contract})
    combined["ranked_all"] = list(combined.get("top_opportunities") or [])
    combined["ok"] = True
    combined["selected_date"] = None
    combined["dates_covered"] = requested_dates
    combined["by_date"] = by_date_summary
    combined["covered_sports"] = sorted(covered_sports)
    combined["candidate_count"] = len(merged_recommendations)
    # `#563`. DERIVED FROM THE ARTIFACTS, NOT ASSERTED.
    #
    # This block used to read `"age_seconds": 0.0, "is_fresh": True` -- flat
    # literals, on a function whose own docstring says it "NEVER calls
    # _build_candidate_pool ... It only reads what ... has already built". So
    # `computed_at` was the moment of the READ and the age was of nothing at
    # all: a board assembled entirely from hour-old artifacts reported itself
    # perfectly fresh, every time, by construction.
    #
    # WHAT THAT COST, measured 2026-08-25/26. refresh-worker took 15 deploys in
    # 6h15m, each SIGTERMing the build in flight; median instance uptime was
    # 1202 s against a 21-minute boot-to-first-publish, so the artifacts under
    # this board went 20-54 minutes without moving. The board rendered them the
    # whole time with `is_fresh: True`, and the only thing that noticed was a
    # person watching the odds-refresh timestamps not change. **A board that
    # cannot go stale in its own telemetry is a board whose staleness only a
    # user can find.**
    #
    # TWO NUMBERS, BECAUSE EITHER ALONE IS UNATTRIBUTABLE -- the same reason
    # `layer2_shortlist` publishes `openings_records` beside `openings_loaded`:
    #
    #   `age_seconds`        the OLDEST input. How stale the worst row on this
    #                        board could be. This is what gates `is_fresh`,
    #                        because a board is only as current as its most
    #                        stale part.
    #   `newest_age_seconds` the FRESHEST input. When this board last changed
    #                        at all -- the number that goes flat when the
    #                        producer dies, which is the failure above.
    #
    # A single figure cannot separate "one lagging sport" from "the whole
    # pipeline stopped", and those need different people.
    #
    # `is_fresh` IS None, NOT False, WHEN NOTHING COULD BE DATED. "We could not
    # tell" and "we checked and it is stale" are different facts, and collapsing
    # them into False would make an unreadable stamp indistinguishable from a
    # measured outage -- the same collapse `read_json_file_result` exists to
    # undo. `artifacts_dated` says how many stamps the verdict actually rests
    # on, so a thin sample is visible rather than implied. `freshness_status`
    # carries the repo's existing `fresh`/`stale`/`unknown` vocabulary beside
    # it, and with `computed_at` None the recompute pass skips this block
    # entirely -- so the None survives to the client rather than being
    # flattened to False.
    dated = sorted(
        (stamp, age)
        for stamp, age in ((stamp, _timestamp_age_seconds(stamp)) for stamp in artifact_vintages)
        if age is not None
    )
    stale_after = _combined_board_stale_after_seconds()
    oldest_stamp = max(dated, key=lambda pair: pair[1])[0] if dated else None
    oldest_age = max(age for _stamp, age in dated) if dated else None
    newest_age = min(age for _stamp, age in dated) if dated else None
    status = _freshness_status_from_age(oldest_age, stale_after)
    # PER-DATE STAMPS (lane `board-today-freshness`). `computed_at` below is the
    # WINDOW's oldest input, and since the next-day floor went to 3600 s
    # (2026-09-17) that is usually TOMORROW -- so the chip said "as of" a stamp
    # 48 minutes old while today's rows were 13 minutes old. This map keeps each
    # date's own stamp, under the same rule as the window: a date's
    # `written_at` is the OLDEST stamp that put rows on the board for it, so
    # `computed_at` is always `dates[window_oldest_date].written_at`.
    #
    # STAMPS ONLY, NO AGES OR VERDICTS, ON PURPOSE. This payload is cached (up
    # to 10x the TTL when served stale), and `_apply_freshness_recompute` only
    # rebuilds the three top-level keys. A per-date `age_seconds` or a
    # "today is fresh" verdict would be frozen at build time, and "which date is
    # today" is itself clock-relative under a cache key that is only the dates
    # (learnings 2026-09-15, FORBIDDEN). The reader derives ages from these
    # stamps and today from its own Central clock.
    dates_block: dict[str, dict[str, Any]] = {}
    for requested_date in requested_dates:
        sources = {
            name: stamp
            for name, stamp in (
                ("state", state_vintages_by_date.get(requested_date)),
                ("layer2_shortlist", layer2_vintages_by_date.get(requested_date)),
            )
            if stamp and _timestamp_age_seconds(stamp) is not None
        }
        if not sources:
            continue
        oldest_source = max(sources, key=lambda name: _timestamp_age_seconds(sources[name]) or 0.0)
        dates_block[requested_date] = {
            "written_at": sources[oldest_source],
            "written_at_source": oldest_source,
            "sources": sources,
        }
    window_oldest_date = next(
        (day for day in sorted(dates_block) if oldest_stamp and dates_block[day]["written_at"] == oldest_stamp),
        None,
    )
    # EACH DATE IS JUDGED AGAINST ITS OWN CADENCE -- lane `web-restart-healthz`
    # `[2026-10-07]`. The window's first date is rebuilt every pass and keeps
    # `stale_after`; later dates are rebuilt at most once per
    # SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS (refresh-worker:
    # 3600) BY DESIGN, so judging them against 15 minutes made the board read
    # "stale" ~45 of every 60 minutes however fast the builds ran (fleet 10-07
    # morning: 11 saves/hour, served `computed_at` = a 64-min-old next-day
    # shortlist). They get SYNDICATE_INTELLIGENCE_BOARD_NEXT_DAY_STALE_AFTER_SECONDS.
    #
    # "First date of the window", not "today": the window is part of the cache
    # key, so this verdict cannot outlive a midnight (learnings 2026-09-15).
    #
    # `computed_at` STAYS the oldest stamp (its documented meaning). The verdict
    # rides on `freshness_sla_seconds` instead: the binding date's limit plus the
    # fixed gap between its stamp and the oldest one. Stamps do not move, so for
    # every later read "oldest age <= effective sla" is exactly "binding date's
    # age <= its own limit" -- the serve-time recompute stays correct unchanged.
    effective_sla = stale_after
    binding_date = window_oldest_date
    next_day_after = _combined_board_next_day_stale_after_seconds()
    if dates_block and oldest_age is not None:
        first_date = min(requested_dates) if requested_dates else min(dates_block)
        tightest = None
        for day, block in dates_block.items():
            age = _timestamp_age_seconds(block["written_at"])
            if age is None:
                continue
            limit = stale_after if day == first_date else max(stale_after, next_day_after)
            if tightest is None or limit - age < tightest[0]:
                tightest = (limit - age, day, limit, age)
        if tightest is not None:
            _slack, binding_date, binding_limit, binding_age = tightest
            effective_sla = binding_limit + (oldest_age - binding_age)
    status = _freshness_status_from_age(oldest_age, effective_sla)
    combined["state_meta"] = {
        "source": "combined_board_window",
        # `computed_at` IS THE OLDEST ARTIFACT'S STAMP, NOT THE MOMENT OF THE
        # READ, AND THAT IS LOAD-BEARING RATHER THAN COSMETIC.
        #
        # `_apply_freshness_recompute` (`#334`) rebuilds `age_seconds`,
        # `freshness_status` and `is_fresh` FROM `computed_at` on every served
        # payload, precisely so a verdict computed at write time cannot lie at
        # read time. With the read moment here, that pass would recompute this
        # board's age as ~0 and hand back `is_fresh: True` -- silently undoing
        # this fix on the way out of the door, which is the fourth time `#334`'s
        # own comment says a plausible-looking patch missed a path.
        #
        # Anchoring it to the oldest input makes the block IDEMPOTENT under that
        # recompute: it recovers the same age, against the same SLA, and lands
        # on the same verdict. It also makes `computed_at` mean here what it
        # means in `_snapshot_state_meta` -- when the DATA was computed.
        "computed_at": oldest_stamp,
        # The read moment is not lost, just renamed to what it actually is. On
        # its own it was routinely mistaken for when the board was built.
        "read_at": _utc_now(),
        "age_seconds": oldest_age,
        # Consumed BY the recompute above, so this board is judged on its own
        # threshold rather than the 30 s intelligence-refresh interval that is
        # the default everywhere else. A board assembled from artifacts is not
        # a snapshot and does not turn over that fast.
        "freshness_sla_seconds": int(round(effective_sla)),
        "freshness_status": status,
        "is_fresh": None if oldest_age is None else status == "fresh",
        "newest_age_seconds": newest_age,
        "artifacts_dated": len(dated),
        "dates": dates_block,
        "window_oldest_date": window_oldest_date,
        # Which date the verdict actually rests on, and the two limits in force,
        # so `freshness_sla_seconds` (an EFFECTIVE limit on `computed_at`) is never
        # read as a policy number.
        "freshness_binding_date": binding_date,
        "freshness_limits_seconds": {"first_date": stale_after, "later_dates": max(stale_after, next_day_after)},
    }
    # `#363`: the legacy pool's own size, independent of what the board shows.
    # Always emitted, so "is `#308` still live" stays a one-field question now
    # that `candidate_count` includes L2-A on every request.
    combined["legacy_candidate_count"] = legacy_candidate_count
    # `layer2-row-parity`: WHICH SIDE OF THE WITHHOLDING EACH COUNT IS ON, said in
    # the payload so a legacy-row count of 0 on the board reads as "withheld" and
    # not as the pool breaking. `legacy_candidate_count` above, and every
    # `by_date[...].candidate_count` / `stored_candidate_count`, are the POOL,
    # counted BEFORE the filter. These two describe the filter:
    #   legacy_rows_withheld  dropped because Layer 2 had cards (0 when the flag
    #                         is off or Layer 2 was empty)
    #   legacy_rows_kept      legacy_candidate_count - legacy_rows_withheld (what
    #                         the normaliser then received; it may still dedupe)
    combined["legacy_rows_withheld"] = legacy_rows_withheld
    combined["legacy_rows_kept"] = legacy_candidate_count - legacy_rows_withheld
    combined["legacy_counts_basis"] = "pool_before_withholding"
    combined["layer2_is_primary"] = bool(board_l2a_fallback_enabled())
    # Named, so a board filled from L2-A is never mistaken for the legacy pool
    # having recovered. Absent when the fallback did not fire, which keeps the
    # payload byte-identical with the flag off.
    if layer2_fallback_used:
        combined["state_meta"]["source"] = "combined_board_window+layer2_fallback"
        combined["layer2_fallback_rows"] = layer2_fallback_used
        # Lane `layer2-lookahead-live-dedupe`: what ONE GAME, ONE BOARD removed, so the board
        # can say a look-ahead copy was dropped rather than never built.
        if lookahead_report:
            combined["layer2_lookahead_rows_dropped"] = int(lookahead_report.get("rows_dropped") or 0)
            combined["layer2_lookahead_dropped_by_sport_board_date"] = dict(
                lookahead_report.get("by_sport_board_date") or {}
            )

    sliced = slice_intelligence_board_state_for_request(combined, sport=sport, limit=limit)
    sliced["board_contract"] = board_contract

    built_at = time.time()
    _COMBINED_INTELLIGENCE_RESPONSE_CACHE[cache_key] = (built_at, sliced)
    _COMBINED_OVERLAY_MTIME_BY_KEY[cache_key] = overlay_mtime
    _prune_combined_intelligence_response_cache()
    for stale_key in [key for key in _COMBINED_OVERLAY_MTIME_BY_KEY if key not in _COMBINED_INTELLIGENCE_RESPONSE_CACHE]:
        _COMBINED_OVERLAY_MTIME_BY_KEY.pop(stale_key, None)
    # `#632`: release AFTER the write, so every waiter wakes to a populated
    # cache. Unconditional on purpose -- in the rare fall-through above we may
    # not own the marker, and releasing another builder's lease early can only
    # cost a duplicate build, never a wrong answer. Carrying an ownership flag
    # 260 lines down would be the more fragile of the two.
    _COMBINED_INTELLIGENCE_SINGLE_FLIGHT.finish(cache_key)
    # Lane `board-read-cold-share`: AFTER the release, so this worker's waiters are not held
    # for the write. `built_at` is the in-process stamp, so another worker that adopts this
    # copy applies the TTL from the moment it was built, not from the moment it was loaded.
    if combined_board_shared_copy.enabled():
        combined_board_shared_copy.publish(
            cache_key, built_at=built_at, overlay_mtime=overlay_mtime, payload=sliced,
            rows=_combined_intelligence_cache_rows(sliced), lease=shared_lease,
        )
    return dict(sliced)


def _decorate_intelligence_board_snapshot_response(
    snapshot: dict[str, Any],
    *,
    requested_date: str | None,
    source_label: str,
    strict_date: bool,
    requested_sport: str | None = None,
) -> dict[str, Any] | None:
    updated_at = str(snapshot.get("updated_at") or "").strip() or None
    response = snapshot.get("response")
    if isinstance(response, dict):
        if strict_date and requested_date and _selected_date_from_response(response) not in {None, requested_date}:
            return None
        # BOARD_SNAPSHOT_PATH/intelligence_state.json are single global files
        # that every watched-payload cycle overwrites, regardless of which
        # sport that particular cycle was scoped for -- so this fallback read
        # (used whenever the sport-aware in-memory snapshot happens to be
        # momentarily stale) could silently hand a sport=mlb request whatever
        # an unrelated sport=wnba (or otherwise-scoped) cycle last wrote here.
        # Confirmed live 2026-07-21: candidate_count stayed correct (from
        # by_sport) across writes, but the visible board_input/cards count
        # swung 181 -> 10 -> 0 across consecutive background-loop cycles,
        # each one a different watched payload clobbering the same file.
        if not _response_has_sport_data(response, requested_sport):
            return None
        decorated = _promote_board_contract_cards(dict(response))
        candidate_count = _intelligence_state_candidate_count(decorated)
        state_meta = dict(decorated.get("state_meta") or {})
        if not state_meta:
            freshness_sla_seconds = _env_int("SYNDICATE_INTELLIGENCE_REFRESH_INTERVAL_SECONDS", 30)
            normalized_updated_at = _utc_timestamp_string(updated_at or decorated.get("state_last_updated") or decorated.get("last_updated") or decorated.get("updated_at"))
            # `#563`: DERIVED FROM `computed_at`, WHICH WAS ALREADY IN HAND.
            # This read `age_seconds: 0.0, freshness_status: "fresh",
            # is_fresh: True` while holding `normalized_updated_at` two lines
            # up -- the stamp that answers the question was already computed and
            # then ignored. Uses the SAME `_timestamp_age_seconds` /
            # `_freshness_status_from_age` pair every other freshness block in
            # this file uses -- a second age helper here would be a parallel
            # contract that can disagree with `_recomputed_freshness_block`,
            # which rebuilds exactly these three fields on the served payload.
            _age = _timestamp_age_seconds(normalized_updated_at)
            _status = _freshness_status_from_age(_age, freshness_sla_seconds)
            state_meta = {
                "source": source_label,
                "computed_at": normalized_updated_at,
                "age_seconds": _age,
                "freshness_sla_seconds": freshness_sla_seconds,
                "freshness_status": _status,
                "is_fresh": _status == "fresh",
                "source_fingerprint": decorated.get("source_fingerprint"),
                "run_key": snapshot.get("latest_key"),
                "last_run_started_at": None,
                "last_run_finished_at": None,
            }
        decorated.setdefault("state_meta", state_meta)
        decorated.setdefault("freshness", dict(state_meta))
        decorated.setdefault("state_freshness", dict(state_meta))
        decorated["state_last_updated"] = _utc_timestamp_string(updated_at or decorated.get("state_last_updated") or decorated.get("last_updated") or decorated.get("updated_at"))
        decorated["candidate_count"] = candidate_count
        return decorated if candidate_count > 0 else None
    if all(key in snapshot for key in ("ok", "analysis", "top_opportunities")):
        if strict_date and requested_date and _selected_date_from_response(snapshot) not in {None, requested_date}:
            return None
        if not _response_has_sport_data(snapshot, requested_sport):
            return None
        decorated = _promote_board_contract_cards(dict(snapshot))
        updated_at = str(decorated.get("updated_at") or decorated.get("state_last_updated") or "").strip() or None
        freshness_sla_seconds = _env_int("SYNDICATE_INTELLIGENCE_REFRESH_INTERVAL_SECONDS", 30)
        state_meta = decorated.get("state_meta") if isinstance(decorated.get("state_meta"), dict) else {}
        candidate_count = _intelligence_state_candidate_count(decorated)
        if not state_meta:
            # `#563`: same defect, same fix as the branch above -- the stamp
            # was in hand and the age was asserted anyway.
            _computed_at = _utc_timestamp_string(updated_at)
            _age = _timestamp_age_seconds(_computed_at)
            _status = _freshness_status_from_age(_age, freshness_sla_seconds)
            state_meta = {
                "source": source_label,
                "computed_at": _computed_at,
                "age_seconds": _age,
                "freshness_sla_seconds": freshness_sla_seconds,
                "freshness_status": _status,
                "is_fresh": _status == "fresh",
                "source_fingerprint": decorated.get("source_fingerprint"),
                "run_key": snapshot.get("latest_key"),
                "last_run_started_at": None,
                "last_run_finished_at": None,
            }
        decorated.setdefault("state_meta", state_meta)
        decorated.setdefault("freshness", dict(state_meta))
        decorated.setdefault("state_freshness", dict(state_meta))
        decorated["state_last_updated"] = _utc_timestamp_string(updated_at)
        decorated["candidate_count"] = candidate_count
        return decorated if candidate_count > 0 else None
    return None


def _latest_non_empty_intelligence_board_snapshot_response(payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    requested_date = _selected_date_from_payload(payload)
    requested_sport = _requested_sport_from_payload(payload)
    candidate_paths: list[Path] = []
    seen_paths: set[str] = set()
    for path in [
        _intelligence_state_read_path("board_snapshot", BOARD_SNAPSHOT_PATH),
        *_intelligence_state_daily_candidates().get("board_snapshot", []),
        BOARD_SNAPSHOT_PATH,
    ]:
        if not isinstance(path, Path):
            continue
        normalized = str(path)
        if normalized in seen_paths:
            continue
        seen_paths.add(normalized)
        candidate_paths.append(path)

    for path in candidate_paths:
        # #317. Same pairing as the primary reader above. This is the FALLBACK
        # path, which makes it the easier one to miss and the worse one to get
        # wrong: it runs precisely when the primary read failed, so an
        # unexpanded alias here would surface only during an incident.
        snapshot = _expand_persisted_state(read_json_file(path))
        if not isinstance(snapshot, dict):
            continue
        decorated = _decorate_intelligence_board_snapshot_response(snapshot, requested_date=requested_date, source_label="board_snapshot_latest", strict_date=False, requested_sport=requested_sport)
        if isinstance(decorated, dict):
            return decorated
    return None


def read_latest_intelligence_board_snapshot_response(payload: dict[str, Any] | None = None, *, force_refresh: bool = True) -> dict[str, Any] | None:
    requested_date = _selected_date_from_payload(payload)
    requested_sport = _requested_sport_from_payload(payload)
    _ = force_refresh
    snapshot_path = _intelligence_state_read_path("board_snapshot", BOARD_SNAPSHOT_PATH)
    # #317. MUST pair with the compaction now applied to this payload on write.
    # Without it the aliases resolve to nothing and every consumer receives
    # `{"__alias_of__": "recommendations"}` where it expects a card list -- a
    # board that looks populated and renders garbage, which is strictly worse
    # than the empty one this is fixing. Tolerates un-aliased payloads, so
    # snapshots written before the compaction still read correctly.
    snapshot = _expand_persisted_state(read_json_file(snapshot_path))
    if isinstance(snapshot, dict):
        decorated = _decorate_intelligence_board_snapshot_response(snapshot, requested_date=requested_date, source_label="board_snapshot", strict_date=False, requested_sport=requested_sport)
        if isinstance(decorated, dict):
            if requested_date and _selected_date_from_response(decorated) not in {None, requested_date}:
                return None
            return decorated
    return _latest_non_empty_intelligence_board_snapshot_response(payload)


def intelligence_state_status(*, force_refresh: bool = True) -> dict[str, Any]:
    return _INTELLIGENCE_STATE_SERVICE.status(force_refresh=force_refresh)